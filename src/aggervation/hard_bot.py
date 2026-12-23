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
- Blocking: a peg on its start, fresh out of base, blocks everyone. It's worth more for each
  opponent's peg stuck behind it, and less for each teammate's. (Strategies 2 and 3.)
- Parking for your partner: a peg sitting just before your partner's home entry can be
  swapped with a 10 to put their peg on the doorstep. (Strategy 1.)
- Jacks: a jack also costs the next player their turn. That's worth more when they could hit
  one of our pegs or bring a peg home with their next card, and counts against a jack when the
  next player still holding cards is a teammate.
- Skipped by a jack: lay the card whose loss costs the rest of the hand least (a jack first,
  since it passes the skip on, unless that would skip a teammate).
- High and tight: each hole a peg sits further up its home counts, whatever the card. (Strategy 4.)
- 10s: a peg that's well along can be swapped away by an opponent's 10. That counts against it, by
  the chance they hold one.
- Only what a person could know: cards laid face up are counted, cards folded unseen aren't.
- The rest of the hand: what the cards left could still do next turn, so a play that wastes a
  good card, or leaves nothing playable, scores lower. This is how it sees two-card plans like
  knocking your own peg back and bringing it out again to block (strategy 2), or keeping a peg
  near its start for the 6 shortcut (strategy 3).
- Looking ahead: the best few plays are each tried against some random deals of the cards nobody has
  seen, playing out the rest of the hand to see where they lead (look_ahead).

The default bot stays as it is: it's the right match for new and casual players.
"""

from __future__ import annotations

import random
import time
from math import comb

from .bot import JOKER_COST, SKIP_PREFERENCE, Play, card_options
from .cards import JOKER, JOKER_SUITS, RANKS, Card
from .game import JACK, Game
from .models import HOME_LEN, PEGS_PER_PLAYER, PegPos, Player, Zone
from .rules import (
    BACKWARD_STEPS,
    CARD_STEPS,
    ENTER_RANKS,
    SPLIT_RANK,
    SWAP_RANK,
    Move,
    apply_move,
    copy_pegs,
    home_entry_steps,
    outcomes,
    position_after,
    travelled_at,
)

OUT_OF_BASE = 10  # value of just being on the board
HOME_BONUS = 25  # a peg in home is safe for good
BLOCKING_BONUS = 3  # a blocking peg on its start is safe there...
STUCK_BONUS = 4  # ...and worth this much more for each opponent's peg held up behind it...
STUCK_MATE = 3  # ...and this much less for each teammate's
HOME_DEPTH = 2  # for each hole a peg sits up its home: high and tight, so the rest can follow
SWAP_WEIGHT = 0.5  # how much of the worst swap an opponent's 10 could make counts, times the chance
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
# Looking ahead (see play_out): the best few plays, each tried against some random deals of the unseen cards.
LOOK_CHOICES = 6  # how many plays
LOOK_DEALS = 16  # how many deals
LOOK_PLAYS = 30  # how many cards ahead at most (a whole hand is 20 with 4 players, 30 with 6)
# A watchdog: once choosing has taken this long, no more plays are scored, and it goes with the best found
# so far (at random, if several are equally good). Plays that look best at a glance are scored first.
THINK_SECONDS = 1.0
LIST_SECONDS = 0.4  # the same for listing the plays: a 7 over two teammates' pegs can go thousands of ways
LOOK_SECONDS = 0.3  # no more deals after this long: players are waiting, and games share one process
LOOK_WEIGHT = 4.0  # how much where it leads counts, against how the play looks now
WIN_BONUS = 200  # the game won or lost along the way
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

def cards_laid(game: Game) -> list[str]:
    """Every card laid face up this deal. Not the ones people folded: nobody gets to see those."""
    laid = []
    for event in reversed(game.history):
        if event["event"] in ("play", "skipped"):
            laid.append(event["card"])
        elif event["event"] == "deal" and event["hand"] == 1:
            break
    return laid


class CardOdds:
    """Chances that another player holds some card, from what this player can see: one deck per
    deal, so any card not in their hand and not yet laid this deal is somewhere unseen."""

    def __init__(self, game: Game, me: Player):
        seen = [str(c) for c in me.hand] + cards_laid(game)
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
        return value + HOME_BONUS + HOME_DEPTH * peg.pos.index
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
        score -= SWAP_WEIGHT * _swap_danger(players, team, opponents, odds)
    score += _blocks(players, team)
    if partners and len(team) >= 2:
        score += _parking(players, team)
    return score


def _blocks(players: list[Player], team: set[str]) -> float:
    """What the blocking pegs are worth by who's stuck: pegs up to a card's reach behind one that
    have to get past it."""
    total = 0.0
    board = players[0].board
    for pl in players:
        if not any(p.blocking for p in pl.pegs):
            continue
        hole = board.start_index(pl.color)
        value = 0.0
        for other in players:
            if other.color == pl.color:
                continue
            entry = home_entry_steps(other.color, board)
            same_side = (other.color in team) == (pl.color in team)
            for peg in other.pegs:
                if peg.pos.zone is not Zone.TRACK:
                    continue
                gap = (hole - peg.pos.index) % board.track_len
                if 0 < gap <= 13 and peg.travelled + gap <= entry:
                    value += -STUCK_MATE if same_side else STUCK_BONUS
        total += value if pl.color in team else -OPPONENT_WEIGHT * value
    return total


def _swap_danger(players: list[Player], team: set[str], opponents: list[Player], odds: CardOdds) -> float:
    """What the opponents' 10s could cost: for each opponent, the worst swap they could make with
    one of our pegs (the steps we'd lose and they'd gain), by the chance they hold a 10."""
    total = 0.0
    board = players[0].board
    ours = [p for pl in players if pl.color in team for p in pl.pegs if p.pos.zone is Zone.TRACK]
    for opp in opponents:
        chance = odds.any_of(opp.color, {SWAP_RANK})
        if not chance:
            continue
        worst = 0.0
        for theirs in opp.pegs:
            if theirs.pos.zone is not Zone.TRACK:
                continue
            for peg in ours:
                lost = peg.travelled - travelled_at(peg.color, theirs.pos.index, board)
                gained = travelled_at(theirs.color, peg.pos.index, board) - theirs.travelled
                worst = max(worst, lost + OPPONENT_WEIGHT * gained)
        total += chance * worst
    return total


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

def _control(players: list[Player], color: str, mates: tuple[str, ...]) -> str:
    """Whose pegs ``color`` moves on this board. With several teammates left to help, this looks
    at the first one only."""
    by_color = {p.color: p for p in players}
    if by_color[color].has_won():
        return next((c for c in mates if not by_color[c].has_won()), color)
    return color


def _next_boards(players: list[Player], control: str, card: Card) -> list[tuple[str, list[Player]]]:
    """The plays a card could make, as (rank played, board after). A 7 is judged by moving one peg
    all 7: every way of splitting it would be too slow to try for every play (a hand of 7s with
    three pegs out has over a hundred), and one peg's 7 is a fair guide to what it's worth.
    A joker is judged as whichever card would do the most."""
    cards = [Card(r, "S") for r in RANKS] if card.is_joker else [card]
    return [(c.rank, board) for c in cards for _move, board in outcomes(players, control, c)]


def hand_potential(players: list[Player], color: str, mates: tuple[str, ...], team: set[str],
                   cards: list[Card], base: float) -> float:
    """What the cards left could add next turn: for each, the best gain one play of it gives
    (ignoring what others do meanwhile). Nothing left to play scores nothing."""
    control = _control(players, color, mates)
    partner = mates or None
    total = 0.0
    seen: set[str] = set()
    for card in cards:
        if card.rank in seen:
            continue
        seen.add(card.rank)
        best = 0.0
        for _rank, trial in _next_boards(players, control, card):
            best = max(best, evaluate(trial, team, partners=partner is not None) - base)
        total += best * sum(1 for c in cards if c.rank == card.rank)
    return total


# --- Looking ahead ---
#
# For the best few plays, deal the unseen cards out at random and play the rest of the hand, everyone
# making simple plays, then score the board it ends on. Done a few times with different cards, the
# average shows what a play leads to: who gets stuck behind a block, what a jack really stops.

def deal_unseen(game: Game, me: Player, odds: CardOdds, rng: random.Random) -> dict[str, list[Card]]:
    """Hands the others might hold: the right number of cards each, from the ones not seen yet."""
    unseen = [Card(r, JOKER_SUITS[0] if r == JOKER else "S") for r, n in odds.unseen.items() for _ in range(n)]
    rng.shuffle(unseen)
    return {p.color: list(me.hand) if p is me else [unseen.pop() for _ in p.hand if unseen]
            for p in game.players}


def _quick_score(players: list[Player], team: set[str]) -> float:
    return sum(player_value(p) if p.color in team else -OPPONENT_WEIGHT * player_value(p) for p in players)


def play_out(game: Game, players: list[Player], hands: dict[str, list[Card]], skip: bool) -> list[Player]:
    """The board after the rest of the hand, from the player after the current one. ``hands`` are
    used up. ``skip``: a jack was just laid. Each player makes the play that looks best at once."""
    order = [p.color for p in game.players]
    teams = {p.color: {t.color for t in game.team(p)} for p in game.players}
    mates = {p.color: tuple(t.color for t in game.teammates(p)) for p in game.players}
    turn = game.current_idx
    for _ in range(LOOK_PLAYS):
        if not any(hands.values()):
            break
        turn = next(i % len(order) for i in range(turn + 1, turn + 1 + len(order)) if hands[order[i % len(order)]])
        color = order[turn]
        hand = hands[color]
        if skip:  # jacked: lay the card they'd miss least (a jack passes it on)
            card = min(hand, key=lambda c: SKIP_PREFERENCE.index(c.rank))
            hand.remove(card)
            skip = card.rank == JACK or card.is_joker
            continue
        best = None
        control = _control(players, color, mates[color])
        for card in {c.rank: c for c in hand}.values():
            for rank, board in _next_boards(players, control, card):
                score = _quick_score(board, teams[color]) + (JACK_SKIP if rank == JACK else 0)
                if best is None or score > best[0]:
                    best = score, card, board, rank == JACK
        if best is None:
            hand.clear()  # can't play: folds
            continue
        _score, card, players, skip = best
        hand.remove(card)
        if all(p.has_won() for p in players if p.color in teams[color]):
            break
    return players


def look_ahead(game: Game, odds: CardOdds, plays: list[tuple[float, Play]], rng: random.Random) -> list[tuple[float, Play]]:
    """Add what each play leads to, on average, to its score. Every play is tried against the same
    hands, so luck in the deal doesn't favour one over another."""
    me = game.current_player
    team = {p.color for p in game.team(me)}
    partners = len(team) > 1
    totals = [0.0] * len(plays)
    started = time.perf_counter()
    deals = 0
    while deals < LOOK_DEALS and (not deals or time.perf_counter() - started < LOOK_SECONDS):
        deals += 1
        hands = deal_unseen(game, me, odds, rng)
        for i, (_score, (card, move, as_rank)) in enumerate(plays):
            trial = copy_pegs(game.players)
            apply_move(trial, me.color, move)
            left = {c: list(h) for c, h in hands.items()}
            left[me.color].remove(card)
            end = play_out(game, trial, left, (as_rank or card.rank) == JACK)
            totals[i] += evaluate(end, team, partners=partners)
            if all(p.has_won() for p in end if p.color in team):
                totals[i] += WIN_BONUS
            elif any(all(p.has_won() for p in game_team) for game_team in _other_teams(game, end, team)):
                totals[i] -= WIN_BONUS
    return [(score + LOOK_WEIGHT * total / deals, play) for (score, play), total in zip(plays, totals)]


def _other_teams(game: Game, players: list[Player], team: set[str]) -> list[list[Player]]:
    by_color = {p.color: p for p in players}
    return [[by_color[t.color] for t in game.team(p)] for p in game.players if p.color not in team]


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
    started = time.perf_counter()
    candidates: list[tuple[float, Play]] = []  # (how it looks at a glance, play)
    # Cards of the same rank play the same, and different ways to split a 7 often end the same:
    # score each board once. (Two 7s and three pegs out would otherwise mean minutes per play.)
    hand = list({str(c) if c.is_joker else c.rank: c for c in reversed(player.hand)}.values())
    options = card_options(player.hand, card) if card is not None else card_options(hand)
    if card is None:  # both jokers play the same, too
        options = list({("J*" if c.is_joker else c.rank, r): (c, r) for c, r in options}.values())
    team = {p.color for p in game.team(player)}
    partners = len(team) > 1
    options.sort(key=lambda o: SPLIT_RANK in (o[0].rank, o[1]))  # 7s last, so they can't crowd out the rest
    for option, as_rank in options:
        boards: dict[tuple, tuple[Move, list[Player]]] = {}
        for move in game.each_legal_move(option, as_rank):
            if (candidates or boards) and time.perf_counter() - started > LIST_SECONDS:
                break
            trial = copy_pegs(game.players)
            apply_move(trial, player.color, move)
            boards.setdefault(tuple((p.pos, p.blocking) for pl in trial for p in pl.pegs), (move, trial))
        found = [(evaluate(trial, team, partners=partners), (option, move, as_rank)) for move, trial in boards.values()]
        found.sort(key=lambda p: p[0], reverse=True)
        candidates += found[:SHORTLIST]
    if not candidates:
        raise RuntimeError(f"{player.color} has no legal play (should have folded)")
    candidates.sort(key=lambda p: p[0], reverse=True)
    plays: list[tuple[float, Play]] = []
    for _glance, play in candidates:
        if plays and time.perf_counter() - started > THINK_SECONDS:
            break
        plays.append((score_play(game, odds, *play), play))
    if LOOK_DEALS and len(plays) > 1 and time.perf_counter() - started < THINK_SECONDS:
        plays.sort(key=lambda p: p[0], reverse=True)
        plays = look_ahead(game, odds, plays[:LOOK_CHOICES], rng)
    best_score = max(score for score, _play in plays)
    return rng.choice([play for score, play in plays if score >= best_score - 1e-9])
