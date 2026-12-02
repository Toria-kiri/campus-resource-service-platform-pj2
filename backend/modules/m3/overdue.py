"""Persist the first observation of a missed deadline for each stage and repair round."""

import json
from datetime import datetime, timedelta, timezone

CAMPUS_TIME = timezone(timedelta(hours=8))


def record_due_stage(db, order, observed_at):
    deadline = order["deadlineAt"]
    if deadline is None or datetime.fromisoformat(deadline) > observed_at:
        return
    db.execute(
        """INSERT INTO m3_overdue_stages
            (order_id, phase, round, deadline_at, observed_at, worker_id)
            VALUES (?,?,?,?,?,?) ON CONFLICT(order_id,phase,round) DO NOTHING""",
        (
            order["workOrderId"],
            order["phase"],
            order["round"],
            deadline,
            observed_at.isoformat(),
            order.get("workerId"),
        ),
    )


def scan_due_stages(db, observed_at=None):
    # A writer advancing an order and a scanner must observe the same phase and assignee.
    db.execute("BEGIN IMMEDIATE")
    now = observed_at if observed_at is not None else datetime.now(CAMPUS_TIME)
    # Stored deadlines have the campus offset. Normalize the cutoff even at whole seconds.
    cutoff = now.astimezone(CAMPUS_TIME).isoformat(timespec="microseconds")
    orders = db.execute(
        """SELECT document FROM m3_work_orders AS w
        WHERE status IN ('SUBMITTED','ASSIGNED','IN_PROGRESS','PENDING_ACCEPTANCE')
            AND json_extract(document,'$.deadlineAt') <= ?
            AND NOT EXISTS (SELECT 1 FROM m3_overdue_stages AS e WHERE e.order_id=w.id
                AND e.phase=json_extract(w.document,'$.phase') AND e.round=json_extract(w.document,'$.round'))""",
        (cutoff,),
    )
    for (document,) in orders:
        record_due_stage(db, json.loads(document), now)
    db.commit()
