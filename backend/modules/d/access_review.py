"""Administrator-only review of permission changes. No access to business audits."""

import json

from . import audit, role_catalog
from .queries import offset, page_value


def safe(value):
    return (
        value
        if len(value) <= 160 and not audit.PRIVATE.search(value)
        else "已隐藏敏感或过长的内容"
    )


def describe(value, roles):
    if not value:
        return []
    lines = []
    if "name" in value:
        lines.extend(
            [safe(value["name"]), "启用" if value.get("enabled", True) else "停用"]
        )
        if value.get("description"):
            lines.append(safe(value["description"]))
    for p in value.get("permissions", []):
        lines.append(
            role_catalog.LABELS.get(p, role_catalog.LEGACY.get(p, audit.safe_id(p)))
        )
    if value.get("roomIds"):
        lines.append("教室 " + "、".join(map(audit.safe_id, value["roomIds"])))
    for s in value.get("roleScopes", []) or []:
        rooms = (
            "全部适用教室"
            if s["scope"] == "ALL"
            else "、".join(map(audit.safe_id, s["roomIds"]))
        )
        lines.append(roles.get(s["roleId"], audit.safe_id(s["roleId"])) + " · " + rooms)
    if "roleScopes" not in value:
        lines.extend(
            roles.get(r, audit.safe_id(r)) + " · 全部适用教室"
            for r in value.get("roleIds", [])
        )
    return lines


def changes(db, page, size, kind, keyword, subject, start, end):
    # Only committed identity mutations. Exclude email and all business records.
    sql = """SELECT c.rowid AS seq,c.action,c.target_id,c.before_value,c.after_value,c.reason,
    datetime(c.created_at,'+8 hours') AS local_time,a.display_name AS actor,
    u.display_name AS subject FROM d_identity_changes c
    JOIN d_identity_accounts a ON a.user_id=c.actor_id
    LEFT JOIN d_identity_accounts u ON u.user_id=CASE WHEN c.action='assignment'
    THEN c.target_id WHEN c.action='grant' THEN json_extract(c.after_value,'$.subjectId') END
    WHERE c.action IN ('role','grant','assignment')"""
    params = []
    for clause, value in [
        ("c.action=?", kind),
        ("u.user_id=?", subject),
        ("date(c.created_at,'+8 hours')>=?", start),
        ("date(c.created_at,'+8 hours')<=?", end),
    ]:
        if value:
            sql += " AND " + clause
            params.append(str(value))
    if keyword:
        sql += " AND (instr(lower(u.account),lower(?)) OR instr(lower(u.display_name),lower(?)))"
        params.extend([keyword, keyword])
    sql += " ORDER BY c.created_at DESC,c.rowid DESC LIMIT ? OFFSET ?"

    def names_at(seq, values):
        # A later rename must not relabel an earlier assignment.
        names = {}
        for value in values:
            for rid in (value or {}).get("roleIds", []):
                row = db.execute(
                    """SELECT json_extract(after_value,'$.name') FROM d_identity_changes
                    WHERE action='role' AND target_id=? AND rowid<=?
                    ORDER BY rowid DESC LIMIT 1""",
                    (rid, seq),
                ).fetchone()
                if not row:
                    row = db.execute(
                        """SELECT json_extract(before_value,'$.name')
                    FROM d_identity_changes WHERE action='role' AND target_id=? AND rowid>?
                    ORDER BY rowid LIMIT 1""",
                        (rid, seq),
                    ).fetchone()
                if not row:
                    row = db.execute(
                        "SELECT name FROM d_identity_roles WHERE role_id=?", (rid,)
                    ).fetchone()
                if row and row[0]:
                    names[rid] = safe(row[0])
        return names

    rows = []
    for row in db.execute(sql, params + [size + 1, offset(page, size)]):
        after = json.loads(row["after_value"])
        before = json.loads(row["before_value"] or "null")
        roles = names_at(row["seq"], (before, after))
        rows.append(
            dict(
                action=row["action"],
                actor=safe(row["actor"]),
                target=safe(row["subject"] or after.get("name", "未知对象")),
                occurredAt=row["local_time"].replace(" ", "T") + "+08:00",
                result="SUCCEEDED",
                reason=safe(row["reason"]),
                before=describe(before, roles),
                after=describe(after, roles),
            )
        )
    return page_value(rows, page, size)


def permissions(sources):
    result = set()
    for entry in sources:
        for room in entry["roomIds"] or [""]:
            result.add((entry["permission"], room))
    return result


def lines(items):
    grouped = {}
    for action, room in sorted(items):
        grouped.setdefault(action, [])
        if room:
            grouped[action].append(room)
    return [dict(permission=k, roomIds=v) for k, v in grouped.items()]


def impact(db, actor, action, target, fields, change):
    # Imported here to keep the mutation functions as the single source of rules.
    from . import identity

    if action == "role":
        ids = [
            r[0]
            for r in db.execute(
                """SELECT DISTINCT a.user_id FROM d_identity_assignments a,
        json_each(a.role_ids) j WHERE j.value=? ORDER BY a.user_id""",
                (target,),
            )
        ]
    else:
        ids = [fields["subjectId"]]
        if actor in ids:
            raise identity.forbidden()
    accounts = [identity.require_account(db, uid) for uid in ids]

    def snapshot():
        return [identity.effective_access(db, a)["sources"] for a in accounts]

    original = snapshot()
    db.execute("SAVEPOINT review")
    try:
        before, after = change(db, target, fields)
        if action == "grant" and (
            not before
            or any(
                not set(after[k]) <= set(before[k]) for k in ("permissions", "roomIds")
            )
        ):
            raise identity.forbidden()
        proposed = snapshot()
    finally:
        db.execute("ROLLBACK TO review")
        db.execute("RELEASE review")
    members = []
    for account, old, new in zip(accounts, original, proposed, strict=True):
        left, right = permissions(old), permissions(new)
        members.append(
            dict(
                name=account["display_name"],
                account=account["account"],
                added=lines(right - left),
                removed=lines(left - right),
                retained=lines(left & right),
            )
        )
    roles = {
        r[0]: safe(r[1])
        for r in db.execute("SELECT role_id,name FROM d_identity_roles")
    }
    token = identity.digest(
        identity.encode(
            [
                actor,
                action,
                target,
                fields,
                ids,
                before,
                after,
                original,
                proposed,
                describe(before, roles),
                describe(after, roles),
            ]
        )
    )
    return dict(
        previewHash=token,
        members=members,
        before=describe(before, roles),
        after=describe(after, roles),
    )
