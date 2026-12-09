# FactChecker (FactProof)

Paste in an article or script and get each factual claim back with a verdict, a confidence score, and links to supporting and contradicting sources. The app gathers evidence from web search APIs and uses Google Gemini to judge each claim. It is aimed at content creators, journalists, and educators.

[![CI](https://github.com/vishnu14377/FactChecker/actions/workflows/ci.yml/badge.svg)](https://github.com/vishnu14377/FactChecker/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![SQLite](https://img.shields.io/badge/SQLite-SQLAlchemy_2-003B57?logo=sqlite&logoColor=white)

## Overview

To fact-check a draft by hand, you pull out each factual statement, search for it, and decide what the results show. FactProof does a first pass of that work for you. The backend splits the submitted text into sentence-sized chunks (up to 300 characters) and keeps the chunks that look checkable, such as those with dates, percentages, large numbers, attributions, or superlatives. For each claim it sends supporting queries and debunking queries to SerpAPI (Google results) and the Brave Search API at the same time. The top snippets then go to Gemini 2.0 Flash, which must answer in a fixed JSON format with one of four verdicts (`verified`, `inaccurate`, `outdated`, `unverifiable`), a confidence value, and a short explanation. If the model is unavailable or its answer cannot be parsed, a rule-based fallback scores the claim from the evidence counts instead. Results are saved in SQLite and shown in a React UI with links to the evidence for each claim and a JSON export.

## Key features

- **Claim extraction.** LangChain's `RecursiveCharacterTextSplitter` (chunks of up to 300 characters with a 50-character overlap, split preferentially on sentence punctuation and newlines) splits the text. A chunk can therefore be part of a sentence or several short sentences, and overlapping chunks can repeat text. Seven regex patterns and a keyword list then pick out chunks with checkable content: years, percentages, magnitudes, phrases like "according to" or "studies show", founding or invention verbs, trend verbs followed by numbers, and superlatives. Exact duplicates are removed and at most 8 claims are analyzed per request.
- **Evidence from two search providers.** For each claim, 4 queries (2 supporting and 2 debunking, such as `<claim> false myth debunked`) go to both SerpAPI and Brave Search. All 8 requests run concurrently with `asyncio.gather` over a shared `httpx.AsyncClient`. Results are de-duplicated by URL and capped at 5 supporting and 3 contradicting sources per claim.
- **LLM verdicts with checks on the output.** Gemini 2.0 Flash (called through the `emergentintegrations` `LlmChat` wrapper) receives the claim and the top snippets, and its prompt requires a JSON-only reply. The code pulls the JSON out of the reply with a regex, accepts only the four allowed verdict labels, and clamps confidence to [0, 1].
- **Fallback without the LLM.** If no Gemini key is set, the call fails, or the output cannot be parsed, `_fallback_analysis` gives a verdict based on the ratio of supporting to contradicting results.
- **Overall result.** The overall confidence is the mean of the per-claim confidences. The response also includes the number of claims analyzed, the number of sources checked, and the processing time.
- **Storage and history API.** Results are saved through SQLAlchemy (SQLite by default). A saved result can be fetched by ID, and recent results can be listed with pagination.
- **Request safeguards.** Pydantic checks the input: 10 characters minimum, `MAX_TEXT_LENGTH` maximum, at least one sentence-ending punctuation mark, and a title of up to 500 characters. Other safeguards are per-IP rate limits (`slowapi`), GZip compression, CORS settings that depend on the environment, and JSON error responses for 429 and 500.
- **Logging and health check.** Logging uses `structlog` with a JSON renderer. The backend does not configure a stdlib log level, so under the default root level (WARNING) only error events are printed; the `info` events, such as "Request started" and "Fact check completed", are filtered out. An HTTP middleware writes the path, method, status, and latency of every request to an `api_usage` table. `/api/health` shows which integrations are configured and whether the database is reachable.
- **Single-page UI.** You can paste text or upload a `.txt` or `.md` file (up to 1 MB and 10,000 characters). Results show a confidence meter, a status badge for each claim, and expandable evidence cards with links to the sources. You can copy the results to the clipboard or download them as JSON. Validation (422) and rate-limit (429) errors appear as messages in the UI.

## Architecture

```mermaid
flowchart LR
    User["User (browser)"] --> UI["React SPA<br/>frontend/src/App.js"]

    subgraph Backend["FastAPI backend (backend/server.py)"]
        MW["Middleware<br/>CORS, GZip, request logging"]
        MW --> Routes["API routes with per-IP rate limits<br/>/api/health, /api/fact-check, /api/fact-checks"]
        Routes --> Service["FactCheckingService"]
        Service --> Extract["extract_factual_claims<br/>text splitter + regex heuristics"]
        Service --> Search["SearchAPIIntegration<br/>httpx.AsyncClient"]
        Service --> Verdict["analyze_with_ai"]
        Verdict -.->|"no key, API error, unparseable output"| Fallback["_fallback_analysis<br/>evidence-ratio rules"]
    end

    UI -->|"POST /api/fact-check"| MW
    Search -->|HTTPS| Serp["SerpAPI<br/>Google engine"]
    Search -->|HTTPS| Brave["Brave Search API"]
    Verdict -->|"emergentintegrations LlmChat"| Gemini["Google Gemini<br/>gemini-2.0-flash"]
    Routes --> DB[("SQLite via SQLAlchemy<br/>backend/database.py")]
    MW -->|"api_usage row per request"| DB
```

| Component | Responsibility | Key files |
|-----------|----------------|-----------|
| React SPA | Input form and file upload, client-side length checks, results view, copy/export | `frontend/src/App.js`, `frontend/src/App.css` |
| FastAPI app | Routing, validation, rate limiting, CORS/GZip, request logging middleware, error handlers | `backend/server.py` |
| `FactCheckingService` | Claim extraction, evidence search, verdicts, aggregation, persistence | `backend/server.py` |
| `SearchAPIIntegration` | SerpAPI and Brave Search clients that map results to a common `SearchResult` model | `backend/server.py` |
| Persistence | SQLAlchemy engine/session, `fact_checks`, `fact_analyses`, `api_usage` models | `backend/database.py` |

## Request flow

The main workflow is one synchronous request. The browser waits on `POST /api/fact-check` until every claim has been processed.

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant FE as React SPA
    participant API as FastAPI
    participant SVC as FactCheckingService
    participant S as SerpAPI and Brave
    participant G as Gemini 2.0 Flash
    participant DB as SQLite

    U->>FE: Paste text or upload a .txt/.md file, click Verify Facts
    FE->>API: POST /api/fact-check with text and title
    API->>API: Per-IP rate limit and Pydantic validation
    API->>SVC: fact_check_text(text, title, db)
    SVC->>SVC: Split text into chunks and keep up to 8 claim-like chunks
    loop Each claim, one after another
        SVC->>S: 4 queries x 2 providers, run concurrently
        S-->>SVC: Organic search results
        SVC->>SVC: De-duplicate by URL, keep 5 supporting and 3 contradicting
        alt Gemini configured and reply parses
            SVC->>G: Claim plus top snippets, JSON-only prompt
            G-->>SVC: status, confidence, explanation
        else No key, error, or unparseable reply
            SVC->>SVC: Rule-based verdict from evidence counts
        end
    end
    SVC->>SVC: Overall confidence = mean of claim confidences
    SVC->>DB: Insert fact_checks row with claims stored as JSON
    SVC-->>API: FactCheckResponse
    API->>DB: Insert api_usage row (middleware)
    API-->>FE: 200 JSON response
    FE-->>U: Overall score, per-claim verdicts, evidence links, export
```

## Tech stack

| Layer | Technology |
|-------|------------|
| Frontend | React 19, Create React App (`react-scripts` 5) via CRACO, Tailwind CSS 3 plus custom CSS, `lucide-react` icons |
| Backend | Python, FastAPI 0.110, Uvicorn, Pydantic 2 |
| LLM | Google Gemini `gemini-2.0-flash` through `emergentintegrations` (`LlmChat`) |
| Text processing | LangChain `RecursiveCharacterTextSplitter`, regular expressions |
| Search | SerpAPI (Google engine), Brave Search API, `httpx` async client |
| Persistence | SQLAlchemy 2 ORM, SQLite by default (`DATABASE_URL`) |
| API safeguards | `slowapi` rate limiting, FastAPI CORS and GZip middleware |
| Logging | `structlog` with JSON rendering |
| Tooling | pip, Yarn 1, GitHub Actions |

## Project structure

```text
.
├── backend/
│   ├── server.py            # FastAPI app: routes, middleware, claim extraction, search, LLM verdicts
│   ├── database.py          # SQLAlchemy engine, session dependency, ORM models
│   ├── requirements.txt     # Python dependencies (see Known limitations)
│   └── .env.example         # Backend environment variable template
├── frontend/
│   ├── src/
│   │   ├── App.js           # The whole UI: input form, upload, results, export
│   │   ├── App.css          # UI styles
│   │   ├── index.js         # React entry point
│   │   ├── components/ui/   # shadcn/ui primitives scaffolded with the project (not imported by App.js)
│   │   ├── hooks/, lib/     # Helpers for the shadcn/ui scaffold
│   │   └── index.css        # Tailwind directives and CSS variables
│   ├── public/index.html    # HTML template
│   ├── craco.config.js      # CRA overrides: "@" import alias, optional hot-reload disable
│   ├── tailwind.config.js   # Tailwind configuration
│   ├── package.json         # Scripts (start/build/test via CRACO) and dependencies
│   ├── README.md            # Short frontend setup notes that point back to this file
│   └── .env.example         # Frontend environment variable template
├── backend_test.py          # Manual HTTP smoke-test script for a running backend
├── tests/                   # Empty Python test package (no tests yet)
└── .github/workflows/ci.yml # CI: backend compile + schema check, frontend build
```

## Getting started

### Prerequisites

- Python 3 (CI uses 3.12; the repository does not pin a version)
- Node.js and Yarn 1.22 (CI uses Node 24; `package.json` pins `yarn@1.22.22`)
- API keys for Google Gemini, SerpAPI, and/or Brave Search. Every key is optional, but without a search key no evidence is found, and without a Gemini key the rule-based fallback is used.

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
cp .env.example .env            # then uncomment and fill in the keys you use
pip install -r requirements.txt # see the note below
python server.py                # Uvicorn on 0.0.0.0:8001, auto-reload when ENVIRONMENT=development
# equivalent: uvicorn server:app --host 0.0.0.0 --port 8001 --reload
```

Start the backend from inside `backend/`. `server.py` imports `database` as a top-level module, and the default SQLite path `./factproof.db` is relative to the working directory.

> **Install note (not verified end to end).** As committed, `requirements.txt` will not produce a working install from PyPI:
>
> - `sqlite3` is part of the Python standard library and has no PyPI package. Delete that line.
> - `langchain>=0.1.0` is unpinned and now resolves to LangChain 1.x, which no longer provides the `langchain.text_splitter` module that `server.py` imports. Pin `langchain<1.0`; the 0.x releases still include that module.
> - `emergentintegrations`, the LLM client that `server.py` imports, is distributed by the Emergent app-builder platform and is not on PyPI. You have two choices: install it from Emergent's package index, or replace the `LlmChat` call in `FactCheckingService` with a Gemini SDK client.
>
> An end-to-end backend install has not been verified. CI covers byte-compilation and database schema creation only.

With `ENVIRONMENT=development`, interactive API docs are served at `http://localhost:8001/api/docs` and `/api/redoc`.

### Frontend

```bash
cd frontend
cp .env.example .env            # REACT_APP_BACKEND_URL defaults to http://localhost:8001
yarn install --frozen-lockfile
yarn start                      # development server
yarn build                      # production bundle in frontend/build
```

CI runs `yarn install --frozen-lockfile` and `yarn build`.

## Configuration

Backend variables are loaded from `backend/.env` by `python-dotenv`. Frontend variables are compiled into the bundle by Create React App. Copy the `.env.example` files and never commit the real `.env` files.

| Name | Required | Purpose |
|------|----------|---------|
| `GEMINI_API_KEY` | No | Turns on Gemini verdicts. If unset, every claim uses the rule-based fallback. |
| `SERPAPI_API_KEY` | No* | SerpAPI (Google engine) searches. Skipped if unset. |
| `BRAVE_API_KEY` | No* | Brave Search API searches. Skipped if unset. |
| `DATABASE_URL` | No | SQLAlchemy URL. Defaults to `sqlite:///./factproof.db`. `database.py` reads it at import time, before `load_dotenv()` runs, so set it in the shell environment rather than in `.env`. |
| `ENVIRONMENT` | No | Defaults to `development`, which serves `/api/docs` and `/api/redoc`, allows all CORS origins, and turns on auto-reload. |
| `CORS_ORIGINS` | No | JSON list of allowed origins. Only used when `ENVIRONMENT` is not `development`. |
| `MAX_TEXT_LENGTH` | No | Maximum input length in characters. Defaults to `10000`. |
| `RATE_LIMIT_PER_MINUTE` | No | Per-IP limit for `POST /api/fact-check`. Defaults to `60`. |
| `SECRET_KEY` | No | Read by `server.py` but not used by any code path. |
| `REACT_APP_BACKEND_URL` | No | Frontend: base URL of the backend. Defaults to `http://localhost:8001`. |
| `DISABLE_HOT_RELOAD` | No | Frontend: set to `true` to turn off webpack hot reload (`craco.config.js`). |

\* At least one search key is needed for any evidence to be found.

In `backend/.env.example` the API key lines are commented out. Uncomment and set only the keys for the providers you use. Any non-empty value is used as a real key, and `/api/health` reports a key as configured whenever its variable is defined, even if empty.

## API reference

All routes have the `/api` prefix. Rate limits apply per client IP.

| Method | Path | Purpose | Rate limit |
|--------|------|---------|------------|
| `GET` | `/api/health` | Shows whether the Gemini, SerpAPI, and Brave keys are configured (a key counts as configured whenever its variable is defined, even if empty), whether the database is reachable, and the total number of saved fact checks | 10/min |
| `POST` | `/api/fact-check` | Runs the full pipeline on `{ "text": "...", "title": "..." }` and returns per-claim verdicts | `RATE_LIMIT_PER_MINUTE`/min |
| `GET` | `/api/fact-check/{fact_check_id}` | Returns one saved result, or 404 | 30/min |
| `GET` | `/api/fact-checks?limit=10&skip=0` | Lists saved results newest first. `limit` is capped at 50 and text previews are cut to 200 characters | 20/min |
| `GET` | `/api/docs`, `/api/redoc` | OpenAPI UI (only when `ENVIRONMENT=development`) | none |

Response shape of `POST /api/fact-check`, taken from the Pydantic models in `server.py`:

```text
{
  id, original_text, title,
  facts: [
    {
      sentence,
      status:            "verified" | "inaccurate" | "outdated" | "unverifiable",
      confidence:        float 0..1,
      evidence:          [ { title, url, snippet, source, relevance_score, date } ],
      contradictory_evidence: [ same shape ],
      explanation,
      sources_count
    }
  ],
  overall_confidence, processing_time, timestamp,
  sources_count, facts_analyzed, status
}
```

## Testing

- **CI** (`.github/workflows/ci.yml`, on pushes to `main` and on pull requests, read-only permissions):
  - *Backend*: byte-compiles all Python sources, installs SQLAlchemy, and creates the full schema on in-memory SQLite to check that the ORM models are valid.
  - *Frontend*: `yarn install --frozen-lockfile` and `yarn build`.
- **Manual API smoke test**: `backend_test.py` makes 8 HTTP checks against a running backend: health, a fact check, validation failures, get by ID, a 404, and the list endpoint. It needs `requests`. Its default `base_url` points at the original hosted preview environment, so to test a local server, change `base_url` in `FactProofAPITester.__init__` to `http://localhost:8001` and run `python backend_test.py`. Live search and LLM keys are needed for meaningful results.
- There are no unit tests yet. `tests/` is an empty package.

## Design decisions and tradeoffs

- **Retrieval before generation.** The LLM is not asked about a claim in isolation. Each prompt includes the top supporting and contradicting snippets from live search (or "None found"), and the UI returns the same sources so a person can check the verdict.
- **Searching for contradictions as well as support.** Debunking-oriented queries run alongside the supporting ones and are kept separate. This counters the confirmation bias you get from searching only for the claim's own wording.
- **Constrained, defensively parsed LLM output plus a fallback.** Four fixed labels, JSON-only instructions, label whitelisting, and confidence clamping keep model output from breaking the response. The rule-based fallback means the endpoint still returns a result, at lower quality, when the LLM is missing or fails.
- **Heuristic claim extraction.** Regex and keyword filters are cheap and deterministic, and need no model call. The cost is recall: claims without numbers or the listed keywords are skipped. The 8-claim cap limits API cost and latency per request.
- **Synchronous pipeline.** Searches for one claim run concurrently, but claims are processed one after another inside the HTTP request, with no job queue. This keeps the design simple, but latency grows with the number of claims.
- **SQLite with a JSON column.** All claims and evidence for a check are stored as one JSON document on the `fact_checks` row. This is a single-file database with no migrations, and `DATABASE_URL` can point SQLAlchemy at another database.

## Known limitations

- `requirements.txt` cannot be installed as-is (see the install note above), and most dependencies have no upper version bound. It also lists packages that `server.py` and `database.py` never import: `spacy`, `celery`, `redis`, `alembic`, `python-jose`, `passlib`, `beautifulsoup4`, `lxml`, `aiosqlite`, `python-multipart`, and `langchain-community` (only `langchain.text_splitter` is used). `requests` is used only by `backend_test.py`, and `pytest` and `pytest-asyncio` are listed although there are no tests yet.
- Confidence values are what the LLM reports about itself, or fixed constants in the fallback. They are not calibrated against labeled data. `relevance_score` is a fixed value per provider (0.85 for SerpAPI, 0.80 for Brave), not a computed score.
- There is no authentication. Anyone who can reach the API can list saved results and fetch them by ID. The request-logging middleware stores each client's IP address and user agent in `api_usage`.
- The `fact_analyses` table is defined, but rows are never written to it. Per-claim data lives only in `fact_checks.facts_data`.
- The file picker accepts `.doc` and `.docx`, but every file is read as plain text, so only `.txt` and `.md` uploads work as intended.
- The hero section of the UI shows fixed numbers (an accuracy rate and usage counts) that are hard-coded in `App.js` and not calculated from any data. `public/index.html` still has the app generator's page title, its badge, and its analytics snippet.
- In non-development environments, set `CORS_ORIGINS` explicitly. The built-in default is a wildcard-subdomain string, and Starlette's `allow_origins` matches entries literally rather than expanding the wildcard.
- `backend_test.py` predates some changes. For example, it expects a 422 for an 8,000-character input, but the limit is now 10,000 characters.

**Possible next steps:** remove the hard-coded UI statistics and the generator template leftovers; make the backend installable from public packages; add pytest coverage for claim extraction, response parsing, and the fallback, with mocked search and LLM clients; measure the extraction and verdict quality on a labeled claim set; and move long documents to background processing.
