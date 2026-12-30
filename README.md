# Iraqi AI Data Hub

*An intelligent platform for managing, transforming and exploring Iraqi Arabic datasets.*

<div dir="rtl">

**منصة لإدارة بيانات اللهجة العراقية:** تجمع المفردات والتسجيلات الصوتية والنصوص بقاعدة بيانات وحدة، وتحوّل النص
أو الجداول إلى سجلات JSON تراجعها بنفسك قبل حفظها، وتجهّز البيانات لتدريب نماذج اللغة.

</div>

![Overview dashboard](docs/screenshots/overview.png)

> The screenshots use the small public sample in `demo_data/`. The collected dataset is private and not in this repository.

**Contents:** [Screenshots](#screenshots) · [Features](#features) · [Architecture](#architecture) ·
[Installation](#installation) · [Running](#running) · [Configuration](#configuration) · [Security](#security) ·
[Deployment](#deployment)

## Screenshots

### AI Data Chatbot
Paste a table or text, review each record, then approve it.

![Chatbot review](docs/screenshots/chatbot.png)

![Generated JSON](docs/screenshots/chatbot-json.png)

### Dataset Management
![Dataset table](docs/screenshots/dataset.png)

### Data Explorer
![Search results](docs/screenshots/explorer.png)

### Data Quality
![Quality report](docs/screenshots/quality.png)

### Model Preparation
![Split and export](docs/screenshots/preparation.png)

## Problem

Iraqi Arabic is under-represented in language technology. Material collected by volunteers tends to be scattered
across JSON files, spreadsheets, recordings and notes, in different layouts, with damaged files and repeats.

## Objectives

- Bring collected data into one database without losing where each item came from.
- Turn unstructured input into validated records, with a person approving every one.
- Prepare clean, leakage-free datasets for NLP research.

## Features

| Module | What it does |
|---|---|
| Overview | Statistics and charts computed from the database |
| Dataset Management | Search, filter, sort, edit, import CSV/JSON/JSONL/XLSX, export CSV/JSON/JSONL |
| Audio Library | Authenticated playback and download, upload WAV/MP3/M4A, durations |
| Transcriptions | Link to recordings, edit, status, search, export |
| AI Data Chatbot | Text, tables, JSON or files → validated records → review → approve |
| Data Explorer | Semantic search (optional) with keyword fallback, related words, corpus search |
| Data Quality | Valid / Needs Review / Duplicate / Invalid, missing fields, import report |
| Model Preparation | Filter, clean, deduplicate, split, export with report. **It does not train a model.** |

## Architecture

```mermaid
flowchart LR
  U[Browser: React + Vite] -->|/api, session cookie| A[FastAPI]
  A --> DB[(SQLite / PostgreSQL)]
  A --> S[Uploads]
  A -. read only .-> D[Collected dataset folder]
  I[Importer] --> DB
  D --> I
  A --> T{Transform engine}
  T --> R[Built-in parser]
  T -. with API key .-> L[LLM provider]
  T --> V[Pydantic validation + duplicate check]
  V --> P[(Pending records)]
  P -->|human approval| DB
  A --> E[Search: FAISS embeddings or keyword]
```

**Stack:** React, TypeScript, Vite, Tailwind CSS, Recharts, Lucide · Python, FastAPI, Pydantic, SQLAlchemy, Alembic ·
SQLite (local) / PostgreSQL (production) · Anthropic or OpenAI-compatible LLM · optional Sentence Transformers + FAISS.

```
backend/app/        config, models, security, routers/, services/
backend/migrations/ database schema (Alembic)
backend/tests/      automated tests
frontend/src/       React app (pages/, api.ts, ui.tsx)
demo_data/          small public sample, safe to publish
storage/            database, uploads, secret key (never committed)
```

## Installation

Requires Python 3.11+ and Node 22+. Commands are for PowerShell, run from the project folder.

```powershell
python -m venv backend\.venv
```
```powershell
backend\.venv\Scripts\python -m pip install -r backend\requirements-dev.txt
```
```powershell
npm --prefix frontend install
```
```powershell
Copy-Item .env.example .env
```

## Database setup

Creates the tables and imports the dataset folder (`DATA_SOURCE_DIR`, by default the folder above this project).
Source files are only read. Running it again adds only what is new.

```powershell
cd backend; $env:PYTHONUTF8=1; .venv\Scripts\python -m app.manage import; cd ..
```

Other tasks: `app.manage migrate` (tables only), `app.manage seed-demo` (demo sample only).

## Running

Backend, in one terminal:

```powershell
cd backend; .venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Frontend, in a second terminal:

```powershell
npm --prefix frontend run dev
```

Open http://localhost:5173. The first visit asks you to create the administrator account.

## Configuration

All settings are environment variables, documented in [.env.example](.env.example).

- **AI chatbot:** set `ANTHROPIC_API_KEY`, or `LLM_PROVIDER=openai` with `OPENAI_API_KEY` and `LLM_MODEL`.
  Without a key, the built-in parser still handles tables, CSV, JSON and patterns such as `شلونك معناها كيف حالك`,
  `word = meaning`, and "The Iraqi word … refers to …". It cannot understand free paragraphs.
  With a key, chat input is sent to that provider (Claude Opus models require 30-day data retention).
- **Semantic search:** `pip install -r backend/requirements-semantic.txt`, then `SEMANTIC_SEARCH=true`.
  The first search downloads the embedding model.

## The dataset

The importer reads JSON with Arabic or English keys, Excel sheets, interview transcripts, recordings, and news/Q&A
text. It recovers complete entries from damaged files and lists each problem under *Data Quality → Import report*.
Records with the same word and meaning are merged and keep every source. Transcripts are linked to recordings only
when the names match unambiguously. Text is never invented; topic summaries are labelled *notes*, not transcripts.

**Quality score** = 70% field completeness (word .35, meaning .35, example .2, category .1) + 30% share of valid records.

## API

Interactive documentation: `/api/docs` while the backend runs. Changing requests need the header
`X-Requested-With: hub` and a session cookie.

| Path | Purpose |
|---|---|
| `/api/auth/*` | setup, login, logout |
| `/api/records`, `/api/records/import`, `/api/records/export` | dataset |
| `/api/audio`, `/api/transcriptions` | recordings and text |
| `/api/chat/*` | sessions, transformation, review, approval |
| `/api/quality`, `/api/dashboard`, `/api/explore/*`, `/api/prep/*` | analysis and preparation |

## Database

Tables: `users`, `dataset_records`, `categories`, `audio_files`, `transcriptions`, `chat_sessions`, `chat_messages`,
`pending_records`, `validation_reports`, `dataset_exports`, `corpus_documents`. Schema: [migrations](backend/migrations/versions).

## Security

- Every data endpoint needs sign-in; `viewer` accounts are read-only.
- Passwords are hashed with scrypt; sessions use signed, HttpOnly, SameSite=Strict cookies; login is rate limited.
- Uploads are checked by extension, content and size. API keys stay on the server.
- Git ignores datasets, recordings, databases and `.env`.
- The collected data includes named interviewees and scraped news. Check consent and copyright before sharing
  recordings, transcripts or articles. Public deployments should use `demo_data` only.

## Tests

```powershell
cd backend; .venv\Scripts\python -m pytest -q; cd ..
```
```powershell
npm --prefix frontend run build
```

## Deployment

Docker with PostgreSQL has been tested locally; Render and Vercel have not.

- **Docker:** set `POSTGRES_PASSWORD` and `SETUP_TOKEN` in `.env`, then `docker compose up --build` and open
  http://localhost:8080 (set `WEB_PORT` if 8080 is taken). Set `DATA_SOURCE_HOST_DIR` to your dataset folder, then
  `docker compose exec backend python -m app.manage import`.
- **Render (API):** `render.yaml`. **Vercel (web):** root `frontend/`, put the Render URL in `vercel.json`.
  The rewrite keeps cookies same-origin. Uploads on Render need a persistent disk.

## Future improvements

Speech-to-text drafts, an Iraqi Arabic NLP model for categorising and embeddings, community contributions with a
reviewer role, user management in the UI, background jobs for large imports, a stored vector index.
