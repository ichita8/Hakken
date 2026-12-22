"""Render smoke tests for the NiceGUI pages using NiceGUI's simulated user."""

import pytest
from nicegui import app as nicegui_app

pytest_plugins = ["nicegui.testing.user_plugin"]


@pytest.fixture
def app_pages():
    from app.database.connection import SessionLocal, initialize_database
    from app.models import User
    from app.pages import (
        alerts,
        analysis_views,
        analyze,
        arbitrage,
        auth,
        capital,
        dashboard,
        landing,
        learning,
        market,
        portfolio,
        sellers,
        trends,
    )
    from app.pages import settings as settings_page

    nicegui_app.storage_secret = "ui-test-secret"
    initialize_database()
    with SessionLocal() as session:
        existing = session.query(User).filter_by(email="uitest@example.com").first()
        if existing is not None:
            session.delete(existing)
            session.commit()
    for module in (
        landing,
        auth,
        dashboard,
        analyze,
        analysis_views,
        market,
        arbitrage,
        trends,
        alerts,
        portfolio,
        capital,
        sellers,
        learning,
        settings_page,
    ):
        module.register()
    yield


@pytest.mark.asyncio
async def test_register_flow_and_authenticated_pages(user, app_pages) -> None:
    await user.open("/register")
    user.find("Name").type("UI Tester")
    user.find("Email").type("uitest@example.com")
    user.find("Password (8+ characters)").type("password123")
    user.find("Create account").click()
    await user.should_see("Dashboard")

    for path, marker in [
        ("/analyze", "Analyze a listing"),
        ("/history", "Analysis history"),
        ("/market", "Market intelligence"),
        ("/arbitrage", "Cross-market arbitrage"),
        ("/trends", "Trend prediction"),
        ("/alerts", "Real-time alerts"),
        ("/portfolio", "Add inventory item"),
        ("/capital", "Capital allocation"),
        ("/sellers", "Seller DNA"),
        ("/learning", "Continuous learning"),
        ("/settings", "Personalize your buying strategy"),
    ]:
        await user.open(path)
        await user.should_see(marker)

    # Load the demo market, then use arbitrage, trends, and alerts pages.
    await user.open("/market")
    user.find("Load demo market").click()
    await user.should_see("Listings tracked")
    await user.open("/arbitrage")
    await user.should_see("Create alerts from opportunities")
    user.find("Create alerts from opportunities").click()
    await user.should_see("Real-time alerts")
    await user.open("/trends")
    await user.should_see("Category trends (90 days)")
    await user.should_see("Cameras")

    # Run an analysis through the form and confirm the report renders.
    await user.open("/analyze")
    user.find("Product title *").type("Sony WH-1000XM5 Wireless Headphones")
    price_input = next(iter(user.find("Asking price (USD) *").elements))
    with user.client:
        price_input.value = 120
    user.find("Run analysis").click()
    await user.should_see("What should I do?")
    await user.should_see("Exit plan (if you buy)")
    # Navigation is grouped and History is available.
    await user.should_see("OVERVIEW")
    await user.should_see("MARKET")
    await user.should_see("BUSINESS")

    # Sign out, confirm the session is cleared, then sign in again.
    user.find("Sign out").click()
    await user.should_see("Create account")
    await user.open("/dashboard")
    await user.should_see("Welcome back")
    user.find("Email").type("uitest@example.com")
    user.find("Password").type("password123")
    user.find("Sign in").click()
    await user.should_see("Dashboard")
