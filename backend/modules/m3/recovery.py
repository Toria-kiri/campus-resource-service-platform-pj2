"""Recover durable M3 resource writes independently of browser sessions."""

import asyncio
import logging
import os
import sqlite3
from contextlib import asynccontextmanager, closing
from threading import Event, Thread

import httpx

from . import cleanup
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
            if jobs or closing_orders:
                with httpx.Client(base_url=base, timeout=5, trust_env=False) as client:
                    for job in jobs:
                        if stop.is_set():
                            break
                        process(store, client, "Bearer " + token, job)
                    for actor, key in closing_orders:
                        if stop.is_set():
                            break
                        cleanup.advance(store, client, "Bearer " + token, actor, key)
        except sqlite3.Error:
            logger.warning("M3 资源同步等待本地数据库可用")


@asynccontextmanager
async def lifespan(app):
    stop = Event()
    thread = Thread(
        target=recover, args=(stop,), name="m3-resource-recovery", daemon=True
    )
    deadlines = Thread(
        target=monitor_deadlines, args=(stop,), name="m3-overdue-scan", daemon=True
    )
    thread.start()
    deadlines.start()
    try:
        yield
    finally:
        stop.set()
        # A bounded D call may still be returning when shutdown begins.

        await asyncio.gather(
            asyncio.to_thread(thread.join), asyncio.to_thread(deadlines.join)
        )
