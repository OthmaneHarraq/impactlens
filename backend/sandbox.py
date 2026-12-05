"""Restricted Python execution for LLM-written analysis code.

Two layers of protection (NOT full isolation; see README):
1. Static check: parse the code's AST and reject forbidden imports, calls,
   dunder attribute access, and absolute / parent-directory paths.
2. Runtime: a separate Python process with a 20 s timeout, run in a fresh temp
   directory holding only a copy of data.csv, with API keys removed from its
   environment, matplotlib forced to the Agg backend, and open() limited to
   the temp directory (plus read-only access to the Python install).
"""
import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from backend import config

ALLOWED_MODULES = {"pandas", "numpy", "matplotlib", "math", "statistics", "datetime", "collections"}
BLOCKED_NAMES = {
    "eval", "exec", "compile", "__import__", "globals", "locals", "vars", "input",
    "breakpoint", "exit", "quit", "help", "memoryview", "setattr", "delattr", "getattr",
}
# Module names that must not be reached even as an attribute (e.g. pd.io.common.os)
BLOCKED_ATTRIBUTES = {"os", "sys", "subprocess", "socket", "shutil", "requests", "urllib",
                      "pathlib", "importlib", "builtins", "ctypes", "system", "popen"}
SUSPICIOUS_PATH = re.compile(r"^([A-Za-z]:[\\/]|[\\/]{1,2}\w)|(^|[\\/])\.\.([\\/]|$)|^~")

# Chart defaults: validated categorical palette, thin marks, recessive axes and grid.
PRELUDE = r'''
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import numpy as np
from cycler import cycler as _cycler

plt.rcParams.update({
    "figure.figsize": (8, 4.5), "figure.dpi": 110, "savefig.bbox": "tight",
    "axes.prop_cycle": _cycler(color=["#257de0", "#f47230", "#00b894", "#f2a600",
                                      "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]),
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.edgecolor": "#bbbbbb", "axes.labelcolor": "#666666", "axes.titlecolor": "#191919",
    "axes.titlesize": 13, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.grid": True, "axes.axisbelow": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.8,
    "xtick.color": "#666666", "ytick.color": "#666666", "lines.linewidth": 2,
    "lines.markersize": 7, "legend.frameon": False, "font.size": 10.5,
})
pd.set_option("display.width", 160)
pd.set_option("display.max_columns", 30)
pd.set_option("display.max_rows", 60)

def _install_open_guard():
    import builtins, os, sys
    real_open = builtins.open
    work = os.path.realpath(os.getcwd())
    read_roots = [work] + [os.path.realpath(p) for p in {sys.prefix, sys.base_prefix}]
    try:
        read_roots.append(os.path.realpath(matplotlib.get_configdir()))
        read_roots.append(os.path.realpath(matplotlib.get_cachedir()))
    except Exception:
        pass

    def inside(path, roots):
        return any(path == r or path.startswith(r + os.sep) for r in roots)

    def guarded_open(file, mode="r", *args, **kwargs):
        if isinstance(file, (str, bytes, os.PathLike)):
            path = os.path.realpath(os.path.join(work, os.fsdecode(file)))
            writing = any(c in mode for c in "wax+")
            if not inside(path, [work] if writing else read_roots):
                raise PermissionError(f"Sandbox: access outside the working folder is blocked ({file})")
        return real_open(file, mode, *args, **kwargs)

    builtins.open = guarded_open

_install_open_guard()
del _install_open_guard

import os as _os_check
df = pd.read_csv("data.csv") if _os_check.path.exists("data.csv") else None
del _os_check
# ---- user code below ----
'''

SAVE_FIGURES = r'''
# ---- save every open figure ----
for _i, _num in enumerate(plt.get_fignums(), start=1):
    plt.figure(_num).savefig(f"figure_{_i}.png")
'''


@dataclass
class RunResult:
    ok: bool
    stdout: str = ""
    error: str = ""
    files: list[str] = field(default_factory=list)  # created files, moved to the output dir
    blocked: list[str] = field(default_factory=list)

    def as_text(self) -> str:
        """Compact text the LLM sees as the tool result."""
        parts = []
        if self.blocked:
            parts.append("BLOCKED by sandbox:\n" + "\n".join(f"- {b}" for b in self.blocked))
        if self.stdout:
            parts.append("STDOUT:\n" + self.stdout)
        if self.error:
            parts.append("ERROR:\n" + self.error)
        if self.files:
            parts.append("FILES CREATED: " + ", ".join(Path(f).name for f in self.files))
        if not parts:
            parts.append("(no output - use print() to show results)")
        return "\n\n".join(parts)


def check_code(code: str) -> list[str]:
    """Static safety check. Returns a list of violations (empty means allowed)."""
    try:
        tree = ast.parse(code)
    except SyntaxError as err:
        return [f"Syntax error on line {err.lineno}: {err.msg}"]

    problems = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED_MODULES:
                    problems.append(f"import of '{alias.name}' is not allowed")
        elif isinstance(node, ast.ImportFrom):
            if node.level or (node.module or "").split(".")[0] not in ALLOWED_MODULES:
                problems.append(f"import from '{node.module}' is not allowed")
        elif isinstance(node, ast.Name) and node.id in BLOCKED_NAMES:
            problems.append(f"use of '{node.id}' is not allowed")
        elif isinstance(node, ast.Name) and node.id.startswith("__"):
            problems.append(f"use of '{node.id}' is not allowed")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") or node.attr in BLOCKED_ATTRIBUTES:
                problems.append(f"access to attribute '{node.attr}' is not allowed")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if SUSPICIOUS_PATH.search(node.value.strip()):
                problems.append(f"path '{node.value[:60]}' points outside the working folder")
    return sorted(set(problems))


def _safe_env(workdir: str) -> dict:
    """Copy of the environment without secrets; temp files go into the work dir."""
    secret = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL", re.I)
    env = {k: v for k, v in os.environ.items() if not secret.search(k)}
    env.update(MPLBACKEND="Agg", TEMP=workdir, TMP=workdir, PYTHONIOENCODING="utf-8",
               PYTHONDONTWRITEBYTECODE="1")
    return env


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [output truncated: {len(text) - limit} more characters]"


def run_code(code: str, data_file: Path | None, output_dir: Path, save_figures: bool = True,
             timeout: int | None = None) -> RunResult:
    """Check and run `code` in a fresh temp folder. New files are moved into output_dir."""
    blocked = check_code(code)
    if blocked:
        return RunResult(ok=False, blocked=blocked,
                         error="Code was not run because it failed the sandbox safety check. "
                               "Allowed imports: pandas, numpy, matplotlib, math, statistics, "
                               "datetime, collections. Only read data.csv in the current folder.")

    timeout = timeout or config.SANDBOX_TIMEOUT_SECONDS
    workdir = tempfile.mkdtemp(prefix="impactlens_run_")
    try:
        if data_file and Path(data_file).exists():
            shutil.copy(data_file, Path(workdir) / "data.csv")
        script = PRELUDE + code + "\n" + (SAVE_FIGURES if save_figures else "")
        (Path(workdir) / "_run.py").write_text(script, encoding="utf-8")
        before = set(os.listdir(workdir))

        try:
            proc = subprocess.run(
                [sys.executable, "-I", "_run.py"], cwd=workdir, env=_safe_env(workdir),
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
            )
        except subprocess.TimeoutExpired as err:
            out = err.stdout.decode("utf-8", "replace") if isinstance(err.stdout, bytes) else (err.stdout or "")
            return RunResult(ok=False, stdout=_truncate(out, config.SANDBOX_MAX_OUTPUT_CHARS),
                             error=f"Timed out after {timeout} seconds. Simplify the computation.")

        output_dir.mkdir(parents=True, exist_ok=True)
        moved = []
        for name in sorted(set(os.listdir(workdir)) - before):
            src = Path(workdir) / name
            if src.is_file() and src.suffix.lower() in {".png", ".csv", ".txt", ".json"}:
                dest = output_dir / f"{uuid.uuid4().hex[:6]}_{name}"
                shutil.move(str(src), dest)
                moved.append(str(dest))

        error = _clean_traceback(proc.stderr) if proc.returncode != 0 else ""
        return RunResult(ok=proc.returncode == 0,
                         stdout=_truncate(proc.stdout.strip(), config.SANDBOX_MAX_OUTPUT_CHARS),
                         error=_truncate(error, 2000), files=moved)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


PRELUDE_LINES = PRELUDE.count("\n")


def _clean_traceback(stderr: str) -> str:
    """Keep the useful tail of a traceback, hide the temp path, and give line numbers in the user's code."""
    def relabel(match):
        return f"line {int(match.group(1)) - PRELUDE_LINES} of the analysis code"

    text = re.sub(r'File "[^"]*_run\.py", line (\d+)', relabel, stderr.strip())
    lines = [ln for ln in text.splitlines() if ln.strip() and ("Warning" not in ln or "Error" in ln)]
    if not lines:
        return ""
    # Keep the frames in the analysis code (and the code line below each), drop library frames.
    keep = []
    for i, line in enumerate(lines):
        if "of the analysis code" in line:
            keep.append(line.strip())
            if i + 1 < len(lines) and not lines[i + 1].lstrip().startswith("File "):
                keep.append(lines[i + 1].rstrip())
    error_line = lines[-1].strip()
    return "\n".join(keep + [error_line]) if keep else "\n".join(lines[-6:])

