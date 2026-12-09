"""M2 room approval application."""

import os
from contextlib import asynccontextmanager
from threading import Event, Thread

import httpx
from fastapi import FastAPI

from . import api, jobs
from .migrate import database_path


@asynccontextmanager
async def lifespan(app):
    app.state.wake = Event()
    app.state.database = database_path() if os.environ.get("CAMPUS_ENV") else None
    base = os.environ.get("D_BASE_URL", "http://127.0.0.1:8000")
    with httpx.Client(base_url=base, timeout=3, trust_env=False) as http:
        app.state.d_http = http
        stop = Event()
        worker = None
        if app.state.database is not None:
            worker = Thread(
                target=jobs.run, args=(app.state.database, http, stop, app.state.wake)
            )
            worker.start()
        try:
            yield
        finally:
            stop.set()
            app.state.wake.set()
            if worker is not None:
                worker.join()


app = FastAPI(title="M2 Room Approval", lifespan=lifespan)
api.install(app)


@app.get("/health")
def health() -> dict[str, str]:
    """Report process liveness without checking downstream dependencies."""
    return {"status": "ok"}
