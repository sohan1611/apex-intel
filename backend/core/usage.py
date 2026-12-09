import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload, selectinload

from backend.core.errors import user_safe_error_message
from backend.db.models import CreditUsageHistory, Report, User

logger = logging.getLogger(__name__)

TERMINAL_REPORT_STATUSES = ("completed", "failed")


async def refund_analysis(session: AsyncSession, user_id: str, using_credit: bool) -> None:
    """Restore usage under the user lock. The caller commits the transaction."""
    stmt = (
        select(User)
        .options(selectinload(User.usage_tracking), selectinload(User.analysis_credits))
        .where(User.id == uuid.UUID(user_id))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    user = (await session.execute(stmt)).scalar_one_or_none()
    if user is None:
        return

    if using_credit and user.analysis_credits is not None:
        user.analysis_credits.purchased_credits += 1
        session.add(CreditUsageHistory(user_id=user.id, amount=1, transaction_type="REFUND"))
        logger.info("Refunded 1 credit to user %s", user_id)
    elif not using_credit and not user.is_admin and user.usage_tracking is not None:
        user.usage_tracking.analyses_used = max(0, user.usage_tracking.analyses_used - 1)
        logger.info("Refunded 1 monthly quota to user %s", user_id)


async def reconcile_stale_analyses(
    session: AsyncSession,
    *,
    older_than_minutes: int = 15,
    report_id: str | None = None,
) -> int:
    """Fail interrupted reports and restore their owners' quota in one transaction."""
    try:
        cutoff = datetime.now(UTC) - timedelta(minutes=older_than_minutes)
        stmt = select(Report).options(lazyload("*")).where(
            Report.status.not_in(TERMINAL_REPORT_STATUSES),
            func.coalesce(Report.updated_at, Report.created_at) < cutoff,
        )
        if report_id is not None:
            stmt = stmt.where(Report.id == uuid.UUID(report_id))

        stmt = (
            stmt.order_by(Report.user_id, Report.id)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        reports = (await session.execute(stmt)).scalars().all()
        if not reports:
            return 0

        for report in reports:
            report.status = "failed"
            report.error_log = {
                "error": "Analysis interrupted (stale)",
                "phase": "interrupted",
                "message": user_safe_error_message(None, "interrupted"),
            }
            if report.user_id is not None:
                await refund_analysis(session, str(report.user_id), using_credit=False)

        await session.commit()
        return len(reports)
    except Exception:
        logger.warning("Failed to reconcile stale analyses", exc_info=True)
        try:
            await session.rollback()
        except Exception:
            logger.exception("Failed to roll back stale analysis reconciliation")
        return 0
