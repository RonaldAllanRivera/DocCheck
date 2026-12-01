# DocCheck

A small API that checks a plain-text document against a list of rules and returns a verdict per rule:

- **PASS**: the rule is met, with an exact quote from the document as proof.
- **FAIL**: the rule is clearly not met, with a quote showing why.
- **FLAG**: not sure, so a person must check. This is the safe default.

The model suggests, code decides: a PASS or FAIL only stands if code finds its quote in the document.

## Local setup

```bash
uv sync
cp .env.example .env    # fill in the values; .env is gitignored
uv run pytest           # offline: fake AI provider, no network
uv run ruff check . && uv run mypy
```

Run the API locally:

```bash
uv run --env-file .env uvicorn app.api:create_app_from_env --factory
curl -s localhost:8000/check -H 'content-type: application/json' \
  -d '{"text": "The monthly rent is $1,200.", "ruleset": "lease_basic"}'
```

Live test against the real Claude API (costs a few cents):

```bash
uv run --env-file .env pytest -m live
```

## Deploy to Modal

Run these from the repo root. The app reads two Modal secrets: `anthropic` (`ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`) and `airtable` (`AIRTABLE_TOKEN`, `AIRTABLE_BASE_ID`, `AIRTABLE_TABLE`).

```bash
uv run modal serve app/modal_app.py    # temporary dev URL, live reload
uv run modal deploy app/modal_app.py   # deployed URL
```

The endpoint requires a Modal proxy token, so strangers cannot spend your Anthropic credit. Create one once with `uv run modal workspace proxy-tokens create --name doccheck`, put its two values in `.env` as `MODAL_PROXY_KEY` and `MODAL_PROXY_SECRET`, and send them as headers:

```bash
set -a; . ./.env; set +a
curl -s https://<workspace>--doccheck-web.<region>.modal.run/health \
  -H "Modal-Key: $MODAL_PROXY_KEY" -H "Modal-Secret: $MODAL_PROXY_SECRET"
```
