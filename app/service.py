"""Triage orchestration: classify, route, review, and dispatch."""

import logging
import sqlite3
import time
from collections.abc import Callable
from datetime import timedelta

import httpx

from app.classifier import Classifier, decide_route
from app.config import Settings
from app.db import Database
from app.errors import NotFoundError, TriageFailedError
from app.seed import SAMPLE_MESSAGES
from app.util import clean_key, new_id, utcnow, utcnow_iso
from app.webhook import WebhookDispatcher, build_payload

logger = logging.getLogger("triage.service")


class TriageService:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        http_client: httpx.Client | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.settings = settings
        self.database = database
        self._owns_client = http_client is None
        self.client = http_client or httpx.Client()
        self.classifier = Classifier(settings, self.client)
        self.dispatcher = WebhookDispatcher(
            settings,
            self.client,
            database,
            sleep=sleep or time.sleep,
        )

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def ingest(
        self,
        *,
        source: str,
        sender: str,
        subject: str,
        body: str,
        idempotency_key: str | None,
        created_at: str | None = None,
    ) -> dict:
        key = clean_key(idempotency_key)
        if key:
            with self.database.session() as conn:
                existing = self.database.find_id_by_key(conn, key)
                if existing:
                    view = self.database.fetch_message_view(conn, existing, replay=True)
                    if view is None:
                        raise NotFoundError("Message not found")
                    return view

        stamp = created_at or utcnow_iso()
        classification = self.classifier.classify(
            sender=sender,
            subject=subject,
            body=body,
            source=source,
        )
        decision, reason = decide_route(classification, self.settings.confidence_threshold)
        message_id = new_id()
        replay = False
        try:
            with self.database.session() as conn:
                self.database.insert_message(
                    conn,
                    message_id=message_id,
                    idempotency_key=key,
                    source=source,
                    sender=sender,
                    subject=subject,
                    body=body,
                    created_at=stamp,
                )
                self.database.insert_classification(
                    conn,
                    row_id=new_id(),
                    message_id=message_id,
                    classification=classification.as_dict(),
                    created_at=stamp,
                )
                self.database.insert_routing(
                    conn,
                    row_id=new_id(),
                    message_id=message_id,
                    decision=decision,
                    reason=reason,
                    created_at=stamp,
                )
                if decision == "review_queue":
                    self.database.insert_review(
                        conn,
                        row_id=new_id(),
                        message_id=message_id,
                        created_at=stamp,
                    )
        except sqlite3.IntegrityError as exc:
            with self.database.session() as conn:
                if not key:
                    raise
                existing = self.database.find_id_by_key(conn, key)
                if existing is None:
                    raise
                view = self.database.fetch_message_view(conn, existing, replay=True)
                if view is None:
                    raise TriageFailedError("Stored message could not be loaded") from exc
                return view

        logger.info(
            "triaged message=%s category=%s confidence=%.2f decision=%s reason=%s",
            message_id,
            classification.category,
            classification.confidence,
            decision,
            reason,
        )
        if decision == "auto_dispatch":
            self._dispatch(message_id, "auto")
        return self._require_view(message_id, replay=replay)

    def approve(self, review_id: str, note: str | None) -> dict:
        with self.database.session() as conn:
            message_id = self.database.decide_review(
                conn,
                review_id,
                "approved",
                clean_key(note) if note else None,
                utcnow_iso(),
            )
        self._dispatch(message_id, "human")
        return self._require_view(message_id)

    def reject(self, review_id: str, note: str | None) -> dict:
        with self.database.session() as conn:
            message_id = self.database.decide_review(
                conn,
                review_id,
                "rejected",
                clean_key(note) if note else None,
                utcnow_iso(),
            )
        return self._require_view(message_id)

    def list_messages(self, limit: int) -> list[dict]:
        with self.database.session() as conn:
            return self.database.list_message_views(conn, limit)

    def get_message(self, message_id: str) -> dict:
        return self._require_view(message_id)

    def list_reviews(self, status: str) -> list[dict]:
        with self.database.session() as conn:
            return self.database.list_review_views(conn, status)

    def list_deliveries(self, message_id: str | None) -> list[dict]:
        with self.database.session() as conn:
            return self.database.list_deliveries(conn, message_id)

    def stats(self) -> dict:
        with self.database.session() as conn:
            payload = self.database.stats(conn)
        payload["triage_mode"] = self.settings.resolved_triage_mode
        payload["confidence_threshold"] = self.settings.confidence_threshold
        payload["demo"] = True
        return payload

    def seed_demo(self) -> dict:
        now = utcnow()
        inserted = 0
        for sample in SAMPLE_MESSAGES:
            created = (now - timedelta(minutes=sample["minutes_ago"])).isoformat()
            view = self.ingest(
                source=sample["source"],
                sender=sample["sender"],
                subject=sample["subject"],
                body=sample["body"],
                idempotency_key=sample["idempotency_key"],
                created_at=created,
            )
            if not view["idempotent_replay"]:
                inserted += 1
        return {"inserted": inserted, "total": self.stats()["total"]}

    def _dispatch(self, message_id: str, actor: str) -> None:
        view = self._require_view(message_id)
        self.dispatcher.deliver(message_id, build_payload(view, actor))

    def _require_view(self, message_id: str, *, replay: bool = False) -> dict:
        with self.database.session() as conn:
            view = self.database.fetch_message_view(conn, message_id, replay=replay)
        if view is None:
            raise NotFoundError("Message not found")
        return view
