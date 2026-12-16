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


def test_reservation_rejects_non_positive_product_id():
    response = client.post(
        "/api/inventory/reservations",
        json={"product_id": 0, "quantity": 1},
    )

    assert response.status_code == 422
