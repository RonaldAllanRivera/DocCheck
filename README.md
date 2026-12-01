# DocCheck

A small API that checks a plain-text document against a list of rules and returns a verdict per rule:

- **PASS**: the rule is met, with an exact quote from the document as proof.
- **FAIL**: the rule is clearly not met, with a quote showing why.
- **FLAG**: not sure, so a person must check. This is the safe default.

**The model suggests, code decides.** Claude proposes a verdict and a quote for each rule. A PASS or FAIL only stands if code finds that quote in the document. Anything unproven becomes FLAG.

Checks run as background jobs on [Modal](https://modal.com). Finished results are copied to an [Airtable](https://airtable.com) table so a non-technical reviewer can see them.

## Architecture

```
POST /jobs ──> web (FastAPI on Modal) ──.spawn()──> worker (Modal function)
                 │ create job: queued                 │ running -> Claude -> gates -> done / failed
                 ▼                                    ▼
          modal.Dict "doccheck-jobs"  <───────────────┘   job state, shared by every container
                 ▲                                    │
GET /jobs/{id} ──┘                                    └──> Airtable "Checks": one row per job (a view)
```

| File | Role |
|---|---|
| `app/api.py` | FastAPI app factory. The job store, dispatcher and AI provider are passed in. |
| `app/ai/` | `AIProvider` protocol; `ClaudeProvider` (one structured-output call per document, no retries); `FakeProvider` for tests |
| `app/gates.py` | Pure functions that decide which AI verdicts stand |
| `app/checker.py` | Provider call plus gates, giving a `CheckResult` (results, model, latency) |
| `app/jobs.py`, `app/dispatch.py` | Job store, the worker (`run_job`), and inline or Modal `.spawn()` dispatch |
| `app/airtable_sync.py` | Upsert each finished job to Airtable |
| `app/modal_app.py` | Modal app, image, secrets, web endpoint and worker function |
| `rules/lease_basic.yaml` | The rules, validated on load (duplicate IDs, unknown keys, missing `check`) |

## How the gates work

After the AI answers, every rule goes through these gates in order:

1. A rule marked `check: human` is always FLAG. A signature needs a person.
2. The verdict must be PASS, FAIL or FLAG (spaces trimmed, any letter case). Anything else becomes FLAG.
3. A PASS or FAIL without a quote becomes FLAG.
4. The quote must appear in the document once whitespace and line breaks are made the same on both sides. If it doesn't, the verdict becomes FLAG. FLAG results never carry a quote, so every quote returned has been checked.
5. A rule the AI did not answer, or answered more than once, becomes FLAG.
6. An AI error, timeout, refusal or invalid JSON makes every rule FLAG. There is no automatic retry, because a retry may bill twice.

## Why job state lives in a Modal Dict

Modal may answer `POST /jobs` and `GET /jobs/{id}` from different containers. The worker always runs in a container of its own, and containers start and stop at any time. A Python dict lives in one container and dies with it, so a job stored there would be invisible to the others and lost on restart.

All job state therefore lives in a `modal.Dict`, which every container shares:
- The worker writes the status and the result in **one** write, so no reader ever sees `done` without a result.
- Jobs are stored as plain JSON, so a redeploy can still read older jobs.
- Entries expire after 7 days without reads or writes.

## Why Airtable is a view, not the source of truth

The job store decides a job's status and result. After a job is saved, the worker upserts one Airtable row keyed on `Job ID`, so syncing a job twice never creates a duplicate.

A failed sync (a rate limit, an outage or a bad token) is logged and **never changes the job**. On a 429 the sync waits 30, 60 and then 90 seconds, for at most 3 retries, because Airtable asks clients to wait 30 seconds after a 429. Rows hold counts and rule IDs, never document text.

## API

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/health` | | `{"status": "ok"}` |
| POST | `/check` | `{"text", "ruleset"}` | The result, synchronously |
| POST | `/jobs` | `{"text", "ruleset"}` | 202 and `{"job_id"}`, right away |
| GET | `/jobs/{job_id}` | | The job: `status` (queued, running, done or failed), `result`, `error`. 404 if the ID is unknown. |

`text` must be between 1 and 50,000 characters. An unknown `ruleset` returns 400. Errors sent to clients are generic, and the details go to the logs.

## Setup

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env    # fill in the values; .env is gitignored
```

Modal (once): run `uv run modal setup`, then create the secrets `anthropic` (`ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`) and `airtable` (`AIRTABLE_TOKEN`, `AIRTABLE_BASE_ID`, `AIRTABLE_TABLE`).

Airtable (once): create a base with a table **Checks** with these fields:
- `Job ID` (primary)
- `Ruleset`
- `Status` (single select: done, failed)
- `PASS`, `FAIL`, `FLAG` (integers)
- `Flagged rules` (long text)
- `Model`
- `Latency ms`
- `Checked at` (date with time)

Use a token scoped to that base only.

## Run

```bash
uv run pytest                    # offline: fake AI, in-memory store, fake Airtable, no network
uv run ruff check . && uv run mypy
uv run --env-file .env pytest -m live    # one real Claude call (costs a few cents)

# Local API (jobs run inline, in memory)
uv run --env-file .env uvicorn app.api:create_app_from_env --factory

# Modal, from the repo root
uv run modal serve app/modal_app.py      # temporary dev URL, live reload
uv run modal deploy app/modal_app.py     # deployed URL
```

The deployed endpoint requires a Modal proxy token, so strangers cannot spend your Anthropic credit. Create one once with `uv run modal workspace proxy-tokens create --name doccheck`, put its two values in `.env` as `MODAL_PROXY_KEY` and `MODAL_PROXY_SECRET`, and send them as headers:

```bash
set -a; . ./.env; set +a
URL=https://<workspace>--doccheck-web.<region>.modal.run
AUTH=(-H "Modal-Key: $MODAL_PROXY_KEY" -H "Modal-Secret: $MODAL_PROXY_SECRET")

JOB=$(jq -n --rawfile text samples/01_complete.txt '{text: $text, ruleset: "lease_basic"}' \
  | curl -s "${AUTH[@]}" -H 'content-type: application/json' -d @- "$URL/jobs" | jq -r .job_id)
curl -s "${AUTH[@]}" "$URL/jobs/$JOB" | jq     # poll until status is done
```

## Samples

`samples/` holds five short lease agreements for manual testing: complete, missing end date, rent written in words, no deposit, and unsigned. **All of them are synthetic.** They were written for this project, and every name and address in them is invented.

## Security

- Secrets live only in Modal secrets and the local `.env`, never in code, logs, tests or commits.
- Logs contain job IDs, rule IDs, verdicts and timings, never document text.
- The Airtable token is scoped to the DocCheck base only.

## Tests and CI

Tests never call the network. They use the fake AI provider, the in-memory job store, the inline dispatcher and a fake Airtable table, and a fixture blocks sockets in every test. The one live test is opt-in (`-m live`). GitHub Actions runs ruff, mypy and pytest on every push to `main` and on every pull request, with no secrets.
