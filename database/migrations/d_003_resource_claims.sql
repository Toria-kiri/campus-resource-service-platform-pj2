-- D07-D14 durable resource claims and idempotent operations.
CREATE TABLE d_resource_claims (
 claim_id TEXT PRIMARY KEY, source TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('PERSONAL','WHOLE_ROOM')),
 room_id TEXT NOT NULL, seat_id TEXT, subject_id TEXT, planned_start_at TEXT NOT NULL, planned_end_at TEXT NOT NULL,
 effective_start_at TEXT NOT NULL, effective_end_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ACTIVE', revision INTEGER NOT NULL DEFAULT 1,
 UNIQUE(source, claim_id)
);
CREATE INDEX d_claim_overlap ON d_resource_claims(room_id, effective_start_at, effective_end_at, status);
CREATE TABLE d_resource_operations (operation_id TEXT PRIMARY KEY, idempotency_key TEXT NOT NULL UNIQUE, request_hash TEXT NOT NULL, status TEXT NOT NULL, result_json TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE d_restrictions (restriction_id TEXT PRIMARY KEY, source TEXT NOT NULL, room_id TEXT NOT NULL, scope TEXT NOT NULL CHECK(scope IN ('ROOM','SEAT')), seat_id TEXT, kind TEXT NOT NULL, effective_at TEXT NOT NULL, end_at TEXT, created_at TEXT NOT NULL, released_at TEXT, public_reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ESTABLISHED', revision INTEGER NOT NULL DEFAULT 1, coordination_id TEXT);
CREATE INDEX d_restriction_scope ON d_restrictions(room_id, scope, seat_id, effective_at, end_at, status);
CREATE TABLE d_maintenance_notices (notice_id TEXT PRIMARY KEY, source TEXT NOT NULL, room_id TEXT NOT NULL, public_reason TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, version INTEGER NOT NULL DEFAULT 1);
