import secrets

from conftest import BASE
from test_web import sign_in

from relaysill import accounts
from relaysill.model import dump, fingerprint
from relaysill.web import app_for


def test_scope_export_and_scenarios(populated):
    password = secrets.token_urlsafe()
    accounts.add_user(populated, "ops", "analyst", password)
    browser = app_for(populated, hosts=("localhost",)).test_client()
    sign_in(browser, "ops", password)
    scope = {"at": BASE, "known": "22"}
    for field, value in [
        ("supplier", "hazel"),
        ("due", "2026-06-09"),
        ("customer", "sterling"),
        ("order", "SO-4817"),
        ("sku", "HX90"),
        ("site", "north-dc"),
        ("case", "unassigned"),
        ("freshness", "current"),
    ]:
        rows = browser.get(
            "/api/alerts", query_string=scope | {field: value, "category": "Order risk"}
        ).json
        assert any(a["key"] == "order:SO-4817" for a in rows["alerts"])
    result = browser.get("/export/order:SO-4817", query_string=scope)
    assert result.status_code == 200
    assert fingerprint(dump(result.json["payload"]).encode()) == result.json["sha256"]
    for url in (
        "/",
        "/overview",
        "/settings",
        "/suppliers",
        "/scenarios",
        "/supply",
        "/api/alerts",
        "/export/order:SO-4817",
    ):
        response = browser.get(url, query_string=scope)
        assert response.status_code == 200
        assert b"INV-58313" not in response.data and b"Dock crew" not in response.data
    params = scope | dict(pool="HX90/north-dc", lot="distributor/PO-7714", action="restore")
    result = browser.get("/api/scenarios", query_string=params).json
    assert result["baseline"]["lines"][1]["uncovered"] == 30
    assert result["hypothetical"]["lines"][1]["uncovered"] == 0
    assert browser.get("/scenarios", query_string=params).status_code == 200
    with populated.connect() as conn:
        assert conn.execute("select count(*) from observations").fetchone()[0] == 22
