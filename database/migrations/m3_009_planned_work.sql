-- Pending D50/D51 commands are durable and scoped to the original M3 request.
CREATE TABLE m3_plan_commands (
    actor TEXT NOT NULL,
    request_key TEXT NOT NULL,
    order_id TEXT NOT NULL REFERENCES m3_work_orders(id),
    operation_type TEXT NOT NULL,
    d_request TEXT NOT NULL UNIQUE,
    path TEXT NOT NULL,
    payload TEXT,
    targets TEXT NOT NULL,
    event TEXT NOT NULL,
    state TEXT NOT NULL,
    error TEXT,
    updated_at TEXT NOT NULL,
    lease_until REAL NOT NULL DEFAULT 0,
    PRIMARY KEY(actor, request_key),
    FOREIGN KEY(actor, request_key) REFERENCES m3_request_receipts(actor, request_key)
);
CREATE UNIQUE INDEX m3_plan_one_pending ON m3_plan_commands(order_id)
WHERE state IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN');
