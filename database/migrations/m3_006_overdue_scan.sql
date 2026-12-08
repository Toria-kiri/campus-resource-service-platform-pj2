-- M3-R15/R24. Retain the original deadline and observation for every existing escalation.
ALTER TABLE m3_overdue_stages ADD COLUMN worker_id TEXT;
ALTER TABLE m3_overdue_stages ADD COLUMN reason TEXT NOT NULL DEFAULT 'STAGE_DEADLINE_REACHED';
CREATE INDEX m3_open_order_deadlines ON m3_work_orders(json_extract(document,'$.deadlineAt'))
    WHERE status IN ('SUBMITTED','ASSIGNED','IN_PROGRESS','PENDING_ACCEPTANCE');
