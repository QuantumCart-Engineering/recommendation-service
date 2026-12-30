import base64
import hashlib
import hmac
import json
import time
from typing import Optional

from fastapi import Header, HTTPException

from app.core.config import settings


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def verify_access_token(token: str, secret: str) -> str:
    parts = token.split(".")
    if len(parts) != 3 or not secret:
        raise ValueError("Invalid token")
    header_b64, payload_b64, signature_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64))
        if header.get("alg") != "HS256":
            raise ValueError("Unsupported token algorithm")
        expected = hmac.new(
            secret.encode("utf-8"),
            f"{header_b64}.{payload_b64}".encode("ascii"),
            hashlib.sha256,
        ).digest()
        actual = _b64url_decode(signature_b64)
        if not hmac.compare_digest(expected, actual):
            raise ValueError("Invalid token signature")
        payload = json.loads(_b64url_decode(payload_b64))
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid token") from exc

    exp = payload.get("exp")
    if exp is not None:
        try:
            if float(exp) <= time.time():
                raise ValueError("Token expired")
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid token expiration") from exc

    user_id = payload.get("userId")
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("Token missing userId")
    return user_id.strip()


def resolve_authenticated_user_id(
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[str] = Header(default=None, alias="x-user-id"),
) -> Optional[str]:
    if authorization is not None and authorization.strip():
        parts = authorization.strip().split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise HTTPException(status_code=401, detail="Invalid authentication header")
        try:
            return verify_access_token(parts[1], settings.jwt_secret)
        except ValueError:
            raise HTTPException(status_code=401, detail="Invalid or expired token")
    return x_user_id.strip() if x_user_id and x_user_id.strip() else None
