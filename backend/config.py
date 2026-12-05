"""Central configuration: paths and settings read from .env.

Secrets are read from the environment only. Nothing in this module (or anywhere
else) should ever print or log GOOGLE_API_KEY.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

# --- Folders --------------------------------------------------------------
PROMPTS_DIR = ROOT_DIR / "prompts"
RAG_DOCS_DIR = ROOT_DIR / "rag_docs"
DOCS_DIR = ROOT_DIR / "docs"
SAMPLE_DATA_DIR = ROOT_DIR / "sample_data"
# Tests point these at temporary folders through environment variables.
PROMPT_LOG_DIR = Path(os.getenv("IMPACTLENS_PROMPT_LOG_DIR", DOCS_DIR / "prompt_logs"))

# Everything created while the app runs (git-ignored)
RUNTIME_DIR = Path(os.getenv("IMPACTLENS_RUNTIME_DIR", ROOT_DIR / "runtime"))
DB_PATH = RUNTIME_DIR / "impactlens.db"
SESSIONS_DIR = RUNTIME_DIR / "sessions"
CHROMA_DIR = RUNTIME_DIR / "chroma"

for _d in (RUNTIME_DIR, SESSIONS_DIR, PROMPT_LOG_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# --- LLM settings ---------------------------------------------------------
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "").strip()
# Free-tier keys get a small daily request limit per model. When one model's daily limit
# is used up, the agent switches to the next model in this comma-separated list.
GEMINI_FALLBACK_MODELS = [m.strip() for m in os.getenv("GEMINI_FALLBACK_MODELS", "").split(",") if m.strip()]
LLM_MIN_DELAY_SECONDS = float(os.getenv("LLM_MIN_DELAY_SECONDS", "4"))
MAX_LLM_CALLS_PER_REQUEST = int(os.getenv("MAX_LLM_CALLS_PER_REQUEST", "12"))
LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "5"))

# --- Sandbox / data settings ----------------------------------------------
SANDBOX_TIMEOUT_SECONDS = 20
SANDBOX_MAX_OUTPUT_CHARS = 6000
MAX_UPLOAD_MB = 20
# Unsaved sessions older than this are deleted when the backend starts.
STALE_SESSION_HOURS = 6


def config_problems() -> list[str]:
    """Return human-readable problems with the configuration (empty if OK)."""
    problems = []
    if not GOOGLE_API_KEY or GOOGLE_API_KEY == "your-key-here":
        problems.append("GOOGLE_API_KEY is not set in .env")
    if not GEMINI_MODEL:
        problems.append("GEMINI_MODEL is not set in .env (copy the model ID from AI Studio)")
    return problems
