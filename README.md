# Junior Dev Agent

An AI-powered coding agent that takes a GitHub issue, analyzes it, plans a fix, writes code, runs tests, and opens a pull request — with a live streaming workspace UI.

## Stack

| Layer | Technology |
|---|---|
| Frontend | Vanilla JS ES modules, WebSocket, CSS custom properties |
| Backend API | Python · FastAPI · uvicorn · WebSocket |
| Database | SQLite (async via aiosqlite + SQLAlchemy 2) |
| ML — Issue Classifier | scikit-learn · TF-IDF + Logistic Regression |
| ML — Code Localizer | TF-IDF cosine similarity + Python AST |
| LLM (Analyze/Plan/Code/Debug/Review) | Anthropic Claude (default model `claude-sonnet-5-5`) · OpenAI · Ollama |
| Sandbox | Docker container (no network, dropped capabilities, CPU/memory/PID limits) |
| Git / PR | git via argv (no shell) · GitHub REST API |

## Project Structure

```
Junior Dev Agent/
├── frontend/               # Served as static files by FastAPI
│   ├── index.html
│   ├── css/main.css
│   └── js/
│       ├── main.js         # App entry
│       ├── store.js        # State store
│       ├── ws.js           # WebSocket client
│       └── components/     # home, workspace, header, timeline, graph, terminal, tests, changes
├── backend/
│   ├── main.py             # FastAPI app + static file serving
│   ├── config.py           # Settings (pydantic-settings / .env)
│   ├── requirements.txt
│   ├── api/
│   │   ├── routes.py       # REST: POST/GET /api/runs, GET /api/runs/{id}/events
│   │   └── ws.py           # WebSocket /ws/{run_id} + ConnectionManager
│   ├── agent/
│   │   ├── orchestrator.py # State machine: Analyze→Localize→Plan→Gate→Code⇄Verify/Debug→Review→Publish
│   │   ├── state.py        # AgentState dataclass
│   │   ├── safety.py       # URL validation, path jail, protected paths, secret scan, budgets
│   │   ├── patching.py     # Policy-checked patch application shared by Code and Debug
│   │   └── nodes/          # analyze, localize, plan, code, verify, debug, review, publish
│   ├── ml/
│   │   ├── llm.py          # LLM abstraction (OpenAI / Anthropic / Ollama)
│   │   ├── issue_classifier.py   # TF-IDF + LogReg trained on 150 labeled issues
│   │   ├── code_localizer.py     # TF-IDF similarity + Python AST symbol extraction
│   │   ├── patch.py        # apply_patch_to_file, build_hunk, diff_files
│   │   └── training/
│   │       ├── train_classifier.py
│   │       └── data/issues.jsonl  # 150 labeled GitHub issues
│   ├── sandbox/            # executor.py (Docker sandbox + host git), testcmd.py, Dockerfile
│   ├── tests/              # pytest suite (python -m pytest)
│   └── db/                 # SQLAlchemy models: Run, Event
└── scripts/
    ├── setup.sh            # One-command setup: venv + pip + train
    └── train.sh            # Retrain the classifier
```

## Quick Start

```bash
# 1. Setup (creates venv, installs deps, trains classifier)
bash scripts/setup.sh

# 2. Build the sandbox image (needs Docker)
bash scripts/build_sandbox.sh

# 3. Configure
cp backend/.env.example backend/.env
# Edit backend/.env: add your LLM API key and a repo-scoped GitHub token

# 4. Run
cd backend
source .venv/bin/activate
uvicorn main:app --reload --port 8000
```

Then open **http://localhost:8000** in your browser.

Run the tests with `cd backend && python -m pytest`. Python 3.10+ is recommended.

## Configuration (`backend/.env`)

| Variable | Description |
|---|---|
| `LLM_PROVIDER` | `openai` (default) · `anthropic` · `ollama` |
| `OPENAI_API_KEY` | Required if provider=openai |
| `ANTHROPIC_API_KEY` | Required if provider=anthropic |
| `OLLAMA_BASE_URL` | Defaults to `http://localhost:11434` |
| `GITHUB_TOKEN` | For fetching issues + opening PRs (optional) |
| `MAX_ITERATIONS` | Max code/verify/debug cycles (default 6) |
| `MAX_TOKENS_PER_RUN` / `MAX_COST_PER_RUN` / `MAX_RUN_SECONDS` | Hard budgets. The run stops and hands over to a human when one is hit |
| `MAX_DIFF_LINES` | Largest change the agent may make (default 400) |
| `MAX_CONCURRENT_RUNS` | Parallel runs allowed (default 2) |
| `SANDBOX_MODE` | `docker` (default) or `local`. `local` also needs `ALLOW_LOCAL_SANDBOX=true` |
| `API_KEY` | If set, all `/api` and `/ws` calls need it (`X-API-Key` header or `?key=` on the WebSocket) |
| `PROTECTED_PATHS` | Globs the agent may never edit (default covers `.github`, `.env*`, keys) |

## Safety model

The repository under test is untrusted code, and issue text is untrusted input.

- **Sandbox:** tests and installs run in a Docker container with `--network none` (network is enabled only for the dependency-install step), all capabilities dropped, read-only root filesystem, and CPU, memory and PID limits. No host secrets are passed in. If Docker is missing the run fails with a clear message instead of silently running on your machine.
- **No shell injection:** git runs via argument lists, never shell strings. Repo URLs must be plain `https://github.com/owner/repo`.
- **Token handling:** the GitHub token is sent as an HTTP header for clone and push, so it is never written to `.git/config` or the terminal log. Use a fine-grained token limited to one repo.
- **Patch policy:** model-written patches cannot escape the repo (including via symlinks), touch protected paths, delete assertions or add skips to existing tests.
- **Prompt injection:** issue and file text is wrapped as untrusted data in every prompt.
- **Honest stops:** if tests still fail after `MAX_ITERATIONS`, or a budget is hit, the run ends as `needs_human` and **no PR is opened**. PRs with reviewer concerns, secret-scan hits or low confidence are opened as drafts.
- **Access control:** set `API_KEY` before exposing the server beyond localhost. CORS is limited to `ALLOWED_ORIGINS`.

## Agent Workflow

```
Analyze → Localize → Plan → [Human Gate] → Code → Verify
                                                    ↓ fail
                                               Debug → Verify (loop up to MAX_ITERATIONS)
                                                    ↓ still failing: stop, status needs_human, no PR
                                                    ↓ pass
                                               Review → Publish (PR, or draft PR if concerns)
```

## ML Models

### Issue Classifier
- **Model**: TF-IDF (bigrams, 10k features) + Logistic Regression
- **Labels**: bug · feature · refactor · documentation · test · performance · security
- **Training data**: 150 labeled real-world GitHub issue examples (`ml/training/data/issues.jsonl`)
- **Retrain**: `bash scripts/train.sh`
- **Saved to**: `ml/models/issue_classifier.pkl`

### Code Localizer
- TF-IDF cosine similarity between issue text and file content
- Filename token overlap boost
- Python AST symbol extraction (functions, classes with signatures)
- Supports: `.py .js .ts .java .go .rb .rs .cpp .c .cs .php`
- Files over 500 KB are skipped; reference lookup is a whole-word text search, not a true call graph

### LLM Tasks
| Node | Prompt task |
|---|---|
| Analyze | Extract acceptance criteria from issue |
| Plan | Generate step-by-step fix plan |
| Code | Generate `{search, replace}` patches |
| Debug | Root-cause failing tests, generate fix patches |
| Review | Review diff for correctness and security |

## Known limits and next steps

- Test running is parsed in detail for pytest only. `npm test`, `go test` and `cargo test` are detected and judged by exit code.
- The agent edits with search/replace patches over the top 3 files (first 6 KB each). Large multi-file changes need a better context packer.
- Runs are in-process: a server restart marks in-flight runs `interrupted`. Use a job queue (Celery, Temporal) to make them durable.
- No reproduction-first mode yet (write a failing test before the fix). It would make "fixed" objectively checkable.

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/health` | Health check + ML model status (no auth) |
| `POST` | `/api/ml/classify` | Classify an issue with TF-IDF + LogReg |
| `POST` | `/api/ml/train` | Retrain the issue classifier |
| `POST` | `/api/runs` | Start a new agent run |
| `GET` | `/api/runs` | List recent runs |
| `GET` | `/api/runs/{id}` | Get run details |
| `GET` | `/api/runs/{id}/events` | Get all events |
| `POST` | `/api/runs/{id}/approve` | Approve the plan gate |
| `POST` | `/api/runs/{id}/steer` | Send steering guidance |
| `DELETE` | `/api/runs/{id}` | Cancel a run |
| `WS` | `/ws/{id}` | Live event stream |

### WebSocket Messages

**Server → Client** (events):
```json
{ "node": "analyze", "kind": "ai", "text": "...", "term_lines": [["d","$ cmd"],["g","output"]], "tests": null, "hunk": null }
```

**Client → Server**:
```json
{ "type": "approve" }
{ "type": "pause" }   /   { "type": "resume" }
{ "type": "steer", "text": "reuse the existing Money class" }
{ "type": "cancel" }
```
# junior-dev-repo
