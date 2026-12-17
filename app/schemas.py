"""API contracts."""

from typing import Literal

from pydantic import BaseModel, Field

Source = Literal["email", "chat", "form", "api"]
Category = Literal[
    "billing",
    "technical",
    "sales",
    "account",
    "feedback",
    "spam",
    "other",
]
Priority = Literal["low", "medium", "high", "urgent"]
Sentiment = Literal["positive", "neutral", "negative"]
Decision = Literal["auto_dispatch", "review_queue"]
ReviewStatus = Literal["pending", "approved", "rejected"]
DeliveryOutcome = Literal["success", "failed", "skipped", "none"]


class MessageIn(BaseModel):
    source: Source = "email"
    sender: str = Field(min_length=3, max_length=200)
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20000)
    idempotency_key: str | None = Field(default=None, max_length=200)


class ClassificationOut(BaseModel):
    category: Category
    priority: Priority
    sentiment: Sentiment
    intent: str
    suggested_reply: str
    confidence: float
    sensitive: bool
    model: str
    signals: list[str]


class RoutingOut(BaseModel):
    decision: Decision
    reason: str


class ReviewOut(BaseModel):
    id: str
    status: ReviewStatus
    note: str | None
    decided_at: str | None


class DeliveryOut(BaseModel):
    outcome: DeliveryOutcome
    attempts: int
    last_status_code: int | None
    last_error: str | None


class MessageOut(BaseModel):
    id: str
    idempotency_key: str | None
    source: Source
    sender: str
    subject: str
    body: str
    created_at: str
    classification: ClassificationOut
    routing: RoutingOut
    review: ReviewOut | None
    delivery: DeliveryOut
    idempotent_replay: bool = False


class ReviewDecisionIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class StatsOut(BaseModel):
    total: int
    auto_dispatched: int
    pending_review: int
    approved: int
    rejected: int
    average_confidence: float
    webhook_successes: int
    webhook_failures: int
    webhook_skipped: int
    triage_mode: str
    confidence_threshold: float
    demo: bool = True


class DeliveryLogOut(BaseModel):
    id: str
    message_id: str
    url: str
    attempt: int
    status: str
    response_code: int | None
    error: str | None
    created_at: str


class SeedOut(BaseModel):
    inserted: int
    total: int


class HealthOut(BaseModel):
    status: Literal["ok"]
    demo: bool = True
    service: str
    triage_mode: str
    confidence_threshold: float
