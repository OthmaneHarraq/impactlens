"""M2 version: a simple tool-calling loop (replaced by the LangGraph agent in M3)."""
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from backend import config, llm, prompts
from backend.tools import ToolContext, make_tools, profile_dataset_impl


def run_agent(session: dict, profile: dict, question: str, job) -> dict:
    ctx = ToolContext(session_id=session["id"], on_status=job.status)
    budget = llm.LLMCallBudget()
    tools = make_tools(ctx)
    tools_by_name = {t.name: t for t in tools}

    job.status("Inspecting the dataset...")
    summary = profile_dataset_impl(ctx)
    system_prompt = prompts.build_system_prompt(profile)
    user_prompt = f"{question}\n\nDataset summary:\n{summary}"
    prompts.log_prompt(job.id, system_prompt, user_prompt, {"model": config.GEMINI_MODEL})

    messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
    reply = None
    while budget.remaining > 0:
        job.status("Thinking..." if reply is None else "Reviewing results...")
        reply = llm.invoke(messages, budget, job.status, tools=tools)
        messages.append(reply)
        if not reply.tool_calls:
            break
        for call in reply.tool_calls:
            result = tools_by_name[call["name"]].invoke(call["args"])
            messages.append(ToolMessage(content=result, tool_call_id=call["id"]))

    return {
        "report": llm.text_of(reply) if reply else "",
        "code_runs": ctx.code_runs,
        "charts": ctx.charts,
        "trace": ctx.trace,
        "llm_calls": budget.used,
    }
