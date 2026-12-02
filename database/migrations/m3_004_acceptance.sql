-- M3-R08/R09/R10/R12/R20. Requires M3 003. Keyed by the acceptance receipt.
CREATE TABLE m3_acceptance_cleanup (
    actor TEXT NOT NULL,
    request_key TEXT NOT NULL,
    order_id TEXT NOT NULL REFERENCES m3_work_orders(id),
    round INTEGER NOT NULL,
    source_keys TEXT NOT NULL,
    accepted_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    safety_ref TEXT,
    delegation TEXT,
    state TEXT NOT NULL,
    error TEXT,
    PRIMARY KEY(actor,request_key),
    FOREIGN KEY(actor,request_key) REFERENCES m3_request_receipts(actor,request_key)
);
CREATE INDEX m3_acceptance_pending ON m3_acceptance_cleanup(state,updated_at);
CREATE TABLE m3_release_jobs (
    d_request TEXT PRIMARY KEY NOT NULL,
    actor TEXT NOT NULL,
    request_key TEXT NOT NULL,
    source_key TEXT NOT NULL,
    path TEXT NOT NULL,
    payload TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    state TEXT NOT NULL,
    UNIQUE(actor,request_key,source_key),
    FOREIGN KEY(actor,request_key) REFERENCES m3_acceptance_cleanup(actor,request_key)
);
