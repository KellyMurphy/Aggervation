"""The game's own consistency check (Game.problems / rules.board_problems), and random games
played on both boards with the check run after every play.

Whole games are slow (a 6-player game takes 5-12s), so only one is played per setup by default.
For a longer search: AGGRAVATION_TEST_GAMES=20 uv run --with pytest pytest tests/test_state_checks.py"""

import os
import random

import pytest

from aggervation import bot, hard_bot
from aggervation.boards import BOARD_6
from aggervation.cards import Card
from aggervation.game import Game
from aggervation.models import PegPos, Zone
from aggervation.rules import board_problems, position_after

SETUPS = [(4, 1), (4, 2), (6, 1), (6, 2), (6, 3)]
GAMES = int(os.environ.get("AGGRAVATION_TEST_GAMES", "1"))


def play_out(game: Game, rng: random.Random, choose, max_plays: int = 3000) -> int:
    """Play to the end, checking the game after every play. Returns how many plays it took."""
    assert game.problems() == []
    for plays in range(1, max_plays + 1):
        game.play_card(*choose(game, rng))
        assert game.problems() == [], f"after play {plays}: {game.log[-1]}"
        if game.winner():
            return plays
    raise AssertionError("the game didn't finish")


@pytest.mark.parametrize("seats,team_size", SETUPS)
def test_random_games_always_add_up(seats, team_size):
    for seed in range(GAMES):
        rng = random.Random(seed)
        game = Game(seats=seats, team_size=team_size, rng=random.Random(seed))
        play_out(game, rng, bot.choose_play)
        again = Game.from_state(game.to_state())
        assert again.problems() == [] and again.to_state() == game.to_state()


@pytest.mark.parametrize("seats,team_size", [(4, 2)] + ([(6, 3)] if GAMES > 1 else []))
def test_hard_mode_games_always_add_up(seats, team_size):
    for seed in range(max(1, GAMES // 4)):
        rng = random.Random(seed)
        game = Game(seats=seats, team_size=team_size, rng=random.Random(seed))
        play_out(game, rng, hard_bot.choose_play)


def test_a_new_game_adds_up():
    for seats, team_size in SETUPS:
        assert Game(seats=seats, team_size=team_size, rng=random.Random(1)).problems() == []


def six():
    return Game(seats=6, team_size=1, rng=random.Random(3))


def test_finds_a_peg_on_the_wrong_start():
    """What the 6-player bug did: Yellow's peg came out on Red's start (hole 0), not its own (96)."""
    game = six()
    peg = game.player("YELLOW").pegs[0]
    peg.pos, peg.travelled, peg.blocking = PegPos.track(0), 0, True
    assert game.problems() == ["YELLOW peg 1 is on hole 0, which is 48 from its start, but has travelled 0"]


def test_finds_two_pegs_on_one_hole():
    game = six()
    red, green = game.player("RED").pegs[0], game.player("GREEN").pegs[0]
    for peg in (red, green):
        peg.pos = PegPos.track(30)
    red.travelled, green.travelled = 30, 6
    assert board_problems(game.players) == ["GREEN peg 1 and RED peg 1 are both on hole 30"]


def test_finds_pegs_out_of_place_in_base_and_home():
    game = six()
    pegs = game.player("BLUE").pegs
    pegs[0].travelled = 5  # in base, but has travelled
    pegs[1].pos = PegPos.base(0)  # shares base spot 1 with peg 1
    pegs[2].pos, pegs[2].travelled = PegPos.home(1), 139  # home spot 2 is 140 along
    pegs[3].blocking = True  # in base
    assert board_problems(game.players) == [
        "BLUE peg 1 is in base but has travelled 5",
        "BLUE peg 2 and peg 1 share a base spot",
        "BLUE peg 3 is in home spot 2 but has travelled 139",
        "BLUE peg 4 is blocking but isn't on its start",
    ]


def test_finds_missing_and_extra_cards():
    game = six()
    hand = game.current_player.hand
    lost = hand.pop()
    hand.append(Card("A", "S") if lost != Card("A", "S") else Card("K", "S"))
    problems = game.problems()
    assert len(problems) == 2
    assert problems[0] == f"Missing cards: {lost}"
    assert problems[1].startswith("Extra cards: ")


def test_a_peg_behind_its_start_adds_up():
    """Between the home entry and the start, a peg counts as just behind its start."""
    game = six()
    peg = game.player("RED").pegs[0]
    peg.pos, peg.travelled = PegPos.track(143), -1
    assert game.problems() == []
    peg.pos, peg.travelled = position_after("RED", 138, BOARD_6), 138  # on its home entry
    assert game.problems() == []
    peg.pos, peg.travelled = PegPos.home(0), 139
    assert peg.pos.zone is Zone.HOME and game.problems() == []
