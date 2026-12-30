<div align="center">

# PROJECT REPORT

## **IncidentZero: Autonomous Self-Healing SRE Agent**
### *ML Anomaly Detection · LLM Root-Cause Analysis · Sandboxed Verification · GitHub PR Automation*

---

**Submitted For:** ECS V SEM — SIG Applied AI & Machine Learning (Bootcamp Capstone)  
**Date:** December 30, 2026  

---

### Team Members

| S.No. | Name | Enrollment No. |
|---|---|---|
| 1 | **Nitin Singh** | `0818ES241039` |
| 2 | **Rohit Kumar** | `0818ES241057` |
| 3 | **Abhijeet Verma** | `0818ES241003` |

---

### Project Links
- **GitHub Repository:** https://github.com/nitinsingh2006/incident-zero
- **Live Verified Automated PR:** https://github.com/nitinsingh2006/incident-zero/pull/2

</div>

---

## 1. Problem Statement

Production web APIs suffer from unexpected runtime exceptions (such as `ZeroDivisionError` or `KeyError`) and latency spikes. Engineers must manually inspect logs, locate the faulty file from the traceback, write a fix, run tests, and open a Pull Request. Naive AI bots risk executing untrusted code on the host or burning API quota during error storms.

**Goal:** Build a self-healing SRE control plane that detects anomalies per endpoint using Machine Learning, diagnoses root causes with Gemini (with honest offline fallback), verifies patches inside an isolated sandbox, persists incidents in SQLite, and opens a GitHub Pull Request for human approval.

---

## 2. System Architecture

1. **Capture (`middleware.py` & `/ingest`):** `IncidentCaptureMiddleware` records real request latency, exceptions, and `traceback.format_exc()` in a background thread. `/ingest` is protected by `X-API-Key` (`INGEST_API_KEY`), and `/demo/*` endpoints can be disabled via `ENABLE_DEMO_ENDPOINTS=false`.
2. **Detect (`detector.py`):** Uses a `500ms` latency threshold during warm-up (`20` healthy samples per endpoint) and then trains a per-endpoint `IsolationForest` on real traffic. Duplicate error signatures within `60s` are suppressed (`deduplicated`).
3. **Route & Diagnose (`pipeline.py` & `agent.py`):**
   - Slow `2xx` requests return RCA only (`needs_review`).
   - Failures resolve the innermost traceback file restricted to `TARGET_SERVICE_DIR` (proven with bugs in both `demo_service/app.py` and `demo_service/pricing.py`).
   - Uses `gemini-3.5-flash-lite` with Pydantic structured output; if Gemini fails, surfaces `fallback_reason` and falls back to mock mode. Unknown errors in mock mode report `no_fix_available` with `0.0` confidence. No-op patches are rejected (`patch_rejected`).
4. **Verify (`sandbox.py`):** Runs both `pytest` and HTTP request replay inside `Dockerfile.sandbox` (`--network none`, `--cap-drop ALL`, timeouts, no secrets). LLM-generated patches are never executed without Docker. Mock demos run in a clean-environment subprocess.
5. **Deliver & Persist (`github_pr.py` & `storage.py`):** Reuses existing branches/PRs when present, sets `pr_failed` on GitHub API errors, and stores all `IncidentRecord` entries in SQLite (`incident_zero.db`) for the Live Dashboard (`static/index.html`).

---

## 3. Verification Results

Running `pytest -v` passes **33 tests** across:
- `tests/test_detector.py` & `tests/test_per_endpoint_ml.py` (warm-up threshold, per-endpoint `IsolationForest`, cooldown)
- `tests/test_middleware.py` (real background exception/traceback/latency capture, no hardcoded traceback)
- `tests/test_traceback_routing.py` (innermost file routing, path-traversal guard, second bug in `demo_service/pricing.py`)
- `tests/test_pipeline_guards.py` & `tests/test_mock_and_gemini.py` (no-op patch rejection, slow 2xx `needs_review`, `no_fix_available`, `gemini-3.5-flash-lite`, fallback reason)
- `tests/test_sandbox_security.py` (LLM code blocked without Docker, `--network none` for both pytest & replay, clean-env subprocess)
- `tests/test_security_flags.py` (`/ingest` `X-API-Key`, `ENABLE_DEMO_ENDPOINTS=false`)
- `tests/test_github_pr.py` (existing branch/PR reuse, `pr_failed` on API error)
- `tests/test_storage_and_dashboard.py` (SQLite persistence, unified diff, dashboard UI elements)
- `tests/test_docker_config.py` (no forced `MOCK_MODE`, compose without `.env`)
- `tests/test_api.py` & `demo_service/tests/test_app.py` (end-to-end API and demo service tests)
