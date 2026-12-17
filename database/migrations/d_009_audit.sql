-- D-03 / A13. Requires d_008. Keep verified authorization facts, never session proofs.
CREATE TABLE d_audit_authorizations (
    module TEXT NOT NULL,
    event_hash TEXT NOT NULL,
    actor_id TEXT NOT NULL REFERENCES d_identity_accounts(user_id),
    permission TEXT NOT NULL,
    room_id TEXT NOT NULL REFERENCES d_rooms(room_id),
    PRIMARY KEY(module, event_hash)
);
CREATE TABLE d_audit_events (
    audit_id TEXT PRIMARY KEY,
    module TEXT NOT NULL,
    actor_id TEXT NOT NULL REFERENCES d_identity_accounts(user_id),
    room_id TEXT REFERENCES d_rooms(room_id),
    correlation_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL,
    record TEXT NOT NULL,
    UNIQUE(module, request_hash),
    UNIQUE(module, correlation_id)
);
CREATE INDEX d_audit_scope ON d_audit_events(room_id);
