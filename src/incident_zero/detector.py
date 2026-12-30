import hashlib
from datetime import datetime, timezone
import numpy as np
from sklearn.ensemble import IsolationForest

from incident_zero.models import AnomalyResult, LogEvent


class AnomalyDetector:
    """Real-time per-endpoint ML anomaly detector using IsolationForest + warm-up threshold."""

    def __init__(
        self,
        cooldown_seconds: int = 60,
        contamination: float | str = "auto",
        warmup_samples: int = 20,
        latency_threshold_ms: float = 500.0,
    ) -> None:
        self.cooldown_seconds = cooldown_seconds
        self.contamination = contamination
        self.warmup_samples = warmup_samples
        self.latency_threshold_ms = latency_threshold_ms
        self._last_seen: dict[str, datetime] = {}
        self._endpoint_samples: dict[str, list[list[float]]] = {}
        self._endpoint_models: dict[str, IsolationForest] = {}

    @staticmethod
    def _extract_features(event: LogEvent) -> list[float]:
        is_5xx = 1.0 if event.status_code >= 500 else 0.0
        is_4xx = 1.0 if 400 <= event.status_code < 500 else 0.0
        has_error = 1.0 if (event.error_type or event.traceback) else 0.0
        return [event.latency_ms, is_5xx, is_4xx, has_error]

    @staticmethod
    def build_signature(event: LogEvent) -> str:
        raw = f"{event.method}:{event.endpoint}:{event.status_code}:{event.error_type or 'none'}"
        return hashlib.sha256(raw.encode()).hexdigest()[:12]

    def _record_and_maybe_train(self, endpoint: str, vec: list[float]) -> None:
        samples = self._endpoint_samples.setdefault(endpoint, [])
        samples.append(vec)
        if len(samples) >= self.warmup_samples and endpoint not in self._endpoint_models:
            model = IsolationForest(contamination=self.contamination, random_state=42)
            model.fit(np.array(samples, dtype=float))
            self._endpoint_models[endpoint] = model

    def evaluate(self, event: LogEvent) -> AnomalyResult:
        vec = self._extract_features(event)
        features = np.array([vec], dtype=float)
        hard_error = event.status_code >= 500 or bool(event.error_type)
        signature = self.build_signature(event)

        model = self._endpoint_models.get(event.endpoint)
        ml_flagged = False
        threshold_flagged = False
        score = 0.0

        if model is not None:
            score = float(model.decision_function(features)[0])
            ml_flagged = int(model.predict(features)[0]) == -1
        else:
            threshold_flagged = event.latency_ms > self.latency_threshold_ms

        is_anomaly = hard_error or ml_flagged or threshold_flagged

        if not is_anomaly:
            self._record_and_maybe_train(event.endpoint, vec)
            mode_msg = (
                "Traffic within per-endpoint IsolationForest baseline."
                if model is not None
                else f"Traffic within warm-up threshold ({len(self._endpoint_samples.get(event.endpoint, []))}/{self.warmup_samples})."
            )
            return AnomalyResult(
                is_anomaly=False,
                anomaly_score=round(score, 4),
                reason=mode_msg,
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
        if threshold_flagged:
            reasons.append(
                f"Latency threshold exceeded ({event.latency_ms:.1f}ms > {self.latency_threshold_ms:.1f}ms)"
            )

        return AnomalyResult(
            is_anomaly=True,
            anomaly_score=round(score, 4),
            reason=" | ".join(reasons),
            error_signature=signature,
            deduplicated=False,
        )

    def reset_cooldown(self) -> None:
        self._last_seen.clear()
