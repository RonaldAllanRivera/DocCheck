import json
import logging

import pytest

from app.ai.fake import FakeProvider
from app.checker import run_check
from app.models import CheckResult, Verdict
from app.rules import Rule, Ruleset

# A canary string that appears only in the document. It must never reach the logs.
CANARY = "Jordan Canary-7731"
RENT_LINE = f"The monthly rent of $1,200 is paid by {CANARY}."
DOCUMENT = f"RESIDENTIAL LEASE AGREEMENT\n{RENT_LINE}\nSigned by both parties.\n"

RULESET = Ruleset(
    ruleset="test_lease",
    rules=[
        Rule(
            id="rent_amount_stated",
            question="Does the agreement state a monthly rent amount?",
            check="ai",
        ),
        Rule(
            id="tenant_signature",
            question="Is the agreement signed by the tenant?",
            check="human",
        ),
    ],
)


def ai_response(*answers: dict[str, str]) -> str:
    return json.dumps({"answers": list(answers)})


def rent_answer(quote: str, verdict: str = "PASS") -> dict[str, str]:
    return {
        "rule_id": "rent_amount_stated",
        "verdict": verdict,
        "quote": quote,
        "reason": "Rent is stated.",
    }


def verdicts(result: CheckResult) -> dict[str, Verdict]:
    return {r.rule_id: r.verdict for r in result.results}


def test_pass_with_a_real_quote_stays_pass() -> None:
    provider = FakeProvider(ai_response(rent_answer(RENT_LINE)), model="fake-model")

    result = run_check(provider, RULESET, DOCUMENT)

    assert verdicts(result)["rent_amount_stated"] is Verdict.PASS
    assert result.model == "fake-model"


def test_pass_with_an_invented_quote_becomes_flag() -> None:
    provider = FakeProvider(ai_response(rent_answer("The monthly rent is $950.")))

    result = run_check(provider, RULESET, DOCUMENT)

    assert verdicts(result)["rent_amount_stated"] is Verdict.FLAG


@pytest.mark.parametrize(
    "response_text",
    ["not json at all", '{"answers": [{"rule_id": "rent_amount_stated", "verdict": "PASS"'],
    ids=["not_json", "truncated_json"],
)
def test_invalid_json_flags_every_rule(response_text: str) -> None:
    result = run_check(FakeProvider(response_text), RULESET, DOCUMENT)

    assert verdicts(result) == {
        "rent_amount_stated": Verdict.FLAG,
        "tenant_signature": Verdict.FLAG,
    }


def test_human_rule_is_flag_even_when_the_ai_says_pass() -> None:
    signature_pass = {
        "rule_id": "tenant_signature",
        "verdict": "PASS",
        "quote": "Signed by both parties.",
        "reason": "It is signed.",
    }
    provider = FakeProvider(ai_response(rent_answer(RENT_LINE), signature_pass))

    result = run_check(provider, RULESET, DOCUMENT)

    assert verdicts(result)["tenant_signature"] is Verdict.FLAG


@pytest.mark.parametrize(
    "response_text",
    [
        ai_response(rent_answer(RENT_LINE)),
        '{"answers": [{"rule_id": "rent_amount_stated", "verdict": "PASS", "quote": "' + CANARY,
    ],
    ids=["verified_quote_holds_document_text", "broken_json_holds_document_text"],
)
def test_logs_rule_ids_and_verdicts_but_never_document_text(
    response_text: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    run_check(FakeProvider(response_text), RULESET, DOCUMENT)

    assert "rent_amount_stated" in caplog.text
    assert "tenant_signature=FLAG" in caplog.text
    assert CANARY not in caplog.text
