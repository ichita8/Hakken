"""Seller DNA: observed seller behavior and risk signals."""

from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MarketListing, Seller


def _seller_key(record) -> str:
    return (
        (
            getattr(record, "seller_external_id", "")
            or getattr(record, "seller_name", "")
            or "unknown"
        )
        .strip()
        .lower()
    )


def update_seller_from_listing(session: Session, record) -> Seller | None:
    marketplace = getattr(record, "marketplace", "") or "Other"
    name = (getattr(record, "seller_name", "") or "").strip()
    key = _seller_key(record)
    if not name and key == "unknown":
        return None
    seller = session.scalars(
        select(Seller).where(Seller.marketplace == marketplace, Seller.seller_key == key)
    ).first()
    if seller is None:
        seller = Seller(marketplace=marketplace, seller_key=key, name=name or key)
        session.add(seller)
    if name:
        seller.name = name
    stats = getattr(record, "seller_stats", None) or {}
    if stats:
        seller.transactions = int(stats.get("transactions", seller.transactions or 0))
        for field in (
            "acceptance_rate",
            "avg_discount_pct",
            "response_minutes",
            "listing_accuracy",
            "shipping_reliability",
            "return_rate",
        ):
            if stats.get(field) is not None:
                setattr(seller, field, float(stats[field]))
        flags = stats.get("suspicious_flags")
        if isinstance(flags, list):
            seller.suspicious_flags = flags
        if stats.get("category_focus"):
            seller.category_focus = str(stats["category_focus"])
    return seller


def refresh_observed_seller_metrics(session: Session, seller: Seller) -> None:
    """Derive observable metrics from the seller's stored listings."""
    listings = list(
        session.scalars(
            select(MarketListing).where(
                MarketListing.marketplace == seller.marketplace,
                MarketListing.seller_name == seller.name,
            )
        ).all()
    )
    if not listings:
        return
    discounts = []
    for listing in listings:
        changes = listing.price_changes or []
        if changes:
            first = float(changes[0].get("from", listing.price) or listing.price)
            if first > 0:
                discounts.append((first - listing.price) / first * 100)
    if discounts and seller.avg_discount_pct is None:
        seller.avg_discount_pct = round(mean(discounts), 1)
    categories = [listing.category for listing in listings if listing.category]
    if categories and not seller.category_focus:
        seller.category_focus = max(set(categories), key=categories.count)
    described = sum(1 for listing in listings if (listing.description or "").strip())
    if seller.listing_accuracy is None:
        seller.listing_accuracy = round(described / len(listings) * 100, 1)


def build_seller_dna(session: Session, marketplace: str, seller_name: str) -> dict:
    seller = session.scalars(
        select(Seller).where(Seller.marketplace == marketplace, Seller.name == seller_name)
    ).first()
    listings = list(
        session.scalars(
            select(MarketListing).where(
                MarketListing.marketplace == marketplace,
                MarketListing.seller_name == seller_name,
            )
        ).all()
    )
    if seller is None:
        return {
            "found": False,
            "marketplace": marketplace,
            "name": seller_name,
            "listings_observed": len(listings),
            "summary": "No seller profile recorded yet.",
            "fraud_indicators": [],
        }
    refresh_observed_seller_metrics(session, seller)
    session.commit()
    flags = list(seller.suspicious_flags or [])
    if seller.listing_accuracy is not None and seller.listing_accuracy < 50:
        flags.append("Many listings have little or no description.")
    if seller.avg_discount_pct is not None and seller.avg_discount_pct >= 20:
        flags.append("Seller often drops prices by 20% or more.")
    dna = {
        "found": True,
        "marketplace": marketplace,
        "name": seller.name,
        "transactions": seller.transactions,
        "acceptance_rate": seller.acceptance_rate,
        "avg_negotiated_discount": seller.avg_discount_pct,
        "avg_discount_pct": seller.avg_discount_pct,
        "response_minutes": seller.response_minutes,
        "listing_accuracy": seller.listing_accuracy,
        "shipping_reliability": seller.shipping_reliability,
        "return_rate": seller.return_rate,
        "category_expertise": seller.category_focus,
        "listings_observed": len(listings),
        "suspicious_flags": flags,
        "fraud_indicators": flags,
    }
    parts = []
    if seller.transactions:
        parts.append(f"{seller.transactions} previous transactions")
    if seller.acceptance_rate is not None:
        parts.append(f"{seller.acceptance_rate:.0f}% acceptance rate")
    if seller.avg_discount_pct is not None:
        parts.append(f"average negotiated discount {seller.avg_discount_pct:.0f}%")
    if seller.category_focus:
        parts.append(f"{seller.category_focus} specialist")
    if seller.listing_accuracy is not None and seller.listing_accuracy < 65:
        parts.append("listings are often under-described")
    parts.append("low fraud indicators" if not flags else "fraud signals need review")
    dna["summary"] = "; ".join(parts).capitalize() + "."
    return dna


def list_sellers(session: Session) -> list[Seller]:
    return list(session.scalars(select(Seller).order_by(Seller.id.desc())).all())
