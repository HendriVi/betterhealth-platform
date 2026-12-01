# syntax=docker/dockerfile:1
FROM python:3.12.12-slim-bookworm
WORKDIR /app
# Single filesystem-changing layer avoids repeated large VFS copies on rootless development hosts.
RUN --mount=type=bind,source=.,target=/src,readonly \
    --mount=from=ghcr.io/astral-sh/uv:0.9.9,source=/uv,target=/usr/local/bin/uv \
    --mount=type=secret,id=proxy_ca \
    mkdir -p /app && cp -a /src/. /app/ && cd /app && \
    if [ -f /run/secrets/proxy_ca ]; then export SSL_CERT_FILE=/run/secrets/proxy_ca; fi && \
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=hardlink uv sync --frozen --no-dev --no-install-project && \
    rm -rf /tmp/uv-cache && groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home app && chown -R 10001:10001 /app
ENV PYTHONPATH=/app/backend:/app PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 3000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "3000", "--no-access-log", "--no-proxy-headers"]
