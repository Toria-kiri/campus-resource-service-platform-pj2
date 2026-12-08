"""Explicit test-only identity substitute for real-HTTP query verification.

Never imported by backend.runtime or D's production entry. Does not implement D01,
D02 or login. Run only with --app-dir tests d_query_sandbox:create_app --factory.
"""

import os
import secrets

from fastapi import Request

from backend.modules.d.main import app
from backend.modules.d.query_api import QueryAccess, QueryError, query_access
from backend.runtime.config import ROOT, ConfigurationError, Settings

SANDBOX_ROOT = ROOT / "tmp/d-query-sandbox"
ROOMS = frozenset({"101", "102", "103", "201", "202", "203", "301", "302", "303"})


def create_app():
    settings = Settings.load()
    if settings.environment != "test" or not settings.d_database.is_relative_to(
        SANDBOX_ROOT.resolve()
    ):
        raise ConfigurationError(
            "查询测试替身仅允许CAMPUS_ENV=test及tmp/d-query-sandbox下的隔离数据库"
        )
    token = os.environ.get("D_QUERY_SANDBOX_TOKEN", "")
    if len(token) < 32:
        raise ConfigurationError("必须显式生成至少32字符的D_QUERY_SANDBOX_TOKEN")
    limited = os.environ.get("D_QUERY_SANDBOX_LIMITED_TOKEN", "")
    denied = os.environ.get("D_QUERY_SANDBOX_DENIED_TOKEN", "")
    if any(t and (len(t) < 32 or t == token) for t in (limited, denied)) or (
        limited and limited == denied
    ):
        raise ConfigurationError("可选测试令牌必须至少32字符且各不相同")

    def sandbox_access(request: Request):
        scheme, _, credential = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not credential:
            raise QueryError(401, "UNAUTHENTICATED", "缺少隔离测试凭据")
        if secrets.compare_digest(credential, token):
            return QueryAccess(ROOMS)
        if limited and secrets.compare_digest(credential, limited):
            return QueryAccess(frozenset({"101"}))
        if denied and secrets.compare_digest(credential, denied):
            raise QueryError(403, "FORBIDDEN", "隔离测试身份没有查询权限")
        raise QueryError(401, "UNAUTHENTICATED", "隔离测试凭据无效")

    app.dependency_overrides[query_access] = sandbox_access
    return app
