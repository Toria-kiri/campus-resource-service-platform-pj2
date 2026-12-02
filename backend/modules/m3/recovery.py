"""Recover durable M3 resource writes independently of browser sessions."""

import asyncio
import logging
import os
import sqlite3
from contextlib import asynccontextmanager
from threading import Event, Thread

import httpx

from . import cleanup
from .impact import pending_ids, process
from .store import Store, database_path

logger = logging.getLogger(__name__)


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
    thread.start()
    try:
        yield
    finally:
        stop.set()
        # A bounded D call may still be returning when shutdown begins.

        await asyncio.to_thread(thread.join)
