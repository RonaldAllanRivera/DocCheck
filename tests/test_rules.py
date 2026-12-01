from pathlib import Path

import pytest

from app.rules import RulesetError, load_ruleset

VALID_ONE_RULE = """
ruleset: outside
rules:
  - id: rent_amount_stated
    question: "Does the agreement state a monthly rent amount?"
    check: ai
"""

DUPLICATE_IDS = """
ruleset: dup
rules:
  - id: rent_amount_stated
    question: "Does the agreement state a monthly rent amount?"
    check: ai
  - id: rent_amount_stated
    question: "Is the rent written down?"
    check: ai
"""

MISSING_CHECK = """
ruleset: missing_check
rules:
  - id: rent_amount_stated
    question: "Does the agreement state a monthly rent amount?"
    check: ai
  - id: term_dates_stated
    question: "Does the agreement state both a start date and an end date?"
"""

UNKNOWN_KEY = """
ruleset: unknown_key
rules:
  - id: rent_amount_stated
    question: "Does the agreement state a monthly rent amount?"
    check: ai
    colour: red
"""


def _rules_dir_with(tmp_path: Path, name: str, body: str) -> Path:
    (tmp_path / f"{name}.yaml").write_text(body, encoding="utf-8")
    return tmp_path


def test_lease_basic_loads_with_tenant_signature_as_human_check() -> None:
    ruleset = load_ruleset("lease_basic")

    assert ruleset.ruleset == "lease_basic"
    assert [(rule.id, rule.check) for rule in ruleset.rules] == [
        ("rent_amount_stated", "ai"),
        ("term_dates_stated", "ai"),
        ("security_deposit_stated", "ai"),
        ("tenant_signature", "human"),
    ]


def test_duplicate_rule_ids_raise_an_error_naming_the_id(tmp_path: Path) -> None:
    rules_dir = _rules_dir_with(tmp_path, "dup", DUPLICATE_IDS)

    with pytest.raises(RulesetError, match=r"duplicate rule id.*rent_amount_stated"):
        load_ruleset("dup", rules_dir=rules_dir)


def test_missing_check_raises_an_error_pointing_at_the_rule(tmp_path: Path) -> None:
    rules_dir = _rules_dir_with(tmp_path, "missing_check", MISSING_CHECK)

    with pytest.raises(RulesetError, match=r"rules\.1\.check"):
        load_ruleset("missing_check", rules_dir=rules_dir)


def test_unknown_key_raises_an_error_naming_the_key(tmp_path: Path) -> None:
    rules_dir = _rules_dir_with(tmp_path, "unknown_key", UNKNOWN_KEY)

    with pytest.raises(RulesetError, match=r"rules\.0\.colour"):
        load_ruleset("unknown_key", rules_dir=rules_dir)


def test_unknown_ruleset_name_raises_ruleset_error(tmp_path: Path) -> None:
    with pytest.raises(RulesetError):
        load_ruleset("does_not_exist", rules_dir=tmp_path)


def test_ruleset_name_cannot_escape_the_rules_dir(tmp_path: Path) -> None:
    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    (tmp_path / "outside.yaml").write_text(VALID_ONE_RULE, encoding="utf-8")

    with pytest.raises(RulesetError):
        load_ruleset("../outside", rules_dir=rules_dir)
