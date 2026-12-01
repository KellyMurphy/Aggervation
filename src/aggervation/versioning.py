"""Upgrading saved state from older versions.

Saved games outlive the code that wrote them: rooms on disk across a restart, bug reports, and
exports pasted into Restore game state. So when a saved shape changes, bump its version and add a
step that turns the old shape into the new one, instead of refusing the old files.

Each step takes the data at version N and returns it at version N + 1 (setting "version" is done
here). Steps run in order, so a file several versions behind goes through each one.
"""

from __future__ import annotations

import copy
from typing import Callable

Migration = Callable[[dict], dict]


def upgrade(data: dict, current: int, migrations: dict[int, Migration], what: str) -> dict:
    """Return ``data`` brought up to version ``current``, leaving the original alone.
    Raises ValueError if the version is unknown, newer than this code, or has no upgrade step."""
    if not isinstance(data, dict):
        raise ValueError(f"Bad {what}")
    version = data.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError(f"Unknown {what} version")
    if version > current:
        raise ValueError(f"{what.capitalize()} version {version} is newer than this server ({current})")
    if version == current:
        return data
    data = copy.deepcopy(data)
    while version < current:
        step = migrations.get(version)
        if step is None:
            raise ValueError(f"Can't upgrade {what} from version {version}")
        data = step(data)
        version += 1
        data["version"] = version
    return data
