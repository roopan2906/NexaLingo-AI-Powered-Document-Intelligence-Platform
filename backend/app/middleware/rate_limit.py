"""Small in-memory sliding-window rate limiter (per client IP).

Suitable for a single-process deployment; put a gateway/Redis-backed limiter in front for scale-out.
"""
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import settings

AUTH_PATHS = ("/api/auth/login", "/api/auth/register")


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self.hits: dict[str, deque] = defaultdict(deque)

    def _allow(self, key: str, limit: int) -> tuple[bool, int]:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= limit:
            return False, max(1, int(60 - (now - q[0])))
        q.append(now)
        return True, 0

    async def dispatch(self, request: Request, call_next):
        if not settings.rate_limit_enabled or not request.url.path.startswith("/api"):
            return await call_next(request)
        ip = request.client.host if request.client else "unknown"
        is_auth = request.url.path in AUTH_PATHS and request.method == "POST"
        limit = settings.auth_rate_limit_per_minute if is_auth else settings.rate_limit_per_minute
        ok, retry = self._allow(f"{ip}:{'auth' if is_auth else 'api'}", limit)
        if not ok:
            return JSONResponse({"detail": "Too many requests. Please slow down."}, status_code=429, headers={"Retry-After": str(retry)})
        return await call_next(request)
