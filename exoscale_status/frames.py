"""Turn a status page into the frames displayed by a LaMetric Time clock.

About 7 characters fit next to an icon; the clock scrolls longer texts. So the
icon tells how serious a problem is, the text only tells where, and the status
page gives the details.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import TypedDict

from exoscale_status.config import Config
from exoscale_status.models import Notice, Status, StatusPage, worst

#: How to call the place of the global services, and of a problem tied to nothing.
GLOBAL = "Global"
NOWHERE = ""

MAX_PLACE_LENGTH = 12


class Frame(TypedDict):
    """One screen of the clock."""

    icon: str
    text: str


def unavailable_frames(config: Config) -> list[Frame]:
    """Frames shown when the status page cannot be read."""
    return [
        Frame(icon=config.logo, text=config.title),
        Frame(icon=config.icons[Status.UNKNOWN], text="No data"),
        Frame(icon=config.logo, text=config.status_page),
    ]


def status_frames(
    page: StatusPage, config: Config, now: datetime, unknown_names: Sequence[str] = ()
) -> list[Frame]:
    """Frames describing the page selected by a user, the most urgent first."""
    problems = _problem_frames(page, config, now)
    upcoming = _upcoming_maintenance_frames(page, config, now)

    frames = [Frame(icon=config.logo, text=config.title)]
    if unknown_names or not page.services:
        frames.append(Frame(icon=config.icons[Status.UNKNOWN], text="Check settings"))
    if page.services and not problems:
        frames.append(Frame(icon=config.icons[Status.OK], text="HEALTHY"))
    frames += [*problems, *upcoming]
    if problems or upcoming:
        frames.append(Frame(icon=config.logo, text=config.status_page))
    return frames


def _problem_frames(page: StatusPage, config: Config, now: datetime) -> list[Frame]:
    """One frame per level of severity: 'Incident CH-DK-2', 'Maint. 3 zones'."""
    current = [*page.incidents, *(n for n in page.maintenances if not n.is_upcoming(now))]
    reports = [
        (NOWHERE, page.unexplained_status),
        *((GLOBAL, service.status) for service in page.global_services),
        *((zone.name, zone.status) for zone in page.zones),
        *((place, notice.status) for notice in current for place in _places(notice, page)),
    ]
    status_by_place: dict[str, Status] = {}
    for place, status in reports:
        status_by_place[place] = worst([status, status_by_place.get(place, Status.OK)])

    frames = []
    for status in sorted(Status, key=lambda status: status.severity, reverse=True):
        places = [place for place, worst_one in status_by_place.items() if worst_one is status]
        if places and status is not Status.OK:
            kind = "Maint." if status is Status.MAINTENANCE else "Incident"
            text = f"{kind} {_summarize(places)}".strip()
            frames.append(Frame(icon=config.icons[status], text=text))
    return frames


def _places(notice: Notice, page: StatusPage) -> list[str]:
    """Where the notice applies: from its services, else its zones, else nowhere."""
    places = [
        zone.name
        for zone in page.zones
        if any(service.ids & notice.service_ids for service in zone.services)
    ]
    if any(service.ids & notice.service_ids for service in page.global_services):
        places.append(GLOBAL)
    return places or [z.name for z in page.zones if z.id in notice.service_ids] or [NOWHERE]


def _summarize(places: Sequence[str]) -> str:
    named = [place for place in places if place != NOWHERE]
    if len(named) > 1:
        return f"{len(named)} zones"
    return "".join(named)[:MAX_PLACE_LENGTH]


def _upcoming_maintenance_frames(
    page: StatusPage, config: Config, now: datetime
) -> list[Frame]:
    """At most one frame, with the date of the next maintenance: 'Maint. 05 Jan'."""
    horizon = now + timedelta(days=config.maintenance_days_ahead)
    dates = [
        notice.starts_at
        for notice in page.maintenances
        if notice.starts_at and now < notice.starts_at <= horizon
    ]
    if not dates:
        return []
    date = min(dates).astimezone(page.time_zone)
    return [Frame(icon=config.icons[Status.MAINTENANCE], text=f"Maint. {date:%d %b}")]
