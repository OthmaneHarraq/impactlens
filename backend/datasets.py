"""Loading uploaded spreadsheets, previewing them, and profiling them for the LLM.

Every upload is normalised to a CSV called data.csv inside the session folder,
so the sandbox code can always start with `pd.read_csv("data.csv")`.
"""
import io
import math

import pandas as pd

from backend.pii import find_pii_columns

DATA_FILENAME = "data.csv"


class DatasetError(ValueError):
    """The uploaded file couldn't be read as a table."""


def read_upload(filename: str, content: bytes) -> pd.DataFrame:
    name = filename.lower()
    try:
        if name.endswith((".xlsx", ".xls")):
            return pd.read_excel(io.BytesIO(content))
        if name.endswith(".csv") or name.endswith(".txt"):
            try:
                return pd.read_csv(io.BytesIO(content))
            except UnicodeDecodeError:
                return pd.read_csv(io.BytesIO(content), encoding="latin-1")
    except Exception as err:  # noqa: BLE001 - any parse failure becomes a clear message
        raise DatasetError(f"Could not read {filename}: {err}") from err
    raise DatasetError("Please upload a .csv or .xlsx file.")


def strip_pii(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    found = find_pii_columns(df)
    return df.drop(columns=list(found)), found


def _json_safe(value):
    if value is None:
        return None
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if hasattr(value, "item"):  # numpy scalar -> python
        value = value.item()
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    return value


def preview(df: pd.DataFrame, rows: int = 8) -> dict:
    head = df.head(rows).astype(object).where(df.head(rows).notna(), None)
    return {
        "columns": [str(c) for c in df.columns],
        "rows": [[_json_safe(v) for v in row] for row in head.itertuples(index=False)],
        "row_count": int(len(df)),
    }


def _looks_like_dates(series: pd.Series) -> pd.Series | None:
    if pd.api.types.is_datetime64_any_dtype(series):
        return series
    if series.dtype != object:
        return None
    sample = series.dropna().astype(str).head(50)
    if sample.empty or not sample.str.contains(r"\d{1,4}[-/]\d{1,2}[-/]\d{1,4}").mean() > 0.8:
        return None
    parsed = pd.to_datetime(series, errors="coerce")
    return parsed if parsed.notna().mean() > 0.8 else None


def profile(df: pd.DataFrame, max_examples: int = 4) -> str:
    """Plain-text dataset summary for the LLM: shape, dtypes, missing values, ranges, examples.

    Example values from columns that look personal are redacted, so they never reach the LLM.
    """
    pii = find_pii_columns(df)
    lines = [f"Rows: {len(df)}", f"Columns: {len(df.columns)}", ""]
    for column in df.columns:
        s = df[column]
        missing = int(s.isna().sum())
        parts = [f"- {column} | dtype={s.dtype} | missing={missing} ({missing / max(len(df), 1):.0%})",
                 f"unique={s.nunique(dropna=True)}"]
        dates = _looks_like_dates(s)
        if dates is not None:
            parts.append(f"date range={dates.min():%Y-%m-%d} to {dates.max():%Y-%m-%d}")
        elif pd.api.types.is_numeric_dtype(s) and s.notna().any():
            parts.append(f"min={s.min():g} max={s.max():g} mean={s.mean():.4g}")
        if str(column) in pii:
            parts.append(f"examples=[redacted: looks like {pii[str(column)]}]")
        else:
            examples = [str(v)[:60] for v in s.dropna().unique()[:max_examples]]
            parts.append(f"examples={examples}")
        lines.append(" | ".join(parts))
    return "\n".join(lines)
