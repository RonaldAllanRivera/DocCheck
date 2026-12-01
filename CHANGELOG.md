# Changelog

## Phase 2: AI provider, checker, sync endpoint (2026-12-01)

### Added
- `AIProvider` protocol and `AIProviderError` (`app/ai/base.py`). Every provider failure becomes `AIProviderError`, whose messages never contain document text.
- `FakeProvider` (`app/ai/fake.py`) answers with scripted response text, parsed by the same code as the real provider.
- `ClaudeProvider` (`app/ai/claude.py`): one call per document, using structured outputs (`output_config.format` JSON schema) and validating with Pydantic. The model comes from `ANTHROPIC_MODEL` (required) and the timeout from `ANTHROPIC_TIMEOUT_SECONDS` (default 60). The SDK's retries are switched off (`max_retries=0`). A refusal, `max_tokens` or other early stop counts as a failure.
- `run_check` (`app/checker.py`) returns `CheckResult(results, model, latency_ms)`. An AI failure sets FLAG on every rule (gate 6). It logs rule IDs, verdicts and latency only.
- `POST /check` with `{"text", "ruleset"}` returns the result synchronously. An unknown ruleset returns 400 `Unknown ruleset.`. Empty text or text over 50,000 characters returns 422.
- New gate: two or more answers for the same rule give FLAG.
- Live test (`@pytest.mark.live`), excluded by default. Run it with `uv run --env-file .env pytest -m live`.
- Local run: `uv run --env-file .env uvicorn app.api:create_app_from_env --factory`.

### Changed
- `create_app()` now takes `provider`. The health test's setup line was updated (approved; assertions unchanged).
- The test network guard skips tests marked `live` (approved).

## Phase 1: Scaffold, models, rules, gates (2026-12-01)

### Added
- `uv` project on Python 3.12 with ruff, mypy (strict) and pytest.
- `GET /health` returns `{"status": "ok"}` (`app/api.py`, `create_app()`).
- Pydantic models in `app/models.py`: `Verdict`, `RawAnswer`, `RuleResult`, `CheckResult`, `JobStatus`, `Job`. A `done` job cannot exist without a result.
- Rules loader in `app/rules.py` with clear errors for duplicate rule IDs, unknown keys, a missing or invalid `check`, and unknown or path-like ruleset names.
- `rules/lease_basic.yaml` (4 rules; `tenant_signature` is a human check).
- Gates 1–6 from PLAN.md section 5 as pure functions in `app/gates.py` (`apply_gates`, `flag_all`). FLAG results never carry a quote, so every returned quote has been checked against the document.
- A test fixture that blocks network access in every test.
