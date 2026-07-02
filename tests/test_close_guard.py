"""Tests for the unsaved-changes guard on window close (``_on_close``).

The close handler fires from both the window's X button (``WM_DELETE_WINDOW``)
and File ▸ Exit. When the project is dirty it must offer Save / Don't Save /
Cancel and only destroy the window when the user really means to.

These drive ``FlowApp._on_close`` with ``messagebox.askyesnocancel`` and the
destructive calls (``root.destroy``, ``save_project``) stubbed, so no real
dialog appears and the shared Tk root is never actually torn down. The shared
``flowapp`` fixture (tests/conftest.py) skips when tkinter can't initialise
(headless CI).
"""


def _patch(flowapp, monkeypatch, answer, *, save_clears=True):
    """Stub the dialog and destructive calls; return a record of side effects.

    ``answer`` is what the Save/Don't Save/Cancel dialog returns
    (True / False / None). ``save_clears`` mimics whether the save actually
    completed (a cancelled Save As leaves the project dirty).
    """
    import pydataflow.app as app_module

    rec = {"asked": False, "saved": False, "destroyed": False}

    def _ask(*a, **k):
        rec["asked"] = True
        return answer

    def _save():
        rec["saved"] = True
        if save_clears:
            flowapp._dirty = False

    monkeypatch.setattr(app_module.messagebox, "askyesnocancel", _ask)
    monkeypatch.setattr(app_module.settings, "set", lambda *a, **k: None)
    monkeypatch.setattr(flowapp, "save_project", _save)
    monkeypatch.setattr(flowapp.root, "destroy", lambda: rec.__setitem__("destroyed", True))
    return rec


def test_clean_exit_closes_without_prompt(flowapp, monkeypatch):
    flowapp._dirty = False
    rec = _patch(flowapp, monkeypatch, answer=None)
    flowapp._on_close()
    assert rec["asked"] is False  # nothing unsaved → no dialog
    assert rec["destroyed"] is True


def test_dirty_cancel_keeps_window_open(flowapp, monkeypatch):
    flowapp._dirty = True
    rec = _patch(flowapp, monkeypatch, answer=None)  # Cancel
    flowapp._on_close()
    assert rec["asked"] is True
    assert rec["saved"] is False
    assert rec["destroyed"] is False
    assert flowapp._dirty is True  # still dirty, nothing lost


def test_dirty_dont_save_closes(flowapp, monkeypatch):
    flowapp._dirty = True
    rec = _patch(flowapp, monkeypatch, answer=False)  # Don't Save
    flowapp._on_close()
    assert rec["asked"] is True
    assert rec["saved"] is False
    assert rec["destroyed"] is True


def test_dirty_save_then_closes(flowapp, monkeypatch):
    flowapp._dirty = True
    rec = _patch(flowapp, monkeypatch, answer=True)  # Save
    flowapp._on_close()
    assert rec["asked"] is True
    assert rec["saved"] is True
    assert rec["destroyed"] is True


def test_dirty_save_cancelled_aborts_close(flowapp, monkeypatch):
    flowapp._dirty = True
    # User chose Save but then cancelled the Save As dialog, so it stays dirty.
    rec = _patch(flowapp, monkeypatch, answer=True, save_clears=False)
    flowapp._on_close()
    assert rec["saved"] is True
    assert rec["destroyed"] is False  # close aborted — work preserved
    assert flowapp._dirty is True
