"""
Column inference for PyDataFlow.

infer_columns(target_node_id, target_port, nodes, edges) traces the graph
upstream from a node to determine which column names are available at a given
input port, without requiring a full pipeline execution.

For CSV/Excel import nodes it reads file headers directly.
For other nodes it uses cached node.result if the pipeline has been run,
or propagates column lists through pass-through tools (SelectColumns, etc.).

A ``visited`` set is threaded through the recursion so a cycle in the
edit-time graph (which the engine would reject, but the canvas allows while
wiring) terminates instead of recursing forever.
"""

from __future__ import annotations

import os


def infer_columns(
    target_node_id: str, target_port: str, nodes: list, edges: list
) -> list[str]:
    """
    Trace upstream from (target_node_id, target_port) and return
    the column names available at that input.
    """
    nodes_by_id = {n.id: n for n in nodes}
    # Find which source is wired to this input port
    for edge in edges:
        if edge.dst_node == target_node_id and edge.dst_port == target_port:
            src_node = nodes_by_id.get(edge.src_node)
            if src_node:
                return _cols_from_node(src_node, edge.src_port, nodes_by_id, edges, set())
    return []


def _cols_from_node(node, port: str, nodes_by_id: dict, edges: list, visited: set) -> list[str]:
    if node.id in visited:
        return []
    visited.add(node.id)


    from pydataflow.nodes import get_tool

    # 1. Live result
    if node.result and isinstance(node.result, dict):
        df = node.result.get(port)
        if df is not None and hasattr(df, "columns"):
            return list(df.columns)

    tool = get_tool(node.kind)
    if tool is None:
        return []

    # 2. Import CSV — read file headers
    if node.kind == "import_csv":
        path = node.params.get("file_path", "")
        if path and os.path.exists(path):
            try:
                import pandas as pd

                from pydataflow.constants import DELIM_MAP

                dm = node.params.get("delimiter", "comma")
                sep = DELIM_MAP.get(dm, node.params.get("custom_delim", ",") or ",")
                df = pd.read_csv(path, sep=sep, nrows=0)
                return list(df.columns)
            except Exception:
                pass

    # 3. Import Excel — read sheet headers
    if node.kind == "import_excel":
        path = node.params.get("file_path", "")
        if path and os.path.exists(path):
            try:
                import pandas as pd

                sheet = node.params.get("sheet_name") or 0
                df = pd.read_excel(path, sheet_name=sheet, nrows=0, engine="openpyxl")
                return list(df.columns)
            except Exception:
                pass

    # 4. SelectColumns — forward the selected list
    if node.kind == "select_columns":
        cols = node.params.get("columns", [])
        if isinstance(cols, list) and cols:
            return cols
        if isinstance(cols, str):
            parsed = [c.strip() for c in cols.split(",") if c.strip()]
            if parsed:
                return parsed
        # Fall through to its own upstream
        return _trace_upstream(node, "data", nodes_by_id, edges, visited)

    # 5. For any other pass-through tool, trace upstream recursively
    if "data" in (tool.ins or []) and port == (tool.outs[0] if tool.outs else ""):
        return _trace_upstream(node, "data", nodes_by_id, edges, visited)

    return []


def _trace_upstream(node, in_port: str, nodes_by_id: dict, edges: list, visited: set) -> list[str]:
    for edge in edges:
        if edge.dst_node == node.id and edge.dst_port == in_port:
            src = nodes_by_id.get(edge.src_node)
            if src:
                return _cols_from_node(src, edge.src_port, nodes_by_id, edges, visited)
    return []
