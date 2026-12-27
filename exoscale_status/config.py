"""Load the settings from a TOML file."""
from __future__ import annotations

import logging
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from exoscale_status.models import Status

DEFAULT_PATH = Path(__file__).with_name("config.toml")
PATH_VARIABLE = "EXOSCALE_STATUS_CONFIG"


class ConfigError(Exception):
    """The configuration file is missing or invalid."""


@dataclass(frozen=True)
class Config:
    """Application settings; see config.toml for their meaning."""

    statuspal_url: str
    timeout_seconds: float
    cache_seconds: float
    log_level: str
    rate_limit_per_minute: int
    trusted_proxies: int
    title: str
    status_page: str
    maintenance_days_ahead: int
    logo: str
    icons: dict[Status, str]

    def __post_init__(self) -> None:
        if not self.statuspal_url.startswith("https://"):
            raise ValueError("statuspal.url must start with https://")
        if min(self.timeout_seconds, self.cache_seconds, self.rate_limit_per_minute) <= 0:
            raise ValueError("timeouts, cache duration and rate limit must be positive")
        if min(self.trusted_proxies, self.maintenance_days_ahead) < 0:
            raise ValueError("trusted_proxies and maintenance_days_ahead cannot be negative")
        if self.log_level not in logging.getLevelNamesMapping():
            raise ValueError(f"unknown log level {self.log_level!r}")


def load_config(path: Path | None = None) -> Config:
    """Read the given file, else $EXOSCALE_STATUS_CONFIG, else the packaged one."""
    path = path or Path(os.environ.get(PATH_VARIABLE) or DEFAULT_PATH)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
        statuspal, server, clock, icons = (
            raw[table] for table in ("statuspal", "server", "clock", "icons")
        )
        return Config(
            statuspal_url=str(statuspal["url"]),
            timeout_seconds=float(statuspal["timeout_seconds"]),
            cache_seconds=float(statuspal["cache_seconds"]),
            log_level=str(server["log_level"]).upper(),
            rate_limit_per_minute=int(server["rate_limit_per_minute"]),
            trusted_proxies=int(server["trusted_proxies"]),
            title=str(clock["title"]),
            status_page=str(clock["status_page"]),
            maintenance_days_ahead=int(clock["maintenance_days_ahead"]),
            logo=str(icons["logo"]),
            icons={status: str(icons[status.value]) for status in Status},
        )
    except KeyError as exc:
        raise ConfigError(f"{path}: missing setting {exc}") from exc
    except (OSError, TypeError, ValueError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
