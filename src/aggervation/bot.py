"""A simple computer player.

It tries every legal play, scores the board that would result, and picks the
best. The score rewards getting your team's pegs (yours and your partner's)
round and safely home, and setting opponents back. It also rewards each hole a peg sits further
up its home, whatever the card: no peg may jump another in home, so pegs packed to the far end
("high and tight") leave room for the ones still to come. A peg that a 6 would take back to its
home entry is worth keeping there, if another peg can use the card. A block that's holding up an
opponent's peg is worth keeping shut.
"""

from __future__ import annotations

import random

from .cards import RANKS, Card
from .game import Game
from .models import Player, Zone
from .rules import BACKWARD_STEPS, Move, apply_move, copy_pegs, home_entry_steps

OPPONENT_WEIGHT = 0.7  # how much setting an opponent back is worth vs. moving yourself
HOME_BONUS = 20  # extra value for a peg being safe in home
OUT_OF_BASE = 10  # value of just being on the board
BLOCKING_BONUS = 3  # a blocking peg on its start protects the way in
JOKER_COST = 0.5  # use a joker only if it does better than every other card
# Per hole a team peg sits up its home, on top of the step itself. Enough that a small card moves a
# peg up in home rather than going a middling distance on the track. The most one peg can gain is 3
# holes (12 points): less than getting a peg home (HOME_BONUS) or sending back an opponent who is
# well along, but more than sending back one that has only just come out.
HOME_DEPTH = 4
# For a team peg on its start, or up to 5 holes behind it: a 6 takes it back to its home entry or just
# before, saving the whole lap. Enough to move another peg instead, even with a card a few steps smaller,
# but not to pass up getting a peg home.
SIX_BONUS = 5
# Lost for each opponent's peg a play lets go, by moving a team's blocking peg out of its way.
FREED_COST = 20
BLOCK_REACH = 13  # a peg this close behind a block, or closer, is held up by it: the furthest one card goes
SIX_SPOTS = range(1 - BACKWARD_STEPS, 1)  # in steps from the start: past it, a 6 doesn't reach the entry

# When skipped by a jack, lay the least useful card. Laying a jack passes the
# skip on to the next player, so it's the best card to lay. A joker is kept
# for last, and then laid as a jack.
SKIP_PREFERENCE = ["J", "Q", "9", "8", "5", "4", "3", "2", "6", "10", "7", "K", "A", "JOKER"]

# Players often miss that they've been jacked and lay the card they meant to play, losing it. The
# simple computer does the same this often, which makes it play more like a person. Hard Mode doesn't.
MISS_JACK = 0.2

Play = tuple[Card, Move | None, str | None]  # card, move, and what a joker is played as


def skip_card(player: Player) -> Play:
    """Skipped by a jack: the card to lay, and if it's a joker, lay it as a jack."""
    card = min(player.hand, key=lambda c: SKIP_PREFERENCE.index(c.rank))
    return card, None, "J" if card.is_joker else None


def card_options(hand: list[Card], card: Card | None = None) -> list[tuple[Card, str | None]]:
    """(card, as_rank) pairs to try. A joker is tried as each rank not already in the hand
    as a real card (the real one does the same and keeps the joker)."""
    cards = [card] if card is not None else hand
    have = {c.rank for c in hand if not c.is_joker}
    options = []
    for c in cards:
        if c.is_joker:
            options += [(c, r) for r in RANKS if r not in have or card is not None]
        else:
            options.append((c, None))
    return options


def peg_value(peg) -> float:
    if peg.pos.zone is Zone.BASE:
        return 0
    if peg.pos.zone is Zone.HOME:
        return OUT_OF_BASE + peg.travelled + HOME_BONUS
    return OUT_OF_BASE + peg.travelled + (BLOCKING_BONUS if peg.blocking else 0)


def evaluate(players: list[Player], team: set[str]) -> float:
    """Score a board for a team (a player and, with partners, their partner)."""
    ours = sum(peg_value(p) for pl in players if pl.color in team for p in pl.pegs)
    theirs = sum(peg_value(p) for pl in players if pl.color not in team for p in pl.pegs)
    return ours - OPPONENT_WEIGHT * theirs


def home_depth(players: list[Player], team: set[str]) -> int:
    """How far up their homes the team's pegs sit, added up (the top hole counts 3)."""
    return sum(p.pos.index for pl in players if pl.color in team for p in pl.pegs if p.pos.zone is Zone.HOME)


def six_shortcuts(players: list[Player], team: set[str]) -> int:
    """How many of the team's pegs a 6 would take back to their home entry, or just before it."""
    return sum(p.pos.zone is Zone.TRACK and p.travelled in SIX_SPOTS
               for pl in players if pl.color in team for p in pl.pegs)


def held_up(players: list[Player], team: set[str]) -> set[tuple[str, int, int]]:
    """Opponents' pegs waiting close behind one of the team's blocking pegs, with that still to
    pass on their way home: (color, peg number, hole)."""
    board = players[0].board
    held = set()
    for blocker in players:
        if blocker.color not in team or not any(p.blocking for p in blocker.pegs):
            continue
        for other in players:
            if other.color in team:
                continue
            entry = home_entry_steps(other.color, board)
            for peg in other.pegs:
                gap = (blocker.start_index - peg.pos.index) % board.track_len
                if peg.pos.zone is Zone.TRACK and 0 < gap <= BLOCK_REACH and peg.travelled + gap <= entry:
                    held.add((other.color, peg.number, peg.pos.index))
    return held


def let_go(held: set[tuple[str, int, int]], after: list[Player], team: set[str]) -> int:
    """How many of the ``held`` pegs a play set free: still where they were, with no block ahead.
    (One that was sent back or swapped away wasn't let go.)"""
    if not held:
        return 0
    where = {(pl.color, p.number, p.pos.index) for pl in after for p in pl.pegs if p.pos.zone is Zone.TRACK}
    return len((held & where) - held_up(after, team))


def choose_play(game: Game, rng: random.Random | None = None, card: Card | None = None) -> Play:
    """The card, move, and (for a joker) the rank to play it as, for the current player.

    ``card`` is one already laid down (card laid is card played): only its moves are considered.
    """
    rng = rng or random.Random()
    player = game.current_player
    if card is not None and game.skip_pending:
        return card, None, "J" if card.is_joker else None

    if game.skip_pending:
        if rng.random() < MISS_JACK:
            # Didn't notice the jack: lay the card it would have played. With no move to make
            # it would have folded instead, so it lays its least useful card as usual.
            missed = _best_play(game, rng, None, even_if_skipped=True)
            if missed is not None:
                return missed[0], None, "J" if missed[0].is_joker else None
        return skip_card(player)

    best = _best_play(game, rng, card)
    if best is None:
        raise RuntimeError(f"{player.color} has no legal play (should have folded)")
    return best


def _best_play(game: Game, rng: random.Random, card: Card | None, even_if_skipped: bool = False) -> Play | None:
    """The best-scoring play (ties broken at random), or None if there's no move."""
    player = game.current_player
    team = {p.color for p in game.team(player)}
    held = held_up(game.players, team)
    best: list[Play] = []
    best_score = float("-inf")
    for option, as_rank in card_options(player.hand, card):
        for move in game.legal_moves(option, as_rank, even_if_skipped):
            trial = copy_pegs(game.players)
            apply_move(trial, player.color, move)
            score = evaluate(trial, team) - (JOKER_COST if option.is_joker else 0)
            score += HOME_DEPTH * home_depth(trial, team) + SIX_BONUS * six_shortcuts(trial, team)
            score -= FREED_COST * let_go(held, trial, team)
            if score > best_score + 1e-9:
                best, best_score = [(option, move, as_rank)], score
            elif abs(score - best_score) <= 1e-9:
                best.append((option, move, as_rank))
    return rng.choice(best) if best else None
