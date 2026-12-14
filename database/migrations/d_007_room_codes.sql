-- D-R06 / D17 / D35. Depends on d_006. Never persist submitted codes or tokens.
CREATE TABLE d_code_days (
    day TEXT PRIMARY KEY NOT NULL,
    seed BLOB NOT NULL CHECK(length(seed)=32)
);
CREATE TABLE d_code_checks (
    key_hash TEXT PRIMARY KEY NOT NULL,
    day TEXT NOT NULL REFERENCES d_code_days(day),
    fingerprint TEXT NOT NULL,
    valid INTEGER NOT NULL CHECK(valid IN (0,1)),
    verified_at TEXT NOT NULL,
    ref TEXT NOT NULL UNIQUE
);
