"""Tests for column_inference.py — upstream column propagation."""

from pydataflow.column_inference import infer_columns
from pydataflow.engine import Edge, Node


def test_select_columns_forwards_selection():
    src = Node("import_csv", 0, 0)
    sel = Node("select_columns", 200, 0)
    sel.params["columns"] = ["a", "b"]
    edges = [Edge(src.id, "data", sel.id, "data")]
    # Downstream of select sees only the selected columns.
    dst = Node("sort", 400, 0)
    edges.append(Edge(sel.id, "data", dst.id, "data"))
    assert infer_columns(dst.id, "data", [src, sel, dst], edges) == ["a", "b"]


def test_unwired_port_returns_empty():
    n = Node("sort", 0, 0)
    assert infer_columns(n.id, "data", [n], []) == []


def test_cycle_does_not_recurse_forever():
    """A cycle in the edit-time graph must terminate, not blow the stack."""
    a = Node("filter_rows", 0, 0)
    b = Node("sort", 200, 0)
    edges = [Edge(a.id, "true", b.id, "data"), Edge(b.id, "data", a.id, "data")]
    # Should return without raising RecursionError.
    assert infer_columns(a.id, "data", [a, b], edges) == []
