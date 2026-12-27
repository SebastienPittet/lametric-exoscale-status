from __future__ import annotations

from dataclasses import replace

from exoscale_status.config import Config
from exoscale_status.frames import MAX_FRAMES, MAX_TEXT_LENGTH, status_frames, unavailable_frames
from exoscale_status.models import Status, StatusPage
from exoscale_status.selection import Selection
from tests.conftest import NOW


def texts(page: StatusPage, config: Config) -> list[str]:
    return [frame["text"] for frame in status_frames(page, config, NOW)]


def test_healthy(healthy_page: StatusPage, config: Config) -> None:
    assert status_frames(healthy_page, config, NOW) == [
        {"icon": config.logo, "text": "Exoscale"},
        {"icon": config.icons[Status.OK], "text": "HEALTHY"},
    ]


def test_problems_then_upcoming_maintenances(page: StatusPage, config: Config) -> None:
    icons = config.icons
    assert status_frames(page, config, NOW) == [
        {"icon": config.logo, "text": "Exoscale"},
        {"icon": icons[Status.MAJOR], "text": "[CH-DK-2] Compute outage"},
        {"icon": icons[Status.MINOR], "text": "CH-GVA-2, DE-FRA-1: SKS cluster deployment issue"},
        {
            "icon": icons[Status.MAINTENANCE],
            "text": "Ongoing: [Phone system] Emergency system upgrade",
        },
        # 23:00 UTC is midnight in Zurich. The maintenance of the 30th is too far away.
        {
            "icon": icons[Status.MAINTENANCE],
            "text": "05 Jan 00:00 DE-FRA-1: Dedicated Inference update",
        },
    ]


def test_healthy_selection_despite_problems_elsewhere(page: StatusPage, config: Config) -> None:
    selected = Selection.parse({"global": "Portal", "zones": "CH-DK-2", "services": "API"})
    assert texts(selected.apply(page), config) == ["Exoscale", "HEALTHY"]


def test_upcoming_maintenance_is_still_healthy(page: StatusPage, config: Config) -> None:
    page = Selection.parse({"global": "none", "services": "Concrete AI"}).apply(page)
    assert texts(page, config)[1:] == [
        "HEALTHY",
        "05 Jan 00:00 DE-FRA-1: Dedicated Inference update",
    ]


def test_service_in_trouble_without_notice(page: StatusPage, config: Config) -> None:
    page = replace(page, incidents=(), maintenances=())
    assert texts(page, config)[1:] == [
        "CH-GVA-2 Managed Kubernetes SKS",
        "CH-DK-2 Compute",
        "DE-FRA-1 Managed Kubernetes SKS",
    ]


def test_maintenance_does_not_hide_an_outage(page: StatusPage, config: Config) -> None:
    maintenance = replace(page.maintenances[0], title="Upgrade", service_ids=frozenset({"3", "32"}))
    page = Selection.parse({"zones": "CH-DK-2"}).apply(
        replace(page, incidents=(), maintenances=(maintenance,))
    )
    assert status_frames(page, config, NOW)[1:] == [
        {"icon": config.icons[Status.MAJOR], "text": "CH-DK-2 Compute"},
        {"icon": config.icons[Status.MAINTENANCE], "text": "Ongoing: CH-DK-2: Upgrade"},
    ]


def test_problem_of_a_whole_zone(healthy_page: StatusPage, config: Config) -> None:
    zone = replace(healthy_page.zones[0], own_status=Status.MAJOR)
    page = replace(healthy_page, zones=(zone, *healthy_page.zones[1:]))
    assert texts(page, config) == ["Exoscale", "CH-GVA-2"]
    assert texts(Selection.parse({"zones": "CH-DK-2"}).apply(page), config)[1:] == ["HEALTHY"]


def test_problem_of_the_whole_page(healthy_page: StatusPage, config: Config) -> None:
    page = replace(healthy_page, unexplained_status=Status.MAJOR)
    assert texts(page, config) == ["Exoscale", "Status: major"]


def test_many_zones_are_counted(page: StatusPage, config: Config) -> None:
    zones = tuple(replace(page.zones[0], name=f"ZONE-{n}") for n in range(4))
    page = replace(page, zones=zones, incidents=page.incidents[:1])
    assert texts(page, config)[1] == "4 zones: SKS cluster deployment issue"


def test_nothing_selected(page: StatusPage, config: Config) -> None:
    page = Selection.parse({"global": "none", "zones": "none"}).apply(page)
    assert texts(page, config) == ["Exoscale", "Nothing selected"]


def test_unknown_setting_is_reported(healthy_page: StatusPage, config: Config) -> None:
    frames = status_frames(healthy_page, config, NOW, ["atlantis"])
    assert [f["text"] for f in frames] == ["Exoscale", "Unknown setting: atlantis", "HEALTHY"]


def test_unknown_settings_leave_room_for_incidents(page: StatusPage, config: Config) -> None:
    frames = status_frames(page, config, NOW, [f"typo-{n}" for n in range(30)])
    assert frames[1]["text"].startswith("Unknown setting: typo-0, typo-1")
    assert frames[2]["text"] == "[CH-DK-2] Compute outage"


def test_limits(page: StatusPage, config: Config) -> None:
    incident = replace(page.incidents[1], title="x" * 200)
    page = replace(page, incidents=(incident,) * 20, maintenances=())
    frames = texts(page, config)
    assert len(frames) == MAX_FRAMES
    assert len(frames[1]) == MAX_TEXT_LENGTH
    # 20 incidents and the 2 SKS services they do not explain, 13 of them displayed
    assert frames[-1] == "+9 more"


def test_unavailable(config: Config) -> None:
    assert [f["text"] for f in unavailable_frames(config)] == ["Exoscale", "Status unavailable"]
