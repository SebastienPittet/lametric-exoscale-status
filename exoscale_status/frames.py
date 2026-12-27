"""Turn a status page into the frames displayed by a LaMetric Time clock."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import TypedDict

from exoscale_status.config import Config
from exoscale_status.models import Notice, Status, StatusPage

MAX_FRAMES = 15
MAX_TEXT_LENGTH = 80
#: Beyond this number of zones, show how many there are instead of their names.
MAX_ZONE_NAMES = 3


class Frame(TypedDict):
    """One screen of the clock."""

    icon: str
    text: str


def unavailable_frames(config: Config) -> list[Frame]:
    """Frames shown when the status page cannot be read."""
    return [
        _frame(config.logo, config.title),
        _frame(config.icons[Status.UNKNOWN], "Status unavailable"),
    ]


def status_frames(
    page: StatusPage, config: Config, now: datetime, unknown_names: Sequence[str] = ()
) -> list[Frame]:
    """Frames describing the page selected by a user, the most urgent first."""
    icons = config.icons
    problems = [
        *_incident_frames(page, icons),
        *_unexplained_frames(page, icons, now),
        *_ongoing_maintenance_frames(page, icons, now),
    ]
    if not page.services:
        problems.append(_frame(icons[Status.UNKNOWN], "Nothing selected"))

    warnings = []
    if unknown_names:  # a single frame, to leave room for the incidents
        warnings.append(
            _frame(icons[Status.UNKNOWN], f"Unknown setting: {', '.join(unknown_names)}")
        )

    frames = [
        *warnings,
        *(problems or [_frame(icons[Status.OK], "HEALTHY")]),
        *_upcoming_maintenance_frames(page, config, now),
    ]
    room = MAX_FRAMES - 1  # the first frame is the title
    if len(frames) > room:
        hidden = len(frames) - room + 1
        frames[room - 1 :] = [_frame(icons[Status.UNKNOWN], f"+{hidden} more")]
    return [_frame(config.logo, config.title), *frames]


def describe(notice: Notice, page: StatusPage) -> str:
    """Title of the notice, preceded by the affected zones it does not mention."""
    zones = [
        zone.name
        for zone in page.zones
        if zone.name not in notice.title
        and (
            zone.id in notice.service_ids
            or any(service.ids & notice.service_ids for service in zone.services)
        )
    ]
    if not zones:
        return notice.title
    where = ", ".join(zones) if len(zones) <= MAX_ZONE_NAMES else f"{len(zones)} zones"
    return f"{where}: {notice.title}"


def _frame(icon: str, text: str) -> Frame:
    if len(text) > MAX_TEXT_LENGTH:
        text = text[: MAX_TEXT_LENGTH - 1] + "…"
    return Frame(icon=icon, text=text)


def _incident_frames(page: StatusPage, icons: dict[Status, str]) -> list[Frame]:
    incidents = sorted(page.incidents, key=lambda n: n.status.severity, reverse=True)
    return [_frame(icons[n.status], describe(n, page)) for n in incidents]


def _ongoing_maintenance_frames(
    page: StatusPage, icons: dict[Status, str], now: datetime
) -> list[Frame]:
    return [
        _frame(icons[Status.MAINTENANCE], f"Ongoing: {describe(notice, page)}")
        for notice in page.maintenances
        if not notice.is_upcoming(now)
    ]


def _unexplained_frames(
    page: StatusPage, icons: dict[Status, str], now: datetime
) -> list[Frame]:
    """Problems that no current notice explains."""
    current = [*page.incidents, *(n for n in page.maintenances if not n.is_upcoming(now))]
    named_services = [
        *((service.name, service) for service in page.global_services),
        *(
            (f"{zone.name} {service.name}", service)
            for zone in page.zones
            for service in zone.services
        ),
    ]
    problems = [
        (f"Status: {page.unexplained_status}", page.unexplained_status),
        *((zone.name, zone.own_status) for zone in page.zones),
        *(
            (name, service.status)
            for name, service in named_services
            if not any(notice.explains(service.status, service.ids) for notice in current)
        ),
    ]
    return [_frame(icons[status], text) for text, status in problems if status is not Status.OK]


def _upcoming_maintenance_frames(
    page: StatusPage, config: Config, now: datetime
) -> list[Frame]:
    horizon = now + timedelta(days=config.maintenance_days_ahead)
    upcoming = sorted(
        (notice.starts_at, describe(notice, page))
        for notice in page.maintenances
        if notice.starts_at and now < notice.starts_at <= horizon
    )
    return [
        _frame(
            config.icons[Status.MAINTENANCE],
            f"{starts_at.astimezone(page.time_zone):%d %b %H:%M} {text}",
        )
        for starts_at, text in upcoming
    ]
