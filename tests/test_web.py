"""Online play: room codes, the waiting room, turns, and the live connection."""

import json
import random
import re

import pytest
from fastapi.testclient import TestClient

from aggervation import hard_bot
from aggervation.boards import ALL_COLORS, BOARD_4
from aggervation.cards import Card
from aggervation.game import Game
from aggervation.models import PegPos
from aggervation.rules import position_after
from aggervation.web import settings
from aggervation.web.manager import RoomManager
from aggervation.web.rooms import Room, RoomError, new_code, normalize_code
from aggervation.web.server import app, manager
from aggervation.web.settings import LOBBY, OVER, PLAYING

PLAYER_ORDER = list(BOARD_4.order)
CODE_RE = re.compile(r"^[A-HJKMNP-Z2-9]{4}-[A-HJKMNP-Z2-9]{4}$")


@pytest.fixture(autouse=True)
def no_hand_pause(monkeypatch):
    """Most tests play straight through; the pause after a hand has its own tests."""
    monkeypatch.setattr(settings, "HAND_PAUSE", 0.0)


# --- Codes ---

def test_codes_look_like_xu8r_d4fg():
    rng = random.Random(1)
    codes = {new_code(set(), rng) for _ in range(200)}
    assert all(CODE_RE.match(c) for c in codes)
    assert not any(ch in c for c in codes for ch in "IL01O")


def test_codes_are_unique():
    rng = random.Random(2)
    taken: set[str] = set()
    for _ in range(500):
        taken.add(new_code(taken, rng))
    assert len(taken) == 500


@pytest.mark.parametrize("text", ["XU8R-D4FG", "xu8rd4fg", " xu8r d4fg ", "XU8R_D4FG"])
def test_code_entry_is_forgiving(text):
    assert normalize_code(text) == "XU8R-D4FG"


def test_bad_codes_rejected():
    assert normalize_code("XU8R-D4F") is None
    assert normalize_code("") is None


# --- Waiting room ---

def make_room() -> Room:
    mgr = RoomManager()
    room = mgr.create("host", "Kelly")
    room.join("host", "Kelly")  # their page connects
    return room


def test_host_sits_first_and_friends_fill_seats():
    room = make_room()
    for i, name in enumerate(["Ann", "Bo", "Cy"]):
        room.join(f"t{i}", name)
    seats = {c: room.holder(c).name for c in ("RED", "GREEN", "BLUE", "YELLOW")}
    assert seats == {"RED": "Kelly", "GREEN": "Ann", "BLUE": "Bo", "YELLOW": "Cy"}
    room.join("t9", "Dee")
    assert room.members["t9"].seat is None  # table full: watching


def test_change_seats():
    room = make_room()
    room.join("a", "Ann")  # GREEN
    room.sit("a", "YELLOW")
    assert room.members["a"].seat == "YELLOW"
    with pytest.raises(RoomError):
        room.sit("a", "RED")  # host is there


def test_only_host_can_start_and_empty_seats_become_computers():
    room = make_room()
    room.join("a", "Ann")
    with pytest.raises(RoomError):
        room.start("a")
    room.start("host")
    assert room.phase == PLAYING
    assert room.computers == {"BLUE", "YELLOW"}


def test_host_can_add_and_remove_computers():
    room = make_room()
    room.set_computer("host", "BLUE", True)
    assert room.seat_kind("BLUE") == "computer"
    room.set_computer("host", "BLUE", False)
    assert room.seat_kind("BLUE") == "empty"


def test_cannot_put_computer_on_connected_player():
    room = make_room()
    room.join("a", "Ann")
    with pytest.raises(RoomError):
        room.set_computer("host", "GREEN", True)
    room.leave("a")
    room.set_computer("host", "GREEN", True)  # disconnected: allowed
    assert room.members["a"].seat is None


def test_rejoining_keeps_your_seat():
    room = make_room()
    room.join("a", "Ann")
    room.leave("a")
    room.join("a", "Ann")
    assert room.members["a"].seat == "GREEN"


def test_game_maker_stays_host_when_their_connection_drops():
    room = make_room()
    room.leave("host")  # e.g. switched apps to send the invite link
    room.join("a", "Ann")  # a friend joins meanwhile
    assert room.acting_host() == "host" and room.view("a")["you"]["host"] is False
    with pytest.raises(RoomError):
        room.start("a")
    room.join("host", "Kelly")
    assert room.view("host")["you"]["host"] and room.view("host")["seats"]["RED"]["host"]
    room.start("host")


def test_someone_stands_in_only_if_the_host_is_gone_a_long_time():
    room = make_room()
    room.join("a", "Ann")
    room.join("b", "Bo")
    room.leave("host")
    away = room.members["host"].disconnected_at
    assert room.acting_host(now=away + settings.HOST_AWAY_LIMIT - 1) == "host"
    assert room.acting_host(now=away + settings.HOST_AWAY_LIMIT + 1) == "a"  # in the game longest
    assert room.host_changed(now=away) is False  # first look: nothing to announce
    assert room.host_changed(now=away + settings.HOST_AWAY_LIMIT + 1) is True
    assert room.host_changed(now=away + settings.HOST_AWAY_LIMIT + 2) is False
    room.join("host", "Kelly")  # back: host again straight away
    assert room.acting_host(now=away + 10_000) == "host"
    assert room.host_changed() is True


def test_partners_setting_carries_into_game():
    room = make_room()
    room.set_partners("host", False)
    room.start("host")
    assert room.game.partners is False


def test_hard_mode_is_off_by_default_and_only_the_host_sets_it():
    room = make_room()
    room.join("a", "Ann")
    assert room.hard is False and room.view("a")["hard"] is False
    with pytest.raises(RoomError):
        room.set_hard("a", True)
    room.set_hard("host", True)
    assert room.view("a")["hard"] is True
    assert room.view("a")["seats"]["BLUE"]["kind"] == "empty"
    room.start("host")
    assert room.view("a")["seats"]["BLUE"]["name"] == "Computer (Hard)"
    with pytest.raises(RoomError):
        room.set_hard("host", False)  # only in the waiting room


def test_hard_mode_computers_use_the_hard_bot(monkeypatch):
    from aggervation import bot, hard_bot

    used = []
    for mod, name in ((bot, "easy"), (hard_bot, "hard")):
        real = mod.choose_play
        monkeypatch.setattr(mod, "choose_play", lambda *a, _r=real, _n=name: used.append(_n) or _r(*a))
    room = make_room()
    room.set_hard("host", True)
    room.rng = random.Random(4)
    room.start("host")
    room.play_computer_turn()
    room.hard = False  # can't be changed mid-game; set directly to check the other bot
    room.play_computer_turn()
    assert used == ["hard", "easy"]


# --- Playing ---

def started_room(humans=("host", "a", "b", "c")) -> Room:
    room = make_room()
    for t in humans[1:]:
        room.join(t, t)
    room.rng = random.Random(4)
    room.start("host")
    return room


def token_for(room: Room, color: str) -> str:
    return room.holder(color).token


def play_first_legal(room: Room) -> None:
    game = room.game
    color = game.current_player.color
    token = token_for(room, color)
    if game.skip_pending:
        room.play(token, 0, None, room.turn_seq)
        return
    for i, card in enumerate(game.current_player.hand):
        if game.legal_moves(card):
            room.play(token, i, 0, room.turn_seq)
            return
    raise AssertionError("current player should have a move")


def test_only_current_player_can_play():
    room = started_room()
    current = room.game.current_player.color
    other = next(c for c in ("RED", "GREEN", "BLUE", "YELLOW") if c != current)
    with pytest.raises(RoomError):
        room.play(token_for(room, other), 0, 0, room.turn_seq)


def test_stale_play_rejected():
    room = started_room()
    with pytest.raises(RoomError):
        room.play(token_for(room, room.game.current_player.color), 0, 0, room.turn_seq - 1)


def test_players_only_see_their_own_cards():
    room = started_room()
    view = room.view("a")  # GREEN
    assert len(view["game"]["hand"]) == len(room.game.player("GREEN").hand)
    assert "hand" not in view["game"]["players"]["RED"]
    assert view["game"]["players"]["RED"]["cards"] == len(room.game.player("RED").hand)


def test_current_player_gets_their_moves():
    room = started_room()
    current = room.game.current_player.color
    mine = room.view(token_for(room, current))["game"]
    theirs = room.view(token_for(room, "RED" if current != "RED" else "GREEN"))["game"]
    assert mine["moves"] is not None and len(mine["moves"]) == len(mine["hand"])
    assert theirs["moves"] is None


def seven_room():
    """RED to play a 7, with two pegs out (holes 10 and 30)."""
    room = started_room()
    game = room.game
    game.current_idx, game.skip_pending = 0, False
    game.folded.clear()
    game.player("RED").hand = [Card("7", "H"), Card("2", "S")]
    for num, t in ((0, 10), (1, 30)):
        peg = game.player("RED").pegs[num]
        peg.travelled, peg.pos, peg.blocking = t, position_after("RED", t, BOARD_4), False
    room.turn_seq += 1
    return room, game


def test_sevens_are_chosen_piece_by_piece():
    room, game = seven_room()
    view = room.view("host")["game"]
    assert view["moves"][0] == [] and view["playable"] == [True, True]

    segs = []
    for num, steps in ((0, 2), (1, 3), (0, 2)):  # peg 1 moves twice
        answer = room.seven("host", 0, segs, room.turn_seq)
        choice = next(c for c in answer["choices"] if (c["color"], c["num"], c["steps"]) == ("RED", num, steps))
        segs = choice["segments"]
    answer = room.seven("host", 0, segs, room.turn_seq)
    assert answer["left"] == 0
    red0 = next(p for p in answer["pegs"] if (p["color"], p["num"]) == ("RED", 0))
    assert red0["index"] == 14
    # Take 1 back off peg 1, then put it on peg 2 instead.
    back = next(c for c in answer["choices"] if (c["num"], c["steps"]) == (0, -1))
    assert back["segments"] == [["RED", 0, 2], ["RED", 1, 3], ["RED", 0, 1]]

    room.play("host", 0, None, room.turn_seq, seven=segs)
    assert game.player("RED").pegs[0].travelled == 14
    assert game.player("RED").pegs[1].travelled == 33


def test_seven_playable_after_swap_onto_green_start():
    """From a real game: Green swapped Red's peg onto Green's start (24); Red has another on 25."""
    room, game = seven_room()
    for num, hole in ((0, 25), (2, 24)):
        peg = game.player("RED").pegs[num]
        peg.pos, peg.travelled, peg.blocking = position_after("RED", hole, BOARD_4), hole, False
    peg = game.player("RED").pegs[1]
    peg.pos, peg.travelled = PegPos.base(1), 0
    green = game.player("GREEN").pegs[2]
    green.pos, green.travelled, green.blocking = position_after("GREEN", 72, BOARD_4), 72, False  # Red's start
    view = room.view("host")["game"]
    assert view["playable"][0] is True
    nums = {c["num"] for c in room.seven("host", 0, [], room.turn_seq)["choices"]}
    assert nums == {0, 2}


def test_bad_or_unfinished_sevens_rejected():
    room, _ = seven_room()
    with pytest.raises(RoomError):
        room.seven("host", 0, [["RED", 0, 9]], room.turn_seq)  # more than 7
    with pytest.raises(RoomError):
        room.seven("host", 0, [["RED", 9, 1]], room.turn_seq)  # no such peg
    with pytest.raises(RoomError):
        room.seven("host", 1, [], room.turn_seq)  # that's the 2
    with pytest.raises(RoomError):
        room.play("host", 0, None, room.turn_seq, seven=[["RED", 0, 3]])  # only 3 of 7
    with pytest.raises(RoomError):
        room.seven(token_for(room, "GREEN"), 0, [], room.turn_seq)  # not their turn


def test_humans_play_a_full_game_through_the_room():
    room = started_room()
    for _ in range(5000):
        if room.phase == OVER:
            break
        play_first_legal(room)
    assert room.phase == OVER
    room.back_to_lobby("host")
    assert room.phase == LOBBY and room.game is None


def finished_room() -> Room:
    room = started_room()
    while room.phase != OVER:
        play_first_legal(room)
    return room


def test_play_again_starts_a_new_game_with_the_same_seats():
    room = finished_room()
    seats = {c: room.seat_kind(c) for c in PLAYER_ORDER}
    old = room.game
    with pytest.raises(RoomError):
        room.play_again("a")  # only the host
    room.play_again("host")
    assert room.phase == PLAYING and room.game is not old and not room.game.winners()
    assert {c: room.seat_kind(c) for c in PLAYER_ORDER} == seats
    with pytest.raises(RoomError):
        room.play_again("host")  # not while it's being played


def test_quitting_frees_the_seat_but_not_mid_game():
    room = started_room()
    with pytest.raises(RoomError):
        room.quit("a")
    while room.phase != OVER:
        play_first_legal(room)
    seat = room.members["a"].seat
    room.quit("a")
    assert "a" not in room.members and room.seat_kind(seat) == "empty"
    with pytest.raises(RoomError):
        room.quit("host")  # the host closes the game instead


def test_last_one_quitting_still_lets_the_game_be_removed():
    room = make_room()
    room.join("ann", "Ann")
    room.leave("host")
    room.quit("ann")
    # A second over, here and below: adding and taking away a clock time can round to just under the exact limit.
    assert room.abandoned(now=room.nobody_since + settings.ABANDON_AFTER + 1)


def test_only_the_host_closes_a_game_and_not_mid_game():
    mgr = RoomManager()
    room = mgr.create("host", "Kelly")
    room.join("host", "Kelly")
    for t in ("ann", "b", "c"):
        room.join(t, t)
    room.rng = random.Random(4)
    with pytest.raises(RoomError):
        mgr.close(room.code, "ann")
    room.start("host")
    with pytest.raises(RoomError):
        mgr.close(room.code, "host")
    while room.phase != OVER:
        play_first_legal(room)
    mgr.close(room.code, "host")
    assert room.code not in mgr.rooms
    assert "closed" in mgr.why_ended(room.code)
    assert [r["outcome"] for r in mgr.take_finished()] == ["won"]  # its record is kept


def test_computer_plays_its_turn_after_a_pause(monkeypatch):
    room = started_room(humans=("host",))
    # Find a computer's turn.
    while room.game.current_player.color == "RED":
        play_first_legal(room)
    room.just_dealt = False  # not timing the deal here (see test_pause_after_a_hand_shows_its_cards)
    assert not room.computer_should_play(now=room.last_change)  # too soon
    assert room.computer_should_play(now=room.last_change + settings.BOT_DELAY)
    seq = room.turn_seq
    room.play_computer_turn()
    assert room.turn_seq == seq + 1


def test_disconnected_players_turn_is_covered_after_grace():
    room = started_room()
    color = room.game.current_player.color
    room.leave(token_for(room, color))
    now = room.last_change
    assert not room.computer_should_play(now=now + settings.BOT_DELAY)
    assert room.computer_should_play(now=now + settings.DISCONNECT_GRACE + 1)


# --- Abandoned games are removed ---

def test_game_everyone_left_is_removed_after_15_minutes():
    mgr = RoomManager()
    room = mgr.create("host", "Kelly")
    room.join("host", "Kelly")
    room.join("a", "Ann")
    room.start("host")
    room.leave("host")
    room.leave("a")
    gone = room.nobody_since
    assert settings.ABANDON_AFTER == 15 * 60
    assert mgr.cleanup(now=gone + settings.ABANDON_AFTER - 1) == []  # still waiting for them
    assert mgr.cleanup(now=gone + settings.ABANDON_AFTER + 1) == [room.code]
    assert room.code not in mgr.rooms and mgr.get(room.code) is None
    assert "everyone had left" in mgr.why_ended(room.code)


def test_anyone_coming_back_keeps_the_game():
    mgr = RoomManager()
    room = mgr.create("host", "Kelly")
    room.join("host", "Kelly")
    room.leave("host")
    gone = room.nobody_since
    room.join("host", "Kelly")  # back after 10 minutes
    assert room.nobody_since is None
    assert mgr.cleanup(now=gone + settings.ABANDON_AFTER + 1) == []
    room.leave("host")  # the 15 minutes start again from now
    again = room.nobody_since
    assert not room.abandoned(now=again + settings.ABANDON_AFTER - 1)
    assert room.abandoned(now=again + settings.ABANDON_AFTER + 1)


def test_one_person_still_here_keeps_the_game():
    mgr = RoomManager()
    room = mgr.create("host", "Kelly")
    room.join("host", "Kelly")
    room.join("a", "Ann")
    room.leave("host")
    room.say("a", "still here")  # someone doing something
    assert mgr.cleanup(now=room.last_change + 2 * settings.ABANDON_AFTER) == []


def test_game_nobody_plays_in_for_an_hour_is_removed_even_with_pages_open():
    mgr = RoomManager()
    room = mgr.create("host", "Kelly")
    room.join("host", "Kelly")
    room.join("a", "Ann")
    room.start("host")
    room.play_computer_turn()  # someone has laid a card, so it's worth keeping
    started = room.last_human
    assert settings.IDLE_AFTER == 60 * 60
    room.leave("a")
    room.join("a", "Ann")  # a page reconnecting by itself isn't someone playing
    assert room.last_human == started
    assert mgr.cleanup(now=started + settings.IDLE_AFTER - 1) == []
    # A second over, not the exact hour: adding and taking away a clock time can round to just under it.
    assert mgr.cleanup(now=started + settings.IDLE_AFTER + 1) == [room.code]
    assert "nobody had played" in mgr.why_ended(room.code)
    assert room.code in mgr.saved  # partway through: kept for its players to restore


def test_playing_keeps_the_game():
    mgr = RoomManager()
    room = mgr.create("host", "Kelly")
    room.join("host", "Kelly")
    room.computers.update(c for c in PLAYER_ORDER if c != room.members["host"].seat)
    room.rng = random.Random(1)  # a deal where nobody jacks the host first (or they'd have no move to make)
    room.start("host")
    room.end_review(now=10**12)
    room.last_human -= settings.IDLE_AFTER - 5  # nearly an hour since anyone did anything
    before = room.last_human
    while room._current_color() != room.members["host"].seat:
        room.play_computer_turn()
    assert room.last_human == before  # computers playing doesn't count
    card = next(i for i, c in enumerate(room.game.current_player.hand) if room.game.can_play(c))
    room.play("host", card, 0, room.turn_seq)
    assert not room.idle()
    assert mgr.cleanup() == []


def test_game_whose_page_never_opened_is_removed():
    mgr = RoomManager()
    room = mgr.create("host", "Kelly")  # made, but the page never connected
    assert not room.anyone_here()
    assert mgr.cleanup(now=room.nobody_since + settings.ABANDON_AFTER + 1) == [room.code]


def test_computers_wait_while_nobody_is_here():
    room = started_room()
    for m in list(room.members.values()):
        room.leave(m.token)
    room.computers.update(PLAYER_ORDER)
    assert not room.computer_should_play(now=room.last_change + 3600)


def test_returning_player_told_the_game_ended(client):
    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    room = manager.rooms[code]
    manager.cleanup(now=room.nobody_since + settings.ABANDON_AFTER + 1)
    assert "everyone had left" in client.get(f"/api/rooms/{code}").json()["detail"]
    with client.websocket_connect(f"/ws/{code}?token=host") as ws:
        msg = ws.receive_json()
    assert msg["fatal"] and "everyone had left" in msg["message"]


# --- Games that time out partway through are saved ---

def timed_out(mgr=None, humans=("host", "a"), wall=1000.0):
    """A game two people were playing, removed because everyone left."""
    mgr = mgr or RoomManager()
    room = mgr.create("host", "Kelly")
    for t in humans:
        room.join(t, t)
    room.rng = random.Random(4)
    room.start("host")
    for _ in range(6):
        room.play_computer_turn()
    for t in humans:
        room.leave(t)
    assert mgr.cleanup(now=room.nobody_since + settings.ABANDON_AFTER + 1, wall=wall) == [room.code]
    return mgr, room


def test_timed_out_game_is_saved_not_recorded():
    mgr, room = timed_out()
    assert room.code not in mgr.rooms and mgr.is_saved(room.code)
    assert mgr.take_finished() == []  # not abandoned yet: someone may want it back
    assert mgr.why_ended(room.code) == f"Game {room.code} was saved because everyone had left for 15 minutes"
    [offer] = mgr.saved_for("a")
    seat = room.members["a"].seat
    assert offer["code"] == room.code and offer["seat"] == seat
    assert {p["color"] for p in offer["players"]} == set(PLAYER_ORDER)  # the rest are computers
    assert set(offer) == {"code", "saved_at", "why", "seat", "players"}  # no one's token
    assert all(set(p) == {"color", "name", "home"} for p in offer["players"])
    assert mgr.saved_for("stranger") == []
    assert room.code not in {new_code(set(mgr.rooms) | set(mgr.ended) | set(mgr.saved)) for _ in range(50)}


def test_a_game_nobody_played_a_card_in_is_not_kept():
    mgr = RoomManager()
    room = mgr.create("host", "Kelly")
    room.join("host", "Kelly")
    room.start("host")
    room.leave("host")
    assert mgr.cleanup(now=room.nobody_since + settings.ABANDON_AFTER + 1) == [room.code]
    assert not mgr.saved and mgr.take_finished() == []
    assert "ended" in mgr.why_ended(room.code)


def test_a_game_with_a_bug_report_is_kept_even_with_no_plays():
    mgr = RoomManager()
    room = mgr.create("host", "Kelly")
    room.join("host", "Kelly")
    room.start("host")
    room.bug_report("host", "Everyone folded")
    room = mgr.rooms[room.code] = Room.from_state(json.loads(json.dumps(room.to_state())))  # a restart remembers it
    assert mgr.cleanup(now=10**9) == [room.code]
    assert room.code in mgr.saved
    mgr.expire_saved(wall=10**12)
    [record] = mgr.take_finished()
    assert record["plays"] == 0 and record["code"] == room.code


def test_restoring_brings_back_the_same_game_for_everyone():
    mgr, room = timed_out()
    before = room.game.to_state()
    back = mgr.restore_saved(room.code.lower(), "a", now=5000.0)
    assert mgr.rooms[room.code] is back and back.phase == PLAYING
    assert back.game.to_state()["players"] == before["players"]
    assert {t: m.seat for t, m in back.members.items()} == {t: m.seat for t, m in room.members.items()}
    assert not mgr.is_saved(room.code) and mgr.why_ended(room.code) is None
    assert mgr.saved_for("host") == []
    assert back.dirty  # written to active/ at the next save
    assert mgr.restore_saved(room.code, "host") is back  # a second player pressing Restore too
    with pytest.raises(RoomError):
        mgr.restore_saved(room.code, "stranger")
    back.join("a", "a")  # the abandon clock runs again as usual
    assert mgr.cleanup(now=5000.0 + settings.ABANDON_AFTER) == []


def test_saved_game_ends_when_every_player_starts_a_new_one():
    mgr, room = timed_out()
    mgr.decline_saved(room.code, "a")
    assert mgr.saved_for("a") == [] and mgr.saved_for("host")  # still offered to the other player
    assert mgr.take_finished() == []
    mgr.decline_saved(room.code, "host")
    assert not mgr.is_saved(room.code)
    [record] = mgr.take_finished()
    assert record["outcome"] == "abandoned" and record["code"] == room.code


def test_saved_game_is_kept_for_a_week():
    assert settings.KEEP_SAVED == 7 * 24 * 3600
    mgr, room = timed_out(wall=1000.0)
    assert mgr.expire_saved(wall=1000.0 + settings.KEEP_SAVED - 1) == []
    mgr.cleanup(wall=1000.0 + settings.KEEP_SAVED)
    assert not mgr.is_saved(room.code)
    [record] = mgr.take_finished()
    assert record["outcome"] == "abandoned"


def test_waiting_room_and_computer_only_games_are_not_saved():
    mgr = RoomManager()
    lobby = mgr.create("host", "Kelly")
    mgr.cleanup(now=lobby.nobody_since + settings.ABANDON_AFTER + 1)
    assert not mgr.saved and "ended" in mgr.why_ended(lobby.code)

    bots = mgr.create("host", "Kelly")
    bots.join("host", "Kelly")
    bots.computers.update(PLAYER_ORDER)
    bots.members["host"].seat = None
    bots.start("host")
    bots.play_computer_turn()
    bots.leave("host")
    mgr.cleanup(now=bots.nobody_since + settings.ABANDON_AFTER + 1)
    assert not mgr.saved and [r["outcome"] for r in mgr.take_finished()] == ["abandoned"]


def test_saved_games_survive_a_restart(tmp_path, monkeypatch):
    from aggervation.web import store
    monkeypatch.setenv("AGGRAVATION_GAMES_DIR", str(tmp_path))
    mgr, room = timed_out()
    mgr.decline_saved(room.code, "host")
    saved, removed = mgr.take_saved_changes()
    store.save_saved(saved)
    assert (tmp_path / "saved" / f"{room.code}.json").is_file()
    (tmp_path / "saved" / "ZZZZ-ZZZZ.json").write_text("{nope")

    again = RoomManager()
    assert again.load_saved(store.load_saved()) == []
    assert (tmp_path / "saved" / "ZZZZ-ZZZZ.bad").is_file()
    assert again.saved_for("host") == [] and again.saved_for("a")[0]["code"] == room.code
    again.restore_saved(room.code, "a")
    _, removed = again.take_saved_changes()
    store.remove_saved(removed)
    assert not (tmp_path / "saved" / f"{room.code}.json").exists()


# --- Over the wire ---

@pytest.fixture
def client():
    manager.rooms.clear()
    manager.saved.clear()
    with TestClient(app) as c:
        yield c


def test_ping_gets_a_pong_and_counts_as_nobody_acting(client):
    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as ws:
        ws.receive_json()
        room = manager.rooms[code]
        before = room.last_human
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}
    assert room.last_human == before  # an open tab alone doesn't keep a game going


def test_restoring_a_saved_game_over_the_wire(client):
    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as ws:
        ws.receive_json()
        ws.send_json({"type": "start"})
        assert ws.receive_json()["phase"] == "playing"
    room = manager.rooms[code]
    room.play_computer_turn()
    manager.cleanup(now=room.nobody_since + settings.ABANDON_AFTER + 1)
    with client.websocket_connect(f"/ws/{code}?token=host") as ws:
        msg = ws.receive_json()
    assert msg["fatal"] and msg["saved"] and "was saved" in msg["message"]

    assert client.post("/api/saved", json={"token": "ann"}).json() == {"games": []}
    [game] = client.post("/api/saved", json={"token": "host"}).json()["games"]
    assert game["code"] == code and game["why"] == "everyone had left for 15 minutes"
    assert client.post("/api/saved/restore", json={"token": "ann", "code": code}).status_code == 404
    assert client.post("/api/saved/restore", json={"token": "host", "code": code}).json() == {"code": code}
    with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as ws:
        state = ws.receive_json()
    assert state["phase"] == "playing" and state["code"] == code


def test_declining_a_saved_game_over_the_wire(client):
    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    room = manager.rooms[code]
    room.join("host", "Kelly")
    room.start("host")
    room.play_computer_turn()
    room.leave("host")
    manager.cleanup(now=room.nobody_since + settings.ABANDON_AFTER + 1)
    assert client.post("/api/saved/decline", json={"token": "host", "code": code}).json() == {"ok": True}
    assert client.post("/api/saved", json={"token": "host"}).json() == {"games": []}
    assert "ended" not in client.get(f"/api/rooms/{code}").json()["detail"]  # it says it was saved


def test_pages_and_layout_served(client):
    assert client.get("/").status_code == 200
    assert "AGGRAVATION" in client.get("/g/XU8R-D4FG").text
    layout = client.get("/api/layout").json()
    assert len(layout["track"]) == 96


def test_create_join_and_start_over_websockets(client):
    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    assert CODE_RE.match(code)
    assert client.get(f"/api/rooms/{code.lower().replace('-', '')}").json()["code"] == code
    assert client.get("/api/rooms/AAAA-AAAA").status_code == 404

    with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as host, \
            client.websocket_connect(f"/ws/{code}?token=ann&name=Ann") as ann:
        state = host.receive_json()
        assert state["phase"] == "lobby" and state["you"]["host"]
        # Ann joining makes both receive updates; drain until Ann is seated.
        while True:
            s = ann.receive_json()
            if s["you"]["seat"]:
                break
        assert s["you"]["seat"] == "GREEN" and not s["you"]["host"]

        ann.send_json({"type": "start"})
        err = ann.receive_json()
        assert err["type"] == "error" and "host" in err["message"]

        host.send_json({"type": "start"})
        while True:
            s = ann.receive_json()
            if s["type"] == "state" and s["phase"] == "playing":
                break
        game = s["game"]
        # Ann sees her own cards (none if she couldn't move and folded straight away).
        assert len(game["hand"]) == game["players"]["GREEN"]["cards"]
        assert game["players"]["GREEN"]["cards"] == 5 or game["players"]["GREEN"]["folded"]
        assert s["seats"]["BLUE"]["kind"] == "computer"


def test_host_quitting_the_lobby_sends_everyone_home(client):
    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as host, \
            client.websocket_connect(f"/ws/{code}?token=ann&name=Ann") as ann:
        while not ann.receive_json()["you"]["seat"]:
            pass
        host.send_json({"type": "quit"})
        while True:
            msg = ann.receive_json()
            if msg["type"] == "error":
                break
    assert msg["fatal"] and "closed" in msg["message"]
    assert code not in manager.rooms
    assert "closed" in client.get(f"/api/rooms/{code}").json()["detail"]


def test_player_quitting_the_lobby_frees_their_seat(client):
    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as host:
        with client.websocket_connect(f"/ws/{code}?token=ann&name=Ann") as ann:
            while not ann.receive_json()["you"]["seat"]:
                pass
            ann.send_json({"type": "quit"})
        while True:
            s = host.receive_json()
            if s["seats"]["GREEN"]["kind"] == "empty":
                break
    assert "ann" not in manager.rooms[code].members


def test_unknown_code_gets_fatal_error(client):
    with client.websocket_connect("/ws/ZZZZ-ZZZZ?token=x") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error" and msg["fatal"]


# --- Copying and restoring a whole game was taken off the page, and the server refuses it too ---

def test_host_cannot_copy_or_restore_a_game(client):
    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as host:
        host.receive_json()
        host.send_json({"type": "start"})
        host.receive_json()
        for kind in ("export", "restore"):
            host.send_json({"type": kind, "state": {"aggravation": {}}})
            while (msg := host.receive_json())["type"] != "error":
                assert msg["type"] != kind, msg
            assert msg["message"] == "Unknown request"


# --- Card laid is card played; played cards; the pause after a hand ---

def test_laid_card_must_be_played():
    room, game = seven_room()  # RED holds a 7 and a 2
    room.lay("host", 1, room.turn_seq)  # the 2
    with pytest.raises(RoomError, match="Card laid is card played"):
        room.play("host", 0, None, room.turn_seq, seven=[["RED", 0, 7]])
    with pytest.raises(RoomError, match="Card laid is card played"):
        room.seven("host", 0, [], room.turn_seq)
    with pytest.raises(RoomError, match="Card laid is card played"):
        room.lay("host", 0, room.turn_seq)
    room.play("host", 1, 0, room.turn_seq)
    assert game.played["RED"] == [Card("2", "S")]
    assert room.laid is None  # next turn starts fresh


def test_cant_lay_a_card_that_cant_move():
    room, game = seven_room()
    for peg in game.player("RED").pegs:  # everyone back in base: a 2 can't move
        peg.pos, peg.travelled = type(peg.pos).base(peg.number), 0
    game.player("RED").hand = [Card("2", "S"), Card("A", "S")]
    with pytest.raises(RoomError):
        room.lay("host", 0, room.turn_seq)
    room.lay("host", 1, room.turn_seq)
    assert room.laid == 1


def test_everyone_sees_the_laid_card_face_up():
    room, _game = seven_room()
    room.lay("host", 1, room.turn_seq)
    other = room.view("a")["game"]
    assert other["laid"] == {"color": "RED", "index": 1, "card": {"rank": "2", "suit": "S", "label": other["laid"]["card"]["label"]}}
    assert other["players"]["RED"]["face_down"] == 1 and other["players"]["RED"]["cards"] == 2


def test_played_cards_show_for_everyone_and_clear_each_hand():
    room = started_room()
    color = room.game.current_player.color
    hand_before = (room.game.deal_number, room.game.hand_number)
    play_first_legal(room)
    view = room.view("a")["game"]
    if (room.game.deal_number, room.game.hand_number) == hand_before:
        assert len(view["players"][color]["played"]) == 1
    while (room.game.deal_number, room.game.hand_number) == hand_before:
        play_first_legal(room)
    view = room.view("a")["game"]
    assert all(view["players"][c]["played"] == [] for c in view["players"])
    prev = room.game.previous_hand
    assert prev and sum(len(v) for v in prev["played"].values()) > 0


def finish_hand(room: Room) -> None:
    hand = (room.game.deal_number, room.game.hand_number)
    while (room.game.deal_number, room.game.hand_number) == hand and not room.game.deal_pending:
        play_first_legal(room)


def test_pause_after_a_hand_shows_its_cards(monkeypatch):
    monkeypatch.setattr(settings, "HAND_PAUSE", 5.0)
    room = started_room()
    finish_hand(room)
    assert room.reviewing()
    review = room.view("a")["game"]["review"]
    # Longer when players folded at the end of the hand: each fold is announced first.
    folds = settings.FOLD_DELAY * len(room.game.last_folded)
    assert review and folds < review["seconds"] <= 5 + folds
    assert sum(len(v) for v in review["played"].values()) > 0
    # The next hand isn't dealt yet: nobody, person or computer, knows their new cards.
    assert room.game.deal_pending
    hand_number = room.game.hand_number
    for color in ("RED", "GREEN", "BLUE", "YELLOW"):
        assert room.game.player(color).hand == []
        assert room.view(token_for(room, color))["game"]["hand"] == []
    # Nobody plays (not people, not computers) until the pause is over.
    current = room.game.current_player
    with pytest.raises(RoomError, match="next hand"):
        room.play(token_for(room, current.color), 0, 0, room.turn_seq)
    room.computers.add(current.color)
    assert not room.computer_should_play(now=room.last_change + 1)
    assert not room.end_review(now=room.review_until - 0.1)
    assert room.end_review(now=room.review_until + 0.1)
    assert room.view("a")["game"]["review"] is None
    # Now it's dealt, as a new turn so pages show it (and announce anyone who folds straight away).
    assert not room.game.deal_pending and room.game.hand_number != hand_number
    room.computers.add(room.game.current_player.color)
    # Computers wait while the page shows the cards being dealt (and any folds announced).
    wait = settings.BOT_DELAY + settings.DEAL_DELAY + room.fold_look() + settings.FOLD_DELAY * len(room.game.last_folded)
    assert room.just_dealt
    assert not room.computer_should_play(now=room.last_change + wait - 0.1)
    assert room.computer_should_play(now=room.last_change + wait + 0.1)


def test_computer_covering_a_turn_plays_the_laid_card():
    room, game = seven_room()
    room.lay("host", 1, room.turn_seq)  # the 2
    room.play_computer_turn()
    assert game.played["RED"] == [Card("2", "S")]
    assert game.player("RED").hand == [Card("7", "H")]


def test_lay_over_websockets(client):
    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as host:
        host.receive_json()
        host.send_json({"type": "start"})
        host.receive_json()
        room = manager.rooms[code]
        room.computers.clear()  # keep the computers from moving while we look
        game = room.game
        game.current_idx = 0
        game.skip_pending = False
        game.player("RED").hand = [Card("A", "S"), Card("2", "S")]
        room.turn_seq += 1
        host.send_json({"type": "lay", "card": 0, "turn_seq": room.turn_seq})
        while (msg := host.receive_json())["type"] != "state":
            pass
        assert msg["game"]["laid"]["card"]["rank"] == "A"


# --- Bug reports ---

def test_bug_report_has_description_and_whole_game():
    room = started_room()
    play_first_legal(room)
    report = room.bug_report("a", "  The 7 went the wrong way  ", {"turn_seq": 3})
    assert report["description"] == "The 7 went the wrong way"
    assert report["reporter"]["seat"] == "GREEN" and not report["reporter"]["host"]
    assert report["client"] == {"turn_seq": 3}
    assert report["game"] == room.game.to_state()
    assert any(e["event"] == "play" for e in report["game"]["history"])
    assert report["code"] in report["id"]


def test_bug_report_needs_a_description_and_a_member():
    room = started_room()
    with pytest.raises(RoomError):
        room.bug_report("a", "   ")
    with pytest.raises(RoomError):
        room.bug_report("stranger", "help")


def test_bug_reports_per_game_are_limited():
    room = make_room()
    for _ in range(settings.REPORTS_PER_ROOM):
        room.bug_report("host", "x")  # works from the waiting room too (no game yet)
    with pytest.raises(RoomError):
        room.bug_report("host", "one too many")


def test_bug_report_saved_on_the_server(client, tmp_path, monkeypatch):
    import json

    monkeypatch.setenv("AGGRAVATION_REPORTS_DIR", str(tmp_path / "reports"))
    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as host:
        host.receive_json()
        host.send_json({"type": "start"})
        host.receive_json()
        host.send_json({"type": "report", "description": "Pegs jumped", "client": {"seat": "RED"}})
        while (msg := host.receive_json())["type"] != "reported":
            assert msg["type"] != "error", msg
    files = list((tmp_path / "reports").glob("*.json"))
    assert [f.stem for f in files] == [msg["id"]]
    saved = json.loads(files[0].read_text())
    assert saved["description"] == "Pegs jumped" and saved["game"]["history"][0]["event"] == "deal"
    # And the saved game loads back, which the admin replay depends on.
    assert Game.from_state(saved["game"]).to_state() == saved["game"]


# --- Browsers stay on the current version ---

def test_pages_tell_browsers_to_check_for_updates(client):
    for path in ("/", "/g/XU8R-D4FG", "/static/js/main.js", "/static/style.css"):
        assert client.get(path).headers["cache-control"] == "no-cache", path


def test_only_the_current_version_of_a_file_is_kept(client):
    """Cloudflare may keep a file under its versioned address, but never under another version's."""
    from aggervation.web import server

    def caching(query):
        return client.get(f"/static/js/boardart.js{query}").headers["cache-control"]

    assert "immutable" in caching(f"?v={server.VERSION}")
    for query in ("", "?v=", "?v=000000000000", f"?v={server.VERSION}&v=0"):
        assert caching(query) == "no-cache", query


def test_updates_carry_the_version(client):
    from aggervation.web import server

    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as ws:
        assert ws.receive_json()["version"] == server.VERSION
    assert len(server.VERSION) == 12


def test_page_links_its_files_by_version(client):
    from aggervation.web import server

    page = client.get("/g/XU8R-D4FG").text
    scripts = re.findall(r'src="/static/js/([a-z]+\.js)\?v=([0-9a-f]+)"', page)
    assert [name for name, _ in scripts[:2]] == ["theme.js", "common.js"] and scripts[-1][0] == "main.js"
    assert {v for _, v in scripts} == {server.VERSION}
    assert f'href="/static/style.css?v={server.VERSION}"' in page
    for name, _ in scripts:
        assert client.get(f"/static/js/{name}?v={server.VERSION}").status_code == 200


def test_whats_new_page_opens_from_the_home_page(client):
    from aggervation.web import server

    assert 'id="whats-new"' in client.get("/").text
    assert client.get("/").text.count('class="show-news"') == 2  # in the waiting room and at the table
    page = client.get("/whats-new")
    assert page.status_code == 200 and page.headers["cache-control"] == "no-cache"
    assert f'href="/static/style.css?v={server.VERSION}"' in page.text
    dates = re.findall(r'<time datetime="([0-9-]+)"', page.text)
    assert dates and dates == sorted(dates, reverse=True)  # newest first
    # The "New" badge tells entries apart by date and heading (badges.js), so each needs both, and no two the same.
    entries = re.findall(r'<article class="change[^"]*">\s*<time datetime="([0-9-]+)">[^<]*</time>\s*<h2>([^<]+)</h2>', page.text)
    assert len(entries) == len(dates) == len(set(entries))
    assert "/static/js/badges.js" in page.text


def test_seasonal_themes_have_their_dates_and_stay_off_the_list(client):
    """theme.js puts a seasonal theme on the list only while it's on (plain winter is always there)."""
    theme_js = client.get("/static/js/theme.js").text
    seasons = dict(re.findall(r'theme: "(\w+)", (from: .+) \}', theme_js))
    assert list(seasons) == ["winter", "newyear", "valentine", "snow", "stpatrick", "easter", "mothersday", "memorialday",
                             "fathersday", "july4", "laborday", "halloween", "harvest", "thanksgiving"]
    assert seasons["winter"] == "from: [12, 20], to: [12, 29]"
    assert seasons["newyear"] == "from: [12, 30], to: [1, 1]"
    assert seasons["snow"] == "from: [1, 2], to: [2, 29]"
    listed = re.findall(r'"(\w+)"', re.search(r"const THEMES = \[(.*?)\]", theme_js).group(1))
    assert listed == ["snow", "lakeside", "default", "gameday"]
    options = re.findall(r'<option value="(\w+)">', client.get("/").text)
    assert set(seasons) | set(listed) <= set(options)
    entry = re.search(r'<article class="([^"]+)">\s*<time datetime="2026-12-30">[^<]*</time>\s*<h2>New Year',
                      client.get("/whats-new").text)
    assert "new-year-only" in entry.group(1).split()
    assert ".new-year-only" in client.get("/static/style.css").text


def test_every_colour_has_a_mark_for_its_pegs(client):
    art = client.get("/static/js/boardart.js").text
    marks = re.search(r"const MARKS = \{(.*?)\n\};", art, re.DOTALL).group(1)
    shapes = dict(re.findall(r"^  (\w+): (\[.*\]),", marks, re.MULTILINE))
    assert set(shapes) == set(ALL_COLORS)
    assert len(set(shapes.values())) == len(ALL_COLORS)  # no two alike


def test_only_the_christmas_cards_have_santa_on_the_back(client):
    css = client.get("/static/style.css").text
    rules = [rule for rule in css.split("}") if "santa-card.svg" in rule]
    assert len(rules) == 1 and '[data-theme="winter"] .card-back {' in rules[0]
    picture = client.get("/static/images/santa-card.svg")
    assert picture.status_code == 200 and picture.headers["content-type"].startswith("image/svg+xml")


def test_each_holiday_theme_has_its_look_and_picture(client):
    css = client.get("/static/style.css").text
    pictures = dict(re.findall(r'\[data-theme="(\w+)"\] \{[^}]*--scene: url\("([^"]+)"\)', css))
    seasons = re.findall(r'theme: "(\w+)", from', client.get("/static/js/theme.js").text)
    assert set(pictures) == set(seasons) - {"winter", "newyear", "snow"}
    for picture in pictures.values():
        assert client.get(f"/static/{picture}").status_code == 200
    for theme in pictures:  # and one for the middle of the board
        assert client.get(f"/static/images/holidays/board/{theme}.webp").status_code == 200


def test_only_a_test_site_shows_themes_early(client, monkeypatch):
    monkeypatch.delenv("AGGRAVATION_PREVIEW_THEMES", raising=False)
    for path in ("/", "/whats-new"):
        assert "data-preview" not in client.get(path).text
    monkeypatch.setenv("AGGRAVATION_PREVIEW_THEMES", "0")
    assert "data-preview" not in client.get("/").text
    monkeypatch.setenv("AGGRAVATION_PREVIEW_THEMES", "1")
    for path in ("/", "/g/XU8R-D4FG", "/whats-new"):
        assert '<html data-preview-themes lang="en">' in client.get(path).text


def test_page_loads_every_script_file(client):
    """The page's scripts share their names, so one missing from index.html breaks the page."""
    from pathlib import Path

    page = client.get("/").text
    folder = Path(__file__).parent.parent / "src/aggervation/web/static/js"
    linked = re.findall(r'src="/static/js/([a-z]+\.js)', page)
    assert sorted(linked) == sorted(p.name for p in folder.glob("*.js"))


# --- Kim sits in green ---

@pytest.mark.parametrize("name", ["Kim", "kimmer", "The Kim", "KIMster", "kIm"])
def test_first_kim_gets_green(name):
    room = make_room()  # host Kelly in RED
    room.join("k", name)
    assert room.members["k"].seat == "GREEN"


def test_kim_takes_green_from_whoever_is_there():
    room = make_room()
    room.join("a", "Ann")  # GREEN
    room.join("k", "Kimberly")
    assert room.members["k"].seat == "GREEN" and room.members["a"].seat == "BLUE"
    room.computers.add("YELLOW")
    room2 = make_room()
    room2.computers.add("GREEN")
    room2.join("k", "kim")
    assert room2.members["k"].seat == "GREEN" and "BLUE" in room2.computers and "GREEN" not in room2.computers


def test_only_the_first_kim_and_only_new_people():
    room = make_room()
    room.join("k", "Kim")
    room.join("k2", "Kimster")
    assert room.members["k"].seat == "GREEN" and room.members["k2"].seat == "BLUE"
    room.sit("k", "YELLOW")
    room.join("k", "Kim")  # reconnecting keeps the seat they chose
    assert room.members["k"].seat == "YELLOW"


def test_host_named_kim_gets_green_and_others_unaffected():
    mgr = RoomManager()
    room = mgr.create("host", "kim")
    assert room.members["host"].seat == "GREEN"
    room.join("a", "Ann")
    assert room.members["a"].seat == "RED"
    plain = make_room()
    plain.join("a", "Tom")
    assert plain.members["a"].seat == "GREEN"  # just the next free seat


def test_full_table_kim_watches_without_moving_anyone():
    room = make_room()
    for t, n in (("a", "Ann"), ("b", "Bo"), ("c", "Cy")):
        room.join(t, n)
    room.join("k", "Kim")
    assert room.members["k"].seat is None and room.members["a"].seat == "GREEN"


def test_computers_wait_longer_after_a_move_shown_in_parts():
    room = started_room(humans=("host",))
    while room.game.current_player.color == "RED":
        play_first_legal(room)
    room.just_dealt = False
    room.game.last_paths = [{"color": "RED", "num": 0, "step": s, "path": []} for s in range(3)]
    t = room.last_change + settings.BOT_DELAY
    assert not room.computer_should_play(now=t)
    assert room.computer_should_play(now=t + 2 * settings.EXTRA_STEP_DELAY + 0.01)


def test_view_says_who_jacked_and_why_cards_are_blocked():
    room = started_room()
    game = room.game
    game.skip_pending, game.skip_by, game.skip_jack = True, "YELLOW", "JS"
    game.current_idx = 0
    game.folded.clear()
    game.player("RED").hand = [Card("4", "H")]
    room.turn_seq += 1
    view = room.view("host")["game"]
    assert view["skip_by"] == "YELLOW" and view["jacked"] is None
    room.play("host", 0, None, room.turn_seq)
    after = room.view("a")["game"]
    assert after["jacked"] == {"color": "RED", "by": "YELLOW", "jack": "JS", "laid": "4H"}
    # Computers give the announcement time to finish.
    t = room.last_change + settings.BOT_DELAY
    room.computers.add(game.current_player.color)
    assert not room.computer_should_play(now=t + 0.1)
    assert room.computer_should_play(now=t + settings.JACKED_DELAY + 3)


def test_view_says_who_folded_and_computers_wait_for_it():
    room = started_room()
    game = room.game
    game.folded.clear()
    game.last_folded = ["BLUE", "YELLOW"]
    game.last_jacked, game.last_paths = None, []
    room.just_dealt = False
    assert room.view("host")["game"]["folded"] == game.last_folded
    t = room.last_change + settings.BOT_DELAY
    room.computers.add(game.current_player.color)
    assert not room.computer_should_play(now=t + 2 * settings.FOLD_DELAY - 0.1)
    assert room.computer_should_play(now=t + 2 * settings.FOLD_DELAY + 0.1)


def test_only_you_see_the_cards_you_folded():
    # Stuck players fold as the hand is dealt, so the page needs their cards to deal them face up.
    room = started_room()
    game = room.game
    game.folded.clear()
    red = game.player("RED")
    for peg in red.pegs:
        peg.pos, peg.travelled = PegPos.base(peg.number), 0
    red.hand = [Card("5", "D"), Card("8", "S")]
    game.current_idx = game.players.index(red)
    assert room.view("host")["game"]["folded_hand"] == []
    game._fold_stuck_players()
    mine = room.view("host")["game"]
    assert mine["hand"] == [] and mine["players"]["RED"]["folded"]
    assert [c["rank"] for c in mine["folded_hand"]] == ["5", "8"]
    assert room.view("a")["game"]["folded_hand"] == []


def deal_stuck_hand(room: Room) -> None:
    """Deal the next hand with every peg in base and nothing but 5s, so everyone folds."""
    game = room.game
    for p in game.players:
        p.hand.clear()
        for peg in p.pegs:
            peg.pos, peg.travelled, peg.blocking = PegPos.base(peg.number), 0, False
    game.deck.cards = [Card("5", "D")] * 40
    game.hand_number = 0
    game.deal_pending = True
    room.review_until = 0.0
    assert room.end_review()


def test_a_hand_nobody_can_play_is_shown_and_then_the_next_is_dealt(monkeypatch):
    monkeypatch.setattr(settings, "HAND_PAUSE", 5.0)
    room = started_room()
    deal_stuck_hand(room)
    assert room.game.deal_pending and len(room.game.last_folded) == 4
    assert len(room.view("host")["game"]["folded_hand"]) == 4
    showing = settings.DEAL_DELAY + settings.FOLD_LOOK + 4 * settings.FOLD_DELAY
    assert room.review_until - room.last_change == pytest.approx(showing + 5.0, abs=0.5)
    seq = room.turn_seq
    assert room.end_review(now=room.review_until + 0.1)  # it used to stop here for good
    assert room.turn_seq > seq


def test_a_person_gets_a_look_at_a_hand_they_must_fold():
    room = started_room(("host",))
    game = room.game
    person = room.members["host"].seat
    other = next(c for c in room.order if c != person)
    game.last_jacked, game.last_paths = None, []
    game.current_idx = next(i for i, p in enumerate(game.players) if p.color not in (person, other))
    room.just_dealt = True
    # A computer that can't play doesn't need a look.
    game.folded, game.last_folded = {other}, [other]
    assert room.view("host")["game"]["fold_look"] == 0
    game.folded, game.last_folded = {person}, [person]
    assert room.view("host")["game"]["fold_look"] == settings.FOLD_LOOK
    # The computers wait for it.
    wait = settings.BOT_DELAY + settings.DEAL_DELAY + settings.FOLD_LOOK + settings.FOLD_DELAY
    assert not room.computer_should_play(now=room.last_change + wait - 0.1)
    assert room.computer_should_play(now=room.last_change + wait + 0.1)
    # Folding later in a hand, they've already seen their cards.
    room.just_dealt = False
    assert room.view("host")["game"]["fold_look"] == 0


def test_version_can_be_checked_without_a_game(client):
    from aggervation.web import server

    r = client.get("/api/version")
    assert r.json() == {"version": server.VERSION}


# --- Table chat ---

def test_chat_lines_carry_name_and_seat_and_are_tidied():
    room = make_room()
    room.join("w", "Wendy")
    line = room.say("host", "  good   luck  \n all ", now=0)
    assert line["name"] == "Kelly" and line["color"] == "RED" and line["text"] == "good luck all"
    assert room.say("w", "x" * 500, now=0)["text"] == "x" * settings.CHAT_MAX
    assert [line["id"] for line in room.chat] == [1, 2]


def test_chat_rejects_empty_strangers_and_floods():
    room = make_room()
    with pytest.raises(RoomError):
        room.say("host", "   ", now=0)
    with pytest.raises(RoomError):
        room.say("nobody", "hi", now=0)
    with pytest.raises(RoomError):
        room.say("host", {"text": "hi"}, now=0)
    for i in range(settings.CHAT_BURST):
        room.say("host", f"hi {i}", now=i * 0.1)
    with pytest.raises(RoomError, match="Slow down"):
        room.say("host", "one more", now=1)
    room.say("host", "later", now=1 + settings.CHAT_WINDOW)


def test_chat_keeps_only_recent_lines_and_never_delays_the_computer():
    room = make_room()
    before = room.last_change
    for i in range(settings.CHAT_KEEP + 5):
        room.say("host", str(i), now=i * 100.0)
    assert len(room.chat) == settings.CHAT_KEEP and room.chat[-1]["text"] == str(settings.CHAT_KEEP + 4)
    assert room.last_change == before and room.dirty


def test_chat_survives_a_restart_and_old_saves_have_none():
    room = make_room()
    room.say("host", "back soon", now=0)
    again = Room.from_state(room.to_state())
    assert [(c["name"], c["text"]) for c in again.chat] == [("Kelly", "back soon")]
    assert again.say("host", "back", now=0)["id"] == 2
    old = room.to_state()
    del old["chat"]
    assert Room.from_state(old).chat == []
    old["chat"] = [{"id": "bad"}, "junk", {"id": 3, "name": "X", "color": "PINK", "text": "t", "at": 1}]
    assert Room.from_state(old).chat == [{"id": 3, "name": "X", "color": None, "text": "t", "at": 1.0}]


def test_chat_over_websockets(client):
    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as host:
        host.receive_json()
        host.send_json({"type": "chat", "text": "hello"})
        msg = host.receive_json()
        assert msg["type"] == "chat" and msg["lines"][0]["text"] == "hello"
        host.send_json({"type": "chat", "text": ""})
        assert host.receive_json()["type"] == "chat_error"
        # Someone joining later sees what was said.
        with client.websocket_connect(f"/ws/{code}?token=ann&name=Ann") as ann:
            assert ann.receive_json()["type"] == "state"
            earlier = ann.receive_json()
            assert earlier["type"] == "chat" and earlier["earlier"]
            assert [line["text"] for line in earlier["lines"]] == ["hello"]


def test_second_tab_takes_over_and_tells_the_first(client):
    from starlette.websockets import WebSocketDisconnect

    from aggervation.web.server import REPLACED

    code = client.post("/api/rooms", json={"token": "host", "name": "Kelly"}).json()["code"]
    with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as first:
        first.receive_json()
        with client.websocket_connect(f"/ws/{code}?token=host&name=Kelly") as second:
            assert second.receive_json()["type"] == "state"
            with pytest.raises(WebSocketDisconnect) as closed:
                while True:
                    first.receive_json()
            assert closed.value.code == REPLACED


def test_chat_keeps_emoji():
    room = make_room()
    assert room.say("host", "nice one 👍🎉 ✌️", now=0)["text"] == "nice one 👍🎉 ✌️"


# --- Errors in a computer's turn ---

def computer_turn_room():
    room = started_room(humans=("host",))
    while room.game.current_player.color == "RED":
        play_first_legal(room)
    room.just_dealt = False
    return room


def test_hard_mode_error_falls_back_to_the_simple_computer(monkeypatch):
    room = computer_turn_room()
    room.hard = True

    def broken(*args, **kwargs):
        raise RuntimeError("hard bot bug")

    monkeypatch.setattr(hard_bot, "choose_play", broken)
    seq = room.turn_seq
    room.play_computer_turn()
    assert room.turn_seq == seq + 1


def test_failing_game_waits_longer_each_time_and_reports_once(monkeypatch):
    room = computer_turn_room()
    now = room.last_change + settings.BOT_DELAY
    assert room.computer_should_play(now=now)
    room.computer_failed("Traceback: boom", now=now)
    [report] = room.take_reports()
    assert report["reporter"]["name"] == "Server" and "boom" in report["description"]
    assert report["game"] is not None
    assert not room.computer_should_play(now=now + 1)  # waits 2s
    assert room.computer_should_play(now=now + 2)
    room.computer_failed("again", now=now + 2)
    assert room.take_reports() == []  # reported once
    assert not room.computer_should_play(now=now + 5)  # then 4s
    for _ in range(10):
        room.computer_failed("again", now=now)
    assert room.retry_at == now + settings.FAILURE_WAIT_MAX
    # A turn that works clears it.
    room.play_computer_turn()
    assert room.failures == 0 and room.retry_at == 0.0


def test_one_broken_game_does_not_stop_the_loop(monkeypatch, tmp_path):
    import asyncio

    from aggervation.web import server

    monkeypatch.setenv("AGGRAVATION_REPORTS_DIR", str(tmp_path))
    monkeypatch.setattr(server, "TICK", 0.0)
    broken, good = computer_turn_room(), computer_turn_room()
    broken.code, good.code = "BROK-ENNN", "GOOD-GAME"
    monkeypatch.setattr(manager, "rooms", {broken.code: broken, good.code: good})
    monkeypatch.setattr(manager, "cleanup", list)
    for room in (broken, good):
        room.last_change -= 1000
    real = Room.play_computer_turn

    def play(self):
        if self is broken:
            raise RuntimeError("boom")
        real(self)

    monkeypatch.setattr(Room, "play_computer_turn", play)
    seq = good.turn_seq

    async def run():
        task = asyncio.create_task(server.computer_turns())
        for _ in range(20):
            await asyncio.sleep(0.01)
            if good.turn_seq > seq and broken.failures:
                break
        task.cancel()

    asyncio.run(run())
    assert good.turn_seq > seq
    assert broken.failures == 1
    assert len(list(tmp_path.glob("*.json"))) == 1


def run_loop_until(monkeypatch, rooms, done, during=lambda: None):
    """Run the server's computer-turns loop on these rooms until ``done()`` (or 3 seconds)."""
    import asyncio

    from aggervation.web import server

    monkeypatch.setattr(server, "TICK", 0.0)
    monkeypatch.setattr(manager, "rooms", {r.code: r for r in rooms})
    monkeypatch.setattr(manager, "cleanup", list)
    for room in rooms:
        room.last_change -= 1000

    async def run():
        task = asyncio.create_task(server.computer_turns())
        for _ in range(300):
            await asyncio.sleep(0.01)
            during()
            if done():
                break
        task.cancel()
        for t in list(server.thinking.values()):
            await t

    asyncio.run(run())


def test_other_games_carry_on_while_hard_mode_thinks(monkeypatch):
    import threading

    let_it_finish = threading.Event()
    real = hard_bot.choose_play

    def slow(*args, **kwargs):
        assert let_it_finish.wait(3)
        return real(*args, **kwargs)

    monkeypatch.setattr(hard_bot, "choose_play", slow)
    hard, easy = computer_turn_room(), computer_turn_room()
    hard.code, easy.code, hard.hard = "HARD-GAME", "EASY-GAME", True
    hard_seq, easy_seq = hard.turn_seq, easy.turn_seq
    waited = []

    def during():
        if easy.turn_seq > easy_seq and not let_it_finish.is_set():
            waited.append(hard.turn_seq == hard_seq)  # still thinking, and the other game has moved on
            let_it_finish.set()

    run_loop_until(monkeypatch, [hard, easy], lambda: hard.turn_seq > hard_seq, during)
    assert waited == [True]
    assert hard.turn_seq == hard_seq + 1 and hard.failures == 0


def test_a_play_hard_mode_chose_too_late_is_dropped(monkeypatch):
    room = computer_turn_room()
    room.hard = True
    real = hard_bot.choose_play
    chosen = []

    def meanwhile(game, rng, laid):
        choice = real(game, rng, laid)
        if not chosen:
            room.play_computer_turn(bot_choice(room))  # say its player came back and played
            seqs.append(room.turn_seq)
            room.last_change += 10**6  # so no computer plays after that
        chosen.append(choice)
        return choice

    def bot_choice(room):
        from aggervation import bot
        return bot.choose_play(room.game, random.Random(0))

    seqs = []
    monkeypatch.setattr(hard_bot, "choose_play", meanwhile)
    run_loop_until(monkeypatch, [room], lambda: bool(chosen))
    assert len(chosen) == 1 and room.turn_seq == seqs[0] and room.failures == 0


def test_a_game_that_stops_adding_up_is_reported_once(capsys):
    room = started_room()
    play_first_legal(room)
    assert room.take_reports() == []
    yellow = room.game.player("YELLOW").pegs[0]  # Yellow's start is 48 on this board
    yellow.pos, yellow.travelled = PegPos.track(0), 0
    play_first_legal(room)
    [report] = room.take_reports()
    assert report["reporter"]["name"] == "Server"
    assert "YELLOW peg 1 is on hole 0" in report["description"]
    assert "doesn't add up" in capsys.readouterr().out
    play_first_legal(room)
    assert room.take_reports() == []  # once is enough


def test_the_games_name_is_spelled_right():
    """The package is "aggervation", but players should only ever see "Aggravation"."""
    from aggervation.web import server
    pages = [p for p in server.STATIC.rglob("*") if p.suffix in (".html", ".js", ".css")]
    assert pages
    assert [p.name for p in pages if "aggerv" in p.read_text(encoding="utf-8").lower()] == []
