"""Rules for M3's pre-repair decisions. Resource impacts are confirmed separately."""

from datetime import datetime, timedelta

from .models import ApiError, Assessment, Assignment, ReasonCommand


def conflict(message):
    return ApiError(409, "STATE_CONFLICT", message)


def assess(order, command: Assessment, now: datetime):
    if order["status"] != "SUBMITTED":
        raise conflict("仅可评估尚未派单的报修")
    if order["impact"] == "EMERGENCY_STOP" and command.urgency != "URGENT":
        raise conflict("紧急停用必须按紧急时限处理")
    urgent = command.urgency == "URGENT"
    duration = timedelta(minutes=15 if urgent else 120)
    ready = command.valid and order["impact"] != "UNASSESSED"
    phase = "AWAITING_ASSIGNMENT" if ready else "AWAITING_ASSESSMENT"
    if ready:
        # Preserve the first completed assessment as the clock origin on reassessment.
        order.setdefault("assessmentCompletedAt", now.isoformat())
    start = order["assessmentCompletedAt"] if ready else order["createdAt"]
    deadline = datetime.fromisoformat(start) + duration
    if order["phase"] == phase:
        deadline = min(deadline, datetime.fromisoformat(order["deadlineAt"]))
    order.update(urgency=command.urgency, phase=phase, deadlineAt=deadline.isoformat())


def terminate(order, operation, last_valid):
    if order["status"] != "SUBMITTED" or order.get("workerId"):
        raise conflict("仅未派单工单可以取消或驳回")
    if order["impact"] in {"PLANNED_STOP", "EMERGENCY_STOP"}:
        raise conflict("请先完成停用要求的安全核实与清理")
    if order.get("activeNoticeIds"):
        raise conflict("请先撤除本工单已发布的维修提示")
    for sync in order["resourceSync"]:
        if sync["status"] not in {"NONE", "RELEASED", "CREATE_REJECTED"} or sync.get(
            "operation", {}
        ).get("status") in {"QUEUED", "IN_FLIGHT", "RESULT_UNKNOWN"}:
            raise conflict("工单仍有关联的资源操作")
    if operation == "M307" and (
        last_valid is True
        or (
            order.get("stopCorrection", {}).get("state") == "CLEARED"
            and last_valid is not False
        )
    ):
        raise conflict("请先核实工单无效再驳回")
    order.update(
        status="REJECTED" if operation == "M307" else "CANCELLED",
        phase="TERMINAL",
        deadlineAt=None,
    )


def update_estimate(order, estimate, now):
    """Apply a forecast at commit time, after any idempotent replay."""
    if estimate is None:
        order.pop("estimatedCompletionAt", None)
        return
    try:
        target = datetime.fromisoformat(estimate).astimezone(now.tzinfo)
    except (ValueError, OverflowError):
        raise ApiError(400, "INVALID_TIME", "预计完工时间无效") from None
    if target <= now:
        raise ApiError(400, "INVALID_TIME", "预计完工时间须晚于当前时间")
    order["estimatedCompletionAt"] = target.isoformat()


def assign(order, command: Assignment, last_valid, now: datetime):
    if order["status"] not in {"SUBMITTED", "ASSIGNED", "IN_PROGRESS"}:
        raise conflict("当前状态不允许派单")
    if order.get("workerId") == command.workerId:
        raise conflict("所选维修人已经是当前负责人")
    if order["status"] == "SUBMITTED":
        if last_valid is not True or order["impact"] == "UNASSESSED":
            raise conflict("首次派单前须完成有效性评估和授权资源影响确认")
        minutes = 30 if order["urgency"] == "URGENT" else 240
        order.update(
            status="ASSIGNED",
            phase="AWAITING_START",
            deadlineAt=(now + timedelta(minutes=minutes)).isoformat(),
        )
    elif order["status"] == "IN_PROGRESS" and not command.handoverNote:
        raise ApiError(400, "INVALID_INPUT", "维修中改派须填写交接说明")
    if order["status"] == "IN_PROGRESS":
        participants = order.setdefault("handoverParticipants", {}).setdefault(
            str(order["round"]), []
        )
        for worker in (order.get("workerId"), command.workerId):
            if worker and worker not in participants:
                participants.append(worker)
    # A new assignee does not inherit the previous worker's estimate.
    update_estimate(order, command.estimatedCompletionAt, now)
    order["workerId"] = command.workerId


def transition(
    order, operation: str, command: ReasonCommand, last_valid, now: datetime
):
    if isinstance(command, Assessment):
        assess(order, command, now)
    elif isinstance(command, Assignment):
        assign(order, command, last_valid, now)
    else:
        terminate(order, operation, last_valid)
