"""Same idempotency key returns the original triage and does not redeliver."""

import httpx

from tests.conftest import mock_client, payload_from


def test_body_key_replays_original_message(client, samples):
    first_body = payload_from(samples[0], idempotency_key=" same ")
    second_body = payload_from(samples[1], idempotency_key="same")

    first = client.post("/api/messages", json=first_body)
    second = client.post("/api/messages", json=second_body)

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["idempotent_replay"] is True
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["subject"] == samples[0]["subject"]
    assert len(client.get("/api/messages").json()) == 1


def test_header_key_wins_and_replays(client, samples):
    payload = payload_from(samples[0], idempotency_key="body-key")
    headers = {"Idempotency-Key": "header-key"}

    first = client.post("/api/messages", json=payload, headers=headers)
    second = client.post("/api/messages", json=payload_from(samples[1]), headers=headers)

    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert client.get("/api/messages").json()[0]["idempotency_key"] == "header-key"


def test_blank_key_does_not_collapse_messages(client, samples):
    payload = payload_from(samples[9], idempotency_key="   ")
    first = client.post("/api/messages", json=payload)
    second = client.post("/api/messages", json=payload)
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] != second.json()["id"]


def test_replay_does_not_deliver_twice(make_client, samples):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(200, json={"ok": True})

    http = mock_client(handler)
    with make_client(http_client=http, webhook_url="http://hooks.test/triage") as client:
        payload = payload_from(samples[0], idempotency_key="deliver-once")
        assert client.post("/api/messages", json=payload).status_code == 201
        assert client.post("/api/messages", json=payload).status_code == 200
    http.close()
    assert calls["n"] == 1
