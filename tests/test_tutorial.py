"""How to play: every lesson can be finished, by the real rules, and only the way it says."""

import pytest
from fastapi.testclient import TestClient

from aggervation.rules import apply_move, board_problems, copy_pegs
from aggervation.web import server, settings
from aggervation.web.rooms import RoomError
from aggervation.web.tutorial import LESSONS, YOU, Tutorial, lines_to_read


def moves_for(tutorial, card):
    return [None] if tutorial.game.skip_pending else tutorial.game.legal_moves(card)


def right_plays(tutorial):
    """(card index, move) for every play the current step accepts."""
    found = []
    for i, card in enumerate(tutorial.game.current_player.hand):
        if tutorial.step.card not in (None, card.rank):
            continue
        for move in moves_for(tutorial, card):
            if move is not None:
                trial = copy_pegs(tutorial.game.players)
                apply_move(trial, YOU, move)
                if not all(goal(trial) for goal in tutorial.step.goals):
                    continue
            found.append((i, move))
    return found


@pytest.mark.parametrize("number", range(len(LESSONS)))
def test_every_lesson_can_be_finished(number):
    tutorial = Tutorial(number)
    while tutorial.step:
        assert board_problems(tutorial.game.players) == []
        view = tutorial.view()
        if tutorial.step.card:
            assert view["game"]["hand"][view["lesson"]["card"]]["rank"] == tutorial.step.card
            assert view["game"]["playable"][view["lesson"]["card"]]
        index, move = right_plays(tutorial)[0]
        card = tutorial.game.current_player.hand[index]
        seq = tutorial.room.turn_seq
        if move is None:
            tutorial.play(index, None, seq)
        elif card.rank == "7":
            tutorial.play(index, None, seq, seven=[list(s) for s in move.segments(YOU)])
        else:
            tutorial.play(index, tutorial.game.legal_moves(card).index(move), seq)
        while tutorial.answer_due():
            tutorial.answer()
        assert tutorial.game.current_player.color == YOU
        assert not tutorial.game.deal_pending
    assert tutorial.view()["lesson"]["done"]
    assert board_problems(tutorial.game.players) == []


def test_ace_six_four_gets_a_peg_home():
    tutorial = Tutorial(next(i for i, lesson in enumerate(LESSONS) if lesson.hand == ("A", "6", "4")))
    for _ in range(3):
        index, move = right_plays(tutorial)[0]
        card = tutorial.game.current_player.hand[index]
        tutorial.play(index, tutorial.game.legal_moves(card).index(move), tutorial.room.turn_seq)
    assert "h3" in tutorial.game.peg_snapshot()[:4]


def test_the_wrong_card_or_move_gets_a_hint_and_changes_nothing():
    tutorial = Tutorial(next(i for i, lesson in enumerate(LESSONS) if "10" in lesson.hand))
    before = tutorial.game.peg_snapshot()
    seq = tutorial.room.turn_seq
    with pytest.raises(RoomError, match="this time play the 10"):
        tutorial.lay(1, seq)
    ten = tutorial.game.current_player.hand[0]
    blue = next(i for i, m in enumerate(tutorial.game.legal_moves(ten)) if m.target[0] == "BLUE")
    with pytest.raises(RoomError, match="Yellow"):
        tutorial.play(0, blue, seq)
    assert tutorial.game.peg_snapshot() == before and tutorial.room.turn_seq == seq and tutorial.at == 0


def test_the_eight_is_stuck_until_home_is_packed():
    tutorial = Tutorial(len(LESSONS) - 1)
    assert tutorial.view()["game"]["playable"] == [False, True]


def test_lessons_over_the_page_connection(monkeypatch):
    monkeypatch.setattr(settings, "LESSON_ANSWER_DELAY", 0.0)
    server.manager.rooms.clear()
    with TestClient(server.app) as client:
        assert 'id="how-to-play"' in client.get("/").text
        assert client.get("/learn").status_code == 200
        jack = next(i for i, lesson in enumerate(LESSONS) if "J" in lesson.hand)
        with client.websocket_connect(f"/ws/learn?token=t&name=Kim&lesson={jack}") as ws:
            view = ws.receive_json()
            assert view["you"]["seat"] == YOU and view["lesson"]["number"] == jack
            assert view["version"] == server.VERSION
            ws.send_json({"type": "ping"})
            assert ws.receive_json() == {"type": "pong"}
            ws.send_json({"type": "start"})
            assert ws.receive_json()["type"] == "error"
            ws.send_json({"type": "play", "card": 0, "move": 0, "turn_seq": view["game"]["turn_seq"]})
            played = ws.receive_json()
            assert played["game"]["current"] == "GREEN" and not played["lesson"]["done"]
            answered = ws.receive_json()
            assert answered["game"]["jacked"]["color"] == "GREEN" and answered["game"]["current"] == YOU
            # The second time, Green lays a jack too, so Blue has to answer it.
            ws.send_json({"type": "play", "card": 0, "move": 0, "turn_seq": answered["game"]["turn_seq"]})
            played = ws.receive_json()
            assert played["game"]["current"] == "GREEN" and played["lesson"]["done"]
            assert ws.receive_json()["game"]["current"] == "BLUE"
            answered = ws.receive_json()
            assert answered["game"]["jacked"]["color"] == "BLUE" and answered["game"]["current"] == YOU
            ws.send_json({"type": "lesson", "number": 99})
            assert ws.receive_json()["lesson"]["number"] == len(LESSONS) - 1
        assert server.manager.rooms == {}  # never a real game


def test_every_line_has_a_recording():
    """If this fails after changing a lesson's words, run tools/record_lessons.py."""
    with TestClient(server.app) as client:
        listing = client.get("/static/voice/lines.json")
        assert listing.headers["cache-control"] == "no-cache"  # says which file is which, so always checked
        recordings = listing.json()
        assert set(recordings) == set(lines_to_read())
        for name in recordings.values():
            sound = client.get(f"/static/voice/{name}")
            assert sound.headers["content-type"] == "audio/mpeg"
            assert "immutable" in sound.headers["cache-control"]  # a changed line gets a new name


def test_what_a_lesson_says_is_what_was_recorded():
    lines = set(lines_to_read())
    for number in range(len(LESSONS)):
        tutorial = Tutorial(number)
        while tutorial.step:
            assert {tutorial.view()["lesson"]["text"], LESSONS[number].title} <= lines
            for i, card in enumerate(tutorial.game.current_player.hand):  # the wrong cards
                if tutorial.step.card not in (None, card.rank):
                    with pytest.raises(RoomError) as wrong:
                        tutorial.lay(i, tutorial.room.turn_seq)
                    assert str(wrong.value) in lines
            i, move = right_plays(tutorial)[0]
            tutorial.game.play_card(tutorial.game.current_player.hand[i], move)
            tutorial.at += 1
            while tutorial.answer_due():
                tutorial.answer()
        assert tutorial.view()["lesson"]["text"] in lines


def test_a_jacked_player_with_a_jack_passes_it_on():
    tutorial = Tutorial([lesson.title for lesson in LESSONS].index("Playing a jack"))
    others = lambda: [(p.color, peg.pos) for p in tutorial.game.players if p.color != YOU for peg in p.pegs]
    before = others()
    laid = []
    while tutorial.step:
        i, move = right_plays(tutorial)[0]
        tutorial.game.play_card(tutorial.game.current_player.hand[i], move)
        tutorial.at += 1
        while tutorial.answer_due():
            who = tutorial.game.current_player.color
            tutorial.answer()
            laid.append((who, tutorial.game.played[who][-1].rank))
    assert laid == [("GREEN", "2"), ("GREEN", "J"), ("BLUE", "9")]
    assert others() == before  # none of those cards moved a peg
    assert tutorial.game.current_player.color == YOU
