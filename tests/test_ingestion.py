"""Ingestion, listing, and the demonstration shell."""


def test_health_reports_offline_demo(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["demo"] is True
    assert body["service"] == "ai-inbox-triage-agent"
    assert body["triage_mode"] == "offline"
    assert body["confidence_threshold"] == 0.8


def test_dashboard_is_labeled_as_a_demonstration(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "Portfolio demonstration" in page.text
    assert "not client work" in page.text.lower() or "Not client work" in page.text
    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_create_list_and_get_message(client, samples):
    created = client.post("/api/messages", json=_payload(samples[0]))
    assert created.status_code == 201
    body = created.json()
    assert body["idempotent_replay"] is False
    assert body["subject"] == samples[0]["subject"]

    listed = client.get("/api/messages").json()
    assert [item["id"] for item in listed] == [body["id"]]

    fetched = client.get(f"/api/messages/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["classification"]["category"] == "technical"


def test_validation_rejects_empty_sender(client):
    response = client.post(
        "/api/messages",
        json={"source": "email", "sender": "a", "subject": "Hi", "body": "Hello there"},
    )
    assert response.status_code == 422


def test_missing_message_is_404(client):
    response = client.get("/api/messages/does-not-exist")
    assert response.status_code == 404
    assert response.json()["detail"] == "Message not found"


def test_stats_start_at_zero(client):
    stats = client.get("/api/stats").json()
    assert stats["total"] == 0
    assert stats["pending_review"] == 0
    assert stats["demo"] is True


def _payload(sample: dict) -> dict:
    return {
        "source": sample["source"],
        "sender": sample["sender"],
        "subject": sample["subject"],
        "body": sample["body"],
    }
