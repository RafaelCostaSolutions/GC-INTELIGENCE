"""Low-cardinality Prometheus metrics for HTTP traffic."""
import time
from collections.abc import Awaitable, Callable

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from fastapi import FastAPI, HTTPException, Request, Response
from secrets import compare_digest

from app.core.config import settings

HTTP_REQUESTS = Counter(
    "gc_http_requests_total",
    "HTTP requests processed by GC Intelligence",
    ("method", "route", "status"),
)
HTTP_DURATION = Histogram(
    "gc_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ("method", "route"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)


def instrument_app(app: FastAPI) -> None:
    @app.middleware("http")
    async def collect_http_metrics(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        started = time.perf_counter()
        status = "500"
        try:
            response = await call_next(request)
            status = str(response.status_code)
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            method = request.method
            HTTP_REQUESTS.labels(method=method, route=route, status=status).inc()
            HTTP_DURATION.labels(method=method, route=route).observe(time.perf_counter() - started)

    if settings.metrics_enabled:
        @app.get("/metrics", include_in_schema=False)
        def metrics(request: Request) -> Response:
            supplied = request.headers.get("Authorization", "")
            expected = f"Bearer {settings.metrics_token.get_secret_value()}" if settings.metrics_token else ""
            if not expected or not compare_digest(supplied, expected):
                raise HTTPException(status_code=404, detail="Not found")
            return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
