"""Shared data types."""

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, model_validator


class Verdict(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    FLAG = "FLAG"


class RawAnswer(BaseModel):
    """One rule answer exactly as the AI gave it, before any gate runs."""

    rule_id: str
    verdict: str
    quote: str | None = None
    reason: str = ""


class RuleResult(BaseModel):
    """The final verdict for one rule, after the gates."""

    rule_id: str
    verdict: Verdict
    quote: str | None = None
    reason: str = ""


class CheckResult(BaseModel):
    results: list[RuleResult]
    model: str
    latency_ms: int


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class Job(BaseModel):
    job_id: str
    ruleset: str
    status: JobStatus
    result: CheckResult | None = None
    error: str | None = None

    @model_validator(mode="after")
    def _done_needs_result(self) -> Self:
        if self.status is JobStatus.DONE and self.result is None:
            raise ValueError("a done job must have a result")
        return self
