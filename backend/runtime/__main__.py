"""Uniform launch command; imports no other module's internal services."""

import argparse
import os
import sys
from pathlib import Path

import uvicorn

from .config import (
    MODULES,
    ConfigurationError,
    Settings,
    listen_address,
    load_env_file,
)


def main():
    parser = argparse.ArgumentParser(description="启动一个模块，不自动迁移或导入数据")
    parser.add_argument("module", choices=MODULES)
    parser.add_argument("--env-file", type=Path)
    args = parser.parse_args()
    try:
        if args.env_file:
            load_env_file(args.env_file)
        Settings.load()
        host, port = listen_address(args.module)
        # Preserve M3's existing variable names; do not introduce an auth fake.
        if "M3_D_BASE_URL" not in os.environ and "D_BASE_URL" in os.environ:
            os.environ["M3_D_BASE_URL"] = os.environ["D_BASE_URL"]
    except ConfigurationError as error:
        print(str(error), file=sys.stderr)
        return 2
    uvicorn.run(f"backend.modules.{args.module}.main:app", host=host, port=port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
