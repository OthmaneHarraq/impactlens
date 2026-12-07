"""Load prompt templates from /prompts, fill them in, and log every constructed prompt.

Templates use {{placeholder}} markers (double braces) so that code examples
containing normal { } braces don't break the substitution.

Files:
  system_prompt.md          role, injected profile, rules, output format, few-shot examples
  few_shot_examples.md      one good analysis + one correct refusal
  plan_prompt.md            "understand the question" step: returns a JSON plan
  user_prompt_template.md   analysis step: request + dataset summary + guidance + previous turns
  write_prompt.md           final step: turn verified results into the report
"""
import json
import re
from datetime import datetime

from backend.config import PROMPT_LOG_DIR, PROMPTS_DIR

MAX_PREVIOUS_TURNS = 3


def load_template(filename: str) -> str:
    return (PROMPTS_DIR / filename).read_text(encoding="utf-8")


def render(template: str, **values) -> str:
    def replace(match):
        key = match.group(1)
        if key not in values:
            raise KeyError(f"Missing value for prompt placeholder {{{{{key}}}}}")
        return str(values[key])

    return re.sub(r"\{\{(\w+)\}\}", replace, template)


# --- Building blocks ------------------------------------------------------------
def format_profile_block(profile: dict) -> str:
    """The organization profile as a structured block for the system prompt."""

    def as_list(items):
        return "\n".join(f"  - {item}" for item in items) if items else "  - (none listed)"

    return "\n".join([
        "<organization_profile>",
        f"Name: {profile.get('name') or '(not set)'}",
        f"Mission: {profile.get('mission') or '(not set)'}",
        "Programs:",
        as_list(profile.get("programs")),
        "Key metrics tracked:",
        as_list(profile.get("metrics")),
        f"Report audience: {profile.get('audience') or '(not set)'}",
        f"Preferred tone: {profile.get('tone') or 'plain'}",
        f"Preferred length: {profile.get('length') or 'medium'}",
        "</organization_profile>",
    ])


def profile_summary(profile: dict) -> str:
    return (f"{profile.get('name')}: {profile.get('mission')} | audience: {profile.get('audience')} | "
            f"tone: {profile.get('tone')} | length: {profile.get('length')}")


def format_guidance(chunks: list[dict]) -> str:
    if not chunks:
        return "(no guidance retrieved)"
    return "\n\n".join(f"[{i}] Source: {c['source']} ({c['title']})\n{c['text']}" for i, c in enumerate(chunks, 1))


def format_previous_turns(versions: list[dict]) -> str:
    """Earlier versions in this session: request, the code that ran, its output, and the report."""
    if not versions:
        return "(none: this is the first request in the session)"
    blocks = []
    latest = versions[-1]["number"]
    for v in versions[-MAX_PREVIOUS_TURNS:]:
        result = v["result"]
        label = " (LATEST: the next answer refines this version and keeps its filters)" if v["number"] == latest else ""
        runs = [r for r in result.get("code_runs", []) if r.get("ok")][-4:]
        code = "\n\n".join(
            f"```python\n{r['code']}\n```\nOutput:\n<data>\n{(r.get('output') or '')[:1200]}\n</data>" for r in runs
        ) or "(no successful code)"
        blocks.append(
            f"### v{v['number']}{label}\nRequest: {v['question']}\n\nCode that ran:\n{code}\n\n"
            f"Report shown to the user:\n{result.get('report', '')[:3500]}"
        )
    return "\n\n".join(blocks)


def format_results(code_runs: list[dict]) -> str:
    ok_runs = [r for r in code_runs if r.get("ok") and (r.get("output") or "").strip()]
    if not ok_runs:
        return "(no successful code output)"
    return "\n\n".join(f"--- result {i} ---\n{r['output']}" for i, r in enumerate(ok_runs, 1))


# --- Full prompts -----------------------------------------------------------------
def build_system_prompt(profile: dict) -> str:
    return render(load_template("system_prompt.md"),
                  profile_block=format_profile_block(profile),
                  few_shot_examples=load_template("few_shot_examples.md"))


def build_plan_prompt(question: str, profile: dict, versions: list[dict]) -> str:
    return render(load_template("plan_prompt.md"), question=question,
                  profile_summary=profile_summary(profile),
                  previous_turns=format_previous_turns(versions))


def build_user_prompt(question: str, request_type: str, plan: list[str], dataset_summary: str,
                      guidance: list[dict], versions: list[dict]) -> str:
    return render(load_template("user_prompt_template.md"), question=question, request_type=request_type,
                  plan="\n".join(f"{i}. {step}" for i, step in enumerate(plan, 1)) or "(no plan)",
                  dataset_summary=dataset_summary, guidance=format_guidance(guidance),
                  previous_turns=format_previous_turns(versions))


def build_write_prompt(question: str, request_type: str, code_runs: list[dict], charts: list[dict],
                       guidance: list[dict], analyst_notes: str, versions: list[dict],
                       insufficient: bool) -> str:
    chart_lines = "\n".join(f"![{c['title']}]({c['url']})" for c in charts) or "(no charts were created)"
    previous = versions[-1]["result"].get("report", "") if versions else "(none: first version)"
    previous_words = word_count(previous) if versions else 0
    insufficient_note = (
        "The analysis found the data cannot fully answer this request. Say so clearly, explain what data "
        "would be needed, and offer what the data can show instead."
        if insufficient else
        "If a part of the request cannot be answered from the results, say so instead of guessing."
    )
    return render(load_template("write_prompt.md"), question=question, request_type=request_type,
                  results=format_results(code_runs), charts=chart_lines, guidance=format_guidance(guidance),
                  analyst_notes=analyst_notes or "(none)", previous_report=previous,
                  insufficient_note=insufficient_note,
                  previous_words=previous_words or "n/a (this is the first version)",
                  target_words=round(previous_words / 2) if previous_words else "n/a")


def word_count(markdown: str) -> int:
    """Words in a report, ignoring image lines (embedded charts)."""
    return sum(len(line.split()) for line in markdown.splitlines() if not line.lstrip().startswith("!["))


# --- Logging ---------------------------------------------------------------------------
def log_run(run_id: str, stages: list[dict], extra: dict | None = None) -> str:
    """Save every fully constructed prompt of one run (system + user, per stage) as JSON."""
    PROMPT_LOG_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = PROMPT_LOG_DIR / f"{timestamp}_{run_id}.json"
    payload = {"run_id": run_id, "timestamp": datetime.now().isoformat(timespec="seconds"),
               **(extra or {}), "stages": stages}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path.name
