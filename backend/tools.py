"""The tools the LLM can call. Each request gets its own ToolContext, which:
- knows where the session's data file and output folder are, and
- records every call (the agent trace), every code run, every chart and every
  retrieved guidance chunk, so the UI can show exactly what happened.
"""
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pandas as pd
from langchain_core.tools import tool

from backend import datasets, rag, sandbox, sessions


@dataclass
class ToolContext:
    session_id: str
    on_status: Callable[[str], None] = lambda _msg: None
    trace: list[dict] = field(default_factory=list)
    code_runs: list[dict] = field(default_factory=list)
    charts: list[dict] = field(default_factory=list)
    guidance: list[dict] = field(default_factory=list)
    tool_outputs: list[str] = field(default_factory=list)  # raw text, used by the numeric check

    @property
    def data_file(self) -> Path:
        return sessions.data_path(self.session_id)

    @property
    def output_dir(self) -> Path:
        return sessions.files_dir(self.session_id)

    def record(self, tool_name: str, args: dict, result: str, ok: bool, started: float, step: str,
               is_number_source: bool = True):
        """Add one entry to the agent trace. Tool results also count as sources for the numeric check;
        LLM steps (plan, verify, write) are traced but are not sources."""
        self.trace.append({
            "order": len(self.trace) + 1,
            "step": step,
            "tool": tool_name,
            "args": args,
            "ok": ok,
            "result_summary": result[:400] + ("..." if len(result) > 400 else ""),
            "seconds": round(time.time() - started, 1),
        })
        if is_number_source:
            self.tool_outputs.append(result)


def profile_dataset_impl(ctx: ToolContext, step: str = "inspect") -> str:
    started = time.time()
    if not ctx.data_file.exists():
        result = "No dataset has been uploaded for this session."
        ctx.record("profile_dataset", {}, result, False, started, step)
        return result
    df = pd.read_csv(ctx.data_file)
    result = "<data>\n" + datasets.profile(df) + "\n</data>"
    ctx.record("profile_dataset", {}, result, True, started, step)
    return result


def run_python_impl(ctx: ToolContext, code: str, step: str = "analyze") -> str:
    started = time.time()
    ctx.on_status("Running analysis code in the sandbox...")
    run = sandbox.run_code(code, ctx.data_file, ctx.output_dir, save_figures=False)
    # Output may contain cell values (e.g. free-text comments): mark it as untrusted data.
    text = f"<data>\n{run.as_text()}\n</data>"
    if "plt." in code and not run.files:
        text += "\n\nNote: run_python does not save figures. Use make_chart to create a chart."
    ctx.code_runs.append({"tool": "run_python", "code": code, "output": run.stdout,
                          "error": "\n".join(run.blocked) or run.error, "ok": run.ok})
    ctx.record("run_python", {"code": code}, text, run.ok, started, step)
    return text


def make_chart_impl(ctx: ToolContext, code: str, title: str, step: str = "analyze") -> str:
    started = time.time()
    ctx.on_status(f"Drawing chart: {title}...")
    run = sandbox.run_code(code, ctx.data_file, ctx.output_dir, save_figures=True)
    pngs = [f for f in run.files if f.endswith(".png")]
    new_charts = [{"title": title if len(pngs) == 1 else f"{title} ({i})",
                   "url": sessions.file_url(ctx.session_id, f)} for i, f in enumerate(pngs, 1)]
    ctx.charts.extend(new_charts)

    if run.ok and new_charts:
        text = (run.as_text() if run.stdout else "Chart saved.") + "\n\nCHART URLS (embed these in the report):\n" + \
            "\n".join(f"![{c['title']}]({c['url']})" for c in new_charts)
    elif run.ok:
        text = "ERROR: the code ran but created no matplotlib figure. Draw the chart with plt or df.plot."
    else:
        text = run.as_text()
    ok = run.ok and bool(new_charts)
    ctx.code_runs.append({"tool": "make_chart", "code": code, "output": run.stdout,
                          "error": "\n".join(run.blocked) or run.error or ("" if ok else text),
                          "ok": ok, "charts": new_charts})
    ctx.record("make_chart", {"title": title, "code": code}, text, ok, started, step)
    return text


def search_guidance_impl(ctx: ToolContext, query: str, step: str = "analyze") -> str:
    started = time.time()
    ctx.on_status("Searching guidance documents...")
    hits = rag.search(query, k=3)
    for hit in hits:  # keep each chunk once, in the order it was first retrieved
        if not any(g["source"] == hit["source"] and g["text"] == hit["text"] for g in ctx.guidance):
            ctx.guidance.append({**hit, "query": query})
    text = "\n\n".join(f"[{h['source']}] {h['text']}" for h in hits) or "No guidance found."
    ctx.record("search_guidance", {"query": query}, text, bool(hits), started, step)
    return text


def make_tools(ctx: ToolContext) -> list:
    """LangChain tool objects bound to this request's context. Docstrings are what the LLM reads."""

    @tool
    def profile_dataset() -> str:
        """Describe the uploaded dataset: row count, columns, dtypes, missing values per column,
        date ranges and a few example values. Call this before writing analysis code."""
        return profile_dataset_impl(ctx, step="analyze")

    @tool
    def run_python(code: str) -> str:
        """Run Python analysis code on the uploaded dataset and return what it printed.
        A pandas DataFrame `df` is already loaded from data.csv; pd, np and plt are imported.
        Allowed imports: pandas, numpy, matplotlib, math, statistics, datetime, collections.
        Each call runs in a fresh process: variables from earlier calls do not exist.
        Always print() every number you will mention. Every number in the final answer must come from here."""
        return run_python_impl(ctx, code)

    @tool
    def make_chart(code: str, title: str) -> str:
        """Create ONE chart with matplotlib (plt or df.plot) and save it as a PNG.
        `df`, pd, np and plt are ready (fresh process: repeat any cleaning you need). Set a clear title and
        axis labels; use horizontal bars (barh) when category labels are long; do not call plt.show() or savefig.
        Returns the markdown image link to embed in the report."""
        return make_chart_impl(ctx, code, title)

    @tool
    def search_guidance(query: str) -> str:
        """Search the nonprofit reporting guidance documents (outputs vs outcomes, small samples,
        pre/post comparisons, privacy, chart choice, writing for funders or boards, limitations).
        Returns the 3 most relevant passages with their source file."""
        return search_guidance_impl(ctx, query)

    return [profile_dataset, run_python, make_chart, search_guidance]
