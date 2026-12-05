# ImpactLens

**An AI data analyst for small nonprofits.**

- **Author:** Othmane Harraq (solo project)
- **Course:** CIS 4626 – Introduction to Deep Learning and LLMs, Temple University
- **Domain:** Nonprofit program evaluation and impact reporting

A program manager fills in an organization profile, uploads a spreadsheet, and asks a question in plain English. ImpactLens answers with either a short, number-backed answer or a formatted impact report with charts. Follow-up questions refine the result, and every version is kept.

> 🚧 This README is filled in milestone by milestone. Sections marked *TODO* are completed in later milestones.

## Architecture

*TODO (M3): Mermaid diagram of frontend → FastAPI → LangGraph agent → tools / Chroma / SQLite / Gemini.*

## Repository layout

| Folder | Contents |
|---|---|
| `frontend/` | React + Vite single-page app |
| `backend/` | FastAPI app, LangGraph agent, tools, sandbox, SQLite access |
| `prompts/` | System prompt, user prompt template, few-shot examples |
| `rag_docs/` | Guidance documents used for retrieval (RAG) |
| `sample_data/` | Synthetic demo CSVs |
| `scripts/` | RAG ingest script, evaluation script |
| `docs/` | Architecture notes, evaluation outputs, saved prompt logs |
| `runtime/` | *(created at run time, git-ignored)* SQLite DB, uploads, charts, Chroma index |

## Setup (Windows, PowerShell)

Requirements: Python 3.10+, Node 18+, Git.

```powershell
git clone https://github.com/OthmaneHarraq/impactlens.git
cd impactlens
Copy-Item .env.example .env     # then edit .env and paste your GOOGLE_API_KEY
npm run setup                   # creates .venv, installs Python + frontend packages
```

Run the backend and the frontend in two PowerShell windows:

```powershell
npm run dev:backend    # FastAPI on http://localhost:8000
npm run dev:frontend   # React app on http://localhost:5173
```

## Environment variables

All secrets live in `.env` (git-ignored). `.env.example` lists every variable:

| Variable | Purpose |
|---|---|
| `GOOGLE_API_KEY` | Gemini API key from Google AI Studio |
| `GEMINI_MODEL` | Exact model ID copied from AI Studio (a Flash model works on the free tier) |
| `LLM_MIN_DELAY_SECONDS` | Minimum gap between LLM calls, to stay under free-tier requests-per-minute limits (default 4) |
| `MAX_LLM_CALLS_PER_REQUEST` | Hard cap on LLM calls per user request, so an agent loop can't burn the quota (default 12) |
| `LLM_MAX_RETRIES` | Retries with exponential backoff when Gemini returns 429 (default 5) |

## Deviations from proposal

*TODO (M5)*

## Known limitations

*TODO (M5)*
