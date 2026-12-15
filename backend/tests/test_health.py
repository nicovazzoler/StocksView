from fastapi.testclient import TestClient

from app.main import create_app


def test_health_responde_ok():
    client = TestClient(create_app())
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_sirve_el_frontend_en_la_raiz():
    client = TestClient(create_app())
    response = client.get("/")
    assert response.status_code == 200
    assert "StocksView" in response.text
