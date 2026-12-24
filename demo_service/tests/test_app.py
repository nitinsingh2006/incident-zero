from fastapi.testclient import TestClient

from demo_service.app import app

client = TestClient(app)


def test_health():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_checkout_valid():
    res = client.post(
        "/checkout",
        json={"item_id": "headphones", "quantity": 2, "split_between": 2, "coupon_code": "STUDENT10"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 4500.0
    assert data["per_person"] == 2250.0


def test_checkout_no_coupon():
    res = client.post(
        "/checkout",
        json={"item_id": "keyboard", "quantity": 1, "split_between": 1},
    )
    assert res.status_code == 200
    assert res.json()["total"] == 3200.0
