"""Sync finished jobs to Airtable: one row per job, a view for non-technical reviewers.

The JobStore is the source of truth; Airtable is only a view. A sync failure is logged and
never changes a job. Rows hold counts and rule IDs only, never document text or quotes.
"""

import logging
import os
import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any, Protocol

import requests
from pyairtable import Api

from app.models import Job, JobStatus, Verdict

logger = logging.getLogger(__name__)

KEY_FIELD = "Job ID"
# Airtable: after a 429, "wait 30 seconds before subsequent requests will succeed".
RETRY_DELAYS_S = (30.0, 60.0, 90.0)


class AirtableTable(Protocol):
    """The part of pyairtable's Table that sync_job uses."""

    def batch_upsert(self, records: Iterable[dict[str, Any]], key_fields: list[str]) -> Any: ...


def table_from_env() -> AirtableTable:
    # retry_strategy=None: sync_job owns retries. pyairtable's own retries (5, up to 1.6s)
    # would stack with ours and fall inside Airtable's 30-second penalty anyway.
    api = Api(os.environ["AIRTABLE_TOKEN"], retry_strategy=None, timeout=(5, 30))
    return api.table(os.environ["AIRTABLE_BASE_ID"], os.environ["AIRTABLE_TABLE"])


def job_fields(job: Job, checked_at: datetime) -> dict[str, Any]:
    fields: dict[str, Any] = {
        KEY_FIELD: job.job_id,
        "Ruleset": job.ruleset,
        "Status": job.status.value,
        "Checked at": checked_at.isoformat(timespec="seconds"),
    }
    if job.status is JobStatus.DONE and job.result is not None:
        verdicts = [r.verdict for r in job.result.results]
        fields |= {
            "PASS": verdicts.count(Verdict.PASS),
            "FAIL": verdicts.count(Verdict.FAIL),
            "FLAG": verdicts.count(Verdict.FLAG),
            "Flagged rules": ", ".join(
                r.rule_id for r in job.result.results if r.verdict is Verdict.FLAG
            ),
            "Model": job.result.model,
            "Latency ms": job.result.latency_ms,
        }
    return fields


def sync_job(
    job: Job,
    table: AirtableTable,
    *,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Upsert one row per job, keyed on Job ID. Returns True if synced. Never raises."""
    record = {"fields": job_fields(job, now())}
    for attempt in range(len(RETRY_DELAYS_S) + 1):
        try:
            table.batch_upsert([record], key_fields=[KEY_FIELD])
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status == 429 and attempt < len(RETRY_DELAYS_S):
                delay = RETRY_DELAYS_S[attempt]
                logger.warning("airtable 429 job_id=%s retry_in_s=%.0f", job.job_id, delay)
                sleep(delay)
                continue
            logger.error("airtable sync failed job_id=%s http_status=%s", job.job_id, status)
            return False
        except Exception as exc:
            logger.error("airtable sync failed job_id=%s error=%s", job.job_id, type(exc).__name__)
            return False
        logger.info("airtable synced job_id=%s status=%s", job.job_id, job.status.value)
        return True
    return False
