"""M2 transaction boundaries for creating, deciding and withdrawing an application."""

from uuid import uuid4

from . import rules, store
from .d_client import action_for, resource_conflict, review_action, unavailable


def source(value):
    identifier = value["applicationId"]
    return {"module": "M2", "businessId": identifier, "resourceKey": identifier}


def audit_event(app_id, room, action):
    return {
        "businessModule": "M2",
        "businessId": app_id,
        "roomId": room,
        "action": action,
        "occurredAt": rules.now().isoformat(),
        "correlationId": uuid4().hex,
    }


def create(path, directory, person, key, body):
    actor = person["userId"]
    with store.transaction(path) as db:
        request = store.find_request(db, actor, "CREATE", "", key, body)
        if request:
            return store.get(db, request["application_id"])
    start, end = rules.interval(body["startAt"], body["endAt"])
    room = body["roomId"]
    app_id = uuid4().hex
    event = audit_event(app_id, room, "CREATE")
    require(
        directory,
        person,
        action_for(person, room, "M2_SUBMIT", "M2_APPLY"),
        room,
        event,
    )
    preflight(directory, room, start, end, body["participantCount"])
    with store.transaction(path, write=True) as db:
        request = store.find_request(db, actor, "CREATE", "", key, body)
        if request:
            return store.get(db, request["application_id"])
        accepted = rules.now()
        cutoff = rules.dates(start, accepted)
        value = {
            "applicationId": app_id,
            "applicantId": actor,
            "roomId": room,
            "startAt": start.isoformat(),
            "endAt": end.isoformat(),
            "purpose": body["purpose"],
            "participantCount": body["participantCount"],
            "currentStage": 1,
            "deadlineAt": rules.deadline(accepted, cutoff).isoformat(),
            "approvalRecords": [],
            "cancelReason": None,
            "actualEndAt": None,
            "submittedAt": accepted.isoformat(),
            "submittedDate": accepted.date().isoformat(),
            "useDate": start.date().isoformat(),
            "finalizeBefore": cutoff.isoformat(),
            "approvedAt": None,
        }
        store.transition(
            db,
            value,
            "PENDING_L1",
            actor,
            "CREATE",
            accepted,
            initial=True,
            audit=event,
        )
        store.save_request(
            db, actor, "CREATE", "", key, body, value["applicationId"], accepted
        )
        return value


def require(directory, person, permission, room, event=None):
    if not directory.allows(person, permission, room, event=event):
        raise rules.RuleError(403, "FORBIDDEN", "没有该教室的操作权限")


def preflight(directory, room, start, end, count):
    try:
        rules.check_room(directory.room(room), start, end, count)
    except (KeyError, TypeError, ValueError):
        raise unavailable() from None
    if not directory.availability(room, start.isoformat(), end.isoformat())[
        "available"
    ]:
        raise resource_conflict()


def can_view(directory, person, value):
    if value["applicantId"] == person["userId"]:
        return True
    room = value["roomId"]
    # Legacy reviewers retain existing detail access. A new task reader sees
    # only their current stage or a decision they actually handled.
    stages = {
        r["stage"]
        for r in value["approvalRecords"]
        if r["reviewerId"] == person["userId"]
    }
    if (
        value["status"] in rules.PENDING.values()
        and not stages
        and rules.now() < rules.local(value["deadlineAt"])
    ):
        stages.add(value["currentStage"])
    actions = [f"M2_REVIEW_L{stage}_READ" for stage in stages]
    actions.extend(["M2_APPROVE_L1", "M2_APPROVE_L2", "M2_AUDIT_READ"])
    return any(directory.allows(person, p, room) for p in actions)


def decide(path, directory, person, app_id, key, body):
    actor = person["userId"]
    with store.transaction(path) as db:
        value = store.get(db, app_id)
    permission = review_action(person, value["roomId"], body["stage"], body["decision"])
    final = body["stage"] == 2 and body["decision"] == "APPROVE"
    action = "FINAL_REVIEW" if final else "FIRST_REVIEW"
    if body["decision"] == "REJECT":
        action = f"REJECT_L{body['stage']}"
    event = audit_event(app_id, value["roomId"], action)
    require(directory, person, permission, value["roomId"], event)
    with store.transaction(path) as db:
        replay = store.find_request(db, actor, "DECIDE", app_id, key, body)
        if replay:
            return store.get(db, app_id), replay
        rules.check_decision(store.get(db, app_id), actor, body, rules.now())
    if final:
        # Bind the final approver's command while their session is available.
        # Publish this second event only on durable resource confirmation.
        approval = audit_event(app_id, value["roomId"], "APPROVED")
        require(directory, person, permission, value["roomId"], approval)
        preflight(
            directory,
            value["roomId"],
            rules.local(value["startAt"]),
            rules.local(value["endAt"]),
            value["participantCount"],
        )
    with store.transaction(path, write=True) as db:
        value = store.get(db, app_id)
        replay = store.find_request(db, actor, "DECIDE", app_id, key, body)
        if replay:
            return value, replay
        clock = rules.now()
        rules.check_decision(value, actor, body, clock)
        record = {k: body[k] for k in ("stage", "decision")}
        record.update(reviewerId=actor, decidedAt=clock.isoformat())
        if body["comment"]:
            record["comment"] = body["comment"]
        value["approvalRecords"].append(record)
        resource = None
        if final:
            resource = {
                "action": "create",
                "approvalAudit": approval,
                "payload": {
                    "source": source(value),
                    "kind": "WHOLE_ROOM",
                    "roomId": value["roomId"],
                    "startAt": value["startAt"],
                    "endAt": value["endAt"],
                    "confirmBefore": value["finalizeBefore"],
                    "delegation": directory.delegation(
                        actor, permission, value["roomId"]
                    ),
                },
            }
            store.transition(
                db, value, "CONFIRMING", actor, "FINAL_REVIEW", clock, audit=event
            )
        elif body["decision"] == "REJECT":
            store.transition(
                db,
                value,
                "REJECTED",
                actor,
                "REJECT",
                clock,
                audit=event,
                notice="APPROVAL_RESULT",
            )
        else:
            value["currentStage"] = 2
            value["deadlineAt"] = rules.deadline(
                clock, rules.local(value["finalizeBefore"])
            ).isoformat()
            store.transition(
                db, value, "PENDING_L2", actor, "FIRST_REVIEW", clock, audit=event
            )
        request = store.save_request(
            db, actor, "DECIDE", app_id, key, body, app_id, clock, resource
        )
        return value, request


def withdraw(path, directory, person, app_id, key, body):
    actor = person["userId"]
    with store.transaction(path) as db:
        value = store.get(db, app_id)
        if value["applicantId"] != actor:
            raise rules.RuleError(404, "NOT_FOUND", "申请不存在或不可见")
        replay = store.find_request(db, actor, "WITHDRAW", app_id, key, body)
        if replay:
            return value, replay
    event = audit_event(app_id, value["roomId"], "WITHDRAW")
    # Ownership still permits withdrawal after the application grant is revoked.
    if not directory.allows(
        person,
        action_for(person, value["roomId"], "M2_WITHDRAW", "M2_APPLY"),
        value["roomId"],
        event=event,
    ):
        event = None
    with store.transaction(path, write=True) as db:
        value = store.get(db, app_id)
        if value["applicantId"] != actor:
            raise rules.RuleError(404, "NOT_FOUND", "申请不存在或不可见")
        replay = store.find_request(db, actor, "WITHDRAW", app_id, key, body)
        if replay:
            return value, replay
        clock = rules.now()
        if value["version"] != body["expectedVersion"]:
            raise rules.RuleError(409, "STATE_CONFLICT", "申请版本已变化，请刷新")
        resource = None
        if value["status"] == "APPROVED" and clock < rules.local(value["startAt"]):
            if db.execute(
                """SELECT 1 FROM m2_requests WHERE application_id=? AND action='WITHDRAW'
                AND operation_status IN ('QUEUED','IN_FLIGHT','RESULT_UNKNOWN')""",
                (app_id,),
            ).fetchone():
                raise rules.RuleError(
                    409, "STATE_CONFLICT", "该申请正在撤销，请查询原操作"
                )
            resource = {
                "action": "release",
                "withdrawAudit": event,
                "claimId": value["claimId"],
                "payload": {
                    "source": source(value),
                    "expectedRevision": value["claimRevision"],
                    "releaseFrom": value["startAt"],
                    "reasonCode": "WITHDRAWN",
                },
            }
        elif value["status"] in rules.PENDING.values() and clock < rules.local(
            value["deadlineAt"]
        ):
            value["cancelReason"] = "申请人撤销"
            store.transition(
                db, value, "WITHDRAWN", actor, "WITHDRAW", clock, audit=event
            )
        else:
            raise rules.RuleError(409, "STATE_CONFLICT", "当前阶段无法撤销")
        request = store.save_request(
            db, actor, "WITHDRAW", app_id, key, body, app_id, clock, resource
        )
        return value, request
