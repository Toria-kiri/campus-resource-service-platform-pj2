"""Explicit, atomic demo insertion; never resets existing configuration."""

import argparse
import json
import re
import sqlite3
import sys
from contextlib import closing
from datetime import time
from pathlib import Path

from backend.runtime.config import ConfigurationError
from database.migrate import (
    MigrationError,
    check_ready,
    connect_existing,
    maintenance_settings,
)

DEMO = Path(__file__).resolve().parent / "seeds/demo-resources.json"
ROOMS = {"101", "102", "103", "201", "202", "203", "301", "302", "303"}
WHOLE_ROOMS = {"202", "203", "301", "302", "303"}


def validate_demo(data):
    if data.get("dataset") != "SYNTHETIC_DEMO_ONLY":
        raise ValueError("仅允许明确标记的合成演示资料")
    rooms, seats = data["rooms"], data["seats"]
    if len(rooms) != 9 or {r["roomId"] for r in rooms} != ROOMS:
        raise ValueError("教室集合错误")
    if len(seats) != 450 or len({s["seatId"] for s in seats}) != 450:
        raise ValueError("座位总数或唯一编号错误")
    for room in rooms:
        rid = room["roomId"]
        purposes = ["PERSONAL", "WHOLE_ROOM"] if rid in WHOLE_ROOMS else ["PERSONAL"]
        if (
            room["capacity"] != 50
            or room["effectiveCapacity"] != 50
            or room["code"] != rid
            or room["purposes"] != purposes
            or not room["name"].strip()
            or not room["building"].strip()
            or room["disabled"] is not False
            or room["archived"] is not False
            or room["version"] != 1
        ):
            raise ValueError("教室演示字段错误")
        windows = room["openingWindows"]
        if windows != [{"start": "07:00", "end": "22:00"}]:
            raise ValueError("初始开放时间错误")
        for window in windows:
            if time.fromisoformat(window["start"]) >= time.fromisoformat(window["end"]):
                raise ValueError("开放时间倒置")
        codes = {s["code"] for s in seats if s["roomId"] == rid}
        if codes != {f"{i:02}" for i in range(1, 51)}:
            raise ValueError("教室座位编号不完整")
    for seat in seats:
        if (
            seat["roomId"] not in ROOMS
            or not re.fullmatch(r"0[1-9]|[1-4][0-9]|50", seat["code"])
            or seat["seatId"] != seat["roomId"] + seat["code"]
            or type(seat["hasSocket"]) is not bool
            or seat["hasSocket"] != (int(seat["code"]) <= 20)
            or seat["disabled"] is not False
            or seat["archived"] is not False
            or seat["version"] != 1
        ):
            raise ValueError("座位演示字段错误")


def seed(path: Path, source: Path = DEMO):
    data = json.loads(source.read_text(encoding="utf-8"))
    validate_demo(data)
    check_ready(path)
    with closing(connect_existing(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            for room in data["rooms"]:
                db.execute(
                    "INSERT INTO d_rooms "
                    "(room_id,code,name,building,capacity,supports_personal,"
                    "supports_whole_room,disabled,archived,version) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(room_id) DO NOTHING",
                    (
                        room["roomId"],
                        room["code"],
                        room["name"],
                        room["building"],
                        room["capacity"],
                        1,
                        int("WHOLE_ROOM" in room["purposes"]),
                        0,
                        0,
                        room["version"],
                    ),
                )
                window = room["openingWindows"][0]
                db.execute(
                    "INSERT INTO d_room_opening_windows(room_id,start_time,end_time) "
                    "VALUES (?,?,?) "
                    "ON CONFLICT(room_id) DO NOTHING",
                    (room["roomId"], window["start"], window["end"]),
                )
            for seat in data["seats"]:
                db.execute(
                    "INSERT INTO d_seats "
                    "(seat_id,room_id,code,has_socket,disabled,archived,version) "
                    "VALUES (?,?,?,?,?,?,?) "
                    "ON CONFLICT(seat_id) DO NOTHING",
                    (
                        seat["seatId"],
                        seat["roomId"],
                        seat["code"],
                        int(seat["hasSocket"]),
                        0,
                        0,
                        seat["version"],
                    ),
                )
            db.execute(
                "INSERT INTO d_reservation_policy(policy_id,max_hours,version) "
                "VALUES ('M1',4,1) "
                "ON CONFLICT(policy_id) DO NOTHING"
            )
            db.commit()
        except Exception:
            db.rollback()
            raise


def main():
    parser = argparse.ArgumentParser(description="显式导入合成演示数据；禁止生产环境")
    parser.add_argument("--env-file", type=Path)
    args = parser.parse_args()
    try:
        settings = maintenance_settings(args)
        seed(settings.d_database)
    except (ConfigurationError, MigrationError) as error:
        print(f"演示初始化失败：{error}", file=sys.stderr)
        return 1
    except (
        sqlite3.Error,
        OSError,
        ValueError,
        KeyError,
        TypeError,
    ):
        print("演示初始化失败：检查配置、迁移及演示资料；未报告成功", file=sys.stderr)
        return 1
    print("合成演示资料初始化完成；已有记录及配置保持原值，不代表真实学校信息")
    return 0


if __name__ == "__main__":
    sys.exit(main())
