"""Automatic check that numbers in the final report come from tool outputs.

We extract every number from the report and look for a matching number in the
outputs of profile_dataset / run_python / make_chart. A match allows for the
rounding shown in the report (e.g. 61.28 in the output supports "61.3" or "61"),
and for percentages written from proportions (0.718 supports "71.8%").
Numbers that match nothing are returned as "flagged" and shown as a UI warning.
"""
import re

NUMBER = re.compile(r"(?<![\w.])[-+]?\$?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(%?)")


def _parse_numbers(text: str) -> list[tuple[str, float, int, bool]]:
    """[(as written, value, decimals shown, is_percent)]"""
    found = []
    for m in NUMBER.finditer(text):
        whole, frac, pct = m.group(1), m.group(2) or "", m.group(3)
        value = float(whole.replace(",", "") + frac)
        if m.group(0).lstrip("$+").startswith("-"):
            value = -value
        found.append((m.group(0), value, max(len(frac) - 1, 0), bool(pct)))
    return found


def _clean_report(report: str) -> str:
    report = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", report)       # chart images
    report = re.sub(r"\]\([^)]*\)", "] ", report)                # link targets
    report = re.sub(r"\bv\d+\b", " ", report)                    # version labels
    report = re.sub(r"(?m)^\s*\d+[.)]\s", " ", report)           # numbered list markers
    report = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", report)       # ISO dates
    return report


def _is_trivial(value: float, decimals: int, written: str) -> bool:
    """Small whole numbers (counts of schools, grades, months...) and years are not checked."""
    if decimals == 0 and abs(value) <= 12 and "%" not in written:
        return True
    if decimals == 0 and 1900 <= value <= 2100 and "," not in written:
        return True
    return False


def _supported(value: float, decimals: int, is_percent: bool, sources: set[float]) -> bool:
    tolerance = 0.5 * 10 ** (-decimals) + 1e-9   # what rounding to the shown decimals could hide
    tolerance_fraction = tolerance / 100         # 71.8% may come from a printed 0.718
    for s in sources:
        s = abs(s)
        if abs(s - abs(value)) <= tolerance:
            return True
        if is_percent and abs(s - abs(value) / 100) <= tolerance_fraction:
            return True
    return False


def check_report(report: str, tool_outputs: list[str], extra_sources: list[str] = ()) -> list[str]:
    """Return the numbers (as written) in the report that no tool output supports."""
    sources = set()
    for text in list(tool_outputs) + list(extra_sources):
        for _w, value, _d, _p in _parse_numbers(text or ""):
            sources.add(value)

    flagged = []
    for written, value, decimals, is_percent in _parse_numbers(_clean_report(report)):
        if _is_trivial(value, decimals, written):
            continue
        if not _supported(value, decimals, is_percent, sources) and written not in flagged:
            flagged.append(written)
    return flagged
