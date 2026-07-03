"""
Project persistence for PyDataFlow.

save_project(path, nodes, edges) — serialise graph to JSON (format v3).
load_project(path) → (nodes, edges) — deserialise from JSON.

The file format is intentionally simple and human-readable so pipelines
can be reviewed and diffed in version control.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydataflow.engine import Edge, Node

FORMAT_VERSION = 3


def serialize(nodes: list[Node], edges: list[Edge]) -> dict:
    """Build the plain-dict representation of a graph (format v3).

    Shared by ``save_project`` (writes it to disk) and the in-app undo
    history (snapshots it to a JSON string). Params are referenced, not
    copied — callers that need an independent copy should round-trip
    through ``json.dumps``/``deserialize``.
    """
    return {
        "version": FORMAT_VERSION,
        "nodes": [
            {
                "id": n.id,
                "kind": n.kind,
                "x": n.x,
                "y": n.y,
                "params": n.params,
                "disabled": n.disabled,
                "annotation": n.annotation,
            }
            for n in nodes
        ],
        "edges": [
            {
                "id": e.id,
                "src_node": e.src_node,
                "src_port": e.src_port,
                "dst_node": e.dst_node,
                "dst_port": e.dst_port,
            }
            for e in edges
        ],
    }


def deserialize(raw: dict) -> tuple[list[Node], list[Edge]]:
    """Rebuild ``(nodes, edges)`` from a plain dict produced by ``serialize``.

    Assumes ``raw`` is already in a supported format; version checking lives
    in ``load_project`` (which validates untrusted on-disk files).
    """
    nodes = [
        Node(
            kind=n["kind"],
            x=float(n.get("x", 100)),
            y=float(n.get("y", 100)),
            node_id=n["id"],
            params=n.get("params", {}),
            disabled=bool(n.get("disabled", False)),
            annotation=str(n.get("annotation", "")),
        )
        for n in raw.get("nodes", [])
    ]
    edges = [
        Edge(
            src_node=e["src_node"],
            src_port=e["src_port"],
            dst_node=e["dst_node"],
            dst_port=e["dst_port"],
            edge_id=e.get("id"),
        )
        for e in raw.get("edges", [])
    ]
    return nodes, edges


def save_project(path: str, nodes: list[Node], edges: list[Edge]) -> None:
    data = serialize(nodes, edges)
    Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")


def load_project(path: str) -> tuple[list[Node], list[Edge]]:
    """Read and validate a project file, returning ``(nodes, edges)``.

    Files on disk are untrusted, so this checks the envelope before building
    anything: the top level must be an object with a supported integer
    ``version``, and every node ``kind`` must be a tool the registry knows.
    A malformed file raises a clear ``ValueError`` here instead of a confusing
    ``KeyError`` deep inside execution. (``json.loads`` raises
    ``json.JSONDecodeError``, itself a ``ValueError``, on syntactically broken
    input.)
    """
    from pydataflow.nodes import get_tool

    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Not a valid PyDataFlow project file.")

    if "version" not in raw:
        raise ValueError("Project file is missing a format version.")
    version = raw["version"]
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError(f"Invalid project format version: {version!r}.")
    if version > FORMAT_VERSION:
        raise ValueError(
            f"Project format v{version} is newer than this build supports "
            f"(v{FORMAT_VERSION}). Update PyDataFlow to open it."
        )

    for n in raw.get("nodes", []):
        if not isinstance(n, dict) or "kind" not in n:
            raise ValueError("Project file contains a malformed node entry.")
        if get_tool(n["kind"]) is None:
            raise ValueError(f"Unknown node kind in project file: {n['kind']!r}.")

    return deserialize(raw)
