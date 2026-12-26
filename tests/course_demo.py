"""Loopback course lab. Only synthetic identities and disposable databases."""

import argparse
import os
import secrets
import socket
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest.mock import patch

from backend.modules.d.identity import provision_staff
from backend.modules.m1.main import app as seat_app
from backend.modules.m1.migrate import migrate as migrate_seats
from backend.modules.m2.store import migrate as migrate_approval
from backend.modules.m3.main import app as repair_app
from backend.modules.m3.store import migrate as migrate_repair
from database.migrate import MIGRATIONS, migrate
from database.seed_demo import seed
from tests.demo_clock import DemoClock
from tests.test_m2_http import (
    M2,
    ROOM,
    D,
    application_body,
    approval_app,
    bearer,
    directory_app,
    eventually,
    network,
    write,
)

M1 = "/api/v1/m1"
ROOMS = [f"{floor}0{number}" for floor in range(1, 4) for number in range(1, 4)]


def checked(response, status=200):
    if response.status_code != status:
        raise RuntimeError(
            f"{response.request.method} {response.request.url.path} expected {status}, got {response.status_code}"
        )
    return response.json()


def identities(d, path, password, clock=None):
    def login(account):
        response = write(
            d,
            D + "/sessions",
            "",
            account + "-login",
            dict(account=account, password=password),
        )
        return checked(response)["accessToken"]

    def staff(name, admin=False):
        return provision_staff(
            path, name, password, name + "@example.test", name, administrator=admin
        )

    staff("operator", True)
    admin = login("operator")
    tokens = {}
    for name, permissions in {
        "learner": ["M2_APPLY", "M3_REPORT"],
        "first": ["M2_APPROVE_L1"],
        "final": ["M2_APPROVE_L2"],
        "manager": ["M1_REPORT_READ", "ROOM_MANAGE", "ROOM_CODE_DISPLAY"],
        "repair": ["M3_RESOURCE_CONTROL"],
        "dispatcher": ["M3_DISPATCH"],
        "technician": ["M3_WORK"],
        "reviewer": ["M3_ACCEPT"],
        "auditor": ["D_AUDIT_READ"],
    }.items():
        if name == "learner":
            account = write(
                d,
                D + "/accounts/students",
                "",
                "register",
                dict(
                    studentNumber=name, password=password, email=name + "@example.test"
                ),
            )
            uid = checked(account, 201)["userId"]
        else:
            uid = staff(name)
        grant = dict(
            subjectId=uid,
            permissions=permissions,
            roomIds=ROOMS,
            expectedVersion=0,
            reason="course demo",
        )
        checked(write(d, D + "/grants/" + name, admin, "grant-" + name, grant, "PUT"))
        tokens[name] = login(name)
    if clock is not None:
        clock.aliases[
            checked(d.get(D + "/context", headers=bearer(tokens["learner"])))["userId"]
        ] = "learner"
    return tokens


@contextmanager
def lab(folder, password, fixed=False, *, clock=None, start_m3=True):
    """Reserve four sockets and initialize isolated databases before starting services.

    Restart tests can launch M3 themselves with the same generated configuration.
    """
    if not folder.is_absolute() or any(folder.iterdir()):
        raise ValueError("仅允许新建的空临时目录。")
    apps = {"d": directory_app, "m1": seat_app, "m2": approval_app, "m3": repair_app}
    with ExitStack() as stack:
        env = {"CAMPUS_ENV": "test", "D_M3_DISPATCH_ROOMS": ",".join(ROOMS)}
        sockets = {}
        for index, name in enumerate(apps):
            listener = stack.enter_context(socket.socket())
            if os.name != "nt":
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            port = 8000 + index if fixed else 0
            listener.bind(("127.0.0.1", port))
            sockets[name] = listener
            env[name.upper() + "_BASE_URL"] = (
                f"http://127.0.0.1:{listener.getsockname()[1]}"
            )
            env[name.upper() + "_DB_PATH"] = str(folder / (name + ".sqlite3"))
        env["M3_D_BASE_URL"] = env["D_BASE_URL"]
        for direction in ("M1_D", "M2_D", "M3_D", "D_M1", "D_M2"):
            env[direction + "_SERVICE_TOKEN"] = secrets.token_urlsafe(32)
        stack.enter_context(patch.dict(os.environ, env))
        path = folder / "d.sqlite3"
        migrate(path)
        seed(path)
        migrate_seats(folder / "m1.sqlite3")
        migrate_approval(folder / "m2.sqlite3", MIGRATIONS)
        migrate_repair(folder / "m3.sqlite3")
        if clock is not None:
            apps["d"] = stack.enter_context(
                clock.install(folder, seat_app, approval_app, directory_app)
            )
        clients = {
            name: stack.enter_context(network(app, sockets[name]))
            for name, app in apps.items()
            if name != "m3" or start_m3
        }
        for client in clients.values():
            checked(client.get("/health"))
        checked(clients["d"].get("/ready"))
        yield clients, identities(clients["d"], path, password, clock)


def approve(m2, tokens):
    body = application_body()
    assert body["roomId"] == ROOM
    root = M2 + "/applications"
    created = checked(write(m2, root, tokens["learner"], "apply", body), 201)
    url = root + "/" + created["applicationId"]
    version = created["version"]
    for stage, name in enumerate(("first", "final"), 1):
        decision = dict(stage=stage, decision="APPROVE", expectedVersion=version)
        result = checked(
            write(m2, url + "/decisions", tokens[name], "review-" + name, decision),
            200 if stage == 1 else 202,
        )
        if stage == 1:
            version = result["version"]
    eventually(lambda: m2.get(url, headers=bearer(tokens["learner"])), "APPROVED")
    return url, body


def dependencies(clients, tokens):
    """Probe prerequisites only. Do not enqueue or send real mail."""
    d = clients["d"]
    user = bearer(tokens["learner"])
    m3 = clients["m3"].get("/api/v1/m3/rooms", headers=user)
    rooms = d.get(D + "/rooms", params={"purpose": "REPAIR"}, headers=user)
    routes = checked(d.get("/openapi.json"))["paths"]
    checks = {
        "M301": m3.status_code,
        "D03 REPAIR": rooms.status_code,
    }
    for name, status in checks.items():
        print(f"{name} HTTP {status}")
    for name, method, path in (
        ("D18", "post", "/service/v1/d/notifications"),
        ("D19", "get", "/service/v1/d/notifications/{notificationId}"),
    ):
        registered = method in routes.get(path, {})
        print(name, "已注册" if registered else "未注册")
        checks[name] = 200 if registered else None
    return all(status == 200 for status in checks.values())


@contextmanager
def presentation(password, *, fixed=False):
    clock = DemoClock()
    with (
        tempfile.TemporaryDirectory() as folder,
        lab(Path(folder), password, fixed=fixed, clock=clock) as (clients, tokens),
    ):
        _, body = approve(clients["m2"], tokens)
        yield clients, tokens, clock, body


def main():
    parser = argparse.ArgumentParser(description="本机合成演示，使用独立临时数据库")
    parser.add_argument("--check", action="store_true", help="使用随机端口检查依赖")
    args = parser.parse_args()
    password = secrets.token_urlsafe(16)
    with presentation(password, fixed=not args.check) as (clients, tokens, clock, body):
        print("仅本机合成演示。北京时间", clock.now().isoformat(), "已暂停")
        print("202 整室已批准", body["startAt"], "至", body["endAt"])
        ready = dependencies(clients, tokens)
        if args.check:
            if not ready:
                raise SystemExit("维修或邮件前置条件未满足，完整联调未通过。")
            print("依赖检查通过。仍需实际测试报修流程和邮件收件箱。")
            return
        print("D、M1、M2、M3 分别使用 8000 至 8003。")
        print("账号", " / ".join(tokens), "临时演示口令", password)
        worker = checked(
            clients["d"].get(D + "/context", headers=bearer(tokens["technician"]))
        )
        print("派单时填写的维修人编号", worker["userId"])
        print("时间控制口令", clock.secret)
        input("另开终端启动前端。按回车关闭四个服务并清理临时数据。")


if __name__ == "__main__":
    main()
