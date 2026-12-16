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


def test_create_product_rejects_missing_required_fields():
    response = client.post("/api/catalog/products", json={})

    assert response.status_code == 422
