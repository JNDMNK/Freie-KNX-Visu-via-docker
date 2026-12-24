# syntax=docker/dockerfile:1

FROM --platform=$BUILDPLATFORM node:26.15.1-trixie-slim AS frontend
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npx vite build

FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.15.2-slim-trixie AS backend
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /opt/knx-visu/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --compile-bytecode --no-python-downloads

# A separate GPL-2.0-only program with its own environment, see importer/README.md.
FROM python:3.15.2-slim-trixie AS importer
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /opt/knx-visu/importer
COPY importer/pyproject.toml importer/uv.lock ./
RUN uv sync --locked --no-dev --compile-bytecode --no-python-downloads

FROM python:3.15.2-slim-trixie
# The weekly workflow changes this file when a rebuild fixes vulnerabilities.
COPY docker/base-refresh.txt /opt/knx-visu/
# Security fixes that Debian released after the base image was built. pip is not needed.
RUN apt-get update -o APT::Update::Error-Mode=any \
    && apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/* \
    && pip uninstall -y pip
WORKDIR /opt/knx-visu/backend
COPY --from=backend /opt/knx-visu/backend/.venv ./.venv
COPY backend/ ./
COPY --from=importer /opt/knx-visu/importer/.venv /opt/knx-visu/importer/.venv
COPY importer/knx_project_export.py importer/README.md importer/LICENSE /opt/knx-visu/importer/
COPY --from=frontend /src/dist /opt/knx-visu/frontend/dist
COPY version.txt LICENSE /opt/knx-visu/
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod 755 /usr/local/bin/entrypoint.sh \
    && ln -s /usr/local/bin/entrypoint.sh /usr/local/bin/knx-visu

ENV PATH=/opt/knx-visu/backend/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    KNXVISU_DATA_DIR=/data \
    PORT=3004 \
    PUID=99 \
    PGID=100 \
    TZ=Europe/Berlin
VOLUME /data
EXPOSE 3004
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request as r; r.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/health', timeout=4)"]
ENTRYPOINT ["entrypoint.sh"]
