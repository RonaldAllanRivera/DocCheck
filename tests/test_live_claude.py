"""Calls the real Claude API. Excluded from normal runs.

Run with: uv run --env-file .env pytest -m live
"""

import os

import pytest

from app.ai.claude import ClaudeProvider
from app.checker import run_check
from app.models import Verdict
from app.rules import load_ruleset

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not os.environ.get("ANTHROPIC_API_KEY"),
        reason="needs ANTHROPIC_API_KEY (run with --env-file .env)",
    ),
]

# Synthetic document: invented names and address.
COMPLETE_LEASE = """RESIDENTIAL LEASE AGREEMENT

This agreement is between Sample Properties LLC (Landlord) and Alex Tenant (Tenant)
for the apartment at 12 Example Street, Unit 3.

1. Term. The lease starts on 1 March 2026 and ends on 28 February 2027.
2. Rent. The monthly rent is $1,200, due on the first day of each month.
3. Security deposit. The Tenant pays a security deposit of $1,200 before moving in.

Signed: Alex Tenant (Tenant), 15 February 2026
Signed: Sam Owner, for Sample Properties LLC (Landlord), 15 February 2026
"""


def test_live_claude_check_of_a_complete_lease() -> None:
    result = run_check(ClaudeProvider.from_env(), load_ruleset("lease_basic"), COMPLETE_LEASE)

    assert {r.rule_id: r.verdict for r in result.results} == {
        "rent_amount_stated": Verdict.PASS,
        "term_dates_stated": Verdict.PASS,
        "security_deposit_stated": Verdict.PASS,
        "tenant_signature": Verdict.FLAG,
    }
