"""Database-free regression tests for backend launch behavior."""

import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import BackgroundTasks, HTTPException, Request

from backend.api.routes import analyze, auth, billing
from backend.api.routes.report import apply_report_gating
from backend.config.settings import settings
from backend.core.billing.service import BillingService
from backend.core.billing.stripe_adapter import StripeAdapter
from backend.core.enums import SubscriptionTier
from backend.core.errors import public_error_log, user_safe_error_message
from backend.core.feature_gates import get_locked_report_sections
from backend.core.usage import reconcile_stale_analyses, refund_analysis
from backend.db.models import AnalysisCredit, CreditUsageHistory, Report, Subscription, UsageTracking, User
from backend.schemas.report_schema import AssumptionEntry, Contradiction, FullReportSchema, ScoreBreakdownSchema
from backend.schemas.request import AnalyzeRequest


def make_user(tier: str = "FREE", *, is_admin: bool = False) -> User:
    user = User(id=uuid.uuid4(), email="test@apexintel.test", is_admin=is_admin)
    user.subscription = Subscription(tier=tier)
    user.usage_tracking = UsageTracking(
        analyses_used=0,
        monthly_reset_date=datetime.now(UTC) + timedelta(days=30),
    )
    user.analysis_credits = AnalysisCredit(purchased_credits=0)
    return user


@pytest.mark.parametrize(
    ("tier", "mode", "is_admin", "locked"),
    [
        ("FREE", "optimized", False, ["assumptions", "contradictions", "score_breakdown"]),
        ("FREE", None, False, ["assumptions", "contradictions", "score_breakdown"]),
        ("FREE", "full", False, []),
        ("PRO", "optimized", False, []),
        ("FREE", "optimized", True, []),
    ],
)
def test_get_locked_report_sections(tier, mode, is_admin, locked):
    assert get_locked_report_sections(make_user(tier, is_admin=is_admin), mode) == locked


def test_apply_report_gating_preserves_headline_score_and_source_report():
    now = datetime.now(UTC)
    report = FullReportSchema(
        id=uuid.uuid4(),
        status="completed",
        created_at=now,
        updated_at=now,
        score=ScoreBreakdownSchema(
            total_score=82,
            market_opportunity=78,
            competition_intensity=74,
            execution_feasibility=80,
            risk_exposure=90,
            investment_signal="STRONG",
            justification="Evidence supports investment.",
        ),
        assumptions=[AssumptionEntry(
            assumption="Demand will hold",
            validation_difficulty="moderate",
            impact_if_false="high",
            source="Market research",
        )],
        contradictions=[Contradiction(
            description="Different market estimates",
            resolution_or_flag="Needs review",
        )],
    )
    locked_sections = ["assumptions", "contradictions", "score_breakdown"]
    gated = apply_report_gating(report, locked_sections)
    assert gated.locked_sections == locked_sections
    assert gated.score.model_dump() == {
        "total_score": 82,
        "market_opportunity": None,
        "competition_intensity": None,
        "execution_feasibility": None,
        "risk_exposure": None,
        "investment_signal": "STRONG",
        "justification": "Evidence supports investment.",
    }
    assert gated.assumptions == []
    assert gated.contradictions == []
    assert report.score.market_opportunity == 78
    assert report.assumptions
    assert report.contradictions
    assert report.locked_sections == []

    selectively_gated = apply_report_gating(report, ["contradictions"])
    assert selectively_gated.score == report.score
    assert selectively_gated.assumptions == report.assumptions
    assert selectively_gated.contradictions == []


@pytest.mark.parametrize(
    ("raw_error", "phase", "expected"),
    [
        (
            "RESOURCE_EXHAUSTED: provider diagnostic",
            "orchestrator",
            "Our AI provider is at capacity right now. Your analysis credit has been "
            "refunded — please try again in a few minutes.",
        ),
        (
            "The provider timed out",
            None,
            "The analysis took too long and was stopped. Your analysis credit has "
            "been refunded — please try again.",
        ),
        (
            None,
            "timeout",
            "The analysis took too long and was stopped. Your analysis credit has "
            "been refunded — please try again.",
        ),
        (
            None,
            "interrupted",
            "This analysis was interrupted by a server restart. Your analysis credit "
            "has been refunded — please run it again.",
        ),
        (
            "Internal diagnostic",
            "orchestrator_crash",
            "Something went wrong while analysing this company. Your analysis credit has "
            "been refunded — please try again.",
        ),
    ],
)
def test_user_safe_error_message(raw_error, phase, expected):
    assert user_safe_error_message(raw_error, phase) == expected


def test_public_error_log_drops_raw_diagnostics():
    raw_error = "Internal API trace"
    assert public_error_log(None) is None
    assert public_error_log({}) is None
    assert public_error_log({"error": raw_error, "message": "Safe message", "phase": "orchestrator"}) == {
        "message": "Safe message",
        "phase": "orchestrator",
    }
    assert public_error_log({"error": raw_error}) == {
        "message": user_safe_error_message(raw_error),
        "phase": None,
    }


def test_validate_registration_normalizes_name_and_email():
    assert auth.normalize_email("  Founder@Example.COM  ") == "founder@example.com"
    assert auth.validate_registration(" Founder ", " Founder@Example.COM ", "password123") == (
        "Founder",
        "founder@example.com",
    )


@pytest.mark.parametrize(
    ("name", "email", "password", "detail"),
    [
        ("Founder", "me@example.com", "short", "Password must be at least 8 characters."),
        ("Founder", "me@example.com", "x" * 129, "Password must be at most 128 characters."),
        ("Founder", "me@example", "password123", "Please enter a valid email address."),
        ("  ", "me@example.com", "password123", "Please enter your name."),
    ],
)
def test_validate_registration_errors(name, email, password, detail):
    with pytest.raises(HTTPException) as exc:
        auth.validate_registration(name, email, password)
    assert exc.value.status_code == 400
    assert exc.value.detail == detail


@pytest.mark.asyncio
@pytest.mark.parametrize("client_id", ["", "test-placeholder-client-id.apps.googleusercontent.com"])
async def test_google_login_fails_closed(monkeypatch, client_id):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", client_id)
    session = SimpleNamespace(execute=AsyncMock())
    with pytest.raises(HTTPException) as exc:
        await auth.google_login(auth.GoogleLoginRequest(id_token="test-token"), session)
    assert exc.value.status_code == 503
    assert exc.value.detail == "Google sign-in is not configured."
    session.execute.assert_not_awaited()


def test_stripe_price_uses_provider_price_env(monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "")
    monkeypatch.setattr(settings, "STRIPE_PRICE_PRO", "price_test_pro")
    adapter = StripeAdapter()
    assert adapter._get_stripe_price_id(SubscriptionTier.PRO) == "price_test_pro"
    monkeypatch.setattr(settings, "STRIPE_PRICE_PRO", "")
    with pytest.raises(ValueError, match="STRIPE_PRICE_PRO"):
        adapter._get_stripe_price_id(SubscriptionTier.PRO)


@pytest.mark.parametrize("kind", ["upgrade", "purchase"])
def test_billing_urls_use_frontend_url(monkeypatch, kind):
    monkeypatch.setattr(settings, "FRONTEND_URL", "https://app.example.test/")
    assert billing.build_billing_urls(kind) == (
        f"https://app.example.test/dashboard?{kind}=success",
        f"https://app.example.test/pricing?{kind}=cancelled",
    )


@pytest.mark.asyncio
async def test_billing_preserves_disabled_payments_response(monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "")
    service = BillingService(provider=StripeAdapter(), db=None)
    user = make_user()

    with pytest.raises(HTTPException) as checkout_error:
        await billing.upgrade_subscription(billing.UpgradeRequest(tier="PRO"), user, service)
    with pytest.raises(HTTPException) as credits_error:
        await billing.purchase_credits(billing.CreditPurchaseRequest(amount=1), user, service)

    for error in (checkout_error.value, credits_error.value):
        assert error.status_code == 501
        assert error.detail == "Payments are not enabled yet."


@pytest.mark.asyncio
@pytest.mark.parametrize("using_credit", [False, True])
@pytest.mark.parametrize(
    ("error", "phase", "recorded_error"),
    [
        (RuntimeError("agent crash"), "orchestrator_crash", "agent crash"),
        (TimeoutError(), "timeout", "Analysis exceeded 300s timeout"),
    ],
)
async def test_pipeline_refunds_once_on_failure(monkeypatch, using_credit, error, phase, recorded_error):
    analysis_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    report = Report(status="analysis")
    session = SimpleNamespace(commit=AsyncMock())

    @asynccontextmanager
    async def session_factory():
        yield session

    monkeypatch.setattr(analyze, "async_session_maker", session_factory)
    monkeypatch.setattr(
        analyze.MainOrchestrator, "run_analysis", AsyncMock(side_effect=error)
    )
    read_report = AsyncMock(return_value=report)
    monkeypatch.setattr(analyze.ReportRepository, "get_report_by_id", read_report)
    refund = AsyncMock()
    monkeypatch.setattr(analyze, "refund_analysis", refund)

    await analyze._run_analysis_pipeline(
        analysis_id, "text", "A startup description", user_id=user_id, using_credit=using_credit
    )

    read_report.assert_awaited_once_with(analysis_id, for_update=True)
    refund.assert_awaited_once_with(session, user_id, using_credit)
    session.commit.assert_awaited_once()
    assert report.status == "failed"
    assert report.error_log == {
        "error": recorded_error,
        "phase": phase,
        "message": user_safe_error_message(recorded_error, phase),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("phase", "refund_expected"),
    [("orchestrator", True), ("interrupted", False)],
)
async def test_failure_preserves_existing_error_log(monkeypatch, phase, refund_expected):
    error_log = {"error": "original error", "phase": phase}
    report = Report(status="failed", error_log=error_log)
    session = SimpleNamespace(commit=AsyncMock())
    monkeypatch.setattr(analyze.ReportRepository, "get_report_by_id", AsyncMock(return_value=report))
    refund = AsyncMock()
    monkeypatch.setattr(analyze, "refund_analysis", refund)

    user_id = str(uuid.uuid4())
    await analyze._fail_analysis_and_refund(
        session, str(uuid.uuid4()), user_id, False, error="agent crash", phase="orchestrator_crash"
    )

    assert report.error_log == error_log
    if refund_expected:
        refund.assert_awaited_once_with(session, user_id, False)
    else:
        refund.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("using_credit", [False, True])
async def test_start_analysis_refunds_if_create_report_raises(monkeypatch, using_credit):
    user = make_user()
    user.usage_tracking.analyses_used = 2 if using_credit else 0
    user.analysis_credits.purchased_credits = 1 if using_credit else 0
    session = SimpleNamespace(
        execute=AsyncMock(return_value=SimpleNamespace(scalar_one=lambda: user)),
        add=lambda obj: None,
        commit=AsyncMock(),
        rollback=AsyncMock(),
    )
    create_report = AsyncMock(side_effect=RuntimeError("create failed"))
    monkeypatch.setattr(analyze.ReportRepository, "create_report", create_report)
    refund = AsyncMock()
    monkeypatch.setattr(analyze, "refund_analysis", refund)
    payload = AnalyzeRequest(input_type="text", content="A startup that makes bookkeeping software.")
    background_tasks = BackgroundTasks()
    request = Request({"type": "http"})

    with pytest.raises(HTTPException) as exc:
        await analyze.start_analysis.__wrapped__(request, payload, background_tasks, session, user)

    assert exc.value.status_code == 500
    create_report.assert_awaited_once()
    session.rollback.assert_awaited_once()
    refund.assert_awaited_once_with(session, str(user.id), using_credit)
    assert session.commit.await_count == 2
    assert not background_tasks.tasks


@pytest.mark.asyncio
async def test_credit_refund_records_positive_ledger_entry():
    user = make_user()
    additions = []
    session = SimpleNamespace(
        execute=AsyncMock(return_value=SimpleNamespace(scalar_one_or_none=lambda: user)),
        add=additions.append,
    )

    await refund_analysis(session, str(user.id), using_credit=True)

    assert user.analysis_credits.purchased_credits == 1
    entry, = additions
    assert isinstance(entry, CreditUsageHistory)
    assert (entry.user_id, entry.amount, entry.transaction_type) == (user.id, 1, "REFUND")


@pytest.mark.asyncio
@pytest.mark.parametrize(("is_admin", "used", "expected"), [(False, 2, 1), (False, 0, 0), (True, 2, 2)])
async def test_monthly_refund_respects_admin_and_zero_floor(is_admin, used, expected):
    user = make_user(is_admin=is_admin)
    user.usage_tracking.analyses_used = used
    session = SimpleNamespace(
        execute=AsyncMock(return_value=SimpleNamespace(scalar_one_or_none=lambda: user)),
    )

    await refund_analysis(session, str(user.id), using_credit=False)

    assert user.usage_tracking.analyses_used == expected


@pytest.mark.asyncio
async def test_reconcile_marks_interrupted_and_refunds_quota(monkeypatch):
    report = Report(id=uuid.uuid4(), user_id=uuid.uuid4(), status="structuring")
    session = SimpleNamespace(
        execute=AsyncMock(return_value=SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [report]))),
        commit=AsyncMock(),
    )
    refund = AsyncMock()
    monkeypatch.setattr("backend.core.usage.refund_analysis", refund)

    assert await reconcile_stale_analyses(session, report_id=str(report.id)) == 1

    assert report.status == "failed"
    assert report.error_log == {
        "error": "Analysis interrupted (stale)",
        "phase": "interrupted",
        "message": user_safe_error_message(None, "interrupted"),
    }
    refund.assert_awaited_once_with(session, str(report.user_id), using_credit=False)
    session.commit.assert_awaited_once()
