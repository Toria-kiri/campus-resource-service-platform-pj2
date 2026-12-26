"""Work and review transitions. All decisions run inside the work-order transaction."""

from datetime import timedelta

from .dispatch import conflict, update_estimate
from .models import ApiError, forbidden


def set_phase(order, status, phase, now, normal_hours, urgent_hours):
    hours = urgent_hours if order["urgency"] == "URGENT" else normal_hours
    order.update(
        status=status,
        phase=phase,
        phaseStartedAt=now.isoformat(),
        deadlineAt=(now + timedelta(hours=hours)).isoformat(),
    )


def check_work_can_proceed(order, emergency_keys):
    if order["impact"] in {"UNASSESSED", "PLANNED_STOP"}:
        raise conflict("未评估工单和本期计划施工不能开工")
    if order["impact"] != "EMERGENCY_STOP":
        return
    active = set()
    required = set()
    for entry in order["resourceSync"]:
        if entry["resourceKey"] not in emergency_keys or entry["status"] == "RELEASED":
            continue
        scope = (entry.get("scope", "ROOM"), entry.get("seatId"))
        required.add(scope)
        if entry["status"] == "ACTIVE" and entry.get("restrictionId"):
            active.add(scope)
        if entry["status"] == "CREATE_PENDING":
            raise ApiError(409, "RESTRICTION_NOT_CONFIRMED", "维修所需停用正在建立")
    if not required or not required.issubset(active):
        raise ApiError(409, "RESTRICTION_NOT_CONFIRMED", "维修所需停用尚未确认")


def perform(order, operation, command, actor, now):
    if actor != order.get("workerId"):
        raise forbidden()
    if order["status"] != ("ASSIGNED" if operation == "M310" else "IN_PROGRESS"):
        raise conflict("当前阶段不能执行该维修操作")
    if operation == "M310":
        set_phase(order, "IN_PROGRESS", "REPAIR", now, 24, 4)
    elif operation == "M311":
        if "estimatedCompletionAt" in command.model_fields_set:
            update_estimate(order, command.estimatedCompletionAt, now)
        order.setdefault("progress", []).append(
            {
                "workerId": actor,
                "round": order["round"],
                "content": command.content.strip(),
                "occurredAt": now.isoformat(),
            }
        )
    else:
        # WorkOrder exposes the worker's result in the progress history. The audit event
        # retains its operation type and links the immutable finish to its repair round.
        order.setdefault("progress", []).append(
            {
                "workerId": actor,
                "round": order["round"],
                "content": command.result.strip(),
                "occurredAt": now.isoformat(),
            }
        )
        order.pop("estimatedCompletionAt", None)
        set_phase(order, "PENDING_ACCEPTANCE", "ACCEPTANCE", now, 24, 2)


def accept(db, order, command, actor, now):
    if order["status"] != "PENDING_ACCEPTANCE" or order["round"] != command.round:
        raise conflict("工单不处于指定轮次的待验收阶段")
    participants = db.execute(
        """SELECT 1 FROM m3_dispatch_events WHERE order_id=? AND round=?
        AND operation IN ('M310','M311','M312') AND actor=? LIMIT 1""",
        (order["workOrderId"], order["round"], actor),
    ).fetchone()
    if (
        participants
        or actor in order.get("handoverParticipants", {}).get(str(command.round), [])
        or order.get("workerId") == actor
    ):
        raise ApiError(403, "SELF_ACCEPTANCE_FORBIDDEN", "本轮维修参与人不能验收")
    if any(a["round"] == command.round for a in order.get("acceptances", [])):
        raise conflict("本轮已有有效验收结论")
    record = {
        "round": order["round"],
        "decision": command.decision,
        "reviewerId": actor,
        "decidedAt": now.isoformat(),
    }
    if "reason" in command.model_fields_set:
        record["reason"] = command.reason.strip()
    order.setdefault("acceptances", []).append(record)
    if command.decision == "RETURN":
        order["round"] += 1
        set_phase(order, "IN_PROGRESS", "REPAIR", now, 24, 4)


def evaluate(order, command, now):
    if order["status"] != "COMPLETED":
        raise conflict("工单完成后方可评价")
    if order.get("evaluation"):
        raise ApiError(409, "ALREADY_EVALUATED", "该工单已评价")
    value = {"score": command.score, "createdAt": now.isoformat()}
    if "comment" in command.model_fields_set:
        value["comment"] = command.comment.strip()
    order["evaluation"] = value
