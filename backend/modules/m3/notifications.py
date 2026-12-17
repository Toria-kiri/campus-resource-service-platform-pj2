"""Hand off committed repair events to D18, independently of resource recovery."""

import json
import sqlite3
import time
from contextlib import closing

import httpx

# Only public, fixed text goes to D. Neither faults nor internal reasons are forwarded.
TITLES = {
    "ASSIGN": "有新的维修任务",
    "RETURN": "维修任务需返修",
    "START": "报修工单已开始维修",
    "REVIEW": "维修已提交验收",
    "REJECT": "报修工单已驳回",
    "COMPLETE": "报修工单已完成",
}
WORKER_EVENTS = {"ASSIGN", "RETURN"}
EVENTS = {"M307": "REJECT", "M309": "ASSIGN", "M310": "START", "M312": "REVIEW"}


def enqueue(db, order, event):
    oid = order["workOrderId"]
    if event in WORKER_EVENTS:
        recipient = order["workerId"]
    else:
        recipient = db.execute(
            "SELECT reporter FROM m3_work_orders WHERE id=?", (oid,)
        ).fetchone()[0]
    db.execute(
        """INSERT INTO m3_repair_mail(order_id,version,event,round,recipient)
           VALUES (?,?,?,?,?)""",
        (oid, order["version"], event, order["round"], recipient),
    )


def applicable(db, row):
    order = json.loads(row["document"])
    if row["round"] != order["round"]:
        return False
    event = row["event"]
    if event in WORKER_EVENTS:
        if order.get("workerId") != row["recipient"] or order["status"] not in (
            "ASSIGNED",
            "IN_PROGRESS",
        ):
            return False
        # Reassignment to the same person later must not revive the first message.
        return not db.execute(
            """SELECT 1 FROM m3_dispatch_events WHERE order_id=? AND version>?
               AND operation IN ('M309','M310') LIMIT 1""",
            (row["order_id"], row["version"]),
        ).fetchone()
    return (
        order["status"]
        == {
            "START": "IN_PROGRESS",
            "REVIEW": "PENDING_ACCEPTANCE",
            "REJECT": "REJECTED",
            "COMPLETE": "COMPLETED",
        }[event]
    )


def claim(store):
    """Return (event, should_send). A skipped row still counts as work."""
    now = int(time.time())
    with closing(store.connect()) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT m.*, w.document FROM m3_repair_mail m
               JOIN m3_work_orders w ON w.id=m.order_id
               WHERE m.state='PENDING' AND m.available_at<=?
               ORDER BY m.available_at, m.rowid LIMIT 1""",
            (now,),
        ).fetchone()
        if row is None:
            return None, False
        if not applicable(db, row):
            db.execute(
                "UPDATE m3_repair_mail SET state=? WHERE order_id=? AND version=?",
                (
                    "DELIVERY_UNKNOWN" if row["attempts"] else "SKIPPED",
                    row["order_id"],
                    row["version"],
                ),
            )
            return row, False
        # Commit the lease before HTTP. A crash can resume with the same D event key.
        db.execute(
            """UPDATE m3_repair_mail SET attempts=attempts+1, available_at=?
               WHERE order_id=? AND version=?""",
            (now + 30, row["order_id"], row["version"]),
        )
        return row, True


def handoff(http, token, row):
    event, oid = row["event"], row["order_id"]
    key = f"m3-mail-{oid}-{row['version']}"
    title = TITLES[event]
    destination = "维修工作台" if event in WORKER_EVENTS else "我的报修"
    body = {
        "eventKey": key,
        "recipientId": row["recipient"],
        "businessModule": "M3",
        "businessId": oid,
        "kind": "REPAIR_ASSIGNED" if event == "ASSIGN" else "REPAIR_STATUS_CHANGED",
        "title": title,
        "content": f"{title}。工单编号 {oid}，请登录校园服务，在「{destination}」查看详情。",
    }
    response = http.post(
        "/service/v1/d/notifications",
        json=body,
        headers={"Authorization": "Bearer " + token, "Idempotency-Key": key},
    )
    if response.status_code in (400, 401, 403, 404, 409, 422):
        return "FAILED", None
    if response.status_code != 201:
        raise ValueError
    result = response.json()
    if not isinstance(result, dict) or result.get("eventKey") != key:
        raise ValueError
    status, nid = result.get("status"), result.get("notificationId")
    channels = result.get("channels")
    if (
        not isinstance(nid, str)
        or not nid
        or status not in ("DELIVERED", "FAILED", "DELIVERY_UNKNOWN")
    ):
        raise ValueError
    if (
        not isinstance(channels, list)
        or len(channels) != 1
        or not isinstance(channels[0], dict)
        or channels[0].get("channel") != "EMAIL"
        or channels[0].get("status")
        != ("ACCEPTED" if status == "DELIVERED" else status)
    ):
        raise ValueError
    return status, nid


def send_next(store, http, token):
    row, should_send = claim(store)
    if not should_send:
        return row is not None
    try:
        status, nid = handoff(http, token, row)
    except (httpx.HTTPError, ValueError):
        # One same-key reconciliation after transport loss, never resend a known failure.
        if row["attempts"] == 0:
            return True
        status, nid = "DELIVERY_UNKNOWN", None
    with closing(store.connect()) as db, db:
        db.execute(
            """UPDATE m3_repair_mail SET state=?,notification_id=?
               WHERE order_id=? AND version=? AND state='PENDING' AND attempts=?""",
            (status, nid, row["order_id"], row["version"], row["attempts"] + 1),
        )
    return True
