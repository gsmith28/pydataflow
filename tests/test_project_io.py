"""Tests for project_io.py — save/load round-trip and version validation."""

import json

import pytest

from pydataflow.engine import Edge, Node
from pydataflow.project_io import FORMAT_VERSION, deserialize, load_project, save_project, serialize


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


def test_rejects_missing_version(tmp_path):
    path = tmp_path / "no_version.json"
    path.write_text(json.dumps({"nodes": [], "edges": []}))
    with pytest.raises(ValueError, match="missing a format version"):
        load_project(str(path))


def test_rejects_non_integer_version(tmp_path):
    path = tmp_path / "str_version.json"
    path.write_text(json.dumps({"version": "3", "nodes": [], "edges": []}))
    with pytest.raises(ValueError, match="Invalid project format version"):
        load_project(str(path))


def test_rejects_malformed_json(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text("{ this is not valid json ]")
    with pytest.raises(ValueError):  # json.JSONDecodeError is a ValueError
        load_project(str(path))


def test_rejects_unknown_node_kind(tmp_path):
    path = tmp_path / "alien.json"
    payload = {
        "version": FORMAT_VERSION,
        "nodes": [{"id": "n1", "kind": "teleporter", "x": 0, "y": 0, "params": {}}],
        "edges": [],
    }
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="Unknown node kind"):
        load_project(str(path))


def test_accepts_known_node_kinds(tmp_path):
    """A file whose kinds are all in the registry loads cleanly."""
    a = Node("import_csv", 0, 0)
    b = Node("filter_rows", 200, 0)
    path = tmp_path / "ok.json"
    save_project(str(path), [a, b], [Edge(a.id, "data", b.id, "data")])
    nodes, _ = load_project(str(path))
    assert [n.kind for n in nodes] == ["import_csv", "filter_rows"]


def test_serialize_shape():
    a = Node("filter_rows", 10, 20)
    a.params["conditions"] = [{"column": "amt", "operator": ">", "value": "100"}]
    data = serialize([a], [])
    assert data["version"] == FORMAT_VERSION
    assert data["nodes"][0]["kind"] == "filter_rows"
    assert data["nodes"][0]["params"]["conditions"][0]["column"] == "amt"


def test_serialize_deserialize_round_trip():
    a = Node("import_csv", 10, 20)
    a.params["file_path"] = "data.csv"
    a.disabled = True
    a.annotation = "source"
    b = Node("sort", 200, 20)
    edges = [Edge(a.id, "data", b.id, "data")]

    nodes, loaded_edges = deserialize(serialize([a, b], edges))
    assert [n.kind for n in nodes] == ["import_csv", "sort"]
    assert nodes[0].disabled is True
    assert nodes[0].annotation == "source"
    assert loaded_edges[0].dst_node == b.id


def test_deserialize_via_json_is_independent_copy():
    """A snapshot taken through json.dumps must not alias the live params."""
    a = Node("group_by", 0, 0)
    a.params["group_cols"] = ["dept"]
    snap = json.dumps(serialize([a], []))

    # Mutate the live node after snapshotting.
    a.params["group_cols"].append("region")

    restored, _ = deserialize(json.loads(snap))
    assert restored[0].params["group_cols"] == ["dept"]  # snapshot frozen
