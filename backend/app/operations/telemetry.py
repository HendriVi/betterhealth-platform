"""Local, minimized operational metrics; no request bodies, query strings or identifiers."""

import json
import logging
import secrets
import threading
import time
from collections import Counter
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import get_settings

lock = threading.Lock()
counts: Counter = Counter()
latency: Counter = Counter()
logger = logging.getLogger("betterhealth.operations")
router = APIRouter(tags=["operational monitoring"])


class OperationalTelemetry(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        identifier = str(uuid4())
        start = time.monotonic()
        request.state.request_id = identifier
        try:
            response = await call_next(request)
        except Exception as exc:
            logger.error(
                json.dumps(
                    {
                        "event": "request_failed",
                        "request_id": identifier,
                        "error_type": type(exc).__name__,
                    }
                )
            )
            response = JSONResponse(
                {
                    "error": {
                        "code": "internal",
                        "message": "The service could not complete this request",
                        "request_id": identifier,
                    }
                },
                status_code=500,
            )
        route = getattr(request.scope.get("route"), "path", "unmatched")
        elapsed = time.monotonic() - start
        with lock:
            counts[(route, response.status_code)] += 1
            for bound in [0.05, 0.2, 1.0, 5.0, float("inf")]:
                if elapsed <= bound:
                    latency[bound] += 1
        response.headers["X-Request-ID"] = identifier
        if response.status_code >= 500:
            logger.warning(
                json.dumps(
                    {
                        "event": "server_error",
                        "request_id": identifier,
                        "route": route,
                        "status": response.status_code,
                    }
                )
            )
        return response


@router.get("/metrics", include_in_schema=False)
def metrics(authorization: str = Header(default="")):
    key = get_settings().ops_token
    if not key or not secrets.compare_digest(authorization, "Bearer " + key):
        raise HTTPException(401, "Operations token required")
    lines = ["# TYPE betterhealth_http_requests_total counter"]
    with lock:
        for (route, status), n in sorted(counts.items()):
            lines.append(
                f'betterhealth_http_requests_total{{route="{route}",status="{status}"}} {n}'
            )
        for bound, n in sorted(latency.items()):
            lines.append(
                f'betterhealth_request_duration_seconds_bucket{{le="{bound if bound != float("inf") else "+Inf"}"}} {n}'
            )
    return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
