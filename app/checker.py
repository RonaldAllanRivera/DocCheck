"""Run one check: provider call + gates -> CheckResult.

Logs carry rule IDs, verdicts and timings only, never document text.
"""

import logging
import time

from app.ai.base import AIProvider, AIProviderError
from app.gates import apply_gates, flag_all
from app.models import CheckResult
from app.rules import Ruleset

logger = logging.getLogger(__name__)

AI_FAILED_REASON = "The AI check failed, so a person must review this rule."


def run_check(provider: AIProvider, ruleset: Ruleset, document_text: str) -> CheckResult:
    started = time.perf_counter()
    try:
        answers = provider.check(document_text, ruleset.rules)
    except AIProviderError as exc:
        # Gate 6: no retry; every rule goes to a person.
        logger.warning("AI call failed, flagging every rule: %s", exc)
        results = flag_all(ruleset.rules, AI_FAILED_REASON)
    else:
        results = apply_gates(ruleset.rules, answers, document_text)
    latency_ms = round((time.perf_counter() - started) * 1000)

    logger.info(
        "check ruleset=%s model=%s latency_ms=%d verdicts=%s",
        ruleset.ruleset,
        provider.model,
        latency_ms,
        " ".join(f"{result.rule_id}={result.verdict}" for result in results),
    )
    return CheckResult(results=results, model=provider.model, latency_ms=latency_ms)
