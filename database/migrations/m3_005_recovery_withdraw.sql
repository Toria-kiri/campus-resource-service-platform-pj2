-- M3-R17/R20/R22. Extends existing M313 receipts without rewriting their history.
ALTER TABLE m3_acceptance_cleanup ADD COLUMN operation_type TEXT NOT NULL DEFAULT 'M313';
ALTER TABLE m3_acceptance_cleanup ADD COLUMN withdraw_source TEXT;
ALTER TABLE m3_acceptance_cleanup ADD COLUMN plan_start TEXT;
ALTER TABLE m3_release_jobs ADD COLUMN close_result TEXT;
CREATE INDEX m3_withdraw_source ON m3_acceptance_cleanup(withdraw_source,state);
