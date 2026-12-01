"""ClaudeProvider against the real anthropic SDK, with HTTP faked at the transport layer.

httpx2.MockTransport answers in-process, so no socket is ever opened.
"""

import json
from collections.abc import Callable

import httpx2
import pytest
from anthropic import DefaultHttpxClient

from app.ai.claude import ClaudeProvider
from app.checker import run_check
from app.models import CheckResult, Verdict
from app.rules import Rule, Ruleset

MODEL = "claude-test-model"
DOCUMENT = "RESIDENTIAL LEASE AGREEMENT\nThe monthly rent is $1,200.\n"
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
ALL_FLAG = {"rent_amount_stated": Verdict.FLAG, "tenant_signature": Verdict.FLAG}

Handler = Callable[[httpx2.Request], httpx2.Response]


def message_body(
    content: list[dict[str, str]], stop_reason: str = "end_turn"
) -> dict[str, object]:
    """A complete Messages API response body, shaped like the real API's."""
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": MODEL,
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "stop_details": (
            {"type": "refusal", "category": None, "explanation": "Declined."}
            if stop_reason == "refusal"
            else None
        ),
        "usage": {"input_tokens": 120, "output_tokens": 40},
    }


def make_provider(handler: Handler) -> tuple[ClaudeProvider, list[httpx2.Request]]:
    requests: list[httpx2.Request] = []

    def record(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return handler(request)

    provider = ClaudeProvider(
        model=MODEL,
        timeout_s=5.0,
        api_key="test-key",
        http_client=DefaultHttpxClient(transport=httpx2.MockTransport(record)),
    )
    return provider, requests


def verdicts(result: CheckResult) -> dict[str, Verdict]:
    return {r.rule_id: r.verdict for r in result.results}


def test_sends_one_structured_request_and_parses_the_answers() -> None:
    answers = {
        "answers": [
            {
                "rule_id": "rent_amount_stated",
                "verdict": "PASS",
                "quote": "The monthly rent is $1,200.",
                "reason": "Rent is stated.",
            }
        ]
    }
    provider, requests = make_provider(
        lambda _: httpx2.Response(
            200, json=message_body([{"type": "text", "text": json.dumps(answers)}])
        )
    )

    result = run_check(provider, RULESET, DOCUMENT)

    assert verdicts(result) == {
        "rent_amount_stated": Verdict.PASS,
        "tenant_signature": Verdict.FLAG,
    }
    assert result.model == MODEL
    [request] = requests
    body = json.loads(request.content)
    assert body["model"] == MODEL
    assert body["output_config"]["format"]["type"] == "json_schema"
    sent_messages = json.dumps(body["messages"])
    assert "rent_amount_stated" in sent_messages
    assert "tenant_signature" in sent_messages
    assert "The monthly rent is $1,200." in sent_messages


def _server_error(_: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(
        500, json={"type": "error", "error": {"type": "api_error", "message": "Internal error"}}
    )


def _timeout(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadTimeout("timed out", request=request)


@pytest.mark.parametrize("handler", [_server_error, _timeout], ids=["http_500", "timeout"])
def test_api_error_or_timeout_flags_every_rule_without_retrying(handler: Handler) -> None:
    provider, requests = make_provider(handler)

    result = run_check(provider, RULESET, DOCUMENT)

    assert verdicts(result) == ALL_FLAG
    assert len(requests) == 1


@pytest.mark.parametrize(
    ("stop_reason", "content"),
    [
        ("refusal", []),
        ("max_tokens", [{"type": "text", "text": '{"answers": [{"rule_id": "rent_'}]),
    ],
    ids=["refusal", "max_tokens"],
)
def test_early_stop_flags_every_rule(stop_reason: str, content: list[dict[str, str]]) -> None:
    provider, _ = make_provider(
        lambda _: httpx2.Response(200, json=message_body(content, stop_reason=stop_reason))
    )

    result = run_check(provider, RULESET, DOCUMENT)

    assert verdicts(result) == ALL_FLAG


def test_missing_model_env_var_fails_at_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)

    with pytest.raises(RuntimeError, match="ANTHROPIC_MODEL"):
        ClaudeProvider.from_env()
