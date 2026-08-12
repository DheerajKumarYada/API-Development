"""
Request/response contracts for the lead qualification API.

Keeping these strict (rather than loosey-goosey dicts) is what lets us
validate LLM output before it ever reaches the caller.
"""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, field_validator


class LeadSource(str, Enum):
    WEBSITE = "website"
    REFERRAL = "referral"
    LINKEDIN = "linkedin"
    COLD_OUTREACH = "cold_outreach"
    EVENT = "event"
    ADVERTISEMENT = "advertisement"
    ORGANIC_SEARCH = "organic_search"
    OTHER = "other"


class LeadQualifyRequest(BaseModel):
    """Incoming lead payload."""

    name: str = Field(..., min_length=1, max_length=120, description="Full name of the lead")
    email: EmailStr = Field(..., description="Business or personal email")
    phone: Optional[str] = Field(default=None, max_length=30)
    company: str = Field(..., min_length=1, max_length=200)
    designation: Optional[str] = Field(default=None, max_length=150, description="Job title")
    industry: Optional[str] = Field(default=None, max_length=100)
    employees: Optional[int] = Field(
        default=None, ge=0, le=10_000_000, description="Employee headcount at the company"
    )
    country: Optional[str] = Field(default=None, max_length=100)
    source: Optional[LeadSource] = Field(default=LeadSource.OTHER)
    message: Optional[str] = Field(
        default=None, max_length=4000, description="Free-text inquiry/message from the lead"
    )

    @field_validator("name", "company")
    @classmethod
    def strip_and_require_non_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("must not be blank or whitespace only")
        return v

    @field_validator("phone")
    @classmethod
    def basic_phone_sanity(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        v = v.strip()
        digits = [c for c in v if c.isdigit()]
        if len(digits) < 7:
            raise ValueError("phone number looks too short to be valid")
        return v

    model_config = {
        "json_schema_extra": {
            "example": {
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
                    "Budget is approved for this quarter, looking to onboard within 30 days."
                ),
            }
        }
    }


class Priority(str, Enum):
    HOT = "HOT"
    WARM = "WARM"
    COLD = "COLD"


class BuyingIntent(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class CompanySize(str, Enum):
    ENTERPRISE = "enterprise"  # 1000+
    MID_MARKET = "mid_market"  # 100-999
    SMALL_BUSINESS = "small_business"  # 10-99
    STARTUP = "startup"  # 1-9
    UNKNOWN = "unknown"


class LeadQualification(BaseModel):
    """Structured qualification output returned by the LLM (and validated by us)."""

    lead_score: int = Field(..., ge=0, le=100, description="Overall qualification score")
    priority: Priority
    buying_intent: BuyingIntent
    intent: str = Field(..., min_length=1, max_length=500, description="One-line summary of what the lead wants")
    company_size: CompanySize
    estimated_deal_size: str = Field(
        ..., description="Rough deal size band, e.g. '$5K-$15K' or 'Unknown'"
    )
    pain_points: list[str] = Field(default_factory=list, max_length=8)
    recommended_next_action: str = Field(..., min_length=1, max_length=300)
    sales_summary: str = Field(..., min_length=1, max_length=800)
    confidence_score: float = Field(..., ge=0.0, le=1.0, description="Model's confidence in this assessment")

    @field_validator("pain_points")
    @classmethod
    def limit_pain_point_length(cls, v: list[str]) -> list[str]:
        return [p.strip()[:200] for p in v if p and p.strip()]


class UsageInfo(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    llm_provider: str
    llm_model: str
    cached: bool = False
    latency_ms: int = 0


class LeadQualifyResponse(BaseModel):
    success: bool = True
    request_id: str
    qualification: LeadQualification
    usage: UsageInfo


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    success: bool = False
    request_id: Optional[str] = None
    error: ErrorDetail
