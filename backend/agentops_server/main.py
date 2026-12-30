"""Application factory."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import EVENT_SCHEMA_VERSION, __version__, jobs
from .api import (
    agents,
    auth,
    benchmarks,
    datasets,
    evaluators,
    governance,
    insights,
    integrations,
    lab,
    pipeline,
    projects,
    prompts,
    quality,
    runs,
    telemetry,
    workspaces,
)
from .config import get_settings
from .db import get_db, session_scope, utcnow
from .engine.runs import expire_approvals
from .errors import install_handlers
from .logging_setup import configure_logging
from .models import Benchmark, ModelEvaluation, Project, Run, SecurityScan

log = logging.getLogger("agentops.server")


class BodyLimit:
    """Stops reading a request as soon as it passes the size limit, even without a Content-Length header."""

    def __init__(self, app: ASGIApp, limit: int) -> None:
        self.app, self.limit = app, limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        length = dict(scope["headers"]).get(b"content-length", b"0")
        if length.isdigit() and int(length) > self.limit:
            await self._refuse(send)
            return
        # Read the body here, so an oversized one gets a clear 413 whatever sits further in.
        # At most `limit` bytes plus one chunk are ever held.
        held: list[Message] = []
        seen = 0
        while True:
            message = await receive()
            held.append(message)
            seen += len(message.get("body", b""))
            if seen > self.limit:
                await self._refuse(send)
                return
            if message["type"] != "http.request" or not message.get("more_body", False):
                break

        async def replay() -> Message:
            return held.pop(0) if held else await receive()

        await self.app(scope, replay, send)

    @staticmethod
    async def _refuse(send: Send) -> None:
        body = b'{"error":{"code":"too_large","message":"The request is too large","details":null}}'
        await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": body})


def recover_interrupted() -> None:
    """After a restart, work that was in progress is marked honestly instead of staying 'running' forever."""
    with session_scope() as db:
        db.execute(update(Benchmark).where(Benchmark.status.in_(["queued", "running"])).values(status="interrupted"))
        db.execute(
            update(ModelEvaluation)
            .where(ModelEvaluation.status.in_(["queued", "running"]))
            .values(
                status="interrupted", error="The server restarted during this evaluation. Finished answers are kept."
            )
        )
        db.execute(
            update(SecurityScan)
            .where(SecurityScan.status.in_(["queued", "running"]))
            .values(status="failed", error="The server restarted during this scan", finished_at=utcnow())
        )
        db.execute(
            update(Run)
            .where(Run.status == "running", Run.source.in_(["manual", "benchmark", "security"]))
            .values(
                status="failed",
                outcome="fail",
                error_type="interrupted",
                primary_failure="unexpected_termination",
                error_message="The server restarted during this run",
                ended_at=utcnow(),
            )
        )
        db.execute(
            update(Run)
            .where(Run.status == "queued", Run.source.in_(["manual", "security"]))
            .values(status="cancelled", error_message="The server restarted before this run began")
        )


def housekeeping() -> None:
    with session_scope() as db:
        expire_approvals(db)
        for project in db.scalars(select(Project)):
            removed = projects.purge_old_runs(db, project, dry_run=False)
            if removed:
                log.info("retention applied", extra={"project_id": project.id, "runs": removed})


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    settings.resolve_secret_key()  # fail at start-up, not on the first credential
    recover_interrupted()
    stop = threading.Event()

    def loop() -> None:
        while not stop.is_set():
            try:
                housekeeping()
            except Exception:
                log.exception("housekeeping failed")
            stop.wait(3600)

    threading.Thread(target=loop, name="agentops-housekeeping", daemon=True).start()
    log.info("server started", extra={"version": __version__, "environment": settings.environment})
    yield
    stop.set()
    jobs.shutdown()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AgentOps API",
        version=__version__,
        description="Evaluation, observability and reliability analysis for AI agents.",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    install_handlers(app)

    @app.middleware("http")
    async def headers_and_log(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        began = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers.setdefault("Cache-Control", "no-store")
        log.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "ms": round((time.perf_counter() - began) * 1000, 1),
            },
        )
        return response

    app.add_middleware(BodyLimit, limit=settings.max_body_bytes)
    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "X-AgentOps-CSRF"],
        )

    api = APIRouter(prefix="/api/v1")

    @api.get("/health", tags=["system"])
    def health(db: Session = Depends(get_db)) -> dict[str, Any]:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "version": __version__, "event_schema": EVENT_SCHEMA_VERSION}

    @api.get("/meta", tags=["system"])
    def meta() -> dict[str, Any]:
        return {
            "version": __version__,
            "environment": settings.environment,
            "signup_open": settings.allow_signup,
            "code_evaluators": settings.enable_code_evaluators,
            "private_endpoints": settings.allow_private_endpoints,
        }

    for module in (
        auth,
        workspaces,
        projects,
        agents,
        prompts,
        runs,
        datasets,
        evaluators,
        benchmarks,
        governance,
        insights,
        integrations,
        lab,
        telemetry,
        quality,
        pipeline,
    ):
        api.include_router(module.router)
    app.include_router(api)
    return app
