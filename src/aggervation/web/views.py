"""What each person sees of a game (sent to their page), and the admin portal's views of it.

``RoomViews`` is mixed into ``Room`` (see rooms.py): it only reads the room. A player's view hides
everyone else's cards.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from ..cards import parse_card
from ..replay import turn_paths
from ..rules import SPLIT_RANK
from . import settings
from .settings import PLAYING

if TYPE_CHECKING:
    from .rooms import Member


class RoomViews:
    """The views part of ``Room``: it uses the room's fields and seat helpers."""

    # --- What each person sees ---

    def view(self, token: str) -> dict:
        me = self.members.get(token)
        host = self.acting_host()
        seats = {}
        for color in self.order:
            holder = self.holder(color)
            seats[color] = {
                "kind": self.seat_kind(color),
                "name": self.computer_name if color in self.computers else (holder.name if holder else None),
                "connected": holder.connected if holder else True,
                "host": bool(holder and holder.token == host),
            }
        data = {
            "type": "state",
            "code": self.code,
            "phase": self.phase,
            "partners": self.partners,
            "seat_count": self.seat_count,
            "team_size": self.team_size,
            "hard": self.hard,
            "seats": seats,
            "you": {
                "name": me.name if me else None,
                "seat": me.seat if me else None,
                "host": token == host,
            },
            "watchers": [m.name for m in self.members.values() if m.seat is None and m.connected],
            "game": self._game_view(me) if self.game else None,
        }
        return data

    def _game_view(self, me: Member | None) -> dict:
        game = self.game
        assert game is not None
        current = game.current_player
        reviewing = self.reviewing() and game.previous_hand is not None
        laid = current.hand[self.laid] if self.laid is not None and self.phase == PLAYING else None
        players = {}
        for p in game.players:
            partner = game.partner_of(p)
            players[p.color] = {
                "cards": len(p.hand),
                # Face down in front of them (a laid card is face up with their played cards).
                "face_down": len(p.hand) - (1 if laid and p is current else 0),
                "played": [card_json(c) for c in game.played[p.color]],
                "folded": p.color in game.folded,
                "all_home": p.has_won(),
                "partner": partner.color if partner else None,
                "team": [t.color for t in game.teammates(p)],
                "control": game.controlled_color(p),
                "controls": game.controlled_colors(p),
            }
        view = {
            "turn_seq": self.turn_seq,
            "deal": game.deal_number,
            "hand_number": game.hand_number + 1,
            "dealer": game.dealer.color,
            "current": current.color,
            "control": game.controlled_color(),
            "controls": game.controlled_colors(),
            "skip_pending": game.skip_pending,
            "skip_by": game.skip_by if game.skip_pending else None,  # who jacked the current player
            "jacked": game.last_jacked,  # the last play was a jacked player laying a card
            "folded": game.last_folded,  # who folded after the last play, in order (and if in the next hand)
            "fold_look": self.fold_look(),  # seconds to look at the new cards before showing those folds
            "winners": [p.color for p in game.winners()],
            "log": game.log[-settings.LOG_LINES:],
            "last_moved": [list(k) for k in game.last_moved],
            "paths": game.last_paths,  # the route each peg took in the last play, to show it moving
            "players": players,
            "pegs": pegs_json(game.players),
            "hand": [],
            "folded_hand": [],  # your own cards, if you folded this hand: shown until the fold is announced
            "moves": None,
            "joker": None,
            "playable": None,
            "blocked_by": None,
            "laid": {"color": current.color, "index": self.laid, "card": card_json(laid)} if laid else None,
            "review": None,
        }
        if reviewing:
            prev = game.previous_hand
            view["review"] = {
                "played": {c: [card_json(x) for x in cards] for c, cards in prev["played"].items()},
                "folded": sorted(prev["folded"]),
                "seconds": max(0.0, self.review_until - time.monotonic()),
            }
        if me and me.seat:
            seat_player = game.player(me.seat)
            view["hand"] = [card_json(c) for c in seat_player.hand]
            if me.seat in game.folded:
                # Someone stuck folds as soon as the hand is dealt, so their hand is already empty.
                fold = next((e for e in reversed(game.history)
                             if e["event"] == "fold" and e["color"] == me.seat), None)
                view["folded_hand"] = [card_json(parse_card(c)) for c in fold["cards"]] if fold else []
            if me.seat == current.color and self.phase == PLAYING and not game.skip_pending:
                # A 7's moves aren't listed: the page asks for them a piece at a time (see seven()).
                own = current.color
                view["moves"] = [
                    [] if card.rank == SPLIT_RANK or card.is_joker
                    else [move_json(m, own) for m in game.legal_moves(card)]
                    for card in current.hand
                ]
                # A joker's moves, for each card it could be played as (a 7's, again, aren't listed).
                ranks = game.joker_ranks() if any(c.is_joker for c in current.hand) else []
                joker = {r: [] if r == SPLIT_RANK else [move_json(m, own) for m in game.legal_moves(
                    next(c for c in current.hand if c.is_joker), r)] for r in ranks}
                view["joker"] = [joker if c.is_joker else None for c in current.hand]
                view["playable"] = [
                    game.can_play(card) if card.rank == SPLIT_RANK or card.is_joker else bool(moves)
                    for card, moves in zip(current.hand, view["moves"])
                ]
                # For a card that can't move: whose blocking peg(s) are in the way, if that's why.
                view["blocked_by"] = [
                    [] if ok else game.blocked_by(card) for card, ok in zip(current.hand, view["playable"])
                ]
        return view

    # --- For the admin portal ---

    def summary(self, now: float | None = None) -> dict:
        """One line in the admin portal's list of games."""
        now = time.monotonic() if now is None else now
        game = self.game
        return {
            "code": self.code,
            "phase": self.phase,
            "partners": self.partners,
            "players": self.seat_count,
            "team_size": self.team_size,
            "hard": self.hard,
            "seats": self.seats_info(),
            "people": sum(1 for m in self.members.values() if m.connected),
            "deal": game.deal_number if game else None,
            "hand": game.hand_number + 1 if game else None,
            "plays": sum(1 for e in game.history if e["event"] in ("play", "skipped")) if game else 0,
            "winners": [p.color for p in game.winners()] if game else [],
            "idle_seconds": round(now - self.last_change),
        }

    def admin_view(self) -> dict:
        """Everything about the game, every hand face up, with its whole history (admins only)."""
        game = self.game
        laid = None
        if game and self.laid is not None and self.phase == PLAYING:
            laid = {"color": game.current_player.color, "card": str(game.current_player.hand[self.laid])}
        return {
            "type": "admin_state",
            "summary": self.summary(),
            "laid": laid,
            "reviewing": self.reviewing(),
            "game": game.to_state() if game else None,
            "paths": self._turn_paths(),
        }

    def _turn_paths(self) -> list[list[dict]]:
        """How the pegs moved in each turn so far. Kept between updates, so each one only works out
        the turns since the last."""
        if self.game is None:
            return []
        game, paths = self.replay_paths
        if game is not self.game:
            game, paths = self.game, []
        paths = paths + turn_paths(game.history, len(game.players), start=len(paths))
        self.replay_paths = game, paths
        return paths


def card_json(card) -> dict:
    return {"rank": card.rank, "suit": card.suit, "label": card.label}


def move_json(move, own: str) -> dict:
    """``own``: the player's colour; ``color`` says whose pegs ``peg`` is (a teammate's, once
    the player's own are all home)."""
    return {
        "kind": move.kind.value,
        "color": move.color or own,
        "peg": move.peg,
        "target": list(move.target) if move.target else None,
    }


def pegs_json(players) -> list[dict]:
    return [
        {
            "color": peg.color,
            "num": peg.number,
            "zone": peg.pos.zone.value,
            "index": peg.pos.index,
            "blocking": peg.blocking,
        }
        for p in players
        for peg in p.pegs
    ]
