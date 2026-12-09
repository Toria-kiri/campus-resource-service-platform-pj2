"""Explicit development/test provisioning. Passwords are entered interactively."""

import argparse
import sqlite3
from getpass import getpass
from pathlib import Path

from database.migrate import check_ready, maintenance_settings

from .identity import IdentityError, provision_staff
from .identity_api import checked_email


def main():
    parser = argparse.ArgumentParser(
        description="在隔离开发或测试数据库创建工作人员账号"
    )
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--account", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--identity-admin", action="store_true")
    args = parser.parse_args()
    try:
        settings = maintenance_settings(args)
        check_ready(settings.d_database)
        email = checked_email(args.email)
        if not args.account.strip() or not args.name.strip():
            raise ValueError("账号和显示名均不能为空")
        password = getpass("密码：")
        if not password or password != getpass("再次输入密码："):
            raise ValueError("密码为空或两次输入不同")
        user_id = provision_staff(
            settings.d_database,
            args.account,
            password,
            email,
            args.name,
            administrator=args.identity_admin,
        )
    except (IdentityError, ValueError, OSError, sqlite3.Error):
        parser.exit(1, "账号创建失败，请检查环境、迁移和输入，或确认账号是否已存在。\n")
    print(user_id)


if __name__ == "__main__":
    main()
