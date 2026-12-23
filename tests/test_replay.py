import random

import pytest

from aggervation import bot
from aggervation.game import Game
from aggervation.replay import turn_paths


@pytest.mark.parametrize("seats,team_size", [(4, 1), (4, 2), (6, 1), (6, 2), (6, 3)])
def test_paths_from_history_match_the_ones_the_game_made(seats, team_size):
    for seed in range(3):
        rng = random.Random(seed)
        game = Game(seats=seats, team_size=team_size, rng=random.Random(seed))
        made = {}
        while not game.winner():
            before = len(game.history)
            game.play_card(*bot.choose_play(game, rng))
            made[before] = game.last_paths  # the play is the first thing the turn recorded
        rebuilt = turn_paths(game.history, seats)
        assert len(rebuilt) == len(game.history)
        for i, legs in enumerate(rebuilt):
            assert legs == made.get(i, []), game.history[i]
        # Working out only the newest turns gives the same answer.
        assert turn_paths(game.history, seats, start=100) == rebuilt[100:]


def test_a_damaged_record_has_no_paths():
    game = Game(rng=random.Random(1))
    rng = random.Random(1)
    for _ in range(20):
        game.play_card(*bot.choose_play(game, rng))
    history = [dict(e) for e in game.history]
    broken = next(i for i, e in enumerate(history) if e["event"] == "play")
    history[broken]["move"] = "did something odd"
    history[broken]["moved"] = []
    paths = turn_paths(history, 4)
    assert paths[broken] == [] and any(paths[broken + 1:])
