from __future__ import annotations

from dataclasses import replace

import pytest

from exoscale_status.models import StatusPage
from exoscale_status.selection import Selection


def select(page: StatusPage, **settings: str) -> StatusPage:
    return Selection.parse(settings).apply(page)


def test_everything_by_default(page: StatusPage) -> None:
    assert select(page) == page
    assert select(page, zones="", services=" , ", **{"global": ""}) == page


def test_zones(page: StatusPage) -> None:
    selected = select(page, zones="ch-gva-2, DE-FRA-1")
    assert [zone.name for zone in selected.zones] == ["CH-GVA-2", "DE-FRA-1"]
    assert [n.id for n in selected.incidents] == ["101"]


def test_services_are_filtered_within_the_zones(page: StatusPage) -> None:
    selected = select(page, zones="CH-DK-2", services="Compute,API")
    assert [s.name for s in selected.zones[0].services] == ["API", "Compute"]
    assert [n.id for n in selected.incidents] == ["102"]
    assert len(selected.global_services) == 3


@pytest.mark.parametrize("name", ["Managed Kubernetes SKS", "managed-kubernetes-sks"])
def test_names_and_slugs_are_accepted(page: StatusPage, name: str) -> None:
    assert [n.id for n in select(page, services=name).incidents] == ["101"]


def test_global_services(page: StatusPage) -> None:
    selected = select(page, zones="none", **{"global": "Support Hotline"})
    assert [s.name for s in selected.services] == ["Support Hotline"]
    assert selected.incidents == ()
    assert [n.id for n in selected.maintenances] == ["201"]


def test_no_global_service(page: StatusPage) -> None:
    selected = select(page, **{"global": "none"})
    assert selected.global_services == ()
    assert [n.id for n in selected.maintenances] == ["301", "302"]


def test_maintenance_of_a_sub_service(page: StatusPage) -> None:
    assert [n.id for n in select(page, zones="DE-FRA-1", services="Concrete AI").maintenances] == [
        "201",
        "301",
    ]


@pytest.mark.parametrize(
    ("service_ids", "is_shown"),
    [
        ({"2"}, True),  # the selected zone as a whole
        ({"3"}, False),  # another zone as a whole
        (set(), True),  # not tied to anything: concerns everyone
        ({"999"}, True),
    ],
)
def test_notice_without_precise_service(
    page: StatusPage, service_ids: set[str], is_shown: bool
) -> None:
    incident = replace(page.incidents[0], service_ids=frozenset(service_ids))
    page = replace(page, incidents=(incident,))
    assert bool(select(page, zones="CH-GVA-2").incidents) is is_shown


def test_unknown_names(page: StatusPage) -> None:
    selection = Selection.parse({"zones": "CH-GVA-2,Atlantis", "global": "none"})
    assert selection.unknown_names(page) == ["atlantis"]


def test_clock_installed_before_the_global_setting(page: StatusPage) -> None:
    selection = Selection.parse({"services": "Portal,Compute", "zones": "Global,CH-DK-2"})
    assert [s.name for s in selection.apply(page).services] == ["Portal", "Compute"]
    assert selection.unknown_names(page) == []


def test_services_do_not_name_global_ones_when_global_is_set(page: StatusPage) -> None:
    selection = Selection.parse({"services": "Portal", "global": ""})
    assert len(selection.apply(page).global_services) == 3
    assert selection.unknown_names(page) == ["portal"]
