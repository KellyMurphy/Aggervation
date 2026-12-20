import itertools
import random

import pytest

from aggervation.boards import BOARD_4
from aggervation.cards import Card, Deck, full_deck
from aggervation.game import Game, PegPos, Zone
from aggervation.rules import IllegalMove


def make_game(seed: int = 1) -> Game:
    return Game(rng=random.Random(seed))


def play_one_turn(game: Game) -> None:
    """Make the current player's first available play."""
    player = game.current_player
    if game.skip_pending:
        game.play_card(player.hand[0])
        return
    card, move = next((c, m) for c in player.hand for m in game.legal_moves(c))
    game.play_card(card, move)


def play_whole_hand(game: Game) -> None:
    """Play until the next hand is dealt."""
    hand, deal = game.hand_number, game.deal_number
    while (game.hand_number, game.deal_number) == (hand, deal):
        play_one_turn(game)


def cards_held(game: Game) -> int:
    return sum(len(p.hand) for p in game.players)


def test_full_deck_is_52_unique_cards():
    deck = full_deck()
    assert len(deck) == 52
    assert len(set(deck)) == 52


def test_deck_is_shuffled_and_drawable():
    deck = Deck(random.Random(3))
    assert deck.cards != full_deck()
    drawn = [deck.draw() for _ in range(52)]
    assert set(drawn) == set(full_deck())
    with pytest.raises(IndexError):
        deck.draw()


def test_invalid_card_rejected():
    with pytest.raises(ValueError):
        Card("1", "S")


def test_all_pegs_start_in_base():
    game = make_game()
    for player in game.players:
        assert [p.pos for p in player.pegs] == [PegPos.base(n) for n in range(4)]
        assert not player.has_won()


def test_first_hand_is_five_cards_and_left_of_dealer_plays_first():
    game = make_game()
    assert game.dealer.color == "RED"
    assert len(game.deck) == 52 - 20
    # Everyone got 5; anyone who couldn't move has already folded.
    for player in game.players:
        folded = any(f"{player.color} can't play and folds (5 cards)" in line for line in game.log)
        assert len(player.hand) == (0 if folded else 5)
    first_active = next(p for p in game.players[1:] + game.players[:1] if p.hand)
    assert game.current_player is first_active


def test_turns_go_clockwise():
    game = make_game()
    for player in game.players:
        player.hand = [Card("A", s) for s in "SHD"]
    game.current_idx = 1
    order = []
    for _ in range(5):
        order.append(game.current_player.color)
        play_one_turn(game)
    assert order == ["GREEN", "BLUE", "YELLOW", "RED", "GREEN"]


def test_folded_players_are_skipped():
    game = make_game()
    for player in game.players:
        player.hand = [Card("A", "S")]
    game.player("BLUE").hand = []
    game.current_idx = 1
    play_one_turn(game)
    assert game.current_player.color == "YELLOW"


def test_last_folded_lists_who_folded_after_the_last_play():
    game = make_game()
    game.folded.clear()
    first, second, third, fourth = game.players  # every peg is still in base
    first.hand = [Card("A", "S")]
    second.hand = [Card("5", "H")]  # can't leave base: folds
    third.hand = [Card("5", "D")]  # nor this one
    fourth.hand = [Card("A", "C"), Card("K", "C")]
    game.current_idx = 0
    play_one_turn(game)
    assert game.last_folded == [second.color, third.color]
    assert game.current_player is fourth
    play_one_turn(game)
    assert game.last_folded == []


def test_held_deal_waits_until_asked():
    game = make_game()
    game.hold_deal = True
    game.folded.clear()
    for player in game.players:
        player.hand = []
    game.player("RED").hand = [Card("A", "S")]
    game.current_idx = game.players.index(game.player("RED"))
    hand_before, deck_before = game.hand_number, len(game.deck)
    play_one_turn(game)
    # Nobody has new cards yet, and nothing can be played.
    assert game.deal_pending and game.hand_number == hand_before
    assert len(game.deck) == deck_before and not any(p.hand for p in game.players)
    assert game.previous_hand is not None
    with pytest.raises(IllegalMove):
        game.play_card(Card("A", "S"))
    # It survives being saved and restored.
    copy = Game.from_state(game.to_state())
    assert copy.deal_pending
    game.deal_next_hand()
    assert not game.deal_pending and game.hand_number == hand_before + 1
    assert game.current_player.hand or game.last_folded
    with pytest.raises(IllegalMove):
        game.deal_next_hand()


def test_deal_is_5_then_4_then_4_using_whole_deck():
    game = make_game()
    play_whole_hand(game)
    assert game.hand_number == 1
    assert len(game.deck) == 16
    assert cards_held(game) + len(game.discard) == 36

    play_whole_hand(game)
    assert game.hand_number == 2
    assert len(game.deck) == 0
    assert cards_held(game) + len(game.discard) == 52


def test_dealer_rotates_and_deck_resets_after_three_hands():
    game = make_game()
    for _ in range(3):
        play_whole_hand(game)
    assert game.deal_number == 2
    assert game.hand_number == 0
    assert game.dealer.color == "GREEN"
    assert len(game.deck) == 32
    assert cards_held(game) + len(game.discard) == 20


def test_every_card_dealt_once_per_deal():
    game = make_game()
    play_whole_hand(game)
    play_whole_hand(game)
    seen = game.discard + [c for p in game.players for c in p.hand]
    assert sorted(map(str, seen)) == sorted(map(str, full_deck()))


def test_cannot_play_card_not_in_hand():
    game = make_game()
    other = game.players[(game.current_idx + 1) % 4].hand[0]
    with pytest.raises(IllegalMove):
        game.play_card(other)


def test_peg_at_finds_pegs_by_zone():
    game = make_game()
    red = game.player("RED")
    assert game.peg_at(PegPos.base(0), "RED") is red.pegs[0]
    assert game.peg_at(PegPos.track(5)) is None
    red.pegs[1].pos = PegPos.track(5)
    assert game.peg_at(PegPos.track(5)) is red.pegs[1]
    assert game.peg_at(PegPos.track(5 + 96, 96)) is red.pegs[1]  # wraps around


def test_without_partners_one_player_home_wins():
    game = Game(rng=random.Random(1), partners=False)
    yellow = game.player("YELLOW")
    for n, peg in enumerate(yellow.pegs):
        peg.pos = PegPos.home(n)
    assert yellow.pegs_in(Zone.HOME) == yellow.pegs
    assert game.winner() is yellow


def test_with_partners_both_must_be_home():
    game = make_game()
    for color in ("GREEN", "YELLOW"):
        for n, peg in enumerate(game.player(color).pegs):
            peg.pos = PegPos.home(n)
            if color == "GREEN":
                break  # Green still has pegs out
    assert game.winner() is None
    for n, peg in enumerate(game.player("GREEN").pegs):
        peg.pos = PegPos.home(n)
    assert {p.color for p in game.winners()} == {"GREEN", "YELLOW"}
    assert game.winner_names() == "GREEN & YELLOW"


def test_partners_sit_opposite():
    game = make_game()
    assert game.partner_of(game.player("RED")).color == "BLUE"
    assert game.partner_of(game.player("GREEN")).color == "YELLOW"
    assert Game(rng=random.Random(1), partners=False).partner_of(game.player("RED")) is None


def test_played_cards_are_kept_for_the_hand():
    game = make_game()
    player = game.current_player
    play_one_turn(game)
    assert len(game.played[player.color]) == 1
    hand = game.hand_number
    play_whole_hand(game)
    assert game.hand_number != hand
    assert all(cards == [] for cards in game.played.values())
    prev = game.previous_hand
    laid = sum(len(cards) for cards in prev["played"].values())
    folded = 5 * 4 - laid  # the first hand is 5 cards each
    assert laid > 0 and (folded == 0) == (not prev["folded"])


def test_saved_game_keeps_played_cards():
    game = make_game()
    play_one_turn(game)
    again = Game.from_state(game.to_state())
    assert again.played == game.played


def test_history_records_every_deal_play_and_fold():
    game = make_game()
    for _ in range(3):
        play_whole_hand(game)
    deals = [e for e in game.history if e["event"] == "deal"]
    assert [(e["deal"], e["hand"]) for e in deals] == [(1, 1), (1, 2), (1, 3), (2, 1)]
    assert all(len(cards) == 5 for cards in deals[0]["hands"].values())
    # Every card dealt in the first deal was then played, laid while skipped, or folded.
    first_deal = game.history[: game.history.index(deals[3])]
    dealt = sorted(c for e in deals[:3] for cards in e["hands"].values() for c in cards)
    used = sorted(
        [e["card"] for e in first_deal if e["event"] in ("play", "skipped")]
        + [c for e in first_deal if e["event"] == "fold" for c in e["cards"]]
    )
    assert used == dealt and len(dealt) == 52
    play = next(e for e in game.history if e["event"] == "play")
    assert play["move"] and play["moved"] and play["text"]


def test_saved_game_keeps_history():
    game = make_game()
    play_whole_hand(game)
    again = Game.from_state(game.to_state())
    assert again.history == game.history
    old = game.to_state()
    del old["history"]  # games copied before history was kept still load
    assert Game.from_state(old).history == []


def _hole(pos):
    return {"zone": pos.zone.value, "index": pos.index}


def test_peg_paths_follow_every_hole_passed():
    """The page shows each move hole by hole and leg by leg, so the legs must join up and step one hole at a time."""
    from aggervation.rules import MoveKind, position_after

    kinds, sevens = set(), 0
    for seed in range(12):
        game = make_game(seed)
        while game.deal_number < 4 and not game.winner():
            player = game.current_player
            if game.skip_pending:
                game.play_card(player.hand[0])
                assert game.last_paths == []
                continue
            options = [(c, m) for c in player.hand for m in game.legal_moves(c)]
            # Prefer 7s split across pegs, to exercise their ordering.
            card, move = next((o for o in options if o[1].kind is MoveKind.SPLIT and len(o[1].splits) > 1), options[0])
            before = {(p.color, p.number): (p.pos, p.travelled) for pl in game.players for p in pl.pegs}
            game.play_card(card, move)
            kinds.add(move.kind)
            now = {(p.color, p.number): p.pos for pl in game.players for p in pl.pegs}
            legs = game.last_paths
            assert {(l["color"], l["num"]) for l in legs} == game.last_moved
            assert [l["step"] for l in legs] == sorted(l["step"] for l in legs)
            for k in game.last_moved:
                mine = [l for l in legs if (l["color"], l["num"]) == k]
                assert mine[0]["path"][0] == _hole(before[k][0]) and mine[-1]["path"][-1] == _hole(now[k])
                for a, b in itertools.pairwise(mine):  # each leg starts where the last one ended
                    assert b["path"][0] == a["path"][-1]
            if move.kind is MoveKind.FORWARD:
                mover = next(l for l in legs if l["step"] == 0)
                _, t = before[(mover["color"], mover["num"])]
                assert mover["path"][1:] == [_hole(position_after(mover["color"], t + i, BOARD_4)) for i in range(1, move.steps + 1)]
            if move.kind is MoveKind.SPLIT:
                # The 7's parts come first, one step each, in the order they were chosen.
                parts = move.segments(legs[0]["color"])  # the first leg is the mover's own colour
                movers = [l for l in legs if (l["color"], l["num"], len(l["path"]) - 1) in
                          {(c, n, abs(s)) for c, n, s in parts}][: len(parts)]
                assert [(l["color"], l["num"]) for l in movers] == [(c, n) for c, n, _ in parts]
                assert [l["step"] for l in movers] == sorted({l["step"] for l in movers})
                sevens += len(move.splits) > 1
    assert MoveKind.FORWARD in kinds and MoveKind.ENTER in kinds and sevens > 0


# --- Jacks: who jacked whom; blocking pegs: why a card can't move ---

def _turn_to(game, color, hand):
    game.current_idx = [p.color for p in game.players].index(color)
    game.folded.clear()
    game.player(color).hand = hand


def test_jacked_player_knows_who_jacked_them_and_it_passes_on():
    game = make_game()
    from aggervation.models import PegPos
    red = game.player("RED").pegs[0]
    red.pos, red.travelled, red.blocking = PegPos.track(5), 5, False
    game.skip_pending = False
    _turn_to(game, "RED", [Card("J", "D")])
    game.player("GREEN").hand = [Card("J", "C"), Card("2", "S")]
    game.player("BLUE").hand = [Card("3", "S")]
    game.play_card(Card("J", "D"), game.legal_moves(Card("J", "D"))[0])
    assert game.skip_pending and (game.skip_by, game.skip_jack) == ("RED", "JD")
    assert game.last_jacked is None
    game.play_card(Card("J", "C"))  # GREEN, jacked, lays a jack: BLUE is jacked next
    assert game.last_jacked == {"color": "GREEN", "by": "RED", "jack": "JD", "laid": "JC"}
    assert (game.skip_by, game.skip_jack) == ("GREEN", "JC") and game.current_player.color == "BLUE"
    game.play_card(Card("3", "S"))
    assert game.last_jacked == {"color": "BLUE", "by": "GREEN", "jack": "JC", "laid": "3S"}
    assert not game.skip_pending and game.skip_by is None
    skipped = [e for e in game.history if e["event"] == "skipped"]
    assert [(e["color"], e["by"]) for e in skipped] == [("GREEN", "RED"), ("BLUE", "GREEN")]


def test_blocked_by_names_the_blocking_peg():
    from aggervation.layout_data import PLAYERS
    from aggervation.models import PegPos

    game = make_game()
    game.skip_pending = False
    start = PLAYERS["GREEN"]["start_index"]
    green = game.player("GREEN").pegs[0]
    green.pos, green.travelled, green.blocking = PegPos.track(start), 0, True
    red = game.player("RED").pegs[0]
    red.pos, red.travelled, red.blocking = PegPos.track(start - 3), start - 3, False
    _turn_to(game, "RED", [Card("5", "S"), Card("2", "S")])
    assert game.blocked_by(Card("5", "S")) == ["GREEN"]  # would pass Green's blocker
    assert game.blocked_by(Card("2", "S")) == []  # stops short: it can be played
    assert green.blocking  # checking doesn't change the board
