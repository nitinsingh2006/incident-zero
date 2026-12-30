# IncidentZero — Autonomous Self-Healing SRE Agent

**IncidentZero** is a FastAPI-based self-healing SRE control plane for Python/FastAPI microservices.  
It monitors service traffic, detects anomalies using per-endpoint Machine Learning, diagnoses root causes with Gemini (or offline mock mode), verifies patches in an isolated Docker sandbox, and opens a GitHub Pull Request for human approval.

> **Project Links:**  
> - **Repository:** [github.com/nitinsingh2006/incident-zero](https://github.com/nitinsingh2006/incident-zero)  
> - **Project Report:** [REPORT.md](https://github.com/nitinsingh2006/incident-zero/blob/main/REPORT.md)  
> - **Live Verified Automated PR:** [Pull Request #2](https://github.com/nitinsingh2006/incident-zero/pull/2)  
> - **CI Pipeline:** [GitHub Actions](https://github.com/nitinsingh2006/incident-zero/actions)

---

## How It Works

```mermaid
flowchart LR
    A["Service Middleware / /ingest"] --> B["Per-Endpoint ML Detector (Threshold -> IsolationForest)"]
    B -- "Healthy" --> C["Persist to SQLite (Zero LLM Cost)"]
    B -- "Repeat Error (Cooldown)" --> D["Suppressed (Zero LLM Cost)"]
    B -- "Slow 2xx Request" --> E["RCA Only -> needs_review"]
    B -- "New Failure" --> F["Traceback File Router + RCA Agent (gemini-3.5-flash-lite / Mock)"]
    F -- "No Fix / No-Op Patch" --> G["no_fix_available / patch_rejected"]
    F -- "Code Patch" --> H["Docker Sandbox (--network none: pytest + Replay)"]
    H -- "Failed" --> I["verification_failed"]
    H -- "Passed" --> J["GitHub PR Client (pr_opened / pr_failed / verified_dry_run)"]
```

---

## Verified Features

- **Per-Endpoint ML Anomaly Detection (`scikit-learn`):** Uses a `500ms` latency threshold during warm-up (`20` healthy samples per endpoint) and then trains a per-endpoint `IsolationForest` on real traffic.
- **Duplicate Protection (Cooldown):** Suppresses repeated identical error signatures within `COOLDOWN_SECONDS` (default `60s`).
- **Real Exception Middleware ([`middleware.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/middleware.py)):** Captures actual latency, exception types, and `traceback.format_exc()` in a background thread without blocking responses.
- **Safe Traceback File Routing:** Picks the innermost traceback file inside `TARGET_SERVICE_DIR` (preventing path traversal or editing files outside the configured service).
- **Root-Cause & Patch Agent ([`agent.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/agent.py)):** Uses `gemini-3.5-flash-lite` with Pydantic structured output. Surfaces `fallback_reason` if Gemini fails, and returns `no_fix_available` with `0.0` confidence for unknown errors in mock mode.
- **Pipeline Guards:** Slow `2xx` requests become `needs_review` (RCA only, no code patch). No-op patches are rejected (`patch_rejected`).
- **Isolated Sandbox ([`sandbox.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/sandbox.py)):**
  - Runs **both** `pytest` and HTTP request replay inside [`Dockerfile.sandbox`](https://github.com/nitinsingh2006/incident-zero/blob/main/Dockerfile.sandbox) (`--network none`, `--cap-drop ALL`, memory/CPU limits, timeouts, no secrets).
  - **Refuses to execute LLM-generated (`gemini`) patches if Docker is unavailable.**
  - Offline mock demos can run in a clean-environment subprocess (with secrets stripped).
- **Security Controls:** `/ingest` requires an `X-API-Key` header matching `INGEST_API_KEY`, and `/demo/*` endpoints can be disabled via `ENABLE_DEMO_ENDPOINTS=false`.
- **GitHub PR Automation ([`github_pr.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/github_pr.py)):** Reuses existing branches/open PRs and marks API errors as `pr_failed`.
- **SQLite Persistence & Live Dashboard ([`storage.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/storage.py)):** Stores all incidents in SQLite (`incident_zero.db`) and displays RCA, unified diff, `pytest` output, fallback reasons, and status badges.

---

## Project Structure

```text
incident-zero/
├── src/incident_zero/
│   ├── main.py             # FastAPI control plane, API key & demo flags
│   ├── middleware.py       # Real exception, traceback, and latency capture
│   ├── detector.py         # Per-endpoint warm-up threshold + IsolationForest + cooldown
│   ├── agent.py            # Gemini (gemini-3.5-flash-lite) + honest mock fallback
│   ├── sandbox.py          # Docker (--network none) & clean-env subprocess verifier
│   ├── github_pr.py        # GitHub branch/PR automation with error handling
│   ├── pipeline.py         # Orchestrator + traceback routing + unified diff
│   ├── storage.py          # SQLite persistence
│   ├── models.py           # Pydantic schemas
│   ├── config.py           # Settings loaded from .env
│   └── static/index.html   # Live SRE Dashboard UI
├── demo_service/           # Sample FastAPI Checkout API (bugs in app.py and pricing.py)
├── tests/                  # 33-test pytest suite
├── Dockerfile              # Control plane container (does not force MOCK_MODE)
├── Dockerfile.sandbox      # Prebuilt offline sandbox image (fastapi, httpx, pytest)
├── docker-compose.yml      # Works with or without .env
├── REPORT.md               # Full project report with team details & architecture
└── .github/workflows/ci.yml
```

---

## How to Run Locally

```bash
cd ~/incident-zero
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Optional: configure GEMINI_API_KEY, GITHUB_TOKEN, GITHUB_REPO, INGEST_API_KEY
cp .env.example .env

# Build prebuilt Docker sandbox image
docker build -f Dockerfile.sandbox -t incident-zero-sandbox:latest .

# Start control plane
PYTHONPATH=src:. uvicorn incident_zero.main:app --reload
```

Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)** in your browser.

### Run Tests & Docker Compose

```bash
# Run full test suite (33 tests)
pytest -v

# Or run with Docker Compose (works without .env)
docker compose up --build
```

---

## Known Limitations

- Targets Python/FastAPI services with `pytest` suites.
- SQLite is single-node; multi-replica deployments should switch to PostgreSQL + Redis.
- Executing real LLM-generated patches requires a running Docker daemon (`USE_DOCKER_SANDBOX=true`).
