import random

from aggervation import bot, hard_bot
from aggervation.boards import BOARD_4
from aggervation.cards import Card
from aggervation.game import Game, Zone
from aggervation.hard_bot import CardOdds, _hit_chance, choose_play, home_shortfall
from aggervation.rules import MoveKind, position_after


def setup(*ranks: str, others: tuple[str, ...] = ("A",)) -> Game:
    game = Game(rng=random.Random(0))
    for player in game.players:
        player.hand = [Card(r, "S") for r in others]
    game.current_idx = 0  # RED
    game.skip_pending = False
    game.player("RED").hand = [Card(r, "H") for r in ranks]
    return game


def place(game: Game, color: str, num: int, travelled: int):
    peg = game.player(color).pegs[num]
    peg.travelled, peg.pos, peg.blocking = travelled, position_after(color, travelled, BOARD_4), False
    return peg


def opponents(game):
    return [game.player("GREEN"), game.player("YELLOW")]


# --- Danger ---

def test_a_peg_just_in_front_of_an_opponent_is_in_danger():
    game = setup("A", others=("5", "9", "2"))
    red = place(game, "RED", 0, 40)
    place(game, "GREEN", 0, 11)  # Green starts at 24: hole 35, five behind Red
    odds = CardOdds(game, game.player("RED"))
    assert _hit_chance(game.players, red, opponents(game), odds) > 0


def test_six_behind_an_opponent_is_in_danger_too():
    game = setup("A")
    red = place(game, "RED", 0, 40)
    place(game, "GREEN", 0, 22)  # hole 46: a backwards 6 lands on Red
    odds = CardOdds(game, game.player("RED"))
    assert _hit_chance(game.players, red, opponents(game), odds) > 0


def test_far_away_and_blocking_pegs_are_safe():
    game = setup("A")
    red = place(game, "RED", 0, 40)
    place(game, "GREEN", 0, 0)  # hole 24, sixteen behind
    odds = CardOdds(game, game.player("RED"))
    assert _hit_chance(game.players, red, opponents(game), odds) == 0
    place(game, "GREEN", 0, 11)
    red.blocking = True
    assert _hit_chance(game.players, red, opponents(game), odds) == 0


def test_no_danger_once_every_copy_of_the_card_is_seen():
    game = setup("A")
    red = place(game, "RED", 0, 40)
    place(game, "GREEN", 0, 3)  # hole 27, thirteen behind Red: only a K reaches
    odds = CardOdds(game, game.player("RED"))
    assert _hit_chance(game.players, red, opponents(game), odds) > 0
    game.discard = [Card("K", s) for s in "SHDC"]
    odds = CardOdds(game, game.player("RED"))
    assert _hit_chance(game.players, red, opponents(game), odds) == 0


# --- Choosing ---

def test_stays_out_of_reach_when_it_costs_little():
    # Red at hole 20, Green at hole 30. A Q stops Red 2 in front of Green (in reach); a 9 stops
    # 1 behind it (out of reach). The default bot takes the extra 3 steps; Hard Mode doesn't.
    game = setup("Q", "9", others=("A", "A", "A"))
    place(game, "RED", 0, 20)
    place(game, "GREEN", 0, 6)  # Green starts at 24: hole 30
    assert bot.choose_play(game, random.Random(0))[0].rank == "Q"
    card, _move, _ = choose_play(game, random.Random(0))
    assert card.rank == "9"


def test_packs_the_home_row():
    # Red: pegs in home spots 0, 2, 3 and one on the board. Only an A to play: move the home peg
    # up (opening spot 0 for the last peg) rather than inch the board peg along.
    game = setup("A")
    for num, travelled in ((0, 91), (1, 93), (2, 94), (3, 30)):
        place(game, "RED", num, travelled)
    assert home_shortfall(game.player("RED")) == 1
    _card, move, _ = choose_play(game, random.Random(0))
    assert move.kind is MoveKind.FORWARD and move.peg == 0


def test_lays_a_jack_when_skipped():
    game = setup("A", "J", "7")
    game.skip_pending = True
    card, move, _ = choose_play(game)
    assert card.rank == "J" and move is None


def test_keeps_to_a_laid_card():
    game = setup("A", "5")
    place(game, "RED", 0, 10)
    card, _move, _ = choose_play(game, random.Random(0), Card("5", "H"))
    assert card.rank == "5"


def test_hard_can_play_a_whole_game_against_easy():
    rng = random.Random(3)
    game = Game(rng=random.Random(3))
    for _ in range(3000):
        hard = game.current_player.color in ("RED", "BLUE")
        game.play_card(*(hard_bot if hard else bot).choose_play(game, rng))
        if game.winner():
            break
    assert game.winner() is not None
    assert all(p.pos.zone is Zone.HOME for p in game.winner().pegs)


def test_a_hand_of_sevens_is_quick():
    # Found by tools/bot_match.py: three 7s with three pegs out once took close to a minute a play.
    import time

    game = setup("9", "7", "7", "7", others=("10", "Q", "6", "4"))
    for num, travelled in ((0, 48), (1, 94), (2, 67), (3, 0)):
        place(game, "RED", num, travelled)
    place(game, "BLUE", 1, 67)
    place(game, "YELLOW", 3, 67)
    started = time.perf_counter()
    card, _move, _ = choose_play(game, random.Random(0))
    assert time.perf_counter() - started < 3
    assert card.rank in ("7", "9")


# --- Jacks ---

def test_skipped_keeps_the_card_that_gets_a_peg_home():
    # The simple bot's fixed order would lay the 9; here the 9 is what takes the peg into home.
    game = setup("9", "2")
    place(game, "RED", 0, 84)
    game.skip_pending = True
    card, move, _ = choose_play(game, random.Random(0))
    assert card.rank == "2" and move is None
    assert bot.skip_card(game.player("RED"))[0].rank == "9"


def test_skipped_lays_a_jack_to_pass_the_skip_on():
    game = setup("A", "J", "7")
    game.skip_pending = True
    card, move, _ = choose_play(game, random.Random(0))
    assert card.rank == "J" and move is None


def test_skipped_keeps_a_jack_that_would_skip_a_teammate():
    game = setup("J", "5")
    game.player("GREEN").hand = []  # Green has folded, so the next player up is partner Blue
    game.skip_pending = True
    assert hard_bot.next_up(game).color == "BLUE"
    card, _move, _ = choose_play(game, random.Random(0))
    assert card.rank == "5"


def test_a_jack_is_worth_more_when_the_next_player_could_hit_us():
    game = setup("J", others=("5", "9", "2"))
    place(game, "RED", 0, 40)
    odds = CardOdds(game, game.player("RED"))
    team = {"RED", "BLUE"}
    calm = hard_bot.jack_value(game, game.players, team, odds)
    place(game, "GREEN", 0, 11)  # five behind Red's peg
    assert calm == hard_bot.JACK_SKIP
    assert hard_bot.jack_value(game, game.players, team, odds) > calm


def test_a_jack_is_worth_more_when_the_next_player_could_get_home():
    game = setup("J", others=("5", "9", "2"))
    odds = CardOdds(game, game.player("RED"))
    team = {"RED", "BLUE"}
    calm = hard_bot.jack_value(game, game.players, team, odds)
    place(game, "GREEN", 0, 87)  # 3 short of its home entry
    assert hard_bot.jack_value(game, game.players, team, odds) > calm


def test_a_jack_that_would_skip_a_teammate_counts_against_it():
    game = setup("J")
    game.player("GREEN").hand = []
    odds = CardOdds(game, game.player("RED"))
    assert hard_bot.jack_value(game, game.players, {"RED", "BLUE"}, odds) < 0
