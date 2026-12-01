"""FastAPI app factory. Dependencies are passed in, so tests never touch the network."""

import logging

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.ai.base import AIProvider
from app.ai.claude import ClaudeProvider
from app.checker import run_check
from app.models import CheckResult
from app.rules import RulesetError, load_ruleset

# Short agreements only. Also caps what one request to the public URL can cost.
MAX_TEXT_CHARS = 50_000


class CheckRequest(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    ruleset: str


def create_app(provider: AIProvider) -> FastAPI:
    app = FastAPI(title="DocCheck")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/check")
    def check(request: CheckRequest) -> CheckResult:
        try:
            ruleset = load_ruleset(request.ruleset)
        except RulesetError:
            raise HTTPException(status_code=400, detail="Unknown ruleset.") from None
        return run_check(provider, ruleset, request.text)

    return app


def create_app_from_env() -> FastAPI:
    """Local entry point: uv run --env-file .env uvicorn app.api:create_app_from_env --factory"""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    return create_app(provider=ClaudeProvider.from_env())
