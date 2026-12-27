from __future__ import annotations

from dataclasses import replace

import pytest
from flask.testing import FlaskClient

from exoscale_status import security
from exoscale_status.config import Config
from exoscale_status.models import StatusPage
from exoscale_status.statuspal import StatusPalError
from exoscale_status.web import create_app


@pytest.fixture
def client(config: Config, page: StatusPage) -> FlaskClient:
    return create_app(config, lambda: page).test_client()


@pytest.fixture
def broken_client(config: Config) -> FlaskClient:
    def fetch() -> StatusPage:
        raise StatusPalError("down")

    return create_app(config, fetch).test_client()


def test_index_and_health(client: FlaskClient) -> None:
    assert "/api/v1/" in client.get("/").get_json()["endpoints"]
    assert client.get("/healthz").get_json() == {"status": "ok"}


def test_clock_applies_the_settings(client: FlaskClient) -> None:
    response = client.get("/api/v1/?global=none&zones=CH-DK-2&services=Compute")
    assert [frame["text"] for frame in response.get_json()["frames"]] == [
        "Exoscale",
        "[CH-DK-2] Compute outage",
    ]


def test_clock_reports_unknown_settings(client: FlaskClient) -> None:
    frames = client.get("/api/v1/?zones=<script>").get_json()["frames"]
    assert frames[1]["text"] == "Unknown setting: script"


def test_options(client: FlaskClient) -> None:
    assert client.get("/api/v1/options").get_json() == {
        "global": ["DNS", "Portal", "Support Hotline"],
        "zones": ["CH-GVA-2", "CH-DK-2", "DE-FRA-1"],
        "services": ["API", "Compute", "Concrete AI", "Managed Kubernetes SKS"],
    }


def test_json_endpoints(client: FlaskClient) -> None:
    status = client.get("/api/v1/status").get_json()
    assert status["current_status"] == "unavailable"
    assert status["impacted_services"] == 3
    assert status["active_incidents"] == 2
    zones = client.get("/api/v1/zones?zones=CH-DK-2").get_json()["zones"]
    assert [(zone["slug"], zone["status"]) for zone in zones] == [("ch-dk-2", "major")]
    assert len(client.get("/api/v1/services").get_json()["services"]) == 3
    assert client.get("/api/v1/incidents").get_json()["incidents"][0]["status"] == "monitoring"
    maintenance = client.get("/api/v1/maintenances").get_json()["maintenances"][0]
    assert maintenance["lifecycle"] == "active"
    assert maintenance["ends_at"] == "2026-01-02T12:00:00+00:00"


def test_status_follows_the_selection(client: FlaskClient) -> None:
    status = client.get("/api/v1/status?global=none&zones=DE-FRA-1&services=API").get_json()
    assert (status["current_status"], status["active_incidents"]) == ("operational", 0)


def test_statuspal_down(broken_client: FlaskClient) -> None:
    clock = broken_client.get("/api/v1/")
    assert clock.status_code == 200
    assert clock.get_json()["frames"][1]["text"] == "Status unavailable"
    response = broken_client.get("/api/v1/zones")
    assert (response.status_code, response.get_json()) == (503, {"error": "upstream_unavailable"})
    assert broken_client.get("/healthz").status_code == 200


def test_errors_are_json(client: FlaskClient) -> None:
    response = client.get("/nope")
    assert (response.status_code, response.get_json()) == (404, {"error": "not_found"})
    response = client.post("/api/v1/")
    assert (response.status_code, response.get_json()) == (405, {"error": "method_not_allowed"})


def test_bugs_do_not_leak_details(config: Config) -> None:
    def fetch() -> StatusPage:
        raise RuntimeError("secret detail")

    response = create_app(config, fetch).test_client().get("/api/v1/")
    assert (response.status_code, response.get_json()) == (500, {"error": "internal_server_error"})


@pytest.mark.parametrize("path", ["/", "/nope"])
def test_security_headers(client: FlaskClient, path: str) -> None:
    headers = client.get(path).headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Cache-Control"] == "no-store"


def test_rate_limiter_memory_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(security, "MAX_CLIENTS", 2)
    limiter = security.RateLimiter(1)
    assert [limiter.allow(client) for client in ("a", "b", "c")] == [True] * 3
    assert len(limiter._requests) == 2
    assert not limiter.allow("c")


def test_rate_limit(config: Config, page: StatusPage) -> None:
    client = create_app(replace(config, rate_limit_per_minute=2), lambda: page).test_client()
    assert [client.get("/").status_code for _ in range(3)] == [200, 200, 429]
    assert client.get("/").headers["Retry-After"] == "60"
    assert client.get("/healthz").status_code == 200


@pytest.mark.parametrize(("trusted_proxies", "last_status"), [(0, 429), (1, 200)])
def test_forwarded_ip_is_only_used_behind_a_proxy(
    config: Config, page: StatusPage, trusted_proxies: int, last_status: int
) -> None:
    config = replace(config, rate_limit_per_minute=1, trusted_proxies=trusted_proxies)
    client = create_app(config, lambda: page).test_client()
    client.get("/", headers={"X-Forwarded-For": "192.0.2.1"})
    response = client.get("/", headers={"X-Forwarded-For": "192.0.2.2"})
    assert response.status_code == last_status
