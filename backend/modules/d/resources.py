"""Atomic D07-D14 resource arbitration."""
import hashlib, json, sqlite3
from datetime import datetime, timezone
from uuid import uuid4

class ResourceConflict(Exception): pass
class UnknownOperation(Exception): pass

def _hash(payload): return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
def _overlap(db, room, start, end, kind, seat):
    rows=db.execute("SELECT kind,seat_id FROM d_resource_claims WHERE room_id=? AND status='ACTIVE' AND effective_start_at<? AND effective_end_at>?",(room,end,start)).fetchall()
    for other, other_seat in rows:
        if kind=='WHOLE_ROOM' or other=='WHOLE_ROOM' or (seat and other_seat==seat): return True
    return False

def create_claim(path, payload, key):
    body=dict(payload); digest=_hash(body)
    with sqlite3.connect(path, timeout=10) as db:
        db.execute('PRAGMA foreign_keys=ON'); db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT request_hash,result_json FROM d_resource_operations WHERE idempotency_key=?',(key,)).fetchone()
        if old:
            if old[0]!=digest: raise ValueError('IDEMPOTENCY_KEY_REUSED')
            return json.loads(old[1])
        if body['endAt']<=body['startAt']: raise ValueError('INVALID_INTERVAL')
        if _overlap(db,body['roomId'],body['startAt'],body['endAt'],body['kind'],body.get('seatId')): raise ResourceConflict('RESOURCE_CONFLICT')
        cid=str(uuid4()); result={"claimId":cid,"source":body['source'],"kind":body['kind'],"roomId":body['roomId'],"seatId":body.get('seatId'),"subjectId":body.get('subjectId'),"plannedStartAt":body['startAt'],"plannedEndAt":body['endAt'],"effectiveStartAt":body['startAt'],"effectiveEndAt":body['endAt'],"status":"ACTIVE","revision":1}
        db.execute("INSERT INTO d_resource_claims VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",(cid,body['source'],body['kind'],body['roomId'],body.get('seatId'),body.get('subjectId'),body['startAt'],body['endAt'],body['startAt'],body['endAt'],'ACTIVE',1))
        db.execute("INSERT INTO d_resource_operations(operation_id,idempotency_key,request_hash,status,result_json) VALUES(?,?,?,?,?)",(cid,key,digest,'SUCCEEDED',json.dumps(result)))
        return result

def get_claim(path, claim_id):
    with sqlite3.connect(path) as db:
        row=db.execute('SELECT claim_id,source,kind,room_id,seat_id,subject_id,planned_start_at,planned_end_at,effective_start_at,effective_end_at,status,revision FROM d_resource_claims WHERE claim_id=?',(claim_id,)).fetchone()
    if not row: raise KeyError(claim_id)
    keys=('claimId','source','kind','roomId','seatId','subjectId','plannedStartAt','plannedEndAt','effectiveStartAt','effectiveEndAt','status','revision'); return dict(zip(keys,row))

def release_claim(path, claim_id, source, key, end_at=None):
    with sqlite3.connect(path, timeout=10) as db:
        db.execute('BEGIN IMMEDIATE'); old=db.execute('SELECT result_json FROM d_resource_operations WHERE idempotency_key=?',(key,)).fetchone()
        if old:return json.loads(old[0])
        row=db.execute('SELECT source,effective_start_at,effective_end_at,revision FROM d_resource_claims WHERE claim_id=?',(claim_id,)).fetchone()
        if not row or row[0]!=source: raise KeyError(claim_id)
        new_end=end_at or row[2]; status='RELEASED' if not end_at or end_at<=row[1] else 'TRUNCATED'; rev=row[3]+1
        db.execute('UPDATE d_resource_claims SET effective_end_at=?,status=?,revision=? WHERE claim_id=?',(new_end,status,rev,claim_id))
        result=get_claim(path,claim_id); db.execute("INSERT INTO d_resource_operations(operation_id,idempotency_key,request_hash,status,result_json) VALUES(?,?,?,?,?)",(str(uuid4()),key,'release','SUCCEEDED',json.dumps(result))); return result

def create_restriction(path, body, key):
    with sqlite3.connect(path, timeout=10) as db:
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT result_json FROM d_resource_operations WHERE idempotency_key=?',(key,)).fetchone()
        if old: return json.loads(old[0])
        scope=body.get('scope','ROOM'); seat=body.get('seatId')
        if scope == 'SEAT' and not seat: raise ValueError('SEAT_REQUIRED')
        if scope == 'ROOM': seat=None
        rid=str(uuid4()); now=datetime.now(timezone.utc).isoformat()
        result={'restrictionId':rid,'source':body['source'],'roomId':body['roomId'],'scope':scope,'seatId':seat,'kind':body['kind'],'effectiveAt':body['effectiveAt'],'endAt':body.get('endAt'),'createdAt':now,'releasedAt':None,'publicReason':body['publicReason'],'status':'ESTABLISHED','revision':1,'coordinationId':body.get('coordinationId')}
        db.execute('INSERT INTO d_restrictions VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',(rid,body['source'],body['roomId'],scope,seat,body['kind'],body['effectiveAt'],body.get('endAt'),now,None,body['publicReason'],'ESTABLISHED',1,body.get('coordinationId')))
        db.execute("INSERT INTO d_resource_operations(operation_id,idempotency_key,request_hash,status,result_json) VALUES(?,?,?,?,?)",(str(uuid4()),key,'restriction','SUCCEEDED',json.dumps(result)))
        return result

def get_restriction(path, rid):
    with sqlite3.connect(path) as db:
        row=db.execute('SELECT restriction_id,source,room_id,scope,seat_id,kind,effective_at,end_at,created_at,released_at,public_reason,status,revision,coordination_id FROM d_restrictions WHERE restriction_id=?',(rid,)).fetchone()
    if not row: raise KeyError(rid)
    keys=('restrictionId','source','roomId','scope','seatId','kind','effectiveAt','endAt','createdAt','releasedAt','publicReason','status','revision','coordinationId'); return dict(zip(keys,row))

def release_restriction(path, rid, body, key):
    with sqlite3.connect(path, timeout=10) as db:
        db.execute('BEGIN IMMEDIATE'); old=db.execute('SELECT result_json FROM d_resource_operations WHERE idempotency_key=?',(key,)).fetchone()
        if old:return json.loads(old[0])
        row=db.execute('SELECT source,revision,status FROM d_restrictions WHERE restriction_id=?',(rid,)).fetchone()
        if not row: raise KeyError(rid)
        if row[0]!=body['source'] or row[1]!=body['expectedRevision']: raise ValueError('REVISION_CONFLICT')
        db.execute("UPDATE d_restrictions SET status='RELEASED',released_at=?,revision=revision+1 WHERE restriction_id=?",(body['releasedAt'],rid))
        result=get_restriction(path,rid); db.execute("INSERT INTO d_resource_operations(operation_id,idempotency_key,request_hash,status,result_json) VALUES(?,?,?,?,?)",(str(uuid4()),key,'restriction-release','SUCCEEDED',json.dumps(result))); return result

def notice(path, body, key):
    with sqlite3.connect(path, timeout=10) as db:
        db.execute('BEGIN IMMEDIATE'); old=db.execute('SELECT result_json FROM d_resource_operations WHERE idempotency_key=?',(key,)).fetchone()
        if old:return json.loads(old[0])
        nid=str(uuid4()); result={'noticeId':nid,'source':body['source'],'roomId':body['roomId'],'publicReason':body['publicReason'],'active':True,'version':1}
        db.execute('INSERT INTO d_maintenance_notices VALUES (?,?,?,?,?,?)',(nid,body['source'],body['roomId'],body['publicReason'],1,1)); db.execute("INSERT INTO d_resource_operations(operation_id,idempotency_key,request_hash,status,result_json) VALUES(?,?,?,?,?)",(str(uuid4()),key,'notice','SUCCEEDED',json.dumps(result))); return result

def retract_notice(path,nid,source,expected,key):
    with sqlite3.connect(path,timeout=10) as db:
        db.execute('BEGIN IMMEDIATE'); old=db.execute('SELECT result_json FROM d_resource_operations WHERE idempotency_key=?',(key,)).fetchone()
        if old:return json.loads(old[0])
        row=db.execute('SELECT source,room_id,public_reason,version FROM d_maintenance_notices WHERE notice_id=?',(nid,)).fetchone()
        if not row: raise KeyError(nid)
        if row[0]!=source or row[3]!=expected: raise ValueError('VERSION_CONFLICT')
        db.execute('UPDATE d_maintenance_notices SET active=0,version=version+1 WHERE notice_id=?',(nid,)); result={'noticeId':nid,'source':row[0],'roomId':row[1],'publicReason':row[2],'active':False,'version':expected+1}; db.execute("INSERT INTO d_resource_operations(operation_id,idempotency_key,request_hash,status,result_json) VALUES(?,?,?,?,?)",(str(uuid4()),key,'notice-retract','SUCCEEDED',json.dumps(result))); return result
