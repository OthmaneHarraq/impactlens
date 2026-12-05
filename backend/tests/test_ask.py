"""End-to-end /ask flow through the LangGraph agent with a fake Gemini: versions, charts, rollback."""
import json

from langchain_core.messages import AIMessage

from backend import config
from backend.tests.conftest import tool_call, wait_for_job


def _script_simple_analysis(fake, note="Found 300 students."):
    fake.queue = [
        tool_call("run_python", code="print(len(df))"),
        tool_call("make_chart", code="df['grade'].value_counts().sort_index().plot.bar()", title="Students by grade"),
        AIMessage(content=note),
    ]


def _ask(client, sid, question):
    job = wait_for_job(client, client.post(f"/api/sessions/{sid}/ask", json={"question": question}).json()["job_id"])
    assert job["state"] == "done", job["error"]
    return job["result"]


def test_ask_runs_full_graph(client, session_with_data, fake_llm):
    sid = session_with_data["id"]
    _script_simple_analysis(fake_llm)
    version = _ask(client, sid, "How many students?")
    assert version["number"] == 1
    result = version["result"]

    assert result["report"].startswith("There are 300 students.")
    assert result["code_runs"][0]["output"] == "300"
    assert result["flagged_numbers"] == []
    assert len(result["guidance"]) == 3 and all(g["source"].endswith(".md") for g in result["guidance"])
    steps = [t["tool"] for t in result["trace"]]
    assert steps == ["plan (LLM)", "profile_dataset", "search_guidance", "run_python", "make_chart",
                     "verify", "write report (LLM)"]
    # the chart is embedded in the report even though the fake writer didn't include it
    assert result["charts"][0]["url"] in result["report"]
    img = client.get(result["charts"][0]["url"])
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"


def test_prompt_log_has_every_stage(client, session_with_data, fake_llm):
    _script_simple_analysis(fake_llm)
    result = _ask(client, session_with_data["id"], "How many students?")["result"]
    log = json.loads((config.PROMPT_LOG_DIR / result["prompt_log"]).read_text(encoding="utf-8"))
    assert [s["stage"] for s in log["stages"]] == ["understand", "analyze", "write"]
    analyze = log["stages"][1]
    assert "Bright Futures Tutoring" in analyze["system"]          # profile injected
    assert "Example 2: a correct refusal" in analyze["system"]     # few-shot examples included
    assert "<data>" in analyze["user"] and "<guidance>" in analyze["user"]
    assert config.GOOGLE_API_KEY not in json.dumps(log)


def test_followups_include_history_and_rollback(client, session_with_data, fake_llm):
    sid = session_with_data["id"]
    for i in range(3):
        _script_simple_analysis(fake_llm, note=f"note {i + 1}")
        fake_llm.report = f"Report version {i + 1}: 300 students."
        _ask(client, sid, f"Question {i + 1}")

    # the v2 analysis prompt contained v1's request, code and report
    analyze_prompts = [c["messages"][1].content for c in fake_llm.calls
                       if c["tools"] and len(c["messages"]) == 2]
    assert "Question 1" in analyze_prompts[1] and "print(len(df))" in analyze_prompts[1]
    assert "Report version 1" in analyze_prompts[1]

    versions = client.get(f"/api/sessions/{sid}/versions").json()
    assert [v["number"] for v in versions] == [1, 2, 3]
    rolled = client.post(f"/api/sessions/{sid}/rollback/1").json()
    assert rolled["removed"] == 2 and [v["number"] for v in rolled["versions"]] == [1]


def test_ask_requires_dataset(client, profile, fake_llm):
    s = client.post("/api/sessions", json={"profile_id": profile["id"]}).json()
    assert client.post(f"/api/sessions/{s['id']}/ask", json={"question": "hi"}).status_code == 400


def test_llm_failure_becomes_friendly_error(client, session_with_data, fake_llm):
    fake_llm.responder = lambda m, t: RuntimeError("400 API key not valid")
    job = wait_for_job(client, client.post(f"/api/sessions/{session_with_data['id']}/ask",
                                           json={"question": "x"}).json()["job_id"])
    assert job["state"] == "error" and "API key" in job["error"]


def test_rate_limit_is_retried_with_status(client, session_with_data, fake_llm, monkeypatch):
    from backend import llm
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)  # don't actually wait in tests
    normal, failed = fake_llm.responder, []

    def flaky(messages, tools):
        if not failed:
            failed.append(1)
            return RuntimeError("429 RESOURCE_EXHAUSTED")
        return normal(messages, tools)

    fake_llm.responder = flaky
    _script_simple_analysis(fake_llm)
    job = wait_for_job(client, client.post(f"/api/sessions/{session_with_data['id']}/ask",
                                           json={"question": "x"}).json()["job_id"])
    assert job["state"] == "done"
    assert any("Rate limited" in line for line in job["log"])


DAILY_LIMIT = RuntimeError("429 RESOURCE_EXHAUSTED quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier")


def test_daily_limit_switches_to_fallback_model(client, session_with_data, fake_llm, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_MODEL", "primary-model")
    monkeypatch.setattr(config, "GEMINI_FALLBACK_MODELS", ["backup-model"])
    normal = fake_llm.responder
    fake_llm.responder = lambda m, t: DAILY_LIMIT if fake_llm.current_model == "primary-model" else normal(m, t)
    _script_simple_analysis(fake_llm)
    job = wait_for_job(client, client.post(f"/api/sessions/{session_with_data['id']}/ask",
                                           json={"question": "x"}).json()["job_id"])
    assert job["state"] == "done", job["error"]
    assert any("switching to backup-model" in line for line in job["log"])
    assert job["result"]["result"]["models_used"] == ["backup-model"]
    # the exhausted model is skipped for the rest of the day: one failed call, not one per step
    assert sum(1 for c in fake_llm.calls if c["model"] == "primary-model") == 1
    assert client.get("/api/health").json()["model"] == "backup-model"


def test_all_models_exhausted_fails_fast_with_clear_message(client, session_with_data, fake_llm, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_FALLBACK_MODELS", ["backup-model"])
    fake_llm.responder = lambda m, t: DAILY_LIMIT
    job = wait_for_job(client, client.post(f"/api/sessions/{session_with_data['id']}/ask",
                                           json={"question": "x"}).json()["job_id"], timeout=10)
    assert job["state"] == "error"
    assert "every configured model" in job["error"] and "GEMINI_FALLBACK_MODELS" in job["error"]
    assert len(fake_llm.calls) == 2  # one try per model, no pointless retries


def test_budget_caps_llm_calls_but_still_writes(client, session_with_data, fake_llm, monkeypatch):
    monkeypatch.setattr(config, "MAX_LLM_CALLS_PER_REQUEST", 5)
    fake_llm.queue = [tool_call("run_python", code="print(1)") for _ in range(50)]  # never stops by itself
    result = _ask(client, session_with_data["id"], "loop forever")["result"]
    assert len(fake_llm.calls) == 5 and result["llm_calls"] == 5
    assert result["report"]  # the writer still ran
