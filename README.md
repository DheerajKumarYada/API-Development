# AI Lead Qualification API

A REST API that takes raw lead-capture data (name, company, message, etc.) and returns a
structured, AI-generated qualification assessment — score, priority, buying intent, pain
points, and a recommended next action a sales rep can act on immediately.

Built with **FastAPI** and pluggable across **OpenAI**, **Anthropic**, and **Gemini**.

---

## Table of contents

- [Quick start](#quick-start)
- [Architecture](#architecture)
- [API reference](#api-reference)
- [Design decisions](#design-decisions)
- [Prompt engineering](#prompt-engineering)
- [Caching & cost tracking](#caching--cost-tracking)
- [Error handling](#error-handling)
- [Testing](#testing)
- [Docker](#docker)
- [Project structure](#project-structure)
- [Known limitations](#known-limitations)

---

## Quick start

### 1. Local (Python)

```bash
git clone <this-repo>
cd lead-qualifier
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# edit .env: set LLM_PROVIDER and the matching API key

uvicorn app.main:app --reload --port 8000
```

Visit `http://localhost:8000/docs` for interactive Swagger docs, or `http://localhost:8000/health`
for a quick sanity check.

### 2. Docker

```bash
cp .env.example .env
# edit .env with your API key
docker compose up --build
```

The API will be available at `http://localhost:8000`.

### 3. Try it

```bash
curl -X POST http://localhost:8000/api/v1/lead/qualify \
  -H "Content-Type: application/json" \
  -d @examples/sample_requests.md   # or see examples/sample_requests.md for a ready payload
```

See [`examples/sample_requests.md`](examples/sample_requests.md) for full request/response pairs
and [`examples/postman_collection.json`](examples/postman_collection.json) for a Postman collection.

---

## Architecture

```
Client
  │
  ▼
FastAPI app (app/main.py)
  │  - request-id + timing middleware
  │  - pydantic request validation
  │  - optional X-API-Key auth
  ▼
qualification_service.qualify_lead()
  │
  ├─► cache lookup (app/cache.py)  ──► cache hit? return immediately
  │
  ├─► LLM call (app/llm_client.py)
  │     - provider-specific client (OpenAI / Anthropic / Gemini)
  │     - JSON-mode / structured prompting
  │     - retried on transport error or unparsable JSON
  │
  ├─► parse + validate JSON against LeadQualification schema
  │     - on failure → deterministic heuristic fallback (app/heuristics.py)
  │
  └─► cache result, attach usage/cost metadata, return
```

Key idea: **the API never hard-fails just because the LLM had a bad day.** If the provider
times out, errors, or returns malformed/out-of-range JSON, the request still returns `200 OK`
with a rule-based qualification and `usage.llm_provider == "heuristic_fallback"`, so downstream
systems (CRMs, dashboards) don't break.

---

## API reference

### `POST /api/v1/lead/qualify`

**Request body**

| Field         | Type   | Required | Notes                                                             |
|---------------|--------|----------|--------------------------------------------------------------------|
| `name`        | string | yes      | 1-120 chars                                                        |
| `email`       | string | yes      | must be a valid email                                              |
| `phone`       | string | no       | must contain ≥7 digits if provided                                 |
| `company`     | string | yes      | 1-200 chars                                                        |
| `designation` | string | no       | job title                                                          |
| `industry`    | string | no       |                                                                     |
| `employees`   | int    | no       | 0-10,000,000                                                       |
| `country`     | string | no       |                                                                     |
| `source`      | enum   | no       | `website`, `referral`, `linkedin`, `cold_outreach`, `event`, `advertisement`, `organic_search`, `other` (default) |
| `message`     | string | no       | free-text inquiry, up to 4000 chars                                 |

**Response body** (`200 OK`)

| Field                              | Type    | Notes |
|-------------------------------------|---------|-------|
| `success`                           | bool    | |
| `request_id`                        | string  | UUID, also returned as `X-Request-ID` header |
| `qualification.lead_score`          | int     | 0-100 |
| `qualification.priority`            | enum    | `HOT` / `WARM` / `COLD` |
| `qualification.buying_intent`       | enum    | `high` / `medium` / `low` |
| `qualification.intent`              | string  | one-line summary of what the lead wants |
| `qualification.company_size`        | enum    | `enterprise` / `mid_market` / `small_business` / `startup` / `unknown` |
| `qualification.estimated_deal_size` | string  | rough band, e.g. `"$10K-$25K/yr"` or `"Unknown"` |
| `qualification.pain_points`         | array   | up to 8 short strings |
| `qualification.recommended_next_action` | string | one concrete action for a sales rep |
| `qualification.sales_summary`       | string  | 2-4 sentence rep-readable summary |
| `qualification.confidence_score`    | float   | 0.0-1.0 |
| `usage.*`                           | object  | token counts, estimated cost, provider/model, cache hit, latency |

**Error response** (`4xx` / `5xx`)

```json
{
  "success": false,
  "request_id": "...",
  "error": { "code": "VALIDATION_ERROR", "message": "Request payload failed validation." }
}
```

### `GET /health`

Returns service status, which LLM provider is configured, and cache stats. Useful for
container orchestration liveness/readiness checks.

### `GET /`

Basic service info / pointer to `/docs`.

---

## Design decisions

**Why FastAPI?** Native Pydantic integration means request validation, response schemas, and
OpenAPI docs all come from the same models — one source of truth instead of hand-written
validation logic duplicated in docs.

**Why validate the LLM's output with a Pydantic model too?** An LLM prompt can *ask* for JSON
in a certain shape, but nothing guarantees the model follows it exactly (wrong enum value,
score out of range, missing key). Running the parsed output back through
`LeadQualification.model_validate()` is what catches that before a bad response reaches the
caller — this is also *why* the fallback path exists, not just a nice-to-have.

**Why a rule-based fallback instead of just returning a 503?** A lead qualification API sits
in a lead-capture pipeline. If a form submission fails outright because the LLM had a hiccup,
that's a lost/delayed lead. Falling back to a conservative, explainable heuristic score keeps
the pipeline moving, and `usage.llm_provider` clearly flags to the caller that this particular
result wasn't AI-assisted so it can be queued for human review if desired.

**Why cache?** The same lead is often submitted more than once (form retries, webhook
redelivery, duplicate integrations). Caching by a hash of the lead payload *plus* the prompt
version and model name means: (a) identical requests don't cost tokens twice, and (b) a
prompt or model change automatically invalidates stale cache entries instead of serving an
answer generated under an old prompt.

**Why low temperature (0.1)?** The assignment specifically asks for deterministic-ish JSON.
Low temperature reduces (not eliminates) run-to-run variance in scoring for near-identical
leads, which matters for a scoring system reps will start to trust/distrust based on
consistency.

---

## Prompt engineering

Prompts live in [`app/prompts.py`](app/prompts.py) and are versioned via `PROMPT_VERSION`
(currently `v1.2.0`). Notable choices:

- **System prompt sets explicit ground rules**: don't invent facts not in the input, be
  conservative on vague messages, use the full 0-100 range instead of clustering around 50,
  and output *only* JSON.
- **Schema instructions are separated from persona/tone instructions** so the exact contract
  shown to the model can be logged/diffed independently of style tweaks.
- **A scoring anchor** (HOT/WARM/COLD score bands with example reasoning) is given so the
  model's notion of "hot" matches ours rather than an arbitrary internal scale.
- **JSON-mode is used where the provider supports it** (`response_format={"type":
  "json_object"}` for OpenAI, `response_mime_type: "application/json"` for Gemini) as a first
  line of defense, with a regex/markdown-fence-stripping extractor as a second line, and a
  retry-with-a-sharper-instruction as a third line before falling back to heuristics.
- Bumping `PROMPT_VERSION` automatically busts the cache (see above) so an eval run always
  reflects the current prompt.

Run the (small, hand-labeled) sanity eval against a running instance with:

```bash
python examples/run_eval.py --url http://localhost:8000
```

This is intentionally lightweight — it's meant to catch obviously wrong behavior (e.g. a
one-word spam message scored HOT), not to serve as a rigorous benchmark.

---

## Caching & cost tracking

- **Cache**: in-process TTL + LRU cache (`app/cache.py`), no external dependency required.
  Configurable via `CACHE_ENABLED`, `CACHE_TTL_SECONDS`, `CACHE_MAX_SIZE`. Swappable for Redis
  later without touching calling code — `TTLCache` is the only thing that would change.
- **Cost tracking**: every response includes `usage.estimated_cost_usd`, computed from
  provider token counts against a per-1K-token price table in `app/config.py`. Prices are
  approximate and configurable via env vars since provider pricing changes independently of
  this codebase.

---

## Error handling

| Scenario                                   | HTTP status | Behavior |
|---------------------------------------------|-------------|----------|
| Missing/invalid request field                | 422         | `VALIDATION_ERROR`, no LLM call made |
| LLM provider not configured (no API key)      | 503         | `LLM_UNAVAILABLE` |
| LLM transport error / timeout                 | 200         | Falls back to heuristic scoring |
| LLM returns unparsable / non-JSON text        | 200         | One retry with a sharper prompt, then heuristic fallback |
| LLM returns JSON that fails schema validation | 200         | Heuristic fallback |
| Unexpected server error                        | 500         | `INTERNAL_ERROR`, logged with full traceback server-side |

Every response — success or error — carries an `X-Request-ID` header and the same ID in the
JSON body, so a single request can be traced through logs end-to-end. All requests are logged
with method, path, status, and duration; qualification requests additionally log the outcome
(score, priority, provider used, cost, cache hit).

---

## Testing

```bash
pytest -v
```

34 tests covering:
- Request schema validation (`tests/test_schemas.py`) — bad emails, blank names, invalid
  enums, out-of-range scores, etc.
- The TTL/LRU cache in isolation (`tests/test_cache.py`) — expiry, eviction, key determinism.
- The heuristic fallback scorer (`tests/test_heuristics.py`) — score bounds, keyword
  sensitivity, company-size mapping.
- The full API (`tests/test_api.py`) — success path, validation errors, LLM transport
  failures, malformed LLM JSON, schema-invalid LLM JSON, and cache-hit behavior — all against
  a **fake LLM client** injected via FastAPI's dependency overrides, so the test suite runs
  with zero network calls and zero API costs.

---

## Docker

```bash
docker build -t lead-qualifier .
docker run -p 8000:8000 --env-file .env lead-qualifier
```

or simply `docker compose up --build`. The image runs as a non-root user and includes a
container-level `HEALTHCHECK` against `/health`.

---

## Project structure

```
lead-qualifier/
├── app/
│   ├── main.py                  # FastAPI app, routes, middleware, error handlers
│   ├── config.py                # env-driven settings (pydantic-settings)
│   ├── schemas.py                # request/response Pydantic models
│   ├── prompts.py                # versioned prompt templates
│   ├── llm_client.py             # OpenAI/Anthropic/Gemini provider abstraction
│   ├── qualification_service.py  # orchestration: cache → LLM → validate → fallback
│   ├── heuristics.py              # rule-based fallback scorer
│   └── cache.py                   # in-process TTL/LRU cache
├── tests/                         # pytest suite (34 tests, no network calls)
├── examples/
│   ├── sample_requests.md         # curl examples with real request/response pairs
│   ├── postman_collection.json    # importable Postman collection
│   ├── eval_dataset.json          # hand-labeled leads for prompt sanity-checking
│   └── run_eval.py                # eval runner script
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

---

## Known limitations

- The in-process cache is per-instance — running multiple replicas behind a load balancer
  means each replica has its own cache (fine for a demo/assignment; a shared Redis cache
  would be the production fix, and the interface is designed to make that a one-file swap).
- `estimated_cost_usd` uses a hardcoded price table that will drift as providers change
  pricing; treat it as directionally useful, not billing-accurate.
- The heuristic fallback is deliberately simple (keyword + title + headcount signals) — it's
  a safety net, not a replacement for the LLM's reasoning.
- No persistent request/response logging store is included (logs go to stdout) — wiring that
  to a datastore was out of scope for this assignment.
