-- D-ID / D-01, D-R08. Requires d_001_foundation.sql.
CREATE TABLE d_id_users (
    user_id TEXT PRIMARY KEY,
    account TEXT NOT NULL UNIQUE,
    student_number TEXT UNIQUE,
    email TEXT NOT NULL,
    email_version INTEGER NOT NULL DEFAULT 1 CHECK(email_version >= 1),
    password_salt BLOB NOT NULL,
    password_hash BLOB NOT NULL,
    registration_key TEXT UNIQUE,
    registration_email TEXT
);

CREATE TABLE d_id_sessions (
    token_digest BLOB PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES d_id_users(user_id),
    login_key TEXT NOT NULL,
    login_nonce BLOB NOT NULL,
    expires_at INTEGER NOT NULL,
    logout_key TEXT,
    UNIQUE(user_id, login_key)
);
