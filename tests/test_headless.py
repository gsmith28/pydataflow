"""Proof that the pure engine imports and runs without tkinter.

The GUI (app.py, canvas_controller.py, renderer.py, properties.py) legitimately
needs tkinter, but the execution half — the tool registry, the engine, the code
exporter and project I/O — must be usable headlessly (CLI, CI, automated runs).

To guarantee that, this test launches a **fresh subprocess** with tkinter forced
to be unimportable (as if Python were built without ``_tkinter``), then imports
those modules and actually runs a tool. If any of them pulled in tkinter at
import time the subprocess would die with ImportError and this test would fail.

Running it in a subprocess keeps the tkinter block from leaking into the rest of
the pytest session (the GUI tests still need a real tkinter).
"""

import os
import subprocess
import sys

# Child program: block tkinter, then import + exercise the pure engine.
_CHILD = r"""
import sys

# Simulate a Python built without tk: poison the C extension and the package so
# every `import tkinter` (including the lazy ones inside build_config) fails.
for _name in (
    "_tkinter",
    "tkinter",
    "tkinter.ttk",
    "tkinter.filedialog",
    "tkinter.colorchooser",
    "tkinter.messagebox",
):
    sys.modules[_name] = None

try:
    import tkinter  # noqa: F401
except ImportError:
    pass
else:
    print("FAIL: tkinter was importable")
    raise SystemExit(3)

# None of these may import tkinter at module scope.
import pydataflow.engine  # noqa: E402,F401
import pydataflow.export_script  # noqa: E402,F401
import pydataflow.project_io  # noqa: E402,F401
import pydataflow.nodes  # noqa: E402
from pydataflow.nodes import all_tools, get_tool  # noqa: E402

# Importing the registry instantiates all 29 tools — none may touch tkinter.
tools = all_tools()
assert tools, "tool registry is empty"

# A real execute() must work with no display.
import pandas as pd  # noqa: E402

df = pd.DataFrame({"n": [3, 1, 2]})
out = get_tool("sort").execute(
    {"rules": [{"column": "n", "order": "ascending"}]},
    {"data": df},
    lambda *a, **k: None,
)
assert list(out["data"]["n"]) == [1, 2, 3], out

# And to_code() (used by the exporter) must work headlessly too.
lines = get_tool("filter_rows").to_code({"conditions": []}, ["df"], "out")
assert any("out" in ln for ln in lines), lines

print("HEADLESS-OK")
"""


def test_engine_imports_and_runs_without_tkinter():
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ)
    env["PYTHONPATH"] = repo_root + os.pathsep + env.get("PYTHONPATH", "")

    proc = subprocess.run(
        [sys.executable, "-c", _CHILD],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    assert "HEADLESS-OK" in proc.stdout, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
