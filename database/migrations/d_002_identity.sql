-- D identity and RBAC (D-ID, D-01, A09/A13); follows d_001_foundation.sql.
CREATE TABLE d_identity_accounts (
    user_id TEXT PRIMARY KEY,
    account TEXT NOT NULL UNIQUE,
    student_number TEXT UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    email TEXT NOT NULL,
    registered_email TEXT,
    email_version INTEGER NOT NULL DEFAULT 1,
    identity_admin INTEGER NOT NULL DEFAULT 0 CHECK (identity_admin IN (0, 1)),
    registration_key TEXT
);
CREATE TABLE d_identity_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES d_identity_accounts(user_id),
    request_key TEXT NOT NULL,
    nonce TEXT NOT NULL,
    proof_key TEXT NOT NULL,
    issued_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    logout_key TEXT,
    UNIQUE (user_id, request_key)
);
CREATE TABLE d_identity_roles (
    role_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    permissions TEXT NOT NULL,
    version INTEGER NOT NULL
);
CREATE TABLE d_identity_assignments (
    user_id TEXT PRIMARY KEY REFERENCES d_identity_accounts(user_id),
    role_ids TEXT NOT NULL,
    version INTEGER NOT NULL
);
CREATE TABLE d_identity_grants (
    grant_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES d_identity_accounts(user_id),
    permissions TEXT NOT NULL,
    room_ids TEXT NOT NULL,
    version INTEGER NOT NULL
);
CREATE INDEX d_identity_grants_user ON d_identity_grants(user_id);
CREATE TABLE d_identity_changes (
    actor_id TEXT NOT NULL REFERENCES d_identity_accounts(user_id),
    action TEXT NOT NULL,
    target_id TEXT NOT NULL,
    request_key TEXT NOT NULL,
    input_digest TEXT NOT NULL,
    before_value TEXT,
    after_value TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (actor_id, action, target_id, request_key)
);
