"""Tests for project_io.py — save/load round-trip and version validation."""

import json

import pytest

from engine import Edge, Node
from project_io import FORMAT_VERSION, load_project, save_project


def test_round_trip(tmp_path):
    a = Node("import_csv", 10, 20)
    a.params["file_path"] = "data.csv"
    b = Node("sort", 200, 20)
    edges = [Edge(a.id, "data", b.id, "data")]
    path = tmp_path / "p.json"
    save_project(str(path), [a, b], edges)

    nodes, loaded_edges = load_project(str(path))
    assert [n.kind for n in nodes] == ["import_csv", "sort"]
    assert nodes[0].params["file_path"] == "data.csv"
    assert len(loaded_edges) == 1
    assert loaded_edges[0].src_node == a.id


def test_rejects_newer_version(tmp_path):
    path = tmp_path / "future.json"
    path.write_text(json.dumps({"version": FORMAT_VERSION + 1, "nodes": [], "edges": []}))
    with pytest.raises(ValueError, match="newer"):
        load_project(str(path))


def test_rejects_non_object(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps([1, 2, 3]))
    with pytest.raises(ValueError, match="valid"):
        load_project(str(path))
