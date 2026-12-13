-- D07-D09/D13-D14 durable resource claims and restrictions
CREATE TABLE d_claims (
 claim_id TEXT PRIMARY KEY, source_module TEXT NOT NULL, source_id TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('PERSONAL','WHOLE_ROOM')), room_id TEXT NOT NULL,
 seat_id TEXT, starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ACTIVE',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, released_at TEXT,
 UNIQUE(source_module, source_id)
);
CREATE INDEX d_claims_lookup ON d_claims(room_id, starts_at, ends_at, status);
CREATE TABLE d_claim_operations (operation_key TEXT PRIMARY KEY, input_digest TEXT NOT NULL, claim_id TEXT, result TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE d_restrictions (restriction_id TEXT PRIMARY KEY, source_module TEXT NOT NULL, source_id TEXT NOT NULL, room_id TEXT, seat_id TEXT, starts_at TEXT NOT NULL, ends_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'ACTIVE', UNIQUE(source_module,source_id));
