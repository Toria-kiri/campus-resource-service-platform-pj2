"""M3-R11/R20: review an incorrect stop without fabricating a repair round."""

from .dispatch import conflict
from .models import forbidden

OPEN = {"REQUESTED", "VERIFIED", "RELEASING"}


def state(order):
    return order.get("stopCorrection", {}).get("state")


def check_stop(order):
    if (
        order["status"] != "SUBMITTED"
        or order.get("workerId")
        or order["impact"] not in {"PLANNED_STOP", "EMERGENCY_STOP"}
    ):
        raise conflict("仅可更正派单前的停用判断")
    sources = order["resourceSync"]
    if not any(s["status"] == "ACTIVE" for s in sources) or any(
        s["status"] not in {"ACTIVE", "NONE", "RELEASED", "CREATE_REJECTED"}
        or s.get("operation", {}).get("status")
        in {"QUEUED", "IN_FLIGHT", "RESULT_UNKNOWN"}
        for s in sources
    ):
        raise conflict("请先核实所有停用来源和在途操作")


def decide(db, order, operation, command, actor, now):
    check_stop(order)
    if operation == "M319":
        if state(order) in OPEN:
            raise conflict("已有更正申请，请等待核实或安全恢复")
        order["stopCorrection"] = {"state": "REQUESTED", "requestedAt": now.isoformat()}
        return

    if state(order) != "REQUESTED":
        raise conflict("当前没有待核实的更正申请")
    oid = order["workOrderId"]
    request = db.execute(
        """SELECT actor FROM m3_dispatch_events WHERE order_id=? AND operation='M319'
           ORDER BY version DESC LIMIT 1""",
        (oid,),
    ).fetchone()
    reporter = db.execute(
        "SELECT reporter FROM m3_work_orders WHERE id=?", (oid,)
    ).fetchone()[0]
    creators = dict(
        db.execute(
            "SELECT resource_key,actor FROM m3_resource_operations WHERE order_id=?",
            (oid,),
        )
    )
    if not request or actor in {request[0], reporter}:
        raise forbidden()
    for source in order["resourceSync"]:
        if source["status"] == "ACTIVE":
            original = creators.get(source["resourceKey"])
            if not original or actor == original:
                raise forbidden()
    order["stopCorrection"].update(
        state="VERIFIED" if command.approved else "DECLINED", reviewedAt=now.isoformat()
    )


def evidence(db, order):
    """Internal notes for an authorized detail view, never stored in public snapshots."""
    notes = {}
    for operation, reason in db.execute(
        """SELECT operation,json_extract(command,'$.reason') FROM m3_dispatch_events
           WHERE order_id=? AND version<=? AND operation IN ('M319','M320')
           ORDER BY version DESC LIMIT 2""",
        (order["workOrderId"], order["version"]),
    ):
        if operation == "M319":
            notes["requestReason"] = reason
            break
        notes["reviewReason"] = reason
    return notes
