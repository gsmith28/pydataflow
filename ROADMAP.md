# PyDataFlow — Roadmap

This document tracks planned enhancements. Items are grouped by theme and roughly ordered by priority within each theme. Nothing here is committed to a timeline.

Status labels: `[ ]` not started · `[~]` in progress · `[x]` done

---

## 1. Code quality & internal health

These are not visible to users but make the codebase safer to extend.

- [x] **Extract `DELIM_MAP` to `constants.py`** — single source of truth, used by `input_output.py` and `column_inference.py`.
- [x] **Extract `BaseTool._normalize_columns()`** — coercion of a `params` value to `list[str]` is now a single helper on `BaseTool`, applied across all node modules.
- [x] **Add type hints to `BaseTool` contract** — `build_config`, `execute`, `to_code`, and `subtitle` are fully typed (with `OnChange`/`Log` aliases) so subclasses get IDE support.
- [x] **Split `app.py`** — canvas interaction (click/drag/wire, zoom/pan, view framing) extracted to `canvas_controller.py`; `app.py` keeps graph ops, palette/properties UI, and project I/O. Verified by manual click-test (GUI has no automated coverage). Further splits (e.g. project I/O) remain possible.
- [x] **Split `nodes/preparation.py`** — split by concern into `nodes/columns.py` (select, rename, retype, derive, cleanse, record id) and `nodes/rows.py` (filter, sort, head/tail).
- [ ] **Typed `node.params`** — currently `dict[str, Any]`. Defining per-tool param dataclasses (or TypedDicts) would enable validation and IDE completion.
- [x] **Custom exception type** — tool failures are wrapped in a `FlowExecutionError` (`engine.py`) carrying `node_id` / `kind` / `message`. The engine records a per-node `status` (ok / failed / skipped / disabled) and skips nodes downstream of a failure instead of letting them fail with misleading "no input" errors. (Tool `execute` methods still raise `ValueError`; the engine wraps them.)

---

## 2. Test coverage

- [x] **`tests/test_engine.py`** — topological sort (single, linear, diamond, cycle detection) and execute_flow (order, disabled nodes, unknown tool, and a diamond where one branch fails so its descendants are skipped while the independent branch runs).
- [x] **`tests/test_nodes.py`** — execute() for each tool class with representative inputs.
- [x] **`tests/test_export.py`** — generate_python() round-trip: build a small graph, export, exec the output, compare DataFrames.
- [x] **`tests/test_project_io.py`** — save/load round-trip, version validation (missing / non-integer / newer), malformed JSON, unknown node kind.
- [x] **`tests/test_column_inference.py`** — column propagation through select, rename, and join.
- [x] **CI via GitHub Actions** — runs `ruff check` and `pytest` on every push and PR (`.github/workflows/ci.yml`).

---

## 3. New data sources

- [ ] **Database connector (SQLite)** — `Import SQLite` node: connection string + query. No extra dependencies (sqlite3 is stdlib).
- [ ] **Database connector (generic via SQLAlchemy)** — `Import SQL` node with a connection string field. Optional dependency; shows a helpful error if SQLAlchemy is not installed.
- [ ] **JSON import** — `Import JSON` node: path + optional `orient` parameter.
- [ ] **Parquet import/export** — `Import Parquet` / `Export Parquet` nodes. Requires `pyarrow` (already in the NiceGUI prototype's requirements).
- [ ] **Clipboard import** — `Paste from clipboard` node: reads tab-separated data from the system clipboard for quick paste from Excel.

---

## 4. New transformation tools

- [ ] **Text: Split Column** — split a string column into N columns on a delimiter (inverse of "Text to Columns" from the NiceGUI prototype).
- [ ] **Text: Regex Extract** — extract capture groups from a column into new columns.
- [ ] **Date: Date Parts** — extract year, month, day, weekday, quarter into separate columns.
- [ ] **Date: Date Diff** — compute the difference between two date columns in configurable units.
- [ ] **Window Functions** — rolling average, cumulative sum, rank within group.
- [ ] **Transpose** — flip rows and columns (useful for wide-format data with row-oriented headers).
- [ ] **Cross-join** — produce the Cartesian product of two tables.
- [ ] **Lookup / Map values** — map a column's values to new values using a user-supplied dictionary.

---

## 4a. Audit / forensic analytics

The substantive-testing staples auditors expect from ACL/IDEA. Shipped tools live in
the **Audit** palette category (`nodes/audit.py`); each exports standalone pandas so the
generated script reproduces the test for the audit file.

- [x] **Benford's Law** — first-digit / first-two-digit distribution vs. expected, with deviation.
- [x] **Sample** — random, systematic, and fixed-interval monetary-unit sampling (seeded).
- [x] **Sequence Gaps** — completeness test: missing values in a sequential key (invoice/cheque no.).
- [x] **Stratify** — band a numeric column into ranges with per-band count and total.
- [x] **Outliers** — isolate exceptions by z-score or IQR fence.
- [x] **Aging** — bucket dated items by age from an as-of date, with optional amount totals.
- [ ] **Fuzzy / approximate match** — Levenshtein-based near-duplicate detection (vendor names, addresses).
- [ ] **Round-number test** — flag suspiciously round amounts (multiples of 100/1000).
- [ ] **Weekend / after-hours posting test** — flag entries dated on weekends or outside business hours.
- [ ] **Population vs. sample reconciliation** — control-total / completeness check between two files.

---

## 5. Canvas and UX improvements

- [x] **Keyboard shortcuts** — shipped: Delete/BackSpace (remove selection), Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z (undo/redo), Ctrl+S / Ctrl+Shift+S, Ctrl+O, Ctrl+E, F5 / Ctrl+R (run), Ctrl+F (fit), Ctrl+0 (1:1), Ctrl+± (zoom), Escape (cancel wire / deselect), and hold Space to pan with a left-drag. A focus guard keeps the bare keys from firing while a text field is focused.
- [x] **Multi-select** — Ctrl+click toggles individual nodes; drag a rubber-band marquee on empty canvas to select a region (Ctrl+drag extends the current selection). The whole group moves together and deletes as a single undo step. (Left-drag is now marquee; pan with the middle mouse button or by holding Space and left-dragging.)
- [x] **Undo / redo** — snapshot history (Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z) covering add / delete / move / resize / connect / param edits / clear. Drags and bursts of typing coalesce into one step; multi-node deletes undo as one. Tk-free logic lives in `history.py`.
- [ ] **Minimap** — small overview panel in the corner showing the full canvas with a viewport indicator.
- [ ] **Auto-layout** — a "tidy layout" button that arranges nodes left-to-right in topological order.
- [ ] **Edge labels** — show port names on wires when a node has multiple output ports.
- [x] **Inline data preview on node** — row-count and run-time badges render directly on the node after a run (gated on zoom for legibility).
- [x] **Collapsible palette sections** — each category header collapses/expands; the collapsed set persists across sessions via `settings.py`.
- [x] **Persisted preferences** — `settings.py` stores window geometry, last-used folder for file dialogs, and palette collapsed state in `~/.pydataflow/settings.json`.
- [x] **Search palette** — type-to-filter the tool palette; matching sections auto-expand while filtering, Escape clears the box.
- [x] **Recent files** — File ▸ Open Recent lists the last 8 projects (persisted in `settings.py`), with missing paths filtered out and a Clear Recent action.
- [x] **Menu bar** — top menu (File / Edit / Run / View) mirroring the toolbar, with accelerator labels matching the keyboard shortcuts.
- [x] **Status bar** — bottom strip showing node/edge counts, current zoom, and selection size; refreshed on every redraw.

---

## 6. Execution improvements

- [ ] **Incremental execution** — only re-run nodes whose parameters or upstream data changed since the last run. Cache node results.
- [ ] **Run-to-node** — right-click a node → "Run up to here" without executing downstream.
- [ ] **Background execution** — run the pipeline in a thread so the UI stays responsive; show a progress indicator.
- [x] **Row-count warnings** — `execute_flow` logs a warning when a node outputs 0 rows or ≥ 1,000,000 rows (advisory only; never blocks execution).
- [~] **Execution profiling** — per-node elapsed time is captured (`node.exec_ms`) and shown as an on-node badge; surfacing it in the run log is still pending.

---

## 7. Export and sharing

- [ ] **Export to Jupyter notebook** — generate a `.ipynb` with cells per node, markdown explanations, and inline previews.
- [ ] **Export to SQL** — where possible, generate equivalent SQL instead of pandas code.
- [x] **Pipeline sharing (headless CLI)** — `pydataflow run pipeline.json [--quiet]` executes a saved pipeline with a stdout logger and exits non-zero if any node errored; `pydataflow export pipeline.json -o script.py` emits the standalone pandas script. Neither path imports tkinter, so saved pipelines can be re-performed in CI / cron.
- [ ] **Pipeline parameters** — designate certain node params as "runtime parameters" that can be overridden on the CLI or via a launch dialog.

---

## 8. Longer-term / speculative

- [ ] **Custom tool builder** (port from NiceGUI prototype) — UI for defining a new tool by writing a Python snippet, without editing source code.
- [ ] **Plugin system** — load additional tool modules from a user-specified directory.
- [ ] **Dark / light theme toggle** — currently hardcoded dark theme.
- [ ] **Accessibility** — keyboard-navigable canvas, screen-reader-friendly widget labels.
- [ ] **Packaging** — `pyinstaller` or `cx_Freeze` build for a single-file executable that non-Python users can run.
