"""Share one StatusPal request between all the clocks."""
from __future__ import annotations

import threading
import time
from collections.abc import Callable

from exoscale_status.models import StatusPage
from exoscale_status.statuspal import StatusPalError


class CachedStatusPage:
    """Remember the outcome of the last fetch, success or failure.

    Failures are remembered too, so an outage of StatusPal is not made worse by
    every clock retrying. The lock ensures a single fetch at a time.
    """

    def __init__(self, fetch: Callable[[], StatusPage], seconds: float) -> None:
        self._fetch = fetch
        self._seconds = seconds
        self._lock = threading.Lock()
        self._expires_at = float("-inf")
        self._page: StatusPage | None = None

    def get(self) -> StatusPage:
        """Return the current status page or raise StatusPalError."""
        with self._lock:
            if time.monotonic() >= self._expires_at:
                try:
                    self._page = self._fetch()
                except StatusPalError:
                    self._page = None
                self._expires_at = time.monotonic() + self._seconds
            if self._page is None:
                raise StatusPalError("status page unavailable")
            return self._page
