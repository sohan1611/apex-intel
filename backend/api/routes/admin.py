import os

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, text

from backend.db.connection import get_db
from backend.db.models import User, Report, Subscription
from backend.core.security import get_current_user

router = APIRouter()

async def get_current_admin(current_user: User = Depends(get_current_user)):
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required"
        )
    return current_user


@router.get("/diagnostics")
async def get_diagnostics(
    session: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_admin),
):
    """Return non-sensitive operational diagnostics for administrators."""
    try:
        await session.execute(text("SELECT 1"))
        database = "ok"
    except Exception as exc:
        database = f"error: {type(exc).__name__}"

    config_keys = (
        "GOOGLE_CLIENT_ID",
        "JWT_SECRET_KEY",
        "GEMINI_API_KEY",
        "SERPER_API_KEY",
        "DATABASE_URL",
        "SENTRY_DSN",
    )

    return {
        "routers_mounted": ["analyze", "auth", "report", "billing", "admin"],
        "database": database,
        "config": {key: bool(os.getenv(key)) for key in config_keys},
    }

@router.get("/stats")
async def get_global_stats(
    session: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_admin)
):
    """Retrieve global platform statistics for admin dashboard."""
    from backend.core.subscription import SUBSCRIPTION_PLANS
    from backend.core.enums import SubscriptionTier

    # Count total users
    total_users_result = await session.execute(select(func.count(User.id)))
    total_users = total_users_result.scalar() or 0
    
    # Count total reports
    total_reports_result = await session.execute(select(func.count(Report.id)))
    total_reports = total_reports_result.scalar() or 0
    
    # Dynamically count users per tier
    tier_counts = {}
    for tier in SubscriptionTier:
        count_result = await session.execute(
            select(func.count(Subscription.id)).where(Subscription.tier == tier.value)
        )
        tier_counts[f"{tier.value.lower()}_users"] = count_result.scalar() or 0
    
    return {
        "total_users": total_users,
        "total_reports": total_reports,
        **tier_counts
    }

@router.get("/users")
async def get_all_users(
    session: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_admin)
):
    """Retrieve list of all users."""
    result = await session.execute(
        select(User)
        .order_by(User.created_at.desc())
    )
    users = result.scalars().all()
    
    return [
        {
            "id": str(u.id),
            "email": u.email,
            "name": u.name,
            "is_admin": u.is_admin,
            "created_at": u.created_at.isoformat()
        }
        for u in users
    ]
