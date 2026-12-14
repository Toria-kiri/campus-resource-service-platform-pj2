-- M1-CORE / M1-R03,R10,R15. First M1 migration. No D data or credentials.
CREATE TABLE m1_requests (
    actor TEXT NOT NULL,
    request_id TEXT NOT NULL,
    reservation_id TEXT NOT NULL UNIQUE,
    create_id TEXT NOT NULL UNIQUE,
    close_id TEXT NOT NULL UNIQUE,
    room TEXT NOT NULL,
    seat TEXT NOT NULL,
    starts TEXT NOT NULL,
    ends TEXT NOT NULL,
    created TEXT NOT NULL,
    updated TEXT NOT NULL,
    phase TEXT NOT NULL CHECK(phase IN ('SENDING','UNKNOWN','CLOSING','FAILED','SUCCEEDED')),
    failure INTEGER,
    message TEXT,
    PRIMARY KEY(actor, request_id)
);
CREATE INDEX m1_pending ON m1_requests(phase,updated);
CREATE TABLE m1_reservations (
    reservation_id TEXT PRIMARY KEY NOT NULL REFERENCES m1_requests(reservation_id),
    claim_id TEXT NOT NULL UNIQUE,
    revision INTEGER NOT NULL,
    status TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    checked_in TEXT,
    actual_end TEXT,
    cancel_reason TEXT
);
