"""Dispatchers start a job's work: inline for tests and local runs, spawned on Modal in prod."""

from typing import Any, Protocol

import modal

from app.ai.base import AIProvider
from app.jobs import JobStore, run_job


class Dispatcher(Protocol):
    def start(self, job_id: str, text: str, ruleset: str) -> None: ...


class InlineDispatcher:
    """Runs the job right away in this process. For tests and local runs."""

    def __init__(self, store: JobStore, provider: AIProvider) -> None:
        self._store = store
        self._provider = provider

    def start(self, job_id: str, text: str, ruleset: str) -> None:
        run_job(self._store, self._provider, job_id, text, ruleset)


class ModalDispatcher:
    """Starts the Modal worker function in the background with .spawn() and returns at once."""

    def __init__(self, worker: modal.Function[..., Any, Any]) -> None:
        self._worker = worker

    def start(self, job_id: str, text: str, ruleset: str) -> None:
        self._worker.spawn(job_id, text, ruleset)
