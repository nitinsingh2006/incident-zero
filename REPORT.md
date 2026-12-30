# IncidentZero — Autonomous Self-Healing SRE Agent

**Project Report | ECS V SEM — SIG Applied AI & Machine Learning**  
**Date:** December 30, 2026

> **Quick Links:**  
> - **GitHub Repository:** [github.com/nitinsingh2006/incident-zero](https://github.com/nitinsingh2006/incident-zero)  
> - **Live Automated Pull Request:** [Pull Request #2 (Sandbox-Verified Fix)](https://github.com/nitinsingh2006/incident-zero/pull/2)  
> - **GitHub Actions CI:** [CI Test Runs](https://github.com/nitinsingh2006/incident-zero/actions)

---

### Team Members

| S.No. | Name | Enrollment No. |
| :---: | :--- | :--- |
| 1 | **Nitin Singh** | `0818ES241039` |
| 2 | **Rohit Kumar** | `0818ES241057` |
| 3 | **Abhijeet Verma** | `0818ES241003` |

---

## 1. Executive Summary & Problem Statement

Modern backend APIs run 24/7, and even minor unhandled edge cases (such as `ZeroDivisionError` or `KeyError`) or latency spikes cause `500 Internal Server Error` outages. Traditionally, an engineer must manually inspect logs, trace the failing file, write a patch, run regression tests, and open a Pull Request. Conversely, naive AI bots that edit code without verification risk breaking production or burning API quota during error storms.

**Objective:** Build **IncidentZero**, a self-healing Site Reliability Engineering (SRE) control plane that:
1. **Detects** anomalies per endpoint using Machine Learning (`IsolationForest`) with zero LLM cost on healthy traffic.
2. **Diagnoses** root causes using Google Gemini (`gemini-3.5-flash-lite`) with structured Pydantic output and honest offline fallback.
3. **Verifies** every proposed patch inside an isolated Docker sandbox (`--network none`, `pytest` + live HTTP replay).
4. **Delivers** a human-in-the-loop GitHub Pull Request with full Root Cause Analysis (RCA), unified diff, and test proof.

---

## 2. System Architecture

```mermaid
flowchart TD
    A["FastAPI Service (IncidentCaptureMiddleware)"] -->|"LogEvent (Latency + Traceback)"| B["Control Plane (/ingest with X-API-Key)"]
    B --> C["Per-Endpoint ML Detector"]
    C -->|"Healthy (2xx)"| D["Persist to SQLite (Zero LLM Cost)"]
    C -->|"Repeat Error (<60s)"| E["Suppressed (Cooldown)"]
    C -->|"Slow 2xx Request"| F["RCA Only -> needs_review"]
    C -->|"New 5xx / Exception"| G["Traceback File Router + RCA Agent"]
    G -->|"Unknown Error (Mock) / No-Op"| H["no_fix_available / patch_rejected"]
    G -->|"Code Patch"| I["Docker Sandbox (--network none)"]
    I -->|"pytest or Replay Failed"| J["verification_failed"]
    I -->|"pytest + Replay Passed"| K["GitHub PR Client"]
    K -->|"Success"| L["pr_opened (Human Review)"]
    K -->|"API Error"| M["pr_failed"]
```

---

## 3. Core Components & Engineering Guardrails

| Component | Source File | Responsibility |
| :--- | :--- | :--- |
| **Middleware Capture** | [`middleware.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/middleware.py) | Captures real request latency, exceptions, and `traceback.format_exc()` in a background thread. |
| **ML Anomaly Detector** | [`detector.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/detector.py) | Uses a `500ms` warm-up threshold (`20` healthy samples/endpoint), then trains a per-endpoint `IsolationForest` on real traffic + `60s` cooldown. |
| **RCA & Patch Agent** | [`agent.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/agent.py) | Calls `gemini-3.5-flash-lite` with Pydantic schemas; surfaces `fallback_reason` on failure; returns `no_fix_available` (`0.0` confidence) for unknown errors in mock mode. |
| **Isolated Sandbox** | [`sandbox.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/sandbox.py) | Runs both `pytest` and HTTP replay inside [`Dockerfile.sandbox`](https://github.com/nitinsingh2006/incident-zero/blob/main/Dockerfile.sandbox) (`--network none`, `--cap-drop ALL`, timeouts, no secrets). Blocks LLM code if Docker is unavailable. |
| **Pipeline & Routing** | [`pipeline.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/pipeline.py) | Resolves the innermost traceback file restricted to `TARGET_SERVICE_DIR`, generates unified diffs, and enforces `needs_review` & `patch_rejected` guards. |
| **GitHub PR Client** | [`github_pr.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/github_pr.py) | Reuses existing branches/open PRs, marks API errors as `pr_failed`, and attaches RCA + verification proof to every PR. |
| **SQLite & Dashboard** | [`storage.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/storage.py) & [`index.html`](https://github.com/nitinsingh2006/incident-zero/blob/main/src/incident_zero/static/index.html) | Persists all `IncidentRecord` entries in SQLite (`incident_zero.db`) and renders RCA, unified diff, `pytest` output, and status badges. |

---

## 4. Bootcamp Curriculum Alignment (Days 1–4)

| Bootcamp Day | Concepts Applied in IncidentZero |
| :--- | :--- |
| **Day 1: AI & ML Foundations** | Per-endpoint `IsolationForest` (`scikit-learn`), `numpy` feature vectors (`latency_ms`, `is_5xx`, `is_4xx`, `has_error`). |
| **Day 2: Modern & Responsible AI** | Google Gemini (`google-genai`), structured JSON output, ML pre-filtering for cost control, and Human-in-the-Loop PR approval. |
| **Day 3: AI App Engineering** | Modular FastAPI backend, `pydantic` validation, background middleware, traceback routing, and honest offline mock fallback. |
| **Day 4: Deploy, Test & Monitor** | `33` automated `pytest` tests, `Dockerfile` + `Dockerfile.sandbox`, `docker-compose.yml`, GitHub Actions CI, `/health` & `/metrics` endpoints. |

---

## 5. Verification & Live Proof

### Automated Test Suite (`33 passed`)

| Test Module | What It Verifies |
| :--- | :--- |
| [`test_detector.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/tests/test_detector.py) & [`test_per_endpoint_ml.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/tests/test_per_endpoint_ml.py) | Warm-up threshold, per-endpoint `IsolationForest` baselines, `60s` cooldown deduplication. |
| [`test_middleware.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/tests/test_middleware.py) | Background capture of real exceptions, tracebacks, and latency (no hardcoded tracebacks). |
| [`test_traceback_routing.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/tests/test_traceback_routing.py) | Innermost file routing, path-traversal guard, and second bug in [`demo_service/pricing.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/demo_service/pricing.py). |
| [`test_pipeline_guards.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/tests/test_pipeline_guards.py) & [`test_mock_and_gemini.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/tests/test_mock_and_gemini.py) | No-op patch rejection, slow `2xx` `needs_review`, `no_fix_available`, `gemini-3.5-flash-lite`, fallback reason. |
| [`test_sandbox_security.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/tests/test_sandbox_security.py) | LLM code blocked without Docker, `--network none` for both `pytest` & replay, clean-env subprocess. |
| [`test_security_flags.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/tests/test_security_flags.py) | `/ingest` `X-API-Key` authentication and `ENABLE_DEMO_ENDPOINTS=false` toggle. |
| [`test_github_pr.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/tests/test_github_pr.py) | Existing branch/PR reuse and `pr_failed` status on GitHub API errors. |
| [`test_storage_and_dashboard.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/tests/test_storage_and_dashboard.py) & [`test_docker_config.py`](https://github.com/nitinsingh2006/incident-zero/blob/main/tests/test_docker_config.py) | SQLite persistence, unified diff, dashboard UI elements, and `.env`-free Docker Compose. |

### Live End-to-End Proof
- **Bug Triggered:** `POST /checkout` with `split_between=0` (`ZeroDivisionError` in `demo_service/app.py`).
- **Docker Sandbox:** Ran inside `incident-zero-sandbox:latest` (`--network none --cap-drop ALL`) -> `pytest` **PASSED**, HTTP Replay **400 (FIXED)**.
- **Automated Pull Request Opened:** [github.com/nitinsingh2006/incident-zero/pull/2](https://github.com/nitinsingh2006/incident-zero/pull/2).

---

## 6. Known Limitations & Future Scope

- **Language Scope:** Currently targets Python/FastAPI services with `pytest` suites.
- **Storage:** Uses single-node SQLite (`incident_zero.db`); multi-replica production deployments should use PostgreSQL and Redis.
- **Future Work:** Multi-language support, Slack/Discord alert webhooks, and Kubernetes/OpenTelemetry log ingestion.
