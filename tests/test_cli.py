"""Tests for the headless command-line interface (``pydataflow.cli``).

The ``run`` and ``export`` subcommands are the reason the engine was made
tkinter-free: a pipeline built in the GUI must be re-performable on a machine
with no display (CI, cron). These tests drive ``cli.main`` with real on-disk
pipelines and tmp CSVs, and a subprocess test proves the CLI imports and runs a
pipeline with tkinter blocked.
"""

import os
import subprocess
import sys

from pydataflow import cli, project_io
from pydataflow.engine import Edge, Node


def _write_csv(path) -> None:
    path.write_text("n,label\n3,c\n1,a\n2,b\n", encoding="utf-8")


def _import_sort_pipeline(csv_path):
    """import_csv → sort (ascending on n)."""
    imp = Node("import_csv", 10, 20)
    imp.params["file_path"] = str(csv_path)
    srt = Node("sort", 200, 20)
    srt.params["rules"] = [{"column": "n", "order": "ascending"}]
    edges = [Edge(imp.id, "data", srt.id, "data")]
    return [imp, srt], edges


def test_run_success(tmp_path, capsys):
    csv = tmp_path / "in.csv"
    _write_csv(csv)
    out_csv = tmp_path / "out.csv"

    imp = Node("import_csv", 10, 20)
    imp.params["file_path"] = str(csv)
    exp = Node("export_csv", 200, 20)
    exp.params["file_path"] = str(out_csv)
    edges = [Edge(imp.id, "data", exp.id, "data")]

    pipeline = tmp_path / "p.json"
    project_io.save_project(str(pipeline), [imp, exp], edges)

    code = cli.main(["run", str(pipeline)])
    assert code == 0
    assert out_csv.exists()
    assert "3" in capsys.readouterr().out  # per-node progress went to stdout


def test_run_quiet_suppresses_stdout(tmp_path, capsys):
    csv = tmp_path / "in.csv"
    _write_csv(csv)
    nodes, edges = _import_sort_pipeline(csv)
    pipeline = tmp_path / "p.json"
    project_io.save_project(str(pipeline), nodes, edges)

    code = cli.main(["run", str(pipeline), "--quiet"])
    assert code == 0
    assert capsys.readouterr().out == ""


def test_run_failing_node_returns_nonzero(tmp_path, capsys):
    """A node that raises (missing input file) must yield a non-zero exit."""
    imp = Node("import_csv", 10, 20)
    imp.params["file_path"] = str(tmp_path / "does_not_exist.csv")
    pipeline = tmp_path / "p.json"
    project_io.save_project(str(pipeline), [imp], [])

    code = cli.main(["run", str(pipeline)])
    assert code == 1
    assert "Error" in capsys.readouterr().err  # error surfaced on stderr


def test_run_missing_pipeline_file_returns_nonzero(tmp_path, capsys):
    code = cli.main(["run", str(tmp_path / "nope.json")])
    assert code == 1
    assert "cannot load" in capsys.readouterr().err


def test_export_to_file(tmp_path):
    csv = tmp_path / "in.csv"
    _write_csv(csv)
    nodes, edges = _import_sort_pipeline(csv)
    pipeline = tmp_path / "p.json"
    project_io.save_project(str(pipeline), nodes, edges)

    script = tmp_path / "out.py"
    code = cli.main(["export", str(pipeline), "-o", str(script)])
    assert code == 0
    text = script.read_text(encoding="utf-8")
    assert "pd.read_csv" in text
    assert "sort_values" in text


def test_export_to_stdout(tmp_path, capsys):
    csv = tmp_path / "in.csv"
    _write_csv(csv)
    nodes, edges = _import_sort_pipeline(csv)
    pipeline = tmp_path / "p.json"
    project_io.save_project(str(pipeline), nodes, edges)

    code = cli.main(["export", str(pipeline)])
    assert code == 0
    assert "pd.read_csv" in capsys.readouterr().out


_CHILD = r"""
import sys

for _name in (
    "_tkinter", "tkinter", "tkinter.ttk", "tkinter.filedialog",
    "tkinter.colorchooser", "tkinter.messagebox",
):
    sys.modules[_name] = None

import json
from pydataflow import cli

pipeline, csv_path, out_csv = sys.argv[1], sys.argv[2], sys.argv[3]

with open(csv_path, "w", encoding="utf-8") as fh:
    fh.write("n\n3\n1\n2\n")

rc = cli.main(["run", pipeline, "--quiet"])
assert rc == 0, rc
assert __import__("os").path.exists(out_csv), "export did not run"
print("CLI-HEADLESS-OK")
"""


def test_cli_runs_with_tkinter_blocked(tmp_path):
    """The whole run path must work in a process where tkinter is unimportable."""
    csv = tmp_path / "in.csv"
    out_csv = tmp_path / "out.csv"

    imp = Node("import_csv", 10, 20)
    imp.params["file_path"] = str(csv)
    exp = Node("export_csv", 200, 20)
    exp.params["file_path"] = str(out_csv)
    edges = [Edge(imp.id, "data", exp.id, "data")]
    pipeline = tmp_path / "p.json"
    project_io.save_project(str(pipeline), [imp, exp], edges)

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ)
    env["PYTHONPATH"] = repo_root + os.pathsep + env.get("PYTHONPATH", "")

    proc = subprocess.run(
        [sys.executable, "-c", _CHILD, str(pipeline), str(csv), str(out_csv)],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    assert "CLI-HEADLESS-OK" in proc.stdout, f"stdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
