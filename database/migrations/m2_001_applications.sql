-- M2-FLOW business state only. No foreign keys into D or other module files.
CREATE TABLE m2_applications (
    application_id TEXT PRIMARY KEY,
    applicant_id TEXT NOT NULL,
    room_id TEXT NOT NULL,
    use_date TEXT NOT NULL,
    status TEXT NOT NULL,
    snapshot TEXT NOT NULL
);
CREATE INDEX m2_by_applicant ON m2_applications(applicant_id,use_date,application_id);
CREATE INDEX m2_by_room ON m2_applications(room_id,status,use_date,application_id);
CREATE TABLE m2_requests (
    request_id TEXT PRIMARY KEY,
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    request_key TEXT NOT NULL,
    input_digest TEXT NOT NULL,
    application_id TEXT NOT NULL REFERENCES m2_applications(application_id),
    operation_status TEXT NOT NULL,
    resource_command TEXT,
    error TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE(actor_id,action,target,request_key)
);
CREATE INDEX m2_pending_requests ON m2_requests(operation_status,updated_at);
CREATE TABLE m2_history (
    sequence INTEGER PRIMARY KEY,
    application_id TEXT NOT NULL REFERENCES m2_applications(application_id),
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    previous_status TEXT,
    next_status TEXT NOT NULL
);
CREATE TABLE m2_mail_audit_outbox (
    event_id TEXT PRIMARY KEY,
    endpoint TEXT NOT NULL,
    payload TEXT NOT NULL
);
CREATE TABLE m2_restriction_events (
    event_id TEXT PRIMARY KEY,
    request_key TEXT NOT NULL UNIQUE,
    snapshot TEXT NOT NULL,
    status TEXT NOT NULL,
    received_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
