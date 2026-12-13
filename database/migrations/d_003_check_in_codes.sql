-- Owner: D; D17/D35 daily classroom check-in codes.
CREATE TABLE d_check_in_code_verifications (
    verification_ref TEXT PRIMARY KEY NOT NULL,
    room_id TEXT NOT NULL,
    reservation_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    verified_at TEXT NOT NULL,
    valid INTEGER NOT NULL CHECK(valid IN (0,1))
);
