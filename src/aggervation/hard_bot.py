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
- Jacks: a jack also costs the next player their turn. That's worth more when they could hit
  one of our pegs or bring a peg home with their next card, and counts against a jack when the
  next player still holding cards is a teammate.
- Skipped by a jack: lay the card whose loss costs the rest of the hand least (a jack first,
  since it passes the skip on, unless that would skip a teammate).
- The rest of the hand: what the cards left could still do next turn, so a play that wastes a
  good card, or leaves nothing playable, scores lower. This is how it sees two-card plans like
  knocking your own peg back and bringing it out again to block (strategy 2), or keeping a peg
  near its start for the 6 shortcut (strategy 3).

The default bot stays as it is: it's the right match for new and casual players.
"""

from __future__ import annotations

import random
from math import comb

from .bot import JOKER_COST, SKIP_PREFERENCE, Play, card_options
from .cards import RANKS, Card
from .game import JACK, Game
from .models import HOME_LEN, PEGS_PER_PLAYER, PegPos, Player, Zone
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

OUT_OF_BASE = 10  # value of just being on the board
HOME_BONUS = 25  # a peg in home is safe for good
BLOCKING_BONUS = 6  # a blocking peg on its start protects the way in and holds opponents up
NEAR_HOME_FROM = 60  # past this many steps, each step counts extra...
NEAR_HOME_EXTRA = 0.6  # ...by this much
LAST_PEG_EXTRA = 1.5  # ...and by more again for a player's last peg out
OPPONENT_WEIGHT = 0.8  # an opponent's progress, against your team's
HOME_SHORT = 12  # for each peg that couldn't find a free home spot it can still reach
DANGER_WEIGHT = 0.8  # how much of a peg's value counts as lost, times the chance it's hit
# A 7 spread over two teammates' pegs can end thousands of different ways. Past this many, each
# is first ranked by the quick score (no odds, no look at the rest of the hand), and only the
# best this many get the full score.
SHORTLIST = 40
PARK_BONUS = 4  # a peg waiting just before the partner's home entry
JACK_SKIP = 5  # a jack costs the next player (an opponent) their turn
# ...plus this share of what their next card threatens: a hit on one of our pegs, or a peg home.
# Only a share, because skipping them delays the threat a turn rather than ending it.
JACK_THREAT = 0.5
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
        self.unseen["JOKER"] = 2 if game.board.jokers else 0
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
        k = sum(self.unseen[r] for r in ranks) + self.unseen["JOKER"]  # a joker can be anything
        if k <= 0:
            return 0.0
        h = min(h, self.total)
        return 1 - comb(self.total - k, h) / comb(self.total, h)


# --- Scoring a board ---

def peg_value(peg, last_out: bool, entry: int = 90) -> float:
    """``entry``: steps from start to the home entry on this board (90 with 4 players)."""
    if peg.pos.zone is Zone.BASE:
        return 0.0
    steps = peg.travelled
    near_from = NEAR_HOME_FROM + entry - 90
    extra = max(0, min(steps, entry) - near_from) * NEAR_HOME_EXTRA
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
    entry = home_entry_steps(player.color, player.board)
    total = sum(peg_value(p, len(out) == 1 and p is out[0], entry) for p in player.pegs)
    return total - HOME_SHORT * home_shortfall(player)


def _hit_chance(players: list[Player], target, opponents: list[Player], odds: CardOdds,
                held_by: str | None = None) -> float:
    """The chance some opponent can land on ``target`` (a peg on the track) with their next card.
    ``held_by``: whose hand the cards would come from, if not the pegs' owner (a finished
    player moving a teammate's pegs)."""
    if target.blocking:
        return 0.0
    hole = target.pos.index
    board = players[0].board
    safe = 1.0
    for opp in opponents:
        ranks: set[str] = set()
        start = board.start_index(opp.color)
        for peg in opp.pegs:
            if peg.pos.zone is not Zone.TRACK:
                continue
            # Forward onto it: how far ahead of this peg is the target (along this peg's way)?
            ahead = travelled_at(opp.color, hole, board) - peg.travelled
            if (0 < ahead <= 13 and peg.travelled + ahead <= home_entry_steps(opp.color, board)
                    and position_after(opp.color, peg.travelled + ahead, board) == target.pos):
                ranks |= FORWARD_HITS.get(ahead, set())
            # Backwards onto it with a 6.
            back = PegPos.track(start + peg.travelled - BACKWARD_STEPS, board.track_len)
            if back == target.pos:
                ranks.add("6")
        # Out of base onto their start, while it sits there.
        if hole == start and any(p.pos.zone is Zone.BASE for p in opp.pegs):
            ranks |= ENTER_RANKS
        safe *= 1 - odds.any_of(held_by or opp.color, ranks)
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
            entry = home_entry_steps(pl.color, pl.board)
            for peg in pl.pegs:
                if peg.pos.zone is Zone.TRACK:
                    chance = _hit_chance(players, peg, opponents, odds)
                    if chance:
                        score -= DANGER_WEIGHT * chance * peg_value(peg, len(out) == 1, entry)
    if partners and len(team) >= 2:
        score += _parking(players, team)
    return score


def _parking(players: list[Player], team: set[str]) -> float:
    """A bonus for a peg waiting just before a partner's home entry, while that partner still
    has a peg on the board well short of home (it could swap onto the spot with a 10)."""
    bonus = 0.0
    board = players[0].board
    for pl in players:
        if pl.color not in team:
            continue
        for partner in (p for p in players if p.color in team and p.color != pl.color):
            entry = home_entry_steps(partner.color, board)
            near_from = NEAR_HOME_FROM + entry - 90
            if not any(p.pos.zone is Zone.TRACK and p.travelled < near_from for p in partner.pegs):
                continue
            for peg in pl.pegs:
                if (peg.pos.zone is Zone.TRACK
                        and entry - travelled_at(partner.color, peg.pos.index, board) in PARK_SPOTS):
                    bonus += PARK_BONUS
                    break
    return bonus


# --- The rest of the hand ---

def _control(players: list[Player], color: str, mates: tuple[str, ...]) -> tuple[str, tuple[str, ...]]:
    """Whose pegs ``color`` moves on this board, and the teammates a 7 may finish on.
    With several teammates left to help, this looks at the first one only."""
    by_color = {p.color: p for p in players}
    unfinished = tuple(c for c in mates if not by_color[c].has_won())
    if unfinished and by_color[color].has_won():
        return unfinished[0], ()
    return color, unfinished


def _next_turn_moves(players: list[Player], control: str, finish_on, card: Card) -> list[Move]:
    """The plays a card left in hand could make next turn. A 7 is judged by moving one peg all 7:
    every way of splitting it would be too slow to try for every play (a hand of 7s with three
    pegs out has over a hundred), and one peg's 7 is a fair guide to what it's worth.
    A joker is judged as whichever card would do the most."""
    if card.is_joker:
        return [m for r in RANKS for m in _next_turn_moves(players, control, finish_on, Card(r, "S"))]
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


def hand_potential(players: list[Player], color: str, mates: tuple[str, ...], team: set[str],
                   cards: list[Card], base: float) -> float:
    """What the cards left could add next turn: for each, the best gain one play of it gives
    (ignoring what others do meanwhile). Nothing left to play scores nothing."""
    control, finish_on = _control(players, color, mates)
    partner = mates or None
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

def next_up(game: Game) -> Player | None:
    """Who a jack laid now would skip: the next player still holding cards after this one.
    None if this is the last card of the hand (a jack's skip ends with the hand)."""
    n = len(game.players)
    for k in range(1, n):
        p = game.players[(game.current_idx + k) % n]
        if p.hand:
            return p
    return None


def _threat(game: Game, players: list[Player], skipped: Player, team: set[str], odds: CardOdds) -> float:
    """What ``skipped``'s next card threatens on ``players``: hitting one of our pegs (by the
    chance they hold a card that does it), or bringing one of their pegs home."""
    movers = [p for p in players if p.color in game.controlled_colors(skipped)]
    total = 0.0
    for pl in players:
        if pl.color not in team:
            continue
        out = [p for p in pl.pegs if p.pos.zone is not Zone.HOME]
        entry = home_entry_steps(pl.color, pl.board)
        for peg in pl.pegs:
            if peg.pos.zone is Zone.TRACK:
                chance = _hit_chance(players, peg, movers, odds, held_by=skipped.color)
                total += DANGER_WEIGHT * chance * peg_value(peg, len(out) == 1, entry)
    for mover in movers:
        entry = home_entry_steps(mover.color, mover.board)
        for peg in mover.pegs:
            if peg.pos.zone is not Zone.TRACK or peg.travelled > entry:
                continue
            short = entry - peg.travelled  # steps to the home entry; home is the next HOME_LEN
            ranks = set().union(*(FORWARD_HITS.get(d, set()) for d in range(short + 1, short + HOME_LEN + 1)))
            total += OPPONENT_WEIGHT * HOME_BONUS * odds.any_of(skipped.color, ranks)
    return total


def jack_value(game: Game, players: list[Player], team: set[str], odds: CardOdds) -> float:
    """What skipping the next player is worth to ``team``, on the board after the play."""
    skipped = next_up(game)
    if skipped is None:
        return 0.0
    if skipped.color in team:
        return -JACK_SKIP
    return JACK_SKIP + JACK_THREAT * _threat(game, players, skipped, team, odds)


def score_play(game: Game, odds: CardOdds, card: Card, move: Move, as_rank: str | None = None) -> float:
    player = game.current_player
    team = {p.color for p in game.team(player)}
    mates = tuple(p.color for p in game.teammates(player))
    trial = copy_pegs(game.players)
    apply_move(trial, player.color, move)
    score = evaluate(trial, team, odds, partners=bool(mates))
    if (as_rank if card.is_joker else card.rank) == JACK:
        score += jack_value(game, trial, team, odds)
    if card.is_joker:
        score -= JOKER_COST
    rest = list(player.hand)
    rest.remove(card)
    if rest:
        plain = evaluate(trial, team, partners=bool(mates))
        score += HAND_WEIGHT * hand_potential(trial, player.color, mates, team, rest, plain)
    return score


def choose_skip_card(game: Game) -> Play:
    """Skipped by a jack: the card to lay. A jack passes the skip on, so it goes first, unless
    the next player holding cards is a teammate. Otherwise lay the card the rest of the hand
    misses least; a joker only when nothing else is left, and then as a jack."""
    player = game.current_player
    team = {p.color for p in game.team(player)}
    jacks = [c for c in player.hand if c.rank == JACK]
    after = next_up(game)
    if jacks and (after is None or after.color not in team):
        return jacks[0], None, None
    plain = [c for c in player.hand if not c.is_joker]
    if jacks and len(jacks) < len(plain):  # here a jack would skip a teammate: keep it if we can
        plain = [c for c in plain if c.rank != JACK]
    if not plain:
        return player.hand[0], None, "J"
    mates = tuple(p.color for p in game.teammates(player))
    base = evaluate(game.players, team, partners=bool(mates))

    def kept(card: Card) -> tuple[float, int]:
        rest = list(player.hand)
        rest.remove(card)
        left = hand_potential(game.players, player.color, mates, team, rest, base) if rest else 0.0
        return left, -SKIP_PREFERENCE.index(card.rank)

    by_rank = {c.rank: c for c in plain}
    return max(by_rank.values(), key=kept), None, None


def choose_play(game: Game, rng: random.Random | None = None, card: Card | None = None) -> Play:
    """The card, move and (for a joker) rank the current player should play. Same shape as
    bot.choose_play.

    ``card`` is one already laid down (card laid is card played): only its moves are considered.
    """
    rng = rng or random.Random()
    player = game.current_player
    if game.skip_pending:
        if card is not None:
            return card, None, "J" if card.is_joker else None
        return choose_skip_card(game)

    odds = CardOdds(game, player)
    best: list[Play] = []
    best_score = float("-inf")
    # Cards of the same rank play the same, and different ways to split a 7 often end the same:
    # score each board once. (Two 7s and three pegs out would otherwise mean minutes per play.)
    hand = list({str(c) if c.is_joker else c.rank: c for c in reversed(player.hand)}.values())
    options = card_options(player.hand, card) if card is not None else card_options(hand)
    if card is None:  # both jokers play the same, too
        options = list({("J*" if c.is_joker else c.rank, r): (c, r) for c, r in options}.values())
    team = {p.color for p in game.team(player)}
    partners = len(team) > 1
    for option, as_rank in options:
        boards: dict[tuple, tuple[Move, list[Player]]] = {}
        for move in game.legal_moves(option, as_rank):
            trial = copy_pegs(game.players)
            apply_move(trial, player.color, move)
            boards.setdefault(tuple((p.pos, p.blocking) for pl in trial for p in pl.pegs), (move, trial))
        found = list(boards.values())
        if len(found) > SHORTLIST:
            found.sort(key=lambda mt: evaluate(mt[1], team, partners=partners), reverse=True)
            found = found[:SHORTLIST]
        for move, _trial in found:
            score = score_play(game, odds, option, move, as_rank)
            if score > best_score + 1e-9:
                best, best_score = [(option, move, as_rank)], score
            elif abs(score - best_score) <= 1e-9:
                best.append((option, move, as_rank))
    if not best:
        raise RuntimeError(f"{player.color} has no legal play (should have folded)")
    return rng.choice(best)
