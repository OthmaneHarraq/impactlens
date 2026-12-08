"""The AI-generated notice is rendered under every report and answer (renders the real React component)."""
import json
import re
import shutil
import subprocess

import pytest

from .conftest import ROOT

FRONTEND = ROOT / "frontend"
NOTICE = ("AI-generated analysis. Check the Code used panel and the limitations before sharing. Not a substitute "
          "for a professional evaluator, especially for claims that the program caused an outcome.")
FLAGGED = "Some numbers could not be verified against code output."


@pytest.fixture(scope="module")
def rendered() -> dict:
    if not shutil.which("node") or not (FRONTEND / "node_modules" / "vite").exists():
        pytest.skip("node and frontend/node_modules are needed to render the component")
    out = subprocess.run(["node", "tests/render_report.mjs"], cwd=FRONTEND, capture_output=True,
                         text=True, encoding="utf-8", timeout=120)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


def notice_text(html: str) -> str:
    match = re.search(r'<p class="ai-notice" data-testid="ai-notice">(.*?)</p>', html, re.S)
    assert match, "ai-notice paragraph missing"
    text = re.sub(r"<[^>]+>", "", match.group(1))
    return " ".join(text.split())


@pytest.mark.parametrize("case", ["report", "answer"])
def test_notice_shown_under_reports_and_answers(rendered, case):
    html = rendered[case]
    assert notice_text(html) == NOTICE
    assert html.index('class="markdown"') < html.index('data-testid="ai-notice"')  # under the content
    assert FLAGGED not in html


def test_notice_adds_unverified_sentence_when_numbers_are_flagged(rendered):
    assert notice_text(rendered["flagged"]) == f"{NOTICE} {FLAGGED}"
