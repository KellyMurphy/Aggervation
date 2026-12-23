"""How to play: every lesson can be finished, by the real rules, and only the way it says."""

import pytest
from fastapi.testclient import TestClient

from aggervation.rules import apply_move, board_problems, copy_pegs
from aggervation.web import server, settings
from aggervation.web.rooms import RoomError
from aggervation.web.tutorial import LESSONS, YOU, Tutorial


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
        if tutorial.answer_due():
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
            assert played["game"]["current"] == "GREEN" and played["lesson"]["done"]
            answered = ws.receive_json()
            assert answered["game"]["jacked"]["color"] == "GREEN" and answered["game"]["current"] == YOU
            ws.send_json({"type": "lesson", "number": 99})
            assert ws.receive_json()["lesson"]["number"] == len(LESSONS) - 1
        assert server.manager.rooms == {}  # never a real game
