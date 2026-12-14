-- D resources, depends on d_004. D-R02/D-R04. Legacy subjects are unknown.
ALTER TABLE d_claims ADD COLUMN subject_id TEXT;
ALTER TABLE d_claims ADD COLUMN business_id TEXT;
ALTER TABLE d_claims ADD COLUMN planned_end TEXT;
ALTER TABLE d_claims ADD COLUMN revision INTEGER NOT NULL DEFAULT 1;
CREATE INDEX d_claim_subject ON d_claims(subject_id,status);
-- Legacy d_claim_operations lacks authenticated ownership. Preserve it read-only.
CREATE TABLE d_resource_requests (
    module TEXT NOT NULL,
    request_id TEXT NOT NULL,
    action TEXT NOT NULL,
    business_id TEXT NOT NULL,
    resource_key TEXT NOT NULL,
    digest TEXT NOT NULL,
    result TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    closed_request TEXT,
    PRIMARY KEY(module,request_id)
);
CREATE UNIQUE INDEX d_closed_request ON d_resource_requests(module,closed_request);
CREATE UNIQUE INDEX d_closed_generation ON d_resource_requests(module,resource_key)
    WHERE closed_request IS NOT NULL;
