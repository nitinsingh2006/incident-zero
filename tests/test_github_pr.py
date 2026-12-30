from pathlib import Path
from unittest.mock import MagicMock

import httpx

from incident_zero.config import settings
from incident_zero.detector import AnomalyDetector
from incident_zero.github_pr import GitHubPRClient
from incident_zero.models import LogEvent, PatchProposal, RCAReport, VerificationResult
from incident_zero.pipeline import IncidentPipeline


def _sample_proposal_and_ver():
    proposal = PatchProposal(
        file_path=settings.target_file_rel,
        updated_content="fixed = True\n",
        rca=RCAReport(
            root_cause="ZeroDivisionError",
            severity="high",
            affected_file=settings.target_file_rel,
            fix_summary="Validate split_between",
            confidence=0.92,
        ),
        mode="mock",
    )
    ver = VerificationResult(
        passed=True,
        sandbox_mode="subprocess",
        pytest_passed=True,
        pytest_output="3 passed",
        replay_status_code=400,
        replay_passed=True,
    )
    return proposal, ver


def test_existing_branch_reused_and_existing_pr_returned(monkeypatch):
    proposal, ver = _sample_proposal_and_ver()

    class FakeResp:
        def __init__(self, status_code: int, data: object):
            self.status_code = status_code
            self._data = data

        def json(self):
            return self._data

        def raise_for_status(self):
            if self.status_code >= 400:
                req = httpx.Request("GET", "https://api.github.com/test")
                resp = httpx.Response(self.status_code, request=req)
                raise httpx.HTTPStatusError("err", request=req, response=resp)

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, **kwargs):
            if "/git/ref/heads/" in url:
                return FakeResp(200, {"object": {"sha": "abc123"}})
            if "/pulls" in url:
                return FakeResp(200, [{"html_url": "https://github.com/o/r/pull/99"}])
            if "/contents/" in url:
                return FakeResp(200, {"sha": "file-sha"})
            return FakeResp(404, {})

        def post(self, url, **kwargs):
            if "/git/refs" in url:
                return FakeResp(422, {"message": "Reference already exists"})
            return FakeResp(201, {"html_url": "https://github.com/o/r/pull/100"})

        def put(self, url, **kwargs):
            return FakeResp(200, {})

    monkeypatch.setattr(httpx, "Client", FakeClient)

    client = GitHubPRClient(token="tok", repo="o/r")
    res = client.create_fix_pr("sig123", proposal, ver)
    assert res.status == "opened"
    assert res.pr_url == "https://github.com/o/r/pull/99"


def test_github_api_error_sets_pr_failed_status_in_pipeline(monkeypatch):
    class FailingClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url, **kwargs):
            req = httpx.Request("GET", "https://api.github.com/test")
            resp = httpx.Response(401, request=req)
            raise httpx.HTTPStatusError("401 Unauthorized", request=req, response=resp)

    monkeypatch.setattr(httpx, "Client", FailingClient)

    pipeline = IncidentPipeline(
        detector=AnomalyDetector(cooldown_seconds=60),
        pr_client=GitHubPRClient(token="bad-tok", repo="o/r"),
        project_root=Path(settings.project_root),
    )
    event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=500,
        latency_ms=200.0,
        error_type="ZeroDivisionError",
        traceback="ZeroDivisionError: float division by zero",
        request_payload={"item_id": "laptop", "quantity": 1, "split_between": 0},
    )
    record = pipeline.process_event(event)
    assert record.pr is not None
    assert record.pr.status == "error"
    assert record.status == "pr_failed"
