# PLAN — DocCheck (FastAPI on Modal + Airtable, 4-hour build)

## How to use this plan (instructions for Claude Code)

- Work one phase at a time, in order. Stop at the end of each phase, show me what changed and the test results, and wait for my OK.
- Test-first: write the failing test, commit it, then write the code that makes it pass, commit again.
- Never edit, skip or weaken an existing test to make something pass. If a test looks wrong, stop and tell me why.
- Keep commits small, with clear messages. Never commit secrets, `.env` files or real documents.
- If a Modal or Airtable API detail in this plan is wrong or outdated, check the official docs, tell me what you found, and propose the fix before changing direction.
- Time budget is 4 hours total. Prefer simple, working code over extra features. Anything not in this plan is out of scope.
- Update `CHANGELOG.md` at the end of every phase.

## 0) Before you start (I do this, about 20 minutes)

### Modal
1. Sign up at https://modal.com (GitHub login is fine). Add a payment method to get the $30/month free credits (no charge for this project).
2. Install and log in:
   ```bash
   uv add modal          # or: pip install modal
   modal setup           # opens the browser and saves a token locally
   ```
3. Create the Anthropic secret (pin the exact current model ID from Anthropic's docs):
   ```bash
   modal secret create anthropic ANTHROPIC_API_KEY=sk-ant-... ANTHROPIC_MODEL=<model-id>
   ```

### Airtable
1. Sign up at https://airtable.com (free plan).
2. Create a base called **DocCheck** with one table called **Checks** and these fields (names must match exactly):
   | Field | Type |
   |---|---|
   | Job ID | Single line text (primary field) |
   | Ruleset | Single line text |
   | Status | Single select: done, failed |
   | PASS | Number (integer) |
   | FAIL | Number (integer) |
   | FLAG | Number (integer) |
   | Flagged rules | Long text |
   | Model | Single line text |
   | Latency ms | Number (integer) |
   | Checked at | Date with time |
3. Create a personal access token at https://airtable.com/create/tokens with scopes `data.records:read`, `data.records:write`, `schema.bases:read`, and give it access to the DocCheck base only.
4. Copy the base ID from the base URL (starts with `app...`).
5. Save it as a Modal secret:
   ```bash
   modal secret create airtable AIRTABLE_TOKEN=pat... AIRTABLE_BASE_ID=app... AIRTABLE_TABLE=Checks
   ```
6. Also put the same values in a local `.env` (gitignored) for local runs.

Free plan limits to respect: 1,000 API calls per month and 5 requests per second per base.

## 1) Goal

A small API that checks a text document against a list of rules and returns a verdict per rule:

- **PASS**: rule met, with an exact quote from the document as proof.
- **FAIL**: rule clearly not met, with a quote showing why.
- **FLAG**: not sure, so a person must check. This is the safe default.

Core principle: **the model suggests, code decides.** A PASS or FAIL only stands if code confirms the quote really exists in the document. Anything unproven becomes FLAG.

Checks run as background jobs on Modal. Job status lives in shared storage (Modal Dict), never in a container's memory. Finished results are synced to Airtable so a non-technical reviewer can see them.

Input is plain text only (no PDF or OCR in this build). Sample documents are short agreements I write myself.

## 2) Stack

- Python 3.12 with `uv`
- FastAPI + Pydantic v2
- Modal (web endpoint, background function, secrets, `modal.Dict` for job state)
- Anthropic Claude via the official `anthropic` SDK
- Airtable via `pyairtable`
- pytest, ruff, mypy

## 3) Project structure

```
doccheck/
  app/
    api.py             # FastAPI app factory: create_app(job_store, dispatcher, provider)
    modal_app.py       # Modal app, image, secrets, web endpoint, worker function
    models.py          # Pydantic: Verdict, RuleResult, CheckResult, Job
    rules.py           # Load + validate rules/*.yaml
    gates.py           # Pure functions: verdict normalization + quote verification
    checker.py         # Provider call + gates -> CheckResult
    ai/
      base.py          # AIProvider protocol
      claude.py        # Real Claude provider
      fake.py          # Scripted fake provider for tests
    jobs.py            # JobStore protocol, InMemoryJobStore, ModalDictJobStore
    dispatch.py        # Dispatcher protocol, InlineDispatcher (tests), ModalDispatcher
    airtable_sync.py   # Upsert finished jobs to Airtable
  rules/
    lease_basic.yaml
  samples/             # 5 short synthetic documents for manual testing
  tests/
  README.md
  CHANGELOG.md
  PLAN.md
  .env.example
```

Design note: the FastAPI app gets its job store, dispatcher and AI provider passed in (dependency injection). Tests use the in-memory store, inline dispatcher and fake provider, so they never touch the network. `modal_app.py` wires in the real Modal versions.

## 4) Rules file

```yaml
ruleset: lease_basic
rules:
  - id: rent_amount_stated
    question: "Does the agreement state a monthly rent amount?"
    check: ai
  - id: term_dates_stated
    question: "Does the agreement state both a start date and an end date?"
    check: ai
  - id: security_deposit_stated
    question: "Does the agreement state a security deposit amount?"
    check: ai
  - id: tenant_signature
    question: "Is the agreement signed by the tenant?"
    check: human       # always FLAG; signatures need a person
```

Load-time validation: duplicate IDs, unknown keys or a missing `check` raise a clear error.

## 5) Gates (pure functions, all tested)

Applied in this order to every rule after the AI answers:

1. Rule is `check: human` → FLAG.
2. Verdict normalization: accept `PASS`, `FAIL`, `FLAG` (trim + case-insensitive). Anything else → FLAG.
3. PASS or FAIL with an empty or missing quote → FLAG.
4. Quote must exist in the document after normalizing whitespace and line breaks on both sides. If not → FLAG.
5. Rule missing from the AI response → FLAG.
6. AI error, timeout or invalid JSON → every rule FLAG. No automatic retry (a retry may bill twice).

## 6) Phases and time budget

### Phase 1 — Scaffold, models, rules, gates (≈ 40 min)
- `uv` project, ruff, mypy, pytest. `GET /health` returns `{"status": "ok"}`.
- Pydantic models, rules loader, all gates from section 5.
- **Tests first:** one test per gate that fails on bad input, plus one "good input still passes" test per gate. Rules loader tests for duplicate IDs and missing `check`.
- **Done when:** tests, ruff and mypy are green, no network used.

### Phase 2 — AI provider + checker + sync endpoint (≈ 40 min)
- `AIProvider` protocol: `check(document_text, rules) -> list[RawAnswer]`.
- `FakeProvider` returns scripted answers.
- `ClaudeProvider`: one call per document, asks for JSON only (a list of `{rule_id, verdict, quote, reason}`), validates with Pydantic. Model from `ANTHROPIC_MODEL`, timeout from env, no retry.
- `checker.py` returns `CheckResult(results, model, latency_ms)`. Logs rule IDs, verdicts and latency only, never document text.
- `POST /check` with `{ "text": "...", "ruleset": "lease_basic" }` returns the result synchronously.
- **Tests:** PASS with a real quote stays PASS; PASS with an invented quote becomes FLAG; invalid JSON makes every rule FLAG; human rule is FLAG even if the AI says PASS.
- One live test marked `@pytest.mark.live`, skipped unless `ANTHROPIC_API_KEY` is set.
- **Done when:** `uvicorn` locally + `POST /check` on a sample document returns sensible verdicts.

### Phase 3 — Deploy to Modal (≈ 30 min)
- `modal_app.py`: `app = modal.App("doccheck")`, an image with the project dependencies, secrets `anthropic` and `airtable`, and the FastAPI app served with `@modal.asgi_app()`.
- README commands: `modal serve app/modal_app.py` (dev, live reload) and `modal deploy app/modal_app.py` (deployed URL).
- **Done when:** `GET /health` and `POST /check` work on the Modal URL.

### Phase 4 — Background jobs with shared state (≈ 60 min, the key Modal lesson)
Problem: Modal can run requests on different containers, and containers start and stop. Job status kept in a Python dict in memory is invisible to other containers and lost on restart. A job must never show `done` before its result is saved.

- `JobStore` protocol: `create(job_id, ruleset)`, `get(job_id)`, `set_running`, `set_done(result)`, `set_failed(error)`.
  - `InMemoryJobStore` for tests.
  - `ModalDictJobStore` backed by `modal.Dict.from_name("doccheck-jobs", create_if_missing=True)`.
- `Dispatcher` protocol: `start(job_id, text, ruleset)`.
  - `InlineDispatcher` (tests) runs the job directly.
  - `ModalDispatcher` calls a Modal worker function with `.spawn()`.
- Worker: `set_running` → run checker → `set_done(result)` (result saved in the same write as the status) → on any exception `set_failed`. Then trigger the Airtable sync (Phase 5).
- `POST /jobs` creates the job as `queued`, dispatches it, and returns `{ "job_id": ... }` right away (HTTP 202).
- `GET /jobs/{job_id}` reads only from the JobStore. Unknown ID → 404.
- **Tests:** order `queued → running → done`; `done` always has a result; an exception ends in `failed`, not stuck in `running`; unknown ID → 404.
- **Done when:** on the deployed URL, I can start a job and poll it to `done` with its result.

### Phase 5 — Airtable sync (≈ 40 min)
- `airtable_sync.py`: `sync_job(job)` upserts one row per job using `Job ID` as the merge key (`batch_upsert` with `key_fields=["Job ID"]`), so running it twice never creates a duplicate row.
- Row values: ruleset, status, PASS/FAIL/FLAG counts, comma-separated flagged rule IDs, model, latency, checked-at timestamp (UTC).
- On HTTP 429: wait and retry up to 3 times with backoff. Other errors: log and give up.
- An Airtable failure must never change the job's status or result. The JobStore stays the source of truth; Airtable is only a view.
- The client is injected, so tests use a fake Airtable client.
- **Tests:** syncing the same job twice gives one row; a 429 then success ends with one row; an Airtable error leaves the job `done`.
- **Done when:** a job started on the deployed URL appears as a row in the Checks table.

### Phase 6 — Wrap-up (≈ 30 min)
- README: what it does, the architecture in a few lines, how the gates work, why job state lives in Modal Dict, why Airtable is a view and not the source of truth, setup and run commands, and a short note that all sample documents are synthetic.
- 5 sample documents in `samples/` (complete, missing end date, rent written in words, no deposit, unsigned).
- Minimal GitHub Actions `ci.yml`: ruff, mypy, pytest (fake provider, no secrets, no network).
- Final run: deploy, run all 5 samples as jobs, confirm 5 rows in Airtable.

## 7) Out of scope for this build

PDF upload, OCR, eval CI gate, auto-deploy workflow, user accounts, front end, retries of AI calls, real client documents.

## 8) Security checklist (every phase)

- Secrets only in Modal Secrets and local `.env`. Never in code, logs, tests or commits.
- Logs contain job IDs, rule IDs, verdicts and timings, never document text.
- The Airtable token is scoped to the DocCheck base only.
- Errors returned to the client are generic; details go to logs.
