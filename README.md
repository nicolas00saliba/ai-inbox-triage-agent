# AI Inbox Triage Agent

**Portfolio demonstration.** This repository is a public sample of an inbox-triage service. The messages, companies, and product names in the sample inbox are fictional. It is not client work, it is not connected to a real support desk, and it is not a production deployment.

The service accepts a support or lead message, classifies it into structured fields, and then either delivers it to an outbound webhook or holds it for a person. You can run the whole path with no API key.

![Triage console overview](docs/dashboard-overview.png)

![Human review queue](docs/review-queue.png)

The screenshots above are from this app, offline rules, with `WEBHOOK_URL` pointed at a local receiver so auto-dispatched rows show a successful delivery. With no URL configured, those same rows are stored as skipped and the review queue behaves the same way.

## What it does

1. `POST /api/messages` stores the message. A repeated idempotency key returns the original result and does not deliver again.
2. A classifier fills category, priority, sentiment, intent, a suggested reply, a confidence score, and a sensitive flag.
3. Confidence at or above the threshold (default `0.80`) is auto-dispatched to `WEBHOOK_URL`.
4. Anything below the threshold, plus refunds, chargebacks, card references, legal threats, and privacy-erasure requests, waits in the review queue even when the score is high.
5. Approving a queued item sends the webhook. Rejecting it sends nothing.

`TRIAGE_MODE=offline` is the default whenever `OPENAI_API_KEY` is empty (`TRIAGE_MODE=auto` resolves the same way). The offline engine is deterministic keyword rules, so tests and the dashboard do not need a network call. Set `TRIAGE_MODE=llm` and a key to use any OpenAI-compatible chat-completions endpoint. If that call fails and fallback is on, the rules engine still returns a result and labels the model `offline-fallback`.

## Architecture

```mermaid
flowchart LR
  UI[Demo dashboard] --> API[FastAPI]
  Hook[Inbox or form POST] --> API
  API --> DB[(SQLite)]
  API --> CL{Classifier}
  CL -->|TRIAGE_MODE=offline| Rules[Deterministic rules]
  CL -->|API key set| LLM[OpenAI-compatible API]
  LLM -.->|failure| Rules
  CL --> Gate{Confidence and sensitivity}
  Gate -->|at or above threshold| WH[Webhook dispatcher]
  WH --> Log[Attempt log and exponential backoff]
  Gate -->|low confidence or sensitive| Queue[Human review queue]
  Queue -->|approve| WH
  Queue -->|reject| DB
```

## Quickstart

Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The console loads a fictional inbox on startup. Interactive API docs are at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

```bash
curl -s http://127.0.0.1:8000/api/messages \
  -H 'content-type: application/json' \
  -H 'Idempotency-Key: demo-curl-1' \
  -d '{
    "source": "email",
    "sender": "ada@example.com",
    "subject": "Search API timeouts",
    "body": "The search API is throwing timeouts after yesterday'\''s release."
  }'
```

Copy `.env.example` to `.env` to point the classifier at an OpenAI-compatible API or to set a webhook URL. Do not commit `.env`.

### Docker

```bash
docker build -t ai-inbox-triage-agent .
docker run --rm -p 8000:8000 ai-inbox-triage-agent
```

The image runs as a non-root user, stores SQLite on the `/data` volume, and boots in offline mode with the sample inbox.

### Configuration

| Variable | Default | Role |
| --- | --- | --- |
| `TRIAGE_MODE` | `auto` | `auto`, `offline`, or `llm`. `auto` is offline when no API key is set. |
| `OPENAI_API_KEY` | empty | Bearer token for the chat-completions call. |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Compatible gateway, no trailing path beyond `/v1`. |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model name sent to that gateway. |
| `CONFIDENCE_THRESHOLD` | `0.80` | Minimum confidence for auto-dispatch. |
| `WEBHOOK_URL` | empty | Where auto-dispatch and approvals POST the event. |
| `WEBHOOK_MAX_ATTEMPTS` | `3` | Attempts for network errors, HTTP 429, and HTTP 5xx. |
| `WEBHOOK_BACKOFF_BASE_SECONDS` | `0.5` | First retry delay. Later delays double. |
| `DATABASE_PATH` | `data/triage.db` | SQLite file. |
| `SEED_ON_STARTUP` | `true` | Insert the fictional inbox if those keys are not already stored. |

Other 4xx webhook responses are not retried. Every attempt is stored and shown on the message.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` | Dashboard. |
| `GET` | `/health` | Liveness, demo flag, and the active triage mode. |
| `POST` | `/api/messages` | Ingest, classify, and route. Send `Idempotency-Key` or `idempotency_key`. Replay returns HTTP 200. |
| `GET` | `/api/messages` | Newest messages first. `limit` is 1–100. |
| `GET` | `/api/messages/{id}` | One message with classification, route, review, and delivery. |
| `GET` | `/api/stats` | Counts and average confidence. |
| `GET` | `/api/review-queue` | Queue. `status` is `pending` (default), `approved`, `rejected`, or `all`. |
| `POST` | `/api/review-queue/{id}/approve` | Approve and dispatch. `{id}` is the review id. Optional `note`. |
| `POST` | `/api/review-queue/{id}/reject` | Reject. Nothing is sent. |
| `GET` | `/api/webhook-deliveries` | Attempt log. Optional `message_id`. |
| `POST` | `/api/demo/seed` | Insert the fictional inbox. Safe to call again. |

The approve and reject ids are review ids (`review.id` on each message), not message ids.

A dispatched body looks like this:

```json
{
  "event": "message.triaged",
  "dispatched_by": "auto",
  "message": {"id": "...", "source": "email", "sender": "...", "subject": "...", "body": "..."},
  "classification": {"category": "technical", "priority": "urgent", "confidence": 0.93, "sensitive": false},
  "routing": {"decision": "auto_dispatch", "reason": "high_confidence"},
  "review": null
}
```

`dispatched_by` is `human` after an approval. The original routing reason is kept so a sensitive item still shows why it waited.

## Dashboard

The page at `/` is a static dark console (a light theme is in the header toggle) with no build step. It shows live counts, the latest messages, the classification for the selected row, and the review queue. **New message** runs the same ingest API. Approve and Reject call the review endpoints.

Sample senders use `.example` addresses. Harborlane, the product they mention, is fictional.

## Tests

```bash
ruff check .
pytest
```

The suite covers ingestion and validation, idempotency (body key, header key, and a single webhook delivery), offline classification, the confidence threshold, sensitive routing, review approval and rejection, and webhook retry, rate-limit retry, permanent 4xx, connection failure, and the skipped-URL case. LLM tests use an in-process `httpx` mock transport, so they do not call a real model.

GitHub Actions (`.github/workflows/ci.yml`) runs the same lint and test commands on Python 3.12.

## Project layout

```text
app/                FastAPI app, rules engine, SQLite, webhook dispatcher, dashboard
app/static/         HTML, CSS, and vanilla JS
tests/              pytest suite
docs/               Screenshots used above
.github/workflows/  CI
```

## License

[MIT](LICENSE).
