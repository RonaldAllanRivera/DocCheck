"""Job state and the job worker.

Job state lives in shared storage, never in a container's memory: Modal may serve the
POST and the GET from different containers, and containers start and stop.
"""

import logging
from collections.abc import Callable
from typing import Any, Protocol

import modal

from app.ai.base import AIProvider
from app.checker import run_check
from app.models import CheckResult, Job, JobStatus
from app.rules import load_ruleset

logger = logging.getLogger(__name__)

JOB_FAILED_MESSAGE = "The check failed."


class JobStore(Protocol):
    def create(self, job_id: str, ruleset: str) -> None: ...
    def get(self, job_id: str) -> Job | None: ...
    def set_running(self, job_id: str) -> None: ...
    def set_done(self, job_id: str, result: CheckResult) -> None: ...
    def set_failed(self, job_id: str, error: str) -> None: ...


class _Storage(Protocol):
    """What DictJobStore needs from its storage; both dict and modal.Dict provide it."""

    def __getitem__(self, key: str) -> Any: ...
    def __setitem__(self, key: str, value: Any) -> None: ...


class DictJobStore:
    """A JobStore over dict-like storage. Every update writes the whole job in one write."""

    def __init__(self, storage: _Storage) -> None:
        self._storage = storage

    def create(self, job_id: str, ruleset: str) -> None:
        self._put(Job(job_id=job_id, ruleset=ruleset, status=JobStatus.QUEUED))

    def get(self, job_id: str) -> Job | None:
        try:
            data = self._storage[job_id]
        except KeyError:
            return None
        return Job.model_validate(data)

    def set_running(self, job_id: str) -> None:
        job = self._require(job_id)
        self._put(Job(job_id=job_id, ruleset=job.ruleset, status=JobStatus.RUNNING))

    def set_done(self, job_id: str, result: CheckResult) -> None:
        # Status and result in the same write: no reader ever sees "done" without a result.
        job = self._require(job_id)
        self._put(Job(job_id=job_id, ruleset=job.ruleset, status=JobStatus.DONE, result=result))

    def set_failed(self, job_id: str, error: str) -> None:
        job = self._require(job_id)
        self._put(Job(job_id=job_id, ruleset=job.ruleset, status=JobStatus.FAILED, error=error))

    def _require(self, job_id: str) -> Job:
        job = self.get(job_id)
        if job is None:
            raise KeyError(job_id)
        return job

    def _put(self, job: Job) -> None:
        # Plain JSON data, not pickled classes, so a redeploy can still read older jobs.
        self._storage[job.job_id] = job.model_dump(mode="json")


class InMemoryJobStore(DictJobStore):
    """For tests and local runs: state lives in this process only."""

    def __init__(self) -> None:
        super().__init__({})


class ModalDictJobStore(DictJobStore):
    """Shared by every container: a named modal.Dict (entries expire after 7 idle days)."""

    def __init__(self, name: str = "doccheck-jobs") -> None:
        super().__init__(modal.Dict.from_name(name, create_if_missing=True))


def run_job(
    store: JobStore,
    provider: AIProvider,
    job_id: str,
    text: str,
    ruleset_name: str,
    sync: Callable[[Job], object] | None = None,
) -> None:
    """The worker: running -> done, or failed on any exception. Never leaves a job running.

    Once the job is finished and saved, `sync` (the Airtable view) gets the stored job.
    """
    store.set_running(job_id)
    try:
        result = run_check(provider, load_ruleset(ruleset_name), text)
        store.set_done(job_id, result)
    except Exception as exc:
        # Exception type only: messages can quote the document. The client gets a generic error.
        logger.error("job failed job_id=%s error=%s", job_id, type(exc).__name__)
        store.set_failed(job_id, JOB_FAILED_MESSAGE)
    else:
        logger.info("job done job_id=%s", job_id)

    if sync is not None:
        _sync_quietly(store, job_id, sync)


def _sync_quietly(store: JobStore, job_id: str, sync: Callable[[Job], object]) -> None:
    # Airtable is only a view: whatever happens here, the stored job stays as it is.
    try:
        job = store.get(job_id)
        if job is not None:
            sync(job)
    except Exception as exc:
        logger.error("sync failed job_id=%s error=%s", job_id, type(exc).__name__)
