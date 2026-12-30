import json
import logging
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from incident_zero.config import settings
from incident_zero.models import LogEvent, PatchProposal, RCAReport

logger = logging.getLogger(__name__)


class _GeminiPatchOutput(BaseModel):
    root_cause: str
    severity: str = Field(description="One of: low, medium, high, critical")
    fix_summary: str
    confidence: float = Field(ge=0.0, le=1.0)
    updated_content: str = Field(description="The complete updated Python source file.")


class RootCauseAgent:
    """Analyzes anomalous events + source code to produce a structured RCA and code patch."""

    def __init__(self, api_key: str | None = None, model: str | None = None, mock_mode: bool | None = None) -> None:
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_model
        self.force_mock = mock_mode if mock_mode is not None else settings.effective_mock_mode

    def propose_patch(self, event: LogEvent, file_path: str, source_code: str) -> PatchProposal:
        fallback_reason: str | None = None
        if not self.force_mock and self.api_key.strip():
            try:
                return self._call_gemini(event, file_path, source_code)
            except Exception as exc:
                fallback_reason = f"Gemini failed ({exc}); fell back to offline mock mode."
                logger.warning(fallback_reason)

        proposal = self._mock_propose(event, file_path, source_code)
        if fallback_reason is not None:
            proposal.fallback_reason = fallback_reason
        return proposal

    def analyze_only(self, event: LogEvent, file_path: str, source_code: str) -> RCAReport:
        """Produce an RCA-only report without generating a code patch (for slow 2xx requests)."""
        if not self.force_mock and self.api_key.strip():
            try:
                proposal = self._call_gemini(event, file_path, source_code)
                return proposal.rca
            except Exception as exc:
                logger.warning("Gemini analyze_only failed (%s); falling back to mock RCA.", exc)

        return RCAReport(
            root_cause=(
                f"High latency ({event.latency_ms:.1f}ms) on successful {event.method} {event.endpoint} "
                f"(HTTP {event.status_code})."
            ),
            severity="medium",
            affected_file=file_path,
            fix_summary="Investigate slow execution path or downstream I/O; no automatic code patch applied.",
            confidence=0.6,
        )

    def _call_gemini(self, event: LogEvent, file_path: str, source_code: str) -> PatchProposal:
        client = genai.Client(api_key=self.api_key)
        prompt = (
            "You are a Principal SRE & Python Backend Engineer.\n"
            "Analyze the production failure below and return a minimal, safe fix.\n"
            "Rules:\n"
            "1. Preserve all existing valid behavior and tests.\n"
            "2. Return HTTPException(status_code=400 or 404) for invalid client inputs instead of crashing with 500.\n"
            "3. Return the COMPLETE updated file content.\n\n"
            f"File: {file_path}\n"
            f"Event: {event.model_dump_json(indent=2)}\n\n"
            f"Source Code:\n```python\n{source_code}\n```"
        )
        response = client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.1,
                response_mime_type="application/json",
                response_schema=_GeminiPatchOutput,
            ),
        )
        parsed = _GeminiPatchOutput.model_validate(json.loads(response.text))
        severity = parsed.severity.lower()
        if severity not in {"low", "medium", "high", "critical"}:
            severity = "high"

        return PatchProposal(
            file_path=file_path,
            updated_content=parsed.updated_content,
            rca=RCAReport(
                root_cause=parsed.root_cause,
                severity=severity,  # type: ignore[arg-type]
                affected_file=file_path,
                fix_summary=parsed.fix_summary,
                confidence=parsed.confidence,
            ),
            mode="gemini",
        )

    def _mock_propose(self, event: LogEvent, file_path: str, source_code: str) -> PatchProposal:
        """Deterministic offline RCA + patch generator for mock mode, CI, and fallback."""
        err = (event.error_type or "") + " " + (event.traceback or "")
        updated = source_code

        if "ZeroDivisionError" in err or "split_between" in err:
            if "HTTPException" not in updated:
                updated = updated.replace(
                    "from fastapi import FastAPI",
                    "from fastapi import FastAPI, HTTPException",
                )
            guard = (
                "    if payload.split_between <= 0:\n"
                '        raise HTTPException(status_code=400, detail="split_between must be >= 1")\n'
            )
            if "if payload.split_between <= 0:" not in updated:
                if "    unit_price = lookup_item_price(payload.item_id)\n" in updated:
                    updated = updated.replace(
                        "    unit_price = lookup_item_price(payload.item_id)\n",
                        guard + "    unit_price = lookup_item_price(payload.item_id)\n",
                    )
                elif "    unit_price = CATALOG[payload.item_id]\n" in updated:
                    updated = updated.replace(
                        "    unit_price = CATALOG[payload.item_id]\n",
                        guard + "    unit_price = CATALOG[payload.item_id]\n",
                    )
            root_cause = (
                "Unhandled ZeroDivisionError in /checkout when payload.split_between == 0."
            )
            fix_summary = "Validate split_between >= 1 (HTTP 400) before division."
        elif "KeyError" in err:
            if "HTTPException" not in updated:
                if "from fastapi import FastAPI" in updated:
                    updated = updated.replace(
                        "from fastapi import FastAPI",
                        "from fastapi import FastAPI, HTTPException",
                    )
                else:
                    updated = "from fastapi import HTTPException\n\n" + updated
            if "return CATALOG[item_id]" in updated and "if item_id not in CATALOG:" not in updated:
                updated = updated.replace(
                    "    return CATALOG[item_id]\n",
                    "    if item_id not in CATALOG:\n"
                    '        raise HTTPException(status_code=404, detail="Unknown item_id")\n'
                    "    return CATALOG[item_id]\n",
                )
            elif "unit_price = CATALOG[payload.item_id]" in updated and "if payload.item_id not in CATALOG:" not in updated:
                updated = updated.replace(
                    "    unit_price = CATALOG[payload.item_id]\n",
                    "    if payload.item_id not in CATALOG:\n"
                    '        raise HTTPException(status_code=404, detail="Unknown item_id")\n'
                    "    unit_price = CATALOG[payload.item_id]\n",
                )
            root_cause = "Unhandled KeyError when looking up unknown item_id in CATALOG."
            fix_summary = "Return HTTP 404 when item_id is not present in CATALOG."
        else:
            root_cause = f"Runtime failure on {event.endpoint}: {event.error_type or 'HTTP ' + str(event.status_code)}."
            fix_summary = "No fix available in offline mock mode for this error."
            return PatchProposal(
                file_path=file_path,
                updated_content=source_code,
                rca=RCAReport(
                    root_cause=root_cause,
                    severity="high",
                    affected_file=file_path,
                    fix_summary=fix_summary,
                    confidence=0.0,
                ),
                mode="mock",
                patch_available=False,
            )

        return PatchProposal(
            file_path=file_path,
            updated_content=updated,
            rca=RCAReport(
                root_cause=root_cause,
                severity="high",
                affected_file=file_path,
                fix_summary=fix_summary,
                confidence=0.92,
            ),
            mode="mock",
            patch_available=True,
        )
