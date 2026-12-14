-- D-R03/D-R05, after d_005. Keep legacy intervals and their identifiers.
ALTER TABLE d_restrictions ADD COLUMN business_id TEXT;
ALTER TABLE d_restrictions ADD COLUMN kind TEXT;
ALTER TABLE d_restrictions ADD COLUMN public_reason TEXT;
ALTER TABLE d_restrictions ADD COLUMN created_at TEXT;
ALTER TABLE d_restrictions ADD COLUMN released_at TEXT;
ALTER TABLE d_restrictions ADD COLUMN recovery_ref TEXT;
ALTER TABLE d_restrictions ADD COLUMN revision INTEGER NOT NULL DEFAULT 1;
ALTER TABLE d_restrictions ADD COLUMN coordination_id TEXT;
CREATE INDEX d_restriction_room ON d_restrictions(room_id,status);
CREATE TABLE d_notices (
 notice_id TEXT PRIMARY KEY, business_id TEXT NOT NULL, resource_key TEXT UNIQUE NOT NULL,
 room_id TEXT NOT NULL REFERENCES d_rooms(room_id), public_reason TEXT NOT NULL,
 created_at TEXT NOT NULL, withdrawn_at TEXT, version INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE d_stop_events (
 event_id TEXT PRIMARY KEY, coordination_id TEXT NOT NULL,
 restriction_id TEXT NOT NULL REFERENCES d_restrictions(restriction_id),
 recipient TEXT NOT NULL CHECK(recipient IN ('M1','M2')),
 snapshot TEXT NOT NULL, receipt TEXT, updated_at TEXT NOT NULL,
 UNIQUE(coordination_id,recipient)
);
CREATE INDEX d_stop_pending ON d_stop_events(recipient,updated_at);

-- Recover D42 transitions committed before delivery existed. Pair by room version.
WITH changes AS (
 SELECT target_id AS room, json_extract(after_value,'$.effectiveAt') AS instant,
 json_extract(after_value,'$.coordinationId') AS cid,
 lead(json_extract(after_value,'$.effectiveAt')) OVER (
   PARTITION BY target_id ORDER BY json_extract(after_value,'$.room.version')) AS resumed
 FROM d_configuration_changes WHERE action='room-status'
)
INSERT INTO d_restrictions(restriction_id,source_module,source_id,business_id,room_id,starts_at,
 ends_at,kind,created_at,public_reason,coordination_id,status,released_at,revision)
SELECT cid,'D',cid,cid,room,instant,'','EMERGENCY_STOP',instant,'管理员停用教室',cid,
 CASE WHEN resumed IS NULL THEN 'ACTIVE' ELSE 'RELEASED' END,resumed,
 CASE WHEN resumed IS NULL THEN 1 ELSE 2 END FROM changes WHERE cid IS NOT NULL;

WITH transitions AS (
 SELECT restriction_id AS rid,room_id AS room,starts_at AS start, NULL AS finish,
 coordination_id AS cid,1 AS rev FROM d_restrictions WHERE source_module='D' AND business_id IS NOT NULL
 UNION ALL
 SELECT restriction_id,room_id,starts_at,released_at,'resume-'||coordination_id,2
 FROM d_restrictions WHERE source_module='D' AND business_id IS NOT NULL AND released_at IS NOT NULL
), deliveries AS (
 SELECT *,cid||'-'||dest AS eid FROM transitions CROSS JOIN
 (SELECT 'M1' AS dest UNION ALL SELECT 'M2')
)
INSERT INTO d_stop_events(event_id,coordination_id,restriction_id,recipient,snapshot,updated_at)
SELECT eid,cid,rid,dest,json_object('eventId',eid,'coordinationId',cid,'restrictionId',rid,
 'recipientModule',dest,'source',json_object('module','D','businessId',rid,'resourceKey',rid),
 'roomId',room,'revision',rev,'scope','ROOM','publicReason','管理员停用教室',
 'eventType',CASE WHEN rev=1 THEN 'ESTABLISHED' ELSE 'RELEASED' END,
 'effectiveAt',start,'endAt',finish,'recordedAt',coalesce(finish,start)),coalesce(finish,start)
FROM deliveries;
