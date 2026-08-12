import pytest
from pydantic import ValidationError

from app.schemas import LeadQualification, LeadQualifyRequest


def test_valid_lead_request_parses():
    lead = LeadQualifyRequest(
        name="Jane Doe",
        email="jane@example.com",
        company="Acme Inc",
        employees=50,
    )
    assert lead.name == "Jane Doe"
    assert lead.source.value == "other"  # default


def test_invalid_email_rejected():
    with pytest.raises(ValidationError):
        LeadQualifyRequest(name="Jane", email="not-valid", company="Acme")


def test_negative_employees_rejected():
    with pytest.raises(ValidationError):
        LeadQualifyRequest(name="Jane", email="jane@example.com", company="Acme", employees=-5)


def test_whitespace_only_company_rejected():
    with pytest.raises(ValidationError):
        LeadQualifyRequest(name="Jane", email="jane@example.com", company="   ")


def test_short_phone_rejected():
    with pytest.raises(ValidationError):
        LeadQualifyRequest(
            name="Jane", email="jane@example.com", company="Acme", phone="12345"
        )


def test_valid_phone_accepted():
    lead = LeadQualifyRequest(
        name="Jane", email="jane@example.com", company="Acme", phone="+1 (415) 555-0132"
    )
    assert lead.phone == "+1 (415) 555-0132"


def test_lead_qualification_rejects_out_of_range_score():
    with pytest.raises(ValidationError):
        LeadQualification(
            lead_score=150,
            priority="HOT",
            buying_intent="high",
            intent="test",
            company_size="unknown",
            estimated_deal_size="Unknown",
            pain_points=[],
            recommended_next_action="call them",
            sales_summary="summary",
            confidence_score=0.5,
        )


def test_lead_qualification_rejects_invalid_priority_enum():
    with pytest.raises(ValidationError):
        LeadQualification(
            lead_score=50,
            priority="SIZZLING",  # not a valid enum value
            buying_intent="high",
            intent="test",
            company_size="unknown",
            estimated_deal_size="Unknown",
            pain_points=[],
            recommended_next_action="call them",
            sales_summary="summary",
            confidence_score=0.5,
        )


def test_lead_qualification_confidence_out_of_range_rejected():
    with pytest.raises(ValidationError):
        LeadQualification(
            lead_score=50,
            priority="WARM",
            buying_intent="medium",
            intent="test",
            company_size="unknown",
            estimated_deal_size="Unknown",
            pain_points=[],
            recommended_next_action="call them",
            sales_summary="summary",
            confidence_score=1.5,
        )
