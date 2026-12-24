# IncidentZero — Self-Healing SRE Agent

**IncidentZero** is an AI-powered backend monitoring and auto-fixing tool for Python (FastAPI) web applications.  
When a live service crashes or slows down, IncidentZero automatically detects the problem, finds the root cause, tests a fix in a safe sandbox, and opens a GitHub Pull Request for human approval.

---

## Why This Project?

In real software teams, when a server throws a `500` error at 2:00 AM:
1. An engineer has to wake up and read the error logs.
2. Find the broken line of code.
3. Write a fix and run tests to make sure nothing else broke.
4. Open a Pull Request on GitHub.

**IncidentZero automates steps 1 to 4**, while keeping a **Human-in-the-Loop** before anything is merged into production.

---

## How It Works

```mermaid
flowchart LR
    A["App Traffic / Logs"] --> B["ML Anomaly Detector (IsolationForest)"]
    B -- "Normal Traffic" --> C["Record Metrics (Zero LLM Cost)"]
    B -- "Repeat Error (Cooldown)" --> D["Suppressed (Saves API Cost)"]
    B -- "New Bug Detected" --> E["AI Agent (Gemini + Pydantic)"]
    E --> F["Safe Sandbox (pytest + Request Replay)"]
    F -- "Tests Failed" --> G["Reject Fix"]
    F -- "Tests + Replay Passed" --> H["Open GitHub Pull Request"]
```

---

## Key Features

- **ML Anomaly Detection (`scikit-learn`):** Uses `IsolationForest` to spot slow requests and server errors without calling an LLM on healthy traffic.
- **Duplicate Protection (Cooldown):** If the same bug happens 100 times in a minute, the AI agent runs only **once** during the cooldown window.
- **Structured AI Diagnosis (`google-genai` + `pydantic`):** Produces a clear Root Cause Analysis (RCA) report, severity level, and code fix. Includes an automatic **Mock Mode** so everything works offline without an API key.
- **Safe Sandbox Testing:** Never edits live code directly. Copies the service into an isolated temporary folder (or Docker container), applies the fix, runs `pytest`, and replays the exact failing HTTP request.
- **GitHub PR Automation:** Opens a new branch and Pull Request with the RCA report and test proof.
- **Live Web Dashboard:** View live metrics, anomalies, and fixes in your browser.

---

## Project Structure

```text
incident-zero/
├── src/incident_zero/
│   ├── main.py          # FastAPI server and API endpoints
│   ├── detector.py      # IsolationForest ML detector + cooldown logic
│   ├── agent.py         # Gemini AI + offline Mock Mode RCA & patch generator
│   ├── sandbox.py       # Isolated sandbox runner (pytest + HTTP replay)
│   ├── github_pr.py     # GitHub Pull Request automation
│   ├── pipeline.py      # Connects all steps together
│   ├── models.py        # Pydantic data models
│   ├── config.py        # Settings loaded from .env
│   └── static/index.html # Live SRE Dashboard UI
├── demo_service/        # Sample FastAPI Checkout API with an edge-case bug
├── tests/               # Automated pytest test suite
├── Dockerfile           # Container setup
├── docker-compose.yml   # Easy local container run
├── REPORT.md            # Detailed project report for evaluation/demo
└── .github/workflows/ci.yml # GitHub Actions CI pipeline
```

---

## How to Run Locally

```bash
# 1. Go to the project folder
cd ~/incident-zero

# 2. Create and activate virtual environment
python -m venv .venv
source .venv/bin/activate

# 3. Install packages
pip install -r requirements.txt

# 4. (Optional) Copy .env.example to .env and add your GEMINI_API_KEY and GITHUB_TOKEN
cp .env.example .env

# 5. Start the server
PYTHONPATH=src:. uvicorn incident_zero.main:app --reload
```

Open **http://localhost:8000** in your browser and click **Trigger Production Bug** to watch the full self-healing flow in action.

### Run Tests

```bash
pytest -v
```

### Run with Docker

```bash
docker build -t incident-zero .
docker run -p 8000:8000 incident-zero
```

---

## Known Limitations

- Currently built for **Python / FastAPI** services that use `pytest`.
- Stores incident history in memory (for multi-server production, this should be moved to PostgreSQL or Redis).
- Free cloud hosting platforms block Docker-inside-Docker, so the cloud setup uses an isolated subprocess sandbox by default (`USE_DOCKER_SANDBOX=false`), while local machines can enable full Docker sandboxing (`USE_DOCKER_SANDBOX=true`).
