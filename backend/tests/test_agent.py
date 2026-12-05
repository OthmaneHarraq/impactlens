"""Agent behaviour: verify/retry, insufficient data, numeric flags, and the pure helper functions."""
from langchain_core.messages import AIMessage

from backend import agent
from backend.tests.conftest import tool_call, wait_for_job


def _ask(client, sid, question="q"):
    job = wait_for_job(client, client.post(f"/api/sessions/{sid}/ask", json={"question": question}).json()["job_id"])
    assert job["state"] == "done", job["error"]
    return job["result"]["result"]


def _feedback_messages(fake):
    return [m.content for c in fake.calls for m in c["messages"]
            if m.type == "human" and str(m.content).startswith("Verification found problems")]


def test_verify_sends_errors_back_and_agent_retries(client, session_with_data, fake_llm):
    fake_llm.queue = [
        tool_call("run_python", code="print(df['no_such_column'].mean())"),   # fails
        AIMessage(content="done"),
        tool_call("run_python", code="print(len(df))"),                        # fixed after feedback
        AIMessage(content="fixed"),
    ]
    result = _ask(client, session_with_data["id"])
    assert result["retries"] == 1
    assert "KeyError" in _feedback_messages(fake_llm)[0]
    verifies = [t for t in result["trace"] if t["tool"] == "verify"]
    assert [v["ok"] for v in verifies] == [False, True]


def test_verify_gives_up_after_three_retries(client, session_with_data, fake_llm):
    fake_llm.queue = [AIMessage(content="I did not run any code.") for _ in range(10)]
    result = _ask(client, session_with_data["id"])
    assert result["retries"] == 3
    assert result["verify_issues"]          # still unresolved, shown in the UI
    assert result["report"]                 # but a report is still produced


def test_report_without_chart_is_sent_back(client, session_with_data, fake_llm):
    fake_llm.plan = {**fake_llm.plan, "request_type": "report"}
    fake_llm.queue = [tool_call("run_python", code="print(len(df))"), AIMessage(content="done"),
                      tool_call("make_chart", code="df['grade'].value_counts().plot.bar()", title="Grades"),
                      AIMessage(content="added chart")]
    result = _ask(client, session_with_data["id"], "Write a report")
    assert "needs a chart" in _feedback_messages(fake_llm)[0]
    assert len(result["charts"]) == 1


def test_insufficient_data_skips_retries(client, session_with_data, fake_llm):
    fake_llm.queue = [AIMessage(content="INSUFFICIENT_DATA: no follow-up data after the program.")]
    fake_llm.report = lambda messages: "This dataset can't answer that." \
        if "cannot fully answer" in messages[-1].content else "WRONG"
    result = _ask(client, session_with_data["id"], "Did tutoring raise graduation rates 5 years later?")
    assert result["retries"] == 0
    assert result["report"] == "This dataset can't answer that."


def test_numbers_not_in_tool_output_are_flagged(client, session_with_data, fake_llm):
    fake_llm.queue = [tool_call("run_python", code="print(len(df))"), AIMessage(content="300")]
    fake_llm.report = "We served 300 students and 4,250 families."
    result = _ask(client, session_with_data["id"])
    assert result["flagged_numbers"] == ["4,250"]


def test_rule_thresholds_are_not_flagged(client, session_with_data, fake_llm):
    """The 'fewer than 20' small-group caution comes from the system prompt rules, not the data."""
    fake_llm.queue = [tool_call("run_python", code="print(len(df))"), AIMessage(content="300")]
    fake_llm.report = "We served 300 students. Some schools have fewer than 20 students, so be careful."
    result = _ask(client, session_with_data["id"])
    assert result["flagged_numbers"] == []


# --- pure helpers -----------------------------------------------------------------------
def test_parse_plan_reads_json_and_falls_back():
    good = agent.parse_plan('```json\n{"request_type": "report", "guidance_query": "funders", "plan": ["a"]}\n```',
                            "q", False)
    assert good == {"request_type": "report", "guidance_query": "funders", "plan": ["a"]}
    fallback = agent.parse_plan("not json", "Write an impact report for our board", False)
    assert fallback["request_type"] == "report" and fallback["plan"]
    assert agent.parse_plan("nope", "How many visits?", False)["request_type"] == "answer"


def test_finalize_report_strips_fences_and_embeds_charts():
    charts = [{"title": "By school", "url": "/api/sessions/abc/files/x.png"}]
    out = agent.finalize_report("```markdown\n## Summary\nHi\n\n## Charts\nSee below.\n```", charts)
    assert out.startswith("## Summary")
    assert "![By school](/api/sessions/abc/files/x.png)" in out
    assert out.index("## Charts") < out.index("![By school]")


def test_finalize_report_removes_latex_but_keeps_currency():
    out = agent.finalize_report("Students ($n=80$, $r=0.654$) cost $500 and $1,200.", [])
    assert out == "Students (n=80, r=0.654) cost $500 and $1,200."
