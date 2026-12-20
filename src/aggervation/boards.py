"""The boards: 4 players or 6. Hole positions come from the generated layout modules."""

from __future__ import annotations

from dataclasses import dataclass

from . import layout_data, layout_data_6


@dataclass(frozen=True, eq=False)
class Board:
    seats: int  # how many players
    order: tuple[str, ...]  # colours in turn order (clockwise)
    viewbox: tuple[float, float]
    track: list  # hole coordinates, in the direction of play
    players: dict  # per colour: start_index, home_entry_index, base and home hole coordinates
    hand_sizes: tuple[int, ...]  # cards per hand within one deal (one full deck)
    jokers: bool  # whether the deck has the two jokers
    team_sizes: tuple[int, ...]  # the team sizes the host can choose (1 = everyone for themselves)

    @property
    def track_len(self) -> int:
        return len(self.track)

    def start_index(self, color: str) -> int:
        return self.players[color]["start_index"]

    def layout(self) -> dict:
        """The board as the web page draws it."""
        return {"seats": self.seats, "order": list(self.order), "viewbox": self.viewbox,
                "track": self.track, "players": self.players}


BOARD_4 = Board(
    seats=4,
    order=("RED", "GREEN", "BLUE", "YELLOW"),
    viewbox=layout_data.VIEWBOX,
    track=layout_data.TRACK,
    players=layout_data.PLAYERS,
    # "4 Player - One 5 card hand & two 4 card hands per deal" (4 x 13 = 52 cards).
    hand_sizes=(5, 4, 4),
    jokers=False,
    team_sizes=(1, 2),
)

BOARD_6 = Board(
    seats=6,
    order=("RED", "GREEN", "ORANGE", "BLUE", "YELLOW", "PURPLE"),
    viewbox=layout_data_6.VIEWBOX,
    track=layout_data_6.TRACK,
    players=layout_data_6.PLAYERS,
    # A 5-card hand then a 4-card hand: 6 x 9 = 54, the deck with both jokers.
    hand_sizes=(5, 4),
    jokers=True,
    team_sizes=(1, 2, 3),
)

BOARDS = {b.seats: b for b in (BOARD_4, BOARD_6)}
ALL_COLORS = tuple(dict.fromkeys(c for b in BOARDS.values() for c in b.order))


def board_for(seats) -> Board:
    """The board for a number of players. Raises ValueError for any other number."""
    if seats not in BOARDS:
        raise ValueError(f"No {seats}-player board")
    return BOARDS[seats]
