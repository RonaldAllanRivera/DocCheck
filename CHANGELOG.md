# Changelog

## Phase 6: Wrap-up (2026-12-01)

### Added
- README covering:
  - what it does and the architecture
  - how the gates work
  - why job state lives in a Modal Dict
  - why Airtable is a view, not the source of truth
  - the API, setup and run commands
  - security notes, and a note that the samples are synthetic
- `samples/`: five synthetic leases (complete, missing end date, rent in words, no deposit, unsigned).
- `.github/workflows/ci.yml`: runs `uv sync --locked`, ruff, a ruff format check, mypy and pytest on pushes to `main` and on pull requests. Read-only permissions, no secrets. Uses `actions/checkout@v7` and `astral-sh/setup-uv@v10.4.0`.

### Fixed
- First CI run failed at job setup: `astral-sh/setup-uv@v10` does not exist, because setup-uv publishes exact version tags only. Pinned to `v10.4.0`.

### Final run (deployed)
All 5 samples were submitted as jobs and finished `done` within 26s. Exactly 5 Airtable rows exist for those Job IDs.

| Sample | rent | term | deposit | signature |
|---|---|---|---|---|
| 01_complete | PASS | PASS | PASS | FLAG |
| 02_missing_end_date | PASS | FAIL | PASS | FLAG |
| 03_rent_in_words | PASS | PASS | PASS | FLAG |
| 04_no_deposit | PASS | PASS | FLAG | FLAG |
| 05_unsigned | PASS | PASS | PASS | FLAG |

## Phase 5: Airtable sync (2026-12-01)

### Added
- `app/airtable_sync.py`:
  - `job_fields` maps a job to a Checks row: Job ID, Ruleset, Status, the PASS/FAIL/FLAG counts, flagged rule IDs separated by commas, Model, Latency ms, and Checked at (UTC). A failed job sends only Job ID, Ruleset, Status and Checked at. Rows never hold document text or quotes.
  - `sync_job` upserts with `batch_upsert(key_fields=["Job ID"])`, so syncing a job twice never creates a duplicate row. On a 429 it waits 30, 60 and then 90 seconds for up to 3 retries, because Airtable's docs say to "wait 30 seconds" after a 429. Other errors are logged, with no retry. It never raises.
  - `table_from_env` creates the pyairtable client with `retry_strategy=None`, because pyairtable retries 429s itself by default (5 times, up to 1.6s) and those retries would stack with ours.
- `run_job(..., sync=...)`: after a job is saved (done or failed), the stored job is synced. Any sync failure is logged and never changes the job.
- The Modal worker syncs every finished job. The Airtable client is built inside the sync, so a missing Airtable setting cannot fail a job.

### Verified
- The real Checks table schema matches the 10 field names the code writes, and `Status` has the options `done` and `failed`.
- A job started on the deployed URL appeared as a row about 1s after `done`. Syncing the same job again against the real Airtable left 1 row.
- The worker log shows `check`, then `job done`, then `airtable synced`, with no document text.

## Phase 4: Background jobs with shared state (2026-12-01)

### Added
- `app/jobs.py`:
  - The `JobStore` protocol.
  - `DictJobStore` works over any dict-like storage. It is used by `InMemoryJobStore` (tests, local runs) and by `ModalDictJobStore` (a `modal.Dict` named `doccheck-jobs`, created if missing). Jobs are stored as plain JSON, not pickled classes, and every update writes the whole job at once.
  - `run_job` is the worker. It sets `running` and runs the checker. On success it sets `done`, with the status and result in one write. On any exception it sets `failed` with a generic error, logging only the exception type.
- `app/dispatch.py`: the `Dispatcher` protocol, `InlineDispatcher` (tests, local) and `ModalDispatcher` (`.spawn()` on the worker).
- `POST /jobs` returns 202 with `{"job_id"}` immediately. An unknown ruleset returns 400 and nothing is dispatched.
- `GET /jobs/{job_id}` reads only the job store and returns 404 for an unknown ID.
- `app/modal_app.py`: a `worker` Modal function. `web()` now wires `ModalDictJobStore` and `ModalDispatcher`.

### Changed
- `create_app(job_store, dispatcher, provider)`. The setup lines in `test_health.py` and `test_api_check.py` were updated under the standing rule; no assertions changed.

### Verified on the deployed URL
- A job went `queued → running → done` with its result, written by the worker container and read by the web container. An unknown job ID returned 404.
- A warm `POST /jobs` took 1.1s and the full job 3.5s. The first `POST` after the deploy took 7s because of the cold start.
- The logs contain job IDs, rule IDs, verdicts and latency, with no document text.

### Note
- `modal.Dict` entries expire after 7 days without reads or writes, so old job IDs then return 404. Airtable (Phase 5) is the lasting view.

## Phase 3: Deploy to Modal (2026-12-01)

### Added
- `app/modal_app.py`:
  - `modal.App("doccheck")`.
  - The image is built from `uv.lock` (`uv_sync --no-dev`), plus the `app` package and `rules/`.
  - Secrets `anthropic` and `airtable` are attached with `required_keys`, so a missing key fails at deploy time.
  - The FastAPI app is served with `@modal.asgi_app(requires_proxy_auth=True)`.
- The Modal secrets `anthropic` and `airtable` were created from the local `.env`.
- Proxy auth: requests need the `Modal-Key` and `Modal-Secret` headers (a Modal proxy token, kept in `.env` as `MODAL_PROXY_KEY` / `MODAL_PROXY_SECRET`). Requests without them get 401 at Modal's edge, before the app runs.
- README: local run, live test, `uv run modal serve` / `uv run modal deploy`, and how to call the endpoint with the headers.

### Verified on the deployed URL
- `GET /health` returns 200. `POST /check` returns sensible verdicts from `claude-haiku-5-5`. A bad ruleset returns 400. A request without the token returns 401.
- The container logs contain rule IDs, verdicts and latency only, with no document text.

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
