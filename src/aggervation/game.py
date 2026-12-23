"""Game flow: dealing, turns, and playing cards through the rules.

No pygame here, so it can be tested without a window.
"""

from __future__ import annotations

import dataclasses
import random
from collections import Counter
from collections.abc import Iterator
from typing import ClassVar

from .boards import Board, board_for
from .cards import RANKS, Card, Deck, full_deck, parse_card
from .models import (
    HOME_LEN,
    PEGS_PER_PLAYER,
    Peg,
    PegPos,
    Player,
    Zone,
)
from .rules import (
    SPLIT_RANK,
    IllegalMove,
    Move,
    MoveKind,
    SevenChoice,
    apply_move,
    board_problems,
    each_legal_move,
    has_legal_move,
    is_legal_seven,
    position_after,
    seven_choices,
    seven_move,
    seven_preview,
)
from .versioning import Migration, upgrade

JACK = "J"


def _migrate_state_1(data: dict) -> dict:
    """Version 1 was 4-player only, with partners on or off."""
    data["seats"] = 4
    data["team_size"] = 2 if data.pop("partners") else 1
    return data


class Game:
    def __init__(
        self,
        colors: list[str] | None = None,
        rng: random.Random | None = None,
        partners: bool = True,
        seats: int = 4,
        team_size: int | None = None,
    ):
        self.board: Board = board_for(seats)
        colors = colors or list(self.board.order)
        if list(colors) != list(self.board.order):
            raise ValueError("Players must be " + ", ".join(self.board.order))
        self.rng = rng or random.Random()
        # Teammates are spaced evenly round the table: with teams of 2 they sit opposite
        # each other (Red & Blue, ...); with teams of 3, every other seat.
        self.team_size = team_size if team_size is not None else (2 if partners else 1)
        if self.team_size not in self.board.team_sizes:
            raise ValueError(f"Teams of {self.team_size} don't work with {seats} players")
        self.players = [
            Player(c, [Peg(c, n, PegPos.base(n)) for n in range(PEGS_PER_PLAYER)], board=self.board)
            for c in colors
        ]
        self.discard: list[Card] = []
        self.dealer_idx = 0
        self.current_idx = 0
        self.deal_number = 0  # how many deals (full decks) have started
        self.hand_number = 0  # 0, 1, 2 within the current deal
        # Set by a jack: the current player must play a card without moving.
        self.skip_pending = False
        self.skip_by: str | None = None  # who played the jack that's skipping the current player
        self.skip_jack: str | None = None  # ...and which jack (e.g. "JD")
        # The last play, if it was a skipped player laying a card: who, who jacked them, which jack.
        self.last_jacked: dict | None = None
        # Who folded (in order) since the last card was played or hand dealt, so the page can announce it.
        self.last_folded: list[str] = []
        # With hold_deal, a finished hand waits (deal_pending) for deal_next_hand() instead of the
        # next hand being dealt at once, so nobody sees new cards while the last hand is looked over.
        self.hold_deal = False
        self.deal_pending = False
        self.log: list[str] = []  # what happened, newest last
        self.last_moved: set[tuple[str, int]] = set()
        # The route each peg took in the last play, so the page can show it moving (see peg_paths).
        self.last_paths: list[dict] = []
        self.folded: set[str] = set()  # players sitting out the rest of this hand
        # Cards each player has laid face up this hand, in order.
        self.played: dict[str, list[Card]] = {c: [] for c in colors}
        # The hand that just finished (cards laid, who folded), so everyone can look it over.
        self.previous_hand: dict | None = None
        # Everything that's happened since the start: every hand dealt (with each player's cards),
        # every card played, every fold. Kept with the saved game, for looking into problems.
        self.history: list[dict] = []
        self.deck = Deck(self.rng)
        self._start_deal()
        self._fold_stuck_players()

    # --- Queries ---

    def problems(self) -> list[str]:
        """Everything that doesn't add up, as plain sentences (empty when all is well): pegs that
        disagree about where they are (see rules.board_problems), cards missing or doubled, and
        turn details that point nowhere. A broken game still loads, so it can be looked into."""
        problems = board_problems(self.players)
        colors = [p.color for p in self.players]
        if colors != list(self.board.order):
            problems.append(f"The seats are {colors}, not {list(self.board.order)}")
        if not 0 <= self.current_idx < len(self.players):
            problems.append(f"It's seat {self.current_idx}'s turn, which doesn't exist")
        if not 0 <= self.dealer_idx < len(self.players):
            problems.append(f"Seat {self.dealer_idx} is dealing, which doesn't exist")
        if not self.folded <= set(colors):
            problems.append(f"Unknown players folded: {sorted(self.folded - set(colors))}")
        cards = Counter(self.deck.cards) + Counter(self.discard)
        for player in self.players:
            cards += Counter(player.hand)
        expected = Counter(full_deck(self.board.jokers))
        missing, extra = expected - cards, cards - expected
        if missing:
            problems.append("Missing cards: " + ", ".join(sorted(map(str, missing.elements()))))
        if extra:
            problems.append("Extra cards: " + ", ".join(sorted(map(str, extra.elements()))))
        return problems

    @property
    def current_player(self) -> Player:
        return self.players[self.current_idx]

    @property
    def dealer(self) -> Player:
        return self.players[self.dealer_idx]

    def player(self, color: str) -> Player:
        return next(p for p in self.players if p.color == color)

    def peg_at(self, pos: PegPos, color: str | None = None) -> Peg | None:
        """The peg at a position. Base and home slots belong to a player, so pass ``color`` for those."""
        for player in self.players:
            if pos.zone is not Zone.TRACK and player.color != color:
                continue
            for peg in player.pegs:
                if peg.pos == pos:
                    return peg
        return None

    @property
    def last_action(self) -> str:
        return self.log[-1] if self.log else ""

    @property
    def partners(self) -> bool:
        """Whether players are in teams."""
        return self.team_size > 1

    @property
    def seats(self) -> int:
        return self.board.seats

    def teammates(self, player: Player) -> list[Player]:
        """``player``'s teammates (not ``player``), in turn order after them."""
        n = len(self.players)
        gap = n // self.team_size
        idx = self.players.index(player)
        return [self.players[(idx + k * gap) % n] for k in range(1, self.team_size)]

    def partner_of(self, player: Player) -> Player | None:
        """The first teammate after ``player`` (the only one, with teams of 2)."""
        mates = self.teammates(player)
        return mates[0] if mates else None

    def team(self, player: Player) -> list[Player]:
        return [player, *self.teammates(player)]

    def controlled_colors(self, player: Player | None = None) -> list[str]:
        """Whose pegs ``player`` may move: their own, or once all theirs are home, any
        teammate's who isn't finished (they pick one with each card)."""
        player = player or self.current_player
        if not player.has_won():
            return [player.color]
        return [t.color for t in self.teammates(player) if not t.has_won()] or [player.color]

    def controlled_color(self, player: Player | None = None) -> str:
        """Whose pegs ``player`` moves (the first choice, with several teammates to help)."""
        return self.controlled_colors(player)[0]

    def finish_on(self, player: Player) -> tuple[str, ...]:
        """The teammates whose pegs ``player``'s 7 may move once all ``player``'s pegs are home
        (before the 7 or partway through it): every one who isn't finished, so one 7 can be
        split across two teammates' pegs."""
        return tuple(t.color for t in self.teammates(player) if not t.has_won())

    def _moves_for(self, player: Player, card: Card) -> list[Move]:
        """Every legal move with ``card`` (already a plain card, not a joker) for ``player``."""
        return list(self._each_move(player, card))

    def _each_move(self, player: Player, card: Card) -> Iterator[Move]:
        """The same, one at a time: a 7 over two teammates' pegs can go thousands of ways."""
        finish_on = self.finish_on(player)
        if card.rank == SPLIT_RANK:
            # A 7 is always played as yourself: its parts say whose pegs they move.
            yield from each_legal_move(self.players, player.color, card, finish_on)
            return
        for control in self.controlled_colors(player):
            for move in each_legal_move(self.players, control, card, finish_on):
                yield move if control == player.color else dataclasses.replace(move, color=control)

    def _has_move(self, player: Player, cards: list[Card]) -> bool:
        plain = [c for c in cards if not c.is_joker]
        if any(c.is_joker for c in cards):
            plain += [Card(r, "S") for r in RANKS]
        finish_on = self.finish_on(player)
        sevens = [c for c in plain if c.rank == SPLIT_RANK][:1]
        others = [c for c in plain if c.rank != SPLIT_RANK]
        return (any(has_legal_move(self.players, control, others, finish_on)
                    for control in self.controlled_colors(player))
                or (bool(sevens) and has_legal_move(self.players, player.color, sevens, finish_on)))

    @staticmethod
    def played_as(card: Card, as_rank: str | None) -> Card:
        """The card the rules see: a joker stands for ``as_rank``; any other card for itself."""
        if card.is_joker:
            if as_rank not in RANKS:
                raise IllegalMove("Choose what card the joker is")
            return Card(as_rank, "S")
        if as_rank not in (None, card.rank):
            raise IllegalMove(f"{card.label} can only be played as itself")
        return card

    def joker_ranks(self) -> list[str]:
        """The ranks the current player could play a joker as right now."""
        if self.skip_pending:
            return []
        return [r for r in RANKS if self._has_move(self.current_player, [Card(r, "S")])]

    def winners(self) -> list[Player]:
        """The winning player, or a whole team once all of its pegs are home."""
        for player in self.players:
            team = self.team(player)
            if all(p.has_won() for p in team):
                return team
        return []

    def winner(self) -> Player | None:
        winners = self.winners()
        return winners[0] if winners else None

    def winner_names(self) -> str:
        return " & ".join(p.color for p in self.winners())

    def legal_moves(self, card: Card, as_rank: str | None = None, even_if_skipped: bool = False) -> list[Move]:
        """Moves the current player could make with ``card`` (none while skipped by a jack,
        unless ``even_if_skipped``: what they could do if they hadn't been).
        A joker needs ``as_rank``: the card it's played as."""
        if self.skip_pending and not even_if_skipped:
            return []
        return self._moves_for(self.current_player, self.played_as(card, as_rank))

    def each_legal_move(self, card: Card, as_rank: str | None = None) -> Iterator[Move]:
        """The current player's legal moves, one at a time, for a caller that may stop early."""
        if not self.skip_pending:
            yield from self._each_move(self.current_player, self.played_as(card, as_rank))

    def can_play(self, card: Card) -> bool:
        """Can the current player move with ``card``? (Cheaper than listing every move.)"""
        if self.skip_pending:
            return False
        return self._has_move(self.current_player, [card])

    def blocked_by(self, card: Card, as_rank: str | None = None) -> list[str]:
        """If ``card`` can't move only because blocking pegs are in the way: whose they are."""
        if self.skip_pending:
            return []
        cards = [self.played_as(card, as_rank)] if as_rank or not card.is_joker else [card]
        player = self.current_player
        if self._has_move(player, cards):
            return []
        blockers = [p for pl in self.players for p in pl.pegs if p.blocking]
        found = []
        for peg in blockers:
            peg.blocking = False  # would the card work if this one weren't blocking?
            try:
                if self._has_move(player, cards):
                    found.append(peg.color)
            finally:
                peg.blocking = True
        if not found and blockers:  # only with several out of the way at once
            for peg in blockers:
                peg.blocking = False
            try:
                if self._has_move(player, cards):
                    found = [p.color for p in blockers]
            finally:
                for peg in blockers:
                    peg.blocking = True
        return sorted(set(found), key=self.board.order.index)

    # A 7 is chosen one piece at a time (see rules.seven_choices). It's always played as the
    # current player: once their pegs are home, its parts may move any unfinished teammate's.
    def seven_choices(self, segments) -> list[SevenChoice]:
        player = self.current_player
        return seven_choices(self.players, player.color, self.finish_on(player), segments)

    def seven_preview(self, segments):
        player = self.current_player
        return seven_preview(self.players, player.color, self.finish_on(player), segments)

    def seven_move(self, segments) -> Move:
        player = self.current_player
        return seven_move(player.color, self.finish_on(player), segments)

    # --- Saving and restoring (for troubleshooting) ---

    STATE_VERSION = 2
    # When the saved shape changes: bump STATE_VERSION and add {old_version: step} here, where the
    # step turns version-N data into version N + 1 (see versioning.py). Old saves then still load.
    STATE_MIGRATIONS: ClassVar[dict[int, Migration]] = {1: _migrate_state_1}

    def to_state(self) -> dict:
        """Everything needed to rebuild this game exactly, as plain JSON-able data."""
        return {
            "version": self.STATE_VERSION,
            "seats": self.board.seats,
            "team_size": self.team_size,
            "players": [
                {
                    "color": p.color,
                    "hand": [str(c) for c in p.hand],
                    "pegs": [
                        {"zone": g.pos.zone.value, "index": g.pos.index,
                         "travelled": g.travelled, "blocking": g.blocking}
                        for g in p.pegs
                    ],
                }
                for p in self.players
            ],
            "deck": [str(c) for c in self.deck.cards],
            "discard": [str(c) for c in self.discard],
            "dealer_idx": self.dealer_idx,
            "current_idx": self.current_idx,
            "deal_number": self.deal_number,
            "hand_number": self.hand_number,
            "skip_pending": self.skip_pending,
            "skip_by": self.skip_by,
            "skip_jack": self.skip_jack,
            "folded": sorted(self.folded),
            "deal_pending": self.deal_pending,
            "played": {c: [str(card) for card in cards] for c, cards in self.played.items()},
            "last_moved": sorted([c, n] for c, n in self.last_moved),
            "log": list(self.log),
            "history": list(self.history),
        }

    @classmethod
    def from_state(cls, data: dict, rng: random.Random | None = None) -> Game:
        """Rebuild a game saved with ``to_state``. Raises ValueError if the data doesn't fit."""
        try:
            return cls._from_state(data, rng)
        except ValueError:
            raise
        except (KeyError, TypeError, IndexError, AttributeError) as e:
            raise ValueError(f"Bad game state: {e!r}") from e

    @classmethod
    def _from_state(cls, data: dict, rng: random.Random | None) -> Game:
        data = upgrade(data, cls.STATE_VERSION, cls.STATE_MIGRATIONS, "game state")
        game = cls.__new__(cls)
        game.rng = rng or random.Random()
        board = game.board = board_for(data["seats"])
        order = list(board.order)
        game.team_size = data["team_size"]
        if game.team_size not in board.team_sizes:
            raise ValueError(f"Bad team size {game.team_size!r}")
        colors = [p["color"] for p in data["players"]]
        if colors != order:
            raise ValueError("Players must be " + ", ".join(order))
        card = parse_card

        def num(value, lo: int, hi: int) -> int:
            if not isinstance(value, int) or isinstance(value, bool) or not lo <= value < hi:
                raise ValueError(f"Bad number {value!r}")
            return value

        size = board.track_len
        limits = {Zone.BASE: PEGS_PER_PLAYER, Zone.TRACK: size, Zone.HOME: HOME_LEN}
        game.players = []
        for pdata in data["players"]:
            color = pdata["color"]
            if len(pdata["pegs"]) != PEGS_PER_PLAYER:
                raise ValueError(f"{color} needs {PEGS_PER_PLAYER} pegs")
            pegs = []
            for n, g in enumerate(pdata["pegs"]):
                zone = Zone(g["zone"])
                pos = PegPos(zone, num(g["index"], 0, limits[zone]))
                pegs.append(Peg(color, n, pos, num(g["travelled"], -size, 2 * size),
                                bool(g["blocking"])))
            game.players.append(Player(color, pegs, [card(c) for c in pdata["hand"]], board=board))

        game.deck = Deck(game.rng, jokers=board.jokers)
        game.deck.cards = [card(c) for c in data["deck"]]
        game.discard = [card(c) for c in data["discard"]]
        game.dealer_idx = num(data["dealer_idx"], 0, board.seats)
        game.current_idx = num(data["current_idx"], 0, board.seats)
        game.deal_number = num(data["deal_number"], 0, 10**9)
        game.hand_number = num(data["hand_number"], 0, len(board.hand_sizes))
        game.skip_pending = bool(data["skip_pending"])
        game.skip_by = data.get("skip_by") if data.get("skip_by") in order else None
        game.skip_jack = str(data["skip_jack"]) if data.get("skip_jack") else None
        game.last_jacked = None
        game.last_folded = []
        game.hold_deal = False
        game.deal_pending = bool(data.get("deal_pending", False))  # older copies didn't have it
        game.folded = {c for c in data["folded"] if c in order}
        played = data.get("played") or {}  # older copies didn't have it
        game.played = {c: [card(x) for x in played.get(c, [])] for c in order}
        game.previous_hand = None
        game.last_moved = {(c, num(n, 0, PEGS_PER_PLAYER)) for c, n in data["last_moved"]
                           if c in order}
        game.log = [str(line) for line in data["log"]]
        game.last_paths = []
        history = data.get("history") or []  # older copies didn't have it
        if not isinstance(history, list) or not all(isinstance(e, dict) for e in history):
            raise ValueError("Bad game history")
        game.history = list(history)
        if not game.current_player.hand and not game.winner() and not game.deal_pending:
            raise ValueError("The current player has no cards")
        return game

    # --- Dealing ---

    def _left_of(self, idx: int) -> int:
        return (idx + 1) % len(self.players)

    def _start_deal(self) -> None:
        self.deck = Deck(self.rng, jokers=self.board.jokers)
        self.discard.clear()
        self.deal_number += 1
        self.hand_number = 0
        self._deal_hand()

    def _deal_hand(self) -> None:
        """Deal one card at a time, starting left of the dealer, who also plays first."""
        self.folded.clear()
        self.played = {p.color: [] for p in self.players}
        # Card effects end with the hand: a jack laid last doesn't skip anyone in the next one.
        self.skip_pending = False
        self.skip_by = self.skip_jack = None
        size = self.board.hand_sizes[self.hand_number]
        first = self._left_of(self.dealer_idx)
        for _ in range(size):
            for offset in range(len(self.players)):
                self.players[(first + offset) % len(self.players)].hand.append(self.deck.draw())
        self.current_idx = first
        self.history.append({
            "event": "deal",
            "deal": self.deal_number,
            "hand": self.hand_number + 1,
            "dealer": self.dealer.color,
            "hands": {p.color: [str(c) for c in p.hand] for p in self.players},
            "pegs": self.peg_snapshot(),
        })

    # --- Turns ---

    def play_card(self, card: Card, move: Move | None = None, as_rank: str | None = None) -> None:
        """The current player plays ``card`` with ``move``.

        Normally a move is required. The exception is a player skipped by a
        jack, who plays a card without moving (``move=None``). Players who
        can't move at all fold automatically when their turn comes.

        A joker is played as ``as_rank``. A skipped player may lay one as a
        jack (``as_rank="J"``) to pass the skip on.
        """
        if self.winner():
            raise IllegalMove("The game is over")
        if self.deal_pending:
            raise IllegalMove("The next hand hasn't been dealt yet")
        player = self.current_player
        if card not in player.hand:
            raise IllegalMove(f"{player.color} does not hold {card}")

        label = card.label
        if card.is_joker and as_rank:
            label = f"Joker (as {as_rank})"
        if self.skip_pending:
            if move is not None:
                raise IllegalMove("A jack was played: play a card without moving")
            laid = self.played_as(card, as_rank) if card.is_joker and as_rank else card
            # Laying another jack passes the skip along; anything else ends it.
            self.last_jacked = {"color": player.color, "by": self.skip_by, "jack": self.skip_jack,
                                "laid": str(card)}
            self.skip_pending = laid.rank == JACK
            self.last_moved = set()
            self.last_paths = []
            self.log.append(f"{player.color} was skipped and laid {label}")
            event = {"event": "skipped", "color": player.color, "card": str(card),
                     "by": self.last_jacked["by"], "jack": self.last_jacked["jack"]}
            if card.is_joker and as_rank:
                event["as"] = as_rank
        else:
            effective = self.played_as(card, as_rank)
            if move is None:
                if not self._moves_for(player, effective):
                    raise IllegalMove(f"{label} can't move; play a different card")
                raise IllegalMove(f"Choose how to move with {label}")
            controls = self.controlled_colors(player)
            if effective.rank == SPLIT_RANK:
                controls = [player.color]  # a 7 is played as yourself; its parts say whose pegs
            elif move.color is None and controls != [player.color] and len(controls) == 1:
                move = dataclasses.replace(move, color=controls[0])  # only one teammate to help
            control = move.color or player.color
            if control not in controls:
                raise IllegalMove("You can't move those pegs")
            finish_on = self.finish_on(player)
            if effective.rank == SPLIT_RANK:
                # Checked directly: a 7 chosen piece by piece may move a peg more than once, and
                # listing every 7 can be slow (thousands, with two teammates' pegs to spread over).
                if not is_legal_seven(self.players, control, finish_on, move):
                    raise IllegalMove("That move isn't allowed")
            elif move not in self._moves_for(player, effective):
                if not self._moves_for(player, effective):
                    raise IllegalMove(f"{label} can't move; play a different card")
                raise IllegalMove("That move isn't allowed")
            before = self._positions()
            routes = self._routes(control, move)
            apply_move(self.players, control, move)
            after = self._positions()
            self.last_moved = {k for k in before if before[k] != after[k]}
            self.last_paths = self._peg_paths(routes, before, after)
            card_label = label
            action = f"{player.color} {card_label}: {move.describe()}"
            if control != player.color:
                action = f"{player.color} {card_label} (for {control}): {move.describe()}"
            sent = self._sent_to_base(before, player.color)
            if sent:
                action += f", sent {' & '.join(sent)} back to base"
            self.log.append(action)
            self.skip_pending = effective.rank == JACK
            event = {
                "event": "play",
                "color": player.color,
                "card": str(card),
                "pegs_of": control,
                "move": move.describe(),
                # Each peg that moved: [color, peg number, from, to] (positions as "zone:index").
                "moved": [
                    [c, n, f"{before[(c, n)].zone.value}:{before[(c, n)].index}",
                     f"{after[(c, n)].zone.value}:{after[(c, n)].index}"]
                    for c, n in sorted(self.last_moved)
                ],
                "text": action,
                "pegs": self.peg_snapshot(),
            }
            if card.is_joker:
                event["as"] = as_rank
            self.last_jacked = None

        # A jack (played, or laid while skipped) skips the next player.
        self.skip_by, self.skip_jack = (player.color, str(card)) if self.skip_pending else (None, None)
        player.hand.remove(card)
        self.discard.append(card)
        self.played[player.color].append(card)
        self.history.append(event)
        if self.winner():
            self.log.append(f"{self.winner_names()} WIN!")
            self.history.append({"event": "win", "winners": [p.color for p in self.winners()]})
            return
        self.last_folded = []
        self._next_player()
        self._fold_stuck_players()

    def peg_snapshot(self) -> list[str]:
        """Every peg in a few characters, players in order, pegs 1-4: 'b0' base, 't37' track,
        'h2' home; '*' marks a peg blocking its start. Lets a replay redraw the board at any point."""
        return [
            f"{peg.pos.zone.value[0]}{peg.pos.index}{'*' if peg.blocking else ''}"
            for pl in self.players
            for peg in pl.pegs
        ]

    def _routes(self, control: str, move: Move) -> list[list[tuple[tuple[str, int], list[PegPos]]]]:
        """Before a move is made: the holes each moving peg will pass through.

        Returned as steps in the order they happen, each a list of (peg, holes) moving together:
        one step per part of a 7 (in the order the player chose), both pegs of a swap at once.
        """
        pegs = {(p.color, p.number): p for pl in self.players for p in pl.pegs}

        def along(color: str, num: int, travelled: int, steps: int) -> list[PegPos]:
            """The holes a peg passes going forward (or back, if ``steps`` < 0) along its own way round."""
            start = board.start_index(color)
            holes = []
            for k in range(1, abs(steps) + 1):
                t = travelled + (k if steps > 0 else -k)
                holes.append(position_after(color, t, board) or PegPos.track(start + t, size))
            return holes

        board, size = self.board, self.board.track_len
        mover = (control, move.peg)
        if move.kind is MoveKind.ENTER:
            return [[(mover, [PegPos.track(board.start_index(control), size)])]]
        if move.kind is MoveKind.FORWARD:
            return [[(mover, along(control, move.peg, pegs[mover].travelled, move.steps))]]
        if move.kind is MoveKind.BACKWARD:
            start = board.start_index(control)
            t = pegs[mover].travelled
            return [[(mover, [PegPos.track(start + t - k, size) for k in range(1, move.steps + 1)])]]
        if move.kind is MoveKind.SWAP:
            return [[(mover, [pegs[move.target].pos]), (move.target, [pegs[mover].pos])]]
        steps = []
        travelled = {k: p.travelled for k, p in pegs.items()}
        for color, num, n in move.segments(control):  # SPLIT: a 7's parts, in order
            steps.append([((color, num), along(color, num, travelled[(color, num)], n))])
            travelled[(color, num)] += n
        return steps

    def _peg_paths(self, steps, before, after) -> list[dict]:
        """For the page: every leg of the move, in order, as holes from where the peg was.

        Legs with the same ``step`` move together; steps play one after another. A peg sent back
        to base flies home in the step right after the one that knocked it off.
        """
        hole = lambda pos: {"zone": pos.zone.value, "index": pos.index}
        now = dict(before)  # where each peg is as the legs play out
        legs: list[dict] = []
        step_no = 0

        def leg(key, holes):
            legs.append({"color": key[0], "num": key[1], "step": step_no,
                         "path": [hole(now[key])] + [hole(h) for h in holes]})
            now[key] = holes[-1]

        for group in steps:
            moved_holes = set()
            for key, holes in group:
                if holes:
                    leg(key, holes)
                    moved_holes.update(h for h in holes if h.zone is Zone.TRACK)
            # Pegs knocked home by this step: they sat on a track hole it passed or landed on.
            movers = {key for key, _ in group}
            hit = [k for k, pos in now.items()
                   if k not in movers and pos in moved_holes
                   and after[k].zone is Zone.BASE and pos.zone is not Zone.BASE]
            step_no += 1
            if hit:
                for k in sorted(hit):
                    leg(k, [after[k]])
                step_no += 1
        # Anything not where it ended up yet (shouldn't happen) goes straight there at the end.
        for k in sorted(k for k in before if now[k] != after[k]):
            leg(k, [after[k]])
        return legs

    def _positions(self) -> dict[tuple[str, int], PegPos]:
        return {(p.color, p.number): p.pos for pl in self.players for p in pl.pegs}

    def _sent_to_base(self, before: dict[tuple[str, int], PegPos], mover: str) -> list[str]:
        sent = []
        for pl in self.players:
            for peg in pl.pegs:
                was = before[(peg.color, peg.number)]
                if peg.pos.zone is Zone.BASE and was.zone is not Zone.BASE:
                    sent.append(peg.color if peg.color != mover else f"own peg {peg.number + 1}")
        return sent

    def _next_player(self) -> None:
        """Pass the turn to the next player still holding cards, or deal the next hand."""
        if any(p.hand for p in self.players):
            idx = self._left_of(self.current_idx)
            while not self.players[idx].hand:  # folded players sit out
                idx = self._left_of(idx)
            self.current_idx = idx
            return
        # Everyone is out of cards: next hand, or a fresh deal with the next dealer.
        self.previous_hand = {
            "played": {c: list(cards) for c, cards in self.played.items()},
            "folded": set(self.folded),
        }
        self.deal_pending = True
        if not self.hold_deal:
            self._deal_following_hand()

    def deal_next_hand(self) -> None:
        """Deal the hand that's waiting (see hold_deal); anyone who can't move then folds."""
        if not self.deal_pending:
            raise IllegalMove("No hand is waiting to be dealt")
        self.last_folded = []
        self.last_jacked = None
        self.last_moved = set()
        self.last_paths = []
        self._deal_following_hand()
        self._fold_stuck_players()

    def _deal_following_hand(self) -> None:
        """The next hand, or a fresh deal with the next dealer."""
        self.deal_pending = False
        self.hand_number += 1
        if self.hand_number < len(self.board.hand_sizes):
            self._deal_hand()
        else:
            self.dealer_idx = self._left_of(self.dealer_idx)
            self._start_deal()

    def _fold_stuck_players(self) -> None:
        """A player whose cards can't move folds the rest of this hand."""
        while not self.skip_pending and not self.deal_pending:
            player = self.current_player
            if self._has_move(player, player.hand):
                return
            self.log.append(f"{player.color} can't play and folds ({len(player.hand)} cards)")
            self.history.append({"event": "fold", "color": player.color, "cards": [str(c) for c in player.hand]})
            self.folded.add(player.color)
            self.last_folded.append(player.color)
            self.discard.extend(player.hand)
            player.hand.clear()
            self._next_player()
