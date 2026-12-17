"""HTTP API and demonstration dashboard."""

from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import httpx
from fastapi import FastAPI, Header, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import __version__
from app.config import Settings
from app.db import Database
from app.errors import ConflictError, NotFoundError, TriageFailedError
from app.schemas import (
    DeliveryLogOut,
    HealthOut,
    MessageIn,
    MessageOut,
    ReviewDecisionIn,
    SeedOut,
    StatsOut,
)
from app.service import TriageService
from app.util import clean_key

STATIC_DIR = Path(__file__).resolve().parent / "static"

DESCRIPTION = (
    "Portfolio demonstration of an AI inbox triage agent. "
    "Messages are synthetic. This is not a client deployment and it is not "
    "meant to receive production traffic."
)


def create_app(
    settings: Settings | None = None,
    http_client: httpx.Client | None = None,
    sleep: Callable[[float], None] | None = None,
) -> FastAPI:
    settings = settings or Settings()
    if settings.resolved_triage_mode not in {"offline", "llm"}:
        raise ValueError("TRIAGE_MODE must be auto, offline, or llm")
    database = Database(settings.database_path)
    service = TriageService(settings, database, http_client=http_client, sleep=sleep)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database.init()
        if settings.seed_on_startup:
            service.seed_demo()
        yield
        service.close()

    app = FastAPI(
        title="AI Inbox Triage Agent",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.service = service

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(NotFoundError)
    async def not_found_handler(_request: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(ConflictError)
    async def conflict_handler(_request: Request, exc: ConflictError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(TriageFailedError)
    async def triage_failed_handler(_request: Request, exc: TriageFailedError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    @app.get("/health", response_model=HealthOut, tags=["meta"])
    def health() -> dict:
        return {
            "status": "ok",
            "demo": True,
            "service": "ai-inbox-triage-agent",
            "triage_mode": settings.resolved_triage_mode,
            "confidence_threshold": settings.confidence_threshold,
        }

    @app.get("/", include_in_schema=False)
    def dashboard() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.post("/api/messages", response_model=MessageOut, tags=["ingestion"])
    def create_message(
        payload: MessageIn,
        request: Request,
        response: Response,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ) -> dict:
        """Ingest a message, classify it, and route it.

        The `Idempotency-Key` header wins when both the header and the body
        field are set. Replaying a key returns the original triage result.
        """
        view = request.app.state.service.ingest(
            source=payload.source,
            sender=payload.sender,
            subject=payload.subject,
            body=payload.body,
            idempotency_key=clean_key(idempotency_key) or clean_key(payload.idempotency_key),
        )
        response.status_code = 200 if view["idempotent_replay"] else 201
        return view

    @app.get("/api/messages", response_model=list[MessageOut], tags=["ingestion"])
    def list_messages(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> list[dict]:
        return request.app.state.service.list_messages(limit)

    @app.get("/api/messages/{message_id}", response_model=MessageOut, tags=["ingestion"])
    def get_message(message_id: str, request: Request) -> dict:
        return request.app.state.service.get_message(message_id)

    @app.get("/api/stats", response_model=StatsOut, tags=["meta"])
    def stats(request: Request) -> dict:
        return request.app.state.service.stats()

    @app.get("/api/review-queue", response_model=list[MessageOut], tags=["review"])
    def review_queue(
        request: Request,
        status: Annotated[Literal["pending", "approved", "rejected", "all"], Query()] = "pending",
    ) -> list[dict]:
        return request.app.state.service.list_reviews(status)

    @app.post(
        "/api/review-queue/{review_id}/approve",
        response_model=MessageOut,
        tags=["review"],
    )
    def approve_review(review_id: str, payload: ReviewDecisionIn, request: Request) -> dict:
        """Approve a queued item and dispatch it to the outbound webhook."""
        return request.app.state.service.approve(review_id, payload.note)

    @app.post(
        "/api/review-queue/{review_id}/reject",
        response_model=MessageOut,
        tags=["review"],
    )
    def reject_review(review_id: str, payload: ReviewDecisionIn, request: Request) -> dict:
        """Reject a queued item. Nothing is sent to the webhook."""
        return request.app.state.service.reject(review_id, payload.note)

    @app.get(
        "/api/webhook-deliveries",
        response_model=list[DeliveryLogOut],
        tags=["delivery"],
    )
    def webhook_deliveries(
        request: Request,
        message_id: Annotated[str | None, Query()] = None,
    ) -> list[dict]:
        return request.app.state.service.list_deliveries(message_id)

    @app.post("/api/demo/seed", response_model=SeedOut, tags=["demo"])
    def seed_demo(request: Request) -> dict:
        """Insert the fictional sample inbox. Safe to call more than once."""
        return request.app.state.service.seed_demo()

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app


app = create_app()
