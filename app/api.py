"""FastAPI app factory. Dependencies are passed in, so tests never touch the network."""

import logging
import uuid

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.ai.base import AIProvider
from app.ai.claude import ClaudeProvider
from app.checker import run_check
from app.dispatch import Dispatcher, InlineDispatcher
from app.jobs import InMemoryJobStore, JobStore
from app.models import CheckResult, Job
from app.rules import Ruleset, RulesetError, load_ruleset

logger = logging.getLogger(__name__)

# Short agreements only. Also caps what one request to the public URL can cost.
MAX_TEXT_CHARS = 50_000


class CheckRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    ruleset: str


class JobCreated(BaseModel):
    job_id: str


def create_app(job_store: JobStore, dispatcher: Dispatcher, provider: AIProvider) -> FastAPI:
    app = FastAPI(title="DocCheck")

    def ruleset_or_400(name: str) -> Ruleset:
        try:
            return load_ruleset(name)
        except RulesetError:
            raise HTTPException(status_code=400, detail="Unknown ruleset.") from None

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/check")
    def check(request: CheckRequest) -> CheckResult:
        return run_check(provider, ruleset_or_400(request.ruleset), request.text)

    @app.post("/jobs", status_code=202)
    def start_job(request: CheckRequest) -> JobCreated:
        ruleset_or_400(request.ruleset)  # reject before anything is stored or dispatched
        job_id = uuid.uuid4().hex
        job_store.create(job_id, request.ruleset)
        logger.info("job queued job_id=%s ruleset=%s", job_id, request.ruleset)
        dispatcher.start(job_id, request.text, request.ruleset)
        return JobCreated(job_id=job_id)

    @app.get("/jobs/{job_id}")
    def get_job(job_id: str) -> Job:
        job = job_store.get(job_id)  # the store is the only source of truth
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        return job

    return app


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


def create_app_from_env() -> FastAPI:
    """Local entry point: uv run --env-file .env uvicorn app.api:create_app_from_env --factory

    Jobs run inline and live in memory here; the Modal app wires the shared versions.
    """
    configure_logging()
    store, provider = InMemoryJobStore(), ClaudeProvider.from_env()
    return create_app(
        job_store=store, dispatcher=InlineDispatcher(store, provider), provider=provider
    )
