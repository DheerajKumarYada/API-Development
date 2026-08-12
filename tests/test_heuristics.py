from app.heuristics import heuristic_qualify
from app.schemas import LeadQualifyRequest


def _make_lead(**overrides):
    base = {
        "name": "Test User",
        "email": "test@example.com",
        "company": "TestCo",
    }
    base.update(overrides)
    return LeadQualifyRequest(**base)


def test_heuristic_scores_within_bounds():
    lead = _make_lead(message="Just browsing, no real interest.")
    result = heuristic_qualify(lead)
    assert 0 <= result.lead_score <= 100


def test_heuristic_high_intent_keywords_boost_score():
    low = heuristic_qualify(_make_lead(message="hi"))
    high = heuristic_qualify(
        _make_lead(
            designation="VP of Sales",
            employees=500,
            message="We have budget approved and want to purchase this quarter, please send a quote urgently.",
        )
    )
    assert high.lead_score > low.lead_score
    assert high.priority in ("HOT", "WARM")


def test_heuristic_company_size_mapping():
    startup = heuristic_qualify(_make_lead(employees=5))
    enterprise = heuristic_qualify(_make_lead(employees=5000))
    assert startup.company_size.value == "startup"
    assert enterprise.company_size.value == "enterprise"


def test_heuristic_handles_no_employees_field():
    lead = _make_lead()  # employees not set
    result = heuristic_qualify(lead)
    assert result.company_size.value == "unknown"


def test_heuristic_confidence_is_low():
    # The fallback should always signal reduced confidence since it's not the LLM.
    result = heuristic_qualify(_make_lead())
    assert result.confidence_score <= 0.5
