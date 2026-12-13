"""Encoding for D02's opaque, action-bound authorization reference."""

import hashlib
import hmac
import json


def proof_key(token: str) -> bytes:
    return hashlib.sha256(b"campus-delegation-key-v1\0" + token.encode()).digest()


def signature(
    key: bytes, module: str, actor: str, action: str, room: str, *, applicant_id=None
) -> str:
    fields = [module, actor, action, room]
    if applicant_id is not None:
        fields.extend(("M2_APPLICANT_STUDENT_NUMBER", applicant_id))
    message = json.dumps(fields, separators=(",", ":")).encode()
    return hmac.new(key, b"campus-delegation-v1\0" + message, "sha256").hexdigest()


def reference(
    token: str, module: str, actor: str, action: str, room: str, *, applicant_id=None
) -> str:
    selector = hashlib.sha256(token.encode()).hexdigest()
    proof = signature(
        proof_key(token), module, actor, action, room, applicant_id=applicant_id
    )
    return f"v1.{selector}.{proof}"
