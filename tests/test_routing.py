"""Confidence and sensitivity decide webhook dispatch versus human review."""

from tests.conftest import payload_from

EXPECTED = {
    "demo-seed-01": ("technical", "urgent", "auto_dispatch", "high_confidence"),
    "demo-seed-02": ("sales", "high", "auto_dispatch", "high_confidence"),
    "demo-seed-03": ("billing", "urgent", "review_queue", "sensitive_content"),
    "demo-seed-04": ("spam", "low", "auto_dispatch", "high_confidence"),
    "demo-seed-05": ("account", "high", "review_queue", "sensitive_content"),
    "demo-seed-06": ("technical", "high", "auto_dispatch", "high_confidence"),
    "demo-seed-07": ("technical", "high", "auto_dispatch", "high_confidence"),
    "demo-seed-08": ("feedback", "low", "auto_dispatch", "high_confidence"),
    "demo-seed-09": ("other", "medium", "review_queue", "low_confidence"),
    "demo-seed-10": ("billing", "medium", "auto_dispatch", "high_confidence"),
    "demo-seed-11": ("account", "urgent", "review_queue", "sensitive_content"),
    "demo-seed-12": ("other", "medium", "review_queue", "low_confidence"),
}


def test_sensitive_high_confidence_stays_in_review(client, samples):
    refund = next(item for item in samples if item["idempotency_key"] == "demo-seed-03")
    body = client.post("/api/messages", json=payload_from(refund)).json()
    assert body["classification"]["sensitive"] is True
    assert body["classification"]["confidence"] >= 0.8
    assert body["routing"] == {"decision": "review_queue", "reason": "sensitive_content"}
    assert body["review"]["status"] == "pending"
    assert body["delivery"]["outcome"] == "none"


def test_seed_portfolio_mix_is_stable(client):
    first = client.post("/api/demo/seed")
    second = client.post("/api/demo/seed")
    assert first.status_code == 200
    assert first.json()["inserted"] == 12
    assert second.json() == {"inserted": 0, "total": 12}

    stats = client.get("/api/stats").json()
    assert stats["total"] == 12
    assert stats["auto_dispatched"] == 7
    assert stats["pending_review"] == 5
    assert stats["webhook_skipped"] == 7

    messages = client.get("/api/messages?limit=20").json()
    assert messages[0]["idempotency_key"] == "demo-seed-01"
    by_key = {item["idempotency_key"]: item for item in messages}
    assert set(by_key) == set(EXPECTED)
    for key, (category, priority, decision, reason) in EXPECTED.items():
        item = by_key[key]
        assert item["classification"]["category"] == category, key
        assert item["classification"]["priority"] == priority, key
        assert item["routing"]["decision"] == decision, key
        assert item["routing"]["reason"] == reason, key

    queue = client.get("/api/review-queue").json()
    assert [item["idempotency_key"] for item in queue] == [
        "demo-seed-03",
        "demo-seed-11",
        "demo-seed-05",
        "demo-seed-09",
        "demo-seed-12",
    ]
