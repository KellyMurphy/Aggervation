"""Games kept on disk: surviving a restart, finished games' records, and stats."""

import gzip
import json
import random

import pytest
from fastapi.testclient import TestClient

from aggervation.web import settings
from aggervation.web import server, store
from aggervation.web.admin import admin_app
from aggervation.web.manager import RoomManager
from aggervation.web.rooms import Room
from aggervation.web.settings import LOBBY, OVER, PLAYING

KEY = "test-admin-key"
H = {"X-Admin-Key": KEY}


@pytest.fixture(autouse=True)
def no_hand_pause(monkeypatch):
    monkeypatch.setattr(settings, "HAND_PAUSE", 0.0)


def new_room(manager=None, name="Kelly", seed=1):
    manager = manager or RoomManager()
    room = manager.create("host", name)
    room.rng = random.Random(seed)
    room.join("host", name)
    return manager, room


def play_turns(room, n):
    for _ in range(n):
        if room.phase != PLAYING:
            return
        room.play_computer_turn()


def play_to_the_end(room):
    play_turns(room, 5000)
    assert room.phase == OVER


def round_trip(room, now=100.0):
    return Room.from_state(json.loads(json.dumps(room.to_state())), now=now)


# --- Saving and loading a room ---

def test_hard_mode_is_kept_and_old_saves_default_to_easy():
    _, room = new_room()
    room.set_hard("host", True)
    room.start("host")
    assert round_trip(room).hard is True
    state = json.loads(json.dumps(room.to_state()))
    del state["hard"]  # saved before Hard Mode existed
    assert Room.from_state(state, now=1.0).hard is False


def test_room_comes_back_as_it_was():
    _, room = new_room()
    room.start("host")
    play_turns(room, 30)
    back = round_trip(room)
    assert back.code == room.code and back.host_token == "host"
    assert back.phase == PLAYING and back.turn_seq == room.turn_seq
    assert back.game.to_state() == room.game.to_state()
    assert back.computers == room.computers and back.holder("RED").token == "host"
    assert back.game_id == room.game_id and not back.archived
    # Everyone's away until their page reconnects; the game carries on from there.
    assert not back.anyone_here() and back.nobody_since == 100.0
    back.join("host", "Kelly")
    play_turns(back, 5)
    assert back.game.history != room.game.history


def test_waiting_room_comes_back():
    _, room = new_room()
    room.set_partners("host", False)
    back = round_trip(room)
    assert back.phase == LOBBY and back.game is None and not back.partners
    assert back.holder("RED").name == "Kelly"


def test_laid_card_is_kept():
    _, room = new_room(seed=3)
    room.start("host")
    for _ in range(200):  # until it's the person's turn with a card they can lay
        game = room.game
        if room._current_color() == "RED" and not game.skip_pending and not game.deal_pending:
            idx = next((i for i, c in enumerate(game.current_player.hand) if game.can_play(c)), None)
            if idx is not None:
                room.lay("host", idx, room.turn_seq)
                break
        room.play_computer_turn()
    assert room.laid is not None
    assert round_trip(room).laid == room.laid


def test_bad_saved_games_are_skipped():
    manager, room = new_room()
    good = room.to_state()
    broken = {**good, "code": "ABCD-EFGH", "phase": "nonsense"}
    fresh = RoomManager()
    assert fresh.load([good, broken, {"version": 99, "code": "WXYZ-2345"}]) == ["ABCD-EFGH", "WXYZ-2345"]
    assert list(fresh.rooms) == [room.code]


def test_only_changed_rooms_are_saved():
    manager, room = new_room()
    assert [s["code"] for s in manager.take_changed()] == [room.code]
    assert manager.take_changed() == []
    room.sit("host", "BLUE")
    assert len(manager.take_changed()) == 1
    assert len(manager.take_changed(everything=True)) == 1


# --- Finished games ---

def test_a_won_game_is_recorded():
    manager, room = new_room()
    room.start("host")
    play_to_the_end(room)
    [record] = manager.take_finished()
    assert record["outcome"] == "won" and record["mode"] == "single" and record["humans"] == 1
    assert record["winners"] == [p.color for p in room.game.winners()]
    assert record["humans_won"] == ("RED" in record["winners"])
    assert record["seats"]["RED"] == {"kind": "human", "name": "Kelly"}
    assert record["plays"] > 0 and record["game"]["history"]
    assert "host" not in json.dumps({k: v for k, v in record.items() if k != "game"})  # no tokens
    assert manager.take_finished() == []
    # Back to the waiting room and done: no second record.
    room.back_to_lobby("host")
    assert manager.take_finished() == []


def test_abandoned_game_is_recorded_but_not_an_unstarted_one():
    manager, room = new_room()
    room.start("host")
    play_turns(room, 10)
    _, lobby = new_room(manager, name="Sam")
    for r in (room, lobby):
        r.leave("host")
    removed = manager.cleanup(now=10**9)
    assert set(removed) == {room.code, lobby.code}
    assert manager.take_finished() == []  # saved for a week first, in case they want it back
    manager.expire_saved(wall=10**12)
    [record] = manager.take_finished()
    assert record["outcome"] == "abandoned" and record["code"] == room.code and record["winners"] == []


def test_multiplayer_and_stats():
    manager, room = new_room()
    room.join("guest", "Sam")
    room.start("host")
    play_to_the_end(room)
    _, solo = new_room(manager, name="Kelly", seed=2)
    solo.start("host")
    play_turns(solo, 10)
    solo.leave("host")
    room.leave("host")
    room.leave("guest")
    manager.cleanup(now=10**9)
    manager.expire_saved(wall=10**12)  # the half-played game was saved; a week on, it's abandoned
    records = manager.take_finished()
    assert sorted(r["mode"] for r in records) == ["multi", "single"]
    store.archive(records)

    summaries = store.read_index()
    assert len(summaries) == 2 and all("game" not in s for s in summaries)
    st = store.stats(summaries, in_progress=3)
    assert st["games"] == 2 and st["in_progress"] == 3
    assert st["outcomes"] == {"won": 1, "abandoned": 1, "replaced": 0}
    assert st["by_mode"]["multi"]["finished"] == 1 and st["by_mode"]["single"]["abandoned"] == 1
    assert sum(st["wins_by_color"].values()) == len(room.game.winners())
    kelly = next(p for p in st["players"] if p["name"] == "Kelly")
    assert kelly["games"] == 2 and kelly["finished"] == 1
    # The finished game had people and computers, with the default bot.
    assert st["levels"]["easy"]["finished"] == 1 and st["levels"]["hard"]["finished"] == 0


def test_stats_by_computer_level():
    def line(hard, humans_won, mode="single"):
        seats = {"RED": {"kind": "human", "name": "Kelly"}, "GREEN": {"kind": "computer", "name": "Computer"}}
        return {"outcome": "won", "mode": mode, "hard": hard, "humans_won": humans_won, "seats": seats}

    st = store.stats([line(True, True), line(True, False), line(False, True), line(None, False, "computers")])
    assert st["levels"] == {"easy": {"finished": 1, "humans_won": 1}, "hard": {"finished": 2, "humans_won": 1}}


# --- On disk, through the server ---

def test_games_survive_a_server_restart(games_in_tmp):
    server.manager.rooms.clear()
    with TestClient(server.app) as c:
        code = c.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
        with c.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as ws:
            ws.receive_json()
            ws.send_json({"type": "start"})
            assert ws.receive_json()["phase"] == PLAYING
        before = server.manager.rooms[code].game.to_state()
    # Stopping the server saved it.
    assert (games_in_tmp / "active" / f"{code}.json").is_file()
    server.manager.rooms.clear()
    with TestClient(server.app) as c:
        assert server.manager.rooms[code].game.to_state() == before
        with c.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as ws:
            state = ws.receive_json()
            assert state["phase"] == PLAYING and state["you"]["seat"] == "RED"
    server.manager.rooms.clear()


def test_unreadable_saved_game_is_put_aside(games_in_tmp):
    folder = games_in_tmp / "active"
    folder.mkdir(parents=True)
    (folder / "ABCD-EFGH.json").write_text("{not json")
    server.manager.rooms.clear()
    with TestClient(server.app):
        assert server.manager.rooms == {}
    assert (folder / "ABCD-EFGH.bad").is_file()
    server.manager.rooms.clear()


def test_removed_games_files_are_deleted(games_in_tmp):
    store.save_active([{"code": "ABCD-EFGH"}])
    assert (games_in_tmp / "active" / "ABCD-EFGH.json").is_file()
    store.remove_active(["ABCD-EFGH", "../etc"])
    assert not (games_in_tmp / "active" / "ABCD-EFGH.json").exists()


# --- The admin portal ---

@pytest.fixture
def admin(monkeypatch):
    monkeypatch.setenv("AGGRAVATION_ADMIN_KEY", KEY)
    server.manager.rooms.clear()
    with TestClient(admin_app) as c:
        yield c
    server.manager.rooms.clear()


@pytest.mark.parametrize("path", ["/api/history", "/api/history/x", "/api/stats"])
def test_history_needs_the_key(admin, path):
    assert admin.get(path).status_code == 401


def test_admin_lists_and_replays_finished_games(admin):
    manager, room = new_room(server.manager)
    room.start("host")
    play_to_the_end(room)
    store.archive(manager.take_finished())

    listing = admin.get("/api/history", headers=H).json()
    assert listing["total"] == 1
    [summary] = listing["games"]
    assert summary["outcome"] == "won" and "game" not in summary
    full = admin.get(f"/api/history/{summary['id']}", headers=H).json()
    assert full["game"]["history"]
    assert admin.get("/api/history/..%2Fsecrets", headers=H).status_code == 404
    assert admin.get("/api/history/20990101-000000-ABCD-EFGH-abcdef", headers=H).status_code == 404

    st = admin.get("/api/stats", headers=H).json()
    assert st["games"] == 1 and st["outcomes"]["won"] == 1 and st["in_progress"] == 0


def test_finished_games_are_gzipped_and_older_plain_ones_still_replay(admin):
    manager, room = new_room(server.manager)
    room.start("host")
    play_to_the_end(room)
    store.archive(manager.take_finished())
    [summary] = admin.get("/api/history", headers=H).json()["games"]
    zipped = store.finished_path(summary["id"])
    assert zipped.name == f"{summary['id']}.json.gz"
    expected = admin.get(f"/api/history/{summary['id']}", headers=H).json()
    assert expected["game"]["history"]

    plain = zipped.with_name(f"{summary['id']}.json")  # as saved before gzipping started
    plain.write_bytes(gzip.decompress(zipped.read_bytes()))
    zipped.unlink()
    assert admin.get(f"/api/history/{summary['id']}", headers=H).json() == expected

    plain.unlink()

    # A damaged file is treated as missing, not a server error: a bad header, damaged data behind
    # a good header, or a file cut off partway.
    good = gzip.compress(json.dumps(expected).encode())
    for damaged in (b"not gzip", good[:10] + bytes(b ^ 0xFF for b in good[10:40]) + good[40:], good[:-20]):
        zipped.write_bytes(damaged)
        assert admin.get(f"/api/history/{summary['id']}", headers=H).status_code == 404
