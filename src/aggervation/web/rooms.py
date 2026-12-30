"""Game rooms for online play: codes, seats, the waiting room, and turns.

No networking here (see server.py), so it can be tested directly.
"""

from __future__ import annotations

import random
import re
import secrets
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import ClassVar

from .. import bot, hard_bot
from ..boards import ALL_COLORS, BOARDS, board_for
from ..cards import Card
from ..game import Game
from ..models import PEGS_PER_PLAYER
from ..rules import SPLIT_RANK, SPLIT_TOTAL, IllegalMove, seven_used
from ..versioning import Migration, upgrade
from . import reports, settings, store
from .settings import LOBBY, OVER, PLAYING
from .views import RoomViews, pegs_json

# Codes look like XU8R-D4FG. Letters/digits that are easy to mix up (I/1/L, O/0) are left out.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_GROUPS, CODE_GROUP_LEN = 2, 4
NAME_MAX = 20


class RoomError(Exception):
    """Something a player asked for isn't allowed (shown to them as a message)."""


def new_code(existing: set[str] | dict, rng: random.Random | None = None) -> str:
    choice = rng.choice if rng else secrets.choice
    while True:
        groups = ["".join(choice(CODE_ALPHABET) for _ in range(CODE_GROUP_LEN)) for _ in range(CODE_GROUPS)]
        code = "-".join(groups)
        if code not in existing:
            return code


def normalize_code(text: str) -> str | None:
    """'xu8r d4fg' -> 'XU8R-D4FG'. None if it can't be a code."""
    chars = re.sub(r"[^A-Za-z0-9]", "", text or "").upper()
    if len(chars) != CODE_GROUPS * CODE_GROUP_LEN:
        return None
    return "-".join(chars[i : i + CODE_GROUP_LEN] for i in range(0, len(chars), CODE_GROUP_LEN))


def clean_name(name: str) -> str:
    name = " ".join((name or "").split())[:NAME_MAX]
    return name or "Player"


@dataclass
class Member:
    token: str  # secret id kept in the browser, so a refresh rejoins the same seat
    name: str
    seat: str | None = None
    connected: bool = True
    disconnected_at: float | None = None


@dataclass
class Room(RoomViews):
    code: str
    host_token: str  # whoever made the game: always the host (see acting_host)
    members: dict[str, Member] = field(default_factory=dict)
    computers: set[str] = field(default_factory=set)  # seats played by the computer
    seat_count: int = 4  # 4 or 6 players (see boards.py)
    team_size: int = 2  # 1: everyone for themselves; 2: partners; 3: two teams of 3 (6 players)
    hard: bool = False  # computers play Hard Mode (hard_bot.py) instead of the default bot
    phase: str = LOBBY
    game: Game | None = None
    turn_seq: int = 0  # bumps on every play; stale plays are rejected
    laid: int | None = None  # hand index of the card the current player laid down (it must be played)
    review_until: float | None = None  # end of the pause after a hand, while everyone sees its cards
    just_dealt: bool = False  # the last change was a new hand being dealt (pages show it going round)
    reports_sent: int = 0
    reported: bool = False  # someone (or the server) has sent a bug report about this room
    # A computer's turn that raised an error (see computer_failed). Not saved: a restart tries afresh.
    failures: int = 0
    retry_at: float = 0.0
    failure_reported: bool = False
    # Set once the game has stopped adding up (see _check), so it's reported only once.
    problems_reported: bool = False
    # Automatic bug reports for the server to save (rooms don't write files): see take_reports.
    reports_waiting: list[dict] = field(default_factory=list)
    favourites_given: set[str] = field(default_factory=set)  # settings.NAME_SEATS names already seated
    shown_host: str | None = None  # who everyone was last told is host
    nobody_since: float | None = None  # when the last person left (None while anyone's here)
    last_change: float = field(default_factory=time.monotonic)
    # When a person last did something on purpose (played, sat, chatted...). Reconnecting doesn't
    # count: an idle page reconnects by itself. Not saved: a restart gives everyone a fresh hour.
    last_human: float = field(default_factory=time.monotonic)
    rng: random.Random = field(default_factory=random.Random)
    # The game being played, for its record when it finishes (see _finish and store.py).
    game_id: str | None = None
    started_at: float | None = None  # wall-clock time it started
    restored: bool = False  # the host loaded a copied game state into it (a feature since removed; kept for old saves)
    archived: bool = False  # its record has been made (it's over, or was replaced)
    finished: list[dict] = field(default_factory=list)  # records waiting to be saved to disk
    dirty: bool = True  # changed since it was last saved to disk
    replay_paths: tuple = (None, [])  # (game, how its pegs moved each turn), for the admin viewer; not saved
    chat: list[dict] = field(default_factory=list)  # the last settings.CHAT_KEEP messages (see say)
    chat_times: dict[str, list[float]] = field(default_factory=dict)  # recent send times per person

    # --- Seats ---

    @property
    def order(self) -> tuple[str, ...]:
        """The seats at this table, in turn order."""
        return board_for(self.seat_count).order

    @property
    def partners(self) -> bool:
        return self.team_size > 1

    def holder(self, color: str) -> Member | None:
        return next((m for m in self.members.values() if m.seat == color), None)

    def seat_kind(self, color: str) -> str:
        if color in self.computers:
            return "computer"
        return "human" if self.holder(color) else "empty"

    def _member(self, token: str) -> Member:
        if token not in self.members:
            raise RoomError("You're not in this game")
        return self.members[token]

    def _require_host(self, token: str) -> None:
        if token != self.acting_host():
            raise RoomError("Only the host can do that")

    def host_changed(self, now: float | None = None) -> bool:
        """True once when someone starts (or stops) standing in as host, so everyone can be told."""
        host = self.acting_host(now)
        if host == self.shown_host:
            return False
        first = self.shown_host is None
        self.shown_host = host
        return not first

    def acting_host(self, now: float | None = None) -> str:
        """Who has the host's controls: the game's maker, unless they've been gone a long while.

        A dropped connection (like switching apps to send the invite) never hands it over.
        """
        host = self.members.get(self.host_token)
        if host is None or host.connected or host.disconnected_at is None:
            return self.host_token
        now = time.monotonic() if now is None else now
        if now - host.disconnected_at < settings.HOST_AWAY_LIMIT:
            return self.host_token
        # Stand-in: whoever has been in the game longest and is here now.
        return next((m.token for m in self.members.values() if m.connected), self.host_token)

    def _require_lobby(self) -> None:
        if self.phase != LOBBY:
            raise RoomError("The game has already started")

    def _touch(self) -> None:
        self.last_change = time.monotonic()
        self.dirty = True

    def _human_acted(self) -> None:
        self.last_human = time.monotonic()

    def join(self, token: str, name: str) -> Member:
        """Add someone (or reconnect them). In the waiting room they get the first free seat."""
        member = self.members.get(token)
        if member:
            member.name = clean_name(name) if name else member.name
        else:
            member = Member(token, clean_name(name))
            self.members[token] = member
            if self.phase == LOBBY:
                free = next((c for c in self.order if self.seat_kind(c) == "empty"), None)
                member.seat = free
                self._favourite_seat(member, free)
        member.connected = True
        member.disconnected_at = None
        self.nobody_since = None
        self._touch()
        return member

    def _favourite_seat(self, member: Member, free: str | None) -> None:
        """Put the first Kim (see settings.NAME_SEATS) in their seat. Whoever was there takes the seat Kim got."""
        name = member.name.lower()
        for part, color in settings.NAME_SEATS:
            if part not in name or part in self.favourites_given or color not in self.order:
                continue
            self.favourites_given.add(part)
            if member.seat == color:
                return
            holder = self.holder(color)
            if holder or color in self.computers:
                if free is None:
                    return  # the table's full: nowhere to move them, so nothing changes
                if holder:
                    holder.seat = free
                else:
                    self.computers.discard(color)
                    self.computers.add(free)
            member.seat = color
            return

    def leave(self, token: str) -> None:
        """Their connection dropped. They keep their seat and can come back."""
        member = self.members.get(token)
        if not member:
            return
        member.connected = False
        member.disconnected_at = time.monotonic()
        if not self.anyone_here():
            self.nobody_since = member.disconnected_at
        self._touch()

    def anyone_here(self) -> bool:
        return any(m.connected for m in self.members.values())

    def abandoned(self, now: float | None = None) -> bool:
        """Everyone has been gone for settings.ABANDON_AFTER: the game is over and can be removed."""
        if self.anyone_here() or self.nobody_since is None:
            return False
        now = time.monotonic() if now is None else now
        return now - self.nobody_since >= settings.ABANDON_AFTER

    def idle(self, now: float | None = None) -> bool:
        """Nobody has done anything for settings.IDLE_AFTER, even if their pages are still open."""
        now = time.monotonic() if now is None else now
        return now - self.last_human >= settings.IDLE_AFTER

    def sit(self, token: str, color: str) -> None:
        self._require_lobby()
        self._human_acted()
        member = self._member(token)
        if color not in self.order or self.seat_kind(color) != "empty":
            raise RoomError("That seat is taken")
        member.seat = color
        self._touch()

    def stand(self, token: str) -> None:
        self._require_lobby()
        self._human_acted()
        self._member(token).seat = None
        self._touch()

    def set_computer(self, token: str, color: str, on: bool) -> None:
        """Host: put a computer in a seat (empty, or held by someone who's disconnected), or take it out."""
        self._require_host(token)
        self._human_acted()
        self._require_lobby()
        if color not in self.order:
            raise RoomError("No such seat")
        if on:
            holder = self.holder(color)
            if holder and holder.connected:
                raise RoomError(f"{holder.name} is sitting there")
            if holder:
                holder.seat = None
            self.computers.add(color)
        else:
            self.computers.discard(color)
        self._touch()

    def set_partners(self, token: str, on: bool) -> None:
        self._require_host(token)
        self._human_acted()
        self._require_lobby()
        self.team_size = 2 if on else 1
        self._touch()

    def set_teams(self, token: str, size) -> None:
        """Host: team size. 1 is everyone for themselves; 3 is only for 6 players."""
        self._require_host(token)
        self._human_acted()
        self._require_lobby()
        if size not in board_for(self.seat_count).team_sizes:
            raise RoomError("Those teams don't work at this table")
        self.team_size = size
        self._touch()

    def set_seat_count(self, token: str, count) -> None:
        """Host: play with 4 or 6. Going down to 4, anyone in a seat that goes moves to a free one
        (or stands, if there isn't one) and computers in those seats leave."""
        self._require_host(token)
        self._human_acted()
        self._require_lobby()
        if count not in BOARDS:
            raise RoomError("Play with 4 or 6")
        self.seat_count = count
        order = self.order
        self.computers &= set(order)
        for member in self.members.values():
            if member.seat is not None and member.seat not in order:
                member.seat = next((c for c in order if self.seat_kind(c) == "empty"), None)
        if self.team_size not in board_for(count).team_sizes:
            self.team_size = 2
        self._touch()

    def set_hard(self, token: str, on: bool) -> None:
        """Host: computers play Hard Mode, or the default bot (good for new players)."""
        self._require_host(token)
        self._human_acted()
        self._require_lobby()
        self.hard = bool(on)
        self._touch()

    @property
    def computer_name(self) -> str:
        return "Computer (Hard)" if self.hard else "Computer"

    def start(self, token: str) -> None:
        """Host starts the game. Any empty seats are filled with computers."""
        self._require_host(token)
        self._human_acted()
        self._require_lobby()
        for color in self.order:
            if self.seat_kind(color) == "empty":
                self.computers.add(color)
        self.game = Game(seats=self.seat_count, team_size=self.team_size, rng=self.rng)
        self.game.hold_deal = True  # the next hand is dealt when the pause after a hand ends
        self._new_game_record()
        self.phase = PLAYING
        self.review_until = None
        self.just_dealt = True
        self._new_turn()
        self._touch()

    def back_to_lobby(self, token: str) -> None:
        self._require_host(token)
        self._human_acted()
        if self.phase != OVER:
            raise RoomError("The game isn't over yet")
        self.phase = LOBBY
        self.game = None
        self._touch()

    def play_again(self, token: str) -> None:
        """Host: start a new game straight away, with the same seats and settings."""
        self.back_to_lobby(token)
        self.start(token)

    def quit(self, token: str) -> None:
        """Someone other than the host leaves for good (not mid-game): their seat is freed.

        The host quitting closes the whole game instead (RoomManager.close).
        """
        if self.phase == PLAYING:
            raise RoomError("The game is still going")
        if token == self.host_token:
            raise RoomError("The host closes the game instead")
        if self.members.pop(token, None) is None:
            return
        if not self.anyone_here() and self.nobody_since is None:
            self.nobody_since = time.monotonic()  # so it's still removed if nobody else is here
        self._touch()

    # --- Saving and restoring (host only, for troubleshooting) ---

    # --- Table chat ---

    def say(self, token: str, text, now: float | None = None) -> dict:
        """Add a chat message from this person. Returns the new line, to send to everyone."""
        member = self._member(token)
        if not isinstance(text, str):
            raise RoomError("Bad request")
        text = " ".join(text.split())[:settings.CHAT_MAX]
        if not text:
            raise RoomError("Type a message first")
        now = time.monotonic() if now is None else now
        recent = [t for t in self.chat_times.get(token, []) if now - t < settings.CHAT_WINDOW]
        if len(recent) >= settings.CHAT_BURST:
            raise RoomError("Slow down a little, then try again")
        recent.append(now)
        self.chat_times[token] = recent
        self.last_human = now
        return self._add_chat({"name": member.name, "color": member.seat, "text": text})

    def admin_say(self, text: str) -> dict:
        """Add a message from the admin portal. It doesn't count as someone playing (last_human), so an
        abandoned game still times out."""
        return self._add_chat({"name": "Admin", "color": None, "text": text, "admin": True})

    def _add_chat(self, said: dict) -> dict:
        line = {"id": (self.chat[-1]["id"] + 1) if self.chat else 1, **said, "at": time.time()}
        self.chat.append(line)
        del self.chat[:-settings.CHAT_KEEP]
        # Saved with the game, but not _touch(): a chat must never hold up the computer's turn.
        self.dirty = True
        return line

    # --- Keeping games on disk (see store.py) ---

    SAVE_VERSION = 1
    # When the saved shape changes: bump SAVE_VERSION and add {old_version: step} here, where the
    # step turns version-N data into version N + 1 (see versioning.py), so games survive a restart.
    # The game inside is upgraded separately by Game.STATE_MIGRATIONS.
    SAVE_MIGRATIONS: ClassVar[dict[int, Migration]] = {}

    def to_state(self) -> dict:
        """Everything needed to bring this game back after a restart. Who's connected isn't kept:
        everyone comes back as away, and their pages reconnect by themselves."""
        return {
            "version": self.SAVE_VERSION,
            "code": self.code,
            "host_token": self.host_token,
            "members": [{"token": m.token, "name": m.name, "seat": m.seat} for m in self.members.values()],
            "computers": sorted(self.computers),
            "partners": self.partners,
            "seat_count": self.seat_count,
            "team_size": self.team_size,
            "hard": self.hard,
            "phase": self.phase,
            "turn_seq": self.turn_seq,
            "laid": self.laid,
            "reports_sent": self.reports_sent,
            "reported": self.reported,
            "favourites_given": sorted(self.favourites_given),
            "game_id": self.game_id,
            "started_at": self.started_at,
            "restored": self.restored,
            "archived": self.archived,
            "game": self.game.to_state() if self.game else None,
            "chat": self.chat,
        }

    @classmethod
    def from_state(cls, data: dict, now: float | None = None) -> Room:
        """Rebuild a room saved with ``to_state``. Raises ValueError if the data doesn't fit."""
        try:
            return cls._from_state(data, time.monotonic() if now is None else now)
        except ValueError:
            raise
        except (KeyError, TypeError, IndexError, AttributeError) as e:
            raise ValueError(f"Bad saved game: {e!r}") from e

    @classmethod
    def _from_state(cls, data: dict, now: float) -> Room:
        data = upgrade(data, cls.SAVE_VERSION, cls.SAVE_MIGRATIONS, "saved game")
        code = normalize_code(data["code"])
        if code != data["code"]:
            raise ValueError("Bad game code")
        room = cls(code=code, host_token=str(data["host_token"]))
        # Saved before 6 players: 4 players, partners on or off.
        room.seat_count = data.get("seat_count", 4)
        if room.seat_count not in BOARDS:
            raise ValueError("Bad number of seats")
        room.team_size = data.get("team_size", 2 if data["partners"] else 1)
        if room.team_size not in board_for(room.seat_count).team_sizes:
            raise ValueError("Bad team size")
        for m in data["members"]:
            seat = m.get("seat")
            if seat is not None and seat not in room.order:
                raise ValueError(f"Bad seat {seat!r}")
            room.members[str(m["token"])] = Member(str(m["token"]), clean_name(m["name"]), seat,
                                                   connected=False, disconnected_at=now)
        room.computers = {c for c in data["computers"] if c in room.order}
        room.hard = bool(data.get("hard", False))  # saved before Hard Mode existed: the default bot
        if data["phase"] not in (LOBBY, PLAYING, OVER):
            raise ValueError("Bad phase")
        room.phase = data["phase"]
        room.turn_seq = int(data["turn_seq"])
        room.reports_sent = int(data.get("reports_sent", 0))
        room.reported = bool(data.get("reported", room.reports_sent))
        room.favourites_given = {str(x) for x in data.get("favourites_given", [])}
        room.game_id = data.get("game_id")
        room.started_at = data.get("started_at")
        room.restored = bool(data.get("restored"))
        room.archived = bool(data.get("archived"))
        room.chat = _saved_chat(data.get("chat", []))  # saved before chat existed: none
        if data.get("game") is not None:
            room.game = Game.from_state(data["game"], rng=room.rng)
            room.game.hold_deal = True
            if problems := room.game.problems():  # loaded anyway: it can still be played and looked into
                room.problems_reported = True  # reported when it first went wrong, before the restart
                print(f"Game {code} doesn't add up:\n" + "\n".join(problems), flush=True)
        if room.phase != LOBBY and room.game is None:
            raise ValueError("A started game with no game state")
        laid = data.get("laid")
        if room.phase == PLAYING and isinstance(laid, int) and 0 <= laid < len(room.game.current_player.hand):
            room.laid = laid
        if room.phase == PLAYING and room.game.deal_pending:
            room._deal_if_waiting()  # the pause after the last hand was cut short by the restart
        room.nobody_since = now  # removed as usual if nobody comes back (see abandoned)
        room.last_change = now
        room.last_human = now
        room.dirty = False
        return room

    # --- Finished games' records (saved by store.archive) ---

    def _new_game_record(self) -> None:
        self.game_id = reports.new_report_id(self.code)  # same shape: time, code, a little random
        self.started_at = time.time()
        self.restored = False
        self.archived = False

    def plays(self) -> int:
        """Cards played so far, by anyone."""
        return sum(1 for e in self.game.history if e["event"] in ("play", "skipped")) if self.game else 0

    def worth_keeping(self) -> bool:
        """A game nobody played a card in isn't kept or counted, unless there's a bug report about it."""
        return self.plays() > 0 or self.reported

    def _finish(self, outcome: str) -> None:
        """The game is over ("won"), everyone left ("abandoned"), or the host loaded another
        ("replaced"): make its record, to be saved in the history folder."""
        game = self.game
        if game is None or self.archived or self.game_id is None:
            return
        self.archived = True
        self.dirty = True
        if not self.worth_keeping():
            return
        now = time.time()
        seats = {c: {"kind": s["kind"], "name": s["name"]} for c, s in self.seats_info().items()}
        humans = sum(1 for s in seats.values() if s["kind"] == "human")
        winners = [p.color for p in game.winners()]
        self.finished.append({
            "id": self.game_id,
            "code": self.code,
            "outcome": outcome,
            "started": iso_time(self.started_at or now),
            "ended": iso_time(now),
            "seconds": round(now - (self.started_at or now)),
            "partners": game.partners,
            "players": game.seats,
            "team_size": game.team_size,
            "hard": self.hard,
            "seats": seats,
            "humans": humans,
            "mode": store.mode_of(humans),
            "winners": winners,
            "humans_won": any(seats[c]["kind"] == "human" for c in winners),
            "plays": self.plays(),
            "deals": game.deal_number,
            "restored": self.restored,
            "game": game.to_state(),
        })

    # --- Who's in each seat (for records, reports and the admin portal) ---

    def seats_info(self) -> dict:
        info = {}
        for c in self.order:
            holder = self.holder(c)
            info[c] = {
                "kind": self.seat_kind(c),
                "name": self.computer_name if c in self.computers else (holder.name if holder else None),
                "connected": holder.connected if holder else None,
            }
        return info

    # --- Bug reports (anyone in the game) ---

    def bug_report(self, token: str, description, client=None) -> dict:
        """Everything needed to look into a problem: what they said, who/when, and the whole game."""
        member = self._member(token)
        try:
            description = reports.clean_description(description)
        except ValueError as e:
            raise RoomError(str(e)) from e
        if self.reports_sent >= settings.REPORTS_PER_ROOM:
            raise RoomError("This game has sent all the reports it can - thanks!")
        self.reports_sent += 1
        reporter = {"name": member.name, "seat": member.seat, "host": token == self.acting_host()}
        return self._report(description, reporter, reports.clean_client(client))

    def _report(self, description: str, reporter: dict, client: dict | None) -> dict:
        self.reported = True
        game = self.game
        return {
            "id": reports.new_report_id(self.code),
            "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "description": description,
            "code": self.code,
            "reporter": reporter,
            "room": {
                "phase": self.phase,
                "partners": self.partners,
                "players": self.seat_count,
                "team_size": self.team_size,
                "hard": self.hard,
                "turn_seq": self.turn_seq,
                "laid": self.laid,
                "reviewing": self.reviewing(),
                "seats": self.seats_info(),
            },
            "client": client,
            # The admin portal replays a report from this.
            "game": game.to_state() if game else None,
        }

    def computer_failed(self, error: str, now: float | None = None) -> None:
        """The server's loop hit an error running this game (usually a computer's turn).

        The game waits a little longer after each failure (2s, 4s, 8s... up to a minute) instead of
        failing four times a second. The first failure leaves a bug report for the server to save,
        so it shows up in the admin portal with the game as it was."""
        now = time.monotonic() if now is None else now
        self.failures += 1
        self.retry_at = now + min(settings.FAILURE_WAIT_MAX, 2 ** self.failures)
        if not self.failure_reported:
            self.failure_reported = True
            self._auto_report(f"Automatic report: the server hit an error.\n\n{error}")

    def _check(self) -> None:
        """After every play: if the game has stopped adding up (pegs that disagree about where
        they are, cards missing...), log it and report it once. Play carries on: the report is
        there so the bug can be found, and the players can start a new game if they need to."""
        if self.problems_reported or self.game is None:
            return
        problems = self.game.problems()
        if problems:
            self.problems_reported = True
            text = "\n".join(problems)
            print(f"Game {self.code} doesn't add up:\n{text}", flush=True)
            self._auto_report(f"Automatic report: the game stopped adding up.\n\n{text}")

    def _auto_report(self, description: str) -> None:
        try:
            self.reports_waiting.append(self._report(
                description[:4000], {"name": "Server", "seat": None, "host": False}, None))
        except Exception:  # noqa: BLE001, S110 - a game too broken to describe: the log still has the details
            pass

    def take_reports(self) -> list[dict]:
        """Automatic bug reports waiting to be saved (each is handed over once)."""
        waiting, self.reports_waiting = self.reports_waiting, []
        return waiting

    # --- Playing ---

    def _current_color(self) -> str:
        assert self.game is not None
        return self.game.current_player.color

    def _new_turn(self) -> None:
        self.turn_seq += 1
        self.laid = None

    def reviewing(self, now: float | None = None) -> bool:
        """True during the pause after a hand, while everyone looks over the cards laid."""
        if self.review_until is None:
            return False
        now = time.monotonic() if now is None else now
        return now < self.review_until

    def end_review(self, now: float | None = None) -> bool:
        """End the pause once its time is up. True if it just ended (so everyone should be told)."""
        if self.review_until is None or self.reviewing(now):
            return False
        self.review_until = None
        self._deal_if_waiting()
        self._touch()
        return True

    def _deal_if_waiting(self) -> None:
        """Deal the next hand, now that everyone's seen the last one. Only now do the new cards
        exist, for anyone (people or computers) to see."""
        while self.game and self.game.deal_pending:
            self.game.deal_next_hand()
            self._new_turn()
            self.just_dealt = True
            if self.game.deal_pending and settings.HAND_PAUSE > 0:
                # Nobody could play a card, so that hand is over already. Show it being dealt and
                # folded, then pause as after any hand. Without a new pause, nothing would deal the next.
                self.review_until = time.monotonic() + self._deal_showing() + settings.HAND_PAUSE
                return

    def fold_look(self) -> float:
        """Seconds to look at the cards just dealt before the folds are shown: only when a person
        was dealt a hand they can't play."""
        if not self.just_dealt or self.game is None:
            return 0.0
        stuck = (self.holder(c) for c in self.game.last_folded if c in self.game.folded)
        return settings.FOLD_LOOK if any(m and m.connected for m in stuck) else 0.0

    def _deal_showing(self) -> float:
        """Seconds the pages take to show a new hand going round and anyone folding it."""
        return settings.DEAL_DELAY + self.fold_look() + settings.FOLD_DELAY * len(self.game.last_folded)

    def _my_card(self, token: str, card_idx: int, turn_seq: int):
        """The current player's card, after checking it's really their turn."""
        if self.phase != PLAYING or self.game is None:
            raise RoomError("No game in progress")
        member = self._member(token)
        if member.seat != self._current_color():
            raise RoomError("It's not your turn")
        if turn_seq != self.turn_seq:
            raise RoomError("The board changed - try again")
        if self.reviewing():
            raise RoomError("The next hand hasn't started yet")
        hand = self.game.current_player.hand
        if not isinstance(card_idx, int) or isinstance(card_idx, bool) or not (0 <= card_idx < len(hand)):
            raise RoomError("No such card")
        if self.laid is not None and card_idx != self.laid:
            raise RoomError(f"Card laid is card played - you have to play your {hand[self.laid].label}")
        return hand[card_idx]

    def lay(self, token: str, card_idx: int, turn_seq: int) -> None:
        """Lay a card face up for everyone to see. Card laid is card played: it can't be taken back."""
        card = self._my_card(token, card_idx, turn_seq)
        self._human_acted()
        game = self.game
        assert game is not None
        if self.laid is not None:
            return  # already laid (that same card, or _my_card would have refused)
        if game.skip_pending:
            raise RoomError("Skipped by a jack: just play a card")
        if not game.can_play(card):
            raise RoomError(f"{card.label} can't move right now - pick another card")
        self.laid = card_idx
        self._touch()

    def seven(self, token: str, card_idx: int, segments, turn_seq: int, as_rank=None) -> dict:
        """Choosing a 7 piece by piece: the board so far and what can happen next.
        (``as_rank`` is "7" for a joker played as a 7.)

        Only for the player choosing; nothing changes until they play it.
        """
        card = self._my_card(token, card_idx, turn_seq)
        self._human_acted()
        game = self.game
        assert game is not None
        rank = as_rank if card.is_joker else card.rank
        if rank != SPLIT_RANK or game.skip_pending:
            raise RoomError("That card isn't a 7")
        segs = parse_segments(segments)
        try:
            board = game.seven_preview(segs)
            choices = game.seven_choices(segs)
        except IllegalMove as e:
            raise RoomError(str(e)) from e
        return {
            "type": "seven",
            "card": card_idx,
            "turn_seq": self.turn_seq,
            "segments": [list(s) for s in segs],
            "left": SPLIT_TOTAL - seven_used(segs),
            "pegs": pegs_json(board),
            "choices": [
                {
                    "color": c.color,
                    "num": c.num,
                    "steps": c.steps,
                    "segments": [list(s) for s in c.segments],
                    "dest": {"zone": c.dest.zone.value, "index": c.dest.index},
                    "sent": [list(k) for k in c.sent],
                }
                for c in choices
            ],
        }

    def play(self, token: str, card_idx: int, move_idx: int | None, turn_seq: int,
             seven=None, as_rank=None) -> None:
        """Play a card: ``move_idx`` picks from its moves, or ``seven`` gives a 7's parts.
        A joker is played as ``as_rank``."""
        card = self._my_card(token, card_idx, turn_seq)
        self._human_acted()
        game = self.game
        assert game is not None
        if as_rank is not None and not isinstance(as_rank, str):
            raise RoomError("Bad request")
        move = None
        if seven is not None:
            try:
                move = game.seven_move(parse_segments(seven))
            except IllegalMove as e:
                raise RoomError(str(e)) from e
        elif move_idx is not None:
            try:
                moves = game.legal_moves(card, as_rank)
            except IllegalMove as e:
                raise RoomError(str(e)) from e
            if not (0 <= move_idx < len(moves)):
                raise RoomError("That move isn't allowed")
            move = moves[move_idx]
        try:
            game.play_card(card, move, as_rank)
        except IllegalMove as e:
            raise RoomError(str(e)) from e
        self._after_play()

    def _after_play(self) -> None:
        self._new_turn()
        self.just_dealt = False
        if self.game and self.game.winner():
            self.phase = OVER
            self._finish("won")
        elif self.game and self.game.deal_pending:
            if settings.HAND_PAUSE > 0:
                # The pages announce anyone who folded first, one at a time, then look over the hand.
                self.review_until = (time.monotonic() + settings.HAND_PAUSE
                                     + settings.FOLD_DELAY * len(self.game.last_folded))
            else:
                self._deal_if_waiting()
        self._check()
        self._touch()

    def computer_should_play(self, now: float | None = None) -> bool:
        """True when it's a computer's turn (or a disconnected player's, after the grace period)."""
        if self.phase != PLAYING or self.game is None or not self.anyone_here():
            return False  # nobody here: the game waits (and is removed if they don't come back)
        if self.game.deal_pending:
            return False  # the next hand comes when the pause after this one ends
        now = time.monotonic() if now is None else now
        steps = len({leg["step"] for leg in self.game.last_paths})
        delay = settings.BOT_DELAY + settings.EXTRA_STEP_DELAY * max(0, steps - 1)  # let the last move finish showing
        if self.game.last_jacked:
            delay += settings.JACKED_DELAY
        if self.just_dealt:
            delay += self._deal_showing()
        else:
            delay += settings.FOLD_DELAY * len(self.game.last_folded)
        if now - self.last_change < delay or self.reviewing(now) or now < self.retry_at:
            return False
        color = self._current_color()
        if color in self.computers:
            return True
        holder = self.holder(color)
        if holder is None:
            return True
        if not holder.connected and holder.disconnected_at is not None:
            return now - max(holder.disconnected_at, self.last_change) >= settings.DISCONNECT_GRACE
        return False

    def turn_key(self) -> tuple:
        """Which turn this is. If it has changed, a play chosen for the old one is no use."""
        return id(self.game), self.turn_seq, self.laid

    def _laid_card(self) -> Card | None:
        return self.game.current_player.hand[self.laid] if self.laid is not None else None

    def hard_choice(self) -> Callable[[], bot.Play]:
        """Hard Mode's choice for this turn, as a job to run in another thread while the server gets
        on with other games. It works on its own copy, so this game can change meanwhile."""
        game = Game.from_state(self.game.to_state())
        return partial(_choose_hard, game, random.Random(self.rng.random()), self._laid_card(), self.code)

    def play_computer_turn(self, choice: bot.Play | None = None) -> None:
        """The computer plays the current turn (keeping to a card the player already laid).
        ``choice``: the play, if it's been worked out already (see hard_choice)."""
        game = self.game
        assert game is not None
        if choice is None:
            choice = (_choose_hard(game, self.rng, self._laid_card(), self.code) if self.hard
                      else bot.choose_play(game, self.rng, self._laid_card()))
        game.play_card(*choice)
        self.failures = 0
        self.retry_at = 0.0
        self._after_play()


def _choose_hard(game: Game, rng: random.Random, laid: Card | None, code: str) -> bot.Play:
    """Hard Mode's play. If it raises an error, the simple computer chooses instead, so a mistake in
    hard_bot.py doesn't stop the game. Errors from the simple computer go to the server."""
    try:
        return hard_bot.choose_play(game, rng, laid)
    except Exception:  # noqa: BLE001 - any Hard Mode bug: the simple computer plays instead
        print(f"Game {code}: Hard Mode failed; the simple computer plays this turn\n"
              + traceback.format_exc(), flush=True)
        return bot.choose_play(game, rng, laid)


def _saved_chat(lines) -> list[dict]:
    """Chat lines from a save, checked: anything that doesn't fit is left out."""
    out = []
    for line in lines if isinstance(lines, list) else []:
        try:
            color = line.get("color")
            out.append({
                "id": int(line["id"]),
                "name": clean_name(str(line["name"])),
                "color": color if color in ALL_COLORS else None,
                "text": str(line["text"])[:settings.CHAT_MAX],
                "at": float(line["at"]),
                **({"admin": True} if line.get("admin") is True else {}),
            })
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return out[-settings.CHAT_KEEP:]


def iso_time(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def parse_segments(raw) -> tuple[tuple[str, int, int], ...]:
    """A 7's parts from the page: [[color, peg number, steps], ...]."""
    if not isinstance(raw, list) or len(raw) > 2 * SPLIT_TOTAL:
        raise RoomError("That 7 isn't allowed")
    segs = []
    for item in raw:
        if (
            not isinstance(item, list)
            or len(item) != 3
            or item[0] not in ALL_COLORS
            or not all(isinstance(x, int) and not isinstance(x, bool) for x in item[1:])
            or not (0 <= item[1] < PEGS_PER_PLAYER)
            or item[2] < 1
        ):
            raise RoomError("That 7 isn't allowed")
        segs.append((item[0], item[1], item[2]))
    return tuple(segs)
