-- M3-R16–R18/R22/R23. Each row owns one resource generation and its original D call.
CREATE TABLE m3_resource_operations (
    d_request TEXT PRIMARY KEY NOT NULL,
    actor TEXT NOT NULL,
    request_key TEXT NOT NULL,
    order_id TEXT NOT NULL REFERENCES m3_work_orders(id),
    request_body TEXT NOT NULL,
    resource_key TEXT NOT NULL UNIQUE,
    confirmed_at TEXT NOT NULL,
    discovered_at TEXT,
    state TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    http_status INTEGER NOT NULL,
    d_result TEXT,
    lease_until REAL NOT NULL DEFAULT 0,
    lease_owner TEXT,
    UNIQUE(actor, request_key),
    FOREIGN KEY(actor, request_key) REFERENCES m3_request_receipts(actor, request_key)
);
CREATE INDEX m3_resource_pending ON m3_resource_operations(state, lease_until, updated_at);
CREATE INDEX m3_receipts_by_key ON m3_request_receipts(request_key);
