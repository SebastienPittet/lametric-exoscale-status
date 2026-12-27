from __future__ import annotations

from pathlib import Path

import pytest

from exoscale_status.config import DEFAULT_PATH, PATH_VARIABLE, ConfigError, load_config
from exoscale_status.models import Status


def test_packaged_config_is_valid() -> None:
    config = load_config()
    assert config.statuspal_url.endswith("/exoscalestatus/summary")
    assert set(config.icons) == set(Status)


def test_environment_variable_selects_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "custom.toml"
    path.write_text(DEFAULT_PATH.read_text().replace('title = "Exoscale"', 'title = "Custom"'))
    monkeypatch.setenv(PATH_VARIABLE, str(path))
    assert load_config().title == "Custom"


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("cache_seconds = 30", "", "missing setting 'cache_seconds'"),
        ("[icons]", "[pictures]", "missing setting 'icons'"),
        ("cache_seconds = 30", "cache_seconds = 0", "must be positive"),
        ("cache_seconds = 30", 'cache_seconds = "soon"', "could not convert"),
        ("trusted_proxies = 0", "trusted_proxies = -1", "cannot be negative"),
        ('"INFO"', '"LOUD"', "unknown log level"),
        ('url = "https://', 'url = "http://', "must start with https://"),
        ("[server]", "[server", "custom.toml"),
    ],
)
def test_invalid_config(tmp_path: Path, old: str, new: str, message: str) -> None:
    path = tmp_path / "custom.toml"
    path.write_text(DEFAULT_PATH.read_text().replace(old, new))
    with pytest.raises(ConfigError, match=message):
        load_config(path)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_config(tmp_path / "missing.toml")
