-- D-ID / D-01, D-R08. Requires d_002_identity.sql.
ALTER TABLE d_id_users ADD COLUMN display_name TEXT;

CREATE TABLE d_id_roles (
    role_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    permissions TEXT NOT NULL,
    version INTEGER NOT NULL CHECK(version >= 1)
);

CREATE TABLE d_id_role_assignments (
    user_id TEXT PRIMARY KEY REFERENCES d_id_users(user_id),
    version INTEGER NOT NULL CHECK(version >= 1)
);

CREATE TABLE d_id_user_roles (
    user_id TEXT NOT NULL REFERENCES d_id_role_assignments(user_id),
    role_id TEXT NOT NULL REFERENCES d_id_roles(role_id),
    PRIMARY KEY (user_id, role_id)
);

CREATE TABLE d_id_grants (
    grant_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES d_id_users(user_id),
    permissions TEXT NOT NULL,
    rooms TEXT NOT NULL,
    version INTEGER NOT NULL CHECK(version >= 1)
);
CREATE INDEX d_id_grants_user ON d_id_grants(user_id);

CREATE TABLE d_id_commands (
    actor_id TEXT NOT NULL REFERENCES d_id_users(user_id),
    operation TEXT NOT NULL,
    request_key TEXT NOT NULL,
    request_digest TEXT NOT NULL,
    response TEXT NOT NULL,
    PRIMARY KEY (actor_id, operation, request_key)
);

CREATE TABLE d_id_audit_pending (
    audit_id INTEGER PRIMARY KEY,
    actor_id TEXT NOT NULL REFERENCES d_id_users(user_id),
    action TEXT NOT NULL,
    target_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    before_summary TEXT NOT NULL,
    after_summary TEXT NOT NULL,
    occurred_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
