# IncidentZero — Self-Healing SRE Agent

**IncidentZero** is a FastAPI-based self-healing SRE control plane for Python/FastAPI microservices.  
It monitors service traffic, detects anomalies using per-endpoint Machine Learning, diagnoses root causes with Gemini (or offline mock mode), verifies patches in an isolated sandbox, and opens a GitHub Pull Request for human approval.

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
    F -- "Code Patch" --> H["Sandbox Verifier (pytest + HTTP Replay)"]
    H -- "Failed" --> I["verification_failed"]
    H -- "Passed" --> J["GitHub PR Client (pr_opened / pr_failed / verified_dry_run)"]
```

---

## Verified Features

- **Per-Endpoint ML Anomaly Detection (`scikit-learn`):** Uses a latency threshold (`500ms` default) during warm-up (`20` healthy samples per endpoint) and then trains a per-endpoint `IsolationForest` on real traffic.
- **Duplicate Protection (Cooldown):** Suppresses repeated identical error signatures within `COOLDOWN_SECONDS` (default `60s`).
- **Real Exception Middleware (`IncidentCaptureMiddleware`):** Captures actual latency, exception types, and `traceback.format_exc()` in a background thread without blocking responses.
- **Safe Traceback File Routing:** Picks the innermost traceback file inside `TARGET_SERVICE_DIR` (preventing path traversal or editing files outside the configured service).
- **Root-Cause & Patch Agent (`google-genai` + `pydantic`):** Uses `gemini-3.5-flash-lite` with structured JSON output. If Gemini is unconfigured or fails, it surfaces `fallback_reason` and falls back to offline mock mode. Unknown errors in mock mode return `no_fix_available` with `0.0` confidence.
- **Pipeline Guards:** Slow `2xx` requests become `needs_review` (RCA only, no code patch). Patches that make no code changes are rejected (`patch_rejected`).
- **Isolated Sandbox (`Docker` / Clean-Env Mock Subprocess):**
  - Runs **both** `pytest` and HTTP request replay inside a prebuilt Docker image (`Dockerfile.sandbox`, `--network none`, `--cap-drop ALL`, memory/CPU limits, timeouts, no secrets).
  - **Refuses to execute LLM-generated (`gemini`) patches if Docker is unavailable.**
  - Offline mock demos can run in a clean-environment subprocess (with `GEMINI_API_KEY` and `GITHUB_TOKEN` stripped).
- **Security Controls:** `/ingest` requires an `X-API-Key` header matching `INGEST_API_KEY`, and `/demo/*` endpoints can be disabled via `ENABLE_DEMO_ENDPOINTS=false`.
- **GitHub PR Automation:** Handles existing branches/open PRs and marks API failures as `pr_failed` (never falsely reporting `verified_dry_run`).
- **SQLite Persistence & Live Dashboard:** Stores all incidents in SQLite (`incident_zero.db`) and displays RCA, unified diff, `pytest` output, fallback reasons, and status in the web UI.

---

## Project Structure

```text
incident-zero/
├── src/incident_zero/
│   ├── main.py           # FastAPI control plane, API key & demo flags
│   ├── middleware.py     # Real exception, traceback, and latency capture
│   ├── detector.py       # Per-endpoint warm-up threshold + IsolationForest + cooldown
│   ├── agent.py          # Gemini (gemini-3.5-flash-lite) + honest mock fallback
│   ├── sandbox.py        # Docker (--network none) & clean-env subprocess verifier
│   ├── github_pr.py      # GitHub branch/PR automation with error handling
│   ├── pipeline.py       # Orchestrator + traceback routing + unified diff
│   ├── storage.py        # SQLite persistence
│   ├── models.py         # Pydantic schemas
│   ├── config.py         # Settings loaded from .env
│   └── static/index.html # Live SRE Dashboard UI
├── demo_service/         # Sample FastAPI Checkout API (bugs in app.py and pricing.py)
├── tests/                # 33-test pytest suite
├── Dockerfile            # Control plane container (does not force MOCK_MODE)
├── Dockerfile.sandbox    # Prebuilt offline sandbox image (fastapi, httpx, pytest)
├── docker-compose.yml    # Works with or without .env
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

PYTHONPATH=src:. uvicorn incident_zero.main:app --reload
```

Open **http://localhost:8000** in your browser.

### Build Sandbox Image & Run Tests

```bash
# Build prebuilt sandbox image (when Docker daemon is running)
docker build -f Dockerfile.sandbox -t incident-zero-sandbox:latest .

# Run full test suite (33 tests)
pytest -v
```

### Run with Docker Compose (works without `.env`)

```bash
docker compose up --build
```

---

## Known Limitations

- Targets Python/FastAPI services with `pytest` suites.
- SQLite is single-node; multi-replica deployments should switch to PostgreSQL + Redis.
- Executing real LLM-generated patches requires a running Docker daemon (`USE_DOCKER_SANDBOX=true`).
