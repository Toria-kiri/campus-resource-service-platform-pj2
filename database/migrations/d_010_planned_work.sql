-- Preserve the approved cutoff once an opened plan becomes an open-ended safety hold.
ALTER TABLE d_restrictions ADD COLUMN planned_end_at TEXT;
ALTER TABLE d_restrictions ADD COLUMN started_at TEXT;
