"""Playing cards and the deck."""

from __future__ import annotations

import random
from dataclasses import dataclass

RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
SUITS = ["S", "H", "D", "C"]  # spades, hearts, diamonds, clubs
# The 6-player deck adds two jokers, which are wild: played as any rank.
# They are written "JOKERR" (red) and "JOKERB" (black).
JOKER = "JOKER"
JOKER_SUITS = ["R", "B"]


@dataclass(frozen=True)
class Card:
    rank: str
    suit: str

    def __post_init__(self):
        if self.rank == JOKER:
            if self.suit not in JOKER_SUITS:
                raise ValueError(f"Invalid card: {self.rank}{self.suit}")
        elif self.rank not in RANKS or self.suit not in SUITS:
            raise ValueError(f"Invalid card: {self.rank}{self.suit}")

    def __str__(self) -> str:
        return f"{self.rank}{self.suit}"

    @property
    def is_joker(self) -> bool:
        return self.rank == JOKER

    @property
    def label(self) -> str:
        """Display form: just the rank, e.g. '10', or 'Joker'. Suits play no part in the game,
        and leaving them off lets the rank be drawn bigger on a phone."""
        if self.is_joker:
            return "Joker"
        return self.rank


def parse_card(text) -> Card:
    """A card from its ``str()`` form, e.g. '10H' or 'JOKERR'. Raises ValueError if it isn't one."""
    if not isinstance(text, str) or len(text) < 2:
        raise ValueError(f"Bad card {text!r}")
    return Card(text[:-1], text[-1])


def full_deck(jokers: bool = False) -> list[Card]:
    cards = [Card(rank, suit) for suit in SUITS for rank in RANKS]
    if jokers:
        cards += [Card(JOKER, s) for s in JOKER_SUITS]
    return cards


class Deck:
    """A shuffled deck (52 cards, or 54 with the jokers) that cards are dealt from."""

    def __init__(self, rng: random.Random | None = None, jokers: bool = False):
        self.rng = rng or random.Random()
        self.cards: list[Card] = full_deck(jokers)
        self.rng.shuffle(self.cards)

    def __len__(self) -> int:
        return len(self.cards)

    def draw(self) -> Card:
        if not self.cards:
            raise IndexError("Deck is empty")
        return self.cards.pop()
