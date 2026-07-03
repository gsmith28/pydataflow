"""
Execution engine for PyDataFlow.

Provides two public functions:
  - topological_sort(nodes, edges) → ordered list of nodes (raises on cycles)
  - execute_flow(nodes, edges, log) → runs all non-disabled nodes in dependency order

Each node's output is stored on node.result as dict[port_name, DataFrame], and
its outcome on node.status ("ok" / "failed" / "skipped" / "disabled" / None).
A tool failure is wrapped in FlowExecutionError and logged, but does not abort
the run: nodes downstream of a failure are skipped (not executed), so they
report an honest "skipped (upstream error…)" rather than a misleading "no
input" error, while independent branches still run.
"""

from __future__ import annotations

import time
import uuid
from collections import defaultdict, deque
from collections.abc import Callable

import pandas as pd

from pydataflow.nodes import get_tool

# Above this row count a node logs a performance hint; 0 rows logs a
# misconfiguration hint. Both are advisory — execution is never blocked.
WARN_LARGE_ROWS = 1_000_000


class FlowExecutionError(Exception):
    """A tool failed during ``execute_flow``.

    Carries the identifying context (``node_id``, ``kind``) alongside the raw
    ``message`` so callers — the run log, the GUI, the CLI — can render a clear,
    attributable error instead of a bare exception string. ``execute_flow``
    catches tool exceptions and wraps them in this type; it does not re-raise
    (a single failed node no longer aborts the whole run — see the skip logic).
    """

    def __init__(self, node_id: str, kind: str, message: str) -> None:
        self.node_id = node_id
        self.kind = kind
        self.message = message
        super().__init__(f"[{kind}] Error: {message}")


class Node:
    __slots__ = (
        "id",
        "kind",
        "x",
        "y",
        "params",
        "result",
        "disabled",
        "annotation",
        "exec_ms",
        "status",
    )

    def __init__(
        self,
        kind: str,
        x: float = 100,
        y: float = 100,
        node_id: str | None = None,
        params: dict | None = None,
        disabled: bool = False,
        annotation: str = "",
    ) -> None:
        self.id = node_id or uuid.uuid4().hex[:8]
        self.kind = kind
        self.x = x
        self.y = y
        self.params: dict = params or {}
        self.result: dict | None = None
        self.disabled = disabled
        self.annotation = annotation
        # Wall-clock milliseconds for the last execute() of this node (or None
        # if it has not run / was skipped / errored). Drives the on-node badge.
        self.exec_ms: float | None = None
        # Outcome of the last execute_flow: None (not run), "ok", "failed",
        # "skipped" (a transitive upstream failed), or "disabled". Drives the
        # red outline on a failed node and the run-log summary.
        self.status: str | None = None


class Edge:
    __slots__ = ("id", "src_node", "src_port", "dst_node", "dst_port")

    def __init__(
        self, src_node: str, src_port: str, dst_node: str, dst_port: str, edge_id: str | None = None
    ) -> None:
        self.id = edge_id or uuid.uuid4().hex[:8]
        self.src_node = src_node
        self.src_port = src_port
        self.dst_node = dst_node
        self.dst_port = dst_port


def topological_sort(nodes: list[Node], edges: list[Edge]) -> list[Node]:
    """Return nodes in execution order using Kahn's algorithm.

    Edges that reference node IDs not in `nodes` are silently ignored (dangling
    references from a partially-deleted graph).

    Raises ValueError if a cycle is detected.
    """
    all_ids = {n.id for n in nodes}
    in_deg: dict[str, int] = {n.id: 0 for n in nodes}
    adj: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        if e.src_node in all_ids and e.dst_node in all_ids:
            adj[e.src_node].append(e.dst_node)
            in_deg[e.dst_node] += 1

    by_id = {n.id: n for n in nodes}
    queue: deque[Node] = deque(n for n in nodes if in_deg[n.id] == 0)
    result: list[Node] = []
    while queue:
        node = queue.popleft()
        result.append(node)
        for dst_id in adj[node.id]:
            in_deg[dst_id] -= 1
            if in_deg[dst_id] == 0:
                queue.append(by_id[dst_id])

    if len(result) != len(nodes):
        raise ValueError("Cycle detected in workflow graph")
    return result


def execute_flow(
    nodes: list[Node], edges: list[Edge], log: Callable[[str, str], None] | None = None
) -> dict:
    """Run all non-disabled nodes in topological order.

    Each node's result dict is stored on node.result after execution, and its
    outcome on node.status ("ok" / "failed" / "skipped" / "disabled" / None).

    A tool failure is wrapped in :class:`FlowExecutionError`, logged at error
    level, and recorded — but does not abort the run. Any node with a failed
    (or already-skipped) node anywhere upstream is itself **skipped** rather
    than executed, so its descendants report an honest "skipped (upstream
    error…)" instead of a misleading "no input" error. Independent branches
    still run to completion.

    Returns a dict mapping node_id → output dict (only nodes that produced
    output appear). Raises ValueError if the graph contains a cycle.
    """

    def _log(msg: str, level: str = "info") -> None:
        if log:
            log(msg, level)

    results: dict[str, dict] = {}
    by_id = {n.id: n for n in nodes}
    failed: set[str] = set()  # nodes whose tool raised (or was unknown)
    skipped: set[str] = set()  # nodes skipped due to a failed transitive upstream

    try:
        ordered = topological_sort(nodes, edges)
    except ValueError as e:
        _log(str(e), "error")
        raise

    # Build edge map: dst_node -> list[(src_node, src_port, dst_port)]
    edge_map: dict[str, list[tuple]] = defaultdict(list)
    for e in edges:
        edge_map[e.dst_node].append((e.src_node, e.src_port, e.dst_port))

    for node in ordered:
        if node.disabled:
            _log(f"[{node.kind}] skipped (disabled)")
            node.result = None
            node.exec_ms = None
            node.status = "disabled"
            continue

        # Skip if any direct upstream failed or was itself skipped. Because we
        # walk in topological order, this propagates transitively: the child of
        # a skipped node is skipped too.
        blocker = next(
            (src for src, _sp, _dp in edge_map.get(node.id, []) if src in failed or src in skipped),
            None,
        )
        if blocker is not None:
            up = by_id.get(blocker)
            up_desc = f"{up.kind}/{blocker}" if up else blocker
            _log(f"[{node.kind}] skipped (upstream error in {up_desc})", "warning")
            node.result = None
            node.exec_ms = None
            node.status = "skipped"
            skipped.add(node.id)
            continue

        tool = get_tool(node.kind)
        if tool is None:
            _log(f"Unknown tool type: {node.kind}", "error")
            node.result = None
            node.exec_ms = None
            node.status = "failed"
            failed.add(node.id)
            continue

        # Gather inputs
        inputs: dict[str, pd.DataFrame] = {}
        for src_id, src_port, dst_port in edge_map.get(node.id, []):
            src_result = results.get(src_id, {})
            df = src_result.get(src_port)
            if df is not None:
                inputs[dst_port] = df

        start = time.perf_counter()
        try:
            out = tool.execute(node.params, inputs, _log)
        except Exception as e:
            err = FlowExecutionError(node.id, node.kind, str(e))
            _log(str(err), "error")
            node.result = None
            node.exec_ms = None
            node.status = "failed"
            failed.add(node.id)
            continue
        node.exec_ms = (time.perf_counter() - start) * 1000.0
        node.status = "ok"

        # Normalise output
        if isinstance(out, pd.DataFrame):
            out = {tool.outs[0]: out} if tool.outs else {}
        node.result = out
        results[node.id] = out

        # Log counts, flagging empty or unusually large outputs.
        for port, df in out.items():
            if isinstance(df, pd.DataFrame):
                shape = f"{len(df)} rows × {len(df.columns)} cols"
                if len(df) == 0:
                    _log(f"[{node.kind}] {port}: 0 rows — check configuration", "warning")
                elif len(df) >= WARN_LARGE_ROWS:
                    _log(f"[{node.kind}] {port}: {shape} — large output may be slow", "warning")
                else:
                    _log(f"[{node.kind}] {port}: {shape}")

    return results
