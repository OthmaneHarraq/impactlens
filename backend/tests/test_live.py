"""Live tests against the real Gemini API. Skipped by default; run with:  npm run test:live

They use free-tier quota and can be slow or occasionally fail when Gemini is overloaded.
"""
import pytest

from backend import config
from backend.tests.conftest import SAMPLE, wait_for_job

pytestmark = pytest.mark.live

FOOD_PANTRY_PROFILE = {
    "name": "Eastside Community Pantry (live test)",
    "mission": "Make sure no family in our neighborhood goes hungry.",
    "programs": ["Weekly food pantry"],
    "metrics": ["Visits", "Households served", "Items distributed"],
    "audience": "Staff",
    "tone": "plain",
    "length": "short",
}


@pytest.fixture()
def live_session(client):
    if config.config_problems():
        pytest.skip("GOOGLE_API_KEY / GEMINI_MODEL not configured")
    profile = client.post("/api/profiles", json=FOOD_PANTRY_PROFILE).json()
    session = client.post("/api/sessions", json={"profile_id": profile["id"]}).json()
    with open(SAMPLE / "food_pantry_visits.csv", "rb") as f:
        client.post(f"/api/sessions/{session['id']}/upload", files={"file": ("food_pantry_visits.csv", f, "text/csv")})
    yield session
    client.delete(f"/api/profiles/{profile['id']}")


def test_live_simple_question_uses_code(client, live_session):
    sid = live_session["id"]
    job_id = client.post(f"/api/sessions/{sid}/ask",
                         json={"question": "How many visits were from first-time visitors?"}).json()["job_id"]
    job = wait_for_job(client, job_id, timeout=400)
    assert job["state"] == "done", job["error"]
    result = job["result"]["result"]
    assert any(run["ok"] for run in result["code_runs"]), "the model should have run code"
    assert any(ch.isdigit() for ch in result["report"])
