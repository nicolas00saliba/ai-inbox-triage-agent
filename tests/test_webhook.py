"""Webhook attempts, backoff, and permanent failures."""

import httpx

from tests.conftest import mock_client, payload_from


def test_retries_then_succeeds(make_client, samples):
    calls = {"n": 0}
    delays = []

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503, json={"error": "unavailable"})
        return httpx.Response(200, json={"ok": True})

    http = mock_client(handler)
    with make_client(
        http_client=http,
        webhook_url="http://hooks.test/triage",
        webhook_backoff_base_seconds=0.5,
        sleep=delays.append,
    ) as client:
        body = client.post("/api/messages", json=payload_from(samples[0])).json()
        logs = client.get("/api/webhook-deliveries").json()
    http.close()
    assert calls["n"] == 3
    assert delays == [0.5, 1.0]
    assert body["routing"]["decision"] == "auto_dispatch"
    assert body["delivery"]["outcome"] == "success"
    assert body["delivery"]["attempts"] == 3
    assert body["delivery"]["last_status_code"] == 200
    assert [item["attempt"] for item in logs] == [3, 2, 1]
    assert [item["status"] for item in logs] == ["success", "failed", "failed"]


def test_exhausted_retries_are_logged_as_failed(make_client, samples):
    calls = {"n": 0}

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        raise httpx.ConnectError("refused")

    http = mock_client(handler)
    with make_client(
        http_client=http,
        webhook_url="http://hooks.test/triage",
        webhook_max_attempts=3,
        sleep=lambda _seconds: None,
    ) as client:
        body = client.post("/api/messages", json=payload_from(samples[1])).json()
    http.close()
    assert calls["n"] == 3
    assert body["delivery"]["outcome"] == "failed"
    assert body["delivery"]["attempts"] == 3
    assert body["delivery"]["last_error"] == "ConnectError"
    assert body["routing"]["decision"] == "auto_dispatch"


def test_client_error_is_not_retried(make_client, samples):
    calls = {"n": 0}
    delays = []

    def handler(_request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(400, json={"error": "bad payload"})

    http = mock_client(handler)
    with make_client(
        http_client=http,
        webhook_url="http://hooks.test/triage",
        sleep=delays.append,
    ) as client:
        body = client.post("/api/messages", json=payload_from(samples[0])).json()
    http.close()
    assert calls["n"] == 1
    assert delays == []
    assert body["delivery"]["outcome"] == "failed"
    assert body["delivery"]["last_error"] == "HTTP 400"
    assert body["delivery"]["attempts"] == 1


def test_missing_webhook_url_is_skipped(client, samples):
    body = client.post("/api/messages", json=payload_from(samples[0])).json()
    assert body["delivery"]["outcome"] == "skipped"
    assert body["delivery"]["attempts"] == 0
    logs = client.get(f"/api/webhook-deliveries?message_id={body['id']}").json()
    assert len(logs) == 1
    assert logs[0]["status"] == "skipped"
    assert logs[0]["error"] == "webhook_url_not_configured"


def test_rate_limit_is_retried(make_client, samples):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, json={"error": "slow down"})
        payload = httpx.Response(200, content=request.content).json()
        assert payload["dispatched_by"] == "auto"
        assert payload["message"]["subject"] == samples[7]["subject"]
        return httpx.Response(204)

    http = mock_client(handler)
    with make_client(
        http_client=http,
        webhook_url="http://hooks.test/triage",
        sleep=lambda _seconds: None,
    ) as client:
        body = client.post("/api/messages", json=payload_from(samples[7])).json()
    http.close()
    assert calls["n"] == 2
    assert body["delivery"]["outcome"] == "success"
    assert body["delivery"]["last_status_code"] == 204
