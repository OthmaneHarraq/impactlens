"""Shared fixtures. Tests use a throw-away runtime folder, so they never touch your real data."""
import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# Must be set BEFORE backend.config is imported.
_TMP = Path(tempfile.mkdtemp(prefix="impactlens_test_"))
os.environ["IMPACTLENS_RUNTIME_DIR"] = str(_TMP / "runtime")
os.environ["IMPACTLENS_PROMPT_LOG_DIR"] = str(_TMP / "prompt_logs")

from fastapi.testclient import TestClient  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402

from backend import config, llm  # noqa: E402
from backend.main import app  # noqa: E402

SAMPLE = ROOT / "sample_data"

TUTORING_PROFILE = {
    "name": "Bright Futures Tutoring",
    "mission": "Help middle and high school students catch up in math through free tutoring.",
    "programs": ["After-school tutoring", "Summer bridge"],
    "metrics": ["Sessions attended", "Pre/post test score gain"],
    "audience": "Funders",
    "tone": "persuasive",
    "length": "medium",
}


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def profile(client):
    return client.post("/api/profiles", json=TUTORING_PROFILE).json()


@pytest.fixture()
def session_with_data(client, profile):
    """A session with youth_tutoring.csv uploaded (PII stripped)."""
    session = client.post("/api/sessions", json={"profile_id": profile["id"]}).json()
    with open(SAMPLE / "youth_tutoring.csv", "rb") as f:
        r = client.post(f"/api/sessions/{session['id']}/upload",
                        files={"file": ("youth_tutoring.csv", f, "text/csv")}, data={"strip_pii": "true"})
    assert r.status_code == 200, r.text
    return session


def wait_for_job(client, job_id, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] != "running":
            return job
        time.sleep(0.2)
    raise AssertionError(f"job {job_id} did not finish in {timeout}s")


# --- Fake Gemini ------------------------------------------------------------------
def tool_call(name: str, call_id: str = "call", **args) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"{call_id}_{name}"}])


class FakeModel:
    """Stands in for ChatGoogleGenerativeAI. `responder(messages, tools)` decides each reply."""

    def __init__(self, fake, tools):
        self.fake, self.tools = fake, tools

    def invoke(self, messages):
        self.fake.calls.append({"messages": list(messages), "tools": [t.name for t in self.tools or []]})
        reply = self.fake.responder(messages, self.tools)
        if isinstance(reply, Exception):
            raise reply
        return reply


class FakeLLM:
    def __init__(self):
        self.calls = []
        self.queue = []
        self.responder = self._from_queue

    def _from_queue(self, messages, tools):
        if not self.queue:
            return AIMessage(content="(fake LLM: queue empty)")
        item = self.queue.pop(0)
        return item(messages, tools) if callable(item) else item


@pytest.fixture()
def fake_llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(llm, "get_chat_model", lambda tools=None: FakeModel(fake, tools))
    monkeypatch.setattr(config, "LLM_MIN_DELAY_SECONDS", 0)
    if not config.GOOGLE_API_KEY:
        monkeypatch.setattr(config, "GOOGLE_API_KEY", "test-key")
    if not config.GEMINI_MODEL:
        monkeypatch.setattr(config, "GEMINI_MODEL", "fake-model")
    return fake
