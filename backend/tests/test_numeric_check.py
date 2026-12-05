from backend.numeric_check import check_report

OUTPUT = """
students: 300
both scores: 284
mean pre 61.2847
mean post 66.3803
share improved: 0.718
households 1,504
"""


def test_exact_and_rounded_numbers_pass():
    report = "We served 300 students; 284 had both scores. Scores rose from 61.28 to 66.4 (about 66)."
    assert check_report(report, [OUTPUT]) == []


def test_percentages_from_proportions_pass():
    assert check_report("71.8% of students improved (72% overall).", [OUTPUT]) == []


def test_thousands_separators():
    assert check_report("We logged 1,504 households.", [OUTPUT]) == []


def test_unsupported_numbers_are_flagged():
    flagged = check_report("We served 310 students and 45% improved, a 4.9 point gain.", [OUTPUT])
    assert flagged == ["310", "45%", "4.9"]


def test_small_counts_years_dates_and_images_are_ignored():
    report = ("Across 4 schools in 2025 (since 2025-09-16), see v2. "
              "![chart](/api/sessions/a1/files/123456_figure_1.png)\n1. First step")
    assert check_report(report, [OUTPUT]) == []


def test_extra_sources_count():
    assert check_report("Our goal is 500 students.", [OUTPUT], extra_sources=["goal of 500 students"]) == []
