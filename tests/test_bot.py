import random

from aggervation import bot
from aggervation.boards import BOARD_4
from aggervation.bot import choose_play
from aggervation.cards import Card
from aggervation.game import Game, Zone
from aggervation.rules import MoveKind, position_after


def setup(*ranks: str) -> Game:
    game = Game(rng=random.Random(0))
    for player in game.players:
        player.hand = [Card("A", "S")]
    game.current_idx = 0  # RED
    game.skip_pending = False
    game.player("RED").hand = [Card(r, "H") for r in ranks]
    return game


def place(game: Game, color: str, num: int, travelled: int):
    peg = game.player(color).pegs[num]
    peg.travelled, peg.pos, peg.blocking = travelled, position_after(color, travelled, BOARD_4), False
    return peg


def test_bot_brings_a_peg_out():
    game = setup("A")
    _card, move, _ = choose_play(game)
    assert move.kind is MoveKind.ENTER


def test_bot_prefers_sending_an_opponent_back():
    game = setup("5", "4")
    place(game, "RED", 0, 10)
    place(game, "GREEN", 0, 86)  # hole 14, four ahead of Red
    card, _move, _ = choose_play(game)
    assert card.rank == "4"


def test_bot_moves_pegs_up_its_home_with_a_seven():
    game = setup("7")
    home = place(game, "RED", 0, 91)  # bottom hole of home
    place(game, "RED", 1, 20)
    _card, move, _ = choose_play(game, random.Random(1))
    assert move.kind is MoveKind.SPLIT
    assert (0, 3) in move.splits  # up to the top hole, the rest on the track
    assert home.pos.zone is Zone.HOME


def test_bot_with_a_seven_still_sends_an_opponent_well_along_back_first():
    game = setup("7")
    place(game, "RED", 0, 91)
    place(game, "RED", 1, 7)
    place(game, "GREEN", 0, 86)  # hole 14, seven ahead of Red's peg on the track
    _card, move, _ = choose_play(game, random.Random(1))
    assert move.splits == ((1, 7),)


def test_bot_moves_a_peg_up_its_home_with_a_small_card():
    game = setup("3", "8")
    place(game, "RED", 0, 91)  # bottom hole of home, in the way of the rest
    place(game, "RED", 1, 20)
    card, move, _ = choose_play(game)
    assert card.rank == "3" and move.peg == 0


def test_bot_gets_a_peg_home_before_tightening_up():
    game = setup("2", "5")
    place(game, "RED", 0, 92)
    place(game, "RED", 1, 86)  # a 5 brings it into the bottom hole
    card, move, _ = choose_play(game)
    assert card.rank == "5" and move.peg == 1


def test_bot_sends_an_opponent_back_before_tightening_up():
    game = setup("3", "4")
    place(game, "RED", 0, 91)
    place(game, "RED", 1, 10)
    place(game, "GREEN", 0, 86)  # hole 14, four ahead of Red
    card, _move, _ = choose_play(game)
    assert card.rank == "4"


def test_bot_does_not_favour_a_seven_because_pegs_are_already_home():
    game = setup("7", "8")
    place(game, "RED", 0, 94)
    place(game, "RED", 1, 93)
    place(game, "RED", 2, 20)
    for seed in range(20):
        assert choose_play(game, random.Random(seed))[0].rank == "8"


def test_bot_lays_a_jack_when_skipped(monkeypatch):
    monkeypatch.setattr(bot, "MISS_JACK", 0)
    game = setup("A", "J", "7")
    game.skip_pending = True
    card, move, _ = choose_play(game)
    assert card.rank == "J" and move is None


def test_bot_that_misses_the_jack_lays_the_card_it_meant_to_play(monkeypatch):
    monkeypatch.setattr(bot, "MISS_JACK", 1)
    game = setup("A", "J", "7")  # no pegs out: the A is its only move
    game.skip_pending = True
    card, move, as_rank = choose_play(game, random.Random(0))
    assert card.rank == "A" and move is None and as_rank is None
    game.play_card(card, move, as_rank)
    assert card not in game.player("RED").hand and game.player("RED").pegs[0].pos.zone is Zone.BASE


def test_bot_that_misses_the_jack_with_no_move_lays_its_least_useful_card(monkeypatch):
    monkeypatch.setattr(bot, "MISS_JACK", 1)
    game = setup("Q", "5")  # no pegs out and no A or K: it would have folded
    game.skip_pending = True
    card, move, _ = choose_play(game, random.Random(0))
    assert card.rank == "Q" and move is None


def test_bot_misses_the_jack_about_one_time_in_five():
    missed = 0
    for seed in range(2000):
        game = setup("A", "J", "7")
        game.skip_pending = True
        missed += choose_play(game, random.Random(seed))[0].rank == "A"
    assert 300 < missed < 500


def test_bots_can_play_a_whole_game():
    rng = random.Random(5)
    game = Game(rng=random.Random(5))
    for _ in range(3000):
        game.play_card(*choose_play(game, rng))
        if game.winner():
            break
    assert game.winner() is not None
    assert all(p.pos.zone is Zone.HOME for p in game.winner().pegs)


def test_bot_does_not_knock_back_its_partner():
    game = setup("5", "4")
    place(game, "RED", 0, 11)
    blue = place(game, "BLUE", 0, 64)  # Blue starts at 48: hole 16, where a 5 would land
    assert blue.pos.index == 16
    place(game, "RED", 1, 40)
    card, move, _ = choose_play(game)
    assert not (card.rank == "5" and move.peg == 0)


def test_bot_helps_partner_once_home():
    game = setup("Q")
    for n in range(4):
        place(game, "RED", n, 94 - n)
    blue = place(game, "BLUE", 0, 10)
    card, move, _ = choose_play(game)
    game.play_card(card, move)
    assert blue.travelled == 22


def test_bot_leaves_a_peg_on_its_start_for_a_six():
    # Bug report 20261224-182442-MFP2-WCGU-034219: Blue, playing for Red, took Red's peg off its
    # start with a 9 that Red's other peg could have used. Red held a 6.
    game = setup()
    for n, travelled in enumerate((93, 91, 94, 92)):
        place(game, "BLUE", n, travelled)
    place(game, "RED", 0, 94)
    place(game, "RED", 1, 93)
    place(game, "RED", 2, 28)
    place(game, "RED", 3, 0)
    for n in range(3):
        place(game, "GREEN", n, 94 - n)
    for n, travelled in enumerate((93, 94, 92, 32)):
        place(game, "YELLOW", n, travelled)  # the last one on hole 8
    game.current_idx = [p.color for p in game.players].index("BLUE")
    game.player("BLUE").hand = [Card("5", "H"), Card("9", "H"), Card("4", "S"), Card("2", "D")]
    for seed in range(20):  # it used to be a coin flip
        card, move, _ = choose_play(game, random.Random(seed))
        assert (card.rank, move.color, move.peg) == ("9", "RED", 2)


def test_bot_counts_only_the_spots_a_six_gets_home_from():
    game = setup("6")
    peg = place(game, "RED", 0, 0)
    for travelled in range(-5, 7):
        place(game, "RED", 0, travelled)
        trial = bot.copy_pegs(game.players)
        back = next(m for m in game.legal_moves(Card("6", "H")) if m.kind is MoveKind.BACKWARD)
        bot.apply_move(trial, "RED", back)
        reaches = trial[0].pegs[0].travelled > 80
        assert bot.six_shortcuts(game.players, {"RED"}) == reaches, travelled
    assert peg.pos.zone is Zone.TRACK


def blocked_green() -> Game:
    """Bug report 20261226-142652-CWHM-AVVF-cabe86: Red's peg blocks its start with Green's stuck
    one hole behind. It's Blue's turn (Red's partner)."""
    game = setup()
    place(game, "RED", 0, 85)
    place(game, "RED", 1, 94)
    place(game, "RED", 2, 54)
    place(game, "RED", 3, 0).blocking = True
    place(game, "GREEN", 0, 92)
    place(game, "GREEN", 1, 71)
    place(game, "BLUE", 0, 0)
    place(game, "BLUE", 1, 80)
    place(game, "YELLOW", 0, 94)
    place(game, "YELLOW", 1, 92)
    place(game, "YELLOW", 2, 88)
    game.current_idx = [p.color for p in game.players].index("BLUE")
    game.player("BLUE").hand = [Card("10", "S"), Card("J", "D"), Card("7", "H"), Card("A", "S")]
    return game


def test_bot_keeps_its_partners_block_shut_on_an_opponent():
    game = blocked_green()
    for seed in range(10):
        card, move, _ = choose_play(game, random.Random(seed))
        trial = bot.copy_pegs(game.players)
        bot.apply_move(trial, "BLUE", move)
        assert trial[0].pegs[3].blocking, (card, move.describe())


def test_bot_opens_a_block_that_holds_nobody_up():
    game = blocked_green()
    place(game, "GREEN", 1, 40)  # now well short of the block
    assert bot.held_up(game.players, {"RED", "BLUE"}) == set()
    _card, move, _ = choose_play(game, random.Random(0))
    trial = bot.copy_pegs(game.players)
    bot.apply_move(trial, "BLUE", move)
    assert not trial[0].pegs[3].blocking


def test_an_opponent_sent_back_was_not_let_go():
    game = blocked_green()
    team = {"RED", "BLUE"}
    held = bot.held_up(game.players, team)
    assert len(held) == 1
    trial = bot.copy_pegs(game.players)
    trial[0].pegs[3].blocking = False
    assert bot.let_go(held, trial, team) == 1
    green = trial[1].pegs[1]
    green.travelled, green.pos = 0, green.pos.base(1)
    assert bot.let_go(held, trial, team) == 0
