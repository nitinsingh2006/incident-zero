from incident_zero.detector import AnomalyDetector
from incident_zero.models import LogEvent


def test_warmup_threshold_before_isolation_forest_is_trained():
    detector = AnomalyDetector(cooldown_seconds=60, warmup_samples=5, latency_threshold_ms=500.0)

    normal = detector.evaluate(LogEvent(endpoint="/api", method="GET", status_code=200, latency_ms=120.0))
    assert normal.is_anomaly is False

    slow = detector.evaluate(LogEvent(endpoint="/api", method="GET", status_code=200, latency_ms=800.0))
    assert slow.is_anomaly is True
    assert "threshold" in slow.reason.lower()
    assert "/api" not in detector._endpoint_models


def test_per_endpoint_isolation_forest_learns_different_baselines():
    detector = AnomalyDetector(cooldown_seconds=60, warmup_samples=10, latency_threshold_ms=500.0)

    # Train /fast on ~20ms traffic
    for i in range(10):
        res = detector.evaluate(LogEvent(endpoint="/fast", method="GET", status_code=200, latency_ms=18.0 + (i % 5)))
        assert res.is_anomaly is False

    # Train /report on ~300ms traffic
    for i in range(10):
        res = detector.evaluate(LogEvent(endpoint="/report", method="GET", status_code=200, latency_ms=290.0 + (i * 2)))
        assert res.is_anomaly is False

    assert "/fast" in detector._endpoint_models
    assert "/report" in detector._endpoint_models

    # 200ms is normal for /report, but an outlier for /fast
    fast_outlier = detector.evaluate(LogEvent(endpoint="/fast", method="GET", status_code=200, latency_ms=200.0))
    assert fast_outlier.is_anomaly is True
    assert "IsolationForest" in fast_outlier.reason

    report_normal = detector.evaluate(LogEvent(endpoint="/report", method="GET", status_code=200, latency_ms=300.0))
    assert report_normal.is_anomaly is False
