-- M1-R11..13, R16, R23. Depends on m1_001_reservations.sql.
CREATE TABLE m1_actions (
    actor TEXT NOT NULL,
    request_id TEXT NOT NULL,
    reservation_id TEXT NOT NULL REFERENCES m1_reservations(reservation_id),
    action TEXT NOT NULL CHECK(action IN ('M107','M108','M109')),
    fingerprint TEXT NOT NULL,
    version INTEGER NOT NULL,
    d_key TEXT UNIQUE NOT NULL,
    revision INTEGER NOT NULL,
    accepted TEXT NOT NULL,
    updated TEXT NOT NULL,
    phase TEXT NOT NULL CHECK(phase IN ('UNKNOWN','FAILED','SUCCEEDED')),
    failure INTEGER,
    message TEXT,
    PRIMARY KEY(actor,request_id)
);
CREATE UNIQUE INDEX m1_one_pending_action ON m1_actions(reservation_id)
    WHERE phase='UNKNOWN';
