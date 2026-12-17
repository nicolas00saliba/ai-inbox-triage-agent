"""Outbound webhook delivery with exponential backoff.

Every attempt is stored. 429 and 5xx responses are retried. Other 4xx
responses are permanent. Network errors are retried. A missing URL is
recorded as skipped so the demo runs with no receiver configured.
"""

import logging
import time
from collections.abc import Callable

import httpx

from app.config import Settings
from app.db import Database
from app.util import new_id, utcnow_iso

logger = logging.getLogger("triage.webhook")


def build_payload(view: dict, dispatched_by: str) -> dict:
    classification = view["classification"]
    return {
        "event": "message.triaged",
        "dispatched_by": dispatched_by,
        "message": {
            "id": view["id"],
            "source": view["source"],
            "sender": view["sender"],
            "subject": view["subject"],
            "body": view["body"],
            "created_at": view["created_at"],
        },
        "classification": {
            "category": classification["category"],
            "priority": classification["priority"],
            "sentiment": classification["sentiment"],
            "intent": classification["intent"],
            "suggested_reply": classification["suggested_reply"],
            "confidence": classification["confidence"],
            "sensitive": classification["sensitive"],
            "model": classification["model"],
        },
        "routing": view["routing"],
        "review": view["review"],
    }


class WebhookDispatcher:
    def __init__(
        self,
        settings: Settings,
        client: httpx.Client,
        database: Database,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings
        self.client = client
        self.database = database
        self.sleep = sleep

    def deliver(self, message_id: str, payload: dict) -> None:
        url = self.settings.webhook_url.strip()
        if not url:
            self._record(
                message_id=message_id,
                url="",
                attempt=1,
                status="skipped",
                response_code=None,
                error="webhook_url_not_configured",
            )
            logger.info("webhook skipped for %s; no URL configured", message_id)
            return

        attempts = max(1, self.settings.webhook_max_attempts)
        base = max(0.0, self.settings.webhook_backoff_base_seconds)
        for attempt in range(1, attempts + 1):
            status, code, error, retry = self._post(url, payload)
            self._record(
                message_id=message_id,
                url=url,
                attempt=attempt,
                status=status,
                response_code=code,
                error=error,
            )
            if status == "success" or not retry:
                return
            if attempt < attempts:
                delay = base * (2 ** (attempt - 1))
                logger.info(
                    "webhook retry message=%s attempt=%s delay=%.2fs",
                    message_id,
                    attempt,
                    delay,
                )
                self.sleep(delay)

    def _post(self, url: str, payload: dict) -> tuple[str, int | None, str | None, bool]:
        try:
            response = self.client.post(
                url,
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "ai-inbox-triage-demo/1.0",
                    "X-Triage-Event": "message.triaged",
                },
                timeout=self.settings.webhook_timeout_seconds,
            )
        except httpx.HTTPError as exc:
            return "failed", None, type(exc).__name__, True
        code = response.status_code
        if 200 <= code < 300:
            return "success", code, None, False
        error = f"HTTP {code}"
        retry = code == 429 or code >= 500
        return "failed", code, error, retry

    def _record(
        self,
        *,
        message_id: str,
        url: str,
        attempt: int,
        status: str,
        response_code: int | None,
        error: str | None,
    ) -> None:
        with self.database.session() as conn:
            self.database.insert_delivery(
                conn,
                row_id=new_id(),
                message_id=message_id,
                url=url,
                attempt=attempt,
                status=status,
                response_code=response_code,
                error=error,
                created_at=utcnow_iso(),
            )
