-- M3-FLOW / D18. Requires m3_006. No historical backfill, email address or raw form.
CREATE TABLE m3_repair_mail (
    order_id TEXT NOT NULL REFERENCES m3_work_orders(id),
    version INTEGER NOT NULL,
    event TEXT NOT NULL CHECK (event IN ('ASSIGN','RETURN','START','REVIEW','REJECT','COMPLETE')),
    round INTEGER NOT NULL,
    recipient TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        state IN ('PENDING','SKIPPED','DELIVERED','FAILED','DELIVERY_UNKNOWN')
    ),
    notification_id TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    available_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (order_id, version)
);
CREATE INDEX m3_repair_mail_due ON m3_repair_mail(state, available_at);
