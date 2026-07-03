# PyDataFlow — AI Context

This file gives an AI assistant everything it needs to work on this codebase cold.

---

## What this project is

A **local desktop data pipeline builder** written in Python. The user drags tool nodes onto a canvas, wires them together, configures them in a properties panel, runs the pipeline, and optionally exports it as a standalone pandas script.

- GUI: tkinter (stdlib) — no web server, no Electron
- Data engine: pandas
- Format: pipelines saved as `.json`
- Entry point: `python -m pydataflow` (or `pydataflow` after `pip install`; `python main.py` still works from a source checkout)

---

## Repository layout

```
claudecode_pydataflow/        # repo root
├── main.py                    # Thin launcher shim → pydataflow.__main__:main
├── pyproject.toml             # Deps + packaging (setuptools), ruff, pytest, coverage
├── README.md                  # Developer quickstart + architecture
├── ROADMAP.md                 # Planned enhancements
├── tests/                     # pytest suite (outside the package)
└── pydataflow/                # The installable package (python -m pydataflow)
    ├── __init__.py            # Package marker + __version__
    ├── __main__.py            # `python -m pydataflow` shim → cli.main()
    ├── cli.py                 # argparse dispatch: GUI (default) / run / export — tkinter-free
    ├── app.py                 # FlowApp class: orchestrator (window, palette, props, project I/O)
    ├── canvas_controller.py   # CanvasController: click/drag/wire, zoom/pan, view framing
    ├── engine.py              # Topological sort + execute_flow()
    ├── history.py             # Undo/redo snapshot stack (tkinter-free)
    ├── renderer.py            # Canvas drawing — redraws every frame, no dirty tracking
    ├── properties.py          # Right-hand properties panel, calls tool.build_config()
    ├── column_inference.py    # Traces graph to infer columns without running pipeline
    ├── project_io.py          # save_project() / load_project() — JSON format v3
    ├── settings.py            # Per-user prefs (window, last dir, palette) → ~/.pydataflow/
    ├── export_script.py       # generate_python() — emits standalone pandas .py
    ├── constants.py           # Colours, geometry, CATEGORIES list, TOOL_COLORS
    └── nodes/
        ├── __init__.py        # Registry: get_tool(kind) → BaseTool | None
        ├── base.py            # BaseTool abstract class — pure, no tkinter (headless-safe)
        ├── config_widgets.py  # ConfigWidgets mixin — tkinter widget helpers for build_config
        ├── input_output.py    # ImportCSV, ImportExcel, ShowTable, ExportCSV, ExportExcel
        ├── columns.py         # SelectColumns, RenameColumns, EditColumns, AddColumns, Cleansing, RecordID
        ├── rows.py            # FilterRows, Sort, HeadTail
        ├── join.py            # MergeJoin, Union, UniqueDuplicate
        ├── transform.py       # Summarize, GroupBy, Pivot, Unpivot
        ├── audit.py           # Benford, Sample, SequenceGaps, Stratify, Outliers, Aging
        └── documentation.py   # Comment, Container (visual-only, no data flow)
```

All internal imports are **package-absolute** (`from pydataflow.engine import …`,
`from pydataflow.nodes import get_tool`). Tests import the same way;
`tests/conftest.py` puts the repo root on `sys.path`, so the suite runs without an
editable install (though `pip install -e .` also works and adds the `pydataflow`
console script).

---

## Key design patterns

### Tool contract (BaseTool)

Every data-processing node is a `BaseTool` subclass. Concrete tools inherit
`ConfigWidgets` too (`class Sort(ConfigWidgets, BaseTool)`): that mixin supplies
the tkinter widget helpers (`add_entry`, `add_combobox`, …) used inside
`build_config`. `nodes/base.py` itself imports no tkinter at module scope, and
each `build_config` that touches tkinter directly imports it locally, so the
engine (`nodes` + `engine` + `export_script` + `project_io`) imports and runs
headlessly. `tests/test_headless.py` enforces this in a tkinter-blocked
subprocess.

```python
class BaseTool:
    node_type: str      # unique snake_case key, e.g. "filter_rows"
    display_name: str   # shown in palette and node header
    color: str          # hex colour for palette indicator and node border
    ins: list[str]      # input port names, e.g. ["data"] or ["left", "right"]
    outs: list[str]     # output port names, e.g. ["data"] or ["true", "false"]

    def build_config(self, parent, params, on_change, columns=None): ...
    # Builds tkinter widgets directly into `parent`. Widgets call on_change()
    # when the user edits them, which updates `params` in place.

    def execute(self, params: dict, inputs: dict[str, DataFrame], log) -> dict[str, DataFrame]:
    # Receives params (from UI) and inputs (DataFrames from upstream ports).
    # Returns dict mapping output port name → DataFrame.
    # Raises ValueError with a user-readable message on failure.

    def to_code(self, params, input_vars, output_var, connected_outs) -> list[str]:
    # Returns Python source lines for export_script.py.
    # input_vars: list of variable names matching tool.ins order.
    # output_var: base variable name for outputs.
    # connected_outs: which output ports are actually wired (None = all).
```

### Param storage

`node.params` is a plain `dict[str, Any]`. Keys are set by `build_config()` widget helpers. Common keys you'll see:

- `file_path` — file path string (ImportCSV, ImportExcel)
- `delimiter` — `"comma"` | `"tab"` | `"pipe"` | `"semicolon"` | `"custom"`
- `conditions` — list of `{"column": str, "operator": str, "value": str}` (FilterRows)
- `rules` — list of `{"column": str, "order": "ascending"|"descending"}` (Sort)
- `group_cols` — list of column names (GroupBy)
- `aggs` — list of `{"column": str, "func": str, "alias": str}` (GroupBy)
- `_w`, `_h` — width/height in world units (Container only)

### Execution flow

```
FlowApp.run_flow()
  └─ engine.execute_flow(nodes, edges, log)
       ├─ topological_sort()   — raises ValueError on cycle
       └─ for node in order:
            inputs = {dst_port: upstream_outputs[src_port]}
            out = tool.execute(node.params, inputs, log)
            node.result = out     # stored for preview/properties panel
            node.status = "ok"    # or "failed" / "skipped" / "disabled"
```

A tool that raises is caught, wrapped in `FlowExecutionError` (node_id / kind /
message), logged at error level, and marked `status="failed"` — the run does
**not** abort. Any node with a failed (or already-skipped) node upstream is
**skipped** (`status="skipped"`, logged "skipped (upstream error in kind/id)")
instead of executed, so descendants of a failure don't emit misleading "no
input" errors; independent branches still run. `node.status` drives the red
outline on a failed node (renderer) and the run-log summary (app.py); the CLI
exit code keys off error-level log lines.

### Coordinate system

The canvas has two spaces:

- **World space**: where nodes live (float, unbounded, stored in `node.x`, `node.y`)
- **Screen space**: `screen = world * zoom + pan`

`CanvasController.s2w(sx, sy)` converts screen → world.  
`renderer.py` uses `app.zoom`, `app.pan_x`, `app.pan_y` for all transforms. Interaction
state (zoom, pan, drag, wire, resize) lives on `FlowApp` so the renderer can read it
directly each frame; `canvas_controller.py` holds the event-handling *methods* and
mutates that shared state.

### Container membership

A container "owns" nodes via an explicit `container.params["_children"]` id list — not
geometry. Membership is recomputed only when a node is added or actually dragged
(`FlowApp._update_node_membership`), never on container resize, so resizing never silently
adopts a node beneath it. The container also grows to enclose its children's footprint and
cannot be resized smaller than it.

### Column inference

`column_inference.infer_columns(target_node_id, target_port, nodes, edges)` traces the graph upstream from a node to return a list of available column names. For CSV/Excel imports it reads file headers without loading the data. For other nodes it uses cached `node.result` if available. A `visited` set threaded through the recursion makes edit-time cycles terminate safely.

---

## Things NOT to do

- **Do not add pip dependencies** beyond what's in `pyproject.toml` without updating it — PyDataFlow is deliberately "just Python": stdlib tkinter + pandas + openpyxl.
- **Keep imports package-absolute** — a module inside `pydataflow/` imports its siblings as `from pydataflow.<mod> import …`, never bare `from <mod> import …`. Bare imports only resolve by accident in some run modes and break in others.

---

## How to run

```bash
python -m pydataflow        # launch the GUI (or, after `pip install -e .`:  pydataflow)
```

`python main.py` also works from a source checkout (thin shim → `pydataflow.cli:main`).

### Headless CLI

The same entry point runs saved pipelines without a display — no tkinter is
imported on these paths, so they work in CI / cron:

```bash
pydataflow run pipeline.json [--quiet]     # execute; exit non-zero if any node errored
pydataflow export pipeline.json -o out.py  # emit a standalone pandas script (omit -o → stdout)
```

## How to test

```bash
pytest                                    # run all tests
pytest tests/test_engine.py -v           # specific file
pytest --cov --cov-report=term-missing   # with coverage
```

## How to lint

```bash
ruff check .
ruff format .
```

---

## Current known gaps

- `app.py` still owns several concerns (palette/properties UI, project I/O, logging,
  preview). Canvas interaction was extracted to `canvas_controller.py`; further splits
  (e.g. project I/O) are possible but not yet done.
