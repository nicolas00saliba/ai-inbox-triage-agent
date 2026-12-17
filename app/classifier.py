"""Message classification.

The offline engine is deterministic and needs no network. The LLM client
speaks the OpenAI chat-completions JSON shape so any compatible gateway
can be plugged in with `OPENAI_BASE_URL` and `OPENAI_API_KEY`.
"""

import json
import logging
import re
from dataclasses import dataclass

import httpx

from app.config import Settings
from app.errors import TriageFailedError

logger = logging.getLogger("triage.classifier")

OFFLINE_MODEL = "offline-rules-v1"
FALLBACK_MODEL = "offline-fallback"

CATEGORIES = ("billing", "technical", "sales", "account", "feedback", "spam", "other")
PRIORITIES = ("low", "medium", "high", "urgent")
SENTIMENTS = ("positive", "neutral", "negative")

# Longer phrases are listed first so a specific match is recorded as its own signal.
CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "technical": (
        "password reset",
        "reset my password",
        "checkout",
        "incident",
        "outage",
        "latency",
        "timeouts",
        "timeout",
        "crash",
        "login",
        "error",
        "errors",
        "bug",
        "api",
        "502s",
        "502",
        "500",
        "down",
        "password",
    ),
    "billing": (
        "subscription",
        "invoice",
        "receipt",
        "charged",
        "refund",
        "billing",
        "payment",
    ),
    "sales": (
        "enterprise",
        "pricing",
        "upgrade",
        "trial",
        "quote",
        "seats",
        "demo",
    ),
    "account": (
        "deletion of my account",
        "delete my account",
        "legal notice",
        "attorney",
        "lawsuit",
        "erasure",
        "gdpr",
        "ccpa",
    ),
    "spam": (
        "congratulations you won",
        "click here",
        "airdrop",
        "lottery",
        "crypto",
        "viagra",
    ),
}

SENSITIVE_TERMS = (
    "deletion of my account",
    "delete my account",
    "social security",
    "credit card",
    "card ending",
    "legal notice",
    "personal data",
    "chargeback",
    "attorney",
    "lawsuit",
    "lawyer",
    "refund",
    "erasure",
    "gdpr",
    "ccpa",
    "cvv",
    "ssn",
)

URGENT_TERMS = (
    "charged twice",
    "double charge",
    "checkout is down",
    "is down",
    "outage",
    "lawsuit",
    "502s",
    "502",
    "500",
)

HIGH_TERMS = (
    "enterprise",
    "password",
    "timeouts",
    "timeout",
    "charged",
    "refund",
    "cancel",
    "quote",
    "login",
    "crash",
    "error",
    "gdpr",
    "bug",
)

POSITIVE_TERMS = ("thank you", "thanks", "great", "excellent", "love", "awesome")
NEGATIVE_TERMS = (
    "deletion of my account",
    "never arrives",
    "ridiculous",
    "frustrated",
    "terrible",
    "timeouts",
    "timeout",
    "lawsuit",
    "charged",
    "nobody",
    "broken",
    "refund",
    "worst",
    "angry",
    "error",
    "down",
)

TIE_BREAK = ("technical", "billing", "account", "sales", "spam")

INTENTS = {
    "outage": "Report a production outage and request an incident update",
    "access": "Restore access after a failed password reset",
    "latency": "Report an API latency regression",
    "sales": "Request enterprise pricing and a product demo",
    "refund": "Request a refund for a duplicate charge",
    "privacy": "Request deletion of personal data",
    "legal": "Escalate a legal complaint",
    "receipt": "Request a copy of a billing receipt",
    "feedback": "Share positive product feedback",
    "spam": "Unsolicited promotional message",
    "technical": "Report a product problem and ask for a fix",
    "billing": "Resolve a billing question",
    "account": "Request an account change",
    "other": "Ask for help without a clear request",
}

REPLIES = {
    "outage": (
        "Hi {name}, we can see production impact on the endpoint you named and "
        "we are treating this as an incident. We will post a status update shortly "
        "and follow up here once traffic is healthy again."
    ),
    "access": (
        "Hi {name}, sorry the reset mail never landed. We can reissue the password "
        "reset for this username and confirm it leaves our side. If it still does "
        "not arrive we will check the mail path with you."
    ),
    "latency": (
        "Hi {name}, thanks for the latency detail and the release timing. We are "
        "comparing search latency before and after that deploy and will update you "
        "with what we find."
    ),
    "sales": (
        "Hi {name}, happy to put an enterprise quote together for the seat count "
        "you mentioned and to hold a demo. Reply with a time that works and we "
        "will include someone from security."
    ),
    "refund": (
        "Hi {name}, we have the duplicate charge and the invoice number. A person "
        "on the billing desk will confirm the refund before anything is sent back "
        "to the card."
    ),
    "privacy": (
        "Hi {name}, we have your erasure request and the account it applies to. "
        "A person will confirm the scope and write back with the deletion timeline."
    ),
    "legal": (
        "Hi {name}, we have received this as a legal notice. A person will review "
        "it and respond. This draft does not admit or settle any claim."
    ),
    "receipt": (
        "Hi {name}, we can resend the March subscription receipt for your finance "
        "close. We will attach the PDF to the follow-up on this thread."
    ),
    "feedback": (
        "Hi {name}, thank you for taking the time to write. We have passed the "
        "note about the assignment view to the people who shipped it."
    ),
    "spam": (
        "This message matches an unsolicited promotion pattern. No reply is "
        "recommended. Downstream filters can drop it."
    ),
    "technical": (
        "Hi {name}, thanks for the report. We have logged it with the product "
        "area it points at and will follow up once we have a concrete next step."
    ),
    "billing": (
        "Hi {name}, thanks for the billing note. We have the details and will "
        "follow up on this thread once the account has been checked."
    ),
    "account": (
        "Hi {name}, we have the account request. A person will confirm the change "
        "before anything is applied."
    ),
    "other": (
        "Hi {name}, thanks for writing. We need a little more detail before we "
        "can route this to the right person. What were you trying to do, and "
        "what did you expect to happen?"
    ),
}


@dataclass(frozen=True)
class Classification:
    category: str
    priority: str
    sentiment: str
    intent: str
    suggested_reply: str
    confidence: float
    sensitive: bool
    model: str
    signals: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "category": self.category,
            "priority": self.priority,
            "sentiment": self.sentiment,
            "intent": self.intent,
            "suggested_reply": self.suggested_reply,
            "confidence": self.confidence,
            "sensitive": self.sensitive,
            "model": self.model,
            "signals": list(self.signals),
        }


def find_terms(text: str, terms: tuple[str, ...] | list[str]) -> list[str]:
    """Return terms that appear as whole words or phrases, longest first."""
    lowered = text.lower()
    found: list[str] = []
    for term in terms:
        pattern = r"\b" + re.escape(term.lower()) + r"\b"
        if re.search(pattern, lowered):
            found.append(term)
    return found


def greeting_name(sender: str) -> str:
    raw = sender.split("<", 1)[0].strip()
    if not raw or "@" in raw:
        return "there"
    first = raw.split()[0]
    if not first.isalpha():
        return "there"
    return first


def _confidence(category: str, hits: int, positive_feedback: bool) -> float:
    if positive_feedback:
        return 0.91
    if category == "other" or hits <= 0:
        return 0.38
    if hits == 1:
        return 0.72
    return min(0.96, round(0.84 + 0.03 * (hits - 2), 4))


def _intent_key(text: str, category: str, positive_feedback: bool) -> str:
    if positive_feedback:
        return "feedback"
    if category == "spam":
        return "spam"
    checks = (
        ("outage", ("502", "500", "outage", "is down")),
        ("access", ("reset my password", "password reset", "password")),
        ("latency", ("latency", "timeout", "timeouts")),
        ("sales", ("quote", "demo", "enterprise")),
        ("refund", ("refund", "charged twice", "double charge")),
        ("privacy", ("gdpr", "ccpa", "erasure", "personal data", "delete my account")),
        ("legal", ("lawsuit", "attorney", "lawyer", "legal notice")),
        ("receipt", ("receipt",)),
    )
    for key, terms in checks:
        if find_terms(text, terms):
            return key
    return category if category in INTENTS else "other"


def classify_offline(sender: str, subject: str, body: str) -> Classification:
    text = f"{subject}\n{body}"
    scores = {name: find_terms(text, terms) for name, terms in CATEGORY_KEYWORDS.items()}
    best = max((len(hits) for hits in scores.values()), default=0)
    if best == 0:
        category = "other"
        signals: list[str] = []
    else:
        category = next(name for name in TIE_BREAK if len(scores[name]) == best)
        signals = list(scores[category])

    positive = find_terms(text, POSITIVE_TERMS)
    negative = find_terms(text, NEGATIVE_TERMS)
    positive_feedback = category == "other" and len(positive) >= 2 and not negative
    if positive_feedback:
        category = "feedback"
        signals = ["positive feedback"]

    sensitive_hits = find_terms(text, SENSITIVE_TERMS)
    sensitive = bool(sensitive_hits)
    if sensitive_hits:
        signals = signals + [f"sensitive:{term}" for term in sensitive_hits]

    if category == "spam" or positive_feedback:
        priority = "low"
    elif find_terms(text, URGENT_TERMS):
        priority = "urgent"
    elif find_terms(text, HIGH_TERMS):
        priority = "high"
    else:
        priority = "medium"

    if negative and len(negative) >= len(positive):
        sentiment = "negative"
    elif positive and len(positive) > len(negative):
        sentiment = "positive"
    else:
        sentiment = "neutral"

    intent_key = _intent_key(text, category, positive_feedback)
    name = greeting_name(sender)
    return Classification(
        category=category,
        priority=priority,
        sentiment=sentiment,
        intent=INTENTS[intent_key],
        suggested_reply=REPLIES[intent_key].format(name=name),
        confidence=_confidence(category, best, positive_feedback),
        sensitive=sensitive,
        model=OFFLINE_MODEL,
        signals=tuple(signals),
    )


def decide_route(result: Classification, threshold: float) -> tuple[str, str]:
    """High confidence dispatches. Sensitive content always waits for a person."""
    if result.sensitive:
        return "review_queue", "sensitive_content"
    if result.confidence + 1e-9 < threshold:
        return "review_queue", "low_confidence"
    return "auto_dispatch", "high_confidence"


SYSTEM_PROMPT = """You triage one inbound support or sales message for a software company.
Return only a JSON object with these keys:
category: billing, technical, sales, account, feedback, spam, or other
priority: low, medium, high, or urgent
sentiment: positive, neutral, or negative
intent: one short sentence describing what the sender wants
suggested_reply: a polite draft reply. Do not promise that a refund or deletion already happened.
confidence: a number from 0 to 1
sensitive: true when the message needs a human before any outbound action.
  Treat refunds, chargebacks, card numbers, legal threats, and privacy erasure as sensitive.
signals: an array of short strings naming the clues you used
"""


def _strip_fence(content: str) -> str:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _as_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    return bool(value)


def classification_from_payload(data: dict, model: str) -> Classification:
    category = str(data.get("category", "other")).strip().lower()
    priority = str(data.get("priority", "medium")).strip().lower()
    sentiment = str(data.get("sentiment", "neutral")).strip().lower()
    if category not in CATEGORIES or priority not in PRIORITIES or sentiment not in SENTIMENTS:
        raise ValueError("model returned an unknown label")
    intent = str(data.get("intent", "")).strip()
    reply = str(data.get("suggested_reply", "")).strip()
    if not intent or not reply:
        raise ValueError("model omitted intent or suggested_reply")
    confidence = float(data["confidence"])
    if not 0.0 <= confidence <= 1.0:
        raise ValueError("confidence out of range")
    raw_signals = data.get("signals") or []
    if not isinstance(raw_signals, list):
        raise ValueError("signals must be a list")
    signals = tuple(str(item) for item in raw_signals if str(item).strip())
    return Classification(
        category=category,
        priority=priority,
        sentiment=sentiment,
        intent=intent,
        suggested_reply=reply,
        confidence=confidence,
        sensitive=_as_bool(data.get("sensitive", False)),
        model=model,
        signals=signals,
    )


class Classifier:
    def __init__(self, settings: Settings, client: httpx.Client) -> None:
        self.settings = settings
        self.client = client

    def classify(self, *, sender: str, subject: str, body: str, source: str) -> Classification:
        mode = self.settings.resolved_triage_mode
        if mode == "offline":
            return classify_offline(sender, subject, body)
        if not self.settings.openai_api_key.strip():
            logger.info("llm mode requested without an API key; using offline rules")
            return with_model(classify_offline(sender, subject, body), FALLBACK_MODEL)
        try:
            return self._classify_llm(sender=sender, subject=subject, body=body, source=source)
        except (httpx.HTTPError, ValueError, KeyError, json.JSONDecodeError) as exc:
            logger.warning("llm classification failed: %s", type(exc).__name__)
            if not self.settings.llm_fallback_to_offline:
                raise TriageFailedError(
                    "Classification failed and offline fallback is disabled"
                ) from exc
            return with_model(classify_offline(sender, subject, body), FALLBACK_MODEL)

    def _classify_llm(self, *, sender: str, subject: str, body: str, source: str) -> Classification:
        url = self.settings.openai_base_url.rstrip("/") + "/chat/completions"
        user = f"Source: {source}\nFrom: {sender}\nSubject: {subject}\n\n{body[:8000]}"
        response = self.client.post(
            url,
            json={
                "model": self.settings.openai_model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user},
                ],
            },
            headers={"Authorization": f"Bearer {self.settings.openai_api_key.strip()}"},
            timeout=self.settings.openai_timeout_seconds,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        payload = json.loads(_strip_fence(content))
        if not isinstance(payload, dict):
            raise ValueError("model JSON was not an object")
        return classification_from_payload(payload, self.settings.openai_model)


def with_model(result: Classification, model: str) -> Classification:
    return Classification(
        category=result.category,
        priority=result.priority,
        sentiment=result.sentiment,
        intent=result.intent,
        suggested_reply=result.suggested_reply,
        confidence=result.confidence,
        sensitive=result.sensitive,
        model=model,
        signals=result.signals,
    )
