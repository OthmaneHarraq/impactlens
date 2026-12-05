"""Gemini access with four safety nets for the free tier:

1. A minimum delay between any two LLM calls (LLM_MIN_DELAY_SECONDS).
2. Retry with exponential backoff when Gemini answers 429 / 503 (rate limited / overloaded).
3. A per-request call budget (MAX_LLM_CALLS_PER_REQUEST) so an agent loop
   can never burn through the daily quota.
4. Daily-limit fallback: free-tier keys get ~20 requests per model per day, so when
   GEMINI_MODEL runs out we switch to the next model in GEMINI_FALLBACK_MODELS.

Every wait is reported through an `on_status` callback so the UI can show
"Rate limited, retrying in 8s..." instead of looking frozen.
"""
import random
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Callable

from langchain_google_genai import ChatGoogleGenerativeAI

from backend import config

StatusCallback = Callable[[str], None]


class LLMBudgetExceeded(Exception):
    """Raised when a request tries to make more LLM calls than allowed."""


class DailyQuotaExhausted(Exception):
    """The model's free-tier requests-per-day limit is used up: retrying today won't help."""


class LLMCallBudget:
    """Counts LLM calls for one user request."""

    def __init__(self, max_calls: int | None = None):
        self.max_calls = max_calls or config.MAX_LLM_CALLS_PER_REQUEST
        self.used = 0
        self.models_used: set[str] = set()

    @property
    def remaining(self) -> int:
        return self.max_calls - self.used

    def consume(self) -> None:
        if self.used >= self.max_calls:
            raise LLMBudgetExceeded(
                f"Reached the limit of {self.max_calls} LLM calls for this request."
            )
        self.used += 1


# --- Global throttle shared by all requests --------------------------------
_throttle_lock = threading.Lock()
_last_call_at = 0.0


def _wait_for_slot(on_status: StatusCallback) -> None:
    """Block until at least LLM_MIN_DELAY_SECONDS have passed since the last call."""
    global _last_call_at
    with _throttle_lock:
        wait = _last_call_at + config.LLM_MIN_DELAY_SECONDS - time.monotonic()
        if wait > 0:
            if wait >= 1:
                on_status(f"Pacing requests to stay within the free tier ({wait:.0f}s)...")
            time.sleep(wait)
        _last_call_at = time.monotonic()


def _is_rate_limit(err: Exception) -> bool:
    text = f"{type(err).__name__} {err}"
    return any(s in text for s in ("429", "RESOURCE_EXHAUSTED", "ResourceExhausted", "rate limit", "Rate limit"))


def _is_temporary_outage(err: Exception) -> bool:
    """Gemini overloaded (503) or a dropped connection: also worth retrying."""
    text = f"{type(err).__name__} {err}"
    return any(s in text for s in ("503", "UNAVAILABLE", "overloaded", "high demand", "500 INTERNAL",
                                   "ConnectError", "ReadTimeout", "RemoteProtocolError", "Connection"))


def _suggested_delay(err: Exception) -> float | None:
    """Gemini often says how long to wait, e.g. 'retry in 23.4s' or retryDelay: '23s'."""
    match = re.search(r"retry(?:Delay)?['\"]?\s*(?:in|:)?\s*['\"]?(\d+(?:\.\d+)?)s", str(err), re.I)
    return float(match.group(1)) if match else None


def get_chat_model(tools: list | None = None, model_name: str | None = None):
    model = ChatGoogleGenerativeAI(
        model=model_name or config.GEMINI_MODEL,
        google_api_key=config.GOOGLE_API_KEY,
        # No temperature: current Gemini models use fixed sampling defaults.
        max_retries=0,  # we do our own retry logic so we can report status to the UI
    )
    return model.bind_tools(tools) if tools else model


# --- Daily-limit fallback ----------------------------------------------------
# Free-tier daily limits reset at midnight Pacific time; we remember which models
# ran out "today" (UTC-8) and skip them until the date changes.
_exhausted: dict[str, object] = {}


def _quota_day():
    return datetime.now(timezone(timedelta(hours=-8))).date()


def model_chain() -> list[str]:
    return [config.GEMINI_MODEL] + [m for m in config.GEMINI_FALLBACK_MODELS if m != config.GEMINI_MODEL]


def active_model() -> str | None:
    """The first model in the chain whose daily limit isn't used up."""
    today = _quota_day()
    return next((m for m in model_chain() if _exhausted.get(m) != today), None)


def _mark_exhausted(model_name: str) -> None:
    _exhausted[model_name] = _quota_day()


def invoke(messages, budget: LLMCallBudget, on_status: StatusCallback | None = None, tools: list | None = None):
    """Call Gemini once (with retries on 429/503 and daily-limit fallback). Returns the AIMessage."""
    on_status = on_status or (lambda _msg: None)
    budget.consume()

    attempt = 0
    while True:
        model_name = active_model()
        if model_name is None:
            raise DailyQuotaExhausted(
                f"The free-tier daily request limit is used up for every configured model "
                f"({', '.join(model_chain())}). Add another model to GEMINI_FALLBACK_MODELS in .env, "
                "enable billing on the API key, or try again tomorrow.")
        _wait_for_slot(on_status)
        try:
            reply = get_chat_model(tools, model_name).invoke(messages)
            budget.models_used.add(model_name)
            return reply
        except Exception as err:  # noqa: BLE001 - we re-raise anything that isn't temporary
            if "PerDay" in str(err):
                _mark_exhausted(model_name)
                if active_model():
                    on_status(f"Daily free-tier limit reached for {model_name}; switching to {active_model()}...")
                continue  # does not count as a retry
            rate_limited = _is_rate_limit(err)
            if not (rate_limited or _is_temporary_outage(err)) or attempt == config.LLM_MAX_RETRIES:
                raise
            backoff = min(60.0, 4 * 2**attempt) + random.uniform(0, 1)  # 4s, 8s, 16s, 32s, 60s
            delay = max(backoff, _suggested_delay(err) or 0)
            reason = "Rate limited by Gemini" if rate_limited else "Gemini is busy right now"
            on_status(
                f"{reason}, retrying in {delay:.0f}s "
                f"(attempt {attempt + 2} of {config.LLM_MAX_RETRIES + 1})..."
            )
            time.sleep(delay)
            attempt += 1


def text_of(message) -> str:
    """Extract plain text from an AIMessage. Newer Gemini models may return a list of parts."""
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    parts = []
    for part in content or []:
        if isinstance(part, str):
            parts.append(part)
        elif isinstance(part, dict) and part.get("type") == "text":
            parts.append(part.get("text", ""))
    return "".join(parts)
