-- M1-R14/R15/R24/R29. Durable reminders and notification handoff.
CREATE TABLE m1_background_events (
    event_key TEXT PRIMARY KEY NOT NULL,
    reservation_id TEXT NOT NULL REFERENCES m1_reservations(reservation_id),
    actor TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('BEFORE_START','UNCHECKED_REMINDER','NO_SHOW','SYSTEM_CANCELLED')),
    state TEXT NOT NULL CHECK(state IN ('PENDING','SENT','UNKNOWN','FAILED')),
    created TEXT NOT NULL,
    updated TEXT NOT NULL,
    error TEXT
);
CREATE INDEX m1_background_due ON m1_background_events(state, updated);
