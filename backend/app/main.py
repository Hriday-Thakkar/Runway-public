"""The API. Run it with `uvicorn app.main:create_app --factory`.

To add a router, import it and append it to `ROUTERS`. Every router in that list is served
under `/api`, so its own paths start after that (`/auth/me`, not `/api/auth/me`).

Every unsafe request under `/api` needs the CSRF header (`app/auth/csrf.py`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from fastapi import APIRouter, Depends, FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.auth.csrf import csrf_guard
from app.auth.ratelimit import RateLimiter
from app.config import Settings
from app.db import get_engine
from app.errors import install_error_handlers
from app.routers import (
    admin,
    auth,
    buddy,
    decisions,
    extension,
    ingest,
    plan,
    plan_edit,
    read,
    revision,
    settings,
    sharing,
    supporter,
)
from app.workers.queue import check_queue

log = logging.getLogger(__name__)

ROUTERS: list[APIRouter] = [
    auth.router,
    extension.router,
    ingest.router,
    read.router,
    settings.router,
    plan.router,
    plan_edit.router,
    sharing.router,
    supporter.router,
    decisions.router,
    buddy.router,
    admin.router,
    revision.router,
]


def _check(name: str, probe: Callable[[], str]) -> str:
    try:
        return probe()
    except Exception as exc:
        # Type only: connection errors can quote the URL, which may hold a password.
        log.warning("health check failed: %s (%s)", name, type(exc).__name__)
        return "error"


def _check_database(settings: Settings) -> str:
    with get_engine(settings.database_url).connect() as connection:
        connection.execute(text("SELECT 1"))
    return "ok"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(title="Runway API", dependencies=[Depends(csrf_guard)])
    app.state.settings = settings
    app.state.rate_limiter = RateLimiter()
    install_error_handlers(app)

    @app.get("/health")
    def health() -> JSONResponse:
        """200 when the database and the queue answer, otherwise 503."""
        checks = {
            "database": _check("database", lambda: _check_database(settings)),
            "queue": _check("queue", lambda: check_queue(settings)),
        }
        healthy = "error" not in checks.values()
        return JSONResponse(
            {"status": "ok" if healthy else "error", **checks},
            status_code=200 if healthy else 503,
        )

    for router in ROUTERS:
        app.include_router(router, prefix="/api")
    return app
