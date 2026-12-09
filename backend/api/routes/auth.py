import logging
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from google.auth.transport import requests
from google.oauth2 import id_token
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.config.settings import settings
from backend.core.enums import SubscriptionStatus, SubscriptionTier
from backend.core.security import create_access_token, get_current_user, get_password_hash, verify_password
from backend.db.connection import get_db
from backend.db.models import AnalysisCredit, Subscription, UsageTracking, User

logger = logging.getLogger(__name__)

router = APIRouter()


class GoogleLoginRequest(BaseModel):
    id_token: str


class RegisterRequest(BaseModel):
    name: str = ""
    email: str = ""
    password: str = ""

    @field_validator("name", "email", "password", mode="before")
    @classmethod
    def require_text(cls, value: object) -> str:
        return value if isinstance(value, str) else ""


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_registration(name: str, email: str, password: str) -> tuple[str, str]:
    name = name.strip()
    email = normalize_email(email)

    if not 1 <= len(name) <= 100:
        raise HTTPException(status_code=400, detail="Please enter your name.")
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    if len(password) > 128:
        raise HTTPException(status_code=400, detail="Password must be at most 128 characters.")
    return name, email


def serialize_user(user: User) -> dict:
    usage = user.usage_tracking
    monthly_reset_date = usage.monthly_reset_date if usage is not None else None
    return {
        "id": str(user.id),
        "email": user.email,
        "name": user.name,
        "avatar": user.avatar,
        "tier": user.subscription.tier if user.subscription is not None else SubscriptionTier.FREE.value,
        "analyses_used": usage.analyses_used if usage is not None else 0,
        "monthly_reset_date": monthly_reset_date.isoformat() if monthly_reset_date is not None else None,
        "purchased_credits": user.analysis_credits.purchased_credits if user.analysis_credits is not None else 0,
        "is_admin": user.is_admin,
    }


def _create_token_response(user: User) -> TokenResponse:
    profile = serialize_user(user)
    access_token = create_access_token(
        data={"sub": profile["id"], "email": profile["email"], "tier": profile["tier"], "is_admin": profile["is_admin"]},
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return TokenResponse(access_token=access_token, user=profile)


def _ensure_user_defaults(user: User) -> None:
    if user.subscription is None:
        user.subscription = Subscription(
            tier=SubscriptionTier.FREE.value,
            status=SubscriptionStatus.ACTIVE.value,
        )
    if user.usage_tracking is None:
        user.usage_tracking = UsageTracking(
            analyses_used=0,
            monthly_reset_date=datetime.now(timezone.utc) + timedelta(days=30),
        )
    if user.analysis_credits is None:
        user.analysis_credits = AnalysisCredit(purchased_credits=0)


async def _find_user_by_email(
    session: AsyncSession, normalized_email: str, *, preferred_email: str | None = None
) -> User | None:
    stmt = select(User).where(func.lower(User.email) == normalized_email)
    if preferred_email is not None:
        # Prefer the original spelling if legacy rows share a normalized address.
        stmt = stmt.order_by((User.email == preferred_email).desc())
    stmt = stmt.order_by((User.email == normalized_email).desc(), User.created_at, User.id).limit(1)
    return (await session.execute(stmt)).scalar_one_or_none()


@router.post("/google", response_model=TokenResponse)
async def google_login(request: GoogleLoginRequest, session: AsyncSession = Depends(get_db)):
    """Verifies Google id_token and returns a backend JWT."""
    try:
        if not settings.GOOGLE_CLIENT_ID or settings.GOOGLE_CLIENT_ID.endswith(
            "placeholder-client-id.apps.googleusercontent.com"
        ):
            logger.error("Google sign-in is not configured")
            raise HTTPException(status_code=503, detail="Google sign-in is not configured.")

        id_info = id_token.verify_oauth2_token(
            request.id_token,
            requests.Request(),
            audience=settings.GOOGLE_CLIENT_ID,
        )
        google_id = id_info.get("sub")
        email = normalize_email(id_info.get("email") or "")
        name = id_info.get("name")
        avatar = id_info.get("picture")
        if not google_id or not email:
            raise HTTPException(status_code=400, detail="Invalid Google token payload")

        result = await session.execute(select(User).where(User.google_id == google_id))
        user = result.scalar_one_or_none()
        if user is not None:
            user.name = name
            user.avatar = avatar
        else:
            user = await _find_user_by_email(session, email)
            if user is None:
                user = User(email=email, google_id=google_id, name=name, avatar=avatar)
                session.add(user)
            else:
                user.google_id = google_id
                if not user.name:
                    user.name = name
                if not user.avatar:
                    user.avatar = avatar

        _ensure_user_defaults(user)
        await session.commit()
        return _create_token_response(user)

    except HTTPException:
        raise
    except ValueError as e:
        logger.warning("Google token verification failed: %s", e)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Google token")
    except Exception as e:
        logger.exception("Error in google_login: %s", e)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Internal Server Error")


@router.post("/register", response_model=TokenResponse)
async def register(request: RegisterRequest, session: AsyncSession = Depends(get_db)):
    """Registers a new user with email and password."""
    try:
        name, email = validate_registration(request.name, request.email, request.password)
        if await _find_user_by_email(session, email) is not None:
            raise HTTPException(status_code=400, detail="Email already registered")

        user = User(email=email, name=name, hashed_password=get_password_hash(request.password))
        _ensure_user_defaults(user)
        session.add(user)
        await session.commit()
        return _create_token_response(user)
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error in register: %s", e)
        raise HTTPException(status_code=500, detail="Internal Server Error")


@router.post("/login", response_model=TokenResponse)
async def login(request: LoginRequest, session: AsyncSession = Depends(get_db)):
    """Logs in an existing user with email and password."""
    try:
        user = await _find_user_by_email(
            session, normalize_email(request.email), preferred_email=request.email.strip()
        )
        if user is None:
            raise HTTPException(status_code=401, detail="Invalid email or password")
        if user.hashed_password is None:
            raise HTTPException(
                status_code=401,
                detail="This account uses Google sign-in. Please continue with Google.",
            )
        if not user.hashed_password or not verify_password(request.password, user.hashed_password):
            raise HTTPException(status_code=401, detail="Invalid email or password")

        return _create_token_response(user)
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error in login: %s", e)
        raise HTTPException(status_code=500, detail="Internal Server Error")


@router.get("/me")
async def get_me(session: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Returns the current user profile, useful for refreshing session state."""
    stmt = select(User).options(
        selectinload(User.subscription),
        selectinload(User.usage_tracking),
        selectinload(User.analysis_credits),
    ).where(User.id == current_user.id)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    return {"user": serialize_user(user)}
