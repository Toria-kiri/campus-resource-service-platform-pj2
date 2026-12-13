"""Daily classroom check-in codes owned by D."""
import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

SHANGHAI = timezone(timedelta(hours=8))

def day_now():
    return datetime.now(SHANGHAI)

def code(room_id: str, moment: datetime | None = None) -> str:
    current = moment or day_now()
    day = current.date().isoformat()
    secret = os.environ.get("D_CHECKIN_CODE_SECRET", "development-checkin-secret").encode()
    digest = hmac.new(secret, f"{day}:{room_id}".encode(), hashlib.sha256).digest()
    return f"{int.from_bytes(digest[:4], 'big') % 1_000_000:06d}"

def display(room_id: str):
    current = day_now()
    tomorrow = current.date() + timedelta(days=1)
    expires = datetime.combine(tomorrow, datetime.min.time(), SHANGHAI)
    return {"roomId": room_id, "code": code(room_id, current), "validDate": current.date().isoformat(), "expiresAt": expires.isoformat(), "_ref": uuid4().hex}

def verify(room_id: str, supplied: str) -> bool:
    return hmac.compare_digest(code(room_id), supplied)
