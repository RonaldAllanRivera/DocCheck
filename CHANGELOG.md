# Changelog

## Phase 1: Scaffold, models, rules, gates (2026-12-01)

### Added
- `uv` project on Python 3.12 with ruff, mypy (strict) and pytest.
- `GET /health` returns `{"status": "ok"}` (`app/api.py`, `create_app()`).
- Pydantic models in `app/models.py`: `Verdict`, `RawAnswer`, `RuleResult`, `CheckResult`, `JobStatus`, `Job`. A `done` job cannot exist without a result.
- Rules loader in `app/rules.py` with clear errors for duplicate rule IDs, unknown keys, a missing or invalid `check`, and unknown or path-like ruleset names.
- `rules/lease_basic.yaml` (4 rules; `tenant_signature` is a human check).
- Gates 1–6 from PLAN.md section 5 as pure functions in `app/gates.py` (`apply_gates`, `flag_all`). FLAG results never carry a quote, so every returned quote has been checked against the document.
- A test fixture that blocks network access in every test.
