"""Detect columns that hold personal contact information (names, emails, phones, addresses).

Detection uses the column name AND the cell values, so "Contact" full of
email addresses is caught even though its name doesn't say "email".
"""
import re

import pandas as pd

EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")
PHONE_RE = re.compile(r"^\+?1?[\s.-]?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}$")
ADDRESS_RE = re.compile(r"^\d+\s+\w+.*\b(st|street|ave|avenue|rd|road|blvd|ln|lane|dr|drive|ct|way|pl)\b", re.I)

# Words that make a "...name" column NOT personal (e.g. school_name, program_name)
NON_PERSONAL_NAME_WORDS = {
    "school", "program", "organization", "org", "site", "item", "product", "event", "file",
    "course", "class", "agency", "partner", "team", "city", "county", "location", "role", "campaign",
}
PERSON_NAME_WORDS = {"first", "last", "full", "student", "participant", "client", "volunteer",
                     "guardian", "parent", "contact", "donor", "member", "respondent", "child"}


def _tokens(column: str) -> set[str]:
    return set(re.findall(r"[a-z]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", str(column)).lower()))


def _share_matching(series: pd.Series, pattern: re.Pattern) -> float:
    values = series.dropna().astype(str).str.strip().head(200)
    if values.empty:
        return 0.0
    return values.str.match(pattern).mean()


def pii_reason(column: str, series: pd.Series) -> str | None:
    """Return why a column looks personal, or None if it looks safe."""
    tokens = _tokens(column)
    if tokens & {"email", "mail"} or _share_matching(series, EMAIL_RE) > 0.5:
        return "email"
    if tokens & {"phone", "mobile", "cell", "tel", "telephone"} or _share_matching(series, PHONE_RE) > 0.5:
        return "phone"
    if tokens & {"address", "street", "addr"} or _share_matching(series, ADDRESS_RE) > 0.5:
        return "address"
    if tokens & {"ssn"}:
        return "government id"
    if "name" in tokens or "names" in tokens:
        if tokens & NON_PERSONAL_NAME_WORDS and not tokens & PERSON_NAME_WORDS:
            return None
        return "name"
    return None


def find_pii_columns(df: pd.DataFrame) -> dict[str, str]:
    """{column: reason} for every column that looks like personal contact info."""
    found = {}
    for column in df.columns:
        reason = pii_reason(column, df[column])
        if reason:
            found[str(column)] = reason
    return found
