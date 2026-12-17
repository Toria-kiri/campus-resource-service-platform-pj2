-- M3-R24 / D20. Requires m3_007. Persist sanitized event in the order transaction.
CREATE TABLE m3_public_audit (
    correlation_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES m3_work_orders(id),
    event TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'PENDING' CHECK(state IN ('PENDING','RECORDED','FAILED')),
    audit_id TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    available_at INTEGER NOT NULL DEFAULT 0,
    last_status INTEGER
);
CREATE INDEX m3_public_audit_due ON m3_public_audit(state, available_at);
