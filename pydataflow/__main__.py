"""``python -m pydataflow`` entry point.

Delegates to :func:`pydataflow.cli.main`, which dispatches between launching the
GUI (no arguments) and the headless ``run`` / ``export`` subcommands. Importing
this module never pulls in tkinter — the GUI is imported lazily inside the CLI.
"""

from __future__ import annotations

from pydataflow.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
