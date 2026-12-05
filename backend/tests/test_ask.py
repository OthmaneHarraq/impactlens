"""End-to-end /ask flow with a fake Gemini: tool calls, versions, charts, rollback."""
from langchain_core.messages import AIMessage

from backend.tests.conftest import tool_call, wait_for_job


def _script_simple_analysis(fake, answer="There are 300 students."):
    fake.queue = [
        tool_call("run_python", code="print(len(df))"),
        tool_call("make_chart", code="df['grade'].value_counts().sort_index().plot.bar()", title="Students by grade"),
        AIMessage(content=answer),
    ]


def test_ask_creates_version_with_code_and_chart(client, session_with_data, fake_llm):
    sid = session_with_data["id"]
    _script_simple_analysis(fake_llm)
    job = wait_for_job(client, client.post(f"/api/sessions/{sid}/ask",
                                           json={"question": "How many students?"}).json()["job_id"])
    assert job["state"] == "done", job["error"]
    version = job["result"]
    assert version["number"] == 1
    result = version["result"]
    assert "300" in result["report"]
    assert result["code_runs"][0]["output"] == "300"
    assert [t["tool"] for t in result["trace"]][-2:] == ["run_python", "make_chart"]

    chart_url = result["charts"][0]["url"]
    img = client.get(chart_url)
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"


def test_followups_create_new_versions_and_rollback(client, session_with_data, fake_llm):
    sid = session_with_data["id"]
    for i in range(3):
        _script_simple_analysis(fake_llm, answer=f"Answer {i + 1}")
        job = wait_for_job(client, client.post(f"/api/sessions/{sid}/ask",
                                               json={"question": f"Question {i + 1}"}).json()["job_id"])
        assert job["state"] == "done", job["error"]
    versions = client.get(f"/api/sessions/{sid}/versions").json()
    assert [v["number"] for v in versions] == [1, 2, 3]

    rolled = client.post(f"/api/sessions/{sid}/rollback/1").json()
    assert rolled["removed"] == 2
    assert [v["number"] for v in rolled["versions"]] == [1]


def test_ask_requires_dataset(client, profile, fake_llm):
    s = client.post("/api/sessions", json={"profile_id": profile["id"]}).json()
    assert client.post(f"/api/sessions/{s['id']}/ask", json={"question": "hi"}).status_code == 400


def test_llm_failure_becomes_friendly_error(client, session_with_data, fake_llm):
    fake_llm.queue = [lambda m, t: RuntimeError("400 API key not valid")]
    job = wait_for_job(client, client.post(f"/api/sessions/{session_with_data['id']}/ask",
                                           json={"question": "x"}).json()["job_id"])
    assert job["state"] == "error"
    assert "API key" in job["error"]


def test_rate_limit_is_retried_with_status(client, session_with_data, fake_llm, monkeypatch):
    from backend import llm
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)  # don't actually wait in tests
    fake_llm.queue = [lambda m, t: RuntimeError("429 RESOURCE_EXHAUSTED"), AIMessage(content="Done: 300")]
    job = wait_for_job(client, client.post(f"/api/sessions/{session_with_data['id']}/ask",
                                           json={"question": "x"}).json()["job_id"])
    assert job["state"] == "done"
    assert any("Rate limited" in line for line in job["log"])


def test_budget_caps_llm_calls(client, session_with_data, fake_llm, monkeypatch):
    from backend import config
    monkeypatch.setattr(config, "MAX_LLM_CALLS_PER_REQUEST", 3)
    fake_llm.responder = lambda m, t: tool_call("run_python", code="print(1)")  # never stops on its own
    job = wait_for_job(client, client.post(f"/api/sessions/{session_with_data['id']}/ask",
                                           json={"question": "loop"}).json()["job_id"])
    assert len(fake_llm.calls) <= 3
    assert job["state"] in ("done", "error")
