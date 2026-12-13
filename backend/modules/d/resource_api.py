from typing import Any
from datetime import datetime, timezone
from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict
from .resources import create_claim, get_claim, release_claim, create_restriction, get_restriction, release_restriction, notice, retract_notice, ResourceConflict

router=APIRouter()
class Claim(BaseModel):
 model_config=ConfigDict(extra='allow')
 source:str; roomId:str; startAt:str; endAt:str; kind:str; seatId:str|None=None; subjectId:str|None=None; confirmBefore:str|None=None
class Release(BaseModel):
 model_config=ConfigDict(extra='forbid')
 source:str; releasedAt:str|None=None

class RestrictionCreate(BaseModel):
 source:str; roomId:str; scope:str='ROOM'; seatId:str|None=None; kind:str; effectiveAt:str; endAt:str|None=None; publicReason:str; coordinationId:str|None=None
class RestrictionRelease(BaseModel):
 source:str; expectedRevision:int; releasedAt:str; recoveryRef:str
class NoticeCreate(BaseModel):
 source:str; roomId:str; publicReason:str
class NoticeRelease(BaseModel):
 expectedVersion:int; source:str

@router.get('/api/v1/d/availability')
def availability(request:Request, roomId:str, startAt:str, endAt:str, seatId:str|None=None):
 import sqlite3
 with sqlite3.connect(request.app.state.settings.d_database) as db:
  claims=db.execute("SELECT kind,seat_id,effective_start_at,effective_end_at FROM d_resource_claims WHERE room_id=? AND status='ACTIVE' AND effective_start_at<? AND effective_end_at>?",(roomId,endAt,startAt)).fetchall()
  restrictions=db.execute("SELECT scope,seat_id,effective_at,end_at,public_reason FROM d_restrictions WHERE room_id=? AND status='ESTABLISHED' AND effective_at<? AND (end_at IS NULL OR end_at>?)",(roomId,endAt,startAt)).fetchall()
  notices=db.execute("SELECT public_reason FROM d_maintenance_notices WHERE room_id=? AND active=1",(roomId,)).fetchall()
 segments=[]
 for kind,s,e1,e2 in claims:
  if kind=='WHOLE_ROOM' or seatId is None or s==seatId: segments.append({'startAt':max(startAt,e1),'endAt':min(endAt,e2),'type':'CLAIM','reason':'已被占用'})
 for scope,s,e1,e2,reason in restrictions:
  if scope=='ROOM' or seatId is None or s==seatId: segments.append({'startAt':max(startAt,e1),'endAt':min(endAt,e2 or endAt),'type':'RESTRICTION','reason':reason})
 for reason, in notices: segments.append({'startAt':startAt,'endAt':endAt,'type':'NOTICE','reason':reason})
 blocked=any(x['type'] in ('CLAIM','RESTRICTION') for x in segments)
 return {'roomId':roomId,'seatId':seatId,'startAt':startAt,'endAt':endAt,'available':not blocked,'asOf':datetime.now(timezone.utc).isoformat(),'resourceRevision':1,'segments':segments}
@router.post('/service/v1/d/claims', status_code=201)
def create(request:Request, body:Claim, idempotency_key:str=Header(alias='Idempotency-Key')):
 try:return create_claim(request.app.state.settings.d_database, body.model_dump(exclude_none=True), idempotency_key)
 except ResourceConflict: from fastapi import HTTPException; raise HTTPException(409,'RESOURCE_CONFLICT')
@router.get('/service/v1/d/claims/{claim_id}')
def read(request:Request, claim_id:str):
 try:return get_claim(request.app.state.settings.d_database,claim_id)
 except KeyError: from fastapi import HTTPException; raise HTTPException(404,'CLAIM_NOT_FOUND')
@router.post('/service/v1/d/claims/{claim_id}/release')
def release(request:Request, claim_id:str, body:Release, idempotency_key:str=Header(alias='Idempotency-Key')):
 try:return release_claim(request.app.state.settings.d_database,claim_id,body.source,idempotency_key,body.releasedAt)
 except KeyError: from fastapi import HTTPException; raise HTTPException(404,'CLAIM_NOT_FOUND')

@router.post('/service/v1/d/restrictions', status_code=201)
def restriction_create(request:Request, body:RestrictionCreate, idempotency_key:str=Header(alias='Idempotency-Key')):
 try:return create_restriction(request.app.state.settings.d_database,body.model_dump(exclude_none=True),idempotency_key)
 except ValueError as e: from fastapi import HTTPException; raise HTTPException(409,str(e))
@router.get('/service/v1/d/restrictions/{restriction_id}')
def restriction_read(request:Request, restriction_id:str):
 try:return get_restriction(request.app.state.settings.d_database,restriction_id)
 except KeyError: from fastapi import HTTPException; raise HTTPException(404,'RESTRICTION_NOT_FOUND')
@router.post('/service/v1/d/restrictions/{restriction_id}/release')
def restriction_release(request:Request, restriction_id:str, body:RestrictionRelease, idempotency_key:str=Header(alias='Idempotency-Key')):
 try:return release_restriction(request.app.state.settings.d_database,restriction_id,body.model_dump(),idempotency_key)
 except KeyError: from fastapi import HTTPException; raise HTTPException(404,'RESTRICTION_NOT_FOUND')
 except ValueError as e: from fastapi import HTTPException; raise HTTPException(409,str(e))
@router.post('/service/v1/d/maintenance-notices', status_code=201)
def notice_create(request:Request, body:NoticeCreate, idempotency_key:str=Header(alias='Idempotency-Key')):
 return notice(request.app.state.settings.d_database,body.model_dump(),idempotency_key)
@router.post('/service/v1/d/maintenance-notices/{notice_id}/retract')
def notice_retract(request:Request, notice_id:str, body:NoticeRelease, idempotency_key:str=Header(alias='Idempotency-Key')):
 try:return retract_notice(request.app.state.settings.d_database,notice_id,body.source,body.expectedVersion,idempotency_key)
 except KeyError: from fastapi import HTTPException; raise HTTPException(404,'NOTICE_NOT_FOUND')
 except ValueError as e: from fastapi import HTTPException; raise HTTPException(409,str(e))
