from incident_zero.detector import AnomalyDetector
from incident_zero.models import LogEvent


def test_healthy_traffic_not_flagged():
    detector = AnomalyDetector(cooldown_seconds=60)
    event = LogEvent(endpoint="/checkout", method="POST", status_code=200, latency_ms=42.0)
    res = detector.evaluate(event)
    assert res.is_anomaly is False
    assert res.deduplicated is False


def test_500_error_flagged_and_deduplicated_during_cooldown():
    detector = AnomalyDetector(cooldown_seconds=60)
    err_event = LogEvent(
        endpoint="/checkout",
        method="POST",
        status_code=500,
        latency_ms=350.0,
        error_type="ZeroDivisionError",
    )

    first = detector.evaluate(err_event)
    assert first.is_anomaly is True
    assert first.deduplicated is False

    second = detector.evaluate(err_event)
    assert second.is_anomaly is True
    assert second.deduplicated is True


def test_latency_outlier_flagged_by_isolation_forest():
    detector = AnomalyDetector(cooldown_seconds=60, warmup_samples=10)
    for i in range(10):
        detector.evaluate(LogEvent(endpoint="/checkout", method="POST", status_code=200, latency_ms=35.0 + (i % 5)))
    slow_event = LogEvent(endpoint="/checkout", method="POST", status_code=200, latency_ms=2500.0)
    res = detector.evaluate(slow_event)
    assert res.is_anomaly is True
    assert "IsolationForest" in res.reason
