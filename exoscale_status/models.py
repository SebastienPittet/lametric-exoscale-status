"""What the application knows about a status page."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

#: Top-level entry of StatusPal that groups the services not tied to a zone.
GLOBAL_GROUP = "Global"


class Status(StrEnum):
    """Status of a service or a notice, from the least to the most severe."""

    OK = "ok"
    MAINTENANCE = "maintenance"
    UNKNOWN = "unknown"
    MINOR = "minor"
    MAJOR = "major"
    CRITICAL = "critical"

    @property
    def severity(self) -> int:
        return list(Status).index(self)


def worst(statuses: Iterable[Status]) -> Status:
    """Return the most severe status (OK when there is none)."""
    return max(statuses, key=lambda status: status.severity, default=Status.OK)


def slugify(name: str) -> str:
    """'Object Storage SOS' -> 'object-storage-sos'."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


@dataclass(frozen=True)
class Service:
    """A service, either global (Portal, DNS...) or running in a zone."""

    id: str
    name: str
    status: Status
    #: Its own id and those of its sub-services: notices may refer to any of them.
    ids: frozenset[str]

    @property
    def slug(self) -> str:
        return slugify(self.name)


@dataclass(frozen=True)
class Zone:
    """A datacenter and its services."""

    id: str
    name: str
    services: tuple[Service, ...]
    #: Problem reported on the zone itself that no service or notice explains.
    own_status: Status = Status.OK

    @property
    def slug(self) -> str:
        return slugify(self.name)

    @property
    def status(self) -> Status:
        return worst([self.own_status, *(service.status for service in self.services)])


@dataclass(frozen=True)
class Notice:
    """An incident or a maintenance."""

    id: str
    title: str
    #: MAINTENANCE for maintenances, the severity for incidents.
    status: Status
    #: Type of the latest update: investigating, monitoring, scheduled...
    phase: str
    description: str
    starts_at: datetime | None
    ends_at: datetime | None
    #: Services affected, and the zones that contain them.
    service_ids: frozenset[str]

    def is_upcoming(self, now: datetime) -> bool:
        return self.starts_at is not None and self.starts_at > now

    def explains(self, status: Status, ids: frozenset[str]) -> bool:
        """Tell whether this notice accounts for the status of a service or zone.

        A maintenance does not explain an outage: it must be at least as severe.
        """
        return bool(self.service_ids & ids) and self.status.severity >= status.severity


@dataclass(frozen=True)
class StatusPage:
    """Snapshot of the status page, or of the part of it a user selected."""

    time_zone: ZoneInfo
    fetched_at: datetime
    global_services: tuple[Service, ...]
    zones: tuple[Zone, ...]
    incidents: tuple[Notice, ...]
    maintenances: tuple[Notice, ...]
    #: Problem reported on the page as a whole, without telling what is affected.
    unexplained_status: Status = Status.OK

    @property
    def status(self) -> Status:
        """Most severe status of what the page contains."""
        return worst(
            [
                self.unexplained_status,
                *(service.status for service in self.global_services),
                *(zone.status for zone in self.zones),
                *(incident.status for incident in self.incidents),
            ]
        )

    @property
    def services(self) -> tuple[Service, ...]:
        """Every service of the page: the global ones, then zone by zone."""
        zoned = (service for zone in self.zones for service in zone.services)
        return (*self.global_services, *zoned)
