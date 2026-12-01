import random

import pytest

from aggervation.game import Game
from aggervation.versioning import upgrade
from aggervation.web.rooms import Room


def test_current_version_is_left_alone():
    data = {"version": 2, "x": 1}
    assert upgrade(data, 2, {}, "thing") is data


def test_steps_run_in_order_without_touching_the_original():
    steps = {1: lambda d: {**d, "a": "added"}, 2: lambda d: {**d, "b": d["a"] + "!"}}
    old = {"version": 1}
    new = upgrade(old, 3, steps, "thing")
    assert new == {"version": 3, "a": "added", "b": "added!"}
    assert old == {"version": 1}


@pytest.mark.parametrize("data", [None, {}, {"version": "1"}, {"version": True}, {"version": 0},
                                  {"version": 9}, {"version": 1}])
def test_unusable_versions_are_refused(data):
    with pytest.raises(ValueError):
        upgrade(data, 2, {}, "thing")  # version 1 has no step to 2


def test_game_state_migration_hook(monkeypatch):
    """Pretend the code moved on a version: an old save goes through the step and loads."""
    state = Game(rng=random.Random(1)).to_state()
    old = Game.STATE_VERSION
    seen = []
    monkeypatch.setattr(Game, "STATE_VERSION", old + 1)
    monkeypatch.setattr(Game, "STATE_MIGRATIONS", {old: lambda d: seen.append(d["version"]) or d})
    assert Game.from_state(state).to_state()["players"] == state["players"]
    assert seen == [old]


def test_old_room_without_a_step_is_refused():
    with pytest.raises(ValueError):
        Room.from_state({"version": 0, "code": "ABCD-EFGH"})
