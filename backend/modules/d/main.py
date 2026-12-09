"""D status and master-data queries; real identity integration is still pending."""

import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from backend.modules.d.delegation_api import router as delegation_router
from backend.modules.d.identity_api import install_identity
from backend.modules.d.query_api import install_queries
from backend.modules.d.rbac_api import router as rbac_router
from backend.runtime.config import Settings
from database.migrate import CodeVersionTooOld, MigrationError, check_ready


@asynccontextmanager
async def lifespan(app):
    app.state.settings = Settings.load()
    yield


app = FastAPI(title="D Foundation", lifespan=lifespan)
install_queries(app)
install_identity(app)
app.include_router(rbac_router)
app.include_router(delegation_router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    try:
        check_ready(app.state.settings.d_database)
    except CodeVersionTooOld as error:
        return JSONResponse(
            {
                "status": "not_ready",
                "scope": "d_foundation",
                "reason": "CODE_VERSION_TOO_OLD",
                "message": str(error),
            },
            status_code=503,
        )
    except (sqlite3.Error, OSError, MigrationError):
        return JSONResponse(
            {
                "status": "not_ready",
                "scope": "d_foundation",
                "reason": "DATABASE_OR_MIGRATION_UNAVAILABLE",
            },
            status_code=503,
        )
    return {"status": "ready", "scope": "d_foundation"}
