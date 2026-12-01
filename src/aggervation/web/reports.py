"""Bug reports from players: what they say went wrong, plus the whole game, saved as JSON files.

Each report is one file in REPORTS_DIR (env var AGGRAVATION_REPORTS_DIR, default ./bug_reports),
named like 20261128-153012-XU8R-D4FG-a1b2c3.json. A saved game state inside a report can be
pasted back into a game with the host's "Restore game state" button.
"""

from __future__ import annotations

import json
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path

DESCRIPTION_MAX = 4000  # characters kept from what the player typed
CLIENT_MAX = 20_000  # bytes of extra detail the page may send along (its view of the game)


def reports_dir() -> Path:
    return Path(os.environ.get("AGGRAVATION_REPORTS_DIR", "bug_reports"))


def clean_description(text) -> str:
    text = str(text or "").strip()[:DESCRIPTION_MAX]
    if not text:
        raise ValueError("Please describe what went wrong")
    return text


def clean_client(info) -> dict | None:
    """What the page knew at the time (its turn number, what was selected, browser). Dropped if too big."""
    if not isinstance(info, dict):
        return None
    try:
        text = json.dumps(info)
    except (TypeError, ValueError):
        return None
    return info if len(text) <= CLIENT_MAX else {"dropped": f"{len(text)} bytes, too big"}


def new_report_id(code: str, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return f"{now:%Y%m%d-%H%M%S}-{code}-{secrets.token_hex(3)}"


def save_report(report: dict, directory: Path | None = None) -> Path:
    """Write the report to its own file. Returns the path."""
    directory = directory or reports_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{report['id']}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)  # never leave a half-written report behind
    return path


# --- Reviewing reports (admin portal) ---

STATUSES = ("Reported", "Reviewed+Bug", "Reviewed-Closed")
CLOSED = {"Reviewed-Closed"}
COMMENT_MAX = 4000


def review_of(report: dict) -> dict:
    """A report's review: its status, comment, when it was last changed, and every change before."""
    review = report.get("review") or {}
    return {
        "status": review.get("status", "Reported"),
        "comment": review.get("comment", ""),
        "time": review.get("time"),
        "history": review.get("history", []),
    }


def set_review(path: Path, status: str, comment, now: str) -> dict:
    """Record a review in the report file (the original report is kept as it was)."""
    if status not in STATUSES:
        raise ValueError(f"Status must be one of: {', '.join(STATUSES)}")
    comment = str(comment or "").strip()[:COMMENT_MAX]
    report = json.loads(path.read_text(encoding="utf-8"))
    old = review_of(report)
    entry = {"status": status, "comment": comment, "time": now}
    report["review"] = {**entry, "history": old["history"] + [entry]}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return review_of(report)
