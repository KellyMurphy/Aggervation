"""Games kept on disk, so a server restart doesn't lose them, plus finished games for the admin portal.

Everything lives in GAMES_DIR (env var AGGRAVATION_GAMES_DIR, default ./games):

    active/<code>.json     each game on the server right now (waiting room, playing, or just over).
                           Saved a couple of seconds after it changes, and when the server stops,
                           then loaded back when it starts.
    saved/<code>.json      a game that timed out partway through, kept for its players to restore
                           (see RoomManager.suspend). Deleted when restored, turned down or too old.
    history/<id>.json.gz   a finished game: who played, how it ended, and the whole game so the
                           admin portal can replay it. Gzipped, since a whole game's history is
                           big and only read when someone replays it. Games saved before that
                           are plain <id>.json; both are read.
    history/index.jsonl    one line per finished game (no game state), newest last. The admin
                           portal's list and stats are read from it, so it's never out of step.

Files are written to a temporary name and renamed, so a crash never leaves half a file. They aren't
forced to disk (no fsync): a save costs about as much as writing to memory, and the worst a power
cut can do is lose the last few seconds of play.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import zlib
from collections import Counter, defaultdict
from pathlib import Path

GAME_ID_RE = re.compile(r"^\d{8}-\d{6}-[A-Z0-9]{4}-[A-Z0-9]{4}-[0-9a-f]{6}$")
CODE_RE = re.compile(r"^[A-Z0-9]{4}-[A-Z0-9]{4}$")


def games_dir() -> Path:
    return Path(os.environ.get("AGGRAVATION_GAMES_DIR", "games"))


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def _write_gz(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    tmp.write_bytes(gzip.compress(text.encode("utf-8")))
    tmp.replace(path)


# --- Games on the server now ---

def _game_path(code: str, folder: str = "active") -> Path:
    if not CODE_RE.match(code):
        raise ValueError(f"Bad game code {code!r}")
    return games_dir() / folder / f"{code}.json"


def _active_path(code: str) -> Path:
    return _game_path(code)


def save_active(states: list[dict], folder: str = "active") -> None:
    for state in states:
        _write(_game_path(state["code"], folder), state)


def remove_active(codes: list[str], folder: str = "active") -> None:
    for code in codes:
        try:
            _game_path(code, folder).unlink(missing_ok=True)
        except (OSError, ValueError):
            pass


def load_active(folder: str = "active") -> list[dict]:
    """Every saved game. A file that can't be read is renamed to .bad (and skipped), so it's kept to
    look at but doesn't stop the server starting."""
    path_dir = games_dir() / folder
    if not path_dir.is_dir():
        return []
    states = []
    for path in sorted(path_dir.glob("*.json")):
        try:
            states.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as e:
            print(f"Couldn't read saved game {path.name} ({e}); renamed it to .bad", flush=True)
            mark_bad(path)
    return states


# Games that timed out partway through, waiting to be restored: same handling, their own folder.

def save_saved(entries: list[dict]) -> None:
    save_active(entries, "saved")


def remove_saved(codes: list[str]) -> None:
    remove_active(codes, "saved")


def load_saved() -> list[dict]:
    return load_active("saved")


def mark_bad(path_or_code: Path | str, folder: str = "active") -> None:
    path = path_or_code if isinstance(path_or_code, Path) else _game_path(path_or_code, folder)
    try:
        path.replace(path.with_suffix(".bad"))
    except OSError:
        pass


# --- Finished games ---

def archive(records: list[dict]) -> None:
    """Save finished games: each in full, plus its summary line in the index."""
    if not records:
        return
    folder = games_dir() / "history"
    for record in records:
        _write_gz(folder / f"{record['id']}.json.gz", record)
    with open(folder / "index.jsonl", "a", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(summary_of(record), ensure_ascii=False, separators=(",", ":")) + "\n")


def summary_of(record: dict) -> dict:
    return {k: v for k, v in record.items() if k != "game"}


def read_index() -> list[dict]:
    """Every finished game's summary, oldest first. Damaged lines are skipped."""
    path = games_dir() / "history" / "index.jsonl"
    if not path.is_file():
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict) and GAME_ID_RE.match(str(item.get("id", ""))):
                out.append(item)
    return out


def finished_path(game_id: str) -> Path | None:
    """Where a finished game is saved, or None if there's no such game (or it isn't a plain id).
    Games are saved gzipped; ones saved before that are plain <id>.json."""
    if not GAME_ID_RE.match(game_id):
        return None
    folder = games_dir() / "history"
    for path in (folder / f"{game_id}.json.gz", folder / f"{game_id}.json"):
        if path.is_file():
            return path
    return None


def read_finished(game_id: str) -> dict | None:
    """A finished game in full, gzipped or not, or None if there's no such game or it can't be read."""
    path = finished_path(game_id)
    if path is None:
        return None
    try:
        if path.suffix == ".gz":
            with gzip.open(path, "rt", encoding="utf-8") as f:
                return json.load(f)
        return json.loads(path.read_text(encoding="utf-8"))
    # A bad gzip header is an OSError, a cut-off file EOFError, and damaged data behind a good
    # header zlib.error (not an OSError), so all three are needed for a damaged file to count as missing.
    except (OSError, EOFError, zlib.error, ValueError):
        return None


# --- Stats ---

def mode_of(humans: int) -> str:
    return "single" if humans == 1 else "multi" if humans > 1 else "computers"


def stats(summaries: list[dict], in_progress: int = 0) -> dict:
    """Totals over finished games (from read_index), for the admin portal."""
    outcomes = Counter(s.get("outcome") for s in summaries)
    by_mode = {}
    for mode in ("single", "multi", "computers"):
        games = [s for s in summaries if s.get("mode") == mode]
        won = [s for s in games if s.get("outcome") == "won"]
        by_mode[mode] = {
            "games": len(games),
            "finished": len(won),
            "abandoned": sum(1 for s in games if s.get("outcome") == "abandoned"),
            # Of the finished games, how many a person (or a team with a person on it) won.
            "humans_won": sum(1 for s in won if s.get("humans_won")),
            "avg_plays": round(sum(s.get("plays", 0) for s in won) / len(won)) if won else None,
            "avg_minutes": round(sum(s.get("seconds", 0) for s in won) / len(won) / 60, 1) if won else None,
        }
    won = [s for s in summaries if s.get("outcome") == "won"]
    wins_by_color = Counter(c for s in won for c in s.get("winners", []))
    players: dict[str, dict] = defaultdict(lambda: {"games": 0, "finished": 0, "wins": 0})
    for s in summaries:
        for color, seat in (s.get("seats") or {}).items():
            if seat.get("kind") != "human" or not seat.get("name"):
                continue
            p = players[seat["name"]]
            p["games"] += 1
            if s.get("outcome") == "won":
                p["finished"] += 1
                p["wins"] += color in s.get("winners", [])
    top = sorted(({"name": n, **v} for n, v in players.items()),
                 key=lambda p: (-p["wins"], -p["games"], p["name"].lower()))[:20]
    return {
        "games": len(summaries),
        "in_progress": in_progress,
        "outcomes": {k: outcomes.get(k, 0) for k in ("won", "abandoned", "replaced")},
        "by_mode": by_mode,
        "partners": {
            "on": sum(1 for s in summaries if s.get("partners")),
            "off": sum(1 for s in summaries if not s.get("partners")),
        },
        # How people do against each computer level (games with people and computers in them).
        "levels": {
            level: {
                "finished": len(games),
                "humans_won": sum(1 for s in games if s.get("humans_won")),
            }
            for level, games in (
                (lv, [s for s in won if s.get("mode") != "computers"
                      and any(seat.get("kind") == "computer" for seat in (s.get("seats") or {}).values())
                      and bool(s.get("hard")) == (lv == "hard")])
                for lv in ("easy", "hard")
            )
        },
        "wins_by_color": dict(wins_by_color),
        "players": top,
        "first": summaries[0].get("started") if summaries else None,
    }
