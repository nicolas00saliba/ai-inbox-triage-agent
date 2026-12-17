"""Offline rules, threshold behavior, and the OpenAI-compatible client."""

import json

import httpx

from app.classifier import classify_offline
from tests.conftest import mock_client, payload_from


def test_offline_outage_is_structured_and_confident(samples):
    sample = samples[0]
    result = classify_offline(sample["sender"], sample["subject"], sample["body"])
    assert result.category == "technical"
    assert result.priority == "urgent"
    assert result.sentiment == "negative"
    assert result.sensitive is False
    assert result.confidence >= 0.8
    assert result.model == "offline-rules-v1"
    assert "Maya" in result.suggested_reply
    assert "502" in result.signals or "502s" in result.signals


def test_offline_mode_does_not_call_the_network(make_client, samples):
    def handler(_request):
        raise AssertionError("offline mode called the network")

    http = mock_client(handler)
    with make_client(http_client=http, triage_mode="offline", openai_api_key="sk-test") as client:
        response = client.post("/api/messages", json=payload_from(samples[0]))
    http.close()
    assert response.status_code == 201
    assert response.json()["classification"]["model"] == "offline-rules-v1"


def test_vague_message_stays_below_the_threshold(client, samples):
    response = client.post("/api/messages", json=payload_from(samples[11]))
    body = response.json()
    assert body["classification"]["category"] == "other"
    assert body["classification"]["confidence"] < 0.8
    assert body["routing"] == {"decision": "review_queue", "reason": "low_confidence"}


def test_threshold_can_hold_a_confident_message(make_client, samples):
    with make_client(confidence_threshold=0.99) as client:
        body = client.post("/api/messages", json=payload_from(samples[0])).json()
    assert body["classification"]["confidence"] < 0.99
    assert body["routing"]["reason"] == "low_confidence"


def test_lower_threshold_releases_a_vague_message(make_client, samples):
    with make_client(confidence_threshold=0.30) as client:
        body = client.post("/api/messages", json=payload_from(samples[11])).json()
    assert body["routing"] == {"decision": "auto_dispatch", "reason": "high_confidence"}


def test_llm_json_is_used_when_configured(make_client):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        assert request.headers["authorization"] == "Bearer sk-test"
        content = json.dumps(
            {
                "category": "technical",
                "priority": "high",
                "sentiment": "negative",
                "intent": "Report an API error",
                "suggested_reply": "We are looking into the API error now.",
                "confidence": 0.88,
                "sensitive": False,
                "signals": ["api"],
            }
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": f"```json\n{content}\n```"}}]}
        )

    http = mock_client(handler)
    with make_client(
        http_client=http,
        triage_mode="llm",
        openai_api_key="sk-test",
        openai_base_url="https://llm.test/v1",
        openai_model="demo-model",
    ) as client:
        body = client.post(
            "/api/messages",
            json={
                "source": "email",
                "sender": "ada@example.com",
                "subject": "Hello",
                "body": "Something odd happened.",
            },
        ).json()
    http.close()
    assert body["classification"]["model"] == "demo-model"
    assert body["classification"]["intent"] == "Report an API error"
    assert body["classification"]["confidence"] == 0.88
    assert body["routing"]["decision"] == "auto_dispatch"


def test_llm_failure_falls_back_offline(make_client, samples):
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "unavailable"})

    http = mock_client(handler)
    with make_client(http_client=http, triage_mode="llm", openai_api_key="sk-test") as client:
        body = client.post("/api/messages", json=payload_from(samples[0])).json()
    http.close()
    assert body["classification"]["model"] == "offline-fallback"
    assert body["classification"]["category"] == "technical"


def test_llm_failure_without_fallback_is_502(make_client, samples):
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "down"})

    http = mock_client(handler)
    with make_client(
        http_client=http,
        triage_mode="llm",
        openai_api_key="sk-test",
        llm_fallback_to_offline=False,
    ) as client:
        response = client.post("/api/messages", json=payload_from(samples[0]))
    http.close()
    assert response.status_code == 502


def test_llm_mode_without_a_key_uses_offline_fallback(make_client, samples):
    def handler(_request):
        raise AssertionError("missing key should not call the network")

    http = mock_client(handler)
    with make_client(http_client=http, triage_mode="llm", openai_api_key="") as client:
        body = client.post("/api/messages", json=payload_from(samples[0])).json()
    http.close()
    assert body["classification"]["model"] == "offline-fallback"
