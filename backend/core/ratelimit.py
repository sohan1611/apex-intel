"""Rate-limit tier selection and bucket-key helpers."""

import logging

import jwt
from fastapi import Request
from slowapi.util import get_remote_address

from backend.config.settings import settings


logger = logging.getLogger(__name__)


def get_rate_limit_key(request: Request) -> str:
    """Return a rate-limit bucket key containing the user's tier and identity."""
    authorization = request.headers.get("Authorization")
    if not authorization or not authorization.startswith("Bearer "):
        return f"FREE:{get_remote_address(request)}"

    token = authorization.split(" ", 1)[1]
    try:
        # Signature verification stays off here: auth validates the token separately.
        payload = jwt.decode(token, options={"verify_signature": False})
        tier = "ADMIN" if payload.get("is_admin") else payload.get("tier") or "FREE"
        identity = payload.get("sub") or get_remote_address(request)
        return f"{tier}:{identity}"
    except Exception as e:
        logger.debug(f"Rate limit JWT parse error: {e}")
        return f"FREE:{get_remote_address(request)}"


def get_user_rate_limit(key: str) -> str:
    """Return the rate limit appropriate for the tier encoded in a bucket key."""
    tier = key.split(":", 1)[0]
    if tier == "ADMIN":
        return settings.RATE_LIMIT_ADMIN
    if tier == "PRO":
        return settings.RATE_LIMIT_PRO
    if tier == "PRO_LITE":
        return settings.RATE_LIMIT_PRO_LITE
    return settings.RATE_LIMIT_FREE
