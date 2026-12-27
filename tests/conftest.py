"""Shared fixtures.

summary.json has the structure of the real StatusPal API, with fewer zones and
services. At NOW, it contains two incidents, one ongoing maintenance and two
upcoming ones.
"""
from __future__ import annotations

import json
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from exoscale_status.config import Config, load_config
from exoscale_status.models import StatusPage
from exoscale_status.statuspal import parse_summary

NOW = datetime(2026, 1, 2, 10, 0, tzinfo=UTC)


@pytest.fixture
def config() -> Config:
    return load_config()


@pytest.fixture
def summary() -> dict[str, Any]:
    """Raw JSON, with several problems in progress."""
    path = Path(__file__).parent / "fixtures" / "summary.json"
    payload: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return payload


@pytest.fixture
def page(summary: dict[str, Any]) -> StatusPage:
    return parse_summary(summary)


@pytest.fixture
def healthy_summary(summary: dict[str, Any]) -> dict[str, Any]:
    """The same JSON, on a good day."""
    summary = deepcopy(summary)
    for notices in ("incidents", "maintenances", "upcoming_maintenances"):
        summary[notices] = []
    summary["status_page"]["current_incident_type"] = None
    for entry in summary["services"]:
        for service in entry["children"]:
            service["current_incident_type"] = None
    return summary


@pytest.fixture
def healthy_page(healthy_summary: dict[str, Any]) -> StatusPage:
    return parse_summary(healthy_summary)
