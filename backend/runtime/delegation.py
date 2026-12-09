"""Encoding for D02's opaque, action-bound authorization reference."""

import hashlib
import hmac
import json


def proof_key(token: str) -> bytes:
    return hashlib.sha256(b"campus-delegation-key-v1\0" + token.encode()).digest()


def signature(key: bytes, module: str, actor: str, action: str, room: str) -> str:
    message = json.dumps([module, actor, action, room], separators=(",", ":")).encode()
    return hmac.new(key, b"campus-delegation-v1\0" + message, "sha256").hexdigest()


def reference(token: str, module: str, actor: str, action: str, room: str) -> str:
    selector = hashlib.sha256(token.encode()).hexdigest()
    return f"v1.{selector}.{signature(proof_key(token), module, actor, action, room)}"
