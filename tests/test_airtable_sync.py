import json
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

import pytest
import requests

from app.ai.fake import FakeProvider
from app.airtable_sync import job_fields, sync_job
from app.jobs import InMemoryJobStore, run_job
from app.models import CheckResult, Job, JobStatus, RawAnswer, RuleResult, Verdict
from app.rules import Rule

CHECKED_AT = datetime(2026, 12, 1, 18, 30, 0, tzinfo=UTC)
LEASE = "RESIDENTIAL LEASE AGREEMENT\nThe monthly rent is $1,200.\n"
AI_PASS = json.dumps(
    {
        "answers": [
            {
                "rule_id": "rent_amount_stated",
                "verdict": "PASS",
                "quote": "The monthly rent is $1,200.",
                "reason": "Rent is stated.",
            }
        ]
    }
)


class FakeAirtableTable:
    """Mirrors pyairtable Table.batch_upsert: match on key_fields, update or create.

    Scripted failures are raised, in order, by the first calls.
    """

    def __init__(self, failures: Sequence[Exception] = ()) -> None:
        self.rows: list[dict[str, Any]] = []
        self.calls = 0
        self._failures = list(failures)

    def batch_upsert(
        self, records: Iterable[dict[str, Any]], key_fields: list[str]
    ) -> dict[str, Any]:
        self.calls += 1
        if self._failures:
            raise self._failures.pop(0)
        created, updated = [], []
        for record in records:
            fields = record["fields"]
            match = next(
                (row for row in self.rows if all(row.get(k) == fields[k] for k in key_fields)),
                None,
            )
            if match is None:
                self.rows.append(dict(fields))
                created.append(fields)
            else:
                match.update(fields)
                updated.append(fields)
        return {"createdRecords": created, "updatedRecords": updated, "records": []}


def http_error(status: int) -> requests.HTTPError:
    """The exception pyairtable raises: requests' HTTPError carrying the response."""
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(f"{status} Error", response=response)


def done_job(job_id: str = "job-1") -> Job:
    return Job(
        job_id=job_id,
        ruleset="lease_basic",
        status=JobStatus.DONE,
        result=CheckResult(
            results=[
                RuleResult(rule_id="rent_amount_stated", verdict=Verdict.PASS, quote="$1,200"),
                RuleResult(rule_id="term_dates_stated", verdict=Verdict.FAIL, quote="1 March"),
                RuleResult(rule_id="security_deposit_stated", verdict=Verdict.FLAG),
                RuleResult(rule_id="tenant_signature", verdict=Verdict.FLAG),
            ],
            model="claude-test-model",
            latency_ms=1234,
        ),
    )


def sync(job: Job, table: FakeAirtableTable, sleeps: list[float] | None = None) -> bool:
    record_sleep: Callable[[float], None] = (sleeps if sleeps is not None else []).append
    return sync_job(job, table, now=lambda: CHECKED_AT, sleep=record_sleep)


# Row mapping


def test_done_job_maps_to_the_checks_table_fields() -> None:
    assert job_fields(done_job(), CHECKED_AT) == {
        "Job ID": "job-1",
        "Ruleset": "lease_basic",
        "Status": "done",
        "PASS": 1,
        "FAIL": 1,
        "FLAG": 2,
        "Flagged rules": "security_deposit_stated, tenant_signature",
        "Model": "claude-test-model",
        "Latency ms": 1234,
        "Checked at": "2026-12-01T18:30:00+00:00",
    }


def test_failed_job_maps_to_id_ruleset_status_and_time_only() -> None:
    job = Job(
        job_id="job-2", ruleset="lease_basic", status=JobStatus.FAILED, error="The check failed."
    )

    assert job_fields(job, CHECKED_AT) == {
        "Job ID": "job-2",
        "Ruleset": "lease_basic",
        "Status": "failed",
        "Checked at": "2026-12-01T18:30:00+00:00",
    }


# sync_job


def test_syncing_the_same_job_twice_gives_one_row() -> None:
    table = FakeAirtableTable()

    assert sync(done_job("job-a"), table)
    assert sync(done_job("job-a"), table)
    assert sync(done_job("job-b"), table)

    assert sorted(row["Job ID"] for row in table.rows) == ["job-a", "job-b"]


def test_429_then_success_ends_with_one_row() -> None:
    table = FakeAirtableTable(failures=[http_error(429)])
    sleeps: list[float] = []

    assert sync(done_job(), table, sleeps)

    assert [row["Job ID"] for row in table.rows] == ["job-1"]
    assert table.calls == 2
    assert len(sleeps) == 1


def test_repeated_429_gives_up_after_3_retries_waiting_at_least_30s_each() -> None:
    table = FakeAirtableTable(failures=[http_error(429)] * 5)
    sleeps: list[float] = []

    assert not sync(done_job(), table, sleeps)

    assert table.rows == []
    assert table.calls == 4
    assert len(sleeps) == 3
    assert all(delay >= 30 for delay in sleeps)  # Airtable: wait 30 seconds after a 429
    assert sleeps == sorted(sleeps)


@pytest.mark.parametrize(
    "error", [http_error(422), requests.ConnectionError("down")], ids=["http_422", "connection"]
)
def test_other_errors_are_not_retried(error: Exception) -> None:
    table = FakeAirtableTable(failures=[error])
    sleeps: list[float] = []

    assert not sync(done_job(), table, sleeps)

    assert table.calls == 1
    assert sleeps == []


# run_job integration


class ExplodingProvider:
    model = "exploding-model"

    def check(self, document_text: str, rules: Sequence[Rule]) -> list[RawAnswer]:
        raise RuntimeError("unexpected bug")


@pytest.mark.parametrize(
    ("provider", "expected_status"),
    [(FakeProvider(AI_PASS), "done"), (ExplodingProvider(), "failed")],
    ids=["done", "failed"],
)
def test_finished_job_is_synced_with_its_final_status(
    provider: FakeProvider | ExplodingProvider, expected_status: str
) -> None:
    store, table = InMemoryJobStore(), FakeAirtableTable()
    store.create("job-1", "lease_basic")

    run_job(store, provider, "job-1", LEASE, "lease_basic", sync=lambda job: sync(job, table))

    assert [(row["Job ID"], row["Status"]) for row in table.rows] == [("job-1", expected_status)]


def _crashing_sync(job: Job) -> None:
    raise RuntimeError("sync bug")


@pytest.mark.parametrize(
    "make_sync",
    [
        lambda: lambda job: sync(job, FakeAirtableTable(failures=[http_error(500)])),
        lambda: _crashing_sync,
    ],
    ids=["airtable_500", "sync_crashes"],
)
def test_airtable_error_leaves_the_job_done(make_sync: Callable[[], Callable[[Job], Any]]) -> None:
    store = InMemoryJobStore()
    store.create("job-1", "lease_basic")

    run_job(store, FakeProvider(AI_PASS), "job-1", LEASE, "lease_basic", sync=make_sync())

    job = store.get("job-1")
    assert job is not None
    assert job.status is JobStatus.DONE
    assert job.result is not None
