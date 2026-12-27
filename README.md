# lametric-exoscale-status

Shows the [Exoscale status page](https://exoscalestatus.com) on
[LaMetric Time](https://www.lametric.com/) clocks: incidents, ongoing
maintenances and upcoming maintenances. Each user chooses the global services,
zones and services to follow.

Only want the clock app? Install
[**Exoscale status**](https://apps.lametric.com/apps/exoscale_status/5807).

The project is a small web API, polled by the clocks that installed the app.

## Web API

| Endpoint | Content |
| --- | --- |
| `GET /api/v1/` | Frames displayed by the clock |
| `GET /api/v1/options` | Names accepted by each setting |
| `GET /api/v1/status` | Summary: overall status and counters |
| `GET /api/v1/zones` | Zones and their services |
| `GET /api/v1/services` | Global services |
| `GET /api/v1/incidents` | Active incidents |
| `GET /api/v1/maintenances` | Ongoing and upcoming maintenances |
| `GET /healthz` | Liveness probe |

### Settings

All `/api/v1/` endpoints except `options` accept these query parameters:

| Parameter | Selects | Example |
| --- | --- | --- |
| `global` | Global services | `Portal,DNS` |
| `zones` | Datacenters | `CH-GVA-2,DE-FRA-1` |
| `services` | Services, within the selected zones | `Compute,Object Storage SOS` |

- Values are comma-separated names, as listed by `/api/v1/options`. Case does
  not matter, and `object-storage-sos` works too.
- Empty or missing means **everything**; `none` means **nothing**.
- Without the `global` parameter, `services` may also name global services: this
  keeps clocks installed before `global` existed working.
- A name that does not exist shows `Check settings` on the clock.

`/api/v1/?global=none&zones=CH-GVA-2&services=Compute` only follows Compute in
Geneva.

### What the clock shows

The screen is small, so the icon tells what happens and the text only tells
where, or when. The details are on the [status page](https://exoscalestatus.com).

| Icon | Text | Meaning |
| --- | --- | --- |
| Green arrow up | `HEALTHY` | No incident in what the user follows |
| Fire | `CH-DK-2` | Critical incident |
| Red arrow down | `CH-DK-2` | Major incident |
| Yellow arrow down | `CH-DK-2` | Minor incident |
| Tools | `CH-DK-2` | Ongoing maintenance |
| Tools | `05 Jan` | Next maintenance planned within 7 days |
| Exoscale | `exoscalestatus.com` | Shown last, when there is an incident or a maintenance |
| Question mark | `Check settings` | A setting names something that does not exist, or selects nothing |
| Question mark | `No data` | StatusPal cannot be reached |

The place is a zone, `Global` for the global services, `3 zones` when there are
several, or `Exoscale` when StatusPal does not tell where.
A zone appears once, with its most severe problem.

### LaMetric app

In the [developer portal](https://developer.lametric.com), create an *Indicator
app* with the *Poll* communication type and the URL `https://<your host>/api/v1/`.
Add three user options whose ids are exactly `global`, `zones` and `services`,
and offer the names listed by `/api/v1/options`. LaMetric adds the choices of
each user to the URL.

## Deployment

### Container

```sh
docker compose up -d    # port 6000
```

The multi-arch image (`amd64`, `arm64`) is published as
`ghcr.io/sebastienpittet/lametric-exoscale-status`.

### Python application

Python 3.12 or later:

```sh
python3 -m venv .venv
.venv/bin/pip install .
.venv/bin/gunicorn -c python:exoscale_status.gunicorn_conf
```

### Configuration

[`exoscale_status/config.toml`](exoscale_status/config.toml) documents every
setting. To change some, copy it and set `EXOSCALE_STATUS_CONFIG` to the path of
your copy.

**Behind a reverse proxy, set `trusted_proxies`** (usually to `1`). Otherwise all
the clocks appear to have the IP address of the proxy and share one rate limit.

## Security

- No credentials anywhere: StatusPal is open data.
- Rate limit per client; `X-Forwarded-For` is ignored unless `trusted_proxies` is set.
- One StatusPal request per 30 s and per worker, whatever the number of clocks.
- User settings are reduced to `a-z`, `0-9` and `-` before any use.
- Errors are JSON without internal details; security headers on every response.
- The container runs unprivileged and cannot modify its code; `compose.yaml` also
  makes it read-only and drops all capabilities.

## Development

```
exoscale_status/
├── models.py         Status, Service, Zone, Notice, StatusPage
├── statuspal.py      downloads the StatusPal summary → StatusPage
├── cache.py          shares one download between the clocks
├── selection.py      user settings; StatusPage → the part the user follows
├── frames.py         StatusPage → frames of the clock
├── web.py            web API
├── security.py       rate limit and security headers
├── config.py, config.toml, gunicorn_conf.py
```

```sh
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/pytest
.venv/bin/ruff check .
.venv/bin/mypy exoscale_status tests
```

`requirements.txt` is the only list of runtime dependencies: the package and the
image both use it, and Dependabot keeps it up to date.

## Automation

One workflow, [`ci.yml`](.github/workflows/ci.yml):

| When | What |
| --- | --- |
| Pull request | Lint, types, tests on each supported Python version, and a real start of the container |
| Push to `master` | The same, then publication of the image if everything passed |
| Every night | The same, to pick up the security updates of the base image |

It can also be started by hand from the *Actions* tab. Images are tagged `latest`
and `sha-<commit>`; their contents (CycloneDX SBOM) are attached to the workflow run.

Dependabot proposes updates of the Python packages, the base image and the
actions once a month.
