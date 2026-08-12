from app.llm_client import LLMError
from tests.conftest import VALID_LLM_RESPONSE, FakeLLMClient


def test_health_endpoint(client_factory, fake_llm_success):
    client = client_factory(fake_llm_success)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "cache" in body


def test_qualify_lead_success(client_factory, fake_llm_success, sample_lead_payload):
    client = client_factory(fake_llm_success)
    resp = client.post("/api/v1/lead/qualify", json=sample_lead_payload)

    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["qualification"]["lead_score"] == VALID_LLM_RESPONSE["lead_score"]
    assert body["qualification"]["priority"] == "HOT"
    assert body["usage"]["llm_provider"] == "openai"
    assert body["usage"]["cached"] is False
    assert "X-Request-ID" in resp.headers


def test_qualify_lead_missing_required_field(client_factory, fake_llm_success, sample_lead_payload):
    client = client_factory(fake_llm_success)
    del sample_lead_payload["email"]
    resp = client.post("/api/v1/lead/qualify", json=sample_lead_payload)
    assert resp.status_code == 422


def test_qualify_lead_invalid_email(client_factory, fake_llm_success, sample_lead_payload):
    client = client_factory(fake_llm_success)
    sample_lead_payload["email"] = "not-an-email"
    resp = client.post("/api/v1/lead/qualify", json=sample_lead_payload)
    assert resp.status_code == 422
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "VALIDATION_ERROR"


def test_qualify_lead_blank_name_rejected(client_factory, fake_llm_success, sample_lead_payload):
    client = client_factory(fake_llm_success)
    sample_lead_payload["name"] = "   "
    resp = client.post("/api/v1/lead/qualify", json=sample_lead_payload)
    assert resp.status_code == 422


def test_qualify_lead_bad_phone_rejected(client_factory, fake_llm_success, sample_lead_payload):
    client = client_factory(fake_llm_success)
    sample_lead_payload["phone"] = "123"
    resp = client.post("/api/v1/lead/qualify", json=sample_lead_payload)
    assert resp.status_code == 422


def test_qualify_lead_llm_malformed_json_falls_back_to_heuristic(
    client_factory, sample_lead_payload
):
    fake_client = FakeLLMClient(malformed_text="This is not JSON at all, sorry!")
    client = client_factory(fake_client)
    resp = client.post("/api/v1/lead/qualify", json=sample_lead_payload)

    assert resp.status_code == 200
    body = resp.json()
    assert body["usage"]["llm_provider"] == "heuristic_fallback"
    assert 0 <= body["qualification"]["lead_score"] <= 100


def test_qualify_lead_llm_transport_error_falls_back_to_heuristic(
    client_factory, sample_lead_payload
):
    fake_client = FakeLLMClient(raise_error=LLMError("connection timed out"))
    client = client_factory(fake_client)
    resp = client.post("/api/v1/lead/qualify", json=sample_lead_payload)

    assert resp.status_code == 200
    body = resp.json()
    assert body["usage"]["llm_provider"] == "heuristic_fallback"


def test_qualify_lead_llm_schema_violation_falls_back_to_heuristic(
    client_factory, sample_lead_payload
):
    bad_response = dict(VALID_LLM_RESPONSE)
    bad_response["lead_score"] = 500  # out of allowed 0-100 range
    fake_client = FakeLLMClient(response_dict=bad_response)
    client = client_factory(fake_client)
    resp = client.post("/api/v1/lead/qualify", json=sample_lead_payload)

    assert resp.status_code == 200
    body = resp.json()
    assert body["usage"]["llm_provider"] == "heuristic_fallback"


def test_qualify_lead_response_is_cached_on_second_call(
    client_factory, fake_llm_success, sample_lead_payload
):
    client = client_factory(fake_llm_success)

    first = client.post("/api/v1/lead/qualify", json=sample_lead_payload)
    second = client.post("/api/v1/lead/qualify", json=sample_lead_payload)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["usage"]["cached"] is False
    assert second.json()["usage"]["cached"] is True
    # LLM should only have been called once thanks to the cache
    assert len(fake_llm_success.calls) == 1


def test_qualify_lead_minimal_optional_fields(client_factory, fake_llm_success):
    client = client_factory(fake_llm_success)
    minimal_payload = {
        "name": "Jane Doe",
        "email": "jane@example.com",
        "company": "Acme Inc",
    }
    resp = client.post("/api/v1/lead/qualify", json=minimal_payload)
    assert resp.status_code == 200


def test_root_endpoint(client_factory, fake_llm_success):
    client = client_factory(fake_llm_success)
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
