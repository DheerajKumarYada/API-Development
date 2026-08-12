# Sample Requests & Responses

Base URL (local): `http://localhost:8000`

## 1. Hot lead

**Request**

```bash
curl -X POST http://localhost:8000/api/v1/lead/qualify \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Priya Sharma",
    "email": "priya.sharma@brightwave-tech.com",
    "phone": "+91 98765 43210",
    "company": "Brightwave Technologies",
    "designation": "VP of Sales",
    "industry": "SaaS",
    "employees": 220,
    "country": "India",
    "source": "website",
    "message": "We are evaluating CRM automation tools for our 40-person sales team. Budget is approved for this quarter, looking to onboard within 30 days."
  }'
```

**Response** `200 OK`

```json
{
  "success": true,
  "request_id": "251ac8d2-2785-4451-8e9c-0d9a0fae9367",
  "qualification": {
    "lead_score": 88,
    "priority": "HOT",
    "buying_intent": "high",
    "intent": "Looking to purchase CRM automation software this quarter",
    "company_size": "mid_market",
    "estimated_deal_size": "$10K-$25K/yr",
    "pain_points": ["Manual sales tracking", "No centralized lead scoring"],
    "recommended_next_action": "Schedule a demo call within 48 hours",
    "sales_summary": "Priya is a VP of Sales at a 220-person SaaS company evaluating CRM automation with approved budget for this quarter and a 30-day onboarding target.",
    "confidence_score": 0.92
  },
  "usage": {
    "input_tokens": 310,
    "output_tokens": 145,
    "total_tokens": 455,
    "estimated_cost_usd": 0.000134,
    "llm_provider": "openai",
    "llm_model": "gpt-4o-mini",
    "cached": false,
    "latency_ms": 1120
  }
}
```

## 2. Cold / low-quality lead

**Request**

```bash
curl -X POST http://localhost:8000/api/v1/lead/qualify \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Alex K",
    "email": "alexk123@mail.com",
    "company": "N/A",
    "source": "advertisement",
    "message": "hi"
  }'
```

**Response** `200 OK`

```json
{
  "success": true,
  "request_id": "6b2a1e10-31a4-4a9a-9a0a-9d9b0e1c2f3a",
  "qualification": {
    "lead_score": 12,
    "priority": "COLD",
    "buying_intent": "low",
    "intent": "Unclear - message provides no context about needs or interest",
    "company_size": "unknown",
    "estimated_deal_size": "Unknown",
    "pain_points": [],
    "recommended_next_action": "Send an automated qualifying email before assigning to a rep",
    "sales_summary": "Alex submitted a one-word inquiry with no company or need information. There isn't enough signal here to qualify this as a real opportunity yet.",
    "confidence_score": 0.65
  },
  "usage": {
    "input_tokens": 210,
    "output_tokens": 98,
    "total_tokens": 308,
    "estimated_cost_usd": 0.0000901,
    "llm_provider": "openai",
    "llm_model": "gpt-4o-mini",
    "cached": false,
    "latency_ms": 890
  }
}
```

## 3. Validation error (invalid email)

**Request**

```bash
curl -X POST http://localhost:8000/api/v1/lead/qualify \
  -H "Content-Type: application/json" \
  -d '{"name": "Test", "email": "not-an-email", "company": "Acme"}'
```

**Response** `422 Unprocessable Entity`

```json
{
  "success": false,
  "request_id": "173661f9-9306-454e-a4a4-8ddf6bb15491",
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Request payload failed validation."
  }
}
```

## 4. LLM provider unavailable (automatic fallback)

If the configured LLM provider is down, times out, or returns output that fails schema
validation, the API does **not** return a 500. It transparently falls back to a
deterministic rule-based scorer so callers still get a usable response:

```json
{
  "success": true,
  "request_id": "...",
  "qualification": {
    "lead_score": 80,
    "priority": "HOT",
    "buying_intent": "high",
    "intent": "Automatically estimated from keyword signals (LLM was unavailable)",
    "company_size": "mid_market",
    "estimated_deal_size": "Unknown",
    "pain_points": ["Lead's message references: budget, this quarter"],
    "recommended_next_action": "Have a rep manually review this lead - automated qualification fell back to rule-based scoring.",
    "sales_summary": "...",
    "confidence_score": 0.3
  },
  "usage": {
    "input_tokens": 0,
    "output_tokens": 0,
    "total_tokens": 0,
    "estimated_cost_usd": 0.0,
    "llm_provider": "heuristic_fallback",
    "llm_model": "rule_based_v1",
    "cached": false,
    "latency_ms": 0
  }
}
```

Note `usage.llm_provider == "heuristic_fallback"` and the notably lower `confidence_score` -
this is how a caller can detect that a lead was scored without AI assistance and may want
manual review.

## 5. Health check

```bash
curl http://localhost:8000/health
```

```json
{
  "status": "ok",
  "llm_provider": "openai",
  "llm_configured": true,
  "cache": { "size": 4, "hits": 9, "misses": 5, "hit_rate": 0.6429 }
}
```
