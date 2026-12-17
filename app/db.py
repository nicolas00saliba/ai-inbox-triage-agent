"""SQLite persistence for messages, reviews, and webhook attempts."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from app.errors import ConflictError, NotFoundError

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    idempotency_key TEXT UNIQUE,
    source TEXT NOT NULL,
    sender TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS classifications (
    id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL UNIQUE REFERENCES messages(id),
    category TEXT NOT NULL,
    priority TEXT NOT NULL,
    sentiment TEXT NOT NULL,
    intent TEXT NOT NULL,
    suggested_reply TEXT NOT NULL,
    confidence REAL NOT NULL,
    sensitive INTEGER NOT NULL,
    model TEXT NOT NULL,
    signals_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS routing_decisions (
    id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL UNIQUE REFERENCES messages(id),
    decision TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS review_items (
    id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL UNIQUE REFERENCES messages(id),
    status TEXT NOT NULL,
    note TEXT,
    decided_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS webhook_deliveries (
    id TEXT PRIMARY KEY,
    message_id TEXT NOT NULL REFERENCES messages(id),
    url TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    status TEXT NOT NULL,
    response_code INTEGER,
    error TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_created ON messages(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_reviews_status ON review_items(status);
CREATE INDEX IF NOT EXISTS idx_deliveries_message ON webhook_deliveries(message_id, attempt);
"""

PRIORITY_RANK = {"urgent": 0, "high": 1, "medium": 2, "low": 3}


class Database:
    def __init__(self, path: str) -> None:
        self.path = path

    def init(self) -> None:
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self.session() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 3000")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def find_id_by_key(self, conn: sqlite3.Connection, key: str) -> str | None:
        row = conn.execute(
            "SELECT id FROM messages WHERE idempotency_key = ?",
            (key,),
        ).fetchone()
        return None if row is None else str(row["id"])

    def insert_message(
        self,
        conn: sqlite3.Connection,
        *,
        message_id: str,
        idempotency_key: str | None,
        source: str,
        sender: str,
        subject: str,
        body: str,
        created_at: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO messages (id, idempotency_key, source, sender, subject, body, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (message_id, idempotency_key, source, sender, subject, body, created_at),
        )

    def insert_classification(
        self,
        conn: sqlite3.Connection,
        *,
        row_id: str,
        message_id: str,
        classification: dict,
        created_at: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO classifications (
                id, message_id, category, priority, sentiment, intent, suggested_reply,
                confidence, sensitive, model, signals_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row_id,
                message_id,
                classification["category"],
                classification["priority"],
                classification["sentiment"],
                classification["intent"],
                classification["suggested_reply"],
                classification["confidence"],
                1 if classification["sensitive"] else 0,
                classification["model"],
                json.dumps(classification["signals"]),
                created_at,
            ),
        )

    def insert_routing(
        self,
        conn: sqlite3.Connection,
        *,
        row_id: str,
        message_id: str,
        decision: str,
        reason: str,
        created_at: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO routing_decisions (id, message_id, decision, reason, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (row_id, message_id, decision, reason, created_at),
        )

    def insert_review(
        self,
        conn: sqlite3.Connection,
        *,
        row_id: str,
        message_id: str,
        created_at: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO review_items (id, message_id, status, note, decided_at, created_at)
            VALUES (?, ?, 'pending', NULL, NULL, ?)
            """,
            (row_id, message_id, created_at),
        )

    def insert_delivery(
        self,
        conn: sqlite3.Connection,
        *,
        row_id: str,
        message_id: str,
        url: str,
        attempt: int,
        status: str,
        response_code: int | None,
        error: str | None,
        created_at: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO webhook_deliveries (
                id, message_id, url, attempt, status, response_code, error, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (row_id, message_id, url, attempt, status, response_code, error, created_at),
        )

    def decide_review(
        self,
        conn: sqlite3.Connection,
        review_id: str,
        status: str,
        note: str | None,
        decided_at: str,
    ) -> str:
        row = conn.execute(
            "SELECT message_id, status FROM review_items WHERE id = ?",
            (review_id,),
        ).fetchone()
        if row is None:
            raise NotFoundError("Review item not found")
        if row["status"] != "pending":
            raise ConflictError("Review item is not pending")
        conn.execute(
            """
            UPDATE review_items
            SET status = ?, note = ?, decided_at = ?
            WHERE id = ?
            """,
            (status, note, decided_at, review_id),
        )
        return str(row["message_id"])

    def fetch_message_view(
        self,
        conn: sqlite3.Connection,
        message_id: str,
        *,
        replay: bool = False,
    ) -> dict | None:
        message = conn.execute("SELECT * FROM messages WHERE id = ?", (message_id,)).fetchone()
        if message is None:
            return None
        classification = conn.execute(
            "SELECT * FROM classifications WHERE message_id = ?",
            (message_id,),
        ).fetchone()
        routing = conn.execute(
            "SELECT * FROM routing_decisions WHERE message_id = ?",
            (message_id,),
        ).fetchone()
        review = conn.execute(
            "SELECT * FROM review_items WHERE message_id = ?",
            (message_id,),
        ).fetchone()
        deliveries = conn.execute(
            """
            SELECT * FROM webhook_deliveries
            WHERE message_id = ?
            ORDER BY attempt ASC, created_at ASC
            """,
            (message_id,),
        ).fetchall()
        if classification is None or routing is None:
            return None
        return {
            "id": message["id"],
            "idempotency_key": message["idempotency_key"],
            "source": message["source"],
            "sender": message["sender"],
            "subject": message["subject"],
            "body": message["body"],
            "created_at": message["created_at"],
            "classification": {
                "category": classification["category"],
                "priority": classification["priority"],
                "sentiment": classification["sentiment"],
                "intent": classification["intent"],
                "suggested_reply": classification["suggested_reply"],
                "confidence": classification["confidence"],
                "sensitive": bool(classification["sensitive"]),
                "model": classification["model"],
                "signals": json.loads(classification["signals_json"]),
            },
            "routing": {"decision": routing["decision"], "reason": routing["reason"]},
            "review": None
            if review is None
            else {
                "id": review["id"],
                "status": review["status"],
                "note": review["note"],
                "decided_at": review["decided_at"],
            },
            "delivery": _delivery_summary(deliveries),
            "idempotent_replay": replay,
        }

    def list_message_views(self, conn: sqlite3.Connection, limit: int) -> list[dict]:
        rows = conn.execute(
            "SELECT id FROM messages ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        views = []
        for row in rows:
            view = self.fetch_message_view(conn, row["id"])
            if view is not None:
                views.append(view)
        return views

    def list_review_views(self, conn: sqlite3.Connection, status: str) -> list[dict]:
        if status == "all":
            rows = conn.execute("SELECT message_id FROM review_items").fetchall()
        else:
            rows = conn.execute(
                "SELECT message_id FROM review_items WHERE status = ?",
                (status,),
            ).fetchall()
        views = []
        for row in rows:
            view = self.fetch_message_view(conn, row["message_id"])
            if view is not None:
                views.append(view)
        views.sort(
            key=lambda view: (
                PRIORITY_RANK.get(view["classification"]["priority"], 9),
                -datetime.fromisoformat(view["created_at"]).timestamp(),
            )
        )
        return views

    def list_deliveries(self, conn: sqlite3.Connection, message_id: str | None) -> list[dict]:
        if message_id:
            rows = conn.execute(
                """
                SELECT * FROM webhook_deliveries
                WHERE message_id = ?
                ORDER BY created_at DESC, attempt DESC
                """,
                (message_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM webhook_deliveries
                ORDER BY created_at DESC, attempt DESC
                LIMIT 200
                """
            ).fetchall()
        return [
            {
                "id": row["id"],
                "message_id": row["message_id"],
                "url": row["url"],
                "attempt": row["attempt"],
                "status": row["status"],
                "response_code": row["response_code"],
                "error": row["error"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def stats(self, conn: sqlite3.Connection) -> dict:
        total = conn.execute("SELECT COUNT(*) AS n FROM messages").fetchone()["n"]
        auto = conn.execute(
            "SELECT COUNT(*) AS n FROM routing_decisions WHERE decision = 'auto_dispatch'"
        ).fetchone()["n"]
        pending = conn.execute(
            "SELECT COUNT(*) AS n FROM review_items WHERE status = 'pending'"
        ).fetchone()["n"]
        approved = conn.execute(
            "SELECT COUNT(*) AS n FROM review_items WHERE status = 'approved'"
        ).fetchone()["n"]
        rejected = conn.execute(
            "SELECT COUNT(*) AS n FROM review_items WHERE status = 'rejected'"
        ).fetchone()["n"]
        average = conn.execute("SELECT AVG(confidence) AS v FROM classifications").fetchone()["v"]
        deliveries = conn.execute(
            "SELECT message_id, status, attempt FROM webhook_deliveries ORDER BY attempt ASC"
        ).fetchall()
        latest: dict[str, str] = {}
        for row in deliveries:
            latest[row["message_id"]] = row["status"]
        return {
            "total": total,
            "auto_dispatched": auto,
            "pending_review": pending,
            "approved": approved,
            "rejected": rejected,
            "average_confidence": round(float(average), 4) if average is not None else 0.0,
            "webhook_successes": sum(1 for status in latest.values() if status == "success"),
            "webhook_failures": sum(1 for status in latest.values() if status == "failed"),
            "webhook_skipped": sum(1 for status in latest.values() if status == "skipped"),
        }


def _delivery_summary(rows: list[sqlite3.Row]) -> dict:
    if not rows:
        return {
            "outcome": "none",
            "attempts": 0,
            "last_status_code": None,
            "last_error": None,
        }
    real = [row for row in rows if row["status"] != "skipped"]
    last = rows[-1]
    if any(row["status"] == "success" for row in rows):
        outcome = "success"
        last = next(row for row in reversed(rows) if row["status"] == "success")
    elif any(row["status"] == "failed" for row in rows):
        outcome = "failed"
        last = next(row for row in reversed(rows) if row["status"] == "failed")
    else:
        outcome = "skipped"
    return {
        "outcome": outcome,
        "attempts": len(real),
        "last_status_code": last["response_code"],
        "last_error": last["error"],
    }
