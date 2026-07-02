"""Shared fixtures for the PyDataFlow test suite."""

import os
import sys

import pandas as pd
import pytest

# Ensure root package is importable when pytest is run from the repo root.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def simple_df() -> pd.DataFrame:
    """A small DataFrame used across many node tests."""
    return pd.DataFrame(
        {
            "name": ["Alice", "Bob", "Carol", "Dave"],
            "dept": ["Eng", "HR", "Eng", "HR"],
            "salary": [90000, 55000, 95000, 60000],
            "years": [5, 3, 8, 2],
        }
    )


@pytest.fixture
def two_dfs() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Two DataFrames suitable for join tests."""
    left = pd.DataFrame({"id": [1, 2, 3], "name": ["Alice", "Bob", "Carol"]})
    right = pd.DataFrame({"id": [2, 3, 4], "dept": ["HR", "Eng", "Finance"]})
    return left, right


# ── Shared FlowApp (GUI integration tests) ────────────────────────────────────
#
# A single Tk root is built once per session and reused by every GUI test
# module. Creating and destroying multiple Tk roots in one process is flaky —
# after the first root is torn down, Tcl often can't re-init ("Can't find a
# usable init.tcl"), which silently skips later modules. One session-scoped
# root sidesteps that entirely; the function-scoped ``flowapp`` resets it to a
# clean, known state between tests.


@pytest.fixture(scope="session")
def _app():
    """One FlowApp for the whole test session. Skips when tkinter can't
    initialise (e.g. headless CI)."""
    pytest.importorskip("tkinter")
    try:
        import pydataflow.app as app

        a = app.FlowApp()
    except Exception as e:  # TclError when no display, etc.
        pytest.skip(f"tkinter unavailable: {e}")
    a.root.update_idletasks()
    try:
        yield a
    finally:
        try:
            a.root.destroy()
        except Exception:
            pass


@pytest.fixture
def flowapp(_app):
    """Clean graph, fresh history, known view transform, and a saved (non-dirty)
    state for each GUI test."""
    _app.nodes.clear()
    _app.edges.clear()
    _app.nodes_by_id.clear()
    _app._deselect()
    _app.space_pan = False
    _app.zoom = 1.0
    _app.pan_x = 40.0
    _app.pan_y = 40.0
    _app.controller.reset_interaction()
    _app._reset_history()
    _app._dirty = False
    _app.redraw()
    return _app
