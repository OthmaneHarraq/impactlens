"""FastAPI entry point. Run with:  npm run dev:backend"""
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from backend import config, db, jobs, llm, prompts

@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()  # create tables on first run
    yield


app = FastAPI(title="ImpactLens API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Schemas -----------------------------------------------------------------
class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    mission: str = ""
    programs: list[str] = []
    metrics: list[str] = []
    audience: str = ""
    tone: Literal["formal", "plain", "persuasive"] = "plain"
    length: Literal["short", "medium", "detailed"] = "medium"


class AskIn(BaseModel):
    profile_id: int
    question: str = Field(min_length=1, max_length=8000)


# --- Health --------------------------------------------------------------------
@app.get("/api/health")
def health():
    return {"ok": not config.config_problems(), "model": config.GEMINI_MODEL,
            "problems": config.config_problems()}


# --- Profiles CRUD -------------------------------------------------------------
@app.get("/api/profiles")
def list_profiles():
    return db.list_profiles()


@app.post("/api/profiles", status_code=201)
def create_profile(body: ProfileIn):
    return db.create_profile(body.model_dump())


@app.get("/api/profiles/{profile_id}")
def get_profile(profile_id: int):
    profile = db.get_profile(profile_id)
    if not profile:
        raise HTTPException(404, "Profile not found")
    return profile


@app.put("/api/profiles/{profile_id}")
def update_profile(profile_id: int, body: ProfileIn):
    profile = db.update_profile(profile_id, body.model_dump())
    if not profile:
        raise HTTPException(404, "Profile not found")
    return profile


@app.delete("/api/profiles/{profile_id}")
def delete_profile(profile_id: int):
    if not db.delete_profile(profile_id):
        raise HTTPException(404, "Profile not found")
    return {"deleted": profile_id}


# --- Ask (M1: a single LLM call; replaced by the LangGraph agent in M3) --------
@app.post("/api/ask")
def ask(body: AskIn):
    problems = config.config_problems()
    if problems:
        raise HTTPException(500, "; ".join(problems))
    profile = db.get_profile(body.profile_id)
    if not profile:
        raise HTTPException(404, "Profile not found")

    def work(job: jobs.Job) -> dict:
        budget = llm.LLMCallBudget()
        system_prompt = prompts.build_system_prompt(profile)
        user_prompt = body.question
        prompts.log_prompt(job.id, system_prompt, user_prompt, {"model": config.GEMINI_MODEL})

        job.status("Calling Gemini...")
        reply = llm.invoke(
            [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)],
            budget=budget,
            on_status=job.status,
        )
        return {"answer": llm.text_of(reply), "llm_calls": budget.used}

    return {"job_id": jobs.start(work)}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found (the backend may have restarted)")
    return job
