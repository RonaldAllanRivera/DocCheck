"""Modal deployment: the DocCheck FastAPI app as a web endpoint.

Run from the repo root:
  uv run modal serve app/modal_app.py    # temporary dev URL with live reload
  uv run modal deploy app/modal_app.py   # deployed URL
"""

from typing import TYPE_CHECKING

import modal

if TYPE_CHECKING:
    from fastapi import FastAPI

image = (
    modal.Image.debian_slim(python_version="3.12")
    # Runtime deps from uv.lock only: no pytest, mypy or a second modal in the image.
    .uv_sync(extra_options="--no-dev")
    .add_local_python_source("app")
    # app/rules.py looks for rules/ next to the app package.
    .add_local_dir("rules", remote_path="/root/rules")
)

app = modal.App("doccheck", image=image)

secrets = [
    modal.Secret.from_name("anthropic", required_keys=["ANTHROPIC_API_KEY", "ANTHROPIC_MODEL"]),
    modal.Secret.from_name(
        "airtable", required_keys=["AIRTABLE_TOKEN", "AIRTABLE_BASE_ID", "AIRTABLE_TABLE"]
    ),
]


@app.function(secrets=secrets)
def worker(job_id: str, text: str, ruleset: str) -> None:
    """Background job: started by POST /jobs with .spawn(); state goes to the shared Dict."""
    # Imported here so only the container needs the app's dependencies.
    from app.ai.claude import ClaudeProvider
    from app.airtable_sync import sync_job, table_from_env
    from app.api import configure_logging
    from app.jobs import ModalDictJobStore, run_job

    configure_logging()
    run_job(
        ModalDictJobStore(),
        ClaudeProvider.from_env(),
        job_id,
        text,
        ruleset,
        # Built inside the sync, so even a missing Airtable setting cannot fail the job.
        sync=lambda job: sync_job(job, table_from_env()),
    )


@app.function(secrets=secrets)
@modal.asgi_app(requires_proxy_auth=True)  # callers must send Modal-Key / Modal-Secret headers
def web() -> "FastAPI":
    from app.ai.claude import ClaudeProvider
    from app.api import configure_logging, create_app
    from app.dispatch import ModalDispatcher
    from app.jobs import ModalDictJobStore

    configure_logging()
    return create_app(
        job_store=ModalDictJobStore(),
        dispatcher=ModalDispatcher(worker),
        provider=ClaudeProvider.from_env(),
    )
