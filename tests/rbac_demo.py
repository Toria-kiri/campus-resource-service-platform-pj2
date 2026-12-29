"""RBAC-06. Disposable four-service lab with three pending applications."""

import secrets
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from backend.modules.d.identity import provision_staff
from tests.course_demo import M2, D, application_body, bearer, checked, lab, write


@contextmanager
def handover(password, *, fixed=False):
    with (
        TemporaryDirectory() as folder,
        lab(Path(folder), password, fixed=fixed) as (clients, tokens),
    ):
        d = clients["d"]
        for name, title in [("zhang", "张老师"), ("wang", "王老师")]:
            provision_staff(
                Path(folder) / "d.sqlite3",
                name,
                password,
                name + "@example.test",
                title,
            )
        for name in ["zhang", "wang", "operator"]:
            tokens[name] = checked(
                write(
                    d,
                    D + "/sessions",
                    "",
                    uuid4().hex,
                    dict(account=name, password=password),
                )
            )["accessToken"]
        # The general demo has a campus-wide first reviewer. Remove that
        # synthetic grant here so only the two teachers can take over.
        first = checked(d.get(D + "/context", headers=bearer(tokens["first"])))
        checked(
            write(
                d,
                D + "/grants/first",
                tokens["operator"],
                uuid4().hex,
                dict(
                    subjectId=first["userId"],
                    permissions=[],
                    roomIds=[],
                    reason="课程交接演示撤销原一级审批",
                    expectedVersion=1,
                ),
                "PUT",
            )
        )
        applications = []
        slot = application_body()
        for room, hour, purpose in [
            ("202", 9, "交接前的读书会"),
            ("202", 11, "交接后的研讨会"),
            ("203", 14, "其他教室的班会"),
        ]:
            day = slot["startAt"][:10]
            body = dict(
                slot,
                roomId=room,
                startAt=f"{day}T{hour:02}:00:00+08:00",
                endAt=f"{day}T{hour + 1:02}:00:00+08:00",
                purpose=purpose,
            )
            applications.append(
                checked(
                    write(
                        clients["m2"],
                        M2 + "/applications",
                        tokens["learner"],
                        uuid4().hex,
                        body,
                    ),
                    201,
                )
            )
        yield clients, tokens, applications


def main():
    password = secrets.token_urlsafe(16)
    with handover(password, fixed=True) as (clients, tokens, applications):
        print("本机合成数据，D、M1、M2、M3 分别使用 8000～8003。")
        print("账号 operator、zhang、wang、learner、final，临时口令", password)
        for item in applications:
            print(item["roomId"], item["startAt"], item["purpose"], item["status"])
        input("请另开终端启动前端。演示结束后按回车关闭服务并清理临时数据。")


if __name__ == "__main__":
    main()
