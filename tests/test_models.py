import pytest
from pydantic import ValidationError

from app.models import CheckResult, Job, JobStatus, RuleResult, Verdict


def _check_result() -> CheckResult:
    return CheckResult(
        results=[
            RuleResult(
                rule_id="rent_amount_stated",
                verdict=Verdict.PASS,
                quote="The monthly rent is $1,200",
                reason="Rent is stated.",
            )
        ],
        model="test-model",
        latency_ms=5,
    )


def test_done_job_without_result_is_rejected() -> None:
    with pytest.raises(ValidationError, match="result"):
        Job(job_id="job-1", ruleset="lease_basic", status=JobStatus.DONE)


def test_done_job_with_result_is_accepted() -> None:
    job = Job(job_id="job-1", ruleset="lease_basic", status=JobStatus.DONE, result=_check_result())

    assert job.status is JobStatus.DONE
    assert job.result == _check_result()
