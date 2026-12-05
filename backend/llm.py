"""Gemini access with three safety nets for the free tier:

1. A minimum delay between any two LLM calls (LLM_MIN_DELAY_SECONDS).
2. Retry with exponential backoff when Gemini answers 429 / RESOURCE_EXHAUSTED.
3. A per-request call budget (MAX_LLM_CALLS_PER_REQUEST) so an agent loop
   can never burn through the daily quota.

Every wait is reported through an `on_status` callback so the UI can show
"Rate limited, retrying in 8s..." instead of looking frozen.
"""
import random
import re
import threading
import time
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


def get_chat_model(tools: list | None = None):
    model = ChatGoogleGenerativeAI(
        model=config.GEMINI_MODEL,
        google_api_key=config.GOOGLE_API_KEY,
        # No temperature: current Gemini models use fixed sampling defaults.
        max_retries=0,  # we do our own retry logic so we can report status to the UI
    )
    return model.bind_tools(tools) if tools else model


def invoke(messages, budget: LLMCallBudget, on_status: StatusCallback | None = None, tools: list | None = None):
    """Call Gemini once (with retries on 429). Returns the LangChain AIMessage."""
    on_status = on_status or (lambda _msg: None)
    budget.consume()
    model = get_chat_model(tools)

    for attempt in range(config.LLM_MAX_RETRIES + 1):
        _wait_for_slot(on_status)
        try:
            return model.invoke(messages)
        except Exception as err:  # noqa: BLE001 - we re-raise anything that isn't temporary
            if "PerDay" in str(err):
                raise DailyQuotaExhausted(
                    f"The free-tier daily request limit for {config.GEMINI_MODEL} is used up. "
                    "Set GEMINI_MODEL in .env to another model and restart the backend, or try again tomorrow."
                ) from err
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
    raise RuntimeError("unreachable")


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
