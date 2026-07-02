"""``python -m pydataflow`` entry point — launches the desktop GUI.

Kept deliberately thin: it checks that pandas is importable (a friendly message
beats an opaque ImportError) and then boots :class:`~pydataflow.app.FlowApp`.
The GUI is imported lazily inside :func:`main` so importing this module never
pulls in tkinter — that keeps the console-script hook cheap and headless-safe.
"""

from __future__ import annotations


def main() -> None:
    """Boot the PyDataFlow desktop application."""
    try:
        import pandas  # noqa: F401
    except ImportError:
        print("Warning: pandas is required.  Run:  pip install pandas openpyxl")

    from pydataflow.app import FlowApp

    FlowApp().run()


if __name__ == "__main__":
    main()
