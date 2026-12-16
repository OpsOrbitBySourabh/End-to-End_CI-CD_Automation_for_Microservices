import os

os.environ["PGPASSWORD"] = "unit-test-not-used"

from fastapi.testclient import TestClient

from src.main import app

app.router.on_startup.clear()
client = TestClient(app)


def test_health_check():
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_notification_rejects_unsupported_channel():
    response = client.post(
        "/api/notifications",
        json={"order_id": 1, "event_type": "order-created", "channel": "push"},
    )

    assert response.status_code == 422
