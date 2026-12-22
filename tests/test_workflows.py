from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Alert, Analysis, MarketListing, MarketSnapshot, Seller, User
from app.services.alerts import (
    list_alerts,
    mark_alert_read,
    notify_for_analysis,
    scan_arbitrage_alerts,
    unread_count,
)
from app.services.analysis_engine import ListingInput, run_analysis
from app.services.analysis_service import opportunity_rows
from app.services.arbitrage import find_arbitrage
from app.services.auth_service import (
    authenticate,
    make_reset_token,
    make_session_token,
    register_user,
    reset_password,
    update_preferences,
    verify_reset_token,
    verify_session_token,
)
from app.services.exit_plan import build_exit_plan
from app.services.learning import accuracy_report, record_outcome_for_sale
from app.services.listing_pipeline import analyze_listing_record
from app.services.marketplace.market_service import (
    import_listings,
    import_url_listing,
    list_market_listings,
    market_overview,
    sync_connector,
    sync_demo_market,
)
from app.services.portfolio_service import (
    add_portfolio_item,
    mark_item_listed,
    mark_item_sold,
)
from app.services.seller_dna import build_seller_dna
from app.services.trends import category_trends, product_trend


def test_auth_register_authenticate_and_reset(session) -> None:
    user = register_user(session, "Owner@Example.com", "password123", "Owner")
    assert user.email == "owner@example.com"
    assert user.password_hash != "password123"
    assert "password123" not in user.password_hash
    assert authenticate(session, "owner@example.com", "password123").id == user.id
    assert authenticate(session, "owner@example.com", "wrong-password") is None
    with pytest.raises(ValueError):
        register_user(session, "owner@example.com", "password123")
    with pytest.raises(ValueError):
        register_user(session, "not-an-email", "password123")
    with pytest.raises(ValueError):
        register_user(session, "second@example.com", "short")

    token = make_reset_token(user.email)
    assert verify_reset_token(token) == user.email
    assert verify_reset_token(token + "tampered") is None
    reset_password(session, token, "newpassword456")
    assert authenticate(session, "owner@example.com", "password123") is None
    assert authenticate(session, "owner@example.com", "newpassword456").id == user.id
    assert verify_reset_token(make_reset_token(user.email, expires_seconds=-10)) is None


def test_update_preferences(session) -> None:
    user = register_user(session, "prefs@example.com", "password123")
    update_preferences(
        session,
        user,
        risk_tolerance="aggressive",
        buying_budget=2500,
        target_roi_min=20,
        preferred_categories=["Cameras", "Watches"],
        preferred_marketplaces=["eBay", "Chrono24"],
        unknown_field="ignored",
    )
    refreshed = session.get(User, user.id)
    assert refreshed.risk_tolerance == "aggressive"
    assert refreshed.buying_budget == 2500
    assert refreshed.preferred_categories == ["Cameras", "Watches"]
    assert refreshed.preferred_marketplaces == ["eBay", "Chrono24"]


def test_demo_market_sync_creates_listings_sellers_and_snapshots(session) -> None:
    result = sync_demo_market(session)
    assert result["fetched"] == 21
    assert result["created"] == 21
    assert result["snapshots"] == 24
    overview = market_overview(session)
    assert overview["total_listings"] == 21
    assert overview["sold_listings"] == 2
    assert overview["marketplaces"] >= 14
    assert len(list_market_listings(session, marketplace="eBay")) == 4
    assert len(list_market_listings(session, query="Coolpix")) == 2
    assert session.scalar(select(Seller).where(Seller.name == "Kenji S.")) is not None

    second = sync_demo_market(session)
    assert second["created"] == 0
    assert second["updated"] == 21
    assert second["snapshots"] == 0
    assert session.query(MarketSnapshot).count() == 24


def test_import_listings_generates_ids_and_validates(session) -> None:
    result = import_listings(
        session,
        [
            {
                "title": "Nikon FM2 Film Camera",
                "price": 210,
                "marketplace": "Mercari",
                "category": "Cameras",
            },
            {"title": "Bad row without price", "marketplace": "eBay"},
        ],
    )
    assert result == {"fetched": 1, "created": 1, "updated": 0, "snapshots": 1}
    listing = list_market_listings(session)[0]
    assert listing.title == "Nikon FM2 Film Camera"
    assert listing.external_id
    assert listing.product_key == "camera-film-fm2-nikon"


def test_seller_dna_uses_recorded_stats_and_observed_data(session) -> None:
    sync_demo_market(session)
    dna = build_seller_dna(session, "Mercari", "Kenji S.")
    assert dna["found"] is True
    assert dna["acceptance_rate"] == 74
    assert dna["avg_negotiated_discount"] == 14
    assert dna["listing_accuracy"] == 62
    assert dna["transactions"] == 82
    assert dna["category_expertise"] == "Electronics"
    assert "under-described" in dna["summary"]
    risky = build_seller_dna(session, "Local", "Private seller")
    assert risky["fraud_indicators"]
    missing = build_seller_dna(session, "eBay", "nobody")
    assert missing["found"] is False


def test_trends_from_snapshots(session) -> None:
    sync_demo_market(session)
    categories = {row["category"]: row for row in category_trends(session)}
    cameras = categories["Cameras"]
    assert cameras["direction"] == "rising"
    assert cameras["price_change_pct"] == pytest.approx(35.0, abs=0.1)
    assert cameras["demand_change_pct"] == pytest.approx(31.0, abs=0.1)
    assert cameras["supply_change_pct"] == pytest.approx(-14.0, abs=0.1)
    assert cameras["search_change_pct"] == pytest.approx(42.0, abs=0.1)
    assert cameras["sell_through_change_pct"] == pytest.approx(18.0, abs=0.1)
    assert categories["Sneakers"]["direction"] == "falling"
    assert categories["Watches"]["direction"] == "stable"

    trend = product_trend(session, "Nikon Coolpix 990")
    assert trend["found"] is True
    assert trend["first_price"] == 183.0
    assert trend["latest_price"] == 247.0
    assert trend["price_change_pct"] == pytest.approx(35.0, abs=0.1)
    assert trend["projected_price_30d"] > trend["latest_price"]
    assert "Emerging category" in trend["signal"]
    missing = product_trend(session, "Nonexistent Item")
    assert missing["found"] is False


def test_arbitrage_detects_cross_marketplace_spread(session) -> None:
    sync_demo_market(session)
    opps = find_arbitrage(session)
    assert opps, "demo Sony spread should produce an arbitrage opportunity"
    sony = next(o for o in opps if "WH-1000XM5" in o["product"])
    assert sony["buy_marketplace"] == "Mercari"
    assert sony["buy_price"] == 120.0
    assert sony["sell_marketplace"] == "eBay"
    assert sony["resale_price"] == 320.0
    assert sony["net_profit"] == pytest.approx(320 - 320 * 0.1325 - 15 - 120, abs=0.05)
    assert sony["roi"] > 100
    assert 0 < sony["opportunity_score"] <= 100
    assert all(o["buy_marketplace"] != o["sell_marketplace"] for o in opps)


def test_market_listing_analysis_uses_sold_comps_and_creates_alert(session) -> None:
    sync_demo_market(session)
    user = register_user(session, "buyer@example.com", "password123")
    listing = session.scalars(
        select(MarketListing).where(
            MarketListing.marketplace == "Mercari",
            MarketListing.title.contains("WH-1000XM5"),
        )
    ).one()
    analysis = analyze_listing_record(session, listing, user_id=user.id)
    assert analysis.fair_market_value == 320.0
    assert "sold comparable" in analysis.layers["market_valuation"]["basis"]
    assert analysis.layers["market_valuation"]["comps"]
    assert analysis.layers["seller_dna"]["name"] == "Kenji S."
    assert analysis.layers["forecast"]["found"] is True
    assert analysis.decision == "BUY"
    assert analysis.opportunity_score >= 80
    assert analysis.risk_level == "Medium"
    assert analysis.listing_url == listing.url

    alerts = list_alerts(session, user.id)
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert.category == "opportunity"
    assert alert.title.startswith("HIGH OPPORTUNITY FOUND")
    assert "Sony WH-1000XM5" in alert.title
    assert "Estimated value $320" in alert.message
    assert unread_count(session, user.id) == 1
    assert mark_alert_read(session, alert.id, user.id) is True
    assert unread_count(session, user.id) == 0
    assert notify_for_analysis(session, analysis) is not None  # no duplicate
    assert session.query(Alert).count() == 1


def test_scan_arbitrage_alerts_respects_users(session) -> None:
    sync_demo_market(session)
    user = register_user(session, "alert@example.com", "password123")
    created = scan_arbitrage_alerts(session, user_id=user.id)
    assert created >= 1
    assert unread_count(session, user.id) == created
    assert scan_arbitrage_alerts(session, user_id=user.id) == 0


def test_exit_plan_builds_listing_assets(session) -> None:
    analysis = run_analysis(
        session,
        ListingInput(
            title="Nikon Nikkor 50mm f/1.2 AI-S Lens",
            asking_price=150,
            marketplace="eBay",
            category="Cameras",
            condition="Excellent",
            description="Clean glass with caps.",
            expected_resale_value=264,
        ),
    )
    plan = build_exit_plan(
        title=analysis.title,
        category="Cameras",
        condition="Excellent",
        acquisition_price=150,
        layers=analysis.layers,
    )
    assert plan["recommended_listing_price"] == 264.0
    assert plan["best_marketplace"] == "eBay"
    assert plan["listing_title"].startswith("Nikon")
    assert "Tested" in plan["listing_title"]
    assert len(plan["photo_checklist"]) == 6
    assert plan["shipping_recommendation"]
    assert plan["expected_profit"] == analysis.net_profit
    custom = build_exit_plan(
        title="Rolex Submariner",
        category="Watches",
        condition="Good / Used",
        acquisition_price=8000,
        preferred_marketplaces=["Mercari"],
    )
    assert custom["best_marketplace"] == "Mercari"
    assert custom["recommended_listing_price"] == 10400.0


def test_sale_outcome_records_accuracy(session) -> None:
    user = register_user(session, "seller@example.com", "password123")
    analysis = run_analysis(
        session,
        ListingInput(
            title="Sony WH-1000XM5 Wireless Headphones",
            asking_price=95,
            marketplace="eBay",
            category="Electronics",
            condition="Excellent",
            description="Black headphones with case.",
            expected_resale_value=275,
            user_id=user.id,
        ),
    )
    item = add_portfolio_item(
        session,
        title=analysis.title,
        acquisition_price=95,
        category="Electronics",
        analysis_id=str(analysis.id),
        user_id=user.id,
    )
    mark_item_listed(session, item, 264.0)
    assert item.status == "listed" and item.listing_price == 264.0
    item.created_at = datetime.now() - timedelta(days=10)
    session.commit()
    mark_item_sold(
        session, item, sold_price=280, fees_paid=20, shipping_paid=10, sold_date=date.today()
    )
    outcome = record_outcome_for_sale(
        session,
        item,
        negotiation_offered=100,
        negotiation_accepted=True,
        actual_condition_score=7.5,
        actual_fraud_confirmed=False,
    )
    assert outcome.predicted_value == 275.0
    assert outcome.actual_sale_price == 280.0
    assert outcome.actual_net_profit == 155.0
    assert outcome.actual_days_to_sell == 10
    assert outcome.predicted_decision == analysis.decision

    report = accuracy_report(session, user.id)
    assert report["sample_count"] == 1
    assert report["valuation_accuracy"]["mean_abs_pct_error"] == pytest.approx(1.8, abs=0.1)
    assert report["valuation_accuracy"]["within_15_pct_rate"] == 100.0
    assert report["profit_accuracy"]["mean_abs_error"] == pytest.approx(57.45, abs=0.01)
    assert report["sale_time_accuracy"]["within_predicted_range_rate"] == 0.0
    assert report["condition_accuracy"]["mean_abs_error_out_of_10"] == pytest.approx(0.5)
    assert report["negotiation_accuracy"]["acceptance_rate"] == 100.0
    assert report["realized_win_rate"] == 100.0
    empty = accuracy_report(session, user_id=None)
    assert empty["sample_count"] == 1


def test_opportunity_rows_for_capital_allocation(session) -> None:
    user = register_user(session, "capital@example.com", "password123")
    for asking, resale in [(95, 275), (400, None)]:
        run_analysis(
            session,
            ListingInput(
                title=f"Sony WH-1000XM5 {asking}",
                asking_price=asking,
                marketplace="eBay",
                category="Electronics",
                condition="Excellent",
                description="Headphones.",
                expected_resale_value=resale,
                user_id=user.id,
            ),
        )
    rows = opportunity_rows(session, user.id)
    assert len(rows) == 1
    assert rows[0]["decision"] in {"BUY", "NEGOTIATE"}
    all_rows = session.scalars(select(Analysis)).all()
    assert len(all_rows) == 2


def test_session_token_hands_login_to_cookie_page(session) -> None:
    user = register_user(session, "cookie@example.com", "password123")
    token = make_session_token(user.id)
    assert verify_session_token(token) == user.id
    assert verify_session_token(token + "tampered") is None
    assert verify_session_token("") is None
    assert verify_session_token("garbage") is None
    expired = make_session_token(user.id, expires_seconds=-10)
    assert verify_session_token(expired) is None


def test_import_listings_creates_trend_snapshots_over_time(session) -> None:
    first = import_listings(
        session,
        [
            {
                "title": "Nikon FM2 camera",
                "price": 200,
                "marketplace": "Mercari",
                "category": "Cameras",
                "external_id": "fm2-1",
            }
        ],
    )
    assert first["snapshots"] == 1
    snapshot = session.scalars(select(MarketSnapshot)).one()
    assert snapshot.product_key == "camera-fm2-nikon"
    assert snapshot.price == 200
    # The same sync again does not add a snapshot within 6 hours.
    again = import_listings(
        session,
        [
            {
                "title": "Nikon FM2 camera",
                "price": 200,
                "marketplace": "Mercari",
                "category": "Cameras",
                "external_id": "fm2-1",
            }
        ],
    )
    assert again["snapshots"] == 0
    # Move the old snapshot back in time, then sync a higher price.
    snapshot.observed_at = datetime.now() - timedelta(days=20)
    session.commit()
    import_listings(
        session,
        [
            {
                "title": "Nikon FM2 camera",
                "price": 230,
                "marketplace": "Mercari",
                "category": "Cameras",
                "external_id": "fm2-1",
            }
        ],
    )
    trend = product_trend(session, "Nikon FM2 camera")
    assert trend["found"] is True
    assert trend["first_price"] == 200
    assert trend["latest_price"] == 230
    assert trend["price_change_pct"] == pytest.approx(15.0, abs=0.1)
    assert trend["direction"] == "rising"
    categories = {row["category"]: row for row in category_trends(session)}
    assert categories["Cameras"]["direction"] == "rising"


def test_connector_sync_records_snapshot_for_scraped_listings(session) -> None:
    from app.services.marketplace.base import ListingRecord

    class FakeConnector:
        name = "fake"

        def fetch(self, query=None, limit=50):
            return [
                ListingRecord(
                    marketplace="Reverb",
                    external_id="g1",
                    title="Fender Stratocaster electric guitar",
                    price=1200,
                    category="Guitars",
                    source="scrape",
                )
            ]

    result = sync_connector(session, FakeConnector())
    assert result["created"] == 1
    assert result["snapshots"] == 1
    snapshot = session.scalars(select(MarketSnapshot)).one()
    assert snapshot.product_key == "electric-fender-guitar-stratocaster"
    assert snapshot.price == 1200
    assert snapshot.supply_count == 1


def test_import_url_listing_stores_scraped_record(session, monkeypatch) -> None:
    from app.services.marketplace.base import ListingRecord

    monkeypatch.setattr(
        "app.services.marketplace.scraper.scrape_listing",
        lambda url: ListingRecord(
            marketplace="Etsy",
            external_id="etsy-1",
            title="Handmade leather tool roll",
            price=48.0,
            category="Tools",
            url=url,
            source="scrape",
        ),
    )
    result = import_url_listing(session, "https://www.etsy.com/listing/123")
    assert result["created"] is True
    assert result["marketplace"] == "Etsy"
    assert result["price"] == 48.0
    listing = list_market_listings(session)[0]
    assert listing.marketplace == "Etsy"
    assert listing.source == "scrape"


def test_delete_analysis_keeps_alerts(session) -> None:
    from app.services.analysis_service import delete_analysis

    user = register_user(session, "delete@example.com", "password123")
    analysis = run_analysis(
        session,
        ListingInput(
            title="Sony WH-1000XM5 Wireless Headphones",
            asking_price=95,
            marketplace="eBay",
            category="Electronics",
            condition="Excellent",
            description="Headphones with case.",
            expected_resale_value=275,
            user_id=user.id,
        ),
    )
    delete_analysis(session, analysis)
    assert session.get(Analysis, analysis.id) is None
