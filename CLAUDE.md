# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

---

## What this project is

A **local desktop data pipeline builder**. The user drags tool nodes onto a canvas, wires them together, configures them in a properties panel, runs the pipeline, and optionally exports it as a standalone pandas script. GUI is stdlib tkinter (no web server, no Electron), the data engine is pandas, and pipelines are saved as `.json`. Dependencies are deliberately just pandas + openpyxl.

---

## Commands

```bash
python -m pydataflow                       # launch the GUI (python main.py also works)
pydataflow run pipeline.json [--quiet]     # headless: execute; exit non-zero if any node errored
pydataflow export pipeline.json -o out.py  # headless: emit pandas script (omit -o → stdout)

pip install -e ".[dev]"                    # dev setup: pytest, pytest-cov, ruff
pytest                                     # all tests
pytest tests/test_engine.py::test_name     # single test (or just the file, with -v)
pytest --cov --cov-report=term-missing     # coverage
ruff check .                               # lint
ruff format .                              # format
```

`run` and `export` import no tkinter, so they work in CI / cron. An editable install isn't required for the test suite — `tests/conftest.py` puts the repo root on `sys.path`.

### Testing model

CI (`.github/workflows/ci.yml`, Python 3.12) runs `ruff check .` and `pytest` on every push/PR to `main` — **with no display, so the GUI tests skip there**. Engine, nodes, and CLI behaviour must therefore be covered by the headless tests (`test_nodes.py`, `test_engine.py`, `test_cli.py`, `test_export.py`, …), not only exercised through GUI ones.

GUI integration tests (`test_multiselect.py`, `test_close_guard.py`, `test_history.py`, …) share **one session-scoped `FlowApp`** via the `flowapp` fixture in `conftest.py`: creating multiple Tk roots in one process is flaky, so the fixture resets one shared app between tests instead.

---

## Repository layout

```
pydataflow/                    # repo root
├── main.py                    # thin shim → pydataflow.cli:main
├── pyproject.toml             # deps + packaging (setuptools), ruff/pytest/coverage config
├── README.md / ROADMAP.md / PRODUCT_OVERVIEW.md
├── NEXT_SESSION.md            # handoff notes for the next planned refactor
├── .github/workflows/ci.yml
├── tests/
└── pydataflow/                # the installable package
    ├── cli.py                 # argparse dispatch: GUI (default) / run / export — tkinter-free
    ├── app.py                 # FlowApp: orchestrator (window, palette, props, project I/O)
    ├── canvas_controller.py   # canvas interaction: click/drag/wire, zoom/pan, view framing
    ├── engine.py              # topological sort + execute_flow()
    ├── history.py             # undo/redo snapshot stack (tkinter-free)
    ├── renderer.py            # canvas drawing — full redraw every frame, no dirty tracking
    ├── properties.py          # right-hand properties panel; calls tool.build_config()
    ├── column_inference.py    # infer available columns without running the pipeline
    ├── project_io.py          # save/load .json projects, FORMAT_VERSION
    ├── settings.py            # per-user prefs → ~/.pydataflow/
    ├── export_script.py       # generate_python() — standalone pandas script
    ├── constants.py           # colours, geometry, CATEGORIES, TOOL_COLORS
    └── nodes/                 # one BaseTool subclass per tool
        ├── __init__.py        # registry: get_tool(kind) → BaseTool | None
        ├── base.py            # BaseTool — no tkinter (headless-safe)
        ├── config_widgets.py  # ConfigWidgets mixin — tkinter helpers for build_config
        ├── input_output.py    # CSV/Excel import & export, Show Table
        ├── columns.py         # select / rename / edit / add columns, cleansing, record id
        ├── rows.py            # filter, sort, head/tail
        ├── join.py            # merge/join, union, unique/duplicate
        ├── transform.py       # summarize, group-by, pivot, unpivot
        ├── audit.py           # Benford, sample, sequence gaps, stratify, outliers, aging
        └── documentation.py   # Comment, Container — visual only, no data flow
```

---

## Architecture

### Tool contract (BaseTool)

Every data-processing node is a `BaseTool` subclass; concrete tools also inherit `ConfigWidgets` (`class Sort(ConfigWidgets, BaseTool)`), the mixin that supplies tkinter widget helpers (`add_entry`, `add_combobox`, …) used inside `build_config`. Any `build_config` that touches tkinter beyond the mixin imports it locally, keeping `nodes/` importable headlessly.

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
    # inputs: DataFrames keyed by input port. Returns output port → DataFrame.
    # Raises ValueError with a user-readable message on failure.

    def to_code(self, params, input_vars, output_var, connected_outs) -> list[str]:
    # Returns Python source lines for export_script.py.
    # input_vars matches tool.ins order; output_var is the base output name;
    # connected_outs = which output ports are actually wired (None = all).
```

### Adding a new tool

1. Subclass `BaseTool` (plus `ConfigWidgets` if it has config UI) in the right `nodes/` file.
2. Register it in `nodes/__init__.py` — add the import and an instance to the `_tools` list.
3. Add its colour to `TOOL_COLORS` and its palette entry to `CATEGORIES`, both in `constants.py`.
4. Cover `execute` (and `to_code` if non-trivial) in `tests/test_nodes.py` / `tests/test_export.py`.

### Param storage

`node.params` is a plain `dict[str, Any]`, written by `build_config()` widgets. Common keys:

- `file_path` — file path string (ImportCSV, ImportExcel)
- `delimiter` — `"comma"` | `"tab"` | `"pipe"` | `"semicolon"` | `"custom"`
- `conditions` — list of `{"column", "operator", "value"}` (FilterRows)
- `rules` — list of `{"column", "order"}` (Sort)
- `group_cols` / `aggs` — column list / list of `{"column", "func", "alias"}` (GroupBy)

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

A tool that raises is caught, wrapped in `FlowExecutionError` (node_id / kind / message), logged at error level, and marked `status="failed"` — the run does **not** abort. Any node downstream of a failed or skipped node is **skipped** rather than executed, so descendants of a failure don't emit misleading "no input" errors; independent branches still run. `node.status` drives the red outline on failed nodes (renderer) and the run-log summary (app.py); the CLI exit code keys off error-level log lines.

### Coordinate system and view state

Nodes live in **world space** (float, unbounded, `node.x` / `node.y`); the screen transform is `screen = world * zoom + pan`, inverted by `CanvasController.s2w()`. Interaction state (zoom, pan, drag, wire, marquee) lives as loose attributes on `FlowApp`: `canvas_controller.py` holds the event-handling methods that mutate it, and `renderer.py` reads `app.zoom` / `app.pan_x` / `app.pan_y` directly each frame.

### Container membership

A container "owns" nodes via an explicit `container.params["_children"]` id list — not geometry (its size is `params["_w"]` / `params["_h"]` in world units). Membership is recomputed only when a node is added or actually dragged (`FlowApp._update_node_membership`), never on container resize, so resizing never silently adopts a node beneath it. The container also grows to enclose its children's footprint and cannot be resized smaller than it.

### Column inference

`column_inference.infer_columns(target_node_id, target_port, nodes, edges)` traces the graph upstream to return the column names available at a port — this fills the column dropdowns without running the pipeline. For CSV/Excel imports it reads file headers without loading data; for other nodes it uses cached `node.result` if available. A `visited` set makes edit-time cycles terminate safely.

### Project file format

Pipelines are JSON with a top-level `"version"` field; `FORMAT_VERSION` (currently 3) lives in `project_io.py` and is bumped when the schema changes. `load_project()` rejects files from a newer version and validates node kinds against the registry.

---

## Hard rules

- **Do not add pip dependencies** beyond what's in `pyproject.toml` without updating it — PyDataFlow is deliberately "just Python": stdlib tkinter + pandas + openpyxl.
- **Keep imports package-absolute** — modules inside `pydataflow/` import siblings as `from pydataflow.<mod> import …`, never bare `from <mod> import …`. Bare imports only resolve by accident in some run modes and break in others. Tests import the same way.
- **Don't import tkinter at module scope** anywhere the headless paths touch (`cli.py`, `engine.py`, `project_io.py`, `export_script.py`, `history.py`, `nodes/base.py`, tool `execute`/`to_code`) — `tests/test_headless.py` enforces this in a tkinter-blocked subprocess.

---

## Current known gaps

`app.py` still owns several concerns (palette/properties UI, project I/O, logging, preview). Canvas interaction was already extracted to `canvas_controller.py`; `NEXT_SESSION.md` describes the next planned split — gathering the shared view/interaction state into an explicit `ViewState` dataclass so the renderer stops reaching into `FlowApp` attributes.
