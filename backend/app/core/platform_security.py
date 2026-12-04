"""Platform security middleware for rate limiting and baseline response headers.

TLS termination, WAF rules and encryption-at-rest remain infrastructure responsibilities.
This middleware never trusts forwarded client IP headers unless the deployment proxy
has normalized them before the request reaches the application.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from redis.asyncio import Redis
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import settings

logger = logging.getLogger(__name__)


class EdgeSecurityMiddleware:
    """Redis-backed fixed-window rate limiter and baseline security headers."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._redis: Redis | None = None

    async def _client(self) -> Redis:
        if self._redis is None:
            self._redis = Redis.from_url(settings.redis_url, decode_responses=True)
        return self._redis

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if settings.rate_limit_enabled and path not in {"/health", "/api/v1/health/live"}:
            client = scope.get("client")
            # Do not consume X-Forwarded-For here. Configure a trusted reverse proxy
            # to normalize the ASGI client address before enabling proxy-aware identity.
            client_ip = client[0] if client else "unknown"
            key = f"gc:rate:{client_ip}:{scope.get('method', 'GET')}:{path}"
            try:
                redis = await self._client()
                count = await redis.incr(key)
                if count == 1:
                    await redis.expire(key, settings.rate_limit_window_seconds)
                if count > settings.rate_limit_requests_per_minute:
                    await self._reject(send, 429, "rate_limit_exceeded", "Limite de requisições excedido.")
                    return
            except Exception:
                logger.exception("rate_limit_backend_unavailable")
                if settings.environment == "production":
                    await self._reject(send, 503, "rate_limit_unavailable", "Serviço temporariamente indisponível.")
                    return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                defaults = {
                    b"x-content-type-options": b"nosniff",
                    b"x-frame-options": b"DENY",
                    b"referrer-policy": b"no-referrer",
                    b"permissions-policy": b"camera=(), microphone=(), geolocation=()",
                    b"cross-origin-resource-policy": b"same-site",
                }
                if settings.environment == "production":
                    defaults[b"strict-transport-security"] = b"max-age=31536000; includeSubDomains"
                existing = {name.lower() for name, _ in headers}
                headers.extend((name, value) for name, value in defaults.items() if name not in existing)
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)

    @staticmethod
    async def _reject(send: Send, status: int, code: str, message: str) -> None:
        body: dict[str, Any] = {"code": code, "message": message}
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json; charset=utf-8"),
                        (b"content-length", str(len(payload)).encode("ascii")),
                        (b"cache-control", b"no-store")],
        })
        await send({"type": "http.response.body", "body": payload})
