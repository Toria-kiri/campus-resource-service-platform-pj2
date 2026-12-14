-- M1-F06 / R15 / R22 / R25 / R26. Depends on m1_002_actions.
CREATE INDEX m1_actor_history ON m1_requests(actor, starts DESC, reservation_id);
CREATE INDEX m1_room_history ON m1_requests(room, starts DESC, reservation_id);
CREATE TABLE m1_violation_corrections (
    reservation_id TEXT PRIMARY KEY NOT NULL REFERENCES m1_reservations(reservation_id),
    corrected_at TEXT NOT NULL,
    corrected_by TEXT NOT NULL CHECK(length(trim(corrected_by))>0),
    reason TEXT NOT NULL CHECK(length(trim(reason))>0)
);
-- Only the monthly cleanup worker can attest completion, never infer it from an empty page.
CREATE TABLE m1_month_cleanup (
    actor TEXT NOT NULL,
    month TEXT NOT NULL,
    progress TEXT NOT NULL CHECK(progress IN ('PROCESSING','COMPLETED')),
    PRIMARY KEY(actor, month)
);
