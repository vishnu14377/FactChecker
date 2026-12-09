# FactChecker (FactProof)

Paste in an article or script and get each factual claim back with a verdict, a confidence score, and links to supporting and contradicting sources. The app gathers evidence from web search APIs and uses Google Gemini to judge each claim. It is aimed at content creators, journalists, and educators.

[![CI](https://github.com/vishnu14377/FactChecker/actions/workflows/ci.yml/badge.svg)](https://github.com/vishnu14377/FactChecker/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![SQLite](https://img.shields.io/badge/SQLite-SQLAlchemy_2-003B57?logo=sqlite&logoColor=white)

## Overview

To fact-check a draft by hand, you pull out each factual statement, search for it, and decide what the results show. FactProof does a first pass of that work for you. The backend splits the submitted text into sentence-sized chunks (up to 300 characters) and keeps the chunks that look checkable, such as those with dates, percentages, large numbers, attributions, or superlatives. For each claim it sends supporting queries and debunking queries to SerpAPI (Google results) and the Brave Search API at the same time. The top snippets then go to Gemini (`gemini-2.0-flash` by default), which must answer in a fixed JSON format with one of four verdicts (`verified`, `inaccurate`, `outdated`, `unverifiable`), a confidence value, and a short explanation. If the model is unavailable or its answer cannot be parsed, a rule-based fallback scores the claim from the evidence counts instead. Results are saved in SQLite and shown in a React UI with links to the evidence for each claim and a JSON export.

## Key features

- **Claim extraction.** LangChain's `RecursiveCharacterTextSplitter` (chunks of up to 300 characters with a 50-character overlap, split preferentially on sentence punctuation and newlines) splits the text. A chunk can therefore be part of a sentence or several short sentences, and overlapping chunks can repeat text. Seven regex patterns and a keyword list then pick out chunks with checkable content: years, percentages, magnitudes, phrases like "according to" or "studies show", founding or invention verbs, trend verbs followed by numbers, and superlatives. Exact duplicates are removed and at most 8 claims are analyzed per request.
- **Evidence from two search providers.** For each claim, 4 queries (2 supporting and 2 debunking, such as `<claim> false myth debunked`) go to both SerpAPI and Brave Search. All 8 requests run concurrently with `asyncio.gather` over a shared `httpx.AsyncClient`. Results are de-duplicated by URL and capped at 5 supporting and 3 contradicting sources per claim.
- **LLM verdicts with checks on the output.** Gemini (`gemini-2.0-flash` by default, configurable with `GEMINI_MODEL`) is called through the official Google Gen AI SDK (`google-genai`, `client.aio.models.generate_content`). Each claim is a separate, stateless request that carries a fixed system instruction plus the claim and the top snippets, and the prompt requires a JSON-only reply. The code pulls the JSON out of the reply with a regex, accepts only the four allowed verdict labels, and clamps confidence to [0, 1].
- **Fallback without the LLM.** If no Gemini key is set, the call fails, or the output cannot be parsed, `_fallback_analysis` gives a verdict based on the ratio of supporting to contradicting results.
- **Overall result.** The overall confidence is the mean of the per-claim confidences. The response also includes the number of claims analyzed, the number of sources checked, and the processing time.
- **Storage and history API.** Results are saved through SQLAlchemy (SQLite by default). A saved result can be fetched by ID, and recent results can be listed with pagination.
- **Request safeguards.** Pydantic checks the input: 10 characters minimum, `MAX_TEXT_LENGTH` maximum, at least one sentence-ending punctuation mark, and a title of up to 500 characters. Other safeguards are per-IP rate limits (`slowapi`, counted in memory), GZip compression, a CORS allow-list read from `CORS_ORIGINS` (default `http://localhost:3000`) with credentials turned off, since the API uses no cookies or auth headers, and JSON error responses for 429 and 500.
- **Logging and health check.** Logging uses `structlog` with a JSON renderer. The backend does not configure a stdlib log level, so under the default root level (WARNING) only error events are printed; the `info` events, such as "Request started" and "Fact check completed", are filtered out. An HTTP middleware writes the path, method, status, and latency of every request to an `api_usage` table; it does not store the client IP address or user agent. `/api/health` shows which integrations are configured and whether the database is reachable.
- **Single-page UI.** You can paste text or upload a `.txt` or `.md` file (up to 1 MB and 10,000 characters). The file picker offers only these plain-text formats, and other file types are rejected with a message instead of being read as text. The picker is cleared after each selection, so the same file can be chosen again. Results show a confidence meter, a status badge for each claim, and expandable evidence cards with links to the sources. You can copy the results to the clipboard or download them as JSON. Validation (422) and rate-limit (429) errors appear as messages in the UI.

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
    Verdict -->|"google-genai SDK"| Gemini["Google Gemini<br/>GEMINI_MODEL, default gemini-2.0-flash"]
    Routes --> DB[("SQLite via SQLAlchemy<br/>backend/database.py")]
    MW -->|"api_usage row per request"| DB
```

| Component | Responsibility | Key files |
|-----------|----------------|-----------|
| React SPA | Input form and file upload, client-side length checks, results view, copy/export | `frontend/src/App.js`, `frontend/src/App.css` |
| FastAPI app | Routing, validation, rate limiting, CORS/GZip, request logging middleware, error handlers | `backend/server.py` |
| `FactCheckingService` | Claim extraction, evidence search, verdicts, aggregation, persistence | `backend/server.py` |
| `SearchAPIIntegration` | SerpAPI and Brave Search clients that map results to a common `SearchResult` model | `backend/server.py` |
| Persistence | SQLAlchemy engine/session, `fact_checks` and `api_usage` models | `backend/database.py` |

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
    API->>SVC: fact_check_text with text, title and db session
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
    API->>DB: Middleware inserts api_usage row without IP or user agent
    API-->>FE: 200 JSON response
    FE-->>U: Overall score, per-claim verdicts, evidence links, export
```

## Tech stack

| Layer | Technology |
|-------|------------|
| Frontend | React 19, Create React App (`react-scripts` 5) via CRACO, Tailwind CSS 3 plus custom CSS, `lucide-react` icons |
| Backend | Python, FastAPI 0.110, Uvicorn, Pydantic 2 |
| LLM | Google Gemini (`gemini-2.0-flash` by default) through the Google Gen AI SDK (`google-genai`) |
| Text processing | `RecursiveCharacterTextSplitter` from `langchain-text-splitters`, regular expressions |
| Search | SerpAPI (Google engine), Brave Search API, `httpx` async client |
| Persistence | SQLAlchemy 2 ORM, SQLite by default (`DATABASE_URL`) |
| API safeguards | `slowapi` rate limiting, FastAPI CORS and GZip middleware |
| Logging | `structlog` with JSON rendering |
| Testing | pytest with FastAPI `TestClient` (backend), Jest through `craco test` (frontend) |
| Tooling | pip, Yarn 1, GitHub Actions |

## Project structure

```text
.
├── backend/
│   ├── server.py              # FastAPI app: routes, middleware, claim extraction, search, LLM verdicts
│   ├── database.py            # SQLAlchemy engine, session dependency, ORM models
│   ├── requirements.txt       # Pinned runtime dependencies
│   ├── requirements-dev.txt   # Runtime dependencies plus pytest
│   ├── pytest.ini             # Test discovery settings
│   ├── tests/                 # pytest suite; search and Gemini are faked
│   └── .env.example           # Backend environment variable template
├── frontend/
│   ├── src/
│   │   ├── App.js             # The whole UI: input form, upload, results, export
│   │   ├── App.test.js        # Jest tests for the hero copy and file upload handling
│   │   ├── App.css            # UI styles
│   │   ├── index.js           # React entry point
│   │   └── index.css          # Tailwind directives and CSS variables
│   ├── public/index.html      # HTML template
│   ├── craco.config.js        # CRA overrides: "@" import alias, optional hot-reload disable
│   ├── tailwind.config.js     # Tailwind configuration
│   ├── package.json           # Scripts (start/build/test via CRACO) and dependencies
│   ├── README.md              # Short frontend setup notes that point back to this file
│   └── .env.example           # Frontend environment variable template
└── .github/workflows/ci.yml   # CI: backend pytest, frontend tests and build
```

## Getting started

### Prerequisites

- Python 3.12 (the version CI uses and the pinned dependencies were verified with)
- Node.js and Yarn 1.22 (CI uses Node 24; `package.json` pins `yarn@1.22.22`)
- API keys for Google Gemini, SerpAPI, and/or Brave Search. Every key is optional, but without a search key no evidence is found, and without a Gemini key the rule-based fallback is used.

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
cp .env.example .env            # then uncomment and fill in the keys you use
pip install -r requirements.txt
python server.py                # Uvicorn on 0.0.0.0:8001, auto-reload when ENVIRONMENT=development
# equivalent: uvicorn server:app --host 0.0.0.0 --port 8001 --reload
```

Start the backend from inside `backend/`. `server.py` imports `database` as a top-level module, and the default SQLite path `./factproof.db` is relative to the working directory. `server.py` loads `backend/.env` before it imports `database.py`, so every setting, including `DATABASE_URL`, can live in `.env`.

With `ENVIRONMENT=development`, interactive API docs are served at `http://localhost:8001/api/docs` and `/api/redoc`.

To run the tests (no API keys or network access to the providers are needed):

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest -q
```

### Frontend

```bash
cd frontend
cp .env.example .env            # REACT_APP_BACKEND_URL defaults to http://localhost:8001
yarn install --frozen-lockfile
yarn start                      # development server
yarn test --watchAll=false      # Jest tests (CRACO)
yarn build                      # production bundle in frontend/build
```

CI runs `yarn install --frozen-lockfile`, `yarn test --watchAll=false`, and `yarn build`.

## Configuration

Backend variables are loaded from `backend/.env` by `python-dotenv`. Frontend variables are compiled into the bundle by Create React App. Copy the `.env.example` files and never commit the real `.env` files.

| Name | Required | Purpose |
|------|----------|---------|
| `GEMINI_API_KEY` | No | Turns on Gemini verdicts. If unset or empty, every claim uses the rule-based fallback. |
| `GEMINI_MODEL` | No | Gemini model ID sent to the Google Gen AI SDK. Defaults to `gemini-2.0-flash`. |
| `SERPAPI_API_KEY` | No* | SerpAPI (Google engine) searches. Skipped if unset or empty. |
| `BRAVE_API_KEY` | No* | Brave Search API searches. Skipped if unset or empty. |
| `DATABASE_URL` | No | SQLAlchemy URL. Defaults to `sqlite:///./factproof.db`. |
| `ENVIRONMENT` | No | Defaults to `development`, which serves `/api/docs` and `/api/redoc` and turns on auto-reload. |
| `CORS_ORIGINS` | No | Comma-separated list of allowed origins. Defaults to `http://localhost:3000` in every environment. A JSON list (the earlier format) is also accepted. |
| `MAX_TEXT_LENGTH` | No | Maximum input length in characters. Defaults to `10000`. |
| `RATE_LIMIT_PER_MINUTE` | No | Per-IP limit for `POST /api/fact-check`. Defaults to `60`. |
| `REACT_APP_BACKEND_URL` | No | Frontend: base URL of the backend. Defaults to `http://localhost:8001`. |
| `DISABLE_HOT_RELOAD` | No | Frontend: set to `true` to turn off webpack hot reload (`craco.config.js`). |

\* At least one search key is needed for any evidence to be found.

In `backend/.env.example` the API key lines are commented out. Uncomment and set only the keys for the providers you use. Empty values are treated as unset, both for the integrations and for `/api/health`.

## API reference

All routes have the `/api` prefix. Rate limits apply per client IP.

| Method | Path | Purpose | Rate limit |
|--------|------|---------|------------|
| `GET` | `/api/health` | Shows whether the Gemini, SerpAPI, and Brave keys are set, whether the database is reachable, and the total number of saved fact checks | 10/min |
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

- **Backend** (`backend/tests`, pytest with FastAPI's `TestClient`). The suite uses a temporary SQLite file and never calls SerpAPI, Brave, or Gemini: the search client and the Gen AI client are replaced with fakes, and the provider keys are blanked before `server` is imported so a local `backend/.env` cannot turn on real calls. It covers:
  - claim extraction (dates and percentages, non-factual text, the 8-claim cap, filtering and de-duplication);
  - Gemini response handling (model and system instruction sent, JSON extraction, label whitelisting, confidence clamping) and the fallback for unusable replies, API errors, and a missing key;
  - evidence search (supporting and contradicting split, URL de-duplication);
  - `POST /api/fact-check` (happy path, no-claim input, the 10,000-character limit, validation errors);
  - history endpoints (get by ID, 404, listing, previews, pagination, the 50-item cap), `/api/health`, the JSON 429 response, CORS allow-list parsing, preflight checks and the absence of `Access-Control-Allow-Credentials`, usage rows without client identifiers, database initialization without console output, and loading `DATABASE_URL` from `backend/.env`.
- **Frontend** (`frontend/src/App.test.js`, Jest through `craco test`): the page has no usage or accuracy figures and describes the search and verdict steps as the code runs them, the file picker offers only `.txt` and `.md`, Word files are rejected without being read, a `.txt` upload fills the form, content over 10,000 characters is rejected, and the picker is cleared after each selection. `FileReader` is replaced with a stub that the test completes by hand, and Jest fake timers hold the toast timers, so no test waits on a real timer.
- **CI** (`.github/workflows/ci.yml`, on pushes to `main` and on pull requests, read-only permissions): installs `backend/requirements-dev.txt` on Python 3.12 and runs pytest; installs the frontend from the lockfile, runs the Jest tests, and builds the production bundle.

## Design decisions and tradeoffs

- **Retrieval before generation.** The LLM is not asked about a claim in isolation. Each prompt includes the top supporting and contradicting snippets from live search (or "None found"), and the UI returns the same sources so a person can check the verdict.
- **Searching for contradictions as well as support.** Debunking-oriented queries run alongside the supporting ones and are kept separate. This counters the confirmation bias you get from searching only for the claim's own wording.
- **Constrained, defensively parsed LLM output plus a fallback.** Four fixed labels, JSON-only instructions, label whitelisting, and confidence clamping keep model output from breaking the response. The rule-based fallback means the endpoint still returns a result, at lower quality, when the LLM is missing or fails.
- **Heuristic claim extraction.** Regex and keyword filters are cheap and deterministic, and need no model call. The cost is recall: claims without numbers or the listed keywords are skipped. The 8-claim cap limits API cost and latency per request.
- **Synchronous pipeline.** Searches for one claim run concurrently, but claims are processed one after another inside the HTTP request, with no job queue. This keeps the design simple, but latency grows with the number of claims.
- **SQLite with a JSON column.** All claims and evidence for a check are stored as one JSON document on the `fact_checks` row, which is what the history endpoints return; there is no separate per-claim table. This is a single-file database with no migrations, and `DATABASE_URL` can point SQLAlchemy at another database.

## Known limitations

- Confidence values are what the LLM reports about itself, or fixed constants in the fallback. They are not calibrated against labeled data. `relevance_score` is a fixed value per provider (0.85 for SerpAPI, 0.80 for Brave), not a computed score.
- The tests replace both search providers and Gemini with fakes, so CI does not exercise the live APIs. The default model ID `gemini-2.0-flash` has not been checked against the live Gemini API in this repository; Google retires model IDs over time, so set `GEMINI_MODEL` if the default is no longer served.
- There is no authentication. Anyone who can reach the API can list saved results and fetch them by ID, and the saved results include the full submitted text.
- Rate limits are kept in process memory per client IP, so they reset on restart and are not shared between multiple server processes.
- Claim extraction is heuristic (see "Design decisions and tradeoffs"), and chunks can contain part of a sentence or several short sentences.
- There are no schema migrations. A database file created by an earlier version keeps its unused `fact_analyses` table and the old `user_ip` and `user_agent` columns; new rows leave them empty, so delete the file or drop them by hand to remove values stored before.

**Possible next steps:** measure the extraction and verdict quality on a labeled claim set; add authentication or per-user scoping for the history endpoints; and move long documents to background processing.
