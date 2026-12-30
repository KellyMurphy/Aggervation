"""The admin portal: a separate port for watching games in progress and replaying bug reports.

It runs in the same process as the game website (see server.main) because the games only live
in memory there. It listens on ADMIN_PORT (default 8501), on 127.0.0.1 unless ADMIN_HOST says
otherwise. Every request needs the admin key: AGGRAVATION_ADMIN_KEY, or, if that isn't set, a
random key made at startup and printed in the server log.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from ..boards import BOARDS
from ..replay import turn_paths
from . import reports, settings, store
from .freshness import FreshStaticFiles, build_version, versioned_page

STATIC = Path(__file__).parent / "admin_static"
GAME_JS = Path(__file__).parent / "static" / "js"  # the viewer draws its board and moves with the game's files
REPORT_ID_RE = re.compile(r"^\d{8}-\d{6}-[A-Z0-9]{4}-[A-Z0-9]{4}-[0-9a-f]{6}$")
REPORTS_LISTED = 300  # newest first
HISTORY_LISTED = 300  # finished games listed, newest first
AUTH_TIMEOUT = 10.0  # seconds a watching socket has to send the key
VERSION = build_version(STATIC, GAME_JS)

_generated_key: str | None = None
_review_lock = asyncio.Lock()  # one review written at a time


def admin_key() -> str:
    global _generated_key
    key = os.environ.get("AGGRAVATION_ADMIN_KEY", "").strip()
    if key:
        return key
    if _generated_key is None:
        _generated_key = secrets.token_urlsafe(12)
    return _generated_key


def key_ok(given: str | None) -> bool:
    return bool(given) and secrets.compare_digest(given.encode(), admin_key().encode())


def announce_admin(host: str, port: int) -> None:
    shown = "localhost" if host in ("127.0.0.1", "0.0.0.0") else host
    print(f"Admin portal: http://{shown}:{port}/", flush=True)
    if not os.environ.get("AGGRAVATION_ADMIN_KEY", "").strip():
        print(f"Admin key (set AGGRAVATION_ADMIN_KEY to choose your own): {admin_key()}", flush=True)


def require_key(x_admin_key: str | None = Header(default=None)) -> None:
    if not key_ok(x_admin_key):
        raise HTTPException(401, "Wrong or missing admin key")


admin_app = FastAPI(title="Aggravation admin")
admin_app.mount("/static/game/images", FreshStaticFiles(directory=GAME_JS.parent / "images"), name="game-images")
admin_app.mount("/static/game", FreshStaticFiles(directory=GAME_JS), name="game-js")  # before /static, which would catch it
admin_app.mount("/static", FreshStaticFiles(directory=STATIC), name="admin-static")


@admin_app.get("/")
async def admin_page():
    return versioned_page(STATIC / "admin.html", VERSION)


@admin_app.get("/api/version")
async def version():
    """The admin page checks this now and then and reloads when it changes (no key: it's just a hash)."""
    return {"version": VERSION}


@admin_app.get("/api/layout")
async def layout(seats: int = 4):
    """Hole positions for the 4-player board, or with ?seats=6 the 6-player one."""
    if seats not in BOARDS:
        raise HTTPException(404, "No such board")
    return BOARDS[seats].layout()


@admin_app.get("/api/check", dependencies=[Depends(require_key)])
async def check():
    return {"ok": True}


@admin_app.get("/api/rooms", dependencies=[Depends(require_key)])
async def list_rooms():
    from .server import manager

    rooms = [room.summary() for room in list(manager.rooms.values())]
    rooms.sort(key=lambda r: r["idle_seconds"])
    return {"rooms": rooms}


class MessageRequest(BaseModel):
    text: str


@admin_app.post("/api/message", dependencies=[Depends(require_key)])
async def message_everyone(req: MessageRequest):
    """Say something from "Admin" in the chat of every game."""
    from .server import manager, send_chat

    text = " ".join(req.text.split())
    if not text:
        raise HTTPException(400, "Type a message first")
    if len(text) > settings.CHAT_MAX:
        raise HTTPException(400, f"Keep it to {settings.CHAT_MAX} characters")
    said = [(code, room.admin_say(text)) for code, room in list(manager.rooms.items())]
    await asyncio.gather(*(send_chat(code, [line]) for code, line in said))
    return {"games": len(said)}


def _report_summaries() -> list[dict]:
    folder = reports.reports_dir()
    if not folder.is_dir():
        return []
    files = sorted(folder.glob("*.json"), reverse=True)[:REPORTS_LISTED]  # names start with the time
    out = []
    for path in files:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        game = data.get("game") or {}
        review = reports.review_of(data)
        out.append({
            "status": review["status"],
            "closed": review["status"] in reports.CLOSED,
            "comment": review["comment"][:300],
            "reviewed": review["time"],
            "id": data.get("id", path.stem),
            "time": data.get("time"),
            "code": data.get("code"),
            "reporter": data.get("reporter"),
            "description": str(data.get("description", ""))[:300],
            "plays": sum(1 for e in game.get("history", []) if e.get("event") in ("play", "skipped")),
        })
    return out


@admin_app.get("/api/reports", dependencies=[Depends(require_key)])
async def list_reports():
    return {"reports": await asyncio.to_thread(_report_summaries)}


def add_paths(record: dict) -> dict:
    """Add how the pegs moved in each turn, so the viewer can show them moving. Not in the file."""
    game = record.get("game")
    if game:
        try:
            # Games saved before 6 players don't say how many seats: always 4.
            record["paths"] = turn_paths(game.get("history") or [], game.get("seats") or 4)
        except Exception as e:  # noqa: BLE001 - a report may hold a broken game: still show it, without the moves
            print(f"Couldn't work out the moves of {record.get('id')}: {e!r}", flush=True)
    return record


def _report_path(report_id: str) -> Path:
    path = reports.reports_dir() / f"{report_id}.json"
    if not REPORT_ID_RE.match(report_id) or not path.is_file():  # only plain report names, never a path
        raise HTTPException(404, "No such report")
    return path


@admin_app.get("/api/reports/{report_id}", dependencies=[Depends(require_key)])
async def get_report(report_id: str):
    path = _report_path(report_id)
    try:
        data = json.loads(await asyncio.to_thread(path.read_text, encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(404, "No such report") from None
    data["review"] = reports.review_of(data)
    return await asyncio.to_thread(add_paths, data)


class ReviewRequest(BaseModel):
    status: str
    comment: str = ""


@admin_app.get("/api/statuses", dependencies=[Depends(require_key)])
async def statuses():
    return {"statuses": list(reports.STATUSES), "closed": sorted(reports.CLOSED)}


@admin_app.put("/api/reports/{report_id}/review", dependencies=[Depends(require_key)])
async def review_report(report_id: str, req: ReviewRequest):
    """Set a report's status (Reported / Reviewed+Bug / Reviewed-Closed) and comment."""
    path = _report_path(report_id)
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    async with _review_lock:
        try:
            return await asyncio.to_thread(reports.set_review, path, req.status, req.comment, now)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except OSError:
            raise HTTPException(500, "Couldn't save the review") from None


@admin_app.get("/api/history", dependencies=[Depends(require_key)])
async def list_history():
    """Finished games, newest first (summaries only)."""
    summaries = await asyncio.to_thread(store.read_index)
    return {"games": summaries[::-1][:HISTORY_LISTED], "total": len(summaries)}


@admin_app.get("/api/history/{game_id}", dependencies=[Depends(require_key)])
async def get_finished(game_id: str):
    """One finished game in full, to replay."""
    game = await asyncio.to_thread(store.read_finished, game_id)
    if game is None:
        raise HTTPException(404, "No such game")
    return await asyncio.to_thread(add_paths, game)


@admin_app.get("/api/stats", dependencies=[Depends(require_key)])
async def game_stats():
    from .server import manager

    in_progress = sum(1 for r in list(manager.rooms.values()) if r.game is not None and not r.archived)
    summaries = await asyncio.to_thread(store.read_index)
    return store.stats(summaries, in_progress)


@admin_app.websocket("/ws/{code}")
async def watch(ws: WebSocket, code: str):
    """Watch a game live. The first message must be {"type": "auth", "key": ...}."""
    from .server import connections, manager

    await ws.accept()
    try:
        msg = await asyncio.wait_for(ws.receive_json(), AUTH_TIMEOUT)
    except (TimeoutError, WebSocketDisconnect, ValueError):
        await ws.close()
        return
    if not isinstance(msg, dict) or not key_ok(msg.get("key")):
        await ws.send_json({"type": "error", "fatal": True, "message": "Wrong admin key"})
        await ws.close()
        return
    room = manager.get(code)
    if not room:
        await ws.send_json({"type": "error", "fatal": True, "message": "That game has ended"})
        await ws.close()
        return
    code = room.code
    connections.add_admin(code, ws)
    try:
        await ws.send_json(room.admin_view())
        while True:
            await ws.receive_text()  # nothing to do with messages; just notice when it closes
    except WebSocketDisconnect:
        pass
    finally:
        connections.remove_admin(code, ws)
        with contextlib.suppress(Exception):
            await ws.close()
