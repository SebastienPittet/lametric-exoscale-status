from __future__ import annotations

import json
import ssl
import subprocess
import threading
from collections.abc import Iterator
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

from exoscale_status.config import Config
from exoscale_status.models import Status, StatusPage
from exoscale_status.notifier import IncidentWatcher, LaMetricClock, NotificationError


class FakeClock:
    def __init__(self) -> None:
        self.is_reachable = True
        self.notifications: list[tuple[str, str]] = []

    def notify(self, text: str, icon: str, priority: str, sound: str) -> None:
        if not self.is_reachable:
            raise NotificationError("unreachable")
        self.notifications.append((priority, text))


def test_each_incident_is_notified_once_then_resolved(
    page: StatusPage, healthy_page: StatusPage, config: Config
) -> None:
    clock = FakeClock()
    watcher = IncidentWatcher(clock, config)
    watcher.update(page)
    watcher.update(page)
    assert clock.notifications == [
        ("warning", "CH-GVA-2, DE-FRA-1: SKS cluster deployment issue"),
        ("warning", "[CH-DK-2] Compute outage"),
    ]
    clock.notifications.clear()
    watcher.update(healthy_page)
    watcher.update(healthy_page)
    assert clock.notifications == [
        ("info", "Resolved: SKS cluster deployment issue"),
        ("info", "Resolved: [CH-DK-2] Compute outage"),
    ]


def test_worsening_incident_is_notified_again(page: StatusPage, config: Config) -> None:
    clock = FakeClock()
    watcher = IncidentWatcher(clock, config)
    minor = replace(page, incidents=page.incidents[:1])
    critical = replace(page, incidents=(replace(page.incidents[0], status=Status.CRITICAL),))
    for current in (minor, critical, minor):
        watcher.update(current)
    assert [priority for priority, _ in clock.notifications] == ["warning", "critical"]


def test_retries_when_the_clock_was_unreachable(page: StatusPage, config: Config) -> None:
    clock = FakeClock()
    watcher = IncidentWatcher(clock, config)
    clock.is_reachable = False
    with pytest.raises(NotificationError):
        watcher.update(page)
    clock.is_reachable = True
    watcher.update(page)
    assert len(clock.notifications) == 2


class ClockHandler(BaseHTTPRequestHandler):
    """Records the requests like a real clock would receive them."""

    received: ClassVar[list[tuple[str, str | None, dict[str, object]]]] = []
    status = 201

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.received.append((self.path, self.headers["Authorization"], body))
        self.send_response(self.status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_args: object) -> None:
        pass


@pytest.fixture
def device(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[int, str]]:
    """HTTPS server with a self-signed certificate; yields its port and fingerprint."""
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(  # noqa: S603
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",  # noqa: S607
         "-subj", "/CN=lametric", "-keyout", key, "-out", cert],
        check=True, capture_output=True,
    )  # fmt: skip
    monkeypatch.setattr(ClockHandler, "received", [])
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server = HTTPServer(("127.0.0.1", 0), ClockHandler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port, sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()
    server.shutdown()
    server.server_close()


def test_notification_format(device: tuple[int, str]) -> None:
    port, fingerprint = device
    clock = LaMetricClock("127.0.0.1", "key", fingerprint, port)
    clock.notify("Outage", "124", priority="warning", sound="negative1")
    assert ClockHandler.received == [
        (
            "/api/v2/device/notifications",
            "Basic ZGV2OmtleQ==",  # dev:key
            {
                "priority": "warning",
                "model": {
                    "cycles": 3,
                    "frames": [{"icon": 124, "text": "Outage"}],
                    "sound": {"category": "notifications", "id": "negative1"},
                },
            },
        )
    ]


def test_api_key_is_not_sent_to_another_device(device: tuple[int, str]) -> None:
    clock = LaMetricClock("127.0.0.1", "key", "00" * 32, device[0])
    with pytest.raises(NotificationError):
        clock.notify("Outage", "124", priority="warning", sound="negative1")
    assert ClockHandler.received == []


def test_refused_notification(device: tuple[int, str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ClockHandler, "status", 401)
    port, fingerprint = device
    with pytest.raises(NotificationError, match="401"):
        LaMetricClock("127.0.0.1", "bad", fingerprint, port).notify("x", "1", "info", "cat")
