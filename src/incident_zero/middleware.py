import json
import threading
import time
import traceback
from collections.abc import Callable
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response
from starlette.types import ASGIApp

from incident_zero.models import LogEvent


class IncidentCaptureMiddleware(BaseHTTPMiddleware):
    """FastAPI middleware that captures latency, real exceptions, and tracebacks in the background."""

    def __init__(self, app: ASGIApp, on_event: Callable[[LogEvent], Any]) -> None:
        super().__init__(app)
        self.on_event = on_event

    async def dispatch(self, request: Request, call_next: Callable[[Request], Any]) -> Response:
        payload: dict[str, Any] | None = None
        if request.method in {"POST", "PUT", "PATCH"}:
            try:
                raw_body = await request.body()
                if raw_body:
                    parsed = json.loads(raw_body)
                    if isinstance(parsed, dict):
                        payload = parsed
            except Exception:
                payload = None

        start = time.perf_counter()
        try:
            response = await call_next(request)
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            event = LogEvent(
                endpoint=request.url.path,
                method=request.method,
                status_code=response.status_code,
                latency_ms=latency_ms,
                request_payload=payload,
            )
            self._dispatch_background(event)
            return response
        except Exception as exc:
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            event = LogEvent(
                endpoint=request.url.path,
                method=request.method,
                status_code=500,
                latency_ms=latency_ms,
                error_type=type(exc).__name__,
                traceback=traceback.format_exc(),
                request_payload=payload,
            )
            self._dispatch_background(event)
            return JSONResponse({"detail": "Internal Server Error"}, status_code=500)

    def _dispatch_background(self, event: LogEvent) -> None:
        thread = threading.Thread(target=self.on_event, args=(event,), daemon=True)
        thread.start()
