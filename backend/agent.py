"""The ImpactLens agent, built with LangGraph.

    understand -> inspect -> retrieve -> analyze <-> tools
                                            |
                                          verify --(problems, max 3 retries)--> analyze
                                            |
                                          write -> END

- understand: LLM makes a short plan (answer vs report, guidance query, steps).
- inspect:    profile_dataset (columns, types, missing values, date ranges).
- retrieve:   search_guidance over the RAG index (top 3 chunks).
- analyze:    LLM with tools bound; it decides when to call run_python, make_chart,
              search_guidance or profile_dataset. Loops through `tools` until it stops calling tools.
- verify:     rule-based checks (code errors, empty output, NaN/inf, impossible %,
              missing chart for a report). Problems are sent back to the LLM, at most 3 times.
- write:      LLM writes the final Markdown from verified results only; then charts are
              guaranteed to be embedded and every number is checked against tool outputs.

Every LLM call goes through llm.invoke, which enforces the per-request call budget,
the minimum delay between calls, and retries on rate limits.
"""
import json
import re
import time
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from backend import config, llm, numeric_check, prompts
from backend.tools import ToolContext, make_tools, profile_dataset_impl, search_guidance_impl

MAX_VERIFY_RETRIES = 3


class AgentState(TypedDict, total=False):
    question: str
    request_type: str             # "answer" or "report"
    plan: list[str]
    guidance_query: str
    dataset_summary: str
    messages: Annotated[list, add_messages]   # the analysis conversation (with tool calls)
    out_of_budget: bool
    retries: int
    verify_issues: list[str]
    verified: bool
    analyst_notes: str
    insufficient: bool
    report: str


class ImpactAgent:
    """One agent run for one user request. Holds what the graph nodes share besides the state."""

    def __init__(self, session: dict, profile: dict, versions: list[dict], job):
        self.profile = profile
        self.versions = versions            # earlier versions in this session (for follow-ups)
        self.job = job
        self.ctx = ToolContext(session_id=session["id"], on_status=job.status)
        self.budget = llm.LLMCallBudget()
        self.tools = make_tools(self.ctx)
        self.tools_by_name = {t.name: t for t in self.tools}
        self.system_prompt = prompts.build_system_prompt(profile)
        self.prompt_stages: list[dict] = []   # every constructed prompt, saved to docs/prompt_logs

    # --- helpers ------------------------------------------------------------------
    def _log_prompt(self, stage: str, user_prompt: str) -> None:
        self.prompt_stages.append({"stage": stage, "system": self.system_prompt, "user": user_prompt})

    def _trace_step(self, name: str, args: dict, result: str, ok: bool, started: float, step: str) -> None:
        self.ctx.record(name, args, result, ok, started, step, is_number_source=False)

    # --- nodes --------------------------------------------------------------------
    def understand(self, state: AgentState) -> dict:
        self.job.status("Understanding the question...")
        started = time.time()
        user_prompt = prompts.build_plan_prompt(state["question"], self.profile, self.versions)
        self._log_prompt("understand", user_prompt)
        reply = llm.invoke([SystemMessage(content=self.system_prompt), HumanMessage(content=user_prompt)],
                           self.budget, self.job.status)
        plan = parse_plan(llm.text_of(reply), state["question"], bool(self.versions))
        self._trace_step("plan (LLM)", {}, json.dumps(plan, indent=1), True, started, "understand")
        return plan

    def inspect(self, state: AgentState) -> dict:
        self.job.status("Inspecting the dataset...")
        return {"dataset_summary": profile_dataset_impl(self.ctx, step="inspect")}

    def retrieve(self, state: AgentState) -> dict:
        self.job.status("Retrieving reporting guidance...")
        search_guidance_impl(self.ctx, state["guidance_query"], step="retrieve")
        return {}

    def analyze(self, state: AgentState) -> dict:
        new_messages = []
        if not state.get("messages"):
            user_prompt = prompts.build_user_prompt(
                state["question"], state["request_type"], state["plan"], state["dataset_summary"],
                list(self.ctx.guidance), self.versions)
            self._log_prompt("analyze", user_prompt)
            new_messages = [SystemMessage(content=self.system_prompt), HumanMessage(content=user_prompt)]

        if self.budget.remaining <= 1:  # always keep one call for writing the report
            return {"messages": new_messages, "out_of_budget": True}

        self.job.status("Analyzing: deciding the next step...")
        reply = llm.invoke(list(state.get("messages", [])) + new_messages, self.budget, self.job.status,
                           tools=self.tools)
        return {"messages": new_messages + [reply]}

    def run_tools(self, state: AgentState) -> dict:
        results = []
        for call in state["messages"][-1].tool_calls:
            tool = self.tools_by_name.get(call["name"])
            try:
                output = tool.invoke(call["args"]) if tool else f"Unknown tool: {call['name']}"
            except Exception as err:  # noqa: BLE001 - a broken tool call is reported back to the LLM
                output = f"Tool error: {err}"
            results.append(ToolMessage(content=str(output), tool_call_id=call["id"], name=call["name"]))
        return {"messages": results}

    def verify(self, state: AgentState) -> dict:
        self.job.status("Verifying the results...")
        started = time.time()
        last = state["messages"][-1] if state.get("messages") else None
        notes = llm.text_of(last) if isinstance(last, AIMessage) and not last.tool_calls else ""
        insufficient = notes.strip().upper().startswith("INSUFFICIENT_DATA")
        issues = [] if insufficient else find_issues(self.ctx, state)
        retries = state.get("retries", 0)
        can_retry = (bool(issues) and retries < MAX_VERIFY_RETRIES
                     and self.budget.remaining > 1 and not state.get("out_of_budget"))

        summary = "OK: results look consistent" if not issues else "Problems: " + "; ".join(issues)
        if issues and not can_retry:
            summary += " (no retries left; continuing to the report)"
        self._trace_step("verify", {"attempt": retries + 1}, summary, not issues, started, "verify")

        update = {"verify_issues": issues, "analyst_notes": notes, "insufficient": insufficient}
        if can_retry:
            feedback = ("Verification found problems with the analysis:\n" + "\n".join(f"- {i}" for i in issues) +
                        "\nFix them using the tools, then reply with a short note of the results.")
            return {**update, "messages": [HumanMessage(content=feedback)], "retries": retries + 1, "verified": False}
        return {**update, "verified": True}

    def write(self, state: AgentState) -> dict:
        self.job.status("Writing the report...")
        started = time.time()
        user_prompt = prompts.build_write_prompt(
            state["question"], state["request_type"], self.ctx.code_runs, self.ctx.charts,
            self.ctx.guidance, state.get("analyst_notes", ""), self.versions, state.get("insufficient", False))
        self._log_prompt("write", user_prompt)
        if self.budget.remaining >= 1:
            reply = llm.invoke([SystemMessage(content=self.system_prompt), HumanMessage(content=user_prompt)],
                               self.budget, self.job.status)
            report = llm.text_of(reply)
        else:  # should not happen (analyze keeps one call in reserve), but never crash
            report = "The analysis used its full LLM budget before the report could be written.\n\n" + \
                     prompts.format_results(self.ctx.code_runs)
        report = finalize_report(report, self.ctx.charts)
        self._trace_step("write report (LLM)", {"request_type": state["request_type"]},
                         report[:300], True, started, "write")
        return {"report": report}

    # --- graph --------------------------------------------------------------------------
    def build_graph(self):
        graph = StateGraph(AgentState)
        graph.add_node("understand", self.understand)
        graph.add_node("inspect", self.inspect)
        graph.add_node("retrieve", self.retrieve)
        graph.add_node("analyze", self.analyze)
        graph.add_node("tools", self.run_tools)
        graph.add_node("verify", self.verify)
        graph.add_node("write", self.write)

        graph.add_edge(START, "understand")
        graph.add_edge("understand", "inspect")
        graph.add_edge("inspect", "retrieve")
        graph.add_edge("retrieve", "analyze")
        graph.add_conditional_edges("analyze", route_after_analyze, {"tools": "tools", "verify": "verify"})
        graph.add_edge("tools", "analyze")
        graph.add_conditional_edges("verify", lambda s: "write" if s.get("verified") else "analyze",
                                    {"write": "write", "analyze": "analyze"})
        graph.add_edge("write", END)
        return graph.compile()

    def run(self, question: str) -> dict:
        started = time.time()
        prompt_log = None
        try:
            final = self.build_graph().invoke({"question": question}, config={"recursion_limit": 80})
        finally:
            prompt_log = prompts.log_run(self.job.id, self.prompt_stages,
                                         {"configured_model": config.GEMINI_MODEL,
                                          "models_used": sorted(self.budget.models_used),
                                          "question": question, "llm_calls": self.budget.used})
        # Numbers the report may legitimately contain besides tool outputs: the request, the profile,
        # earlier versions, retrieved guidance, and the rules (e.g. the "fewer than 20" small-group threshold).
        sources = ([question, prompts.format_profile_block(self.profile), prompts.load_template("system_prompt.md")]
                   + [g["text"] for g in self.ctx.guidance] + previous_outputs(self.versions))
        return {
            "report": final["report"],
            "request_type": final["request_type"],
            "plan": final["plan"],
            "code_runs": self.ctx.code_runs,
            "charts": self.ctx.charts,
            "guidance": self.ctx.guidance,
            "trace": self.ctx.trace,
            "flagged_numbers": numeric_check.check_report(final["report"], self.ctx.tool_outputs, sources),
            "verify_issues": final.get("verify_issues", []),
            "retries": final.get("retries", 0),
            "llm_calls": self.budget.used,
            "models_used": sorted(self.budget.models_used),
            "seconds": round(time.time() - started, 1),
            "prompt_log": prompt_log,
        }


# --- pure helpers (easy to unit test) -------------------------------------------------
def route_after_analyze(state: AgentState) -> str:
    last = state["messages"][-1]
    if state.get("out_of_budget") or not getattr(last, "tool_calls", None):
        return "verify"
    return "tools"


def parse_plan(text: str, question: str, is_followup: bool) -> dict:
    """Parse the planner's JSON. Falls back to sensible defaults if the JSON is missing or malformed."""
    data = {}
    match = re.search(r"\{.*\}", text, re.S)
    if match:
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            data = {}
    looks_like_report = bool(re.search(r"\breport\b|funder|board|summary", question, re.I)) or is_followup
    request_type = data.get("request_type") if data.get("request_type") in ("answer", "report") else \
        ("report" if looks_like_report else "answer")
    plan = [str(s) for s in data.get("plan", []) if str(s).strip()][:8] if isinstance(data.get("plan"), list) else []
    return {
        "request_type": request_type,
        "guidance_query": str(data.get("guidance_query") or question)[:300],
        "plan": plan or ["Inspect the data", "Compute the numbers needed", "Write the answer"],
    }


SUSPICIOUS_VALUES = re.compile(r"(?<![\w-])(nan|NaN|inf|-inf)(?![\w])")


def find_issues(ctx: ToolContext, state: AgentState) -> list[str]:
    """Rule-based verification of the analysis so far."""
    runs = ctx.code_runs
    issues = []
    python_ok = [r for r in runs if r["tool"] == "run_python" and r["ok"]]
    if not python_ok:
        issues.append("No analysis code has run successfully yet. Use run_python to compute the numbers.")
    if runs and not runs[-1]["ok"]:
        issues.append(f"The last code run failed: {(runs[-1]['error'] or '')[-300:]}")
    if python_ok and not python_ok[-1]["output"].strip():
        issues.append("The last successful code run printed nothing. Use print() for every result.")
    if python_ok:
        last_output = python_ok[-1]["output"]
        if SUSPICIOUS_VALUES.search(last_output):
            issues.append("The latest output contains NaN or inf values. Handle missing values or "
                          "division by zero, or explain why they are expected.")
        too_big = [p for p in re.findall(r"(\d+(?:\.\d+)?)\s*%", last_output) if float(p) > 100]
        if too_big:
            issues.append(f"Percentages above 100% in the output ({', '.join(too_big[:3])}%). Check the calculation.")
    wants_chart = state.get("request_type") == "report" or re.search(r"\bchart|graph|plot\b", state["question"], re.I)
    if wants_chart and not ctx.charts:
        issues.append("This request needs a chart but none was created. Use make_chart.")
    return issues


def finalize_report(report: str, charts: list[dict]) -> str:
    """Remove code fences around the whole answer, strip LaTeX math, and make sure every chart is embedded."""
    report = report.strip()
    fenced = re.match(r"^```(?:markdown|md)?\s*\n(.*)\n```$", report, re.S)
    if fenced:
        report = fenced.group(1).strip()
    # $n=80$ -> n=80 (inline math starting with a letter; currency like "$500" starts with a digit)
    report = re.sub(r"\$([A-Za-z\\][^$\n]{0,40})\$", lambda m: m.group(1).replace("\\", ""), report)
    missing = [c for c in charts if c["url"] not in report]
    if missing:
        images = "\n\n".join(f"![{c['title']}]({c['url']})" for c in missing)
        if re.search(r"^##\s*Charts", report, re.M):
            report = re.sub(r"(^##\s*Charts[^\n]*\n)", lambda m: m.group(1) + "\n" + images + "\n\n", report,
                            count=1, flags=re.M)
        else:
            report += "\n\n## Charts\n\n" + images
    return report


def previous_outputs(versions: list[dict]) -> list[str]:
    """Code outputs from earlier versions: a follow-up may legitimately reuse those numbers."""
    outputs = []
    for v in versions:
        outputs += [r.get("output") or "" for r in v["result"].get("code_runs", [])]
        outputs += [t.get("result_summary", "") for t in v["result"].get("trace", []) if t["tool"] == "profile_dataset"]
    return outputs


def run_agent(session: dict, profile: dict, versions: list[dict], question: str, job) -> dict:
    return ImpactAgent(session, profile, versions, job).run(question)
