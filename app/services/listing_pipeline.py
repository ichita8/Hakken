"""Turn stored marketplace listings into full analyses and alerts."""

from sqlalchemy.orm import Session

from app.models import Analysis, MarketListing
from app.services.alerts import notify_for_analysis
from app.services.analysis_engine import ListingInput, run_analysis
from app.services.financial_engine import _number


def analyze_listing_record(
    session: Session,
    listing: MarketListing,
    *,
    user_id: int | None = None,
    prefs: dict | None = None,
) -> Analysis:
    prefs = prefs or {}
    payload = ListingInput(
        title=listing.title,
        asking_price=listing.sold_price
        if listing.availability == "sold" and listing.sold_price
        else listing.price,
        marketplace=listing.marketplace,
        category=listing.category,
        condition=listing.condition,
        description=listing.description,
        listing_url=listing.url,
        image_urls=list(listing.image_urls or []),
        expected_resale_value=None,
        user_id=user_id,
        risk_tolerance=prefs.get("risk_tolerance", "moderate"),
        target_roi_min=prefs.get("target_roi_min"),
        seller_name=listing.seller_name,
    )
    analysis = run_analysis(session, payload)
    notify_for_analysis(session, analysis)
    return analysis


def analyze_listing_id(
    session: Session,
    listing_id: int,
    *,
    user_id: int | None = None,
    prefs: dict | None = None,
) -> Analysis | None:
    listing = session.get(MarketListing, listing_id)
    if listing is None:
        return None
    return analyze_listing_record(session, listing, user_id=user_id, prefs=prefs)


def analyze_active_listings(
    session: Session,
    *,
    user_id: int | None = None,
    prefs: dict | None = None,
    limit: int = 10,
) -> list[Analysis]:
    """Analyze active listings that have not been analyzed for this user yet."""
    from sqlalchemy import select

    listings = list(
        session.scalars(
            select(MarketListing)
            .where(MarketListing.availability != "sold")
            .order_by(MarketListing.id.desc())
        ).all()
    )[:limit]
    results = []
    for listing in listings:
        existing = session.scalars(
            select(Analysis).where(
                Analysis.title == listing.title,
                Analysis.marketplace == listing.marketplace,
                Analysis.user_id == user_id,
            )
        ).first()
        if existing is not None:
            continue
        results.append(analyze_listing_record(session, listing, user_id=user_id, prefs=prefs))
    return results


def personalization_score(analysis: Analysis, prefs: dict | None) -> float:
    """Bonus for listings that match the user's saved preferences."""
    if not analysis or not prefs:
        return 0.0
    bonus = 0.0
    if analysis.category and analysis.category in (prefs.get("preferred_categories") or []):
        bonus += 8
    if analysis.marketplace and analysis.marketplace in (prefs.get("preferred_marketplaces") or []):
        bonus += 4
    budget = _number(prefs.get("buying_budget"))
    if budget > 0 and analysis.asking_price <= budget:
        bonus += 3
    return bonus
