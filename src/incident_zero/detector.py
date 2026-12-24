import hashlib
from datetime import datetime, timezone
import numpy as np
from sklearn.ensemble import IsolationForest

from incident_zero.models import AnomalyResult, LogEvent


class AnomalyDetector:
    """Real-time ML anomaly detector using IsolationForest + error-signature cooldown."""

    def __init__(self, cooldown_seconds: int = 60, contamination: float = 0.02) -> None:
        self.cooldown_seconds = cooldown_seconds
        self._last_seen: dict[str, datetime] = {}
        self._model = IsolationForest(contamination=contamination, random_state=42)
        self._fit_baseline()

    def _fit_baseline(self) -> None:
        """Fit on representative healthy microservice traffic (low latency, 2xx status, no error)."""
        rng = np.random.default_rng(42)
        latencies = rng.normal(loc=45.0, scale=15.0, size=300).clip(min=5.0, max=180.0)
        features = np.column_stack(
            [
                latencies,
                np.zeros(300),  # is_5xx
                np.zeros(300),  # is_4xx
                np.zeros(300),  # has_error
            ]
        )
        self._model.fit(features)

    @staticmethod
    def _extract_features(event: LogEvent) -> np.ndarray:
        is_5xx = 1.0 if event.status_code >= 500 else 0.0
        is_4xx = 1.0 if 400 <= event.status_code < 500 else 0.0
        has_error = 1.0 if (event.error_type or event.traceback) else 0.0
        return np.array([[event.latency_ms, is_5xx, is_4xx, has_error]], dtype=float)

    @staticmethod
    def build_signature(event: LogEvent) -> str:
        raw = f"{event.method}:{event.endpoint}:{event.status_code}:{event.error_type or 'none'}"
        return hashlib.sha256(raw.encode()).hexdigest()[:12]

    def evaluate(self, event: LogEvent) -> AnomalyResult:
        features = self._extract_features(event)
        score = float(self._model.decision_function(features)[0])
        ml_flagged = int(self._model.predict(features)[0]) == -1
        hard_error = event.status_code >= 500 or bool(event.error_type)

        is_anomaly = ml_flagged or hard_error
        signature = self.build_signature(event)

        if not is_anomaly:
            return AnomalyResult(
                is_anomaly=False,
                anomaly_score=round(score, 4),
                reason="Traffic within normal ML baseline.",
                error_signature=signature,
                deduplicated=False,
            )

        now = datetime.now(timezone.utc)
        last = self._last_seen.get(signature)
        if last is not None and (now - last).total_seconds() < self.cooldown_seconds:
            return AnomalyResult(
                is_anomaly=True,
                anomaly_score=round(score, 4),
                reason=f"Duplicate anomaly suppressed during {self.cooldown_seconds}s cooldown.",
                error_signature=signature,
                deduplicated=True,
            )

        self._last_seen[signature] = now
        reasons: list[str] = []
        if hard_error:
            reasons.append(f"HTTP {event.status_code} ({event.error_type or 'ServerError'})")
        if ml_flagged:
            reasons.append(f"IsolationForest outlier (score={score:.3f}, latency={event.latency_ms:.1f}ms)")

        return AnomalyResult(
            is_anomaly=True,
            anomaly_score=round(score, 4),
            reason=" | ".join(reasons),
            error_signature=signature,
            deduplicated=False,
        )

    def reset_cooldown(self) -> None:
        self._last_seen.clear()
