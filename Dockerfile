# syntax=docker/dockerfile:1
FROM python:3.12.14-slim-bookworm
RUN --mount=type=bind,source=.,target=/src,readonly \
    --mount=from=ghcr.io/astral-sh/uv:0.9.9,source=/uv,target=/usr/local/bin/uv \
    --mount=type=secret,id=proxy_ca \
    mkdir -p /app && cp -a /src/. /app/ && cd /app && \
    if [ -f /run/secrets/proxy_ca ]; then export SSL_CERT_FILE=/run/secrets/proxy_ca; fi && \
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=hardlink uv sync --frozen --no-dev --no-install-project && \
    find /app/.venv -type d -name __pycache__ -prune -exec rm -rf '{}' + && \
    find /app/.venv/lib/python3.12/site-packages/botocore/data -mindepth 1 -maxdepth 1 -type d ! -name s3 ! -name sts -exec rm -rf {} + && \
    rm -rf /usr/local/lib/python3.12/ensurepip /usr/local/lib/python3.12/idlelib /usr/local/lib/python3.12/tkinter /usr/local/lib/python3.12/site-packages/pip* && \
    rm -rf /tmp/uv-cache /app/frontend/src /app/frontend/tests && \
    groupadd --gid 10001 app && useradd --uid 10001 --gid app --no-create-home app && chown -R 10001:10001 /app
ENV PYTHONPATH=/app/backend:/app PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
USER 10001:10001
ENTRYPOINT ["sh", "/app/scripts/runtime_entrypoint.sh"]
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:3000/health/ready')"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "3000", "--no-access-log", "--no-proxy-headers"]
