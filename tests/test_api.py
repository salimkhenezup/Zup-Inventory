"""API tests for comics, sales, alerts, and reports."""
from __future__ import annotations

from fastapi.testclient import TestClient


def _create_comic(client: TestClient, **overrides: object) -> dict:
    payload = {
        "title": "Batman",
        "issue_number": "1",
        "quantity": 10,
        "reorder_threshold": 2,
        "unit_price": 5.0,
    }
    payload.update(overrides)
    res = client.post("/api/comics", json=payload)
    assert res.status_code == 201, res.text
    return res.json()


def test_health(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_create_and_list_comics(client: TestClient) -> None:
    _create_comic(client, title="Batman", issue_number="1")
    _create_comic(client, title="Spawn", issue_number="300", quantity=5)

    res = client.get("/api/comics")
    assert res.status_code == 200
    body = res.json()
    assert len(body) == 2
    titles = {c["title"] for c in body}
    assert titles == {"Batman", "Spawn"}
    for comic in body:
        assert comic["below_threshold"] is False


def test_duplicate_title_issue_conflicts(client: TestClient) -> None:
    _create_comic(client, title="Batman", issue_number="1")
    res = client.post(
        "/api/comics",
        json={
            "title": "Batman",
            "issue_number": "1",
            "quantity": 1,
            "reorder_threshold": 0,
            "unit_price": 1.0,
        },
    )
    assert res.status_code == 409


def test_update_comic(client: TestClient) -> None:
    comic = _create_comic(client, title="Batman", issue_number="1", quantity=5)
    res = client.patch(f"/api/comics/{comic['id']}", json={"quantity": 20, "unit_price": 9.99})
    assert res.status_code == 200
    updated = res.json()
    assert updated["quantity"] == 20
    assert updated["unit_price"] == 9.99


def test_adjust_quantity_and_low_stock_alert(client: TestClient) -> None:
    comic = _create_comic(client, quantity=5, reorder_threshold=3)

    alerts = client.get("/api/alerts").json()
    assert alerts == []

    res = client.post(f"/api/comics/{comic['id']}/adjust", json={"delta": -3})
    assert res.status_code == 200
    data = res.json()
    assert data["quantity"] == 2
    assert data["below_threshold"] is True

    alerts = client.get("/api/alerts").json()
    assert len(alerts) == 1
    assert alerts[0]["comic_id"] == comic["id"]
    assert "Low stock" in alerts[0]["message"]

    # Further drops shouldn't spawn additional unacknowledged alerts.
    res = client.post(f"/api/comics/{comic['id']}/adjust", json={"delta": -1})
    assert res.status_code == 200
    alerts = client.get("/api/alerts").json()
    assert len(alerts) == 1


def test_adjust_quantity_below_zero_fails(client: TestClient) -> None:
    comic = _create_comic(client, quantity=2)
    res = client.post(f"/api/comics/{comic['id']}/adjust", json={"delta": -5})
    assert res.status_code == 400


def test_record_sale_reduces_quantity_and_reports(client: TestClient) -> None:
    fast = _create_comic(client, title="Spawn", issue_number="1", quantity=50, unit_price=4.0)
    slow = _create_comic(client, title="Hellboy", issue_number="1", quantity=10, unit_price=5.0)

    # Record sales
    res = client.post(f"/api/comics/{fast['id']}/sales", json={"quantity_sold": 10})
    assert res.status_code == 201
    res = client.post(
        f"/api/comics/{fast['id']}/sales",
        json={"quantity_sold": 5, "unit_price": 6.0},
    )
    assert res.status_code == 201
    res = client.post(f"/api/comics/{slow['id']}/sales", json={"quantity_sold": 2})
    assert res.status_code == 201

    # Quantities should have decreased
    comics = {c["id"]: c for c in client.get("/api/comics").json()}
    assert comics[fast["id"]]["quantity"] == 35
    assert comics[slow["id"]]["quantity"] == 8

    # Inventory value report
    report = client.get("/api/reports/inventory-value").json()
    assert report["total_units"] == 35 + 8
    expected_value = 35 * 4.0 + 8 * 5.0
    assert report["total_value"] == expected_value
    assert report["distinct_titles"] == 2

    # Top sellers
    top = client.get("/api/reports/top-sellers").json()
    assert len(top["items"]) == 2
    assert top["items"][0]["title"] == "Spawn"
    assert top["items"][0]["total_sold"] == 15
    # Revenue: 10 * 4 + 5 * 6 = 70
    assert top["items"][0]["revenue"] == 70.0
    assert top["items"][1]["title"] == "Hellboy"
    assert top["items"][1]["total_sold"] == 2


def test_record_sale_insufficient_stock(client: TestClient) -> None:
    comic = _create_comic(client, quantity=3)
    res = client.post(f"/api/comics/{comic['id']}/sales", json={"quantity_sold": 5})
    assert res.status_code == 400


def test_low_stock_filter_endpoint(client: TestClient) -> None:
    ok = _create_comic(client, title="Batman", issue_number="1", quantity=20, reorder_threshold=5)
    low = _create_comic(client, title="Spawn", issue_number="1", quantity=1, reorder_threshold=5)

    res = client.get("/api/comics?below_threshold=true")
    assert res.status_code == 200
    ids = [c["id"] for c in res.json()]
    assert ids == [low["id"]]
    assert ok["id"] not in ids


def test_acknowledge_alert(client: TestClient) -> None:
    comic = _create_comic(client, quantity=1, reorder_threshold=5)
    alerts = client.get("/api/alerts").json()
    assert len(alerts) == 1
    alert_id = alerts[0]["id"]

    res = client.post(f"/api/alerts/{alert_id}/acknowledge")
    assert res.status_code == 200
    assert res.json()["acknowledged"] is True

    # No unacknowledged alerts
    assert client.get("/api/alerts").json() == []

    # If quantity drops again after acknowledgement, a fresh alert should be created.
    client.post(f"/api/comics/{comic['id']}/adjust", json={"delta": -1})
    new_alerts = client.get("/api/alerts").json()
    assert len(new_alerts) == 1
    assert new_alerts[0]["id"] != alert_id


def test_delete_comic_cascades(client: TestClient) -> None:
    comic = _create_comic(client, quantity=3, reorder_threshold=5)
    # This should have created one alert
    assert len(client.get("/api/alerts").json()) == 1

    res = client.delete(f"/api/comics/{comic['id']}")
    assert res.status_code == 204
    assert client.get("/api/comics").json() == []
    # Alert is cascaded
    assert client.get("/api/alerts?include_acknowledged=true").json() == []
