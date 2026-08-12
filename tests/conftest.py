import json
import os

import pytest

# Set required env vars BEFORE importing the app so Settings() resolves cleanly.
os.environ.setdefault("LLM_PROVIDER", "openai")
os.environ.setdefault("OPENAI_API_KEY", "test-key-not-real")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("CACHE_ENABLED", "true")

from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.llm_client import LLMResult  # noqa: E402
from app.main import app, get_llm_client_dep  # noqa: E402


class FakeLLMClient:
    """A stand-in LLM client whose response is controlled per-test."""

    def __init__(self, response_dict=None, raise_error=None, malformed_text=None):
        self.response_dict = response_dict
        self.raise_error = raise_error
        self.malformed_text = malformed_text
        self.calls = []

    def complete_json(self, system_prompt, user_prompt):
        self.calls.append((system_prompt, user_prompt))
        if self.raise_error:
            raise self.raise_error
        raw_text = self.malformed_text if self.malformed_text is not None else json.dumps(self.response_dict)
        return LLMResult(
            raw_text=raw_text,
            input_tokens=120,
            output_tokens=80,
            latency_ms=250,
            provider="openai",
            model="gpt-4o-mini",
        )


VALID_LLM_RESPONSE = {
    "lead_score": 82,
    "priority": "HOT",
    "buying_intent": "high",
    "intent": "Looking to purchase CRM automation software this quarter",
    "company_size": "mid_market",
    "estimated_deal_size": "$10K-$25K/yr",
    "pain_points": ["Manual sales tracking", "No lead scoring system"],
    "recommended_next_action": "Schedule a demo call within 48 hours",
    "sales_summary": "Priya is a VP of Sales at a 220-person SaaS company evaluating "
    "CRM automation with approved budget for this quarter.",
    "confidence_score": 0.9,
}


@pytest.fixture
def sample_lead_payload():
    return {
        "name": "Priya Sharma",
        "email": "priya.sharma@brightwave-tech.com",
        "phone": "+91 98765 43210",
        "company": "Brightwave Technologies",
        "designation": "VP of Sales",
        "industry": "SaaS",
        "employees": 220,
        "country": "India",
        "source": "website",
        "message": (
            "We're evaluating CRM automation tools for our 40-person sales team. "
            "Budget is approved for this quarter."
        ),
    }


@pytest.fixture
def fake_llm_success():
    return FakeLLMClient(response_dict=VALID_LLM_RESPONSE)


@pytest.fixture
def client_factory():
    """Returns a function that builds a TestClient with a given fake LLM client injected."""

    _created_clients: list = []

    def _factory(fake_client):
        get_settings.cache_clear()
        app.dependency_overrides[get_llm_client_dep] = lambda: fake_client
        # Use TestClient as a context manager so FastAPI's lifespan (startup)
        # actually runs and populates app-level state (settings/cache).
        client = TestClient(app)
        client.__enter__()
        _created_clients.append(client)
        return client

    yield _factory
    for c in _created_clients:
        c.__exit__(None, None, None)
    app.dependency_overrides.clear()
