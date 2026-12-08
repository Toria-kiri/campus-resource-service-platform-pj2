-- SQLite, M3 only. M3-F01/F02, R04/R05. No other module dependencies.
CREATE TABLE m3_work_orders (
    id TEXT PRIMARY KEY NOT NULL,
    reporter TEXT NOT NULL,
    room TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    document TEXT NOT NULL
);
CREATE INDEX m3_orders_by_reporter ON m3_work_orders(reporter, created_at DESC, id DESC);
CREATE TABLE m3_create_requests (
    actor TEXT NOT NULL,
    request_key TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    order_id TEXT NOT NULL REFERENCES m3_work_orders(id),
    original_result TEXT NOT NULL,
    PRIMARY KEY(actor, request_key)
);
