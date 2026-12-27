"""Fetch the public StatusPal summary and turn it into a StatusPage.

The API is open data: no credentials are needed, and none are sent.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import requests
from requests.adapters import HTTPAdapter
from urllib3 import Retry

from exoscale_status import __version__
from exoscale_status.config import Config
from exoscale_status.models import Notice, Service, Status, StatusPage, Zone, worst

logger = logging.getLogger(__name__)

#: Top-level entry that groups the services not tied to a zone.
GLOBAL_GROUP = "Global"

#: StatusPal incident types; anything else is reported as UNKNOWN.
STATUS_BY_TYPE = {
    None: Status.OK,
    "performance": Status.MINOR,
    "minor": Status.MINOR,
    "major": Status.MAJOR,
    "critical": Status.CRITICAL,
    "maintenance": Status.MAINTENANCE,
    "scheduled": Status.MAINTENANCE,
    "emergency-maintenance": Status.MAINTENANCE,
}

#: Raw JSON object, only handled in this module.
Json = dict[str, Any]


class StatusPalError(Exception):
    """StatusPal is unreachable or returned something unexpected."""


class StatusPalClient:
    """HTTP client for the summary of one status page."""

    def __init__(self, config: Config) -> None:
        self._url = config.statuspal_url
        self._timeout = config.timeout_seconds
        self._session = requests.Session()
        self._session.headers["User-Agent"] = f"lametric-exoscale-status/{__version__}"
        retry = Retry(
            total=2,
            backoff_factor=0.2,
            status_forcelist=(429, 500, 502, 503, 504),
            respect_retry_after_header=False,  # it could block a worker for long
        )
        self._session.mount("https://", HTTPAdapter(max_retries=retry))

    def fetch(self) -> StatusPage:
        """Download and parse the summary; raise StatusPalError on any failure."""
        try:
            response = self._session.get(self._url, timeout=self._timeout)
            response.raise_for_status()
            return parse_summary(response.json())
        except requests.RequestException as exc:
            logger.warning("StatusPal request failed: %s", exc)
            raise StatusPalError("StatusPal is unreachable") from exc
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            logger.exception("Unexpected StatusPal response")
            raise StatusPalError("unexpected StatusPal response") from exc


def parse_summary(payload: Json) -> StatusPage:
    """Build a StatusPage from the JSON summary.

    Missing mandatory fields raise an exception on purpose: showing "status
    unavailable" is better than wrongly showing "healthy".
    """
    now = datetime.now(UTC)
    notices = [
        *(_parse_notice(raw) for raw in payload["incidents"]),
        *(
            _parse_notice(raw, is_maintenance=True)
            for raw in (*payload["maintenances"], *payload["upcoming_maintenances"])
        ),
    ]
    current = [notice for notice in notices if not notice.is_upcoming(now)]

    global_services: list[Service] = []
    zones: list[Zone] = []
    group_status = Status.OK
    for entry in payload["services"]:
        children = tuple(_parse_service(child) for child in entry.get("children") or ())
        own_status = _unexplained(
            _parse_status(entry["current_incident_type"]),
            [
                *(child.status for child in children),
                *(n.status for n in current if str(entry["id"]) in n.service_ids),
            ],
        )
        if entry["name"] == GLOBAL_GROUP:
            global_services.extend(children)
            group_status = own_status
        elif children:
            zones.append(Zone(str(entry["id"]), entry["name"], children, own_status))
        else:
            global_services.append(_parse_service(entry))

    page = payload["status_page"]
    page_status = _unexplained(
        _parse_status(page["current_incident_type"]),
        (item.status for items in (global_services, zones, current) for item in items),
    )
    return StatusPage(
        time_zone=ZoneInfo(page.get("time_zone") or "UTC"),
        fetched_at=now,
        global_services=tuple(global_services),
        zones=tuple(zones),
        incidents=tuple(n for n in notices if n.status is not Status.MAINTENANCE),
        maintenances=tuple(n for n in notices if n.status is Status.MAINTENANCE),
        unexplained_status=worst([group_status, page_status]),
    )


def _parse_status(incident_type: str | None) -> Status:
    return STATUS_BY_TYPE.get(incident_type, Status.UNKNOWN)


def _unexplained(status: Status, causes: Iterable[Status]) -> Status:
    """Return the status, or OK if one of its causes is at least as severe.

    So an outage explains a minor problem, but a maintenance does not explain an outage.
    """
    return status if status.severity > worst(causes).severity else Status.OK


def _parse_service(raw: Json) -> Service:
    children = [_parse_service(child) for child in raw.get("children") or ()]
    own_id = str(raw["id"])
    return Service(
        id=own_id,
        name=raw["name"],
        status=worst(
            [_parse_status(raw["current_incident_type"]), *(c.status for c in children)]
        ),
        ids=frozenset([own_id]).union(*(child.ids for child in children)),
    )


def _parse_notice(raw: Json, is_maintenance: bool = False) -> Notice:
    updates = raw.get("updates") or [{}]
    latest = updates[0]  # StatusPal lists the newest update first
    return Notice(
        id=str(raw["id"]),
        title=raw["title"].strip(),
        # An incident without a type is still an incident: never report it as OK.
        status=Status.MAINTENANCE if is_maintenance else _parse_status(raw.get("type") or ""),
        phase=latest.get("type") or "unknown",
        description=latest.get("description") or "",
        starts_at=_parse_date(raw.get("starts_at")),
        ends_at=_parse_date(raw.get("ends_at")),
        service_ids=frozenset(str(service_id) for service_id in raw.get("service_ids") or ()),
    )


def _parse_date(value: str | None) -> datetime | None:
    """Parse an ISO 8601 date; StatusPal sends UTC without saying so."""
    if not value:
        return None
    date = datetime.fromisoformat(value)
    return date if date.tzinfo else date.replace(tzinfo=UTC)
