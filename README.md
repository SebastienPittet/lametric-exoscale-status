# lametric-exoscale-status

Shows the [Exoscale status page](https://exoscalestatus.com) on
[LaMetric Time](https://www.lametric.com/) clocks: incidents, ongoing
maintenances and upcoming maintenances. Each user chooses the global services,
zones and services to follow.

Only want the clock app? Install
[**Exoscale status**](https://apps.lametric.com/apps/exoscale_status/5807).

The project contains two programs:

- the **web API**, polled by all the clocks that installed the app;
- the **notifier** (optional), which you run on your own network to make your
  clock ring when an incident starts, gets worse or is resolved.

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
- A name that does not exist shows `Unknown setting: …` on the clock.

`/api/v1/?global=none&zones=CH-GVA-2&services=Compute` only follows Compute in
Geneva.

### What the clock shows

1. Incidents, the most severe first
2. Ongoing maintenances
3. Services in trouble that no incident or maintenance explains
4. `HEALTHY`, when there is none of the above
5. Maintenances of the next 7 days, in the time zone of the status page

If StatusPal cannot be reached, the clock shows `Status unavailable`.

### LaMetric app

In the [developer portal](https://developer.lametric.com), create an *Indicator
app* with the *Poll* communication type and the URL `https://<your host>/api/v1/`.
Add three user options whose ids are exactly `global`, `zones` and `services`,
and offer the names listed by `/api/v1/options`. LaMetric adds the choices of
each user to the URL.

## Notifier

LaMetric clocks only accept notifications from their local network, with their
own API key. The public web API therefore cannot send them: run the notifier on
a machine that can reach your clock.

| Variable | Value |
| --- | --- |
| `LAMETRIC_HOST` | IP address of the clock |
| `LAMETRIC_API_KEY` | From the LaMetric app (*Device → Settings → Device API Key*) or the developer portal (*My Devices*) |
| `LAMETRIC_CERT_SHA256` | Fingerprint of the clock's certificate, see below |
| `EXOSCALE_GLOBAL`, `EXOSCALE_ZONES`, `EXOSCALE_SERVICES` | Optional, same values as the settings above |

The clock has a self-signed certificate. The notifier checks its fingerprint, so
that your API key is only ever sent to your clock. To read it:

```sh
openssl s_client -connect <clock ip>:4343 </dev/null 2>/dev/null | openssl x509 -noout -fingerprint -sha256
```

Incidents already in progress when the notifier starts are notified.

## Deployment

### Container

```sh
docker compose up -d                                # web API, on port 6000
docker compose --profile notifier up -d notifier    # notifier, variables in .env
```

The multi-arch image (`amd64`, `arm64`) is published as
`ghcr.io/sebastienpittet/lametric-exoscale-status`.

### Python application

Python 3.12 or later:

```sh
python3 -m venv .venv
.venv/bin/pip install .
.venv/bin/gunicorn -c python:exoscale_status.gunicorn_conf    # web API
.venv/bin/exoscale-status-notifier                            # notifier
```

### Configuration

[`exoscale_status/config.toml`](exoscale_status/config.toml) documents every
setting. To change some, copy it and set `EXOSCALE_STATUS_CONFIG` to the path of
your copy.

**Behind a reverse proxy, set `trusted_proxies`** (usually to `1`). Otherwise all
the clocks appear to have the IP address of the proxy and share one rate limit.

## Security

- No credentials in the web API: StatusPal is open data.
- Rate limit per client; `X-Forwarded-For` is ignored unless `trusted_proxies` is set.
- One StatusPal request per 30 s and per worker, whatever the number of clocks.
- User settings are reduced to `a-z`, `0-9` and `-` before any use.
- Errors are JSON without internal details; security headers on every response.
- The container runs unprivileged and cannot modify its code; `compose.yaml` also
  makes it read-only and drops all capabilities.
- The notifier only talks to a clock whose certificate fingerprint matches.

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
├── notifier.py       notifications on the local network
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
