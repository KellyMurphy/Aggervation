"""Card rules: which moves a card allows, and carrying them out.

House rules (see basics/rules.txt):
  A   Get out of base, or move 1.
  K   Get out of base, or move 13.
  J   Move 11. The next player must play a card without moving; if they also
      lay a jack, the skip passes on. (Handled in game.py.)
  10  Swap one of your pegs in play with another peg in play. The only card
      that can move someone's blocking peg off its start.
  7   Split 7 steps among your pegs. Any peg you pass over (even your own)
      goes back to base. Can't bring a peg out of base.
  6   Move one of your pegs backwards 6.
  Others move their face value (Q = 12).
  Start spot: a peg brought straight out of base with A/K blocks everything:
      no peg may pass, land on, or kill it until it moves off.
  Home: pegs in home are safe; no peg may jump another in the home row.

Other rules the house rules don't spell out:
  - Landing on any peg sends it back to base, your own included.
  - Normal moves may jump over pegs (except a blocking peg, or any peg in home).
  - A peg reaching its home entry must turn into home, by an exact count.
    A 6 that leaves the peg on or before its home entry (e.g. backing up
    6 from its start) is a shortcut: the next move can turn into home.
  - A 7 must use all 7 steps.

Partners (opposite seats: Red & Blue, Green & Yellow):
  - You play your own pegs until all of them are home, then your partner's
    (including bringing them out of base).
  - A 7 that brings your last peg home may finish on your partner's pegs.
  - Partner pegs are otherwise like anyone else's: landing on one sends it to base.
  - A team wins when all 8 of its pegs are home.

Six players (see docs/six-player.md): the same rules on a bigger board, with two
jokers that can be played as any card (handled in game.py), and teams of 2 or 3.
On a team of 3, once your pegs are home each card may move any unfinished
teammate's pegs, and a 7 may be split across both teammates' pegs (also the rest
of a 7 that brings your last peg home).
Wherever these functions take ``partner`` it may be one colour or several.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import Enum
from itertools import permutations

from .boards import Board
from .cards import Card
from .models import HOME_LEN, PEGS_PER_PLAYER, Peg, PegPos, Player, Zone

CARD_STEPS = {
    "A": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7,
    "8": 8, "9": 9, "10": 10, "J": 11, "Q": 12, "K": 13,
}
ENTER_RANKS = {"A", "K"}
BACKWARD_RANK, BACKWARD_STEPS = "6", 6
SPLIT_RANK, SPLIT_TOTAL = "7", 7
SWAP_RANK = "10"


class IllegalMove(ValueError):
    pass


class MoveKind(Enum):
    ENTER = "enter"
    FORWARD = "forward"
    BACKWARD = "backward"
    SWAP = "swap"
    SPLIT = "split"


@dataclass(frozen=True)
class Move:
    kind: MoveKind
    peg: int | None = None  # the mover's peg number (all kinds except SPLIT)
    steps: int = 0  # FORWARD / BACKWARD
    target: tuple[str, int] | None = None  # SWAP: (color, peg number) to trade places with
    splits: tuple[tuple[int, int], ...] = ()  # SPLIT: (peg number, steps), applied in order
    # SPLIT with teammates: once your pegs are all home (before the 7, or partway through it),
    # the rest of it moves your teammates' pegs, any of them: (color, peg number, steps).
    # Applied after ``splits``.
    partner_splits: tuple[tuple[str, int, int], ...] = ()
    # Whose pegs ``peg`` and ``splits`` refer to when it isn't the player's own: a player whose
    # pegs are all home moves a teammate's (see Game.controlled_colors). None means the player's.
    color: str | None = None

    def segments(self, color: str) -> list[tuple[str, int, int]]:
        """A 7's parts as (color, peg number, steps), in order."""
        return [(color, n, s) for n, s in self.splits] + list(self.partner_splits)

    def describe(self) -> str:
        if self.kind is MoveKind.ENTER:
            return "brought a peg out of base"
        if self.kind is MoveKind.FORWARD:
            return f"moved peg {self.peg + 1} forward {self.steps}"
        if self.kind is MoveKind.BACKWARD:
            return f"moved peg {self.peg + 1} back {self.steps}"
        if self.kind is MoveKind.SWAP:
            color, num = self.target
            return f"swapped peg {self.peg + 1} with {color} peg {num + 1}"
        parts = [f"peg {n + 1} x{s}" for n, s in self.splits]
        parts += [f"{c} peg {n + 1} x{s}" for c, n, s in self.partner_splits]
        return f"split 7: {', '.join(parts)}"


# --- Geometry ---

def home_entry_steps(color: str, board: Board) -> int:
    """How far from its start a peg is when it reaches its home entry hole."""
    info = board.players[color]
    return (info["home_entry_index"] - info["start_index"]) % board.track_len


def position_after(color: str, travelled: int, board: Board) -> PegPos | None:
    """Where a peg ``travelled`` steps from its start sits, or None if past the end of home."""
    entry = home_entry_steps(color, board)
    if travelled <= entry:
        return PegPos.track(board.start_index(color) + travelled, board.track_len)
    slot = travelled - entry - 1
    return PegPos.home(slot) if slot < HOME_LEN else None


def travelled_at(color: str, hole: int, board: Board) -> int:
    """Steps-from-start for a peg dropped onto ``hole`` (by a swap).

    Holes between the home entry and the start count as just behind the start.
    """
    progress = (hole - board.start_index(color)) % board.track_len
    return progress if progress <= home_entry_steps(color, board) else progress - board.track_len


# --- Board helpers ---

def board_of(players: list[Player]) -> Board:
    return players[0].board


def allies_of(partner: str | Iterable[str] | None) -> tuple[str, ...]:
    """The teammates a 7 may finish on, from one colour, several, or None."""
    if partner is None:
        return ()
    return (partner,) if isinstance(partner, str) else tuple(partner)


def _player(players: list[Player], color: str) -> Player:
    return next(p for p in players if p.color == color)


def peg_at(players: list[Player], pos: PegPos, owner: str) -> Peg | None:
    """The peg at ``pos``. Base and home holes are private, so only ``owner``'s pegs count there."""
    for player in players:
        if pos.zone is not Zone.TRACK and player.color != owner:
            continue
        for peg in player.pegs:
            if peg.pos == pos:
                return peg
    return None


def send_to_base(players: list[Player], peg: Peg) -> None:
    owner = _player(players, peg.color)
    taken = {p.pos.index for p in owner.pegs if p.pos.zone is Zone.BASE}
    peg.pos = PegPos.base(min(set(range(PEGS_PER_PLAYER)) - taken))
    peg.travelled = 0
    peg.blocking = False


def board_problems(players: list[Player]) -> list[str]:
    """Everything wrong with the pegs, as plain sentences (an empty list means all is well).

    Each peg stores both where it is and how far it has travelled, and these must agree. A bug
    that moved one without the other once put Yellow's pegs on Red's start; this finds that kind
    of thing. Used by the tests after every move, and by the server after every play."""
    board = board_of(players)
    problems: list[str] = []
    holes: dict[int, Peg] = {}
    for player in players:
        if player.board is not board:
            problems.append(f"{player.color} is on a different board")
        if sorted(p.number for p in player.pegs) != list(range(PEGS_PER_PLAYER)):
            problems.append(f"{player.color} doesn't have pegs 1 to {PEGS_PER_PLAYER}")
        slots: dict[tuple[Zone, int], Peg] = {}
        entry = home_entry_steps(player.color, board)
        for peg in player.pegs:
            name = f"{player.color} peg {peg.number + 1}"
            zone, index = peg.pos.zone, peg.pos.index
            if peg.color != player.color:
                problems.append(f"{name} is coloured {peg.color}")
            if peg.blocking and not (zone is Zone.TRACK and peg.travelled == 0):
                problems.append(f"{name} is blocking but isn't on its start")
            if zone is Zone.BASE:
                if not 0 <= index < PEGS_PER_PLAYER:
                    problems.append(f"{name} is in base spot {index}, which doesn't exist")
                if peg.travelled != 0:
                    problems.append(f"{name} is in base but has travelled {peg.travelled}")
            elif zone is Zone.HOME:
                if not 0 <= index < HOME_LEN:
                    problems.append(f"{name} is in home spot {index}, which doesn't exist")
                elif peg.travelled != entry + 1 + index:
                    problems.append(f"{name} is in home spot {index + 1} "
                                    f"but has travelled {peg.travelled}")
            elif not 0 <= index < board.track_len:
                problems.append(f"{name} is on hole {index}, which doesn't exist")
            else:
                expected = travelled_at(player.color, index, board)
                if peg.travelled != expected:
                    problems.append(f"{name} is on hole {index}, which is {expected} from its "
                                    f"start, but has travelled {peg.travelled}")
                if index in holes:
                    other = holes[index]
                    problems.append(f"{name} and {other.color} peg {other.number + 1} "
                                    f"are both on hole {index}")
                holes[index] = peg
            if zone is not Zone.TRACK:
                if (zone, index) in slots:
                    problems.append(f"{name} and peg {slots[zone, index].number + 1} "
                                    f"share a {zone.value} spot")
                slots[zone, index] = peg
    return problems


# --- Carrying out moves ---

def _move_forward(players: list[Player], peg: Peg, steps: int, kill_passed: bool) -> None:
    if peg.pos.zone is Zone.BASE:
        raise IllegalMove("That peg is still in base")
    board = board_of(players)
    for k in range(1, steps + 1):
        travelled = peg.travelled + k
        pos = position_after(peg.color, travelled, board)
        if pos is None:
            raise IllegalMove("That would go past the end of home")
        other = peg_at(players, pos, peg.color)
        if other is None:
            continue
        if pos.zone is Zone.HOME:
            raise IllegalMove("Pegs can't jump or land on each other in home")
        if other.blocking:
            raise IllegalMove("A peg on its start spot is blocking the way")
        # Landing on any peg, even your own, sends it back to base; a 7 sends back every peg it passes.
        if k == steps or kill_passed:
            send_to_base(players, other)
    peg.pos = position_after(peg.color, peg.travelled + steps, board)
    peg.travelled += steps
    peg.blocking = False


def _move_backward(players: list[Player], peg: Peg, steps: int) -> None:
    if peg.pos.zone is not Zone.TRACK:
        raise IllegalMove("Only pegs on the track can move backwards")
    board = board_of(players)
    start, size = board.start_index(peg.color), board.track_len
    for k in range(1, steps + 1):
        pos = PegPos.track(start + peg.travelled - k, size)
        other = peg_at(players, pos, peg.color)
        if other is None:
            continue
        if other.blocking:
            raise IllegalMove("A peg on its start spot is blocking the way")
        if k == steps:  # landing on any peg, even your own, sends it back to base
            send_to_base(players, other)
    peg.pos = PegPos.track(start + peg.travelled - steps, size)
    # Where the peg now sits is what counts: backing onto (or past) your home
    # entry means your next forward move turns into home.
    peg.travelled = travelled_at(peg.color, peg.pos.index, board)
    peg.blocking = False


def _enter(players: list[Player], peg: Peg) -> None:
    if peg.pos.zone is not Zone.BASE:
        raise IllegalMove("That peg isn't in base")
    board = board_of(players)
    start = PegPos.track(board.start_index(peg.color), board.track_len)
    other = peg_at(players, start, peg.color)
    if other is not None:  # whoever's it is (even yours) goes back to base
        if other.blocking:
            raise IllegalMove("Your start spot is blocked")
        send_to_base(players, other)
    peg.pos = start
    peg.travelled = 0
    peg.blocking = True


def _swap(peg: Peg, other: Peg, board: Board) -> None:
    if peg is other:
        raise IllegalMove("Pick a different peg to swap with")
    if peg.pos.zone is not Zone.TRACK or other.pos.zone is not Zone.TRACK:
        raise IllegalMove("Both pegs must be on the track")
    peg.pos, other.pos = other.pos, peg.pos
    for p in (peg, other):
        p.travelled = travelled_at(p.color, p.pos.index, board)
        p.blocking = False


def apply_move(players: list[Player], color: str, move: Move) -> None:
    """Carry out ``move`` for ``color`` (or ``move.color``, if set). May leave ``players``
    half-changed if it raises."""
    color = move.color or color
    own = _player(players, color).pegs
    kind = move.kind
    if kind is MoveKind.ENTER:
        _enter(players, own[move.peg])
    elif kind is MoveKind.FORWARD:
        _move_forward(players, own[move.peg], move.steps, kill_passed=False)
    elif kind is MoveKind.BACKWARD:
        _move_backward(players, own[move.peg], move.steps)
    elif kind is MoveKind.SWAP:
        target_color, target_num = move.target
        _swap(own[move.peg], _player(players, target_color).pegs[target_num], board_of(players))
    elif kind is MoveKind.SPLIT:
        segments = move.segments(color)
        if seven_used(segments) != SPLIT_TOTAL:
            raise IllegalMove("A 7 must use all 7 steps")
        # Whether these are really teammates is checked when the move is chosen (legal_moves,
        # is_legal_seven); here, only that your own pegs are home first.
        apply_segments(players, color, {c for c, _, _ in move.partner_splits}, segments)


def apply_segments(players: list[Player], color: str, partner, segments) -> None:
    """Carry out parts of a 7, given as (color, peg number, steps), in order.

    A peg may appear more than once. Teammates' pegs (any of ``partner``) may only move once
    all of ``color``'s pegs are home.
    """
    own = _player(players, color).pegs
    allies = allies_of(partner)
    for seg_color, num, steps in segments:
        if steps <= 0:
            raise IllegalMove("Each part of a 7 must move at least 1 step")
        if seg_color != color:
            if seg_color not in allies:
                raise IllegalMove("A 7 can only move your own pegs")
            if not all(p.pos.zone is Zone.HOME for p in own):
                raise IllegalMove("You can only move your partner's pegs once all yours are home")
        _move_forward(players, _player(players, seg_color).pegs[num], steps, kill_passed=True)


def apply_partial_split(players: list[Player], segments, color: str | None = None,
                        partner: str | None = None) -> None:
    """Apply the first part(s) of a 7, given as (color, peg number, steps).

    Used to preview a 7 while the player is still choosing.
    """
    if color is None:
        for seg_color, num, steps in segments:
            _move_forward(players, _player(players, seg_color).pegs[num], steps, kill_passed=True)
    else:
        apply_segments(players, color, partner, segments)


def copy_pegs(players: list[Player]) -> list[Player]:
    """A copy of the board (pegs only) that can be changed freely. Pegs are built directly, not
    with copy.copy: this runs a great many times while finding moves, and is several times faster."""
    return [
        Player(p.color, [Peg(g.color, g.number, g.pos, g.travelled, g.blocking) for g in p.pegs], board=p.board)
        for p in players
    ]


# --- Finding legal moves ---

def _compositions(total: int, parts: int) -> Iterator[tuple[int, ...]]:
    if parts == 1:
        yield (total,)
        return
    for first in range(1, total - parts + 2):
        for rest in _compositions(total - first, parts - 1):
            yield (first, *rest)


def _split_candidates(
    peg_numbers: list[int], total: int = SPLIT_TOTAL
) -> Iterator[tuple[tuple[int, int], ...]]:
    for count in range(1, min(len(peg_numbers), total) + 1):
        for order in permutations(peg_numbers, count):
            for parts in _compositions(total, count):
                yield tuple(zip(order, parts))


def _signature(players: list[Player]) -> tuple:
    """Where every peg is, to tell boards apart."""
    return tuple((p.pos, p.travelled, p.blocking) for pl in players for p in pl.pegs)


def _ally_splits(players: list[Player], allies: tuple[str, ...], left: int,
                 ) -> Iterator[tuple[tuple[Segment, ...], list[Player]]]:
    """Every different way to use ``left`` steps of a 7 on the teammates' pegs (any of them, in
    any order, a peg more than once): (parts, board after). Lazy, so asking whether there is
    one stops at the first.

    It searches by the board each part leaves, not by the order of the parts: many orders end
    the same way, and trying every order over two teammates' 8 pegs would be far too slow."""
    seen: set[tuple] = set()

    def walk(board, segs, left):
        key = (_signature(board), left)
        if key in seen:
            return
        seen.add(key)
        if left == 0:
            yield segs, board
            return
        for ally in allies:
            for peg in _player(board, ally).pegs:
                if peg.pos.zone is Zone.BASE:
                    continue
                for steps in range(1, left + 1):
                    trial = copy_pegs(board)
                    try:
                        _move_forward(trial, _player(trial, ally).pegs[peg.number], steps, kill_passed=True)
                    except IllegalMove:
                        break  # past the end of home, or a blocker in the way: further fails too
                    yield from walk(trial, add_seven_steps(segs, ally, peg.number, steps), left - steps)

    yield from walk(players, (), left)


def _own_parts_home(players: list[Player], color: str, max_used: int,
                    ) -> Iterator[tuple[tuple[tuple[int, int], ...], list[Player]]]:
    """Ways to bring all of ``color``'s pegs home with up to ``max_used`` steps of a 7 (none, if
    they're home already): (parts, board after)."""
    pegs = _player(players, color).pegs
    if any(p.pos.zone is Zone.BASE for p in pegs):
        return  # can't get every peg home this turn
    if all(p.pos.zone is Zone.HOME for p in pegs):
        yield (), players
        return
    in_play = [p.number for p in pegs]
    for used in range(1, max_used + 1):
        for own_part in _split_candidates(in_play, used):
            trial = copy_pegs(players)
            try:
                for num, steps in own_part:
                    _move_forward(trial, _player(trial, color).pegs[num], steps, kill_passed=True)
            except IllegalMove:
                continue
            if all(p.pos.zone is Zone.HOME for p in _player(trial, color).pegs):
                yield own_part, trial


def _partner_seven_candidates(players: list[Player], color: str, allies: tuple[str, ...]) -> Iterator[Move]:
    """7s that move teammates' pegs: once all your pegs are home, before the 7 or with part of it."""
    for own_part, trial in _own_parts_home(players, color, SPLIT_TOTAL - 1):
        left = SPLIT_TOTAL - sum(s for _, s in own_part)
        for rest, _board in _ally_splits(trial, allies, left):
            yield Move(MoveKind.SPLIT, splits=own_part, partner_splits=rest)


def _is_legal(players: list[Player], color: str, move: Move) -> bool:
    trial = copy_pegs(players)  # pegs only; much cheaper than a deepcopy
    try:
        apply_move(trial, color, move)
    except IllegalMove:
        return False
    return True


def _candidates(players: list[Player], color: str, card: Card) -> list[Move]:
    """Every move the card could mean, legal or not."""
    pegs = _player(players, color).pegs
    on_track = [p for p in pegs if p.pos.zone is Zone.TRACK]
    in_play = [p for p in pegs if p.pos.zone is not Zone.BASE]
    in_base = [p for p in pegs if p.pos.zone is Zone.BASE]

    if card.rank == SWAP_RANK:
        everyone_on_track = [p for pl in players for p in pl.pegs if p.pos.zone is Zone.TRACK]
        candidates = [
            Move(MoveKind.SWAP, peg=a.number, target=(b.color, b.number))
            for a in on_track
            for b in everyone_on_track
            if b is not a
        ]
    elif card.rank == SPLIT_RANK:
        candidates = [
            Move(MoveKind.SPLIT, splits=s) for s in _split_candidates([p.number for p in in_play])
        ]
    elif card.rank == BACKWARD_RANK:
        candidates = [Move(MoveKind.BACKWARD, peg=p.number, steps=BACKWARD_STEPS) for p in on_track]
    else:
        steps = CARD_STEPS[card.rank]
        candidates = [Move(MoveKind.FORWARD, peg=p.number, steps=steps) for p in in_play]
        if card.rank in ENTER_RANKS and in_base:
            # All base pegs are alike; offer one.
            candidates.insert(0, Move(MoveKind.ENTER, peg=in_base[0].number))

    return candidates


def each_legal_move(players: list[Player], color: str, card: Card, partner=None) -> Iterator[Move]:
    """The legal moves, lazily (see legal_moves). Teammate 7s are found by playing them out (see _ally_splits),
    so they're legal already and aren't checked again."""
    for move in _candidates(players, color, card):
        if _is_legal(players, color, move):
            yield move
    if card.rank == SPLIT_RANK and allies_of(partner):
        yield from _partner_seven_candidates(players, color, allies_of(partner))


def legal_moves(players: list[Player], color: str, card: Card, partner=None) -> list[Move]:
    """Legal moves with ``card`` for ``color``'s pegs.

    ``partner``: the teammate (or teammates) whose pegs a 7 may move once all of ``color``'s
    pegs are home.
    """
    return list(each_legal_move(players, color, card, partner))


def outcomes(players: list[Player], color: str, card: Card) -> Iterator[tuple[Move, list[Player]]]:
    """Each legal move with ``card`` and the board it leaves, for looking ahead quickly. A 7 is
    only moved whole, by one peg: every way of splitting it would be far too many."""
    if card.rank == SPLIT_RANK:
        moves = [Move(MoveKind.SPLIT, splits=((p.number, SPLIT_TOTAL),))
                 for p in _player(players, color).pegs if p.pos.zone is not Zone.BASE]
    else:
        moves = _candidates(players, color, card)
    for move in moves:
        trial = copy_pegs(players)
        try:
            apply_move(trial, color, move)
        except IllegalMove:
            continue
        yield move, trial


def has_legal_move(players: list[Player], color: str, cards: list[Card], partner=None) -> bool:
    """True if any of ``cards`` has a legal move. Stops at the first one found."""
    return any(True for card in cards for _ in each_legal_move(players, color, card, partner))


# --- Choosing a 7 one step at a time ---
#
# A player builds a 7 a piece at a time: move any peg some steps, then any peg
# again (the same one too), until all 7 are used. Until they finish, they can
# take steps back off a peg they've moved (the board is replayed from the start
# of the turn, so anything that peg knocked back returns).

Segment = tuple[str, int, int]  # (color, peg number, steps)


@dataclass(frozen=True)
class SevenChoice:
    """One thing the player can do next while choosing a 7."""

    color: str
    num: int
    steps: int  # forward steps, or negative to take steps back
    segments: tuple[Segment, ...]  # the whole 7 so far if this is chosen
    dest: PegPos  # where the peg ends up
    sent: tuple[tuple[str, int], ...] = ()  # pegs this sends back to base


def seven_used(segments) -> int:
    return sum(s for _, _, s in segments)


def add_seven_steps(segments, color: str, num: int, steps: int) -> tuple[Segment, ...]:
    """The 7 with ``steps`` more on a peg (joined onto the last part if it's the same peg)."""
    segs = [tuple(s) for s in segments]
    if segs and segs[-1][:2] == (color, num):
        segs[-1] = (color, num, segs[-1][2] + steps)
    else:
        segs.append((color, num, steps))
    return tuple(segs)


def take_back_seven_steps(segments, color: str, num: int, steps: int) -> tuple[Segment, ...]:
    """The 7 with ``steps`` taken back off a peg, latest part first."""
    segs = [tuple(s) for s in segments]
    for i in range(len(segs) - 1, -1, -1):
        if steps == 0:
            break
        c, n, s = segs[i]
        if (c, n) != (color, num):
            continue
        cut = min(s, steps)
        segs[i] = (c, n, s - cut)
        steps -= cut
    if steps:
        raise IllegalMove("That peg hasn't moved that far")
    return tuple(seg for seg in segs if seg[2] > 0)


def seven_move(color: str, partner, segments) -> Move:
    """Turn a finished 7 (list of parts) into a Move. Your own pegs' parts must come first."""
    segments = [tuple(s) for s in segments]
    own = tuple((n, s) for c, n, s in segments if c == color)
    theirs = tuple(s for s in segments if s[0] != color)
    if any(c == color for c, _, _ in segments[len(own):]):
        raise IllegalMove("Move your own pegs before your partner's")
    if not {c for c, _, _ in theirs} <= set(allies_of(partner)):
        raise IllegalMove("A 7 can only move your own pegs")
    return Move(MoveKind.SPLIT, splits=own, partner_splits=theirs)


def _partner_started(color: str, segments) -> bool:
    return any(c != color for c, _, _ in segments)


def _board_after(players, color, partner, segments) -> list[Player] | None:
    """The board with ``segments`` played, or None if they aren't allowed."""
    trial = copy_pegs(players)
    try:
        apply_segments(trial, color, partner, segments)
    except IllegalMove:
        return None
    return trial


def can_finish_seven(players, color: str, partner, left: int,
                     partner_only: bool = False) -> bool:
    """Can ``left`` more steps of a 7 be used from this board? ``partner_only``: the 7 has moved
    on to teammates' pegs, so the rest goes on theirs."""
    if left == 0:
        return True
    own = _player(players, color).pegs
    if not partner_only:
        own_in_play = [p.number for p in own if p.pos.zone is not Zone.BASE]
        for split in _split_candidates(own_in_play, left):
            if _board_after(players, color, partner, [(color, n, s) for n, s in split]):
                return True
    allies = allies_of(partner)
    if not allies:
        return False
    for own_part, trial in _own_parts_home(players, color, 0 if partner_only else left - 1):
        if any(True for _ in _ally_splits(trial, allies, left - sum(s for _, s in own_part))):
            return True
    return False


def seven_preview(players, color: str, partner, segments) -> list[Player]:
    """The board with a part-chosen 7 played. Raises IllegalMove if it isn't allowed."""
    board = _board_after(players, color, partner, segments)
    if board is None or seven_used(segments) > SPLIT_TOTAL:
        raise IllegalMove("That 7 isn't allowed")
    return board


def seven_choices(players, color: str, partner, segments) -> list[SevenChoice]:
    """What the player can do next while choosing a 7 (``segments`` = parts chosen so far).

    Raises IllegalMove if the parts so far aren't allowed.
    """
    segments = tuple(tuple(s) for s in segments)
    now = seven_preview(players, color, partner, segments)
    allies = allies_of(partner)
    left = SPLIT_TOTAL - seven_used(segments)
    started = _partner_started(color, segments)
    choices: list[SevenChoice] = []

    # Forward: any of your pegs in play (your partner's once yours are all home).
    movers = [] if started else [p for p in _player(now, color).pegs if p.pos.zone is not Zone.BASE]
    if allies and all(p.pos.zone is Zone.HOME for p in _player(now, color).pegs):
        movers += [p for ally in allies for p in _player(now, ally).pegs if p.pos.zone is not Zone.BASE]
    for peg in movers:
        partner_only = started or peg.color != color
        for steps in range(1, left + 1):
            trial = _board_after(now, color, partner, [(peg.color, peg.number, steps)])
            if trial is None or not can_finish_seven(trial, color, allies, left - steps, partner_only):
                continue
            sent = tuple(
                (p.color, p.number)
                for pl in trial for p in pl.pegs
                if p.pos.zone is Zone.BASE and _player(now, p.color).pegs[p.number].pos.zone is not Zone.BASE
            )
            choices.append(SevenChoice(
                peg.color, peg.number, steps,
                add_seven_steps(segments, peg.color, peg.number, steps),
                _player(trial, peg.color).pegs[peg.number].pos, sent,
            ))

    # Back: take steps off a peg already moved in this 7.
    moved: dict[tuple[str, int], int] = {}
    for c, n, s in segments:
        moved[(c, n)] = moved.get((c, n), 0) + s
    for (c, n), total in moved.items():
        for steps in range(1, total + 1):
            new = take_back_seven_steps(segments, c, n, steps)
            board = _board_after(players, color, partner, new)
            if board is None or not can_finish_seven(
                board, color, allies, SPLIT_TOTAL - seven_used(new), _partner_started(color, new)
            ):
                continue
            choices.append(SevenChoice(c, n, -steps, new, _player(board, c).pegs[n].pos))
    return choices


def is_legal_seven(players, color: str, partner, move: Move) -> bool:
    """A 7 chosen piece by piece (a peg may move more than once): all 7 used, every part allowed."""
    if move.kind is not MoveKind.SPLIT:
        return False
    color = move.color or color
    if not {c for c, _, _ in move.partner_splits} <= set(allies_of(partner)):
        return False
    segments = move.segments(color)
    return seven_used(segments) == SPLIT_TOTAL and _board_after(players, color, partner, segments) is not None
