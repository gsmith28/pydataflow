"""Tests for settings persistence — the recent-files list in particular.

Each test redirects the settings file to a tmp path and resets the module
cache so nothing touches the real ``~/.pydataflow/settings.json``.
"""

import pytest


@pytest.fixture
def fresh_settings(tmp_path, monkeypatch):
    import pydataflow.settings as settings

    monkeypatch.setattr(settings, "_APP_DIR", tmp_path)
    monkeypatch.setattr(settings, "_SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(settings, "_cache", None)
    return settings


def test_recent_files_empty_by_default(fresh_settings):
    assert fresh_settings.recent_files() == []


def test_add_recent_inserts_front(fresh_settings):
    fresh_settings.add_recent("a.json")
    fresh_settings.add_recent("b.json")
    rec = fresh_settings.recent_files()
    assert rec[0].endswith("b.json")
    assert rec[1].endswith("a.json")


def test_add_recent_dedupes_and_promotes(fresh_settings):
    fresh_settings.add_recent("a.json")
    fresh_settings.add_recent("b.json")
    fresh_settings.add_recent("a.json")
    rec = fresh_settings.recent_files()
    assert rec[0].endswith("a.json")
    assert sum(1 for p in rec if p.endswith("a.json")) == 1


def test_add_recent_caps_length(fresh_settings):
    for i in range(20):
        fresh_settings.add_recent(f"f{i}.json")
    assert len(fresh_settings.recent_files()) == fresh_settings._MAX_RECENT


def test_add_recent_ignores_blank(fresh_settings):
    fresh_settings.add_recent("")
    fresh_settings.add_recent(None)
    assert fresh_settings.recent_files() == []


def test_clear_recent(fresh_settings):
    fresh_settings.add_recent("a.json")
    fresh_settings.clear_recent()
    assert fresh_settings.recent_files() == []


def test_recent_persists_to_disk(fresh_settings):
    """A second cold read (cache reset) sees the same list."""
    fresh_settings.add_recent("a.json")
    fresh_settings._cache = None  # force re-read from the tmp file
    assert fresh_settings.recent_files()[0].endswith("a.json")
