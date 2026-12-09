"""
backend/api/routes/analyze.py
─────────────────────────────
Analysis endpoints for Apex Intel.

This module exposes two endpoints:
  • POST /analyze   — Submit a new analysis request
  • GET  /analyze/{analysis_id}/status — Poll current progress

Flow (simplified):
  1. Client sends a URL or raw text via POST /analyze.
  2. The server creates a Report row (status="queued") in the DB.
  3. A FastAPI BackgroundTask kicks off the orchestrator pipeline.
  4. The client can then poll /analyze/{id}/status until completion.

Note: This router does NOT define its own prefix. The prefix is applied
in main.py when the router is included via `app.include_router(...)`.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, status, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import inspect, select
from sqlalchemy.orm import selectinload

from backend.main import limiter
from backend.core.ratelimit import get_user_rate_limit

# ── Internal imports ─────────────────────────────────────────────────
# Database session dependency
from backend.db.connection import async_session_maker, get_db

# Pydantic request / response models
from backend.schemas.request import AnalyzeRequest
from backend.schemas.response import (
    AnalyzeResponse,
    ReportStatusResponse,
)

# Repository layer — thin wrapper around DB queries
from backend.repository.report_repository import ReportRepository

# The main orchestrator that runs the 5-phase agent pipeline
from backend.core.orchestrator.main_orchestrator import MainOrchestrator
from backend.core.security import get_current_user
from backend.core.errors import public_error_log, user_safe_error_message
from backend.core.usage import TERMINAL_REPORT_STATUSES, reconcile_stale_analyses, refund_analysis
from backend.core.feature_gates import check_usage_limit, can_use_nine_agent_pipeline, can_use_premium_model
from backend.db.models import User, CreditUsageHistory
from backend.config.settings import settings

# ── Logger setup ─────────────────────────────────────────────────────
logger = logging.getLogger(__name__)

# ── Router definition ────────────────────────────────────────────────
# No prefix here — it's applied in main.py when this router is included.
# Tags group these endpoints in the auto-generated Swagger docs.
router = APIRouter(tags=["Analysis"])


# =====================================================================
#  POST /analyze
# =====================================================================
@router.post(
    "/analyze",
    response_model=AnalyzeResponse,
    status_code=status.HTTP_200_OK,
    summary="Submit a new analysis",
    description=(
        "Accepts a startup URL or raw text description and queues it "
        "for the autonomous AI analysis pipeline."
    ),
)
@limiter.limit(get_user_rate_limit)
async def start_analysis(
    request: Request,
    payload: AnalyzeRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> AnalyzeResponse:
    """
    Create a new analysis job.

    Steps
    -----
    1. Validate the incoming request body (FastAPI does this automatically
       through the Pydantic model `AnalyzeRequest`).
    2. Persist a new Report row in the database with status='queued'.
    3. Schedule the heavy orchestrator work as a background task so the
       HTTP response returns immediately.
    4. Return the `analysis_id` and initial status to the client.

    Raises
    ------
    HTTPException 422
        If the request body fails Pydantic validation (handled by FastAPI).
    HTTPException 500
        If the database write fails or an unexpected error occurs.
    """
    usage_committed = False
    analysis_id: uuid.UUID | None = None
    try:
        user_id = str(current_user.id)
        # ── Step 0: Transactional lock for Usage & Credit ────────────────

        stmt = select(User).options(
            selectinload(User.subscription),
            selectinload(User.usage_tracking),
            selectinload(User.analysis_credits)
        ).where(User.id == current_user.id).with_for_update().execution_options(populate_existing=True)
        
        result = await db.execute(stmt)
        locked_user = result.scalar_one()
        
        # Handle monthly reset
        now_utc = datetime.now(UTC)
        if locked_user.usage_tracking and locked_user.usage_tracking.monthly_reset_date <= now_utc:
            locked_user.usage_tracking.analyses_used = 0
            # Advance by 30 days
            locked_user.usage_tracking.monthly_reset_date = now_utc + timedelta(days=30)
            db.add(locked_user.usage_tracking)
            
        using_credit = check_usage_limit(locked_user)
        mode = settings.ANALYSIS_MODE_FULL if can_use_nine_agent_pipeline(locked_user, using_credit) else settings.ANALYSIS_MODE_OPTIMIZED
        model_name = settings.PREMIUM_MODEL if can_use_premium_model(locked_user, using_credit) else settings.FREE_MODEL

        # ── Step 1: Create a repository instance for DB operations ───
        report_repo = ReportRepository(db)
        
        # ── Step 1.5: Increment usage quota ──────────────────────────
        if using_credit:
            locked_user.analysis_credits.purchased_credits -= 1
            db.add(locked_user.analysis_credits)
            history = CreditUsageHistory(
                user_id=locked_user.id,
                amount=-1,
                transaction_type="USAGE"
            )
            db.add(history)
        else:
            if not locked_user.is_admin:
                locked_user.usage_tracking.analyses_used += 1
                db.add(locked_user.usage_tracking)
            
        await db.commit()
        usage_committed = True

        # ── Step 2: Persist the new report with status='queued' ──────
        # The repository returns the full ORM model (or a dict) with
        # the auto-generated UUID primary key.
        report = await report_repo.create_report(
            input_type=payload.input_type,
            input_content=payload.content,
            user_id=user_id,
        )

        # Extract the report ID (UUID) that was generated
        analysis_id = report.id
        response = AnalyzeResponse(analysis_id=analysis_id, status="queued")

        logger.info(
            "Analysis queued  ▸  id=%s  input_type=%s  content_length=%d",
            analysis_id,
            payload.input_type,
            len(payload.content),
        )

        # ── Step 3: Launch the orchestrator in the background ────────
        # BackgroundTasks runs *after* the HTTP response is sent, so
        # the user doesn't have to wait for the full pipeline.
        background_tasks.add_task(
            _run_analysis_pipeline,
            analysis_id=str(analysis_id),
            input_type=payload.input_type,
            content=payload.content,
            mode=mode,
            model_name=model_name,
            user_id=user_id,
            using_credit=using_credit,
        )

        # ── Step 4: Return immediate response ───────────────────────
        return response

    except Exception as exc:
        if isinstance(exc, HTTPException) and not usage_committed:
            raise

        logger.exception("Failed to create analysis: %s", exc)
        if usage_committed:
            try:
                await db.rollback()
                await _fail_analysis_and_refund(
                    db,
                    str(analysis_id) if analysis_id is not None else None,
                    user_id,
                    using_credit,
                    error=str(exc),
                    phase="submission",
                )
            except Exception:
                logger.exception("Failed to refund usage after analysis submission failed")

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while creating the analysis. "
                   "Please try again later.",
        ) from exc


# =====================================================================
#  GET /analyze/{analysis_id}/status
# =====================================================================
@router.get(
    "/analyze/{analysis_id}/status",
    response_model=ReportStatusResponse,
    summary="Check analysis status",
    description=(
        "Returns the current status of an analysis job, including "
        "progress percentage and the phase currently being executed."
    ),
)
async def get_analysis_status(
    analysis_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ReportStatusResponse:
    """
    Poll the processing status of an existing analysis.

    Parameters
    ----------
    analysis_id : uuid.UUID
        The unique identifier returned by POST /analyze.

    Returns
    -------
    ReportStatusResponse
        Contains `status`, `progress` (0–100), and `current_phase`.

    Raises
    ------
    HTTPException 404
        If no report with the given ID exists.
    HTTPException 500
        On unexpected internal errors.
    """
    try:
        owner_id = str(current_user.id)
        report_repo = ReportRepository(db)
        report = await report_repo.get_report_by_id(str(analysis_id))

        if (
            report is not None
            and str(report.user_id) == owner_id
            and report.status not in TERMINAL_REPORT_STATUSES
        ):
            reconciled = await reconcile_stale_analyses(db, report_id=str(report.id))
            if reconciled == 1 or getattr(inspect(report, raiseerr=False), "expired", False):
                report = await report_repo.get_report_by_id(str(analysis_id))

        if report is None or str(report.user_id) != owner_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Analysis with id '{analysis_id}' not found.",
            )

        # ── Build the status response ────────────────────────────────
        # Progress is derived from the report status since the Report
        # model uses status as its lifecycle indicator:
        #   queued      →  0%
        #   in_progress → 50%  (midpoint; orchestrator updates this)
        #   completed   → 100%
        #   failed      →  0%
        progress = _estimate_progress(report.status)

        # Determine the current phase from the status string.
        # The orchestrator may store phase info in the report's JSON
        # fields as it progresses.
        current_phase = _get_current_phase(report)

        return ReportStatusResponse(
            analysis_id=report.id,
            status=report.status,
            progress=progress,
            current_phase=current_phase,
            error_log=public_error_log(report.error_log),
        )

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception(
            "Error fetching status for analysis %s: %s",
            analysis_id,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve analysis status.",
        ) from exc


# =====================================================================
#  Helper functions
# =====================================================================
def _estimate_progress(status: str) -> int:
    """
    Estimate overall progress percentage from the report status.

    Since the Report model tracks status as a simple string (queued,
    in_progress, completed, failed), we map each to an approximate
    percentage. The orchestrator can refine this as it progresses
    through phases.

    Parameters
    ----------
    status : str
        Current report status string.

    Returns
    -------
    int
        Estimated progress percentage (0–100).
    """
    status_progress_map = {
        "queued": 0,
        "structuring": 10,
        "analysis": 50,
        "contradictions": 70,
        "synthesis": 85,
        "scoring": 95,
        "completed": 100,
        "failed": 0,
    }
    return status_progress_map.get(status, 0)


def _get_current_phase(report: Any) -> str:
    """
    Determine the current analysis phase from the report's state.

    Inspects which JSON columns have been populated to infer how far
    the pipeline has progressed. This provides a phase label for the
    frontend's progress indicator.

    Parameters
    ----------
    report : Report (ORM model)
        The SQLAlchemy Report object.

    Returns
    -------
    str
        Human-readable phase label.
    """
    return report.status


async def _run_analysis_pipeline(
    analysis_id: str,
    input_type: str,
    content: str,
    mode: str = "optimized",
    model_name: str = "gemini-2.5-flash",
    user_id: str | None = None,
    using_credit: bool = False,
) -> None:
    try:
        logger.info("Starting analysis pipeline for %s (user: %s)", analysis_id, user_id)

        # Enforce a 5-minute timeout on the entire orchestrator pipeline
        orchestrator = MainOrchestrator()
        await asyncio.wait_for(
            orchestrator.run_analysis(
                analysis_id=analysis_id,
                input_type=input_type,
                content=content,
                mode=mode,
                model_name=model_name,
            ),
            timeout=300.0,
        )

        logger.info("Analysis pipeline completed for %s", analysis_id)

    except Exception as exc:
        logger.exception("Analysis pipeline FAILED for %s: %s", analysis_id, exc)
        timed_out = isinstance(exc, (asyncio.TimeoutError, TimeoutError))
        try:
            async with async_session_maker() as session:
                await _fail_analysis_and_refund(
                    session,
                    analysis_id,
                    user_id,
                    using_credit,
                    error="Analysis exceeded 300s timeout" if timed_out else str(exc),
                    phase="timeout" if timed_out else "orchestrator_crash",
                )
        except Exception:
            logger.exception("Failed to record analysis failure and refund usage for %s", analysis_id)


async def _fail_analysis_and_refund(
    session: AsyncSession,
    analysis_id: str | None,
    user_id: str | None,
    using_credit: bool,
    *,
    error: str,
    phase: str,
) -> None:
    if analysis_id is not None:
        repo = ReportRepository(session)
        report = await repo.get_report_by_id(analysis_id, for_update=True)
        if report is not None:
            if report.status == "completed" or (report.error_log or {}).get("phase") == "interrupted":
                # Stale reconciliation already refunded an interrupted report.
                return
            if phase == "timeout" or report.status != "failed":
                report.status = "failed"
                report.error_log = {
                    "error": error,
                    "phase": phase,
                    "message": user_safe_error_message(None if phase == "timeout" else error, phase),
                }

    if user_id is not None:
        await refund_analysis(session, user_id, using_credit)
    await session.commit()
