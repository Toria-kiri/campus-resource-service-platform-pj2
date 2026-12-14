from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict

from .resources import ResourceConflict, create_claim, get_claim, release_claim

router = APIRouter()


class Claim(BaseModel):
    model_config = ConfigDict(extra="allow")
    source: str
    roomId: str
    startAt: str
    endAt: str
    kind: str
    seatId: str | None = None
    subjectId: str | None = None
    confirmBefore: str | None = None


class Release(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str
    releasedAt: str | None = None


@router.post("/service/v1/d/claims", status_code=201)
def create(
    request: Request,
    body: Claim,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    try:
        return create_claim(
            request.app.state.settings.d_database,
            body.model_dump(exclude_none=True),
            idempotency_key,
        )
    except ResourceConflict:
        from fastapi import HTTPException

        raise HTTPException(status_code=409, detail="RESOURCE_CONFLICT") from None


@router.get("/service/v1/d/claims/{claim_id}")
def read(request: Request, claim_id: str):
    try:
        return get_claim(request.app.state.settings.d_database, claim_id)
    except KeyError:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="CLAIM_NOT_FOUND") from None


@router.post("/service/v1/d/claims/{claim_id}/release")
def release(
    request: Request,
    claim_id: str,
    body: Release,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    try:
        return release_claim(
            request.app.state.settings.d_database,
            claim_id,
            body.source,
            idempotency_key,
            body.releasedAt,
        )
    except KeyError:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="CLAIM_NOT_FOUND") from None
