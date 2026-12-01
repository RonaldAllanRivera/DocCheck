"""One failing-input and one good-input test per gate (PLAN.md section 5)."""

import pytest

from app.gates import apply_gates, flag_all
from app.models import RawAnswer, Verdict
from app.rules import Rule

DOCUMENT = (
    "RESIDENTIAL LEASE AGREEMENT\n"
    "The monthly rent is $1,200, due on the first day\n"
    "of each   month.\n"
    "The term starts on 1 March 2026.\n"
)
RENT_QUOTE = "The monthly rent is $1,200"

RENT_RULE = Rule(
    id="rent_amount_stated",
    question="Does the agreement state a monthly rent amount?",
    check="ai",
)
DEPOSIT_RULE = Rule(
    id="security_deposit_stated",
    question="Does the agreement state a security deposit amount?",
    check="ai",
)
SIGNATURE_RULE = Rule(
    id="tenant_signature",
    question="Is the agreement signed by the tenant?",
    check="human",
)


def answer(
    verdict: str = "PASS",
    quote: str | None = RENT_QUOTE,
    rule_id: str = RENT_RULE.id,
) -> RawAnswer:
    return RawAnswer(rule_id=rule_id, verdict=verdict, quote=quote, reason="Model reason.")


def verdict_for(rule: Rule, ai_answer: RawAnswer) -> Verdict:
    [result] = apply_gates([rule], [ai_answer], DOCUMENT)
    return result.verdict


# Gate 1: check: human -> FLAG


def test_g1_human_rule_is_flag_even_when_ai_says_pass() -> None:
    ai_answer = answer(rule_id=SIGNATURE_RULE.id)

    assert verdict_for(SIGNATURE_RULE, ai_answer) is Verdict.FLAG


def test_g1_ai_rule_with_the_same_answer_passes() -> None:
    assert verdict_for(RENT_RULE, answer()) is Verdict.PASS


# Gate 2: verdict normalization


@pytest.mark.parametrize("raw", ["YES", "passed", "PASS FAIL", "", "   "])
def test_g2_unrecognized_verdict_becomes_flag(raw: str) -> None:
    assert verdict_for(RENT_RULE, answer(verdict=raw)) is Verdict.FLAG


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (" pass ", Verdict.PASS),
        ("Pass", Verdict.PASS),
        ("fail\n", Verdict.FAIL),
        ("FAIL", Verdict.FAIL),
        (" flag", Verdict.FLAG),
    ],
)
def test_g2_verdict_is_trimmed_and_case_insensitive(raw: str, expected: Verdict) -> None:
    assert verdict_for(RENT_RULE, answer(verdict=raw)) is expected


# Gate 3: PASS or FAIL needs a non-empty quote


@pytest.mark.parametrize("verdict", ["PASS", "FAIL"])
@pytest.mark.parametrize("quote", [None, "", "   \n"])
def test_g3_pass_or_fail_without_a_quote_becomes_flag(verdict: str, quote: str | None) -> None:
    assert verdict_for(RENT_RULE, answer(verdict=verdict, quote=quote)) is Verdict.FLAG


def test_g3_fail_with_a_quote_stays_fail() -> None:
    assert verdict_for(RENT_RULE, answer(verdict="FAIL")) is Verdict.FAIL


# Gate 4: quote must exist in the document (whitespace-normalized)


def test_g4_invented_quote_becomes_flag_and_is_not_returned() -> None:
    [result] = apply_gates([RENT_RULE], [answer(quote="The monthly rent is $950")], DOCUMENT)

    assert result.verdict is Verdict.FLAG
    assert result.quote is None


@pytest.mark.parametrize(
    "quote",
    [
        "due on the first day of each month.",
        "due on the\r\nfirst   day",
    ],
)
def test_g4_quote_matches_across_line_breaks_and_extra_spaces(quote: str) -> None:
    [result] = apply_gates([RENT_RULE], [answer(quote=quote)], DOCUMENT)

    assert result.verdict is Verdict.PASS
    assert result.quote == quote


# Gate 5: rule missing from the AI response -> FLAG


def test_g5_rule_missing_from_ai_answers_becomes_flag() -> None:
    [result] = apply_gates([RENT_RULE], [answer(rule_id="some_other_rule")], DOCUMENT)

    assert result.rule_id == RENT_RULE.id
    assert result.verdict is Verdict.FLAG


def test_g5_results_follow_the_ruleset_and_ignore_extra_answers() -> None:
    answers = [
        answer(rule_id="invented_rule"),
        answer(rule_id=DEPOSIT_RULE.id, verdict="FAIL", quote="The term starts on 1 March 2026."),
        answer(),
    ]

    results = apply_gates([RENT_RULE, DEPOSIT_RULE], answers, DOCUMENT)

    assert [(r.rule_id, r.verdict) for r in results] == [
        (RENT_RULE.id, Verdict.PASS),
        (DEPOSIT_RULE.id, Verdict.FAIL),
    ]


# Gate 6: AI error / timeout / invalid JSON -> every rule FLAG.
# The good-path counterpart (a valid AI answer is not flagged) is the
# checker test in Phase 2, where the provider call actually happens.


def test_g6_ai_failure_flags_every_rule() -> None:
    results = flag_all([RENT_RULE, SIGNATURE_RULE], reason="AI call failed.")

    assert [(r.rule_id, r.verdict, r.reason) for r in results] == [
        (RENT_RULE.id, Verdict.FLAG, "AI call failed."),
        (SIGNATURE_RULE.id, Verdict.FLAG, "AI call failed."),
    ]


# Duplicate answers for one rule -> FLAG (decided 2026-12-01, instead of last-answer-wins).
# The single-answer good path is test_g1_ai_rule_with_the_same_answer_passes.


def test_duplicate_answers_for_one_rule_become_flag() -> None:
    answers = [answer(verdict="PASS"), answer(verdict="FAIL")]

    [result] = apply_gates([RENT_RULE], answers, DOCUMENT)

    assert result.verdict is Verdict.FLAG
