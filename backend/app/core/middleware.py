import hashlib
import threading
import time
from collections import defaultdict

from redis import Redis
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import get_settings


class SecurityMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self.local = defaultdict(list)
        self.lock = threading.Lock()
        self.redis = Redis.from_url(
            get_settings().redis_url, socket_connect_timeout=0.2, socket_timeout=0.2
        )

    async def dispatch(self, request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"} and (
            request.url.path.startswith("/api/v1/auth/browser")
            or (request.cookies.get("bh_access") and not request.headers.get("authorization"))
        ):
            import secrets
            from urllib.parse import urlparse

            csrf = request.cookies.get("bh_csrf", "")
            origin = request.headers.get("origin")
            if (
                not csrf
                or not secrets.compare_digest(csrf, request.headers.get("x-bh-csrf", ""))
                or (origin and urlparse(origin).netloc != request.headers.get("host"))
            ):
                return JSONResponse(
                    {"error": {"code": "csrf", "message": "Refresh the page and retry"}},
                    status_code=403,
                )
        settings = get_settings()
        if (
            settings.environment in {"staging", "production"}
            and not settings.product_activation
            and request.url.path.startswith(
                ("/api/v1/product", "/api/v1/auth/browser", "/api/v1/commerce")
            )
        ):
            return JSONResponse(
                {
                    "error": {
                        "code": "release_gate",
                        "message": "Product release requires independent clinical, legal and security review",
                    }
                },
                status_code=503,
            )
        if (
            request.headers.get("content-length", "").isdigit()
            and int(request.headers["content-length"]) > settings.max_upload_bytes + 1_000_000
        ):
            return JSONResponse(
                {"error": {"code": "too_large", "message": "Request too large"}}, status_code=413
            )
        client = request.client.host if request.client else "unknown"
        scope = "auth" if request.url.path.startswith("/api/v1/auth") else "api"
        key = hashlib.sha256((client + scope).encode()).hexdigest()
        cap = 30 if scope == "auth" else 600
        now = time.time()
        if settings.environment in {"staging", "production"}:
            try:
                # Atomic fixed-window increment and expiry; no identifiable clinical payload in Redis.
                count = self.redis.eval(
                    "local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],60) end; return n",
                    1,
                    "rate:" + key,
                )
                limited = count > cap
            except Exception:
                return JSONResponse(
                    {"error": {"code": "unavailable", "message": "Rate-limiter unavailable"}},
                    status_code=503,
                )
        else:
            with self.lock:
                self.local[key] = [t for t in self.local[key] if t > now - 60]
                limited = len(self.local[key]) >= cap
                self.local[key].append(now)
        if limited:
            return JSONResponse(
                {"error": {"code": "rate_limit", "message": "Try again later"}},
                status_code=429,
                headers={"Retry-After": "60"},
            )
        response = await call_next(request)
        response.headers.update(
            {
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
            }
        )
        if settings.environment in {"staging", "production"}:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
            )
            response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response
