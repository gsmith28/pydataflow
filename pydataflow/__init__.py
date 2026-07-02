"""PyDataFlow — a local, offline visual data-pipeline builder.

The package bundles both halves of the app:

* the **pure engine** (:mod:`~pydataflow.engine`, :mod:`~pydataflow.nodes`,
  :mod:`~pydataflow.export_script`, :mod:`~pydataflow.project_io`,
  :mod:`~pydataflow.column_inference`, :mod:`~pydataflow.constants`) —
  importable without a display, and
* the **tkinter GUI** (:mod:`~pydataflow.app`,
  :mod:`~pydataflow.canvas_controller`, :mod:`~pydataflow.renderer`,
  :mod:`~pydataflow.properties`) — the desktop front-end.

Launch the GUI with ``python -m pydataflow`` (or the ``pydataflow`` console
script installed by ``pip install``).
"""

from __future__ import annotations

__version__ = "0.1.0"
