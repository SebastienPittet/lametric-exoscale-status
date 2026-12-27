# syntax=docker/dockerfile:1

# Moving tag: the nightly build picks up the latest security updates, and
# Dependabot proposes the next Python versions.
FROM python:3.15-alpine

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Dependencies first: this layer stays cached until requirements.txt changes.
COPY requirements.txt ./
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt

# The code stays owned by root, so the application cannot modify itself, and is
# readable whatever the file permissions on the machine that builds the image.
COPY --chmod=u=rwX,go=rX exoscale_status/ ./exoscale_status/

RUN addgroup -S app && adduser -S -G app app
USER app

EXPOSE 6000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD wget -qO- http://127.0.0.1:6000/healthz || exit 1

CMD ["gunicorn", "-c", "python:exoscale_status.gunicorn_conf"]
