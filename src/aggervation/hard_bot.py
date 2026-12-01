"""The "Hard Mode" computer player.

Like the default bot (bot.py), it tries every legal play and scores the board that results. The
score knows more of what an experienced player weighs up (see docs/advanced-bot-strategy.md):

- Danger: a peg stopped where an opponent's next card could land on it (1-13 spots in front of
  them, 6 behind them for a backwards 6, or on their start while they have pegs in base) is
  counted as partly lost, by the chance that they hold a card that does it. (Strategy 7.)
- Opponents near home: an opponent's progress counts for more as they get close to home, and
  most for a player's last peg. (Strategy 6.)
- The home row: pegs in home should be packed to the far end, so the pegs still to come can
  reach a spot. (Strategy 4.)
- Blocking: a peg on its start, fresh out of base, blocks everyone. (Strategies 2 and 3.)
- Parking for your partner: a peg sitting just before your partner's home entry can be
  swapped with a 10 to put their peg on the doorstep. (Strategy 1.)
- Jacks: a jack also costs the next player (always an opponent) their turn.
- The rest of the hand: what the cards left could still do next turn, so a play that wastes a
  good card, or leaves nothing playable, scores lower. This is how it sees two-card plans like
  knocking your own peg back and bringing it out again to block (strategy 2), or keeping a peg
  near its start for the 6 shortcut (strategy 3).

The default bot stays as it is: it's the right match for new and casual players.
"""

from __future__ import annotations

import random
from math import comb

from .bot import SKIP_PREFERENCE
from .cards import RANKS, Card
from .game import JACK, Game
from .models import HOME_LEN, PEGS_PER_PLAYER, Player, PegPos, Zone
from .rules import (
    BACKWARD_STEPS,
    CARD_STEPS,
    ENTER_RANKS,
    SPLIT_RANK,
    SPLIT_TOTAL,
    IllegalMove,
    Move,
    MoveKind,
    apply_move,
    copy_pegs,
    home_entry_steps,
    legal_moves,
    position_after,
    travelled_at,
)
from .layout_data import PLAYERS

OUT_OF_BASE = 10  # value of just being on the board
HOME_BONUS = 25  # a peg in home is safe for good
BLOCKING_BONUS = 6  # a blocking peg on its start protects the way in and holds opponents up
NEAR_HOME_FROM = 60  # past this many steps, each step counts extra...
NEAR_HOME_EXTRA = 0.6  # ...by this much
LAST_PEG_EXTRA = 1.5  # ...and by more again for a player's last peg out
OPPONENT_WEIGHT = 0.8  # an opponent's progress, against your team's
HOME_SHORT = 12  # for each peg that couldn't find a free home spot it can still reach
DANGER_WEIGHT = 0.8  # how much of a peg's value counts as lost, times the chance it's hit
PARK_BONUS = 4  # a peg waiting just before the partner's home entry
JACK_SKIP = 5  # a jack costs the next player (an opponent) their turn
HAND_WEIGHT = 0.3  # how much the rest of the hand's best next plays count
PARK_SPOTS = range(1, 5)  # "just before": this many spots before the partner's home entry

# Distances a single forward card can cover: A-5, 7 (any part of a split), 8, 9, J, Q, K.
# (10 swaps and 6 goes backwards.)
FORWARD_HITS: dict[int, set[str]] = {}
for _rank, _steps in CARD_STEPS.items():
    if _rank not in ("6", "10", "7"):
        FORWARD_HITS.setdefault(_steps, set()).add(_rank)
for _d in range(1, 8):
    FORWARD_HITS.setdefault(_d, set()).add(SPLIT_RANK)


# --- What the others might hold ---

class CardOdds:
    """Chances that another player holds some card, from what this player can see: one deck per
    deal, so any card not in their hand and not yet laid this deal is somewhere unseen."""

    def __init__(self, game: Game, me: Player):
        seen = [str(c) for c in me.hand] + [str(c) for c in game.discard]
        self.unseen = {r: 4 for r in RANKS}
        for c in seen:
            rank = c[:-1]
            if self.unseen.get(rank, 0) > 0:
                self.unseen[rank] -= 1
        self.total = max(1, sum(self.unseen.values()))
        self.hand_size = {p.color: len(p.hand) for p in game.players}

    def any_of(self, color: str, ranks: set[str]) -> float:
        h = self.hand_size.get(color, 0)
        if h == 0 or not ranks:
            return 0.0
        k = sum(self.unseen[r] for r in ranks)
        if k <= 0:
            return 0.0
        h = min(h, self.total)
        return 1 - comb(self.total - k, h) / comb(self.total, h)


# --- Scoring a board ---

def peg_value(peg, last_out: bool) -> float:
    if peg.pos.zone is Zone.BASE:
        return 0.0
    steps = peg.travelled
    extra = max(0, min(steps, 90) - NEAR_HOME_FROM) * NEAR_HOME_EXTRA
    if last_out:
        extra *= LAST_PEG_EXTRA
    value = OUT_OF_BASE + steps + extra
    if peg.pos.zone is Zone.HOME:
        return value + HOME_BONUS
    return value + (BLOCKING_BONUS if peg.blocking else 0)


def home_shortfall(player: Player) -> int:
    """Pegs still to come in that won't find a home spot they can reach without a shuffle up.
    No peg may jump another in home, so only the spots before the nearest home peg are open."""
    home = [p.pos.index for p in player.pegs if p.pos.zone is Zone.HOME]
    still_out = PEGS_PER_PLAYER - len(home)
    open_spots = min(home) if home else HOME_LEN
    return max(0, still_out - open_spots)


def player_value(player: Player) -> float:
    out = [p for p in player.pegs if p.pos.zone is not Zone.HOME]
    total = sum(peg_value(p, last_out=len(out) == 1 and p is out[0]) for p in player.pegs)
    return total - HOME_SHORT * home_shortfall(player)


def _hit_chance(players: list[Player], target, opponents: list[Player], odds: CardOdds) -> float:
    """The chance some opponent can land on ``target`` (a peg on the track) with their next card."""
    if target.blocking:
        return 0.0
    hole = target.pos.index
    safe = 1.0
    for opp in opponents:
        ranks: set[str] = set()
        for peg in opp.pegs:
            if peg.pos.zone is not Zone.TRACK:
                continue
            # Forward onto it: how far ahead of this peg is the target (along this peg's way)?
            ahead = travelled_at(opp.color, hole) - peg.travelled
            if 0 < ahead <= 13 and peg.travelled + ahead <= home_entry_steps(opp.color):
                if position_after(opp.color, peg.travelled + ahead) == target.pos:
                    ranks |= FORWARD_HITS.get(ahead, set())
            # Backwards onto it with a 6.
            back = PegPos.track(PLAYERS[opp.color]["start_index"] + peg.travelled - BACKWARD_STEPS)
            if back == target.pos:
                ranks.add("6")
        # Out of base onto their start, while it sits there.
        if hole == PLAYERS[opp.color]["start_index"] and any(p.pos.zone is Zone.BASE for p in opp.pegs):
            ranks |= ENTER_RANKS
        safe *= 1 - odds.any_of(opp.color, ranks)
    return 1 - safe


def evaluate(players: list[Player], team: set[str], odds: CardOdds | None = None,
             partners: bool = True) -> float:
    """Score a board for ``team``. With ``odds``, pegs in reach of an opponent count as partly lost."""
    ours = sum(player_value(pl) for pl in players if pl.color in team)
    theirs = sum(player_value(pl) for pl in players if pl.color not in team)
    score = ours - OPPONENT_WEIGHT * theirs
    if odds is not None:
        opponents = [pl for pl in players if pl.color not in team]
        for pl in players:
            if pl.color not in team:
                continue
            out = [p for p in pl.pegs if p.pos.zone is not Zone.HOME]
            for peg in pl.pegs:
                if peg.pos.zone is Zone.TRACK:
                    chance = _hit_chance(players, peg, opponents, odds)
                    if chance:
                        score -= DANGER_WEIGHT * chance * peg_value(peg, len(out) == 1)
    if partners and len(team) == 2:
        score += _parking(players, team)
    return score


def _parking(players: list[Player], team: set[str]) -> float:
    """A bonus for a peg waiting just before a partner's home entry, while that partner still
    has a peg on the board well short of home (it could swap onto the spot with a 10)."""
    bonus = 0.0
    for pl in players:
        if pl.color not in team:
            continue
        partner = next(p for p in players if p.color in team and p.color != pl.color)
        if not any(p.pos.zone is Zone.TRACK and p.travelled < NEAR_HOME_FROM for p in partner.pegs):
            continue
        entry = home_entry_steps(partner.color)
        for peg in pl.pegs:
            if peg.pos.zone is Zone.TRACK and entry - travelled_at(partner.color, peg.pos.index) in PARK_SPOTS:
                bonus += PARK_BONUS
                break
    return bonus


# --- The rest of the hand ---

def _control(players: list[Player], color: str, partner: str | None) -> tuple[str, str | None]:
    """Whose pegs ``color`` moves on this board, and the partner a 7 may finish on."""
    me = next(p for p in players if p.color == color)
    if partner and me.has_won():
        return partner, None
    return color, partner


def _next_turn_moves(players: list[Player], control: str, finish_on: str | None, card: Card) -> list[Move]:
    """The plays a card left in hand could make next turn. A 7 is judged by moving one peg all 7:
    every way of splitting it would be too slow to try for every play (a hand of 7s with three
    pegs out has over a hundred), and one peg's 7 is a fair guide to what it's worth."""
    if card.rank != SPLIT_RANK:
        return legal_moves(players, control, card, finish_on)
    moves = []
    for peg in next(p for p in players if p.color == control).pegs:
        if peg.pos.zone is Zone.BASE:
            continue
        move = Move(MoveKind.SPLIT, splits=((peg.number, SPLIT_TOTAL),))
        try:
            apply_move(copy_pegs(players), control, move)
        except IllegalMove:
            continue
        moves.append(move)
    return moves


def hand_potential(players: list[Player], color: str, partner: str | None, team: set[str],
                   cards: list[Card], base: float) -> float:
    """What the cards left could add next turn: for each, the best gain one play of it gives
    (ignoring what others do meanwhile). Nothing left to play scores nothing."""
    control, finish_on = _control(players, color, partner)
    total = 0.0
    seen: set[str] = set()
    for card in cards:
        if card.rank in seen:
            continue
        seen.add(card.rank)
        best = 0.0
        for move in _next_turn_moves(players, control, finish_on, card):
            trial = copy_pegs(players)
            apply_move(trial, control, move)
            best = max(best, evaluate(trial, team, partners=partner is not None) - base)
        total += best * sum(1 for c in cards if c.rank == card.rank)
    return total


# --- Choosing a play ---

def score_play(game: Game, odds: CardOdds, card: Card, move: Move) -> float:
    player = game.current_player
    team = {p.color for p in game.team(player)}
    partner = game.partner_of(player)
    control = game.controlled_color(player)
    trial = copy_pegs(game.players)
    apply_move(trial, control, move)
    score = evaluate(trial, team, odds, partners=partner is not None)
    if card.rank == JACK:
        score += JACK_SKIP
    rest = list(player.hand)
    rest.remove(card)
    if rest:
        plain = evaluate(trial, team, partners=partner is not None)
        score += HAND_WEIGHT * hand_potential(
            trial, player.color, partner.color if partner else None, team, rest, plain)
    return score


def choose_skip_card(player: Player) -> Card:
    """Skipped by a jack: lay the card you'll miss least (a jack passes the skip on)."""
    return min(player.hand, key=lambda c: SKIP_PREFERENCE.index(c.rank))


def choose_play(
    game: Game, rng: random.Random | None = None, card: Card | None = None
) -> tuple[Card, Move | None]:
    """The card (and move) the current player should play. Same shape as bot.choose_play.

    ``card`` is one already laid down (card laid is card played): only its moves are considered.
    """
    rng = rng or random.Random()
    player = game.current_player
    if game.skip_pending:
        return (card if card is not None else choose_skip_card(player)), None

    odds = CardOdds(game, player)
    control = game.controlled_color(player)
    best: list[tuple[Card, Move]] = []
    best_score = float("-inf")
    # Cards of the same rank play the same, and different ways to split a 7 often end the same:
    # score each board once. (Two 7s and three pegs out would otherwise mean minutes per play.)
    options = [card] if card is not None else list({c.rank: c for c in reversed(player.hand)}.values())
    for option in options:
        boards = set()
        for move in game.legal_moves(option):
            trial = copy_pegs(game.players)
            apply_move(trial, control, move)
            board = tuple((p.pos, p.blocking) for pl in trial for p in pl.pegs)
            if board in boards:
                continue
            boards.add(board)
            score = score_play(game, odds, option, move)
            if score > best_score + 1e-9:
                best, best_score = [(option, move)], score
            elif abs(score - best_score) <= 1e-9:
                best.append((option, move))
    if not best:
        raise RuntimeError(f"{player.color} has no legal play (should have folded)")
    return rng.choice(best)
