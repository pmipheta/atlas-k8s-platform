"""HTTP Basic authentication for the authenticated operator console."""

from __future__ import annotations

import base64
import binascii
import hmac
from dataclasses import dataclass, field


@dataclass(frozen=True)
class AuthSettings:
    username: str
    password: str = field(repr=False)

    def __post_init__(self) -> None:
        if not (1 <= len(self.username) <= 64) or any(ord(c) < 33 or ord(c) > 126 for c in self.username) or ":" in self.username:
            raise ValueError("auth username must be 1-64 printable ASCII characters without colon or whitespace")
        if not (16 <= len(self.password) <= 256) or any(ord(c) < 33 or ord(c) > 126 for c in self.password):
            raise ValueError("auth password must be 16-256 printable ASCII characters without whitespace")


def verify_basic_authorization(header: str | None, credentials: AuthSettings | None) -> bool:
    """Validate RFC7617 Basic credentials with constant-time secret comparison."""
    if credentials is None:
        return True
    if not header or len(header) > 4096:
        return False
    scheme, separator, encoded = header.partition(" ")
    if not separator or scheme.lower() != "basic" or not encoded.strip():
        return False
    try:
        decoded = base64.b64decode(encoded.strip(), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return False
    username, colon, password = decoded.partition(":")
    if not colon:
        return False
    user_ok = hmac.compare_digest(username.encode("utf-8"), credentials.username.encode("utf-8"))
    password_ok = hmac.compare_digest(password.encode("utf-8"), credentials.password.encode("utf-8"))
    return bool(user_ok and password_ok)
