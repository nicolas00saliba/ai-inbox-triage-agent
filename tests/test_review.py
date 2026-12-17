"""Human approval dispatches. Rejection does not. Closed items stay closed."""

import httpx

from tests.conftest import mock_client, payload_from


def _queue_message(client, sample):
    response = client.post("/api/messages", json=payload_from(sample))
    assert response.status_code == 201
    body = response.json()
    assert body["routing"]["decision"] == "review_queue"
    return body


def test_queue_lists_pending_items(client, samples):
    refund = _queue_message(client, samples[2])
    vague = _queue_message(client, samples[11])
    queued = client.get("/api/review-queue").json()
    assert [item["id"] for item in queued] == [refund["id"], vague["id"]]
    assert client.get("/api/review-queue?status=approved").json() == []


def test_approve_dispatches_once_and_second_attempt_conflicts(make_client, samples):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json_body(request))
        return httpx.Response(200, json={"ok": True})

    http = mock_client(handler)
    with make_client(http_client=http, webhook_url="http://hooks.test/triage") as client:
        queued = _queue_message(client, samples[2])
        review_id = queued["review"]["id"]
        approved = client.post(
            f"/api/review-queue/{review_id}/approve",
            json={"note": "Looks correct."},
        )
        assert approved.status_code == 200
        body = approved.json()
        assert body["review"]["status"] == "approved"
        assert body["review"]["note"] == "Looks correct."
        assert body["delivery"]["outcome"] == "success"
        assert body["delivery"]["attempts"] == 1
        again = client.post(f"/api/review-queue/{review_id}/approve", json={})
        assert again.status_code == 409
        assert client.get("/api/review-queue").json() == []
        assert client.get("/api/review-queue?status=approved").json()[0]["id"] == queued["id"]
    http.close()
    assert len(calls) == 1
    assert calls[0]["event"] == "message.triaged"
    assert calls[0]["dispatched_by"] == "human"
    assert calls[0]["review"]["status"] == "approved"
    assert calls[0]["classification"]["category"] == "billing"


def test_reject_does_not_dispatch(make_client, samples):
    def handler(_request):
        raise AssertionError("reject must not call the webhook")

    http = mock_client(handler)
    with make_client(http_client=http, webhook_url="http://hooks.test/triage") as client:
        queued = _queue_message(client, samples[11])
        review_id = queued["review"]["id"]
        rejected = client.post(
            f"/api/review-queue/{review_id}/reject",
            json={"note": "Not actionable."},
        )
        assert rejected.status_code == 200
        body = rejected.json()
        assert body["review"]["status"] == "rejected"
        assert body["review"]["note"] == "Not actionable."
        assert body["delivery"]["outcome"] == "none"
        again = client.post(f"/api/review-queue/{review_id}/approve", json={})
        assert again.status_code == 409
    http.close()


def test_unknown_review_is_404(client):
    assert client.post("/api/review-queue/missing/approve", json={}).status_code == 404
    assert client.post("/api/review-queue/missing/reject", json={}).status_code == 404


def json_body(request: httpx.Request) -> dict:
    return httpx.Response(200, content=request.content).json()
