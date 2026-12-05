"""Tiny background-job runner.

/api/sessions/{id}/ask starts a job and returns its id immediately. The frontend
polls /api/jobs/{id} to show live status ("Analyzing...", "Rate limited,
retrying in 8s..."). Jobs live in memory; that is fine for a local demo.

Each job runs in a *daemon* thread, so a job that is waiting on Gemini can never
stop the server from shutting down or reloading. At most MAX_RUNNING jobs run at
once; extra jobs wait their turn (protects the free-tier rate limit).
"""
import threading
import traceback
import uuid
from typing import Callable

MAX_RUNNING = 2
_slots = threading.BoundedSemaphore(MAX_RUNNING)
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


class Job:
    """Handle passed to the worker so it can report progress."""

    def __init__(self, job_id: str):
        self.id = job_id

    def status(self, message: str) -> None:
        with _lock:
            job = _jobs[self.id]
            job["status_message"] = message
            job["log"].append(message)


def start(work: Callable[[Job], dict]) -> str:
    job_id = uuid.uuid4().hex[:12]
    with _lock:
        _jobs[job_id] = {"id": job_id, "state": "running", "status_message": "Starting...",
                         "log": [], "result": None, "error": None}

    def run():
        handle = Job(job_id)
        with _slots:
            try:
                result = work(handle)
                with _lock:
                    _jobs[job_id].update(state="done", result=result, status_message="Done")
            except Exception as err:  # noqa: BLE001 - any failure becomes a friendly error, never a crash
                traceback.print_exc()
                with _lock:
                    _jobs[job_id].update(state="error", error=friendly_error(err), status_message="Failed")

    threading.Thread(target=run, name=f"job-{job_id}", daemon=True).start()
    return job_id


def get(job_id: str) -> dict | None:
    with _lock:
        job = _jobs.get(job_id)
        return dict(job, log=list(job["log"])) if job else None


def friendly_error(err: Exception) -> str:
    text = str(err)
    if type(err).__name__ == "DailyQuotaExhausted":
        return text
    if "429" in text or "RESOURCE_EXHAUSTED" in text:
        return "Gemini is rate limiting this API key right now. Wait a minute and try again."
    if "503" in text or "UNAVAILABLE" in text or "high demand" in text:
        return "Gemini is overloaded right now and kept failing after several retries. Try again in a minute."
    if "API key" in text or "API_KEY" in text or "PERMISSION_DENIED" in text or "401" in text:
        return "Gemini rejected the API key. Check GOOGLE_API_KEY in .env and restart the backend."
    if "NOT_FOUND" in text or "404" in text:
        return "Gemini could not find that model. Check GEMINI_MODEL in .env against AI Studio."
    if type(err).__name__ == "LLMBudgetExceeded":
        return f"{text} Try a narrower question."
    return f"Something went wrong: {text[:300]}"
