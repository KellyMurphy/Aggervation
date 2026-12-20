"""The 6-player game: board, deck with jokers, deal, teams of 2 and 3, saving."""

import random

import pytest

from aggervation import bot, hard_bot
from aggervation.boards import BOARD_6
from aggervation.cards import Card
from aggervation.game import Game
from aggervation.models import PegPos
from aggervation.rules import IllegalMove, Move, MoveKind, board_problems, home_entry_steps, position_after

ORDER = ["RED", "GREEN", "ORANGE", "BLUE", "YELLOW", "PURPLE"]


def new_game(team_size: int = 1, turn: str = "RED") -> Game:
    game = Game(rng=random.Random(0), seats=6, team_size=team_size)
    for player in game.players:
        player.hand = [Card("A", "S")]
    game.current_idx = ORDER.index(turn)
    return game


def place(game: Game, color: str, num: int, travelled: int):
    peg = game.player(color).pegs[num]
    peg.travelled = travelled
    peg.pos = position_after(color, travelled, BOARD_6)
    peg.blocking = False
    return peg


def give(game: Game, *cards: str) -> list[Card]:
    hand = [Card(c[:-1], c[-1]) for c in cards]
    game.current_player.hand = list(hand)
    return hand


def all_home(game: Game, color: str, except_peg: int | None = None):
    for n in range(4):
        if n != except_peg:
            place(game, color, n, 142 - n)


# --- Board ---

def test_board_has_24_holes_per_seat_and_entry_6_before_start():
    assert BOARD_6.track_len == 144
    assert list(BOARD_6.order) == ORDER
    for i, color in enumerate(ORDER):
        assert BOARD_6.start_index(color) == 24 * i
        assert home_entry_steps(color, BOARD_6) == 138


def test_peg_goes_round_the_bigger_track_into_home():
    game = new_game()
    peg = place(game, "GREEN", 0, 136)
    assert peg.pos == PegPos.track(24 + 136 - 144)
    game.current_idx = ORDER.index("GREEN")
    (c,) = give(game, "3H")
    game.play_card(c, Move(MoveKind.FORWARD, peg=0, steps=3))
    assert peg.pos == PegPos.home(0)


# --- Deck and deal ---

def test_deck_has_both_jokers_and_deals_5_then_4():
    game = Game(rng=random.Random(1), seats=6)
    assert all(len(p.hand) == 5 for p in game.players) or game.folded
    dealt = sum(len(p.hand) for p in game.players) + len(game.discard)
    assert dealt + len(game.deck) == 54
    assert BOARD_6.hand_sizes == (5, 4)
    assert len(game.deck) == 24  # 6 x 4 left for the second hand


def test_four_player_deck_has_no_jokers():
    game = Game(rng=random.Random(1))
    cards = [c for p in game.players for c in p.hand] + game.deck.cards + game.discard
    assert len(cards) == 52 and not any(c.is_joker for c in cards)


# --- Jokers ---

def test_joker_plays_as_any_card():
    game = new_game()
    peg = place(game, "RED", 0, 10)
    (joker,) = give(game, "JOKERR")
    assert game.can_play(joker)
    assert "5" in game.joker_ranks() and "K" in game.joker_ranks()
    with pytest.raises(IllegalMove):
        game.legal_moves(joker)  # it must be named
    game.play_card(joker, Move(MoveKind.FORWARD, peg=0, steps=5), as_rank="5")
    assert peg.travelled == 15
    assert "Joker (as 5)" in game.last_action
    assert game.history[-1]["as"] == "5"


def test_joker_as_ace_brings_a_peg_out():
    game = new_game()
    (joker,) = give(game, "JOKERB")
    assert game.joker_ranks() == ["A", "K"]  # nothing else can move with all pegs in base
    game.play_card(joker, Move(MoveKind.ENTER, peg=0), as_rank="A")
    assert game.player("RED").pegs[0].pos == PegPos.track(0)


def test_ordinary_card_cannot_be_played_as_another():
    game = new_game()
    place(game, "RED", 0, 10)
    (c,) = give(game, "5H")
    with pytest.raises(IllegalMove):
        game.legal_moves(c, "8")


def test_joker_as_jack_skips_and_a_skipped_joker_passes_it_on():
    game = new_game()
    place(game, "RED", 0, 10)
    (joker,) = give(game, "JOKERR")
    game.play_card(joker, Move(MoveKind.FORWARD, peg=0, steps=11), as_rank="J")
    assert game.skip_pending and game.current_player.color == "GREEN"
    (other,) = give(game, "JOKERB")
    game.play_card(other, None, as_rank="J")
    assert game.skip_pending and game.current_player.color == "ORANGE"


def test_skipped_player_laying_a_joker_as_something_else_ends_the_skip():
    game = new_game()
    place(game, "RED", 0, 10)
    (c,) = give(game, "JH")
    game.play_card(c, Move(MoveKind.FORWARD, peg=0, steps=11))
    (joker,) = give(game, "JOKERB")
    game.play_card(joker, None)
    assert not game.skip_pending


def test_player_holding_only_a_joker_does_not_fold():
    game = new_game()
    give(game, "JOKERR")
    game._fold_stuck_players()
    assert "RED" not in game.folded


# --- Teams ---

def test_teams_of_two_sit_opposite():
    game = new_game(team_size=2)
    assert {c: game.partner_of(game.player(c)).color for c in ORDER} == {
        "RED": "BLUE", "GREEN": "YELLOW", "ORANGE": "PURPLE",
        "BLUE": "RED", "YELLOW": "GREEN", "PURPLE": "ORANGE",
    }


def test_teams_of_three_are_every_other_seat():
    game = new_game(team_size=3)
    assert [p.color for p in game.team(game.player("RED"))] == ["RED", "ORANGE", "YELLOW"]
    assert [p.color for p in game.team(game.player("GREEN"))] == ["GREEN", "BLUE", "PURPLE"]


def test_team_of_three_wins_with_all_12_pegs_home():
    game = new_game(team_size=3)
    all_home(game, "RED")
    all_home(game, "ORANGE")
    assert not game.winners()
    all_home(game, "YELLOW")
    assert [p.color for p in game.winners()] == ["RED", "ORANGE", "YELLOW"]


def test_four_players_cannot_have_teams_of_three():
    with pytest.raises(ValueError):
        Game(team_size=3)


def test_finished_player_may_move_any_unfinished_teammate():
    game = new_game(team_size=3)
    all_home(game, "RED")
    place(game, "ORANGE", 0, 10)
    place(game, "YELLOW", 0, 20)
    (c,) = give(game, "5H")
    assert game.controlled_colors() == ["ORANGE", "YELLOW"]
    moves = game.legal_moves(c)
    assert {m.color for m in moves} == {"ORANGE", "YELLOW"}
    yellow = next(m for m in moves if m.color == "YELLOW")
    game.play_card(c, yellow)
    assert game.player("YELLOW").pegs[0].travelled == 25
    assert "(for YELLOW)" in game.last_action


def test_finished_teammates_pegs_are_not_offered():
    game = new_game(team_size=3)
    all_home(game, "RED")
    all_home(game, "ORANGE")
    place(game, "YELLOW", 0, 20)
    assert game.controlled_colors() == ["YELLOW"]


def test_seven_finishes_across_both_teammates():
    """A 7 that brings your last peg home can spread the rest over both teammates' pegs."""
    game = new_game(team_size=3)
    all_home(game, "RED", except_peg=3)
    place(game, "RED", 3, 137)  # 2 steps from the one home hole left (139)
    orange, yellow = place(game, "ORANGE", 0, 10), place(game, "YELLOW", 0, 20)
    (c,) = give(game, "7H")
    both = Move(MoveKind.SPLIT, splits=((3, 2),), partner_splits=(("ORANGE", 0, 2), ("YELLOW", 0, 3)))
    assert both in game.legal_moves(c)
    # Piece by piece: after an Orange peg moves, Yellow's are still offered.
    after = game.seven_choices([("RED", 3, 2), ("ORANGE", 0, 2)])
    assert {ch.color for ch in after if ch.steps > 0} == {"ORANGE", "YELLOW"}
    game.play_card(c, game.seven_move([("RED", 3, 2), ("ORANGE", 0, 2), ("YELLOW", 0, 3)]))
    assert game.player("RED").has_won()
    assert (orange.travelled, yellow.travelled) == (12, 23)


def test_finished_player_splits_a_seven_across_both_teammates():
    game = new_game(team_size=3)
    all_home(game, "RED")
    orange, yellow = place(game, "ORANGE", 0, 10), place(game, "YELLOW", 0, 20)
    (c,) = give(game, "7H")
    assert {ch.color for ch in game.seven_choices([])} == {"ORANGE", "YELLOW"}
    moves = game.legal_moves(c)
    assert Move(MoveKind.SPLIT, partner_splits=(("ORANGE", 0, 3), ("YELLOW", 0, 4))) in moves
    assert Move(MoveKind.SPLIT, partner_splits=(("YELLOW", 0, 7),)) in moves  # one teammate is fine too
    game.play_card(c, game.seven_move([("ORANGE", 0, 3), ("YELLOW", 0, 4)]))
    assert (orange.travelled, yellow.travelled) == (13, 24)
    assert "ORANGE peg 1 x3, YELLOW peg 1 x4" in game.log[-1]


def test_finished_player_cannot_split_a_seven_onto_an_opponent():
    game = new_game(team_size=3)
    all_home(game, "RED")
    place(game, "ORANGE", 0, 10)
    place(game, "GREEN", 0, 30)
    give(game, "7H")
    assert "GREEN" not in {ch.color for ch in game.seven_choices([])}
    with pytest.raises(IllegalMove):
        game.seven_move([("ORANGE", 0, 3), ("GREEN", 0, 4)])


# --- Saving ---

def test_six_player_game_saves_and_loads():
    rng = random.Random(3)
    game = Game(rng=rng, seats=6, team_size=3)
    for _ in range(60):
        if game.winner():
            break
        game.play_card(*bot.choose_play(game, rng))
    state = game.to_state()
    assert state["seats"] == 6 and state["team_size"] == 3
    again = Game.from_state(state)
    assert again.to_state() == state
    assert again.board is BOARD_6


def test_version_1_save_loads_as_four_players():
    state = Game(rng=random.Random(2), partners=False).to_state()
    state.update(version=1, partners=False)
    del state["seats"], state["team_size"]
    game = Game.from_state(state)
    assert game.seats == 4 and game.team_size == 1 and not game.partners


@pytest.mark.parametrize("team_size", [1, 2, 3])
def test_hard_bot_plays_six_player_game(team_size):
    rng = random.Random(team_size)
    game = Game(rng=rng, seats=6, team_size=team_size)
    for _ in range(40):
        if game.winner():
            break
        game.play_card(*hard_bot.choose_play(game, rng))
    assert game.history


# --- Online rooms ---

def six_room():
    from aggervation.web.manager import RoomManager

    room = RoomManager().create("host", "Kelly")
    room.join("host", "Kelly")
    room.set_seat_count("host", 6)
    return room


def test_room_with_six_seats_fills_them_in_order_and_starts():
    room = six_room()
    for i in range(5):
        room.join(f"t{i}", f"P{i}")
    assert [room.holder(c).name for c in ORDER] == ["Kelly", "P0", "P1", "P2", "P3", "P4"]
    room.set_teams("host", 3)
    room.start("host")
    assert room.game.seats == 6 and room.game.team_size == 3
    view = room.view("host")
    assert view["seat_count"] == 6 and list(view["seats"]) == ORDER
    assert view["game"]["players"]["RED"]["team"] == ["ORANGE", "YELLOW"]


def test_going_back_to_four_moves_people_out_of_seats_that_go():
    from aggervation.web.rooms import RoomError

    room = six_room()
    room.sit("host", "PURPLE")
    room.set_computer("host", "ORANGE", True)
    room.set_teams("host", 3)
    room.set_seat_count("host", 4)
    assert room.members["host"].seat == "RED"
    assert room.computers == set() and room.team_size == 2
    with pytest.raises(RoomError):
        room.set_teams("host", 3)


def test_room_view_lists_a_jokers_moves_by_rank_and_plays_one():
    room = six_room()
    room.start("host")
    game = room.game
    game.current_idx = 0
    game.skip_pending = False
    game.deal_pending = False
    for p in game.players:
        for peg in p.pegs:
            peg.pos, peg.travelled, peg.blocking = PegPos.base(peg.number), 0, False
    place(game, "RED", 0, 10)
    game.players[0].hand = [Card("JOKER", "R"), Card("2", "S")]
    room.laid = None
    view = room.view("host")["game"]
    assert view["moves"][0] == [] and view["joker"][1] is None
    joker = view["joker"][0]
    assert joker["5"] == [{"kind": "forward", "color": "RED", "peg": 0, "target": None}]
    assert joker["7"] == []  # a 7 is chosen piece by piece
    assert view["playable"] == [True, True]
    seven = room.seven("host", 0, [], room.turn_seq, "7")
    assert seven["left"] == 7 and seven["choices"]
    room.play("host", 0, 0, room.turn_seq, as_rank="5")
    assert game.player("RED").pegs[0].travelled == 15


def test_six_player_room_saves_and_comes_back():
    from aggervation.web.rooms import Room

    room = six_room()
    room.set_teams("host", 3)
    room.start("host")
    again = Room.from_state(room.to_state())
    assert again.seat_count == 6 and again.team_size == 3
    assert again.game.seats == 6


def test_room_plays_a_seven_split_across_both_teammates():
    room = six_room()
    room.set_teams("host", 3)
    room.start("host")
    game = room.game
    game.current_idx, game.skip_pending, game.deal_pending = 0, False, False
    for p in game.players:
        for peg in p.pegs:
            peg.pos, peg.travelled, peg.blocking = PegPos.base(peg.number), 0, False
    all_home(game, "RED")
    orange, yellow = place(game, "ORANGE", 0, 10), place(game, "YELLOW", 0, 20)
    game.players[0].hand = [Card("7", "H"), Card("2", "S")]
    room.laid = None
    assert room.view("host")["game"]["playable"][0]
    first = room.seven("host", 0, [], room.turn_seq)
    assert {c["color"] for c in first["choices"]} == {"ORANGE", "YELLOW"}
    room.play("host", 0, None, room.turn_seq, seven=[["ORANGE", 0, 3], ["YELLOW", 0, 4]])
    assert (orange.travelled, yellow.travelled) == (13, 24)
    assert board_problems(game.players) == []  # (the cards were set by hand, so only the pegs)


def test_room_saved_before_six_players_loads_as_four():
    from aggervation.web.manager import RoomManager
    from aggervation.web.rooms import Room

    room = RoomManager().create("host", "Kelly")
    room.join("host", "Kelly")
    room.set_partners("host", False)
    state = room.to_state()
    del state["seat_count"], state["team_size"]
    again = Room.from_state(state)
    assert again.seat_count == 4 and again.team_size == 1


def test_six_player_layout_is_served():
    from fastapi.testclient import TestClient

    from aggervation.web.server import app

    client = TestClient(app)
    six = client.get("/api/layout?seats=6").json()
    assert len(six["track"]) == 144 and six["order"] == ORDER
    assert len(client.get("/api/layout").json()["track"]) == 96
    assert client.get("/api/layout?seats=5").status_code == 404


def test_every_colour_comes_out_on_its_own_start():
    """Yellow's start is hole 96, the 4-player track length: it once wrapped round to Red's start."""
    from aggervation.rules import apply_move, legal_moves
    for color in BOARD_6.order:
        game = Game(seats=6, team_size=1, rng=random.Random(1))
        enter = next(m for m in legal_moves(game.players, color, Card("A", "S")) if m.kind is MoveKind.ENTER)
        start = PegPos.track(BOARD_6.start_index(color))
        assert game._routes(color, enter) == [[((color, enter.peg), [start])]]  # the animation
        apply_move(game.players, color, enter)
        peg = game.player(color).pegs[enter.peg]
        assert peg.pos == start and peg.travelled == 0 and peg.blocking


def test_a_track_hole_only_wraps_with_a_track_length():
    assert PegPos.track(96).index == 96
    assert PegPos.track(150, 144).index == 6
    with pytest.raises(ValueError):
        PegPos.track(-1)
