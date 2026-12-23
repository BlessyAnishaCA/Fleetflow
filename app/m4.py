"""Milestone 4: production hardening - health check, response-time monitoring,
gzip compression, security headers and a system monitoring endpoint."""
import os
import platform
import sys
import time
from collections import deque

from fastapi import APIRouter, Depends
from fastapi.middleware.gzip import GZipMiddleware

from . import db
from .main import hub, roles

router = APIRouter()
START = time.time()
LATENCY = deque(maxlen=500)        # milliseconds of the last 500 API calls
TABLES = ["users", "vehicles", "drivers", "shipments", "trips", "maintenance", "fuel_logs",
          "driver_assignments", "attendance", "activity_log", "alerts", "job_runs"]


@router.get("/health")
def health():
    db.query("SELECT 1 AS n", one=True)       # proves the database answers
    return {"status": "ok", "uptime_seconds": round(time.time() - START)}


@router.get("/api/system")
def system(user=Depends(roles("admin", "manager"))):
    lat = sorted(LATENCY)
    size = os.path.getsize(db.DB_PATH) / 1e6 if os.path.exists(db.DB_PATH) else 0
    return {
        "uptime_seconds": round(time.time() - START), "python": platform.python_version(), "platform": sys.platform,
        "database_mb": round(size, 2), "background_jobs": "Celery + Redis" if os.getenv("FLEETFLOW_USE_CELERY") else "Built-in scheduler",
        "websocket_clients": sum(len(v) for v in hub.conns.values()),
        "requests_measured": len(lat), "avg_ms": round(sum(lat) / len(lat), 1) if lat else 0,
        "p95_ms": round(lat[max(0, int(len(lat) * 0.95) - 1)], 1) if lat else 0,
        "rows": {t: db.query(f"SELECT COUNT(*) AS n FROM {t}", one=True)["n"] for t in TABLES},
        "indexes": db.query("SELECT COUNT(*) AS n FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'", one=True)["n"],
    }


def install(app):
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    @app.middleware("http")
    async def timing_and_security(request, call_next):
        t0 = time.perf_counter()
        response = await call_next(request)
        ms = (time.perf_counter() - t0) * 1000
        if request.url.path.startswith("/api/") and request.url.path != "/api/system":
            LATENCY.append(ms)
        response.headers["X-Process-Time-ms"] = f"{ms:.1f}"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    app.include_router(router)
