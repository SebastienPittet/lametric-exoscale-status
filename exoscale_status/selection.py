"""What a user chose to follow in the settings of the LaMetric app.

Each setting is a comma-separated list of names, as shown on the status page:

- ``global``: global services, e.g. ``Portal,DNS``
- ``zones``: datacenters, e.g. ``CH-GVA-2,DE-FRA-1``
- ``services``: services followed in those zones, e.g. ``Compute,API``

An empty setting means "everything" and ``none`` means "nothing".

``global`` did not exist in the first versions of the app: when it is missing,
``services`` may also name global services, and ``zones`` the "Global" group.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from exoscale_status.models import GLOBAL_GROUP, Notice, StatusPage, slugify

NOTHING = "none"


@dataclass(frozen=True)
class Choice:
    """The value of one setting, as a set of slugs."""

    slugs: frozenset[str] = frozenset()

    @classmethod
    def parse(cls, value: str) -> Choice:
        return cls(frozenset(slugify(name) for name in value.split(",")) - {""})

    def includes(self, slug: str) -> bool:
        return not self.slugs or slug in self.slugs

    def unknown(self, known: set[str]) -> set[str]:
        return set(self.slugs - known - {NOTHING})


@dataclass(frozen=True)
class Selection:
    """The three settings of a user; by default, follow everything."""

    global_services: Choice | None = None
    zones: Choice = Choice()
    services: Choice = Choice()

    @classmethod
    def parse(cls, settings: Mapping[str, str]) -> Selection:
        return cls(
            global_services=Choice.parse(settings["global"]) if "global" in settings else None,
            zones=Choice.parse(settings.get("zones", "")),
            services=Choice.parse(settings.get("services", "")),
        )

    def apply(self, page: StatusPage) -> StatusPage:
        """Return the page reduced to what the user follows."""
        global_services = self._global_choice(page)
        zones = (
            replace(
                zone,
                services=tuple(s for s in zone.services if self.services.includes(s.slug)),
            )
            for zone in page.zones
            if self.zones.includes(zone.slug)
        )
        selected = replace(
            page,
            global_services=tuple(
                s for s in page.global_services if global_services.includes(s.slug)
            ),
            zones=tuple(zone for zone in zones if zone.services),
        )
        return replace(
            selected,
            incidents=tuple(n for n in page.incidents if _concerns(n, page, selected)),
            maintenances=tuple(n for n in page.maintenances if _concerns(n, page, selected)),
        )

    def unknown_names(self, page: StatusPage) -> list[str]:
        """Return the names that do not exist on the page (typo, renamed service)."""
        global_services = {s.slug for s in page.global_services}
        zones = {zone.slug for zone in page.zones}
        services = {s.slug for zone in page.zones for s in zone.services}
        if self.global_services is None:
            zones.add(slugify(GLOBAL_GROUP))
            services |= global_services
        return sorted(
            self._global_choice(page).unknown(global_services)
            | self.zones.unknown(zones)
            | self.services.unknown(services)
        )

    def _global_choice(self, page: StatusPage) -> Choice:
        if self.global_services is not None:
            return self.global_services
        return Choice(self.services.slugs & {s.slug for s in page.global_services})


def _concerns(notice: Notice, page: StatusPage, selected: StatusPage) -> bool:
    """Tell whether a notice affects the selected part of the page.

    StatusPal lists the affected services along with their zones, so the most
    precise information wins. A notice tied to nothing known concerns everyone.
    """
    if affected := notice.service_ids & _service_ids(page):
        return bool(affected & _service_ids(selected))
    if affected := notice.service_ids & {zone.id for zone in page.zones}:
        return bool(affected & {zone.id for zone in selected.zones})
    return True


def _service_ids(page: StatusPage) -> set[str]:
    return {service_id for service in page.services for service_id in service.ids}
