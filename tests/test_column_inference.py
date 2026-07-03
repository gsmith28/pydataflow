"""Tests for column_inference.py — upstream column propagation."""

import pandas as pd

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


def test_select_empty_falls_through_to_upstream(tmp_path):
    """An unconfigured Select shouldn't hide its upstream columns — it falls
    through to the CSV headers instead of returning nothing."""
    csv = tmp_path / "d.csv"
    csv.write_text("a,b,c\n1,2,3\n")
    src = Node("import_csv", 0, 0)
    src.params["file_path"] = str(csv)
    sel = Node("select_columns", 200, 0)  # no columns configured
    dst = Node("sort", 400, 0)
    edges = [Edge(src.id, "data", sel.id, "data"), Edge(sel.id, "data", dst.id, "data")]
    assert infer_columns(dst.id, "data", [src, sel, dst], edges) == ["a", "b", "c"]


def test_rename_live_result_propagates():
    """Once a rename has run, its (renamed) output columns propagate downstream."""
    src = Node("import_csv", 0, 0)
    ren = Node("rename_columns", 200, 0)
    ren.result = {"data": pd.DataFrame({"first": [1], "last": [2]})}
    dst = Node("sort", 400, 0)
    edges = [Edge(src.id, "data", ren.id, "data"), Edge(ren.id, "data", dst.id, "data")]
    assert infer_columns(dst.id, "data", [src, ren, dst], edges) == ["first", "last"]


def test_join_output_columns_propagate():
    """A join has left/right inputs and a wide 'joined' output; its columns
    reach a downstream node's input port."""
    left = Node("import_csv", 0, 0)
    right = Node("import_csv", 0, 100)
    join = Node("merge_join", 200, 50)
    join.result = {"joined": pd.DataFrame({"id": [1], "name": ["x"], "dept": ["y"]})}
    dst = Node("sort", 400, 50)
    edges = [
        Edge(left.id, "data", join.id, "left"),
        Edge(right.id, "data", join.id, "right"),
        Edge(join.id, "joined", dst.id, "data"),
    ]
    cols = infer_columns(dst.id, "data", [left, right, join, dst], edges)
    assert cols == ["id", "name", "dept"]
