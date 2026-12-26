"""Recover durable M3 resource writes independently of browser sessions."""

import asyncio
import logging
import os
import sqlite3
from contextlib import asynccontextmanager, closing
from threading import Event, Thread

import httpx

from . import audit, cleanup, notifications, plan_work
from .impact import pending_ids, process
from .overdue import scan_due_stages
from .store import Store, database_path

logger = logging.getLogger(__name__)


OVERDUE_SCAN_SECONDS = 60


def monitor_deadlines(stop):
    while not stop.is_set():
        path = database_path()
        if path.is_file():
            try:
                with closing(Store(path).connect()) as db:
                    scan_due_stages(db)
            except sqlite3.Error:
                logger.warning("M3 超时扫描等待本地数据库可用", exc_info=True)
        stop.wait(OVERDUE_SCAN_SECONDS)


def recover(stop):
    while not stop.wait(2):
        path = database_path()
        base = os.environ.get("M3_D_BASE_URL")
        token = os.environ.get("M3_D_SERVICE_TOKEN")
        if not base or not token or not path.is_file():
            continue
        try:
            store = Store(path)
            jobs = pending_ids(store)
            closing_orders = cleanup.pending(store)
            planning = plan_work.pending(store)
            if jobs or closing_orders or planning:
                with httpx.Client(base_url=base, timeout=5, trust_env=False) as client:
                    for job in jobs:
                        if stop.is_set():
                            break
                        process(store, client, "Bearer " + token, job)
                    for actor, key in planning:
                        if stop.is_set():
                            break
                        plan_work.advance(store, client, "Bearer " + token, actor, key)
                    for actor, key in closing_orders:
                        if stop.is_set():
                            break
                        cleanup.advance(store, client, "Bearer " + token, actor, key)
        except sqlite3.Error:
            logger.warning("M3 资源同步等待本地数据库可用")


def deliver_events(stop, send_next, name):
    base = os.environ.get("M3_D_BASE_URL")
    token = os.environ.get("M3_D_SERVICE_TOKEN")
    if not base or not token:
        return
    store = Store(database_path())
    with httpx.Client(base_url=base, timeout=8, trust_env=False) as client:
        while not stop.is_set():
            try:
                if store.path.is_file() and send_next(store, client, token):
                    continue
            except sqlite3.Error:
                logger.warning("M3 %s交接等待本地数据库可用", name)
            stop.wait(1)


@asynccontextmanager
async def lifespan(app):
    stop = Event()
    thread = Thread(
        target=recover, args=(stop,), name="m3-resource-recovery", daemon=True
    )
    deadlines = Thread(
        target=monitor_deadlines, args=(stop,), name="m3-overdue-scan", daemon=True
    )
    mail = Thread(
        target=deliver_events,
        args=(stop, notifications.send_next, "邮件"),
        name="m3-repair-mail",
        daemon=True,
    )
    auditor = Thread(
        target=deliver_events,
        args=(stop, audit.send_next, "审计"),
        name="m3-audit",
        daemon=True,
    )
    auditor.start()
    mail.start()
    thread.start()
    deadlines.start()
    try:
        yield
    finally:
        stop.set()
        # A bounded D call may still be returning when shutdown begins.

        await asyncio.gather(
            asyncio.to_thread(thread.join),
            asyncio.to_thread(deadlines.join),
            asyncio.to_thread(mail.join),
            asyncio.to_thread(auditor.join),
        )
