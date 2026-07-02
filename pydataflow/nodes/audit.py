"""Audit / forensic analytics tool nodes.

These cover the substantive-testing staples auditors expect from tools like
ACL and IDEA but that plain data-prep tools lack:

    Benford      -- leading-digit distribution test (anomaly / fraud signal)
    Sample       -- defensible random / systematic / monetary-unit sampling
    SequenceGaps -- completeness test: missing values in a sequential key
    Stratify     -- band a numeric column into ranges with counts and totals
    Outliers     -- isolate exceptions by z-score or IQR fence
    Aging        -- bucket dated items by age from a reference date

Every tool follows the standard BaseTool contract and emits standalone
pandas in to_code() so the exported script reproduces the test exactly.
"""

from __future__ import annotations

import math
import random

import pandas as pd

from pydataflow.nodes.base import BaseTool
from pydataflow.nodes.config_widgets import ConfigWidgets


def _to_int(value: object, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _to_float(value: object, default: float) -> float:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


class Benford(ConfigWidgets, BaseTool):
    node_type = "benford"
    display_name = "Benford's Law"
    color = "#1f9c8f"
    ins = ["data"]
    outs = ["data"]

    def build_config(self, parent, params, on_change, columns=None):
        self.add_column_dropdown(parent, "Numeric column", "column", params, on_change, 0, columns or [])
        self.add_combobox(
            parent, "Digits", "digits", ["first", "first_two"], params, on_change, 1
        )

    def execute(self, params, inputs, log):
        df = inputs.get("data")
        if df is None:
            raise ValueError("No input")
        col = params.get("column")
        if not col or col not in df.columns:
            raise ValueError("Select a numeric column for Benford analysis")
        mode = params.get("digits", "first")
        s = pd.to_numeric(df[col], errors="coerce").abs()
        s = s[s > 0].dropna()
        if s.empty:
            raise ValueError("No positive numeric values to analyse")
        sci = s.map("{:.15e}".format)
        if mode == "first_two":
            lead = (sci.str[0] + sci.str[2]).astype(int)
            domain = range(10, 100)
        else:
            lead = sci.str[0].astype(int)
            domain = range(1, 10)
        counts = lead.value_counts()
        total = int(counts.sum())
        rows = []
        for d in domain:
            obs = int(counts.get(d, 0))
            obs_pct = 100.0 * obs / total
            exp_pct = 100.0 * math.log10(1 + 1.0 / d)
            rows.append(
                {
                    "digit": d,
                    "count": obs,
                    "observed_pct": round(obs_pct, 3),
                    "expected_pct": round(exp_pct, 3),
                    "deviation_pct": round(obs_pct - exp_pct, 3),
                }
            )
        log(f"Benford: {total} values analysed ({mode})")
        return {"data": pd.DataFrame(rows)}

    def to_code(self, params, input_vars, output_var, connected_outs=None):
        iv = input_vars[0] if input_vars else "df"
        col = params.get("column", "")
        mode = params.get("digits", "first")
        lead = (
            "(_sci.str[0] + _sci.str[2]).astype(int)"
            if mode == "first_two"
            else "_sci.str[0].astype(int)"
        )
        domain = "range(10, 100)" if mode == "first_two" else "range(1, 10)"
        return [
            "import math",
            f"_s = pd.to_numeric({iv}[{col!r}], errors='coerce').abs()",
            "_s = _s[_s > 0].dropna()",
            "_sci = _s.map('{:.15e}'.format)",
            f"_lead = {lead}",
            "_counts = _lead.value_counts()",
            "_total = int(_counts.sum())",
            f"{output_var} = pd.DataFrame([",
            "    {",
            "        'digit': _d,",
            "        'count': int(_counts.get(_d, 0)),",
            "        'observed_pct': round(100.0 * int(_counts.get(_d, 0)) / _total, 3),",
            "        'expected_pct': round(100.0 * math.log10(1 + 1.0 / _d), 3),",
            "        'deviation_pct': round(",
            "            100.0 * int(_counts.get(_d, 0)) / _total"
            " - 100.0 * math.log10(1 + 1.0 / _d), 3),",
            "    }",
            f"    for _d in {domain}",
            "])",
        ]

    def subtitle(self, params):
        col = params.get("column", "")
        return f"{col} ({params.get('digits', 'first')})" if col else "not configured"


class Sample(ConfigWidgets, BaseTool):
    node_type = "sample"
    display_name = "Sample"
    color = "#1f9c8f"
    ins = ["data"]
    outs = ["data"]

    def build_config(self, parent, params, on_change, columns=None):
        self.add_combobox(
            parent, "Method", "method",
            ["random", "systematic", "monetary_unit"], params, on_change, 0,
        )
        self.add_entry(parent, "Sample size (n)", "n", params, on_change, 1)
        self.add_entry(parent, "Fraction (0-1)", "fraction", params, on_change, 2)
        self.add_entry(parent, "Seed", "seed", params, on_change, 3)
        self.add_column_dropdown(
            parent, "Value col (MUS)", "value_col", params, on_change, 4, columns or []
        )
        params.setdefault("seed", "42")

    def execute(self, params, inputs, log):
        df = inputs.get("data")
        if df is None:
            raise ValueError("No input")
        method = params.get("method", "random")
        seed = _to_int(params.get("seed"), 42)
        n = _to_int(params.get("n"), 0)
        frac = _to_float(params.get("fraction"), 0.0)

        if method == "systematic":
            if n <= 0:
                raise ValueError("Systematic sampling needs a sample size (n)")
            step = max(1, len(df) // n)
            result = df.iloc[::step].head(n)
        elif method == "monetary_unit":
            vcol = params.get("value_col")
            if not vcol or vcol not in df.columns:
                raise ValueError("Monetary-unit sampling needs a value column")
            if n <= 0:
                raise ValueError("Monetary-unit sampling needs a sample size (n)")
            vals = pd.to_numeric(df[vcol], errors="coerce").abs().fillna(0)
            total = float(vals.sum())
            if total <= 0:
                raise ValueError("Value column has no positive amounts to sample")
            # Fixed-interval MUS: walk cumulative value, hit one record per interval.
            interval = total / n
            start = random.Random(seed).uniform(0, interval)
            cum = vals.cumsum().tolist()
            positions, idx = [], 0
            for i in range(n):
                target = start + i * interval
                while idx < len(cum) and cum[idx] < target:
                    idx += 1
                if idx < len(cum):
                    positions.append(idx)
            result = df.iloc[sorted(set(positions))]
        else:
            if frac > 0:
                result = df.sample(frac=frac, random_state=seed)
            elif n > 0:
                result = df.sample(n=min(n, len(df)), random_state=seed)
            else:
                raise ValueError("Random sampling needs a sample size (n) or fraction")

        result = result.reset_index(drop=True)
        log(f"Sample: {len(result)} of {len(df)} rows ({method}, seed={seed})")
        return {"data": result}

    def to_code(self, params, input_vars, output_var, connected_outs=None):
        iv = input_vars[0] if input_vars else "df"
        method = params.get("method", "random")
        seed = _to_int(params.get("seed"), 42)
        n = _to_int(params.get("n"), 0)
        frac = _to_float(params.get("fraction"), 0.0)
        if method == "systematic":
            return [
                f"_step = max(1, len({iv}) // {n})",
                f"{output_var} = {iv}.iloc[::_step].head({n}).reset_index(drop=True)",
            ]
        if method == "monetary_unit":
            vcol = params.get("value_col", "")
            return [
                "import random",
                f"_vals = pd.to_numeric({iv}[{vcol!r}], errors='coerce').abs().fillna(0)",
                "_total = float(_vals.sum())",
                f"_interval = _total / {n}",
                f"_start = random.Random({seed}).uniform(0, _interval)",
                "_cum = _vals.cumsum().tolist()",
                "_positions, _idx = [], 0",
                f"for _i in range({n}):",
                "    _target = _start + _i * _interval",
                "    while _idx < len(_cum) and _cum[_idx] < _target:",
                "        _idx += 1",
                "    if _idx < len(_cum):",
                "        _positions.append(_idx)",
                f"{output_var} = {iv}.iloc[sorted(set(_positions))].reset_index(drop=True)",
            ]
        if frac > 0:
            return [
                f"{output_var} = {iv}.sample(frac={frac}, random_state={seed})"
                ".reset_index(drop=True)"
            ]
        return [
            f"{output_var} = {iv}.sample(n={n}, random_state={seed}).reset_index(drop=True)"
        ]

    def subtitle(self, params):
        method = params.get("method", "random")
        n = params.get("n", "")
        return f"{method}, n={n}" if n else method


class SequenceGaps(ConfigWidgets, BaseTool):
    node_type = "sequence_gaps"
    display_name = "Sequence Gaps"
    color = "#1f9c8f"
    ins = ["data"]
    outs = ["data"]

    def build_config(self, parent, params, on_change, columns=None):
        self.add_column_dropdown(
            parent, "Sequence column", "column", params, on_change, 0, columns or []
        )

    def execute(self, params, inputs, log):
        df = inputs.get("data")
        if df is None:
            raise ValueError("No input")
        col = params.get("column")
        if not col or col not in df.columns:
            raise ValueError("Select the sequential column to check")
        s = pd.to_numeric(df[col], errors="coerce").dropna()
        if s.empty:
            raise ValueError("No numeric values in the sequence column")
        present = set(s.astype("int64").tolist())
        lo, hi = min(present), max(present)
        missing = [v for v in range(lo, hi + 1) if v not in present]
        log(f"Sequence Gaps: {len(missing)} missing in [{lo}, {hi}]")
        return {"data": pd.DataFrame({f"missing_{col}": missing})}

    def to_code(self, params, input_vars, output_var, connected_outs=None):
        iv = input_vars[0] if input_vars else "df"
        col = params.get("column", "")
        key = f"missing_{col}"
        return [
            f"_present = set(pd.to_numeric({iv}[{col!r}], errors='coerce')"
            ".dropna().astype('int64').tolist())",
            "_lo, _hi = min(_present), max(_present)",
            f"{output_var} = pd.DataFrame({{{key!r}: "
            "[v for v in range(_lo, _hi + 1) if v not in _present]})",
        ]

    def subtitle(self, params):
        col = params.get("column", "")
        return f"in {col}" if col else "not configured"


class Stratify(ConfigWidgets, BaseTool):
    node_type = "stratify"
    display_name = "Stratify"
    color = "#1f9c8f"
    ins = ["data"]
    outs = ["data"]

    def build_config(self, parent, params, on_change, columns=None):
        self.add_column_dropdown(
            parent, "Numeric column", "column", params, on_change, 0, columns or []
        )
        self.add_entry(parent, "Bands", "bands", params, on_change, 1)
        self.add_column_dropdown(
            parent, "Sum column (opt)", "sum_col", params, on_change, 2, columns or []
        )
        params.setdefault("bands", "10")

    def execute(self, params, inputs, log):
        df = inputs.get("data")
        if df is None:
            raise ValueError("No input")
        col = params.get("column")
        if not col or col not in df.columns:
            raise ValueError("Select a numeric column to stratify")
        bands = max(1, _to_int(params.get("bands"), 10))
        sum_col = params.get("sum_col")
        tmp = pd.DataFrame()
        tmp["band"] = pd.cut(pd.to_numeric(df[col], errors="coerce"), bins=bands).astype(str)
        named = {"count": ("band", "count")}
        if sum_col and sum_col in df.columns:
            tmp["_val"] = pd.to_numeric(df[sum_col], errors="coerce")
            named[f"sum_{sum_col}"] = ("_val", "sum")
        result = tmp.groupby("band", observed=False).agg(**named).reset_index()
        result = result[result["band"] != "nan"]
        log(f"Stratify: {len(result)} bands of {col}")
        return {"data": result.reset_index(drop=True)}

    def to_code(self, params, input_vars, output_var, connected_outs=None):
        iv = input_vars[0] if input_vars else "df"
        col = params.get("column", "")
        bands = max(1, _to_int(params.get("bands"), 10))
        sum_col = params.get("sum_col")
        lines = [
            "_tmp = pd.DataFrame()",
            f"_tmp['band'] = pd.cut(pd.to_numeric({iv}[{col!r}], errors='coerce'),"
            f" bins={bands}).astype(str)",
        ]
        if sum_col:
            agg = {"count": ("band", "count"), f"sum_{sum_col}": ("_val", "sum")}
            lines += [
                f"_tmp['_val'] = pd.to_numeric({iv}[{sum_col!r}], errors='coerce')",
                f"{output_var} = _tmp.groupby('band', observed=False)"
                f".agg(**{agg!r}).reset_index()",
            ]
        else:
            lines.append(
                f"{output_var} = _tmp.groupby('band', observed=False)"
                ".agg(count=('band', 'count')).reset_index()"
            )
        lines.append(f"{output_var} = {output_var}[{output_var}['band'] != 'nan']"
                     ".reset_index(drop=True)")
        return lines

    def subtitle(self, params):
        col = params.get("column", "")
        return f"{col} ×{params.get('bands', '10')}" if col else "not configured"


class Outliers(ConfigWidgets, BaseTool):
    node_type = "outliers"
    display_name = "Outliers"
    color = "#1f9c8f"
    ins = ["data"]
    outs = ["data"]

    def build_config(self, parent, params, on_change, columns=None):
        self.add_column_dropdown(
            parent, "Numeric column", "column", params, on_change, 0, columns or []
        )
        self.add_combobox(parent, "Method", "method", ["zscore", "iqr"], params, on_change, 1)
        self.add_entry(parent, "Threshold", "threshold", params, on_change, 2)

    def execute(self, params, inputs, log):
        df = inputs.get("data")
        if df is None:
            raise ValueError("No input")
        col = params.get("column")
        if not col or col not in df.columns:
            raise ValueError("Select a numeric column for outlier detection")
        method = params.get("method", "zscore")
        s = pd.to_numeric(df[col], errors="coerce")
        if method == "iqr":
            k = _to_float(params.get("threshold"), 1.5)
            q1, q3 = s.quantile(0.25), s.quantile(0.75)
            iqr = q3 - q1
            lo, hi = q1 - k * iqr, q3 + k * iqr
            mask = (s < lo) | (s > hi)
            result = df[mask].copy()
            result["outlier_side"] = ["low" if v < lo else "high" for v in s[mask]]
        else:
            thr = _to_float(params.get("threshold"), 3.0)
            mean, std = s.mean(), s.std(ddof=0)
            if not std or pd.isna(std):
                mask = pd.Series(False, index=s.index)
            else:
                mask = ((s - mean) / std).abs() >= thr
            result = df[mask].copy()
            if std and not pd.isna(std):
                result["zscore"] = ((s[mask] - mean) / std).round(3)
        log(f"Outliers: {len(result)} flagged in {col} ({method})")
        return {"data": result.reset_index(drop=True)}

    def to_code(self, params, input_vars, output_var, connected_outs=None):
        iv = input_vars[0] if input_vars else "df"
        col = params.get("column", "")
        method = params.get("method", "zscore")
        if method == "iqr":
            k = _to_float(params.get("threshold"), 1.5)
            return [
                f"_s = pd.to_numeric({iv}[{col!r}], errors='coerce')",
                "_q1, _q3 = _s.quantile(0.25), _s.quantile(0.75)",
                "_iqr = _q3 - _q1",
                f"_lo, _hi = _q1 - {k} * _iqr, _q3 + {k} * _iqr",
                "_mask = (_s < _lo) | (_s > _hi)",
                f"{output_var} = {iv}[_mask].copy()",
                f"{output_var}['outlier_side'] = "
                "['low' if v < _lo else 'high' for v in _s[_mask]]",
                f"{output_var} = {output_var}.reset_index(drop=True)",
            ]
        thr = _to_float(params.get("threshold"), 3.0)
        return [
            f"_s = pd.to_numeric({iv}[{col!r}], errors='coerce')",
            "_mean, _std = _s.mean(), _s.std(ddof=0)",
            f"_mask = ((_s - _mean) / _std).abs() >= {thr}",
            f"{output_var} = {iv}[_mask].copy()",
            f"{output_var}['zscore'] = ((_s[_mask] - _mean) / _std).round(3)",
            f"{output_var} = {output_var}.reset_index(drop=True)",
        ]

    def subtitle(self, params):
        col = params.get("column", "")
        return f"{col} ({params.get('method', 'zscore')})" if col else "not configured"


class Aging(ConfigWidgets, BaseTool):
    node_type = "aging"
    display_name = "Aging"
    color = "#1f9c8f"
    ins = ["data"]
    outs = ["data"]

    def build_config(self, parent, params, on_change, columns=None):
        self.add_column_dropdown(
            parent, "Date column", "date_col", params, on_change, 0, columns or []
        )
        self.add_entry(parent, "As of (YYYY-MM-DD)", "as_of", params, on_change, 1)
        self.add_entry(parent, "Buckets (days)", "buckets", params, on_change, 2)
        self.add_column_dropdown(
            parent, "Amount col (opt)", "amount_col", params, on_change, 3, columns or []
        )
        params.setdefault("buckets", "30,60,90,120")

    def _bins_labels(self, params):
        bounds = [_to_int(x, 0) for x in str(params.get("buckets", "30,60,90,120")).split(",")]
        bounds = sorted({b for b in bounds if b > 0})
        if not bounds:
            bounds = [30, 60, 90, 120]
        bins = [-math.inf, *bounds, math.inf]
        labels, lo = [], 0
        for b in bounds:
            labels.append(f"{lo}-{b}")
            lo = b + 1
        labels.append(f"{bounds[-1]}+")
        return bins, labels

    def execute(self, params, inputs, log):
        df = inputs.get("data")
        if df is None:
            raise ValueError("No input")
        date_col = params.get("date_col")
        if not date_col or date_col not in df.columns:
            raise ValueError("Select the date column to age")
        as_of_raw = str(params.get("as_of", "")).strip()
        as_of = pd.Timestamp(as_of_raw) if as_of_raw else pd.Timestamp.today().normalize()
        age = (as_of - pd.to_datetime(df[date_col], errors="coerce")).dt.days
        bins, labels = self._bins_labels(params)
        tmp = pd.DataFrame()
        tmp["bucket"] = pd.cut(age, bins=bins, labels=labels)
        amount_col = params.get("amount_col")
        named = {"count": ("bucket", "count")}
        if amount_col and amount_col in df.columns:
            tmp["_amt"] = pd.to_numeric(df[amount_col], errors="coerce")
            named[f"sum_{amount_col}"] = ("_amt", "sum")
        result = tmp.groupby("bucket", observed=False).agg(**named).reset_index()
        log(f"Aging: {len(result)} buckets as of {as_of.date()}")
        return {"data": result}

    def to_code(self, params, input_vars, output_var, connected_outs=None):
        iv = input_vars[0] if input_vars else "df"
        date_col = params.get("date_col", "")
        as_of_raw = str(params.get("as_of", "")).strip()
        as_of = f"pd.Timestamp({as_of_raw!r})" if as_of_raw else "pd.Timestamp.today().normalize()"
        bins, labels = self._bins_labels(params)
        bins_repr = "[" + ", ".join("float('-inf')" if b == -math.inf else
                                    "float('inf')" if b == math.inf else str(b) for b in bins) + "]"
        amount_col = params.get("amount_col")
        lines = [
            f"_age = ({as_of} - pd.to_datetime({iv}[{date_col!r}], errors='coerce')).dt.days",
            "_tmp = pd.DataFrame()",
            f"_tmp['bucket'] = pd.cut(_age, bins={bins_repr}, labels={labels!r})",
        ]
        if amount_col:
            agg = {"count": ("bucket", "count"), f"sum_{amount_col}": ("_amt", "sum")}
            lines += [
                f"_tmp['_amt'] = pd.to_numeric({iv}[{amount_col!r}], errors='coerce')",
                f"{output_var} = _tmp.groupby('bucket', observed=False)"
                f".agg(**{agg!r}).reset_index()",
            ]
        else:
            lines.append(
                f"{output_var} = _tmp.groupby('bucket', observed=False)"
                ".agg(count=('bucket', 'count')).reset_index()"
            )
        return lines

    def subtitle(self, params):
        col = params.get("date_col", "")
        return f"{col}" if col else "not configured"
