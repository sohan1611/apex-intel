"""Shared test configuration for API tests."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from backend.core.security import get_current_user
from backend.db.models import AnalysisCredit, Subscription, UsageTracking, User
from backend.main import app


@pytest.fixture(autouse=True)
def override_current_user():
    """Authenticate API tests with a transient user without touching the database."""
    user = User(
        id=uuid.uuid4(),
        email="test@apexintel.test",
        is_admin=False,
    )
    user.subscription = Subscription(tier="FREE")
    user.usage_tracking = UsageTracking(
        analyses_used=0,
        monthly_reset_date=datetime.now(UTC) + timedelta(days=365),
    )
    user.analysis_credits = AnalysisCredit(purchased_credits=0)

    app.dependency_overrides[get_current_user] = lambda: user
    yield
    app.dependency_overrides.pop(get_current_user, None)
