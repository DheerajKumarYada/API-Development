"""
FastAPI application entrypoint.

Run locally with:
    uvicorn app.main:app --reload --port 8000

Interactive docs available at /docs once running.
"""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.cache import TTLCache
from app.config import Settings, get_settings
from app.llm_client import LLMError, get_llm_client
from app.qualification_service import qualify_lead
from app.schemas import ErrorDetail, ErrorResponse, LeadQualifyRequest, LeadQualifyResponse

logger = logging.getLogger("lead_qualifier")


def _configure_logging(settings: Settings) -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


_app_state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    _configure_logging(settings)
    _app_state["settings"] = settings
    _app_state["cache"] = TTLCache(max_size=settings.cache_max_size, ttl_seconds=settings.cache_ttl_seconds)

    # Lazily create the LLM client. We don't want a missing API key to crash
    # app startup (the health endpoint should still respond), so failures
    # here are logged and re-attempted per-request via get_llm_client_dep.
    try:
        _app_state["llm_client"] = get_llm_client(settings)
    except LLMError as exc:
        logger.warning("LLM client could not be initialized at startup: %s", exc)
        _app_state["llm_client"] = None

    logger.info(
        "Lead Qualification API starting | provider=%s env=%s cache_enabled=%s",
        settings.llm_provider,
        settings.app_env,
        settings.cache_enabled,
    )
    yield
    logger.info("Lead Qualification API shutting down")


app = FastAPI(
    title="AI Lead Qualification API",
    description=(
        "Accepts raw lead-capture data and returns a structured AI-generated "
        "qualification assessment (score, priority, intent, next action, etc.)."
    ),
    version="1.0.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Middleware: request id + timing, attached to every response for traceability
# ---------------------------------------------------------------------------
@app.middleware("http")
async def add_request_id_and_timing(request: Request, call_next):
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    start = time.perf_counter()

    response = await call_next(request)

    duration_ms = int((time.perf_counter() - start) * 1000)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Response-Time-Ms"] = str(duration_ms)
    logger.info(
        "request_id=%s method=%s path=%s status=%s duration_ms=%s",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    return response


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------
def get_settings_dep() -> Settings:
    return _app_state["settings"]


def get_cache_dep() -> TTLCache:
    return _app_state["cache"]


def get_llm_client_dep():
    """Returns the shared LLM client, (re)initializing it if startup failed
    (e.g. the API key was set after the process started, in dev)."""
    client = _app_state.get("llm_client")
    if client is None:
        settings = get_settings_dep()
        client = get_llm_client(settings)  # raises LLMError if still unconfigured
        _app_state["llm_client"] = client
    return client


async def verify_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """Optional shared-secret auth. If API_KEY env var isn't set, auth is
    disabled entirely (useful for local dev / grading)."""
    settings = get_settings_dep()
    if settings.api_key is None:
        return
    if x_api_key != settings.api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing API key")


# ---------------------------------------------------------------------------
# Error handlers - consistent JSON error envelope for every failure mode
# ---------------------------------------------------------------------------
@app.exception_handler(RequestValidationError)
async def request_validation_handler(request: Request, exc: RequestValidationError):
    """Handles invalid incoming request bodies (e.g. bad email, missing field)."""
    request_id = getattr(request.state, "request_id", None)
    logger.warning("request_id=%s request_validation_error=%s", request_id, exc.errors())
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=ErrorResponse(
            request_id=request_id,
            error=ErrorDetail(code="VALIDATION_ERROR", message="Request payload failed validation."),
        ).model_dump(),
    )


@app.exception_handler(ValidationError)
async def pydantic_validation_handler(request: Request, exc: ValidationError):
    """Handles pydantic ValidationErrors raised anywhere else in our own code
    (distinct from RequestValidationError, which FastAPI raises for the
    request body itself)."""
    request_id = getattr(request.state, "request_id", None)
    logger.warning("request_id=%s validation_error=%s", request_id, exc.errors())
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=ErrorResponse(
            request_id=request_id,
            error=ErrorDetail(code="VALIDATION_ERROR", message="Request payload failed validation."),
        ).model_dump(),
    )


@app.exception_handler(LLMError)
async def llm_error_handler(request: Request, exc: LLMError):
    request_id = getattr(request.state, "request_id", None)
    logger.error("request_id=%s llm_error=%s", request_id, exc)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content=ErrorResponse(
            request_id=request_id,
            error=ErrorDetail(
                code="LLM_UNAVAILABLE",
                message="The AI provider is not configured or is currently unavailable.",
            ),
        ).model_dump(),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", None)
    logger.exception("request_id=%s unhandled_error", request_id)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=ErrorResponse(
            request_id=request_id,
            error=ErrorDetail(code="INTERNAL_ERROR", message="An unexpected error occurred."),
        ).model_dump(),
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.get("/", tags=["meta"])
async def root():
    return {
        "service": "AI Lead Qualification API",
        "status": "ok",
        "docs": "/docs",
    }


@app.get("/health", tags=["meta"])
async def health(settings: Settings = Depends(get_settings_dep), cache: TTLCache = Depends(get_cache_dep)):
    return {
        "status": "ok",
        "llm_provider": settings.llm_provider,
        "llm_configured": _app_state.get("llm_client") is not None,
        "cache": cache.stats(),
    }


@app.post(
    "/api/v1/lead/qualify",
    response_model=LeadQualifyResponse,
    tags=["lead"],
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(verify_api_key)],
)
async def qualify_lead_endpoint(
    lead: LeadQualifyRequest,
    request: Request,
    settings: Settings = Depends(get_settings_dep),
    cache: TTLCache = Depends(get_cache_dep),
    llm_client=Depends(get_llm_client_dep),
):
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    logger.info(
        "request_id=%s qualifying lead company=%s email=%s source=%s",
        request_id,
        lead.company,
        lead.email,
        lead.source,
    )

    outcome = qualify_lead(lead=lead, client=llm_client, settings=settings, cache=cache)

    logger.info(
        "request_id=%s qualification complete score=%s priority=%s provider=%s cached=%s cost_usd=%s",
        request_id,
        outcome.qualification.lead_score,
        outcome.qualification.priority,
        outcome.usage.llm_provider,
        outcome.usage.cached,
        outcome.usage.estimated_cost_usd,
    )

    return LeadQualifyResponse(request_id=request_id, qualification=outcome.qualification, usage=outcome.usage)
