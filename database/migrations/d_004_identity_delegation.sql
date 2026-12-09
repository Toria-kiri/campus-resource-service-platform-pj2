-- D-ID / D-01 D02. Requires d_003_identity_authorization.sql.
CREATE TABLE d_id_delegations (
    ref_digest BLOB PRIMARY KEY,
    session_digest BLOB NOT NULL REFERENCES d_id_sessions(token_digest),
    service TEXT NOT NULL CHECK(service IN ('M1','M2','M3')),
    action TEXT NOT NULL,
    room_id TEXT NOT NULL REFERENCES d_rooms(room_id),
    expires_at INTEGER NOT NULL
);

CREATE TABLE d_id_service_checks (
    service TEXT NOT NULL CHECK(service IN ('M1','M2','M3')),
    request_key TEXT NOT NULL,
    request_digest TEXT NOT NULL,
    PRIMARY KEY (service, request_key)
);
