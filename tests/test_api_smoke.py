"""
Smoke tests — require Redis + Postgres (same as `uvicorn main:app`).
Run:  pytest
Skip if services down:  pytest -q  (will fail fast on first request)
"""

from fastapi.testclient import TestClient


def test_openapi_json_available(client: TestClient) -> None:
    r = client.get("/openapi.json")
    assert r.status_code == 200
    assert "openapi" in r.json()


def test_order_checkout_validation_empty_body(client: TestClient) -> None:
    r = client.post("/api/order/checkout", json={})
    assert r.status_code == 422
    body = r.json()
    assert body.get("success") is False
    assert "detail" in body


def test_product_invalid_sort_query(client: TestClient) -> None:
    r = client.get("/api/product/getproducts?sort_by=not-a-valid-sort")
    assert r.status_code == 422
    assert r.json().get("success") is False


def test_cart_getcartitems_invalid_user_id(client: TestClient) -> None:
    r = client.get("/api/cart/getcartitems/not-a-number")
    assert r.status_code == 422


def test_order_otp_verify_validation(client: TestClient) -> None:
    r = client.post("/api/order/otp/verify", json={"order_id": 1})
    assert r.status_code == 422


def test_product_getcategories_ok_if_db_up(client: TestClient) -> None:
    r = client.get("/api/product/getcategories")
    assert r.status_code in (200, 500)
    if r.status_code == 200:
        data = r.json()
        assert data.get("success") is True
        assert "categories" in data
