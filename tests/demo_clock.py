"""Disposable loopback lab only. No control routes on deployed applications."""

import asyncio
import hashlib
import logging
import secrets
import sqlite3
import time
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta
from threading import Lock
from unittest.mock import patch

from fastapi import FastAPI, HTTPException, Request

from backend.modules.d import (
    availability,
    checkin_api,
    config_api,
    coordination,
    occupancy_api,
)
from backend.modules.m1 import jobs, lifecycle, main, reservations, stops
from backend.modules.m1.migrate import transaction
from backend.modules.m2 import rules, store
from backend.modules.m3 import (
    cleanup,
    d_client,
    impact,
    overdue,
    resource_client,
    withdraw,
)
from backend.modules.m3 import store as repair_store
from database.migrate import MigrationError

PATH = "/api/v1/d/demo-clock"
ZONE = reservations.CAMPUS


def results(path, aliases):
    with transaction(path) as db:
        bookings = [
            dict(row)
            for row in db.execute("""
            SELECT q.actor,q.room,q.seat,q.starts,q.ends,v.status,v.cancel_reason AS reason
            FROM m1_requests q JOIN m1_reservations v USING(reservation_id)
            ORDER BY q.starts,q.seat""")
        ]
        events = [
            dict(row)
            for row in db.execute("""
            SELECT q.actor,q.seat,q.starts,e.created,e.state,
              CASE WHEN e.event_key LIKE 'M1-VIOLATION_CORRECTED-%'
                THEN 'VIOLATION_CORRECTED' ELSE e.kind END AS kind
            FROM m1_background_events e JOIN m1_requests q USING(reservation_id)
            ORDER BY e.created DESC,e.rowid DESC""")
        ]
    for row in bookings + events:
        row["account"] = aliases.get(row.pop("actor"), "其他学生")
    return dict(bookings=bookings, events=events)


class DemoClock:
    def __init__(self):
        self.aliases = {}
        self.round = secrets.token_hex(8)
        self.profile = "empty"
        self.restart = None
        self.ready = True
        self.secret = secrets.token_urlsafe(12)
        self.lock = Lock()
        self.revision = 0
        self.base = (
            datetime.now(ZONE).replace(hour=8, minute=0, second=0, microsecond=0),
            None,
        )

    def now(self):
        start, anchor = self.base
        return (
            start
            if anchor is None
            else start + timedelta(seconds=int(time.monotonic() - anchor))
        )

    def change(self, body):
        if type(body.get("revision")) is not int or body["revision"] != self.revision:
            raise HTTPException(409, "其他窗口已调整时间，请刷新后重试")
        now = self.now()
        action = body.get("action")
        if action == "refresh":
            return
        try:
            if action in ("pause", "run"):
                target = now
            elif action == "jump":
                target = datetime.fromisoformat(body["target"])
                if target.tzinfo is not None or target.microsecond:
                    raise ValueError
                target = target.replace(tzinfo=ZONE)
            elif (
                action == "advance"
                and type(body.get("seconds")) is int
                and body["seconds"]
                in (
                    1,
                    60,
                    300,
                    600,
                    900,
                    3600,
                    86400,
                )
            ):
                target = now + timedelta(seconds=body["seconds"])
            elif action == "month":
                target = (
                    now.replace(day=1, hour=0, minute=0, second=0) + timedelta(days=32)
                ).replace(day=1)
            else:
                raise ValueError
            if target < now or target.year >= 9999:
                raise ValueError
        except (ValueError, TypeError, KeyError, OverflowError):
            raise HTTPException(422, "请指定有效的北京时间，不能倒退") from None
        self.base = (target, time.monotonic() if action == "run" else None)
        self.revision += 1

    @contextmanager
    def install(self, folder, seat, approval, directory):
        clock = self
        path = folder / "m1.sqlite3"

        class BusinessTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return clock.now().astimezone(tz)

        def tick():
            for module in (lifecycle, reservations, stops, jobs):
                module.sweep(path, seat.state.d)
            store.sweep(folder / "m2.sqlite3", self.now())

        def prepare(hour, minute):
            with self.lock:
                target = self.now().replace(hour=hour, minute=minute)
                self.change(
                    dict(
                        action="jump",
                        revision=self.revision,
                        target=target.replace(tzinfo=None).isoformat(),
                    )
                )
                tick()

        self.prepare = prepare

        def periodic():
            with self.lock:
                tick()

        async def recovery(app, stop):
            # Serialize normal ticks with operator jumps, even while paused.
            while not stop.is_set():
                try:
                    await asyncio.to_thread(periodic)
                except (sqlite3.Error, OSError, MigrationError):
                    logging.getLogger(__name__).warning(
                        "演示任务未完成，请检查临时库并重新检查"
                    )
                try:
                    await asyncio.wait_for(stop.wait(), timeout=2)
                except TimeoutError:
                    pass

        controls = FastAPI(openapi_url=None)

        def snapshot(request, body=None):
            key = request.headers.get("X-Demo-Key", "")
            authorized = secrets.compare_digest(key.encode(), self.secret.encode())
            if (key or body is not None) and not authorized:
                raise HTTPException(403, "请使用本次启动的时间控制口令")
            with self.lock:
                if not self.ready:
                    raise HTTPException(503, "演示环境准备中")
                if body is not None:
                    if self.restart and body.get("round") != self.round:
                        raise HTTPException(409, "本轮已结束，请刷新页面")
                    if body.get("action") == "reset":
                        profile = body.get("profile")
                        if (
                            not self.restart
                            or profile not in ("empty", "examples")
                            or body.get("confirm") != "RESET"
                        ):
                            raise HTTPException(422, "请选择演示场景并确认重置")
                        if body.get("revision") != self.revision:
                            raise HTTPException(409, "时间已变化，请核对后重新确认")
                        self.ready = False
                        self.restart(profile)
                        return {"resetting": True}
                    self.change(body)
                    tick()
                    approval.state.wake.set()
                data = results(path, self.aliases)
                return dict(
                    mode="course-clock",
                    round=self.round,
                    profile=self.profile,
                    canReset=bool(self.restart),
                    now=self.now().isoformat(),
                    running=self.base[1] is not None,
                    revision=self.revision,
                    stamp=hashlib.sha256(repr(data).encode()).hexdigest()[:16],
                    **(data if authorized else {}),
                )

        @controls.get(PATH)
        def status(request: Request):
            return snapshot(request)

        @controls.post(PATH)
        def command(request: Request, body: dict):
            return snapshot(request, body)

        async def wrapped(scope, receive, send):
            app = (
                controls
                if scope["type"] == "http" and scope["path"] == PATH
                else directory
            )
            await app(scope, receive, send)

        with ExitStack() as stack:
            for module in (
                availability,
                checkin_api,
                config_api,
                coordination,
                occupancy_api,
                reservations,
                rules,
                cleanup,
                d_client,
                impact,
                overdue,
                resource_client,
                repair_store,
                withdraw,
            ):
                stack.enter_context(patch.object(module, "datetime", BusinessTime))
            stack.enter_context(patch.object(main, "recovery", recovery))
            yield wrapped
