"""The admin portal: its own app (own port), the admin key, games list, bug reports, live watching."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from aggervation.game import Game
from aggervation.web import admin as admin_mod
from aggervation.web import server
from aggervation.web.admin import admin_app
from aggervation.web.rooms import Room
from aggervation.web.settings import PLAYING

KEY = "test-admin-key"
H = {"X-Admin-Key": KEY}


@pytest.fixture
def admin(monkeypatch, tmp_path):
    monkeypatch.setenv("AGGRAVATION_ADMIN_KEY", KEY)
    monkeypatch.setenv("AGGRAVATION_REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setattr("aggervation.web.settings.HAND_PAUSE", 0.0)
    server.manager.rooms.clear()
    with TestClient(admin_app) as c:
        yield c
    server.manager.rooms.clear()


def computer_turn(room):
    if room.game.deal_pending:  # a hand ended: skip to the end of the pause, as the server would
        room.end_review(now=room.review_until)
    room.play_computer_turn()


def started_room(name="Kelly"):
    room = server.manager.create("host", name)
    room.start("host")
    for _ in range(12):
        if room.phase == PLAYING:
            computer_turn(room)
    return room


def test_admin_page_is_its_own_app(admin):
    assert "Aggravation admin" in admin.get("/").text
    assert admin.get("/api/layout").status_code == 200
    # The game site doesn't serve the admin portal.
    assert "admin" not in [r.path.strip("/") for r in server.app.routes]


@pytest.mark.parametrize("path", ["/api/check", "/api/rooms", "/api/reports", "/api/reports/x"])
def test_admin_key_required(admin, path):
    assert admin.get(path).status_code == 401
    assert admin.get(path, headers={"X-Admin-Key": "nope"}).status_code == 401


def test_generated_key_when_none_set(monkeypatch):
    monkeypatch.delenv("AGGRAVATION_ADMIN_KEY", raising=False)
    monkeypatch.setattr(admin_mod, "_generated_key", None)
    key = admin_mod.admin_key()
    assert len(key) >= 12 and admin_mod.admin_key() == key and admin_mod.key_ok(key)
    assert not admin_mod.key_ok("") and not admin_mod.key_ok(None)


def test_games_in_progress_listed(admin):
    room = started_room()
    rooms = admin.get("/api/rooms", headers=H).json()["rooms"]
    assert [r["code"] for r in rooms] == [room.code]
    r = rooms[0]
    assert r["phase"] == "playing" and r["plays"] > 0 and r["seats"]["RED"]["name"] == "Kelly"


def test_bug_reports_listed_and_loaded(admin):
    from aggervation.web import reports

    room = started_room()
    report = room.bug_report("host", "Peg vanished")
    reports.save_report(report)
    listed = admin.get("/api/reports", headers=H).json()["reports"]
    assert [r["id"] for r in listed] == [report["id"]]
    assert listed[0]["description"] == "Peg vanished" and listed[0]["plays"] > 0
    full = admin.get(f"/api/reports/{report['id']}", headers=H).json()
    assert full["game"]["history"] == room.game.history


@pytest.mark.parametrize("bad", ["..%2F..%2Fetc%2Fpasswd", "20261128-120000-ABCD-EFGH-zzzzzz", "nope"])
def test_report_names_cant_be_paths(admin, bad):
    assert admin.get(f"/api/reports/{bad}", headers=H).status_code == 404


def test_watch_a_game_live(admin):
    room = started_room()
    with admin.websocket_connect(f"/ws/{room.code}") as ws:
        ws.send_json({"type": "auth", "key": KEY})
        msg = ws.receive_json()
    assert msg["type"] == "admin_state"
    assert msg["game"] == room.game.to_state()  # every hand, face up, with the history
    assert msg["summary"]["code"] == room.code


def test_watching_needs_the_key(admin):
    room = started_room()
    with admin.websocket_connect(f"/ws/{room.code}") as ws:
        ws.send_json({"type": "auth", "key": "wrong"})
        msg = ws.receive_json()
    assert msg["type"] == "error" and msg["fatal"]


def test_watchers_get_every_change():
    class FakeSocket:
        def __init__(self):
            self.sent = []

        async def send_json(self, data):
            self.sent.append(data)

    server.manager.rooms.clear()
    room = started_room()
    ws = FakeSocket()
    server.connections.add_admin(room.code, ws)
    try:
        computer_turn(room)
        asyncio.run(server.broadcast(room.code))
        assert ws.sent and ws.sent[-1]["type"] == "admin_state"
        assert ws.sent[-1]["game"]["history"] == room.game.history
        # Watching doesn't make the admin a player or a watcher in the room.
        assert len(room.members) == 1 and not room.view("host")["watchers"]
    finally:
        server.connections.remove_admin(room.code, ws)
        server.manager.rooms.clear()


def test_history_snapshots_match_the_board():
    """Each play keeps a snapshot of the pegs, so a replay can show the board at any point."""
    import random

    game = Game(rng=random.Random(3))
    while game.deal_number < 2:
        player = game.current_player
        if game.skip_pending:
            game.play_card(player.hand[0])
            continue
        card, move = next((c, m) for c in player.hand for m in game.legal_moves(c))
        game.play_card(card, move)
        last = next(e for e in reversed(game.history) if "pegs" in e)
        assert last["pegs"] == game.peg_snapshot()
    assert all("pegs" in e for e in game.history if e["event"] in ("deal", "play"))
    json.dumps(game.history)  # plain data, ready for a report file


# --- Reviewing bug reports ---

def saved_report(name="Peg vanished"):
    from aggervation.web import reports

    room = started_room()
    report = room.bug_report("host", name)
    reports.save_report(report)
    return report


def test_new_reports_are_reported(admin):
    report = saved_report()
    listed = admin.get("/api/reports", headers=H).json()["reports"][0]
    assert listed["status"] == "Reported" and not listed["closed"] and listed["comment"] == ""
    assert admin.get(f"/api/reports/{report['id']}", headers=H).json()["review"]["status"] == "Reported"
    assert admin.get("/api/statuses", headers=H).json() == {
        "statuses": ["Reported", "Reviewed+Bug", "Reviewed-Closed"], "closed": ["Reviewed-Closed"]}


def test_review_a_report_and_keep_its_history(admin):
    report = saved_report()
    url = f"/api/reports/{report['id']}/review"
    r = admin.put(url, headers=H, json={"status": "Reviewed+Bug", "comment": "Seen it: double click"})
    assert r.status_code == 200 and r.json()["status"] == "Reviewed+Bug"
    r = admin.put(url, headers=H, json={"status": "Reviewed-Closed", "comment": "Fixed (render order)"})
    review = r.json()
    assert [h["status"] for h in review["history"]] == ["Reviewed+Bug", "Reviewed-Closed"]
    listed = admin.get("/api/reports", headers=H).json()["reports"][0]
    assert listed["status"] == "Reviewed-Closed" and listed["closed"]
    assert listed["comment"] == "Fixed (render order)"
    # The original report is untouched, and the game in it still loads.
    full = admin.get(f"/api/reports/{report['id']}", headers=H).json()
    assert full["description"] == "Peg vanished" and full["game"] == report["game"]


def test_bad_reviews_rejected(admin):
    report = saved_report()
    url = f"/api/reports/{report['id']}/review"
    assert admin.put(url, headers=H, json={"status": "Whatever"}).status_code == 400
    assert admin.put(url, json={"status": "Reported"}).status_code == 401
    assert admin.put("/api/reports/nope/review", headers=H, json={"status": "Reported"}).status_code == 404
    assert admin.put("/api/reports/..%2Fx/review", headers=H, json={"status": "Reported"}).status_code == 404


def test_admin_version_needs_no_key_and_matches_the_page(admin):
    version = admin.get("/api/version").json()["version"]
    assert version == admin_mod.VERSION
    assert f'src="/static/admin.js?v={version}"' in admin.get("/").text


def test_viewer_draws_its_board_with_the_games_own_file(admin):
    link = f"/static/game/boardart.js?v={admin_mod.VERSION}"
    assert f'src="{link}"' in admin.get("/").text
    script = admin.get(link)
    assert script.status_code == 200 and "function drawBoardArt" in script.text


def test_viewer_is_sent_how_the_pegs_moved(admin):
    room = started_room()
    view = room.admin_view()
    assert len(view["paths"]) == len(view["game"]["history"])
    moved = [i for i, e in enumerate(view["game"]["history"]) if e.get("moved")]
    assert moved and all(view["paths"][i] for i in moved)
    # The next update adds the new turns, and a new game starts again.
    while room.phase == PLAYING and len(room.game.history) < len(view["paths"]) + 5:
        computer_turn(room)
    later = room.admin_view()["paths"]
    assert len(later) == len(room.game.history) and later[:len(view["paths"])] == view["paths"]
    room.game = Game()
    assert len(room.admin_view()["paths"]) == len(room.game.history)


def test_report_with_a_broken_game_still_opens():
    record = {"id": "x", "game": {"seats": 5, "history": ["nonsense"]}}
    assert "paths" not in admin_mod.add_paths(record)


def test_admin_page_can_load_the_games_picture(admin):
    css = admin.get("/static/admin.css").text
    assert 'url("game/images/lakeside-fire.png")' in css
    assert admin.get("/static/game/images/lakeside-fire.png").headers["content-type"] == "image/png"


def test_a_message_goes_to_every_room_from_admin(admin):
    rooms = [server.manager.create("host", "Kelly"), started_room("Sam")]
    seen = [r.last_human for r in rooms]
    with TestClient(server.app).websocket_connect(f"/ws/{rooms[0].code}?token=host&name=Kelly") as ws:
        assert ws.receive_json()["type"] == "state"
        sent = admin.post("/api/message", headers=H, json={"text": "  Restarting \n soon "})
        assert sent.json() == {"games": 2}
        msg = ws.receive_json()
        assert msg["type"] == "chat" and msg["lines"][0]["name"] == "Admin"
    for room in rooms:
        line = room.chat[-1]
        assert (line["name"], line["text"], line["admin"]) == ("Admin", "Restarting soon", True)
        assert Room.from_state(json.loads(json.dumps(room.to_state()))).chat[-1]["admin"] is True
    assert rooms[1].last_human == seen[1]  # it isn't someone playing


def test_a_message_needs_the_key_and_some_words(admin):
    room = server.manager.create("host", "Kelly")
    assert admin.post("/api/message", json={"text": "hi"}).status_code == 401
    assert admin.post("/api/message", headers=H, json={"text": "  "}).status_code == 400
    assert admin.post("/api/message", headers=H, json={"text": "x" * 201}).status_code == 400
    assert room.chat == []
