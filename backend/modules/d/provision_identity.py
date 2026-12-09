"""Explicit D identity initialization for local development and tests."""

import argparse
import getpass
import sqlite3
import sys
from pathlib import Path

from backend.runtime.config import ConfigurationError
from database.migrate import MigrationError, check_ready, maintenance_settings

from .identity import IdentityError
from .identity_api import validate_email
from .rbac import provision


def main():
    parser = argparse.ArgumentParser(description="为独立开发/测试 D 库初始化非学生账号")
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--account", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--display-name", required=True)
    parser.add_argument("--identity-admin", action="store_true")
    args = parser.parse_args()

    try:
        settings = maintenance_settings(args)
        check_ready(settings.d_database)
        email = validate_email(args.email)
        if (
            not sys.stdin.isatty()
            or not args.account.strip()
            or not args.display_name.strip()
        ):
            raise ConfigurationError("需要交互终端及非空账号和显示名称")
        password = getpass.getpass("输入新密码：")
        if not password or getpass.getpass("再次输入新密码：") != password:
            raise ConfigurationError("两次密码须一致且不为空")
        user_id = provision(
            settings.d_database,
            args.account,
            email,
            password,
            args.display_name,
            identity_admin=args.identity_admin,
        )
    except (ConfigurationError, IdentityError, MigrationError) as error:
        print(
            str(error) if not isinstance(error, IdentityError) else error.message,
            file=sys.stderr,
        )
        return 1
    except ValueError:
        print("邮件地址格式不正确", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error):
        print("身份初始化失败，请检查 D 库访问权限及迁移状态", file=sys.stderr)
        return 1
    print(f"已初始化 D 用户：{user_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
