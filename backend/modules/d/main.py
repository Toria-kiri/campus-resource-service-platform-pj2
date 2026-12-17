"""D status, master-data queries and identity capabilities."""

import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from backend.modules.d.audit_api import router as audit_router
from backend.modules.d.availability_api import router as availability_router
from backend.modules.d.checkin_api import router as checkin_router
from backend.modules.d.config_api import router as config_router
from backend.modules.d.coordination import delivery_worker
from backend.modules.d.identity import IdentityError
from backend.modules.d.identity_api import router as identity_router
from backend.modules.d.notifications import router as notification_router
from backend.modules.d.occupancy_api import router as occupancy_router
from backend.modules.d.query_api import install_queries, query_error
from backend.modules.d.restrictions import router as restriction_router
from backend.runtime.config import Settings
from database.migrate import CodeVersionTooOld, MigrationError, check_ready


@asynccontextmanager
async def lifespan(app):
    app.state.settings = Settings.load()
    async with delivery_worker(app.state.settings.d_database):
        yield


app = FastAPI(title="D Foundation", lifespan=lifespan)
install_queries(app)
app.include_router(availability_router)
app.add_exception_handler(IdentityError, query_error)
app.include_router(identity_router)
app.include_router(notification_router)
app.include_router(audit_router)
app.include_router(config_router)
app.include_router(checkin_router)
app.include_router(occupancy_router)
app.include_router(restriction_router)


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
