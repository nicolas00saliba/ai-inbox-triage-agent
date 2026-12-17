"""Shared API fixtures. Each test gets its own SQLite file and no sample seed."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.seed import SAMPLE_MESSAGES


def payload_from(sample: dict, **extra: object) -> dict:
    data = {
        "source": sample["source"],
        "sender": sample["sender"],
        "subject": sample["subject"],
        "body": sample["body"],
    }
    data.update(extra)
    return data


@pytest.fixture
def samples() -> list[dict]:
    return SAMPLE_MESSAGES


@pytest.fixture
def make_client(tmp_path):
    def _make(**overrides):
        http_client = overrides.pop("http_client", None)
        sleeper = overrides.pop("sleep", None)
        params = {
            "_env_file": None,
            "database_path": str(tmp_path / "triage.db"),
            "triage_mode": "offline",
            "openai_api_key": "",
            "openai_base_url": "https://api.openai.com/v1",
            "webhook_url": "",
            "webhook_max_attempts": 3,
            "webhook_backoff_base_seconds": 0.5,
            "webhook_timeout_seconds": 2.0,
            "confidence_threshold": 0.80,
            "llm_fallback_to_offline": True,
            "seed_on_startup": False,
        }
        params.update(overrides)
        settings = Settings(**params)
        application = create_app(settings, http_client=http_client, sleep=sleeper)
        return TestClient(application)

    return _make


@pytest.fixture
def client(make_client):
    with make_client() as test_client:
        yield test_client


def mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))
