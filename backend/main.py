"""FastAPI entry point. Run with:  npm run dev:backend"""
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
import pandas as pd

from backend import agent, config, datasets, db, jobs, llm, sessions
from backend.pii import find_pii_columns


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()  # create tables on first run
    sessions.cleanup_stale_sessions()  # privacy: drop unsaved leftovers from earlier runs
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


class SessionIn(BaseModel):
    profile_id: int


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=8000)


def _require_profile(profile_id: int) -> dict:
    profile = db.get_profile(profile_id)
    if not profile:
        raise HTTPException(404, "Profile not found")
    return profile


def _require_session(session_id: str) -> dict:
    session = db.get_session(session_id) if session_id.isalnum() else None
    if not session:
        raise HTTPException(404, "Session not found (it may have ended)")
    return session


# --- Health --------------------------------------------------------------------
@app.get("/api/health")
def health():
    return {"ok": not config.config_problems(), "model": llm.active_model() or config.GEMINI_MODEL,
            "model_chain": llm.model_chain(),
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
    return _require_profile(profile_id)


@app.put("/api/profiles/{profile_id}")
def update_profile(profile_id: int, body: ProfileIn):
    profile = db.update_profile(profile_id, body.model_dump())
    if not profile:
        raise HTTPException(404, "Profile not found")
    return profile


@app.delete("/api/profiles/{profile_id}")
def delete_profile(profile_id: int):
    for session in db.list_sessions(profile_id):
        sessions.end_session(session["id"], force=True)
    if not db.delete_profile(profile_id):
        raise HTTPException(404, "Profile not found")
    return {"deleted": profile_id}


# --- Sessions ------------------------------------------------------------------
@app.post("/api/sessions", status_code=201)
def create_session(body: SessionIn):
    _require_profile(body.profile_id)
    return db.create_session(sessions.new_session_id(), body.profile_id)


@app.get("/api/sessions")
def list_saved_sessions(profile_id: int):
    return db.list_sessions(profile_id, saved_only=True)


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str):
    session = _require_session(session_id)
    preview = None
    if sessions.data_path(session_id).exists():
        preview = datasets.preview(pd.read_csv(sessions.data_path(session_id)))
    return {**session, "preview": preview, "versions": db.list_versions(session_id)}


@app.post("/api/sessions/{session_id}/save")
def save_session(session_id: str):
    _require_session(session_id)
    db.set_session_saved(session_id, True)
    return db.get_session(session_id)


@app.post("/api/sessions/{session_id}/end")
def end_session(session_id: str):
    """Called on 'End session' and (via sendBeacon) when the tab closes. Saved sessions are kept."""
    return {"deleted": sessions.end_session(session_id)}


@app.post("/api/sessions/{session_id}/upload")
async def upload_dataset(session_id: str, file: UploadFile = File(...), strip_pii: bool = Form(True)):
    _require_session(session_id)
    content = await file.read()
    if len(content) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {config.MAX_UPLOAD_MB} MB")
    try:
        df = datasets.read_upload(file.filename or "upload.csv", content)
    except datasets.DatasetError as err:
        raise HTTPException(400, str(err)) from err
    if df.empty or len(df.columns) == 0:
        raise HTTPException(400, "The file has no rows or columns.")

    detected = {}
    stripped = {}
    if strip_pii:
        df, stripped = datasets.strip_pii(df)
    else:
        detected = find_pii_columns(df)

    sessions.session_dir(session_id).mkdir(parents=True, exist_ok=True)
    df.to_csv(sessions.data_path(session_id), index=False)
    db.set_session_dataset(session_id, file.filename or "upload.csv", stripped)
    db.delete_versions_after(session_id, 0)  # a new dataset starts a new thread
    return {"dataset_name": file.filename, "stripped_columns": stripped,
            "pii_detected_not_stripped": detected, "preview": datasets.preview(df)}


@app.get("/api/sessions/{session_id}/files/{filename}")
def get_session_file(session_id: str, filename: str):
    _require_session(session_id)
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(400, "Invalid file name")
    path = sessions.files_dir(session_id) / filename
    if not path.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(path)


# --- Asking questions -----------------------------------------------------------
@app.post("/api/sessions/{session_id}/ask")
def ask(session_id: str, body: AskIn):
    problems = config.config_problems()
    if problems:
        raise HTTPException(500, "; ".join(problems))
    session = _require_session(session_id)
    profile = _require_profile(session["profile_id"])
    if not sessions.data_path(session_id).exists():
        raise HTTPException(400, "Upload a dataset first.")

    def work(job: jobs.Job) -> dict:
        result = agent.run_agent(session, profile, db.list_versions(session_id), body.question, job)
        return db.add_version(session_id, body.question, result)

    return {"job_id": jobs.start(work)}


@app.get("/api/sessions/{session_id}/versions")
def list_versions(session_id: str):
    _require_session(session_id)
    return db.list_versions(session_id)


@app.post("/api/sessions/{session_id}/rollback/{number}")
def rollback(session_id: str, number: int):
    """Make version `number` the latest again by removing every newer version."""
    _require_session(session_id)
    removed = db.delete_versions_after(session_id, number)
    return {"removed": removed, "versions": db.list_versions(session_id)}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found (the backend may have restarted)")
    return job
