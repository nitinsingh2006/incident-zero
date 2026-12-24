# Project Report: IncidentZero

**Project Title:** IncidentZero — Autonomous Self-Healing SRE Agent  
**Author:** Nitin Singh  
**Course:** Applied AI and Machine Learning (4-Day Bootcamp Capstone)  

---

## 1. Problem Statement

Modern web applications run 24/7, and even small bugs (like dividing by zero or missing input checks) can crash an API with `500 Internal Server Error`.  
Normally, developers must manually read logs, find the bug, write a fix, run tests, and create a Pull Request. This wastes engineering time and increases downtime.

**Goal:** Build an automated system that detects runtime failures, finds the root cause using AI, proves the fix works in an isolated sandbox, and prepares a safe GitHub Pull Request for human approval.

---

## 2. Solution Overview

**IncidentZero** monitors incoming API traffic and handles failures in 4 automated steps:

1. **Detect (Machine Learning):** Every incoming log event is checked by an `IsolationForest` model (`scikit-learn`). Healthy requests are logged with zero LLM cost. Duplicate errors within a 60-second cooldown window are suppressed.
2. **Diagnose (Generative AI):** For new anomalies, an AI agent (Google Gemini, with automatic offline Mock Mode fallback) reads the error traceback and source code to generate a structured Root Cause Analysis (RCA) and code patch.
3. **Verify (Isolated Sandbox):** The proposed patch is copied into a clean temporary directory (or Docker container). The system runs the existing `pytest` suite and replays the exact failing HTTP request to verify the bug is fixed.
4. **Deliver (Human-in-the-Loop PR):** Only after all tests pass does IncidentZero open a GitHub Pull Request containing the RCA, test results, and code diff.

---

## 3. System Architecture

```mermaid
flowchart TD
    A["Demo Microservice (/checkout)"] -->|LogEvent| B["FastAPI Control Plane (/ingest)"]
    B --> C["ML Anomaly Detector (IsolationForest)"]
    C -->|Healthy| D["Store Metrics"]
    C -->|Duplicate in 60s| E["Suppress (Cost Control)"]
    C -->|New Anomaly| F["Root-Cause Agent (Gemini / Mock)"]
    F --> G["Sandbox Verifier (pytest + Replay)"]
    G -->|Failed| H["Reject Patch"]
    G -->|Passed| I["GitHub PR Client (Human Approval)"]
```

---

## 4. AI & Engineering Concepts Applied

This project combines all 4 days of the Applied AI & ML bootcamp:

| Bootcamp Day | Concepts Used in IncidentZero |
|---|---|
| **Day 1: AI & ML Foundations** | `scikit-learn` (`IsolationForest`) trained on baseline latency and status-code features; `numpy` feature extraction. |
| **Day 2: Modern AI & Responsible AI** | Google Gemini LLM integration (`google-genai`), structured JSON output, cost control via ML pre-filtering, and safe Human-in-the-Loop guardrails. |
| **Day 3: AI App Engineering** | Modular FastAPI backend, strict `pydantic` data validation, automated Mock Mode fallback, and clean agent orchestration. |
| **Day 4: Deploy, Test & Monitor** | 10 automated `pytest` tests, `Dockerfile`, `docker-compose.yml`, GitHub Actions CI (`.github/workflows/ci.yml`), `/health` & `/metrics` endpoints, and a live web dashboard. |

---

## 5. Testing & Verification Results

All core components are tested automatically via `pytest`:

- **Detector Tests (`tests/test_detector.py`):** Verifies healthy traffic passes, `500` errors trigger alerts, latency outliers are caught by `IsolationForest`, and duplicate errors are suppressed during cooldown.
- **Agent & Sandbox Tests (`tests/test_agent_and_sandbox.py`):** Verifies the agent fixes a real `ZeroDivisionError` in `demo_service/app.py`, passes all existing tests, changes the replayed request from HTTP `500` to HTTP `400`, and rejects invalid syntax patches.
- **API End-to-End Tests (`tests/test_api.py`):** Verifies `/health`, `/metrics`, `/demo/trigger-healthy`, and `/demo/trigger-bug`.
- **Target Microservice Tests (`demo_service/tests/test_app.py`):** Ensures existing valid endpoints continue working without regression.

**Test Run Result:** `10 passed` in offline mock mode (repeatable, fast, and free in CI).

---

## 6. Live Demo Walkthrough

1. Start the server and open `http://localhost:8000`.
2. Show `/health` and the Live SRE Dashboard (all counters at `0`).
3. Click **Simulate Healthy Request** → ML detector marks it `healthy` (no LLM call).
4. Click **Trigger Production Bug** → triggers `ZeroDivisionError` (`split_between=0`) → ML flags anomaly → Agent generates RCA & fix → Sandbox runs `pytest` + replays request (`HTTP 400 FIXED`) → PR preview/PR created.
5. Click **Trigger Production Bug** a second time → shows `deduplicated` status (proving cost-control cooldown).
6. Show green CI checks on GitHub Actions.

---

## 7. Limitations & Future Improvements

- **Current Scope:** Designed for single-service Python/FastAPI repositories using `pytest`.
- **In-Memory State:** Incident records and cooldown timers reset on server restart; a production version would use PostgreSQL and Redis.
- **Future Work:** Add multi-language support, Slack/Discord alert notifications, and full Kubernetes/OpenTelemetry log ingestion.
