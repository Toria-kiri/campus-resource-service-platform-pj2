"""D-owned account and session persistence. No raw passwords or tokens are stored."""

import base64
import hashlib
import hmac
import secrets
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from uuid import uuid4

from database.migrate import connect_existing

SESSION_SECONDS = 8 * 60 * 60


class IdentityError(Exception):
    def __init__(self, status, code, message):
        self.status = status
        self.code = code
        self.message = message


def unauthorized():
    return IdentityError(401, "UNAUTHENTICATED", "账号或凭据无效")


def conflict():
    return IdentityError(409, "CONFLICT", "账号已存在或原请求不能重放")


def password_hash(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024 * 1024
    )


def token_digest(token):
    return hashlib.sha256(token.encode()).digest()


@contextmanager
def identity_db(path, *, write=False):
    with closing(connect_existing(path, readonly=not write)) as db:
        db.row_factory = sqlite3.Row
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db


def register(path, key, student_number, email, password):
    salt = secrets.token_bytes(16)
    digest = password_hash(password, salt)
    # Check again under the write lock. Do not hold a write lock while hashing.
    with identity_db(path, write=True) as db:
        old = db.execute(
            "SELECT * FROM d_id_users WHERE account=? OR registration_key=?",
            (student_number, key),
        ).fetchone()
        if not old:
            user_id = uuid4().hex
            db.execute(
                """INSERT INTO d_id_users
                   (user_id,account,student_number,email,password_salt,password_hash,
                    registration_key,registration_email) VALUES (?,?,?,?,?,?,?,?)""",
                (
                    user_id,
                    student_number,
                    student_number,
                    email,
                    salt,
                    digest,
                    key,
                    email,
                ),
            )
            return {"userId": user_id, "studentNumber": student_number, "email": email}
    if (
        old["registration_key"] != key
        or old["student_number"] != student_number
        or old["registration_email"] != email
        or not hmac.compare_digest(
            old["password_hash"], password_hash(password, old["password_salt"])
        )
    ):
        raise conflict()
    return {
        "userId": old["user_id"],
        "studentNumber": old["student_number"],
        "email": old["registration_email"],
    }


def session_token(password, nonce):
    # A separate KDF salt keeps session digests from providing a cheap offline
    # password check if the database is exposed. The raw token is never stored.
    return base64.urlsafe_b64encode(password_hash(password, nonce)).decode().rstrip("=")


def login(path, key, account, password):
    with identity_db(path) as db:
        user = db.execute(
            "SELECT * FROM d_id_users WHERE account=?", (account,)
        ).fetchone()
    digest = password_hash(password, user["password_salt"] if user else bytes(16))
    if not user or not hmac.compare_digest(user["password_hash"], digest):
        raise unauthorized()
    user_id = user["user_id"]
    now = int(datetime.now(UTC).timestamp())
    candidate_nonce = secrets.token_bytes(32)
    candidate_token = session_token(password, candidate_nonce)
    with identity_db(path, write=True) as db:
        current = db.execute(
            "SELECT password_hash FROM d_id_users WHERE user_id=?", (user_id,)
        ).fetchone()
        if not current or not hmac.compare_digest(current["password_hash"], digest):
            raise unauthorized()
        session = db.execute(
            "SELECT * FROM d_id_sessions WHERE user_id=? AND login_key=?",
            (user_id, key),
        ).fetchone()
        if session:
            if session["logout_key"] is not None or session["expires_at"] <= now:
                raise conflict()
            nonce, expires = session["login_nonce"], session["expires_at"]
        else:
            nonce, expires = candidate_nonce, now + SESSION_SECONDS
            db.execute(
                """INSERT INTO d_id_sessions
                   (token_digest,user_id,login_key,login_nonce,expires_at)
                   VALUES (?,?,?,?,?)""",
                (token_digest(candidate_token), user_id, key, nonce, expires),
            )
    token = session_token(password, nonce) if session else candidate_token
    return {
        "userId": user_id,
        "expiresAt": datetime.fromtimestamp(expires, UTC).isoformat(),
        "accessToken": token,
        "tokenType": "Bearer",
    }


def read_session(db, token, *, logout_key=None):
    session = db.execute(
        "SELECT * FROM d_id_sessions WHERE token_digest=?", (token_digest(token),)
    ).fetchone()
    if (
        not session
        or session["expires_at"] <= int(datetime.now(UTC).timestamp())
        or (session["logout_key"] is not None and session["logout_key"] != logout_key)
    ):
        raise unauthorized()
    return session


def logout(path, token, key):
    with identity_db(path, write=True) as db:
        session = read_session(db, token, logout_key=key)
        if session["logout_key"] is None:
            db.execute(
                "UPDATE d_id_sessions SET logout_key=? WHERE token_digest=?",
                (key, session["token_digest"]),
            )
    return {"loggedOut": True}


def context(path, token):
    with identity_db(path) as db:
        session = read_session(db, token)
        user = db.execute(
            "SELECT student_number FROM d_id_users WHERE user_id=?",
            (session["user_id"],),
        ).fetchone()
        rooms = (
            [
                row["room_id"]
                for row in db.execute("SELECT room_id FROM d_rooms ORDER BY room_id")
            ]
            if user["student_number"] is not None
            else []
        )
    return {"userId": session["user_id"], "permissions": [], "roomScopes": rooms}
