"""
Tool registry for PyDataFlow.

Imports all built-in tool classes, instantiates them, and exposes:
  get_tool(kind: str) → BaseTool | None
  all_tools() → list[BaseTool]

To register a new tool: add it to the import list and to _tools below.
"""

from pydataflow.nodes.audit import (
    Aging,
    Benford,
    Outliers,
    Sample,
    SequenceGaps,
    Stratify,
)
from pydataflow.nodes.columns import (
    AddColumns,
    Cleansing,
    EditColumns,
    RecordID,
    RenameColumns,
    SelectColumns,
)
from pydataflow.nodes.documentation import Comment, Container
from pydataflow.nodes.input_output import ExportCSV, ExportExcel, ImportCSV, ImportExcel, ShowTable
from pydataflow.nodes.join import MergeJoin, Union, UniqueDuplicate
from pydataflow.nodes.rows import FilterRows, HeadTail, Sort
from pydataflow.nodes.transform import GroupBy, Pivot, Summarize, Unpivot

_tools: list = [
    ImportCSV(),
    ImportExcel(),
    ShowTable(),
    ExportCSV(),
    ExportExcel(),
    SelectColumns(),
    FilterRows(),
    Sort(),
    HeadTail(),
    RenameColumns(),
    EditColumns(),
    AddColumns(),
    Cleansing(),
    RecordID(),
    MergeJoin(),
    Union(),
    UniqueDuplicate(),
    Summarize(),
    GroupBy(),
    Pivot(),
    Unpivot(),
    Benford(),
    Sample(),
    SequenceGaps(),
    Stratify(),
    Outliers(),
    Aging(),
    Comment(),
    Container(),
]

REGISTRY: dict = {t.node_type: t for t in _tools}


def get_tool(kind: str):
    return REGISTRY.get(kind)


def all_tools() -> list:
    return _tools
