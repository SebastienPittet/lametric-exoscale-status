from __future__ import annotations

from dataclasses import replace

import pytest

from exoscale_status.config import Config
from exoscale_status.frames import status_frames, unavailable_frames
from exoscale_status.models import Status, StatusPage
from exoscale_status.selection import Selection
from tests.conftest import NOW

HINT = "exoscalestatus.com"


def texts(page: StatusPage, config: Config, **settings: str) -> list[str]:
    """Texts shown to a user with these settings, without the title."""
    page = Selection.parse(settings).apply(page)
    return [frame["text"] for frame in status_frames(page, config, NOW)][1:]


def test_healthy(healthy_page: StatusPage, config: Config) -> None:
    assert status_frames(healthy_page, config, NOW) == [
        {"icon": config.logo, "text": "Exoscale"},
        {"icon": config.icons[Status.OK], "text": "HEALTHY"},
    ]


def test_problems_then_next_maintenance_then_hint(page: StatusPage, config: Config) -> None:
    icons = config.icons
    assert status_frames(page, config, NOW) == [
        {"icon": config.logo, "text": "Exoscale"},
        {"icon": icons[Status.MAJOR], "text": "CH-DK-2"},
        {"icon": icons[Status.MINOR], "text": "2 zones"},
        {"icon": icons[Status.MAINTENANCE], "text": "Global"},
        # On 4 January at 23:00 UTC, it is already the 5th in Zurich.
        {"icon": icons[Status.MAINTENANCE], "text": "05 Jan"},
        {"icon": config.logo, "text": HINT},
    ]


def test_healthy_selection_despite_problems_elsewhere(page: StatusPage, config: Config) -> None:
    settings = {"global": "Portal", "zones": "CH-DK-2", "services": "API"}
    assert texts(page, config, **settings) == ["HEALTHY"]


def test_upcoming_maintenance_is_still_healthy(page: StatusPage, config: Config) -> None:
    settings = {"global": "none", "services": "Concrete AI"}
    assert texts(page, config, **settings) == ["HEALTHY", "05 Jan", HINT]


def test_every_status_has_its_own_icon(config: Config) -> None:
    """The texts do not tell a major incident from a maintenance: only the icons do."""
    assert len(set(config.icons.values())) == len(Status)


def test_distant_maintenance_is_not_announced(page: StatusPage, config: Config) -> None:
    settings = {"global": "none", "zones": "CH-GVA-2", "services": "Compute"}
    assert texts(page, config, **settings) == ["HEALTHY"]


def test_service_in_trouble_without_notice(page: StatusPage, config: Config) -> None:
    page = replace(page, incidents=(), maintenances=())
    assert texts(page, config) == ["CH-DK-2", "2 zones", HINT]


def test_a_zone_is_shown_once_with_its_worst_problem(page: StatusPage, config: Config) -> None:
    maintenance = replace(page.maintenances[0], service_ids=frozenset({"3", "32"}))
    page = replace(page, incidents=(), maintenances=(maintenance,))
    assert status_frames(Selection.parse({"zones": "CH-DK-2"}).apply(page), config, NOW)[1:] == [
        {"icon": config.icons[Status.MAJOR], "text": "CH-DK-2"},
        {"icon": config.logo, "text": HINT},
    ]


def test_only_the_affected_zones_count(page: StatusPage, config: Config) -> None:
    """The incident affects API in one zone, but Compute, not followed, in the other."""
    incident = replace(page.incidents[0], service_ids=frozenset({"2", "21", "3", "32"}))
    page = replace(page, incidents=(incident,), maintenances=())
    assert texts(page, config, services="API") == ["CH-GVA-2", HINT]


@pytest.mark.parametrize(
    ("service_ids", "text"),
    [({"2"}, "CH-GVA-2"), ({"12"}, "Global"), (set(), "Exoscale")],
)
def test_place_of_an_incident(
    page: StatusPage, healthy_page: StatusPage, config: Config, service_ids: set[str], text: str
) -> None:
    incident = replace(page.incidents[0], service_ids=frozenset(service_ids))
    assert texts(replace(healthy_page, incidents=(incident,)), config) == [text, HINT]


def test_problem_of_a_whole_zone(healthy_page: StatusPage, config: Config) -> None:
    zone = replace(healthy_page.zones[0], own_status=Status.MAJOR)
    page = replace(healthy_page, zones=(zone, *healthy_page.zones[1:]))
    assert texts(page, config) == ["CH-GVA-2", HINT]
    assert texts(page, config, zones="CH-DK-2") == ["HEALTHY"]


def test_problem_of_the_whole_page(healthy_page: StatusPage, config: Config) -> None:
    page = replace(healthy_page, unexplained_status=Status.MAJOR)
    assert texts(page, config) == ["Exoscale", HINT]


def test_wrong_settings(healthy_page: StatusPage, config: Config) -> None:
    assert texts(healthy_page, config, zones="none", **{"global": "none"}) == ["Check settings"]
    frames = status_frames(healthy_page, config, NOW, ["atlantis", "mars"])
    assert [f["text"] for f in frames] == ["Exoscale", "Check settings", "HEALTHY"]


def test_unavailable(config: Config) -> None:
    assert [f["text"] for f in unavailable_frames(config)] == ["Exoscale", "No data", HINT]


def test_texts_stay_short(page: StatusPage, config: Config) -> None:
    zones = tuple(replace(zone, name="A-VERY-LONG-ZONE-NAME") for zone in page.zones[:1])
    page = replace(page, zones=zones, incidents=page.incidents * 20)
    shown = texts(page, config)
    assert max(len(text) for text in shown) <= 18
    assert len(shown) <= 6
