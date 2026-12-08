"""Explicit local configuration without loading secrets on import."""

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
MODULES = {"d": 8000, "m1": 8001, "m2": 8002, "m3": 8003}


class ConfigurationError(ValueError):
    """A safe-to-display configuration error, never including values."""


def load_env_file(path: Path) -> None:
    """Read an explicitly selected file. Existing environment wins."""
    values = {}
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        raise ConfigurationError("无法读取指定配置文件") from None
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not re.fullmatch(r"[A-Z][A-Z0-9_]*", key) or key in values:
            raise ConfigurationError(f"配置文件第{number}行格式错误或变量重复")
        if value.startswith(("'", '"')):
            if len(value) < 2 or value[-1] != value[0]:
                raise ConfigurationError(f"配置文件第{number}行引号不完整")
            value = value[1:-1]
        values[key] = value
    for key, value in values.items():
        os.environ.setdefault(key, value)


def configured_path(value: str) -> Path:
    path = Path(value).expanduser()
    return (path if path.is_absolute() else ROOT / path).resolve()


@dataclass(frozen=True)
class Settings:
    environment: str
    d_database: Path

    @classmethod
    def load(cls):
        environment = os.environ.get("CAMPUS_ENV", "")
        if environment not in {"development", "test", "production"}:
            raise ConfigurationError("CAMPUS_ENV必须明确为development/test/production")
        value = os.environ.get("D_DB_PATH", "").strip()
        if not value or value == ":memory:":
            raise ConfigurationError("D_DB_PATH必须为独立持久数据库文件路径")
        database = configured_path(value)
        for module in ("m1", "m2", "m3"):
            other = configured_path(
                os.environ.get(f"{module.upper()}_DB_PATH", f"tmp/{module}/db.sqlite3")
            )
            if database == other:
                raise ConfigurationError("D_DB_PATH不得与其他模块数据库路径相同")
        if database.is_dir():
            raise ConfigurationError("D_DB_PATH不能指向目录")
        address_names = [f"{module.upper()}_BASE_URL" for module in MODULES]
        address_names.append("M3_D_BASE_URL")
        for name in address_names:
            if name in os.environ:
                try:
                    url = urlsplit(os.environ[name])
                    valid = (
                        url.scheme in {"http", "https"}
                        and bool(url.hostname)
                        and url.username is None
                        and url.password is None
                        and not url.query
                        and not url.fragment
                    )
                    _ = url.port
                except ValueError:
                    valid = False
                if not valid:
                    raise ConfigurationError(f"{name}必须为不含凭据的HTTP地址")
        return cls(environment, database)


def listen_address(module: str) -> tuple[str, int]:
    host = os.environ.get(f"{module.upper()}_HOST", "127.0.0.1").strip()
    try:
        port = int(os.environ.get(f"{module.upper()}_PORT", str(MODULES[module])))
    except ValueError:
        raise ConfigurationError(f"{module.upper()}_PORT必须为整数") from None
    if not host or not 1 <= port <= 65535:
        raise ConfigurationError(f"{module.upper()}_HOST或PORT无效")
    return host, port
