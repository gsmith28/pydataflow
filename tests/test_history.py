"""Tests for the undo/redo ordering logic in history.py.

Snapshots are modelled as plain strings ("A", "B", …) so these tests exercise
the stack behaviour without any tkinter or graph machinery.

The second half drives a real ``FlowApp`` to check the wiring end-to-end; those
tests skip automatically when no display is available (e.g. headless CI).
"""

import pytest

from history import History


def test_empty_history_has_nothing_to_do():
    h = History("A")
    assert not h.can_undo
    assert not h.can_redo
    assert h.undo("A") is None
    assert h.redo("A") is None


def test_single_commit_undo_redo():
    h = History("A")
    h.commit("B")
    assert h.can_undo
    assert h.undo("B") == "A"
    assert not h.can_undo
    assert h.can_redo
    assert h.redo("A") == "B"


def test_linear_chain_undo_then_redo():
    h = History("A")
    h.commit("B")
    h.commit("C")
    assert h.depth == 2
    assert h.undo("C") == "B"
    assert h.undo("B") == "A"
    assert not h.can_undo
    assert h.redo("A") == "B"
    assert h.redo("B") == "C"
    assert not h.can_redo


def test_commit_after_undo_discards_redo_branch():
    h = History("A")
    h.commit("B")
    h.undo("B")  # back to A, redo holds B
    assert h.can_redo
    h.commit("X")  # new branch from A
    assert not h.can_redo
    assert h.undo("X") == "A"


def test_coalesced_commits_collapse_to_one_entry():
    h = History("A")
    h.commit("A1", coalesce_key="drag")
    h.commit("A2", coalesce_key="drag")
    h.commit("A3", coalesce_key="drag")
    assert h.depth == 1  # whole gesture = one undo step
    assert h.undo("A3") == "A"  # restores pre-gesture state


def test_reset_coalesce_starts_a_new_entry():
    h = History("A")
    h.commit("A1", coalesce_key="drag")
    h.reset_coalesce()
    h.commit("A2", coalesce_key="drag")
    assert h.depth == 2


def test_none_key_never_coalesces():
    h = History("A")
    h.commit("B")  # key None
    h.commit("C")  # key None
    assert h.depth == 2


def test_different_keys_do_not_coalesce():
    h = History("A")
    h.commit("A1", coalesce_key=("param", "n1"))
    h.commit("A2", coalesce_key=("param", "n2"))
    assert h.depth == 2


def test_suspend_ignores_commits_until_resume():
    h = History("A")
    h.suspend()
    h.commit("B")
    h.commit("C")
    assert h.depth == 0
    h.resume()
    h.commit("D")  # single entry capturing the pre-suspend baseline
    assert h.depth == 1
    assert h.undo("D") == "A"


def test_max_depth_evicts_oldest():
    h = History("A", max_depth=3)
    for s in ("B", "C", "D", "E"):
        h.commit(s)
    assert h.depth == 3
    # Oldest baseline "A" was evicted; deepest undo now reaches "B".
    assert h.undo("E") == "D"
    assert h.undo("D") == "C"
    assert h.undo("C") == "B"
    assert not h.can_undo


def test_reset_clears_everything():
    h = History("A")
    h.commit("B")
    h.commit("C")
    h.reset("Z")
    assert not h.can_undo
    assert not h.can_redo
    assert h.depth == 0
    h.commit("Y")
    assert h.undo("Y") == "Z"


# ── FlowApp integration (skipped when no display) ─────────────────────────────


@pytest.fixture(scope="module")
def _app():
    """One FlowApp for the whole module — repeatedly creating/destroying Tk
    roots is flaky on some platforms, so we build a single root and reset it
    between tests. Skips when tkinter can't initialise (headless CI)."""
    pytest.importorskip("tkinter")
    try:
        import app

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
    """A clean graph + fresh undo history for each integration test."""
    _app.nodes.clear()
    _app.edges.clear()
    _app.nodes_by_id.clear()
    _app._deselect()
    _app._reset_history()
    _app.redraw()
    return _app


def test_app_add_undo_redo(flowapp):
    flowapp.add_node("sort", 100, 100)
    assert len(flowapp.nodes) == 1
    flowapp.undo()
    assert len(flowapp.nodes) == 0
    flowapp.redo()
    assert len(flowapp.nodes) == 1


def test_app_move_coalesces_to_one_undo_step(flowapp):
    node = flowapp.add_node("sort", 100, 100)
    flowapp._history_boundary()  # close the "add" run
    for x in (150.0, 200.0, 260.0):
        node.x = x
        flowapp.mark_dirty(coalesce_key=("move", node.id))
    flowapp._history_boundary()
    assert flowapp.nodes[0].x == 260.0
    flowapp.undo()  # one step reverts the whole drag
    assert flowapp.nodes[0].x == 100.0


def test_app_delete_then_undo_restores_node_and_edges(flowapp):
    a = flowapp.add_node("import_csv", 0, 0)
    b = flowapp.add_node("sort", 200, 0)
    flowapp._add_edge(a, "data", b, "data")
    assert len(flowapp.edges) == 1

    flowapp.selected_ids = {a.id}
    flowapp._delete_selected()
    assert a.id not in flowapp.nodes_by_id
    assert len(flowapp.edges) == 0  # incident edge removed with the node

    flowapp.undo()
    assert a.id in flowapp.nodes_by_id
    assert len(flowapp.edges) == 1


def test_app_param_edits_coalesce_into_one_step(flowapp):
    node = flowapp.add_node("filter_rows", 0, 0)
    flowapp._history_boundary()
    node.params["x"] = 1
    flowapp.mark_dirty(coalesce_key=("param", node.id))
    node.params["x"] = 2
    flowapp.mark_dirty(coalesce_key=("param", node.id))
    assert flowapp.nodes[0].params.get("x") == 2
    flowapp.undo()  # single revert clears the whole edit burst
    assert "x" not in flowapp.nodes[0].params


def test_app_clear_canvas_is_undoable(flowapp):
    flowapp.add_node("sort", 0, 0)
    flowapp.add_node("head_tail", 100, 0)
    flowapp._dirty = False  # skip the confirm dialog branch
    flowapp.clear_canvas()
    assert len(flowapp.nodes) == 0
    flowapp.undo()
    assert len(flowapp.nodes) == 2


def test_app_new_action_discards_redo(flowapp):
    flowapp.add_node("sort", 0, 0)
    flowapp.undo()
    assert len(flowapp.nodes) == 0
    flowapp.add_node("head_tail", 50, 50)  # new branch
    assert not flowapp._history.can_redo
    flowapp.redo()  # no-op
    assert len(flowapp.nodes) == 1
