"""All the games on the server: making and finding them, removing old ones, and keeping the ones
that timed out partway through until their players restore them.
"""

from __future__ import annotations

import time
from collections import OrderedDict

from ..boards import ALL_COLORS
from . import settings
from .rooms import Room, RoomError, iso_time, new_code, normalize_code
from .settings import PLAYING


class RoomManager:
    """All the games being played on this server."""

    ENDED_REMEMBERED = 2000  # codes of removed games, so latecomers hear why it's gone

    def __init__(self):
        self.rooms: dict[str, Room] = {}
        self.ended: OrderedDict[str, str] = OrderedDict()  # code -> why it ended
        self.finished: list[dict] = []  # records of removed rooms' games, waiting to be saved
        self.saved: dict[str, dict] = {}  # code -> a game that timed out partway (see suspend)
        self.saved_changed: set[str] = set()  # saved games to write to disk
        self.saved_removed: set[str] = set()  # saved games to delete from disk

    def create(self, token: str, name: str) -> Room:
        code = new_code(set(self.rooms) | set(self.ended) | set(self.saved))
        room = Room(code=code, host_token=token)
        room.join(token, name)
        # They're not really here until their page connects. If it never does, the game is
        # abandoned like any other.
        room.leave(token)
        self.rooms[code] = room
        return room

    def get(self, code: str) -> Room | None:
        normalized = normalize_code(code)
        return self.rooms.get(normalized) if normalized else None

    def why_ended(self, code: str) -> str | None:
        normalized = normalize_code(code)
        return self.ended.get(normalized) if normalized else None

    def cleanup(self, now: float | None = None, wall: float | None = None) -> list[str]:
        """Remove games everyone left more than settings.ABANDON_AFTER ago, or that nobody has played in for
        settings.IDLE_AFTER. A game partway through is saved for its players to restore (see suspend); the
        rest are over. Also lets go of saved games older than settings.KEEP_SAVED. Returns the removed codes.
        ``now`` is time.monotonic(), ``wall`` is time.time() (both settable for tests)."""
        wall = time.time() if wall is None else wall
        self.expire_saved(wall)
        removed = []
        for code, room in list(self.rooms.items()):
            if room.abandoned(now):
                why = f"everyone had left for {round(settings.ABANDON_AFTER / 60)} minutes"
            elif room.idle(now):
                why = f"nobody had played for {round(settings.IDLE_AFTER / 60)} minutes"
            else:
                continue
            del self.rooms[code]
            if self._suspendable(room):
                self.suspend(room, why, wall)
                self.ended[code] = f"Game {code} was saved because {why}"
            else:
                room._finish("abandoned")
                self.finished.extend(room.finished)
                room.finished = []
                self.ended[code] = f"Game {code} ended: {why}"
            removed.append(code)
        while len(self.ended) > self.ENDED_REMEMBERED:
            self.ended.popitem(last=False)
        return removed

    # --- Saved games: timed out partway through, waiting for a player to restore them ---

    SAVED_VERSION = 1  # shape of a saved entry (the room inside has its own SAVE_VERSION)

    @staticmethod
    def _suspendable(room: Room) -> bool:
        """Worth saving: a game with cards played that a person has a seat in."""
        return (room.phase == PLAYING and room.game is not None and not room.archived and room.worth_keeping()
                and any(m.seat for m in room.members.values()))

    def suspend(self, room: Room, why: str, wall: float) -> None:
        state = room.to_state()
        # Its "abandoned" record is made now, so its times are right, but only kept if nobody
        # restores it.
        room._finish("abandoned")
        record = room.finished.pop() if room.finished else None
        room.finished = []
        self.saved[room.code] = {
            "version": self.SAVED_VERSION,
            "code": room.code,
            "saved_at": wall,
            "why": why,
            "declined": [],  # tokens of players who chose a new game instead
            "record": record,
            "room": state,
        }
        self.saved_changed.add(room.code)

    def _seated(self, entry: dict) -> dict[str, dict]:
        """token -> member, for the people who had a seat in a saved game."""
        return {m["token"]: m for m in entry["room"]["members"] if m.get("seat")}

    def _drop_saved(self, code: str, archive: bool) -> None:
        entry = self.saved.pop(code)
        self.saved_changed.discard(code)
        self.saved_removed.add(code)
        if archive and entry.get("record"):
            self.finished.append(entry["record"])

    def is_saved(self, code: str) -> bool:
        normalized = normalize_code(code)
        return normalized in self.saved if normalized else False

    def saved_for(self, token: str) -> list[dict]:
        """The saved games this person had a seat in and hasn't turned down, newest first. Only
        what the restore question needs; other players' tokens stay private."""
        out = []
        for code, entry in self.saved.items():
            mine = self._seated(entry).get(token)
            if not mine or token in entry["declined"]:
                continue
            room = entry["room"]
            computers = set(room.get("computers", []))
            seats = {m["seat"]: m["name"] for m in room["members"] if m.get("seat")}
            game = room.get("game") or {}
            home = {p.get("color"): sum(1 for g in p.get("pegs", []) if g.get("zone") == "home")
                    for p in game.get("players", [])}
            out.append({
                "code": code,
                "saved_at": iso_time(entry["saved_at"]),
                "why": entry["why"],
                "seat": mine["seat"],
                "players": [
                    {"color": c, "name": "Computer" if c in computers else seats.get(c),
                     "home": home.get(c, 0)}
                    for c in ALL_COLORS if c in computers or c in seats
                ],
            })
        out.sort(key=lambda g: g["saved_at"], reverse=True)
        return out

    def restore_saved(self, code: str, token: str, now: float | None = None) -> Room:
        """Bring a saved game back, with the same code and seats, for everyone who played in it."""
        normalized = normalize_code(code) or ""
        live = self.rooms.get(normalized)
        if live is not None and token in live.members:
            return live  # someone else restored it a moment ago
        entry = self.saved.get(normalized)
        if entry is None or token not in self._seated(entry):
            raise RoomError("That saved game isn't there any more")
        try:
            room = Room.from_state(entry["room"], now)
        except ValueError as e:
            raise RoomError("Sorry, that saved game couldn't be brought back") from e
        self._drop_saved(normalized, archive=False)
        room.dirty = True  # written to active/ at the next save
        self.rooms[normalized] = room
        self.ended.pop(normalized, None)
        return room

    def decline_saved(self, code: str, token: str) -> None:
        """This person would rather start a new game. Once every player has said so, the saved
        game is let go of (and recorded as abandoned)."""
        normalized = normalize_code(code) or ""
        entry = self.saved.get(normalized)
        if entry is None or token not in self._seated(entry):
            return
        if token not in entry["declined"]:
            entry["declined"].append(token)
            self.saved_changed.add(normalized)
        if set(self._seated(entry)) <= set(entry["declined"]):
            self._drop_saved(normalized, archive=True)

    def expire_saved(self, wall: float | None = None) -> list[str]:
        wall = time.time() if wall is None else wall
        old = [code for code, e in self.saved.items() if wall - e["saved_at"] >= settings.KEEP_SAVED]
        for code in old:
            self._drop_saved(code, archive=True)
        return old

    def take_saved_changes(self) -> tuple[list[dict], list[str]]:
        """Saved games to write to disk, and codes of ones to delete, since this was last asked."""
        changed = [self.saved[c] for c in self.saved_changed if c in self.saved]
        removed = sorted(self.saved_removed)
        self.saved_changed, self.saved_removed = set(), set()
        return changed, removed

    def load_saved(self, entries: list[dict]) -> list[str]:
        """Saved games read back after a restart. Returns the codes of any that don't fit."""
        bad = []
        for entry in entries:
            code = entry.get("code") if isinstance(entry, dict) else None
            try:
                if not isinstance(code, str) or normalize_code(code) != code:
                    raise ValueError("Bad game code")
                if entry.get("version") != self.SAVED_VERSION:
                    raise ValueError(f"Unknown saved-game version {entry.get('version')!r}")
                if not isinstance(entry["room"], dict) or not isinstance(entry["room"].get("members"), list):
                    raise ValueError("No room in it")
                entry["saved_at"] = float(entry["saved_at"])
                entry["declined"] = [str(t) for t in entry.get("declined", [])]
                entry.setdefault("why", "it timed out")
            except (KeyError, TypeError, ValueError) as e:
                print(f"Couldn't read saved game {code}: {e}", flush=True)
                if isinstance(code, str):
                    bad.append(code)
                continue
            if code not in self.rooms:
                self.saved[code] = entry
        return bad

    def close(self, code: str, token: str) -> None:
        """The host quits from the waiting room or the end of a game: the game is removed and
        everyone goes back to the first page (the server tells them; see server.py)."""
        room = self.rooms.get(code)
        if room is None:
            return
        room._require_host(token)
        if room.phase == PLAYING:
            raise RoomError("The game is still going")
        self.finished.extend(room.finished)  # a game just won may not have been saved yet
        room.finished = []
        del self.rooms[code]
        self.ended[code] = "The host closed the game"
        while len(self.ended) > self.ENDED_REMEMBERED:
            self.ended.popitem(last=False)

    # --- Keeping games on disk (see store.py) ---

    def take_finished(self) -> list[dict]:
        """Records of games that have finished since this was last asked."""
        out, self.finished = self.finished, []
        for room in self.rooms.values():
            out.extend(room.finished)
            room.finished = []
        return out

    def take_changed(self, everything: bool = False) -> list[dict]:
        """The saved form of every room that's changed since it was last saved (or every room)."""
        out = []
        for room in list(self.rooms.values()):
            if room.dirty or everything:
                room.dirty = False
                out.append(room.to_state())
        return out

    def load(self, states: list[dict], now: float | None = None) -> list[str]:
        """Bring back games saved before a restart. Returns the codes of any that couldn't be."""
        bad = []
        for data in states:
            try:
                room = Room.from_state(data, now)
            except ValueError as e:
                code = data.get("code") if isinstance(data, dict) else None
                print(f"Couldn't bring back saved game {code}: {e}", flush=True)
                if isinstance(code, str):
                    bad.append(code)
                continue
            self.rooms.setdefault(room.code, room)
        return bad
