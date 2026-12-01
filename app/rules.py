"""Load and validate rulesets from rules/*.yaml."""

import re
from collections import Counter
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

RULES_DIR = Path(__file__).resolve().parent.parent / "rules"
_SAFE_NAME = re.compile(r"[a-z0-9_]+")


class RulesetError(ValueError):
    """The ruleset name is unknown or unsafe, or its file is invalid."""


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    question: str
    check: Literal["ai", "human"]


class Ruleset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ruleset: str
    rules: list[Rule]

    @field_validator("rules")
    @classmethod
    def _unique_ids(cls, rules: list[Rule]) -> list[Rule]:
        counts = Counter(rule.id for rule in rules)
        duplicates = sorted(rule_id for rule_id, count in counts.items() if count > 1)
        if duplicates:
            raise ValueError(f"duplicate rule id(s): {', '.join(duplicates)}")
        return rules


def load_ruleset(name: str, rules_dir: Path = RULES_DIR) -> Ruleset:
    # The name will come from API requests, so only plain names are allowed (no paths).
    if not _SAFE_NAME.fullmatch(name):
        raise RulesetError(f"invalid ruleset name: {name!r}")
    path = rules_dir / f"{name}.yaml"
    if not path.is_file():
        raise RulesetError(f"unknown ruleset: {name!r}")

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    try:
        return Ruleset.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        raise RulesetError(f"{path.name}: {problems}") from exc
