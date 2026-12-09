"""The public D identity routes; transport models follow the draft D contract."""

from email.errors import HeaderParseError
from email.headerregistry import Address
from typing import Annotated

from fastapi import APIRouter, Header, Request, Response
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from . import identity
from .query_api import failure

RequiredText = Annotated[str, StringConstraints(min_length=1)]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=200)]
router = APIRouter()


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Register(Body):
    studentNumber: RequiredText
    email: RequiredText
    password: RequiredText

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        try:
            address = Address(addr_spec=value)
            if not address.username or not address.domain or address.addr_spec != value:
                raise ValueError
        except (ValueError, IndexError, HeaderParseError) as error:
            raise ValueError("邮件地址格式不正确") from error
        return value


class Login(Body):
    account: RequiredText
    password: RequiredText


def bearer(request):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token or any(c.isspace() for c in token):
        raise identity.unauthorized()
    return token


def path(request):
    return request.app.state.settings.d_database


@router.post("/api/v1/d/accounts/students", status_code=201, operation_id="D32")
def register(request: Request, body: Register, key: Key):
    return identity.register(
        path(request), key, body.studentNumber, body.email, body.password
    )


@router.post("/api/v1/d/sessions", operation_id="D33")
def login(request: Request, response: Response, body: Login, key: Key):
    response.headers["Cache-Control"] = "no-store"
    return identity.login(path(request), key, body.account, body.password)


@router.post("/api/v1/d/sessions/logout", operation_id="D34")
def logout(request: Request, key: Key):
    return identity.logout(path(request), bearer(request), key)


@router.get("/api/v1/d/context", operation_id="D01")
def context(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return identity.context(path(request), bearer(request))


async def identity_error(request, error):
    return failure(request, error.status, error.code, error.message)


def install_identity(app):
    app.include_router(router)
    app.add_exception_handler(identity.IdentityError, identity_error)
