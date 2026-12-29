"""RBAC-06: D, M1, M2 and M3 through their real HTTP boundaries."""

import secrets
from uuid import uuid4

from tests.course_demo import M1, M2, D, bearer, checked, eventually, write
from tests.rbac_demo import handover
from tests.test_rbac_management import assignment


def test_two_202_applications_preserve_reviewers_and_scopes():
    with handover(secrets.token_urlsafe(16)) as (clients, t, items):
        d, m1, m2, m3 = (clients[k] for k in ("d", "m1", "m2", "m3"))

        def get(client, path, name, **params):
            return client.get(path, headers=bearer(t[name]), params=params)

        def context(name):
            return checked(get(d, D + "/context", name))

        def save(url, target, body):
            preview = checked(
                write(
                    d,
                    D + "/permission-preview",
                    t["operator"],
                    uuid4().hex,
                    dict(targetId=target, change=body),
                )
            )
            checked(
                write(
                    d,
                    D + url,
                    t["operator"],
                    uuid4().hex,
                    dict(body, previewHash=preview["previewHash"]),
                    "PUT",
                )
            )
            return preview["members"]

        def assign(name, roles):
            uid = context(name)["userId"]
            path = "/users/" + uid + "/roles"
            res = get(d, D + path, "operator")
            version = 0 if res.status_code == 404 else checked(res)["version"]
            save(path, uid, assignment(uid, roles, version))

        def role(enabled=True, report=True):
            code = "course-review"
            roles = checked(get(d, D + "/roles", "operator", keyword=code))["items"]
            actions = [
                "M2_REVIEW_L1_READ",
                "M2_REVIEW_L1_APPROVE",
            ]
            if report:
                actions += ["M1_ROOM_REPORT", "M1_SEAT_REPORT"]
            return save(
                "/roles/" + code,
                code,
                dict(
                    name="课程审批",
                    permissions=actions,
                    reason="调整课程分工",
                    enabled=enabled,
                    expectedVersion=roles[0]["version"] if roles else 0,
                ),
            )

        def tasks(name, room="202"):
            return get(m2, M2 + "/approvals/tasks", name, roomId=room, stage=1)

        def path(item):
            return M2 + "/applications/" + item["applicationId"]

        def approve(name, item, stage=1):
            return write(
                m2,
                path(item) + "/decisions",
                t[name],
                uuid4().hex,
                dict(stage=stage, decision="APPROVE", expectedVersion=item["version"]),
            )

        first, second, other = items
        assert all(i["status"] == "PENDING_L1" for i in items)
        assert tasks("first").status_code == 403
        assert not role(report=False)
        review = {"course-review": ["202"]}
        rooms = {"preset.rooms": ["203"]}
        assign("zhang", review)
        assert {x["applicationId"] for x in checked(tasks("zhang"))["items"]} == {
            first["applicationId"],
            second["applicationId"],
        }
        assert tasks("wang").status_code == 403
        assert tasks("zhang", "203").status_code == 403
        assert approve("zhang", other).status_code == 403
        assert approve("wang", other).status_code == 403
        first = checked(approve("zhang", first))
        assert first["status"] == "PENDING_L2"
        added = role()[0]
        assert added["account"] == "zhang"
        assert {p["permission"] for p in added["added"]} == {
            "M1_SEAT_REPORT",
            "M1_ROOM_REPORT",
        }
        assign("zhang", review | rooms)
        day = first["startAt"][:10]

        def report(room, **params):
            return get(
                m1,
                M1 + "/reports/reservations",
                "zhang",
                roomId=room,
                dateFrom=day,
                dateTo=day,
                **params,
            )

        checked(report("202"))
        checked(report("202", seatId="20215"))
        assert report("203").status_code == 403
        assert tasks("zhang", "203").status_code == 403
        assert (
            write(
                d,
                D + "/rooms/202/status",
                t["zhang"],
                "no-stop",
                dict(disabled=True, reason="越权测试", expectedVersion=1),
                "PUT",
            ).status_code
            == 403
        )
        assert get(m3, "/api/v1/m3/tasks", "zhang", view="DISPATCH").status_code == 403

        checked(get(m3, "/api/v1/m3/tasks", "dispatcher", view="DISPATCH"))

        assign("zhang", rooms)
        assert tasks("zhang").status_code == 403
        assert approve("zhang", second).status_code == 403
        assert report("202").status_code == 403
        room = checked(get(d, D + "/rooms/203", "zhang"))
        checked(
            write(
                d,
                D + "/rooms/203/opening-windows",
                t["zhang"],
                "window",
                dict(
                    openingWindows=[dict(start="07:00", end="21:00")],
                    reason="调整开放时间",
                    expectedVersion=room["version"],
                ),
                "PUT",
            )
        )
        assign("wang", review)
        assert tasks("wang", "203").status_code == 403
        assert approve("wang", other).status_code == 403
        assert (
            checked(tasks("wang"))["items"][0]["applicationId"]
            == second["applicationId"]
        )
        second = checked(approve("wang", second))
        assert approve("wang", second, 2).status_code == 403
        assign("wang", review | {"preset.review-l2": ["202"]})
        assert approve("wang", second, 2).status_code == 403
        assign("wang", review)
        for item, name in [(first, "zhang"), (second, "wang")]:
            checked(approve("final", item, 2), 202)
            approved = eventually(lambda: get(m2, path(item), "learner"), "APPROVED")
            assert [r["reviewerId"] for r in approved["approvalRecords"]] == [
                context(name)["userId"],
                context("final")["userId"],
            ]
            availability = checked(
                get(
                    m1,
                    M1 + "/availability",
                    "learner",
                    roomId="202",
                    seatId="20215",
                    startAt=item["startAt"],
                    endAt=item["endAt"],
                )
            )
            assert (
                not availability["available"]
                and availability["segments"][0]["kind"] == "WHOLE_ROOM"
            )
        # Check the actual handoff before the independent-source exercise.
        changes = D + "/permission-changes"
        assert get(d, changes, "zhang").status_code == 403
        assignments = checked(get(d, changes, "operator", action="assignment"))["items"]
        history = list(reversed(assignments))
        assert [r["target"] for r in history] == ["张老师"] * 3 + ["王老师"] * 3
        revoke, grant = history[2:4]
        assert "课程审批 · 202" in revoke["before"]
        assert revoke["after"] == ["教室管理员 · 203"]
        assert grant["after"] == ["课程审批 · 202"]

        # Separate exercise after the handover. Removing one source of
        # review access must leave the other one in effect.
        backup = {"preset.review-l1": ["202"]}
        assign("zhang", rooms | review | backup)
        paused = role(False)
        assert {member["account"] for member in paused} == {"zhang", "wang"}
        assert tasks("wang").status_code == 403
        checked(tasks("zhang"))
        assert report("202").status_code == 403
        role()
        checked(tasks("wang"))
        checked(report("202"))
        assert tasks("wang", "203").status_code == 403
        assign("zhang", rooms | backup)
        checked(tasks("zhang"))
        assert report("202").status_code == 403
        assign("zhang", rooms)
        assert tasks("zhang").status_code == 403
        assert checked(get(m2, path(other), "learner"))["status"] == "PENDING_L1"
        records = checked(get(d, changes, "operator", action="assignment"))["items"]
        assert len(records) == len(history) + 3
        edits = checked(get(d, changes, "operator", action="role"))["items"]
        assert [r["after"][1] for r in reversed(edits)] == [
            "启用",
            "启用",
            "停用",
            "启用",
        ]
        assert all(
            r["result"] == "SUCCEEDED" and r["actor"] == "operator"
            for r in records + edits
        )
