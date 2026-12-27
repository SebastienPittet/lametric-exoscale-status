"""Pop up a notification on a LaMetric Time clock when an incident starts or ends.

A clock only accepts notifications from its local network, so this program is
run by the owner of a clock, at home or in the office:

    LAMETRIC_HOST=192.168.1.20 LAMETRIC_API_KEY=... LAMETRIC_CERT_SHA256=... \\
        python -m exoscale_status.notifier

EXOSCALE_GLOBAL, EXOSCALE_ZONES and EXOSCALE_SERVICES optionally restrict the
incidents, with the same values as the settings of the LaMetric app.
"""
from __future__ import annotations

import logging
import os
import signal
import sys
import time
from typing import Protocol

import urllib3

from exoscale_status.config import Config, ConfigError, load_config
from exoscale_status.frames import describe
from exoscale_status.models import Notice, Status, StatusPage
from exoscale_status.selection import Selection
from exoscale_status.statuspal import StatusPalClient, StatusPalError

logger = logging.getLogger(__name__)

POLL_SECONDS = 60


class NotificationError(Exception):
    """The clock did not accept the notification."""


class Clock(Protocol):
    """Anything able to display a notification."""

    def notify(self, text: str, icon: str, priority: str, sound: str) -> None: ...


class LaMetricClock:
    """A clock of the local network, reached through its HTTPS API.

    Clocks have a self-signed certificate. Its fingerprint is checked, so that
    the API key is never sent to another device.
    """

    def __init__(self, host: str, api_key: str, cert_sha256: str, port: int = 4343) -> None:
        self._url = f"https://{host}:{port}/api/v2/device/notifications"
        self._headers = urllib3.make_headers(basic_auth=f"dev:{api_key}")
        self._http = urllib3.PoolManager(
            cert_reqs="CERT_NONE", assert_fingerprint=cert_sha256, timeout=5, retries=False
        )

    def notify(self, text: str, icon: str, priority: str, sound: str) -> None:
        body = {
            "priority": priority,
            "model": {
                "cycles": 3,
                "frames": [{"icon": int(icon) if icon.isdigit() else icon, "text": text}],
                "sound": {"category": "notifications", "id": sound},
            },
        }
        try:
            response = self._http.request("POST", self._url, json=body, headers=self._headers)
        except urllib3.exceptions.HTTPError as exc:
            raise NotificationError(f"clock unreachable: {exc}") from exc
        if response.status >= 300:
            raise NotificationError(f"clock answered HTTP {response.status}")


class IncidentWatcher:
    """Compare successive status pages and notify the differences."""

    def __init__(self, clock: Clock, config: Config) -> None:
        self._clock = clock
        self._icons = config.icons
        self._notified: dict[str, Notice] = {}

    def update(self, page: StatusPage) -> None:
        """Notify new, worsened and resolved incidents.

        An incident is only remembered once the clock accepted the notification:
        after a NotificationError, the next update tries again.
        """
        for incident in page.incidents:
            known = self._notified.get(incident.id)
            if known is None or incident.status.severity > known.status.severity:
                critical = incident.status is Status.CRITICAL
                self._clock.notify(
                    describe(incident, page),
                    self._icons[incident.status],
                    # "critical" wakes the clock up, even at night.
                    priority="critical" if critical else "warning",
                    sound="negative1",
                )
                self._notified[incident.id] = incident

        active = {incident.id for incident in page.incidents}
        for incident in list(self._notified.values()):
            if incident.id not in active:
                self._clock.notify(
                    f"Resolved: {incident.title}",
                    self._icons[Status.OK],
                    priority="info",
                    sound="positive1",
                )
                del self._notified[incident.id]


def main() -> None:
    """Watch the status page until the program is stopped."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # sent by "docker stop"
    try:
        config = load_config()
        clock = LaMetricClock(
            host=os.environ["LAMETRIC_HOST"],
            api_key=os.environ["LAMETRIC_API_KEY"],
            cert_sha256=os.environ["LAMETRIC_CERT_SHA256"],
        )
    except KeyError as exc:
        sys.exit(f"missing environment variable {exc}")
    except ConfigError as exc:
        sys.exit(str(exc))
    logging.basicConfig(level=config.log_level)

    selection = Selection.parse(
        {
            setting: os.environ.get(f"EXOSCALE_{setting.upper()}", "")
            for setting in ("global", "zones", "services")
        }
    )
    client = StatusPalClient(config)
    watcher = IncidentWatcher(clock, config)
    logger.info("Watching Exoscale incidents")
    while True:
        try:
            page = client.fetch()
            if unknown_names := selection.unknown_names(page):
                logger.warning("Unknown settings: %s", ", ".join(unknown_names))
            watcher.update(selection.apply(page))
        except (StatusPalError, NotificationError) as exc:
            logger.warning("%s; trying again in %d s", exc, POLL_SECONDS)
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
