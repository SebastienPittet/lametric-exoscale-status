from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
import requests
from requests.adapters import HTTPAdapter

from exoscale_status.config import Config
from exoscale_status.models import Status, StatusPage
from exoscale_status.statuspal import StatusPalClient, StatusPalError, parse_summary


def test_services_and_zones(page: StatusPage) -> None:
    assert [s.name for s in page.global_services] == ["DNS", "Portal", "Support Hotline"]
    assert [(z.name, z.status) for z in page.zones] == [
        ("CH-GVA-2", Status.MINOR),
        ("CH-DK-2", Status.MAJOR),
        ("DE-FRA-1", Status.MINOR),
    ]


def test_top_level_service_without_children_is_global(summary: dict[str, Any]) -> None:
    summary["services"].append({"id": 9, "name": "Billing", "current_incident_type": None})
    assert parse_summary(summary).global_services[-1].name == "Billing"


def test_sub_services_belong_to_their_parent(summary: dict[str, Any]) -> None:
    concrete_ai = summary["services"][1]["children"][2]
    concrete_ai["children"][0]["current_incident_type"] = "critical"
    service = parse_summary(summary).zones[0].services[2]
    assert service.name == "Concrete AI"
    assert service.status is Status.CRITICAL
    assert service.ids == {"23", "24", "25"}


def test_notices(page: StatusPage) -> None:
    assert [n.id for n in page.incidents] == ["101", "102"]
    assert [n.id for n in page.maintenances] == ["201", "301", "302"]
    incident = page.incidents[0]
    assert incident.status is Status.MINOR
    assert incident.phase == "monitoring"  # the latest update comes first
    assert incident.description == "A fix is deployed."
    assert incident.starts_at == datetime(2026, 1, 2, 9, 0, tzinfo=UTC)
    assert incident.ends_at is None


@pytest.mark.parametrize("incident_type", ["brand-new-type", None])
def test_unrecognized_incident_is_never_ok(
    summary: dict[str, Any], incident_type: str | None
) -> None:
    summary["incidents"][0]["type"] = incident_type
    assert parse_summary(summary).incidents[0].status is Status.UNKNOWN


def _healthy(summary: dict[str, Any]) -> dict[str, Any]:
    for notices in ("incidents", "maintenances", "upcoming_maintenances"):
        summary[notices] = []
    summary["status_page"]["current_incident_type"] = None
    for entry in summary["services"]:
        for service in entry["children"]:
            service["current_incident_type"] = None
    return summary


def test_problem_reported_only_on_a_zone(summary: dict[str, Any]) -> None:
    _healthy(summary)["services"][1]["current_incident_type"] = "major"
    summary["status_page"]["current_incident_type"] = "major"
    page = parse_summary(summary)
    assert page.zones[0].own_status is page.zones[0].status is Status.MAJOR
    assert page.unexplained_status is Status.OK  # the zone explains it


def test_problem_reported_only_on_the_page_or_global_group(summary: dict[str, Any]) -> None:
    _healthy(summary)["status_page"]["current_incident_type"] = "major"
    assert parse_summary(summary).unexplained_status is Status.MAJOR
    summary["status_page"]["current_incident_type"] = None
    summary["services"][0]["current_incident_type"] = "minor"
    assert parse_summary(summary).unexplained_status is Status.MINOR


def test_problem_explained_by_a_service_or_notice_is_not_repeated(summary: dict[str, Any]) -> None:
    summary["services"][2]["current_incident_type"] = "major"  # Compute is major too
    summary["services"][1]["children"][3]["current_incident_type"] = None
    summary["services"][1]["current_incident_type"] = "minor"  # see incident 101
    page = parse_summary(summary)
    assert [zone.own_status for zone in page.zones] == [Status.OK] * 3
    assert page.unexplained_status is Status.OK


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_temporary_errors_are_retried(config: Config, status: int) -> None:
    adapter = StatusPalClient(config)._session.get_adapter(config.statuspal_url)
    assert isinstance(adapter, HTTPAdapter)
    assert adapter.max_retries.is_retry("GET", status)


class FakeResponse(requests.Response):
    def __init__(self, status: int, body: bytes) -> None:
        super().__init__()
        self.status_code = status
        self._content = body


@pytest.mark.parametrize(
    "outcome",
    [
        requests.ConnectionError("no network"),
        requests.Timeout("too slow"),
        FakeResponse(500, b"{}"),
        FakeResponse(200, b"<html>"),
        FakeResponse(200, b"[]"),
        FakeResponse(200, b"{}"),
        FakeResponse(200, b'{"services": [null]}'),
    ],
)
def test_every_failure_raises_statuspal_error(
    config: Config, monkeypatch: pytest.MonkeyPatch, outcome: Exception | FakeResponse
) -> None:
    def get(*_args: object, **_kwargs: object) -> FakeResponse:
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(requests.Session, "get", get)
    with pytest.raises(StatusPalError):
        StatusPalClient(config).fetch()


def test_unknown_time_zone_is_an_error(summary: dict[str, Any]) -> None:
    summary["status_page"]["time_zone"] = "Mars/Olympus"
    with pytest.raises(KeyError):
        parse_summary(summary)
