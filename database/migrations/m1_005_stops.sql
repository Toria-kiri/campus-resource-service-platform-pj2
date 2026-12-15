-- M114/M115, R20-R22. Depends on m1_004_background.sql.
CREATE TABLE m1_stops (
    event_id TEXT PRIMARY KEY NOT NULL,
    snapshot TEXT NOT NULL,
    received TEXT NOT NULL,
    updated TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('PROCESSING','COMPLETED'))
);
CREATE TABLE m1_stop_keys (
    request_key TEXT PRIMARY KEY NOT NULL,
    event_id TEXT NOT NULL REFERENCES m1_stops(event_id)
);
CREATE TABLE m1_stop_targets (
    event_id TEXT NOT NULL REFERENCES m1_stops(event_id),
    reservation_id TEXT NOT NULL REFERENCES m1_requests(reservation_id),
    cut TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0 CHECK(done IN (0,1)),
    PRIMARY KEY(event_id,reservation_id)
);
CREATE INDEX m1_stop_pending ON m1_stop_targets(reservation_id) WHERE done=0;
