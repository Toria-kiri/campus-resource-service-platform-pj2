-- Owner: D configuration changes and audit evidence (D40/D41/D43).
CREATE TABLE d_configuration_changes (
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    target_id TEXT NOT NULL,
    request_key TEXT NOT NULL,
    input_digest TEXT NOT NULL,
    before_value TEXT,
    after_value TEXT NOT NULL,
    reason TEXT NOT NULL,
    audit_status TEXT NOT NULL DEFAULT 'PENDING_AUDIT',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(actor_id, action, target_id, request_key)
);
