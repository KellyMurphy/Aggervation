import random

import pytest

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
    assert game.peg_at(PegPos.track(5 + 96)) is red.pegs[1]  # wraps around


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
                for a, b in zip(mine, mine[1:]):  # each leg starts where the last one ended
                    assert b["path"][0] == a["path"][-1]
            if move.kind is MoveKind.FORWARD:
                mover = next(l for l in legs if l["step"] == 0)
                _, t = before[(mover["color"], mover["num"])]
                assert mover["path"][1:] == [_hole(position_after(mover["color"], t + i)) for i in range(1, move.steps + 1)]
            if move.kind is MoveKind.SPLIT:
                # The 7's parts come first, one step each, in the order they were chosen.
                parts = move.segments(legs[0]["color"])  # the first leg is the mover's own colour
                movers = [l for l in legs if (l["color"], l["num"], len(l["path"]) - 1) in
                          {(c, n, abs(s)) for c, n, s in parts}][: len(parts)]
                assert [(l["color"], l["num"]) for l in movers] == [(c, n) for c, n, _ in parts]
                assert [l["step"] for l in movers] == sorted(set(l["step"] for l in movers))
                sevens += len(move.splits) > 1
    assert MoveKind.FORWARD in kinds and MoveKind.ENTER in kinds and sevens > 0
