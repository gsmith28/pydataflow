# Next session handoff — ViewState extraction

**Repo state at handoff:** the Phase A–E refactor (headless engine → installable
package → headless CLI → structured errors/skip → validation & doc cleanup) is
complete and committed on `main`. ruff clean, full pytest suite green. Safe to
start fresh. (This file previously described the `app.py` → `canvas_controller.py`
split; that shipped — see ROADMAP §1 — and the stale `88448bb` reference is gone.)

---

## The task (deferred from the last session — do this one next)

Extract the **view / interaction state** off `FlowApp` into an explicit
`ViewState` dataclass owned by `CanvasController` and passed to `Renderer`,
instead of the renderer reaching back into `app.*` for every field each frame.

### Why
`renderer.py` currently reads a grab-bag of loose attributes straight off the
`FlowApp` instance every redraw:

- **View transform:** `app.zoom`, `app.pan_x`, `app.pan_y`
- **Selection:** `app.selected_ids`
- **In-flight wire:** `app.wire_start_node`, `app.wire_start_port`,
  `app.wire_start_dir`, `app.wire_pos`
- **Marquee:** `app.marquee`
- **Pan modifier:** `app.space_pan`

`canvas_controller.py` mutates the same attributes during drag/wire/zoom/pan.
The state is effectively shared global mutable soup hanging off the app object.
Gathering it into one `ViewState` value makes ownership explicit, makes the
renderer's inputs obvious from its signature, and removes the renderer's
dependency on the concrete `FlowApp` type.

### Shape (suggested, adjust as the code dictates)
```python
@dataclass
class ViewState:
    zoom: float = 1.0
    pan_x: float = 40.0
    pan_y: float = 40.0
    selected_ids: set[str] = field(default_factory=set)
    # in-flight wire (None when not wiring)
    wire_start_node: str | None = None
    wire_start_port: str | None = None
    wire_start_dir: str | None = None
    wire_pos: tuple[float, float] | None = None
    # marquee rubber-band (None when not marqueeing)
    marquee: tuple[float, float, float, float] | None = None
    space_pan: bool = False
```
`CanvasController` owns the instance; `Renderer.redraw(nodes, edges, view)` takes
it explicitly. `FlowApp` keeps the graph (`nodes`, `edges`, `nodes_by_id`) and
delegates view mutations to the controller.

### Why it's deferred / handled with care
This is **pure GUI plumbing with no automated coverage** — the renderer and
controller can only be verified by hand. It touches three files that are read
every frame (`app.py`, `canvas_controller.py`, `renderer.py`) plus the shared
`tests/conftest.py` fixture, which currently pokes `_app.zoom`, `_app.pan_x`,
`_app.pan_y`, `_app.space_pan` and calls `_app.controller.reset_interaction()`.
Move in small increments and click-test after each.

### Suggested increments (each keeps `python -m pydataflow` working)
1. Introduce `ViewState` (new module or top of `canvas_controller.py`) and have
   `CanvasController` hold one, but keep `FlowApp` properties as thin proxies
   (`app.zoom` → `self.view.zoom`) so nothing else changes yet. Click-test.
2. Change `Renderer` to accept the `ViewState` explicitly and read from it
   instead of `app.*`. Update the single `redraw` call site. Click-test.
3. Migrate `canvas_controller.py`'s mutations to write through `self.view`.
   Click-test.
4. Remove the now-dead proxy attributes from `FlowApp`; update `conftest.py`'s
   `flowapp` fixture to reset `controller.view` instead of the loose attrs.
   Run pytest (GUI tests skip headlessly but must still pass where tkinter is
   available) + click-test.

Commit after each green click-test; if one goes sideways, revert just that
increment.

---

## Standing constraints (unchanged)
- **"Just Python":** stdlib tkinter + pandas/openpyxl only. No new dependencies.
- **Package-absolute imports** — a module in `pydataflow/` imports siblings as
  `from pydataflow.<mod> import …`. (The old "do not move into a package" rule
  is retired; the package move is done.)
- **One concern per commit** (code + its own doc updates count as one). Include
  the `Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com>` trailer.
- **Owner pushes to `main`** — do not push. `.claude/` stays untracked; never
  commit it.

## Commands
```bash
# sanity check before starting
python -m ruff check .
python -m pytest -q

# after each increment
python -m ruff check .
python -m pytest -q
python -m pydataflow          # MANUAL click-test (checklist below)
```

### Manual click-test checklist
- Drag a tool from the palette onto the canvas
- Wire two nodes together (drag port → port); the in-flight wire tracks the cursor
- Marquee-select on empty canvas; Ctrl+click toggles nodes
- Pan (middle-drag or Space+left-drag) and zoom (wheel) — nodes track the cursor
- Select a node; edit a param in the properties panel
- Run (▶) — log updates, preview shows; a deliberately broken node draws a red
  outline and its downstream nodes are logged as skipped
- Save, then Open the project — graph round-trips
