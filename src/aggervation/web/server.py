"""The Aggravation website: create/join games by code and play live over WebSockets.

Run locally:
    uv run aggervation-web            (then open http://localhost:8500)

The same process also runs the admin portal on its own port (see admin.py), so it can watch
the games held in memory here.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from ..boards import BOARDS
from . import reports, settings, store
from .freshness import FreshStaticFiles, build_version, versioned_page
from .manager import RoomManager
from .rooms import RoomError, clean_name
from .tutorial import Tutorial

STATIC = Path(__file__).parent / "static"
TICK = 0.25  # how often to check for computer turns
# Close code sent to a page when the same player opens the game in another tab. That page stops
# reconnecting (it would take the seat back, and the two tabs would keep kicking each other off).
REPLACED = 4001
SAVE_EVERY = 2.0  # seconds between saving changed games to disk (see store.py)
VERSION = build_version(STATIC)  # sent with every update; a page on an older version reloads


class Connections:
    """Open sockets per room, keyed by player token (one per player; a newer tab replaces an older one)."""

    def __init__(self):
        self.by_room: dict[str, dict[str, WebSocket]] = {}
        self.admins: dict[str, set[WebSocket]] = {}  # admin portal sockets watching each room

    def add(self, code: str, token: str, ws: WebSocket) -> WebSocket | None:
        room = self.by_room.setdefault(code, {})
        old = room.get(token)
        room[token] = ws
        return old

    def remove(self, code: str, token: str, ws: WebSocket) -> bool:
        """Forget ``ws``. False if a newer socket for the same player has replaced it."""
        room = self.by_room.get(code, {})
        if room.get(token) is not ws:
            return False
        del room[token]
        if not room:
            self.by_room.pop(code, None)  # don't keep an empty entry per finished game
        return True

    def sockets(self, code: str) -> dict[str, WebSocket]:
        return dict(self.by_room.get(code, {}))

    async def drop_room(self, code: str, message: dict) -> None:
        """A game was removed: tell anyone still watching it, close their sockets, forget the room."""
        sockets = list(self.by_room.pop(code, {}).values()) + list(self.admins.pop(code, set()))
        for ws in sockets:
            with contextlib.suppress(Exception):
                await ws.send_json(message)
                await ws.close()

    def add_admin(self, code: str, ws: WebSocket) -> None:
        self.admins.setdefault(code, set()).add(ws)

    def remove_admin(self, code: str, ws: WebSocket) -> None:
        watchers = self.admins.get(code, set())
        watchers.discard(ws)
        if not watchers:
            self.admins.pop(code, None)

    def admin_sockets(self, code: str) -> list[WebSocket]:
        return list(self.admins.get(code, ()))


manager = RoomManager()
connections = Connections()


async def broadcast(code: str) -> None:
    room = manager.rooms.get(code)
    if not room:
        return
    for token, ws in connections.sockets(code).items():
        with contextlib.suppress(Exception):
            await ws.send_json({**room.view(token), "version": VERSION})
    admins = connections.admin_sockets(code)
    if admins:
        view = room.admin_view()
        for ws in admins:
            with contextlib.suppress(Exception):
                await ws.send_json(view)


async def send_chat(code: str, lines: list[dict]) -> None:
    """New chat lines go straight to everyone in the game (not with the state, which would
    redraw their whole table for a chat message)."""
    for ws in connections.sockets(code).values():
        with contextlib.suppress(Exception):
            await ws.send_json({"type": "chat", "lines": lines})


async def save_games(everything: bool = False) -> None:
    """Write finished games to the history folder and changed games to disk (off the event loop)."""
    finished = manager.take_finished()
    changed = manager.take_changed(everything)
    saved, unsaved = manager.take_saved_changes()
    if not finished and not changed and not saved and not unsaved:
        return
    try:
        await asyncio.to_thread(store.archive, finished)
        await asyncio.to_thread(store.save_active, changed)
        await asyncio.to_thread(store.save_saved, saved)
        await asyncio.to_thread(store.remove_saved, unsaved)
    except OSError as e:
        print(f"Couldn't save games: {e}", flush=True)


async def computer_turns() -> None:
    """Background loop: let computers (and stand-ins for disconnected players) take their turns,
    and save games to disk every few seconds.

    An error in one game must not stop the loop, or computers stop playing in every game on the
    server. So each game's turn is guarded (see room_failed), and so is the rest of each tick."""
    loop = asyncio.get_running_loop()
    next_save = loop.time() + SAVE_EVERY
    while True:
        await asyncio.sleep(TICK)
        try:
            if loop.time() >= next_save:
                next_save = loop.time() + SAVE_EVERY
                await save_games()
            for code, room in list(manager.rooms.items()):
                try:
                    await room_tick(code, room)
                except Exception:  # noqa: BLE001 - one game's error mustn't stop the others
                    await room_failed(code, room)
                await save_reports(room.take_reports())  # games that went wrong (see Room._check)
            # Games everyone left, or nobody has played in for an hour (saved if partway through).
            removed = manager.cleanup()
            for code in removed:
                print(f"{manager.why_ended(code)}; removed", flush=True)
                await drop_room(code)
            if removed:
                await save_games()  # their records go to the history folder, saved games to saved/
                await asyncio.to_thread(store.remove_active, removed)
        except Exception:  # noqa: BLE001 - nor stop the loop itself
            print("Error in the computer-turns loop (it carries on):\n" + traceback.format_exc(),
                  flush=True)


async def room_tick(code: str, room) -> None:
    if room.end_review():  # the pause after a hand is over: show everyone the new one
        await broadcast(code)
    if room.host_changed():  # the host has been away a long while (or is back)
        await broadcast(code)
    if room.computer_should_play():
        if room.hard:
            if code not in thinking:
                thinking[code] = asyncio.create_task(hard_turn(code, room))
            return
        room.play_computer_turn()
        await broadcast(code)


# Hard Mode can think for a second or so. It does that in these threads, so other games carry on meanwhile.
hard_threads = ThreadPoolExecutor(max_workers=2, thread_name_prefix="hard-mode")
thinking: dict[str, asyncio.Task] = {}  # code -> the game's turn being worked out


async def hard_turn(code: str, room) -> None:
    """Work out Hard Mode's play in another thread, then play it, if it's still that turn: a player
    may have come back and played, or the game may have been removed."""
    try:
        turn = room.turn_key()
        choice = await asyncio.get_running_loop().run_in_executor(hard_threads, room.hard_choice())
        if manager.rooms.get(code) is room and room.turn_key() == turn and room.computer_should_play():
            room.play_computer_turn(choice)
            await broadcast(code)
    except Exception:  # noqa: BLE001 - as in the loop: one game's error mustn't stop the others
        await room_failed(code, room)
    finally:
        thinking.pop(code, None)


async def save_reports(waiting: list[dict]) -> None:
    for report in waiting:
        try:
            await asyncio.to_thread(reports.save_report, report)
        except OSError as e:
            print(f"Couldn't save the report: {e}", flush=True)


async def room_failed(code: str, room) -> None:
    """Log a game's error, make it wait before trying again, and save a bug report the first time."""
    error = traceback.format_exc()
    print(f"Game {code}: error in a computer's turn (tries again in a while):\n{error}", flush=True)
    room.computer_failed(error)  # its report is saved by the loop, with any others
    with contextlib.suppress(Exception):
        await broadcast(code)  # whatever did change before the error


def ended_message(code: str, unknown: str = "That game has ended") -> dict:
    """What a page is told about a game that isn't on the server. ``saved`` means it can be
    restored: the page asks its players if they want it back (see /api/saved)."""
    saved = manager.is_saved(code)
    why = manager.why_ended(code) or ("That game was saved" if saved else unknown)
    return {"type": "error", "fatal": True, "saved": saved, "message": why}


async def drop_room(code: str) -> None:
    await connections.drop_room(code, ended_message(code))


async def close_room(code: str, token: str) -> None:
    """The host quit: remove the game and send everyone in it back to the first page."""
    manager.close(code, token)
    print(f"Game {code} closed by the host", flush=True)
    await drop_room(code)
    await save_games()  # a finished game's record goes to the history folder
    await asyncio.to_thread(store.remove_active, [code])


def load_games() -> None:
    """Bring back the games that were on the server when it last stopped."""
    bad = manager.load(store.load_active())
    for code in bad:
        store.mark_bad(code)
    if manager.rooms:
        print(f"Brought back {len(manager.rooms)} saved game(s)", flush=True)
    for code in manager.load_saved(store.load_saved()):
        store.mark_bad(code, "saved")
    if manager.saved:
        print(f"{len(manager.saved)} timed-out game(s) waiting to be restored", flush=True)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    await asyncio.to_thread(load_games)
    task = asyncio.create_task(computer_turns())
    yield
    for t in (task, *thinking.values()):
        t.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await t
    await save_games(everything=True)  # nothing is lost when the server is stopped or restarted


app = FastAPI(title="Aggravation", lifespan=lifespan)
app.mount("/static", FreshStaticFiles(directory=STATIC, version=VERSION), name="static")


class CreateRequest(BaseModel):
    token: str
    name: str


class SavedRequest(BaseModel):
    token: str
    code: str = ""


def page(name: str):
    """A page, marked to show the themes that aren't out yet if this is a test site."""
    preview = os.environ.get("AGGRAVATION_PREVIEW_THEMES", "").strip() not in ("", "0")
    return versioned_page(STATIC / name, VERSION, preview_themes=preview)


@app.get("/")
@app.get("/g/{code}")
@app.get("/learn")
async def index(code: str | None = None):
    return page("index.html")


@app.get("/whats-new")
async def whats_new():
    """What changed in the game, for players."""
    return page("changes.html")


@app.get("/api/version")
async def version():
    """For pages not in a game (no updates coming in) to check they're current."""
    return {"version": VERSION}


@app.get("/api/layout")
async def layout(seats: int = 4):
    """Hole positions for the 4-player board, or with ?seats=6 the 6-player one."""
    if seats not in BOARDS:
        raise HTTPException(404, "No such board")
    return BOARDS[seats].layout()


@app.post("/api/rooms")
async def create_room(req: CreateRequest):
    if not req.token:
        raise HTTPException(400, "Missing player id")
    room = manager.create(req.token, clean_name(req.name))
    return {"code": room.code}


@app.get("/api/rooms/{code}")
async def room_info(code: str):
    room = manager.get(code)
    if not room:
        raise HTTPException(404, ended_message(code, "No game with that code")["message"])
    return {"code": room.code, "phase": room.phase}


# Games that timed out partway through. POST, so the player's token stays out of URLs and logs.

@app.post("/api/saved")
async def saved_games(req: SavedRequest):
    """The saved games this player can restore, newest first."""
    return {"games": manager.saved_for(req.token)}


@app.post("/api/saved/restore")
async def restore_saved(req: SavedRequest):
    try:
        room = manager.restore_saved(req.code, req.token)
    except RoomError as e:
        raise HTTPException(404, str(e)) from None
    print(f"Game {room.code} restored from saved", flush=True)
    await save_games()
    return {"code": room.code}


@app.post("/api/saved/decline")
async def decline_saved(req: SavedRequest):
    manager.decline_saved(req.code, req.token)
    await save_games()
    return {"ok": True}


@app.websocket("/ws/learn")  # before /ws/{code}, which would catch it
async def learn(ws: WebSocket, lesson: int = 0):
    """How to play: a private practice table, gone when the page is closed (see tutorial.py)."""
    await ws.accept()
    tutorial = Tutorial(lesson)

    async def show() -> None:
        await ws.send_json({**tutorial.view(), "version": VERSION})

    # RuntimeError: the page closed while something was being sent to it.
    with contextlib.suppress(WebSocketDisconnect, RuntimeError):
        await show()
        while True:
            msg = await ws.receive_json()
            try:
                kind = msg.get("type")
                if kind == "ping":
                    await ws.send_json({"type": "pong"})
                    continue
                if kind == "seven":
                    await ws.send_json(tutorial.seven(int(msg["card"]), msg["segments"], int(msg["turn_seq"])))
                    continue
                if kind == "lesson":
                    tutorial.go(int(msg["number"]))
                elif kind == "lay":
                    tutorial.lay(int(msg["card"]), int(msg["turn_seq"]))
                elif kind == "play":
                    move = msg.get("move")
                    tutorial.play(int(msg["card"]), None if move is None else int(move), int(msg["turn_seq"]),
                                  seven=msg.get("seven"))
                else:
                    raise RoomError("Not in a lesson")
            except RoomError as e:
                await ws.send_json({"type": "error", "message": str(e)})
                continue
            except (AttributeError, KeyError, TypeError, ValueError):
                await ws.send_json({"type": "error", "message": "Bad request"})
                continue
            await show()
            while tutorial.answer_due():  # they played a jack: let it land, then the next player lays a card
                await asyncio.sleep(settings.LESSON_ANSWER_DELAY)
                tutorial.answer()
                await show()


@app.websocket("/ws/{code}")
async def play(ws: WebSocket, code: str, token: str, name: str = ""):
    await ws.accept()
    room = manager.get(code)
    if not room or not token:
        await ws.send_json(ended_message(code, "No game with that code"))
        await ws.close()
        return
    code = room.code
    old = connections.add(code, token, ws)
    if old:
        with contextlib.suppress(Exception):
            await old.close(code=REPLACED)
    room.join(token, name)
    await broadcast(code)
    if room.chat:  # what was said before they (re)joined
        with contextlib.suppress(Exception):
            await ws.send_json({"type": "chat", "lines": room.chat, "earlier": True})
    try:
        while True:
            msg = await ws.receive_json()
            try:
                if msg.get("type") == "ping":  # the page checking its connection is still alive
                    await ws.send_json({"type": "pong"})
                    continue
                if msg.get("type") == "seven":  # a private answer; nothing changes for anyone else
                    await ws.send_json(
                        room.seven(token, int(msg["card"]), msg["segments"], int(msg["turn_seq"]),
                                   msg.get("as"))
                    )
                    continue
                if msg.get("type") == "report":  # saved on the server; only the reporter hears back
                    report = room.bug_report(token, msg.get("description"), msg.get("client"))
                    try:
                        await asyncio.to_thread(reports.save_report, report)
                    except OSError:
                        raise RoomError("Sorry, the report couldn't be saved") from None
                    await ws.send_json({"type": "reported", "id": report["id"]})
                    continue
                if msg.get("type") == "chat":
                    try:
                        line = room.say(token, msg.get("text"))
                    except RoomError as e:  # told apart from game errors, so a turn in progress is kept
                        await ws.send_json({"type": "chat_error", "message": str(e)})
                        continue
                    await send_chat(code, [line])
                    continue
                if msg.get("type") == "quit":  # the page has already gone back to the first page
                    if token == room.acting_host():
                        await close_room(code, token)
                    else:
                        room.quit(token)
                        await broadcast(code)
                    return
                handle(room, token, msg)
            except RoomError as e:
                await ws.send_json({"type": "error", "message": str(e)})
                continue
            except (KeyError, TypeError, ValueError):
                await ws.send_json({"type": "error", "message": "Bad request"})
                continue
            await broadcast(code)
    except WebSocketDisconnect:
        pass
    finally:
        if connections.remove(code, token, ws):
            room.leave(token)
            await broadcast(code)


def handle(room, token: str, msg: dict) -> None:
    kind = msg.get("type")
    if kind == "sit":
        room.sit(token, msg["seat"])
    elif kind == "stand":
        room.stand(token)
    elif kind == "computer":
        room.set_computer(token, msg["seat"], bool(msg["on"]))
    elif kind == "partners":
        room.set_partners(token, bool(msg["on"]))
    elif kind == "teams":
        room.set_teams(token, msg["size"])
    elif kind == "seats":
        room.set_seat_count(token, msg["count"])
    elif kind == "hard":
        room.set_hard(token, bool(msg["on"]))
    elif kind == "start":
        room.start(token)
    elif kind == "play":
        move = msg.get("move")
        room.play(token, int(msg["card"]), None if move is None else int(move), int(msg["turn_seq"]),
                  seven=msg.get("seven"), as_rank=msg.get("as"))
    elif kind == "lay":
        room.lay(token, int(msg["card"]), int(msg["turn_seq"]))
    elif kind == "lobby":
        room.back_to_lobby(token)
    elif kind == "again":
        room.play_again(token)
    elif kind == "rename":
        room.join(token, msg["name"])
    else:
        raise RoomError("Unknown request")


def main() -> None:
    """Run the game (PORT, default 8500) and the admin portal (ADMIN_PORT, default 8501) together."""
    import uvicorn

    from .admin import admin_app, announce_admin

    class Server(uvicorn.Server):
        # Two servers share one process, so Ctrl+C / stop signals are handled once, below.
        @contextlib.contextmanager
        def capture_signals(self):
            yield

    game_server = Server(uvicorn.Config(
        app, host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8500"))))
    admin_host = os.environ.get("ADMIN_HOST", "127.0.0.1")  # only this computer, unless told otherwise
    admin_port = int(os.environ.get("ADMIN_PORT", "8501"))
    admin_server = Server(uvicorn.Config(admin_app, host=admin_host, port=admin_port))
    announce_admin(admin_host, admin_port)

    async def both():
        import signal

        def stop():
            game_server.should_exit = admin_server.should_exit = True

        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError):  # Windows
                loop.add_signal_handler(sig, stop)
        await asyncio.gather(game_server.serve(), admin_server.serve())

    asyncio.run(both())
