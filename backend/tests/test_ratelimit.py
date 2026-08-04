import inspect
from types import SimpleNamespace

import jwt

from backend.config.settings import settings
from backend.core.ratelimit import get_rate_limit_key, get_user_rate_limit


def make_request(authorization: str | None = None) -> SimpleNamespace:
    headers = {} if authorization is None else {"Authorization": authorization}
    return SimpleNamespace(headers=headers, client=SimpleNamespace(host="127.0.0.1"))


def make_token(payload: dict) -> str:
    return jwt.encode(payload, "test-secret", algorithm="HS256")


def test_get_rate_limit_key_without_authorization_is_free():
    assert get_rate_limit_key(make_request()).startswith("FREE:")


def test_get_rate_limit_key_with_non_bearer_authorization_is_free():
    assert get_rate_limit_key(make_request("Basic abc")).startswith("FREE:")


def test_get_rate_limit_key_with_garbage_token_is_free():
    assert get_rate_limit_key(make_request("Bearer not-a-token")).startswith("FREE:")


def test_get_rate_limit_key_uses_pro_tier_and_subject():
    user_id = "550e8400-e29b-41d4-a716-446655440000"
    token = make_token({"tier": "PRO", "sub": user_id})

    assert get_rate_limit_key(make_request(f"Bearer {token}")) == f"PRO:{user_id}"


def test_get_rate_limit_key_admin_tier_overrides_claimed_tier():
    token = make_token({"tier": "PRO", "is_admin": True, "sub": "admin-id"})

    assert get_rate_limit_key(make_request(f"Bearer {token}")).startswith("ADMIN:")


def test_get_user_rate_limit_maps_tiers():
    assert get_user_rate_limit("PRO:abc") == settings.RATE_LIMIT_PRO
    assert get_user_rate_limit("PRO_LITE:abc") == settings.RATE_LIMIT_PRO_LITE
    assert get_user_rate_limit("ADMIN:abc") == settings.RATE_LIMIT_ADMIN
    assert get_user_rate_limit("FREE:abc") == settings.RATE_LIMIT_FREE


def test_get_user_rate_limit_malformed_key_is_free():
    assert get_user_rate_limit("garbage") == settings.RATE_LIMIT_FREE


def test_slowapi_parameter_name_contract():
    # slowapi dispatches on these exact names, so renaming them silently breaks limits.
    assert "key" in inspect.signature(get_user_rate_limit).parameters
    assert "request" in inspect.signature(get_rate_limit_key).parameters
