-- M3-F03/F04/F05, R05/R06/R07/R11. Requires m3_001_intake.
ALTER TABLE m3_create_requests RENAME TO m3_request_receipts;
CREATE TABLE m3_dispatch_events (
    order_id TEXT NOT NULL REFERENCES m3_work_orders(id),
    version INTEGER NOT NULL,
    operation TEXT NOT NULL,
    actor TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    round INTEGER NOT NULL,
    command TEXT NOT NULL,
    previous_worker TEXT,
    PRIMARY KEY(order_id, version)
);
CREATE TABLE m3_overdue_stages (
    order_id TEXT NOT NULL REFERENCES m3_work_orders(id),
    phase TEXT NOT NULL,
    round INTEGER NOT NULL,
    deadline_at TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    PRIMARY KEY(order_id, phase, round)
);
