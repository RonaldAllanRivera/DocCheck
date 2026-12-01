"""Gates: pure functions that decide which AI verdicts code can stand behind.

The model suggests, code decides. A PASS or FAIL only stands if its quote really
exists in the document; anything unproven becomes FLAG. See PLAN.md section 5.
"""

from collections.abc import Sequence

from app.models import RawAnswer, RuleResult, Verdict
from app.rules import Rule


def apply_gates(
    rules: Sequence[Rule], answers: Sequence[RawAnswer], document: str
) -> list[RuleResult]:
    """Return one result per rule, in ruleset order. Answers for unknown rules are ignored."""
    by_rule_id = {answer.rule_id: answer for answer in answers}
    return [_judge(rule, by_rule_id.get(rule.id), document) for rule in rules]


def flag_all(rules: Sequence[Rule], reason: str) -> list[RuleResult]:
    """Gate 6: when the AI call fails (error, timeout, invalid JSON), every rule is FLAG."""
    return [_flag(rule, reason) for rule in rules]


def _judge(rule: Rule, answer: RawAnswer | None, document: str) -> RuleResult:
    # Gate 1: some rules always need a person.
    if rule.check == "human":
        return _flag(rule, "Needs a person to check.")

    # Gate 5: the AI skipped this rule.
    if answer is None:
        return _flag(rule, "The AI did not answer this rule.")

    # Gate 2: only PASS, FAIL or FLAG (trimmed, any case) are understood.
    verdict = _normalize_verdict(answer.verdict)
    if verdict is None:
        return _flag(rule, "The AI gave an unrecognized verdict.")
    if verdict is Verdict.FLAG:
        return _flag(rule, answer.reason)

    # Gate 3: PASS or FAIL needs a quote as proof.
    # This must run before gate 4, because "" is "in" every string.
    quote = answer.quote or ""
    if not quote.strip():
        return _flag(rule, f"The AI said {verdict} without a quote.")

    # Gate 4: the quote must really be in the document.
    if _normalize_whitespace(quote) not in _normalize_whitespace(document):
        return _flag(rule, f"The AI said {verdict} but its quote is not in the document.")

    return RuleResult(rule_id=rule.id, verdict=verdict, quote=quote, reason=answer.reason)


def _flag(rule: Rule, reason: str) -> RuleResult:
    # FLAG results never carry a quote, so every returned quote has been verified.
    return RuleResult(rule_id=rule.id, verdict=Verdict.FLAG, reason=reason)


def _normalize_verdict(raw: str) -> Verdict | None:
    try:
        return Verdict(raw.strip().upper())
    except ValueError:
        return None


def _normalize_whitespace(text: str) -> str:
    return " ".join(text.split())
