"""Work out how the pegs moved in each turn of a recorded game, so a replay can show them moving.

A game's history keeps where the pegs were after each play and what the move was, but not every hole
they passed. This rebuilds those routes the way the game made them (``Game.last_paths``), so it works
for games recorded before replays could show moves.
"""

from __future__ import annotations

import re

from .game import Game
from .models import PegPos, Zone
from .rules import Move, MoveKind, home_entry_steps, travelled_at

_PEG_RE = re.compile(r"([bth])(\d+)(\*?)")
_ZONES = {zone.value[0]: zone for zone in Zone}
_FORWARD_RE = re.compile(r"moved peg (\d+) (forward|back) (\d+)")
_SWAP_RE = re.compile(r"swapped peg (\d+) with ([A-Z]+) peg (\d+)")
_PART_RE = re.compile(r"(?:([A-Z]+) )?peg (\d+) x(\d+)")


def _place_pegs(game: Game, snapshot: list[str]) -> None:
    """Set the board from ``Game.peg_snapshot()``."""
    pegs = [(player, peg) for player in game.players for peg in player.pegs]
    for (player, peg), text in zip(pegs, snapshot, strict=True):
        zone, index, blocking = _PEG_RE.fullmatch(text).groups()
        peg.pos, peg.blocking = PegPos(_ZONES[zone], int(index)), bool(blocking)
        if peg.pos.zone is Zone.BASE:
            peg.travelled = 0
        elif peg.pos.zone is Zone.HOME:
            peg.travelled = home_entry_steps(peg.color, player.board) + 1 + peg.pos.index
        else:
            peg.travelled = travelled_at(peg.color, peg.pos.index, player.board)


def _read_move(event: dict) -> Move:
    """The move a play made, from its description (see ``Move.describe()``)."""
    text = event["move"]
    if m := _FORWARD_RE.fullmatch(text):
        kind = MoveKind.FORWARD if m[2] == "forward" else MoveKind.BACKWARD
        return Move(kind, peg=int(m[1]) - 1, steps=int(m[3]))
    if m := _SWAP_RE.fullmatch(text):
        return Move(MoveKind.SWAP, peg=int(m[1]) - 1, target=(m[2], int(m[3]) - 1))
    if text.startswith("split"):
        parts = [(color, int(num) - 1, int(steps)) for color, num, steps in _PART_RE.findall(text)]
        return Move(MoveKind.SPLIT, splits=tuple((n, s) for c, n, s in parts if not c),
                    partner_splits=tuple((c, n, s) for c, n, s in parts if c))
    # Out of base: the text doesn't say which peg, but it's the one that left base.
    peg = next(num for color, num, was, _ in event["moved"]
               if color == event["pegs_of"] and was.startswith(Zone.BASE.value))
    return Move(MoveKind.ENTER, peg=peg)


def turn_paths(history: list[dict], seats: int, start: int = 0) -> list[list[dict]]:
    """For each event from ``start`` on, the legs its pegs travelled, in the form of
    ``Game.last_paths``. Empty for events that moved nothing, or that can't be worked out."""
    game = Game(seats=seats)  # only its board and pegs are used
    before = next((e["pegs"] for e in reversed(history[:start]) if e.get("pegs")), None)
    paths = []
    for event in history[start:]:
        legs: list[dict] = []
        after = event.get("pegs")
        if event.get("event") == "play" and before and after:
            try:
                _place_pegs(game, after)
                ended = game._positions()
                _place_pegs(game, before)
                routes = game._routes(event["pegs_of"], _read_move(event))
                legs = game._peg_paths(routes, game._positions(), ended)
            except (KeyError, ValueError, TypeError, AttributeError, IndexError, StopIteration):
                legs = []  # a damaged record: the replay just shows where the pegs ended up
        paths.append(legs)
        before = after or before
    return paths
