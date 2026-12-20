"""Core data types: where pegs are and who owns them."""

from __future__ import annotations

from dataclasses import KW_ONLY, dataclass, field
from enum import Enum

from .boards import Board
from .cards import Card

# Each board's seats and track length are in boards.py: read them from the player's ``board``.
PEGS_PER_PLAYER = 4
HOME_LEN = 4


class Zone(Enum):
    BASE = "base"
    TRACK = "track"
    HOME = "home"


@dataclass(frozen=True)
class PegPos:
    """Where a peg is. ``index`` is the base slot, track hole, or home slot."""

    zone: Zone
    index: int

    @staticmethod
    def base(slot: int) -> PegPos:
        return PegPos(Zone.BASE, slot)

    @staticmethod
    def track(hole: int, track_len: int | None = None) -> PegPos:
        """A track hole. Pass the board's ``track_len`` to wrap past the last hole. There's no
        4-player default: wrapping by 96 on the 6-player board once sent Yellow's pegs (start 96)
        out onto Red's start."""
        if track_len is not None:
            hole %= track_len
        elif hole < 0:
            raise ValueError(f"Track hole {hole} needs a track length to wrap")
        return PegPos(Zone.TRACK, hole)

    @staticmethod
    def home(slot: int) -> PegPos:
        return PegPos(Zone.HOME, slot)


@dataclass
class Peg:
    color: str
    number: int  # 0-3, identifies the peg within its player
    pos: PegPos
    # Steps forward from this player's start hole (the home entry hole is 6 before the
    # start: 90 on the 4-player board, 138 on the 6-player one).
    # Holes between the home entry and the start count as negative: a peg
    # there is just behind its start and must go round.
    travelled: int = 0
    # True when the peg came straight out of base onto its start hole (with an
    # A or K). Nobody may jump, land on, or kill it until it moves off.
    blocking: bool = False


@dataclass
class Player:
    color: str
    pegs: list[Peg]
    hand: list[Card] = field(default_factory=list)
    _: KW_ONLY
    board: Board  # required: a 4-player default once hid a 6-player bug

    @property
    def start_index(self) -> int:
        return self.board.players[self.color]["start_index"]

    @property
    def home_entry_index(self) -> int:
        return self.board.players[self.color]["home_entry_index"]

    def pegs_in(self, zone: Zone) -> list[Peg]:
        return [p for p in self.pegs if p.pos.zone is zone]

    def has_won(self) -> bool:
        return all(p.pos.zone is Zone.HOME for p in self.pegs)
