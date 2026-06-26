"""Tests for marquee / ctrl-click multi-selection and group move.

Most cases drive the app-level selection helpers directly (no pixel math).
Two cases drive ``CanvasController`` with synthetic events to exercise the
click/drag/release wiring end-to-end. All of them need a real ``FlowApp`` and
therefore skip automatically when tkinter can't initialise (headless CI).
"""

import types

import pytest

from constants import NODE_H, NODE_W


def _ev(x, y, state=0):
    """A minimal stand-in for a tkinter event (x/y in screen pixels)."""
    return types.SimpleNamespace(x=x, y=y, x_root=x, y_root=y, state=state)


@pytest.fixture(scope="module")
def _app():
    """One FlowApp for the whole module (repeatedly building Tk roots is flaky
    on Windows). Skips when tkinter can't initialise."""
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
    """Clean graph, fresh history, and a known view transform each test."""
    _app.nodes.clear()
    _app.edges.clear()
    _app.nodes_by_id.clear()
    _app._deselect()
    _app.zoom = 1.0
    _app.pan_x = 40.0
    _app.pan_y = 40.0
    _app.controller.reset_interaction()
    _app._reset_history()
    _app.redraw()
    return _app


# ── Marquee selection (app-level) ─────────────────────────────────────────────


def test_marquee_selects_only_enclosed_nodes(flowapp):
    a = flowapp.add_node("sort", 0, 0)
    b = flowapp.add_node("sort", 400, 0)
    flowapp._deselect()
    # A box is (0,0,170,76); this rect covers A but stops well short of B.
    flowapp._select_in_box(-10, -10, NODE_W + 10, NODE_H + 10, additive=False)
    assert flowapp.selected_ids == {a.id}
    assert b.id not in flowapp.selected_ids


def test_marquee_selects_multiple(flowapp):
    a = flowapp.add_node("sort", 0, 0)
    b = flowapp.add_node("sort", 200, 0)
    flowapp._deselect()
    flowapp._select_in_box(-10, -10, 400, 200, additive=False)
    assert flowapp.selected_ids == {a.id, b.id}


def test_marquee_intersect_counts_partial_overlap(flowapp):
    a = flowapp.add_node("sort", 0, 0)
    flowapp._deselect()
    # Rect clips only the bottom-right corner of A — intersection still selects.
    flowapp._select_in_box(NODE_W - 5, NODE_H - 5, NODE_W + 50, NODE_H + 50, additive=False)
    assert a.id in flowapp.selected_ids


def test_marquee_non_additive_replaces(flowapp):
    a = flowapp.add_node("sort", 0, 0)
    b = flowapp.add_node("sort", 200, 0)
    flowapp.selected_ids = {a.id}
    flowapp._select_in_box(190, -10, 400, 200, additive=False)  # over B only
    assert flowapp.selected_ids == {b.id}


def test_marquee_additive_keeps_existing(flowapp):
    a = flowapp.add_node("sort", 0, 0)
    b = flowapp.add_node("sort", 200, 0)
    flowapp.selected_ids = {a.id}
    flowapp._select_in_box(190, -10, 400, 200, additive=True)  # add B
    assert flowapp.selected_ids == {a.id, b.id}


def test_marquee_skips_nodes_hidden_in_collapsed_container(flowapp):
    container = flowapp.add_node("container", 0, 0)
    child = flowapp.add_node("sort", 30, 40)  # inside the container's footprint
    flowapp._update_node_membership(child)
    assert child.id in container.params.get("_children", [])
    flowapp._collapse_container(container)
    flowapp._deselect()
    # A generous rect over the whole container area must not grab the hidden child.
    flowapp._select_in_box(-20, -20, 400, 400, additive=False)
    assert child.id not in flowapp.selected_ids


# ── Ctrl+click toggle (app-level) ─────────────────────────────────────────────


def test_toggle_select_adds_then_removes(flowapp):
    a = flowapp.add_node("sort", 0, 0)
    flowapp._deselect()
    flowapp._toggle_select(a)
    assert a.id in flowapp.selected_ids
    flowapp._toggle_select(a)
    assert a.id not in flowapp.selected_ids


def test_toggle_select_builds_multi_selection(flowapp):
    a = flowapp.add_node("sort", 0, 0)
    b = flowapp.add_node("sort", 200, 0)
    flowapp._deselect()
    flowapp._toggle_select(a)
    flowapp._toggle_select(b)
    assert flowapp.selected_ids == {a.id, b.id}


# ── Drag companions (app-level) ───────────────────────────────────────────────


def test_drag_companions_returns_other_selected(flowapp):
    a = flowapp.add_node("sort", 0, 0)
    b = flowapp.add_node("sort", 200, 0)
    c = flowapp.add_node("sort", 400, 0)
    flowapp.selected_ids = {a.id, b.id}
    companions = flowapp._drag_companions(a)
    assert {n.id for n in companions} == {b.id}
    assert c.id not in {n.id for n in companions}


def test_drag_companions_empty_for_single_selection(flowapp):
    a = flowapp.add_node("sort", 0, 0)
    flowapp.add_node("sort", 200, 0)
    flowapp.selected_ids = {a.id}
    assert flowapp._drag_companions(a) == []


def test_drag_companions_includes_expanded_container_children(flowapp):
    container = flowapp.add_node("container", 0, 0)
    child = flowapp.add_node("sort", 30, 40)
    flowapp._update_node_membership(child)
    flowapp.selected_ids = {container.id}
    companions = flowapp._drag_companions(container)
    assert child.id in {n.id for n in companions}


# ── Controller-level integration (synthetic events) ───────────────────────────


def test_controller_marquee_selects_both(flowapp):
    a = flowapp.add_node("sort", 0, 0)
    b = flowapp.add_node("sort", 200, 0)
    flowapp._deselect()
    c = flowapp.controller
    c.on_click(_ev(20, 20))  # screen (20,20) -> world (-20,-20): empty space
    c.on_drag(_ev(430, 130))  # rubber-band grows
    c.on_release(_ev(430, 130))  # world (390,90): rect covers both nodes
    assert flowapp.selected_ids == {a.id, b.id}
    assert flowapp.marquee is None  # cleared after release


def test_controller_group_move_then_undo(flowapp):
    a = flowapp.add_node("sort", 0, 0)
    b = flowapp.add_node("sort", 200, 0)
    a_id, b_id = a.id, b.id
    flowapp.selected_ids = {a_id, b_id}
    c = flowapp.controller
    # Press on A's body (screen ~125,91 -> world 85,51 inside A), then drag +50px.
    c.on_click(_ev(125, 91))
    assert flowapp.drag_node is a
    assert {n.id for n in flowapp.drag_children} == {b_id}
    c.on_drag(_ev(175, 91))
    c.on_release(_ev(175, 91))
    assert a.x == pytest.approx(50.0)
    assert b.x == pytest.approx(250.0)  # moved by the same +50 delta
    flowapp.undo()  # one step reverts the whole group move
    # undo rebuilds nodes from the snapshot, so re-fetch by id (a/b are stale).
    assert flowapp.nodes_by_id[a_id].x == pytest.approx(0.0)
    assert flowapp.nodes_by_id[b_id].x == pytest.approx(200.0)


# ── Space-to-pan (synthetic events) ───────────────────────────────────────────


def test_space_pan_drags_the_view(flowapp):
    flowapp.add_node("sort", 0, 0)
    flowapp._deselect()
    flowapp.space_pan = True
    px, py = flowapp.pan_x, flowapp.pan_y
    c = flowapp.controller
    c.on_click(_ev(100, 100))
    assert flowapp.panning is True
    c.on_drag(_ev(150, 130))  # +50x, +30y in screen space
    assert flowapp.pan_x == pytest.approx(px + 50)
    assert flowapp.pan_y == pytest.approx(py + 30)
    c.on_release(_ev(150, 130))
    assert flowapp.panning is False


def test_space_press_on_node_pans_instead_of_selecting(flowapp):
    a = flowapp.add_node("sort", 0, 0)
    flowapp._deselect()
    flowapp.space_pan = True
    flowapp.controller.on_click(_ev(125, 91))  # directly over node A's body
    assert flowapp.panning is True
    assert flowapp.drag_node is None
    assert a.id not in flowapp.selected_ids
