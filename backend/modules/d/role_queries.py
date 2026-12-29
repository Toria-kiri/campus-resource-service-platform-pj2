"""Administrator views of D roles, including read-only identity memberships."""

import json

from . import identity, role_catalog
from .queries import offset, page_value, room_value

# Implicit memberships come from account attributes, never a user-supplied role
# name. Their read-only version is the protected template version.
MEMBERS = """
WITH members AS (
    SELECT a.user_id, json_extract(j.value,'$.roleId') AS role_id,
           j.value AS scope, a.version
    FROM d_identity_assignments a, json_each(a.role_scopes) j
    UNION ALL
    SELECT a.user_id,r.role_id,
           json_object('roleId',r.role_id,'scope','ALL','roomIds',json('[]')),r.version
    FROM d_identity_accounts a JOIN d_identity_roles r ON r.protected=1
    WHERE (a.identity_admin=1 AND EXISTS (
        SELECT 1 FROM json_each(r.permissions) WHERE value='D_ROLE_EDIT'))
       OR (a.student_number IS NOT NULL AND EXISTS (
        SELECT 1 FROM json_each(r.permissions) WHERE value='M1_RESERVE'))
)
"""


def roles(db, keyword="", page=1, size=None):
    sql = (
        MEMBERS
        + """
        SELECT r.*, count(m.user_id) AS member_count
        FROM d_identity_roles r LEFT JOIN members m ON m.role_id=r.role_id
        WHERE instr(lower(r.name),lower(?)) OR instr(lower(r.role_id),lower(?))
        GROUP BY r.role_id ORDER BY r.role_id
    """
    )
    params = [keyword, keyword]
    if size is not None:
        sql += " LIMIT ? OFFSET ?"
        params.extend([size + 1, offset(page, size)])
    return [
        dict(identity.role_value(r), memberCount=r["member_count"])
        for r in db.execute(sql, params)
    ]


def account(row):
    kind = "STUDENT" if row["student_number"] is not None else "STAFF"
    return dict(
        userId=row["user_id"],
        displayName=row["display_name"],
        account=row["account"],
        accountType="IDENTITY_ADMIN" if row["identity_admin"] else kind,
    )


def users(db, page, size, keyword, role_id, room_id, *, members=False):
    if role_id is not None:
        identity.require_role(db, role_id)
    conditions = [
        "(instr(lower(a.account),lower(:q)) OR instr(lower(a.display_name),lower(:q)))"
    ]
    if role_id is not None:
        conditions.append("m.role_id=:rid")
    applicable_ids = []
    if room_id is not None:
        # Test the scope and role on the SAME membership, including paused roles.
        rooms = identity.room_sets(db)
        if room_id not in rooms["all"]:
            raise identity.IdentityError(404, "ROOM_NOT_FOUND", "教室不存在")
        applicable_ids = [
            r["role_id"]
            for r in db.execute("SELECT role_id,permissions FROM d_identity_roles")
            if any(
                room_id in identity.applicable(rooms, c)
                for c in json.loads(r["permissions"])
                if c not in role_catalog.SYSTEM | role_catalog.GLOBAL
            )
        ]
        conditions.append("""m.role_id IN (SELECT value FROM json_each(:applicable))
            AND (json_extract(m.scope,'$.scope')='ALL' OR
                 :room IN (SELECT value FROM json_each(m.scope,'$.roomIds')))""")
    fields = "a.user_id,a.account,a.display_name,a.student_number,a.identity_admin"
    if members:
        fields += ",m.scope,m.version"
    sql = (
        MEMBERS
        + f""" SELECT DISTINCT {fields} FROM d_identity_accounts a
        LEFT JOIN members m ON a.user_id=m.user_id
        WHERE {" AND ".join(conditions)}
        ORDER BY a.user_id LIMIT :limit OFFSET :offset"""
    )
    rows = db.execute(
        sql,
        dict(
            q=keyword,
            rid=role_id,
            room=room_id,
            applicable=json.dumps(applicable_ids),
            limit=size + 1,
            offset=offset(page, size),
        ),
    )
    result = [
        dict(
            account=account(r), assignment=json.loads(r["scope"]), version=r["version"]
        )
        if members
        else account(r)
        for r in rows
    ]
    return page_value(result, page, size)


def scope_rooms(db, role_id, page, size):
    rooms = identity.room_sets(db)
    ids = rooms["all"]
    if role_id is not None:
        codes = identity.require_role(db, role_id)["permissions"]
        ids = set().union(
            *(
                identity.applicable(rooms, c)
                for c in codes
                if c not in role_catalog.SYSTEM | role_catalog.GLOBAL
            )
        )
    result = []
    start = offset(page, size)
    for rid in sorted(ids)[start : start + size + 1]:
        row = db.execute("SELECT * FROM d_rooms WHERE room_id=?", (rid,)).fetchone()
        value = room_value(db, row)
        result.append({k: value[k] for k in ("roomId", "name", "purposes", "disabled")})
    return page_value(result, page, size)
