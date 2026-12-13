-- D07-D14 durable resource claims and idempotent operations.
CREATE TABLE d_resource_claims (
 claim_id TEXT PRIMARY KEY, source TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('PERSONAL','WHOLE_ROOM')),
 room_id TEXT NOT NULL, seat_id TEXT, subject_id TEXT, planned_start_at TEXT NOT NULL, planned_end_at TEXT NOT NULL,
 effective_start_at TEXT NOT NULL, effective_end_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ACTIVE', revision INTEGER NOT NULL DEFAULT 1,
 UNIQUE(source, claim_id)
);
CREATE INDEX d_claim_overlap ON d_resource_claims(room_id, effective_start_at, effective_end_at, status);
CREATE TABLE d_resource_operations (operation_id TEXT PRIMARY KEY, idempotency_key TEXT NOT NULL UNIQUE, request_hash TEXT NOT NULL, status TEXT NOT NULL, result_json TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
