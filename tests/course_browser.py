"""Explicit local browser check. Requires installed frontend dependencies and Edge."""

import argparse
import os
import secrets
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx

from tests.course_demo import D, checked, presentation
from tests.test_m2_http import bearer


@contextmanager
def child(command, **options):
    process = subprocess.Popen(command, **options)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def wait_for(process, read):
    for _ in range(150):
        if process.poll() is not None:
            raise RuntimeError("演示进程启动失败，请检查端口和依赖。")
        if value := read():
            return value
        time.sleep(0.1)
    raise TimeoutError("等待本地演示进程超时")


def main():
    parser = argparse.ArgumentParser(description="本机四服务 Edge 验收")
    scenarios = parser.add_mutually_exclusive_group()
    scenarios.add_argument(
        "--m3-only", action="store_true", help="只跑单座报修、预估更新及审计"
    )
    scenarios.add_argument(
        "--cross-repair", action="store_true", help="验证整室维修停用联动"
    )
    args = parser.parse_args()
    edge = os.environ.get(
        "COURSE_EDGE", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    )
    if not Path(edge).is_file():
        raise SystemExit("请用 COURSE_EDGE 指定 Edge 可执行文件。")
    password = secrets.token_urlsafe(16)
    with (
        presentation(password) as (clients, tokens, clock, body),
        tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile,
    ):
        env = os.environ.copy()
        for key, client in clients.items():
            env["CAMPUS_" + key.upper() + "_URL"] = str(client.base_url).rstrip("/")
        base = "http://127.0.0.1:18367"

        def vite_ready():
            try:
                return httpx.get(base, timeout=0.5, trust_env=False).status_code == 200
            except httpx.HTTPError:
                return False

        port_file = Path(profile) / "DevToolsActivePort"
        with (
            child(
                [
                    "node",
                    "node_modules/vite/bin/vite.js",
                    "--port",
                    "18367",
                    "--strictPort",
                    "--host",
                    "127.0.0.1",
                ],
                cwd="frontend",
                env=env,
            ) as vite,
        ):
            wait_for(vite, vite_ready)
            with child(
                [
                    edge,
                    "--edge-skip-compat-layer-relaunch",
                    "--headless=new",
                    "--no-first-run",
                    "--disable-gpu",
                    "--user-data-dir=" + profile,
                    "--remote-debugging-port=0",
                    base + "/#/seats",
                ],
                stderr=subprocess.DEVNULL,
            ) as browser:
                port = wait_for(
                    browser,
                    lambda: (
                        port_file.exists()
                        and port_file.read_text().partition("\n")[0].strip()
                    ),
                )
                worker = checked(
                    clients["d"].get(
                        D + "/context", headers=bearer(tokens["technician"])
                    )
                )["userId"]
                subprocess.run(
                    ["node", "tests/course_browser.mjs"],
                    env=dict(
                        os.environ,
                        DEMO_DAY=body["startAt"][:10],
                        DEMO_PASS=password,
                        DEMO_KEY=clock.secret,
                        DEMO_PORT=port,
                        DEMO_REPAIR_WORKER=worker,
                        DEMO_M3_ONLY="1" if args.m3_only else "0",
                        DEMO_CROSS_REPAIR="1" if args.cross_repair else "0",
                    ),
                    check=True,
                    timeout=210,
                )
                browser.wait(timeout=10)


if __name__ == "__main__":
    main()
