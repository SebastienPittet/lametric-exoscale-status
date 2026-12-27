"""Rate limiting and HTTP security headers."""
from __future__ import annotations

import threading
import time
from collections import Counter

from flask import Flask, Response, jsonify, request
from werkzeug.middleware.proxy_fix import ProxyFix

from exoscale_status.config import Config

WINDOW_SECONDS = 60
#: Bounds the memory used when requests come from very many addresses.
MAX_CLIENTS = 10_000

HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}


class RateLimiter:
    """Count the requests of each client; counters restart every minute."""

    def __init__(self, max_requests: int) -> None:
        self._max_requests = max_requests
        self._lock = threading.Lock()
        self._window_ends_at = 0.0
        self._requests: Counter[str] = Counter()

    def allow(self, client: str) -> bool:
        """Record a request; return False when the client made too many."""
        with self._lock:
            now = time.monotonic()
            if now >= self._window_ends_at:
                self._requests.clear()
                self._window_ends_at = now + WINDOW_SECONDS
            if client not in self._requests and len(self._requests) >= MAX_CLIENTS:
                del self._requests[next(iter(self._requests))]  # forget the oldest one
            self._requests[client] += 1
            return self._requests[client] <= self._max_requests


def secure(app: Flask, config: Config) -> None:
    """Apply the rate limit and the security headers to every route."""
    if config.trusted_proxies:
        app.wsgi_app = ProxyFix(  # type: ignore[method-assign]
            app.wsgi_app, x_for=config.trusted_proxies, x_proto=0
        )
    limiter = RateLimiter(config.rate_limit_per_minute)

    @app.before_request
    def limit_rate() -> Response | None:
        # Health checks must succeed even when a proxy hides all the clients.
        if request.path == "/healthz" or limiter.allow(request.remote_addr or ""):
            return None
        response = jsonify(error="too_many_requests")
        response.status_code = 429
        response.headers["Retry-After"] = str(WINDOW_SECONDS)
        return response

    @app.after_request
    def add_headers(response: Response) -> Response:
        response.headers.update(HEADERS)
        return response
