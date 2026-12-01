import copy
import json
import logging
from collections.abc import Sequence
from typing import Any

import pytest

from app.ai.fake import FakeProvider
from app.jobs import DictJobStore, InMemoryJobStore, run_job
from app.models import JobStatus, RawAnswer
from app.rules import Rule

# A canary string that appears only in the document. It must never reach logs or errors.
CANARY = "Jordan Canary-4417"
LEASE = f"RESIDENTIAL LEASE AGREEMENT\nThe monthly rent is $1,200, paid by {CANARY}.\n"
AI_PASS = json.dumps(
    {
        "answers": [
            {
                "rule_id": "rent_amount_stated",
                "verdict": "PASS",
                "quote": "The monthly rent is $1,200",
                "reason": "Rent is stated.",
            }
        ]
    }
)


class RecordingDict(dict[str, Any]):
    """Storage that keeps a copy of every write: each one is what another container could read."""

    def __init__(self) -> None:
        super().__init__()
        self.writes: list[dict[str, Any]] = []

    def __setitem__(self, key: str, value: Any) -> None:
        self.writes.append(copy.deepcopy(value))
        super().__setitem__(key, value)


class ExplodingProvider:
    model = "exploding-model"

    def check(self, document_text: str, rules: Sequence[Rule]) -> list[RawAnswer]:
        raise RuntimeError(f"unexpected bug near {CANARY}")


def test_job_is_written_queued_then_running_then_done_with_its_result() -> None:
    storage = RecordingDict()
    store = DictJobStore(storage)
    store.create("job-1", "lease_basic")

    run_job(store, FakeProvider(AI_PASS), "job-1", LEASE, "lease_basic")

    assert [write["status"] for write in storage.writes] == ["queued", "running", "done"]
    assert [write["result"] is not None for write in storage.writes] == [False, False, True]


def test_unexpected_error_ends_failed_not_stuck_running() -> None:
    store = InMemoryJobStore()
    store.create("job-1", "lease_basic")

    run_job(store, ExplodingProvider(), "job-1", LEASE, "lease_basic")

    job = store.get("job-1")
    assert job is not None
    assert job.status is JobStatus.FAILED
    assert job.result is None


def test_failure_error_and_logs_are_generic_and_never_hold_document_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    store = InMemoryJobStore()
    store.create("job-1", "lease_basic")

    run_job(store, ExplodingProvider(), "job-1", LEASE, "lease_basic")

    job = store.get("job-1")
    assert job is not None
    assert job.error
    assert "unexpected bug" not in job.error
    assert CANARY not in job.error
    assert "job-1" in caplog.text
    assert CANARY not in caplog.text
