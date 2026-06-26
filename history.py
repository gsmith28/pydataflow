"""
Undo / redo history for PyDataFlow.

The :class:`History` here is deliberately ignorant of *what* it stores: the
application hands it opaque snapshot strings (JSON-serialised graphs) and asks
it to remember the sequence. Keeping it free of tkinter and pandas makes the
ordering logic — which is the fiddly part — unit-testable in isolation.

Design: a *baseline* lags one commit behind the live state. ``commit`` is
called **after** a mutation has already been applied, so the live graph is the
new state and ``_baseline`` still holds the state from *before* this mutation —
exactly what undo needs to restore. This sidesteps the awkward timing of UI
widgets that write their value before firing their change callback.

Coalescing: rapid edits that belong to one gesture (dragging a node, typing
into a field) call ``commit`` many times with the same ``coalesce_key``. Only
the first push records an undo entry; the rest just advance the baseline, so a
whole gesture collapses to a single undo step. A boundary (selecting a node,
ending a drag, an undo/redo) clears the key so the next edit starts fresh.
"""

from __future__ import annotations

DEFAULT_MAX_DEPTH = 50


class History:
    def __init__(self, baseline: str, max_depth: int = DEFAULT_MAX_DEPTH) -> None:
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._baseline = baseline
        self._last_key: object | None = None
        self._max = max(1, max_depth)
        self._suspended = False

    # ── Lifecycle ─────────────────────────────────────────────────────────
    def reset(self, baseline: str) -> None:
        """Drop all history and adopt a new clean baseline (load / new file)."""
        self._undo.clear()
        self._redo.clear()
        self._baseline = baseline
        self._last_key = None

    def reset_coalesce(self) -> None:
        """End the current coalescing run, so the next commit starts a new
        undo entry even if it shares a key with the previous one."""
        self._last_key = None

    def suspend(self) -> None:
        """Ignore commits until :meth:`resume`. Used to wrap a multi-step
        operation (e.g. deleting several nodes) so it yields one undo entry:
        suspend, mutate, resume, then a single ``commit``."""
        self._suspended = True

    def resume(self) -> None:
        self._suspended = False

    # ── Recording ─────────────────────────────────────────────────────────
    def commit(self, current: str, coalesce_key: object | None = None) -> None:
        """Record that the graph just changed to ``current``.

        ``coalesce_key`` may be any hashable/comparable token identifying the
        gesture; consecutive commits sharing a non-None key fold into one entry.
        Discrete actions pass ``None`` (never coalesced).
        """
        if self._suspended:
            return
        if coalesce_key is not None and coalesce_key == self._last_key:
            # Same gesture in progress — keep the original pre-gesture entry,
            # just move the baseline forward and invalidate any redo branch.
            self._baseline = current
            self._redo.clear()
            return
        self._undo.append(self._baseline)
        if len(self._undo) > self._max:
            self._undo.pop(0)
        self._baseline = current
        self._last_key = coalesce_key
        self._redo.clear()

    def undo(self, current: str) -> str | None:
        """Return the snapshot to restore, or ``None`` if nothing to undo.

        ``current`` is the live state, parked on the redo stack so it can be
        recovered by :meth:`redo`.
        """
        if not self._undo:
            return None
        self._redo.append(current)
        snap = self._undo.pop()
        self._baseline = snap
        self._last_key = None
        return snap

    def redo(self, current: str) -> str | None:
        if not self._redo:
            return None
        self._undo.append(current)
        snap = self._redo.pop()
        self._baseline = snap
        self._last_key = None
        return snap

    # ── Introspection ─────────────────────────────────────────────────────
    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def depth(self) -> int:
        """Number of undo steps currently available (for tests / status)."""
        return len(self._undo)
