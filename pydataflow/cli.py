"""Command-line entry point for PyDataFlow.

Three ways in, one function:

* ``pydataflow``                       → launch the desktop GUI (default)
* ``pydataflow run <pipeline.json>``   → execute a saved pipeline headlessly
* ``pydataflow export <pipeline.json>``→ emit a standalone pandas script

The ``run`` and ``export`` paths are the audit payoff of the headless engine:
a pipeline built in the GUI can be re-performed on a schedule (CI, cron) with
no display attached. To keep that promise this module imports **no tkinter** at
module scope — only :func:`_launch_gui` pulls in the GUI, and only lazily. The
engine, project I/O and exporter are all headless-safe and may be imported
where needed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _run(args: argparse.Namespace) -> int:
    """Load a pipeline and execute it, returning a process exit code.

    Returns 0 when every node ran cleanly, 1 when the file can't be loaded or
    any node logged an error (including a cycle in the graph). Node output and
    progress go to stdout (suppressed by ``--quiet``); errors always go to
    stderr so they survive a redirect of stdout.
    """
    from pydataflow import project_io
    from pydataflow.engine import execute_flow

    try:
        nodes, edges = project_io.load_project(args.pipeline)
    except (OSError, ValueError) as e:
        print(f"error: cannot load {args.pipeline}: {e}", file=sys.stderr)
        return 1

    errors = 0

    def log(msg: str, level: str = "info") -> None:
        nonlocal errors
        if level == "error":
            errors += 1
            print(msg, file=sys.stderr)
        elif not args.quiet:
            print(msg)

    try:
        execute_flow(nodes, edges, log)
    except ValueError:
        # A cycle — already logged at error level by execute_flow before it
        # re-raised. Treat as a failed run.
        return 1

    return 1 if errors else 0


def _export(args: argparse.Namespace) -> int:
    """Load a pipeline and write (or print) the equivalent pandas script."""
    from pydataflow import project_io
    from pydataflow.export_script import generate_python

    try:
        nodes, edges = project_io.load_project(args.pipeline)
    except (OSError, ValueError) as e:
        print(f"error: cannot load {args.pipeline}: {e}", file=sys.stderr)
        return 1

    code = generate_python(nodes, edges)
    if args.output:
        Path(args.output).write_text(code, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(code)
    return 0


def _launch_gui(_args: argparse.Namespace | None = None) -> int:
    """Boot the desktop application (the default, no-subcommand path)."""
    try:
        import pandas  # noqa: F401
    except ImportError:
        print("Warning: pandas is required.  Run:  pip install pandas openpyxl")

    from pydataflow.app import FlowApp

    FlowApp().run()
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pydataflow",
        description="Visual data pipeline builder — run with no arguments to launch the GUI.",
    )
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="Execute a saved pipeline headlessly.")
    p_run.add_argument("pipeline", help="Path to a .json pipeline file.")
    p_run.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress per-node progress on stdout; still report errors on stderr.",
    )
    p_run.set_defaults(func=_run)

    p_export = sub.add_parser(
        "export", help="Export a saved pipeline to a standalone pandas script."
    )
    p_export.add_argument("pipeline", help="Path to a .json pipeline file.")
    p_export.add_argument(
        "-o",
        "--output",
        help="Write the script here instead of stdout.",
    )
    p_export.set_defaults(func=_export)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse arguments and dispatch. Returns a process exit code."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        return _launch_gui(args)
    return func(args)


if __name__ == "__main__":
    raise SystemExit(main())
