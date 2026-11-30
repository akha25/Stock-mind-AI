"""StockMind AI API."""
from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .core.config import get_settings
from .core.db import engine
from .core.infra import hit_limit, r as redis_client, redis_ok, setup_logging
from .routers import admin, auth, market, trading, user_data

settings = get_settings()
setup_logging(settings.log_level)
log = logging.getLogger("api")

app = FastAPI(
    title="StockMind AI API", version="1.0.0",
    description="Predict. Analyze. Understand. — market data, ML forecasts, technical analysis, paper trading. "
                "Educational use only; not investment advice.",
    docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None,
)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


def client_ip(request: Request) -> str:
    """X-Forwarded-For is only trusted when TRUST_FORWARDED_FOR=true (i.e. behind a known proxy)."""
    if settings.trust_forwarded_for and request.headers.get("x-forwarded-for"):
        return request.headers["x-forwarded-for"].split(",")[0].strip()
    return request.client.host if request.client else "?"


def _rate_limited(request: Request, path: str) -> tuple[bool, str]:
    is_auth = path.startswith("/api/auth/") and request.method == "POST"
    token = request.cookies.get("sm_access") or request.headers.get("authorization", "")[7:]
    if is_auth or not token:
        bucket = f"{'auth' if is_auth else 'api'}:ip:{client_ip(request)}"
        limit = settings.rate_limit_auth_per_minute if is_auth else settings.rate_limit_per_minute
    else:  # signed-in traffic is limited per session, so users behind one proxy IP don't share a budget
        bucket = "api:s:" + hashlib.sha256(token.encode()).hexdigest()[:20]
        limit = settings.rate_limit_per_minute
    limited, _ = hit_limit(bucket, limit)
    return limited, bucket


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
    start = time.perf_counter()
    path = request.url.path
    if path.startswith("/api/") and not path.startswith("/api/docs") and settings.environment != "test":
        limited, bucket = _rate_limited(request, path)
        if limited:
            log.warning("rate limited", extra={"request_id": rid, "path": f"{request.method} {path}", "status": 429})
            return JSONResponse({"detail": "Too many requests, slow down."}, status_code=429,
                                headers={"Retry-After": "60", "X-Request-ID": rid})
    try:
        response = await call_next(request)
    except Exception:
        log.exception("unhandled error", extra={"request_id": rid, "path": path})
        try:
            redis_client().lpush("errors:recent", json.dumps({"ts": time.time(), "path": path, "request_id": rid}))
            redis_client().ltrim("errors:recent", 0, 199)
        except Exception:  # noqa: BLE001
            pass
        response = JSONResponse({"detail": "Internal server error", "request_id": rid}, status_code=500)
    ms = round((time.perf_counter() - start) * 1000, 1)
    response.headers["X-Request-ID"] = rid
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if settings.environment == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if path != "/health":
        log.info("request", extra={"request_id": rid, "path": f"{request.method} {path}", "status": response.status_code,
                                   "duration_ms": ms, "user_id": getattr(request.state, "user_id", None)})
    return response


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]}, status_code=422)


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok", "service": "stockmind-api"}


@app.get("/health/ready", tags=["health"])
def ready():
    db = False
    try:
        with engine().connect() as c:
            db = c.execute(text("select 1")).scalar() == 1
    except Exception:  # noqa: BLE001
        pass
    ok = db
    return JSONResponse({"status": "ready" if ok else "degraded", "database": db, "redis": redis_ok()},
                        status_code=200 if ok else 503)


for r in (auth.router, market.market, market.stocks, market.technical, market.news, user_data.predictions,
          user_data.screener, user_data.watchlists, user_data.alerts, trading.portfolio, trading.paper,
          trading.backtesting, trading.assistant, admin.router):
    app.include_router(r)
