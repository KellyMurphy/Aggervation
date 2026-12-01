import pytest


@pytest.fixture(autouse=True)
def games_in_tmp(monkeypatch, tmp_path):
    """Saved and finished games go to a fresh folder per test, never ./games."""
    folder = tmp_path / "games"
    monkeypatch.setenv("AGGRAVATION_GAMES_DIR", str(folder))
    return folder
