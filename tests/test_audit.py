"""Tests for the Audit tool nodes (execute + to_code round-trip)."""

import pandas as pd
import pytest

from pydataflow.nodes import get_tool


def _exe(kind, params, df):
    tool = get_tool(kind)
    assert tool is not None, kind
    return tool.execute(params, {"data": df}, lambda m, level="info": None)["data"]


def _roundtrip(kind, params, df):
    """Run to_code and exec it, returning the generated DataFrame."""
    lines = get_tool(kind).to_code(params, ["src"], "out")
    ns = {"pd": pd, "src": df.copy()}
    exec("\n".join(lines), ns)  # noqa: S102 - exercising generated export code
    return ns["out"]


@pytest.fixture
def audit_df():
    return pd.DataFrame(
        {
            "inv": [1, 2, 3, 5, 6, 8],
            "amount": [123.0, 234.0, 1500.0, 980.0, 4500.0, 60.0],
            "dt": [
                "2026-01-01",
                "2026-03-15",
                "2026-05-01",
                "2025-12-01",
                "2026-06-20",
                "2025-09-01",
            ],
        }
    )


def test_benford_shape_and_columns(audit_df):
    out = _exe("benford", {"column": "amount", "digits": "first"}, audit_df)
    assert list(out.columns) == [
        "digit",
        "count",
        "observed_pct",
        "expected_pct",
        "deviation_pct",
    ]
    assert len(out) == 9
    assert out["count"].sum() == 6


def test_benford_first_two_has_90_rows(audit_df):
    out = _exe("benford", {"column": "amount", "digits": "first_two"}, audit_df)
    assert len(out) == 90


def test_sequence_gaps_finds_missing(audit_df):
    out = _exe("sequence_gaps", {"column": "inv"}, audit_df)
    assert out["missing_inv"].tolist() == [4, 7]


def test_sample_random_is_reproducible(audit_df):
    a = _exe("sample", {"method": "random", "n": "3", "seed": "5"}, audit_df)
    b = _exe("sample", {"method": "random", "n": "3", "seed": "5"}, audit_df)
    assert a.equals(b)
    assert len(a) == 3


def test_sample_systematic_count(audit_df):
    out = _exe("sample", {"method": "systematic", "n": "3"}, audit_df)
    assert len(out) == 3


def test_sample_mus_selects_high_value(audit_df):
    out = _exe(
        "sample",
        {"method": "monetary_unit", "n": "3", "value_col": "amount", "seed": "7"},
        audit_df,
    )
    # The 4500 item dominates the value base and must be selected.
    assert 4500.0 in out["amount"].tolist()


def test_stratify_bands_and_sum(audit_df):
    out = _exe("stratify", {"column": "amount", "bands": "4", "sum_col": "amount"}, audit_df)
    assert "count" in out.columns
    assert "sum_amount" in out.columns
    assert out["count"].sum() == 6


def test_outliers_zscore_flags_extreme(audit_df):
    out = _exe("outliers", {"column": "amount", "method": "zscore", "threshold": "1.5"}, audit_df)
    assert "zscore" in out.columns
    assert (out["amount"] == 4500.0).any()


def test_outliers_iqr_side_label(audit_df):
    out = _exe("outliers", {"column": "amount", "method": "iqr", "threshold": "1.5"}, audit_df)
    assert "outlier_side" in out.columns


def test_aging_buckets(audit_df):
    out = _exe(
        "aging",
        {"date_col": "dt", "as_of": "2026-06-25", "buckets": "30,60,90,120", "amount_col": "amount"},
        audit_df,
    )
    assert list(out.columns) == ["bucket", "count", "sum_amount"]
    assert out["count"].sum() == 6


@pytest.mark.parametrize(
    "kind,params",
    [
        ("benford", {"column": "amount", "digits": "first"}),
        ("sample", {"method": "random", "n": "3", "seed": "1"}),
        ("sample", {"method": "systematic", "n": "3"}),
        ("sample", {"method": "monetary_unit", "n": "3", "value_col": "amount", "seed": "7"}),
        ("sequence_gaps", {"column": "inv"}),
        ("stratify", {"column": "amount", "bands": "4", "sum_col": "amount"}),
        ("outliers", {"column": "amount", "method": "zscore", "threshold": "1.5"}),
        ("outliers", {"column": "amount", "method": "iqr", "threshold": "1.5"}),
        ("aging", {"date_col": "dt", "as_of": "2026-06-25", "amount_col": "amount"}),
    ],
)
def test_to_code_matches_execute(kind, params, audit_df):
    live = _exe(kind, params, audit_df)
    gen = _roundtrip(kind, params, audit_df)
    assert list(live.columns) == list(gen.columns)
    assert live.shape == gen.shape
