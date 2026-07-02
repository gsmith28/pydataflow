"""
Base class for all PyDataFlow tool nodes.

Every tool is a subclass of BaseTool registered in nodes/__init__.py.
Subclasses must set the class attributes and override the three contract
methods: build_config, execute, to_code.

This module imports no tkinter at module scope so the pure execution engine can
be imported headlessly (CLI, tests, CI). The tkinter widget-builder helpers used
by build_config live in the ``nodes.config_widgets`` mixin, which every concrete
tool inherits alongside BaseTool.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import tkinter as tk

    import pandas as pd

# Called by config widgets after every param edit so the canvas redraws.
OnChange = Callable[[], None]
# Engine logger: log(message, level="info").
Log = Callable[..., None]


class BaseTool:
    """Abstract base for all PyDataFlow tool nodes.

    Subclass contract
    -----------------
    Set class attributes:
        node_type     -- unique snake_case key used in the registry and .json files
        display_name  -- shown in the palette and node header
        color         -- hex colour for palette indicator and node border
        ins           -- ordered list of input port names, e.g. ["data"]
        outs          -- ordered list of output port names, e.g. ["true", "false"]

    Override the three contract methods:
        build_config  -- build tkinter widgets into the properties panel
        execute       -- run the transformation, return {port: DataFrame}
        to_code       -- return Python source lines for the export script

    Concrete tools also inherit ``nodes.config_widgets.ConfigWidgets``, which
    provides the widget helpers (add_entry, add_combobox, …) to call inside
    build_config.
    """

    node_type: str = ""
    display_name: str = ""
    color: str = "#4a9eff"
    ins: list[str] = []
    outs: list[str] = []
    is_visual_only: bool = False

    # --- contract methods ---------------------------------------------------

    def build_config(
        self,
        parent: tk.Widget,
        params: dict,
        on_change: OnChange,
        columns: list[str] | None = None,
    ) -> None:
        """Build the configuration UI for this tool into *parent*.

        *params* is mutated in place as the user edits widgets.
        *on_change* must be called after every param update so the canvas
        redraws the subtitle and marks the project dirty.
        *columns* is the list of column names inferred from upstream data;
        pass to column-aware widgets (dropdowns, multiselects).
        """

    def execute(
        self, params: dict, inputs: dict[str, pd.DataFrame], log: Log
    ) -> dict[str, pd.DataFrame]:
        """Run the transformation and return outputs.

        *inputs* maps input port name → DataFrame (may be empty for source nodes).
        *log* is a callable: log(message: str, level: str = "info").

        Return a dict mapping output port name → DataFrame.
        Raise ValueError with a user-readable message on misconfiguration.
        """
        return {}

    def to_code(
        self,
        params: dict,
        input_vars: list[str],
        output_var: str,
        connected_outs: list[str] | None = None,
    ) -> list[str]:
        """Return Python source lines equivalent to execute() for export.

        *input_vars*     -- variable names for each input port (same order as self.ins)
        *output_var*     -- base variable name to assign outputs to
        *connected_outs* -- output port names that are wired downstream
                            (None means emit all ports)

        Multi-output nodes should suffix output_var with the port name,
        e.g. f"{output_var}_true" and f"{output_var}_false".
        """
        return []

    def subtitle(self, params: dict) -> str:
        """Return a short summary string shown below the node title on the canvas."""
        return ""

    # --- param helpers (use inside execute / to_code) -----------------------

    @staticmethod
    def _normalize_columns(value: object) -> list[str]:
        """Coerce a column-list param to a list of column names.

        Accepts a list (copied), a comma-separated string, or None. Empty/
        whitespace entries in a string are dropped.
        """
        if value is None:
            return []
        if isinstance(value, str):
            return [c.strip() for c in value.split(",") if c.strip()]
        return list(value)
