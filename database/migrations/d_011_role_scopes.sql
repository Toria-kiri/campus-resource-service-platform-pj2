-- RBAC-01 / D-01, D46-D48. D identity (M2), after d_010.
-- Keep the original role list and version. Materialize legacy ALL explicitly.
ALTER TABLE d_identity_roles ADD COLUMN description TEXT NOT NULL DEFAULT '';
ALTER TABLE d_identity_roles ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1
    CHECK (enabled IN (0, 1));
ALTER TABLE d_identity_roles ADD COLUMN protected INTEGER NOT NULL DEFAULT 0
    CHECK (protected IN (0, 1));
ALTER TABLE d_identity_assignments ADD COLUMN role_scopes TEXT NOT NULL DEFAULT '[]'
    CHECK (json_valid(role_scopes) AND json_type(role_scopes) = 'array');

-- Reject broken historical assignments rather than silently losing a member.
CREATE TEMP TABLE rbac_validation (valid INTEGER NOT NULL CHECK (valid = 1));
INSERT INTO rbac_validation(valid)
SELECT json_type(role_ids) = 'array'
    AND json_array_length(role_ids) = (
        SELECT count(DISTINCT r.role_id)
        FROM json_each(a.role_ids) AS j
        JOIN d_identity_roles AS r ON r.role_id = j.value
        WHERE j.type = 'text'
    )
FROM d_identity_assignments AS a;
DROP TABLE temp.rbac_validation;
UPDATE d_identity_assignments AS a
SET role_scopes = (
    SELECT json_group_array(json_object('roleId', value, 'scope', 'ALL', 'roomIds', json('[]')))
    FROM json_each(a.role_ids)
);
