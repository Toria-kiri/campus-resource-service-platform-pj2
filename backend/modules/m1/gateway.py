"""M1 to D over authenticated HTTP only."""

import os
from uuid import uuid4

import httpx
from fastapi import HTTPException

from backend.runtime.delegation import reference


class Unavailable(Exception):
    pass


class Gateway:
    def __init__(self):
        self.service = os.environ.get("M1_D_SERVICE_TOKEN", "")
        self.base = os.environ.get("D_BASE_URL", "").rstrip("/")
        self.client = httpx.Client(timeout=4, trust_env=False)

    def call(self, path, *, user=None, body=None, key=None, params=None):
        credential = self.service if user is None else user
        if not self.base or not credential:
            raise Unavailable()
        prefix = "/service/v1/d" if user is None else "/api/v1/d"
        headers = {"Authorization": "Bearer " + credential}
        if body is not None:
            headers["Idempotency-Key"] = key or uuid4().hex
        try:
            response = self.client.request(
                "GET" if body is None else "POST",
                self.base + prefix + path,
                headers=headers,
                params=params,
                json=body,
            )
            if response.status_code in (400, 401, 403, 404, 409, 422):
                if user is None and response.status_code == 401:
                    raise Unavailable()
                raise HTTPException(
                    response.status_code,
                    {
                        400: "请求参数不正确",
                        401: "请重新登录",
                        403: "无权执行此操作",
                        404: "资源不存在",
                        409: "座位、教室或个人时段冲突",
                        422: "请检查教室、座位和时间",
                    }[response.status_code],
                )
            if response.status_code not in (200, 201, 202):
                raise Unavailable()
            data = response.json()
            if not isinstance(data, dict):
                raise Unavailable()
            return data
        except (httpx.HTTPError, ValueError) as error:
            raise Unavailable() from error

    def delegation(self, token, actor, room, action="M1_RESERVE"):
        proof = {
            "actorId": actor,
            "authorizationRef": reference(token, "M1", actor, action, room),
        }
        result = self.call(
            "/authorization-checks",
            body=dict(action=action, roomId=room, delegation=proof),
        )
        if result.get("allowed") is not True:
            raise HTTPException(403, "没有该教室的操作权限")
        return proof
