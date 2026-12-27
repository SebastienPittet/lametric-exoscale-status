from __future__ import annotations

import threading
import time

import pytest

from exoscale_status.cache import CachedStatusPage
from exoscale_status.models import StatusPage
from exoscale_status.statuspal import StatusPalError


def test_fetches_again_after_expiry(page: StatusPage) -> None:
    calls: list[int] = []

    def fetch() -> StatusPage:
        calls.append(1)
        return page

    cache = CachedStatusPage(fetch, seconds=0.05)
    assert cache.get() is cache.get() is page
    assert len(calls) == 1
    time.sleep(0.06)
    cache.get()
    assert len(calls) == 2


def test_failures_are_cached_then_recovered(page: StatusPage) -> None:
    outcomes: list[StatusPage | None] = [None, page]

    def fetch() -> StatusPage:
        outcome = outcomes.pop(0)
        if outcome is None:
            raise StatusPalError("down")
        return outcome

    cache = CachedStatusPage(fetch, seconds=0.05)
    for _ in range(3):
        with pytest.raises(StatusPalError):
            cache.get()
    assert len(outcomes) == 1
    time.sleep(0.06)
    assert cache.get() is page


def test_concurrent_requests_share_one_fetch(page: StatusPage) -> None:
    calls: list[int] = []

    def fetch() -> StatusPage:
        calls.append(1)
        time.sleep(0.05)
        return page

    cache = CachedStatusPage(fetch, seconds=60)
    threads = [threading.Thread(target=cache.get) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(calls) == 1
