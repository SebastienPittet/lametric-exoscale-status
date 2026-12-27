"""HTTP API polled by the LaMetric Time clocks."""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from flask import Flask, Response, jsonify, request
from werkzeug.exceptions import HTTPException

from exoscale_status import __version__
from exoscale_status.cache import CachedStatusPage
from exoscale_status.config import Config, load_config
from exoscale_status.frames import status_frames, unavailable_frames
from exoscale_status.models import Notice, Service, Status, StatusPage
from exoscale_status.security import secure
from exoscale_status.selection import Selection
from exoscale_status.statuspal import StatusPalClient, StatusPalError

#: Vocabulary of the "current_status" field of /api/v1/status.
PAGE_STATUS = {
    Status.OK: "operational",
    Status.MAINTENANCE: "operational",
    Status.UNKNOWN: "unknown",
    Status.MINOR: "degraded",
    Status.MAJOR: "unavailable",
    Status.CRITICAL: "unavailable",
}


def create_app(
    config: Config | None = None, fetch: Callable[[], StatusPage] | None = None
) -> Flask:
    """Build the application; tests provide their own config and fetch function."""
    config = config or load_config()
    logging.basicConfig(level=config.log_level)
    cache = CachedStatusPage(fetch or StatusPalClient(config).fetch, config.cache_seconds)

    app = Flask(__name__, static_folder=None)
    secure(app, config)

    def selected_page() -> StatusPage:
        return Selection.parse(request.args).apply(cache.get())

    @app.get("/")
    def index() -> Response:
        return jsonify(
            name="lametric-exoscale-status",
            version=__version__,
            endpoints=sorted(rule.rule for rule in app.url_map.iter_rules()),
            example="/api/v1/?global=Portal&zones=CH-GVA-2,DE-FRA-1&services=Compute,API",
        )

    @app.get("/healthz")
    def healthz() -> Response:
        return jsonify(status="ok")

    @app.get("/api/v1/")
    def clock() -> Response:
        selection = Selection.parse(request.args)
        try:
            page = cache.get()
        except StatusPalError:
            # Answer 200 anyway: the clock must not keep showing an old status.
            return jsonify(frames=unavailable_frames(config))
        frames = status_frames(
            selection.apply(page), config, datetime.now(UTC), selection.unknown_names(page)
        )
        return jsonify(frames=frames)

    @app.get("/api/v1/options")
    def options() -> Response:
        """Values accepted by each setting, to configure the LaMetric app."""
        page = cache.get()
        return jsonify(
            {
                "global": [service.name for service in page.global_services],
                "zones": [zone.name for zone in page.zones],
                "services": sorted({s.name for zone in page.zones for s in zone.services}),
            }
        )

    @app.get("/api/v1/status")
    def status() -> Response:
        page = selected_page()
        return jsonify(
            current_status=PAGE_STATUS[page.status],
            fetched_at=page.fetched_at.isoformat(),
            impacted_services=sum(s.status is not Status.OK for s in page.services),
            active_incidents=len(page.incidents),
            maintenances=len(page.maintenances),
        )

    @app.get("/api/v1/zones")
    def zones() -> Response:
        return jsonify(
            zones=[
                {
                    "name": zone.name,
                    "slug": zone.slug,
                    "status": zone.status,
                    "services": [_service_json(service) for service in zone.services],
                }
                for zone in selected_page().zones
            ]
        )

    @app.get("/api/v1/services")
    def services() -> Response:
        return jsonify(services=[_service_json(s) for s in selected_page().global_services])

    @app.get("/api/v1/incidents")
    def incidents() -> Response:
        return jsonify(incidents=[_notice_json(n) for n in selected_page().incidents])

    @app.get("/api/v1/maintenances")
    def maintenances() -> Response:
        return jsonify(maintenances=[_notice_json(n) for n in selected_page().maintenances])

    @app.errorhandler(StatusPalError)
    def upstream_error(_error: StatusPalError) -> tuple[Response, int]:
        return jsonify(error="upstream_unavailable"), 503

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException) -> tuple[Response, int]:
        """Answer in JSON, without details: 404 -> {"error": "not_found"}."""
        return jsonify(error=error.name.lower().replace(" ", "_")), error.code or 500

    return app


def _service_json(service: Service) -> dict[str, object]:
    return {
        "id": service.id,
        "name": service.name,
        "slug": service.slug,
        "status": service.status,
    }


def _notice_json(notice: Notice) -> dict[str, object]:
    return {
        "id": notice.id,
        "title": notice.title,
        "description": notice.description,
        "severity": notice.status,
        "status": notice.phase,
        "lifecycle": "pending" if notice.is_upcoming(datetime.now(UTC)) else "active",
        "starts_at": notice.starts_at.isoformat() if notice.starts_at else None,
        "ends_at": notice.ends_at.isoformat() if notice.ends_at else None,
    }
