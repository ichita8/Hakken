"""Marketplace sync, listing inventory, and snapshot storage."""

import hashlib
from datetime import UTC, datetime, timedelta
from statistics import median

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import MarketListing, MarketSnapshot
from app.services.marketplace.base import ListingRecord
from app.services.seller_dna import update_seller_from_listing
from app.services.text_utils import keyword_match, product_key

SNAPSHOT_MIN_GAP = timedelta(hours=6)


def upsert_listing(session: Session, record: ListingRecord) -> tuple[MarketListing, bool]:
    now = datetime.now(UTC).replace(tzinfo=None)
    listing = session.scalars(
        select(MarketListing).where(
            MarketListing.marketplace == record.marketplace,
            MarketListing.external_id == record.external_id,
        )
    ).first()
    created = False
    if listing is None:
        listing = MarketListing(
            marketplace=record.marketplace,
            external_id=record.external_id,
            title=record.title,
            price=record.price,
        )
        session.add(listing)
        created = True
    if not created and listing.price and record.price and listing.price != record.price:
        changes = list(listing.price_changes or [])
        changes.append({"from": listing.price, "to": record.price, "at": now.isoformat()})
        listing.price_changes = changes
    listing.product_key = product_key(record.title)
    listing.title = record.title
    listing.description = record.description
    listing.url = record.url
    listing.image_urls = list(record.image_urls or [])
    listing.price = record.price
    listing.currency = str((record.engagement or {}).get("currency") or "USD")[:8]
    listing.category = record.category
    listing.condition = record.condition
    listing.seller_name = record.seller_name
    listing.seller_external_id = record.seller_external_id
    listing.location = record.location
    listing.shipping_cost = record.shipping_cost
    listing.listed_at = record.listed_at
    listing.engagement = dict(record.engagement or {})
    listing.availability = "sold" if record.status == "sold" else "available"
    listing.sold_price = record.sold_price
    listing.sold_at = record.sold_at
    listing.source = record.source
    listing.last_seen_at = now
    update_seller_from_listing(session, record)
    session.flush()
    return listing, created


def record_snapshots_for_keys(session: Session, keys: set[str]) -> int:
    """Write a trend snapshot for each product from the stored listings.

    Demand signals come from what Hakken can observe: active supply, sold
    listings, marketplace spread, and (when provided) the record's own
    demand numbers. A snapshot is skipped if the product has a fresh one.
    """
    now = datetime.now(UTC).replace(tzinfo=None)
    written = 0
    for key in keys:
        if not key:
            continue
        latest = session.scalars(
            select(MarketSnapshot)
            .where(MarketSnapshot.product_key == key)
            .order_by(MarketSnapshot.observed_at.desc())
        ).first()
        if (
            latest is not None
            and latest.observed_at
            and now - latest.observed_at < SNAPSHOT_MIN_GAP
        ):
            continue
        rows = list(
            session.scalars(select(MarketListing).where(MarketListing.product_key == key)).all()
        )
        if not rows:
            continue
        active = [r for r in rows if r.availability != "sold" and r.price > 0]
        sold = [r for r in rows if r.availability == "sold" and r.sold_price]
        if sold:
            price = float(median(r.sold_price for r in sold))
        elif active:
            price = float(median(r.price for r in active))
        else:
            continue
        supply = len(active)
        sold_count = len(sold)
        marketplaces = {r.marketplace for r in rows}
        sold_share = sold_count / (sold_count + supply) if (sold_count + supply) else 0.0
        demand = round(min(100.0, 35 + sold_share * 45 + (10 if len(marketplaces) > 1 else 0)), 1)
        search = round(min(100.0, 40 + demand * 0.4), 1)
        sell_through = round(sold_share * 100, 1)
        newest = max(rows, key=lambda r: r.last_seen_at or r.first_seen_at or now)
        session.add(
            MarketSnapshot(
                product_key=key,
                product_name=newest.title,
                category=newest.category or "Other",
                marketplace=newest.marketplace,
                price=round(price, 2),
                demand_score=demand,
                supply_count=supply,
                search_activity=search,
                sell_through_rate=sell_through,
                observed_at=now,
            )
        )
        written += 1
    return written


def sync_connector(session: Session, connector, query: str | None = None, limit: int = 50) -> dict:
    records = connector.fetch(query=query, limit=limit)
    created = 0
    updated = 0
    keys: set[str] = set()
    for record in records:
        listing, was_created = upsert_listing(session, record)
        if was_created:
            created += 1
        else:
            updated += 1
        if record.source != "demo" and listing.product_key:
            keys.add(listing.product_key)
    snapshots = record_snapshots_for_keys(session, keys) if keys else 0
    session.commit()
    return {
        "connector": getattr(connector, "name", "unknown"),
        "fetched": len(records),
        "created": created,
        "updated": updated,
        "snapshots": snapshots,
    }


def ensure_demo_snapshots(session: Session) -> int:
    """Load demo trend history once, and refresh it when it gets older than 7 days."""
    from app.services.marketplace.connectors import DemoConnector

    demo_rows = DemoConnector().snapshots()
    demo_keys = {row["product_key"] for row in demo_rows}
    existing = list(
        session.scalars(
            select(MarketSnapshot).where(MarketSnapshot.product_key.in_(demo_keys))
        ).all()
    )
    now = datetime.now(UTC).replace(tzinfo=None)
    if existing:
        newest = max((row.observed_at for row in existing), default=None)
        if newest is not None and now - newest < timedelta(days=7):
            return 0
        session.execute(delete(MarketSnapshot).where(MarketSnapshot.product_key.in_(demo_keys)))
    for row in demo_rows:
        session.add(MarketSnapshot(**row))
    session.commit()
    return len(demo_rows)


def sync_demo_market(session: Session) -> dict:
    from app.services.marketplace.connectors import DemoConnector

    result = sync_connector(session, DemoConnector())
    result["snapshots"] = ensure_demo_snapshots(session)
    return result


def sync_ebay_market(session: Session, query: str, limit: int = 20) -> dict:
    from app.services.marketplace.connectors import get_connector

    return sync_connector(session, get_connector("ebay"), query=query, limit=limit)


def import_url_listing(session: Session, url: str) -> dict:
    """Scrape one listing URL and store it in the market database."""
    from app.services.marketplace.scraper import scrape_listing

    record = scrape_listing(url)
    listing, created = upsert_listing(session, record)
    snapshots = record_snapshots_for_keys(
        session, {listing.product_key} if listing.product_key else set()
    )
    session.commit()
    return {
        "listing_id": listing.id,
        "title": listing.title,
        "price": listing.price,
        "marketplace": listing.marketplace,
        "created": created,
        "snapshots": snapshots,
    }


def import_listings(session: Session, items: list[dict]) -> dict:
    created = 0
    updated = 0
    keys: set[str] = set()
    for item in items:
        marketplace = str(item.get("marketplace") or "Other")
        title = str(item.get("title") or "").strip()
        if not title or item.get("price") in (None, ""):
            continue
        external_id = str(
            item.get("external_id")
            or hashlib.sha1(f"{marketplace}:{title}:{item.get('url', '')}".encode()).hexdigest()[
                :16
            ]
        )
        record = ListingRecord(
            marketplace=marketplace,
            external_id=external_id,
            title=title,
            price=float(item["price"]),
            description=str(item.get("description") or ""),
            url=str(item.get("url") or ""),
            image_urls=list(item.get("image_urls") or []),
            category=str(item.get("category") or "Other"),
            condition=str(item.get("condition") or "Unknown"),
            seller_name=str(item.get("seller_name") or ""),
            location=str(item.get("location") or ""),
            shipping_cost=float(item.get("shipping_cost") or 0),
            status=str(item.get("status") or "available"),
            sold_price=float(item["sold_price"]) if item.get("sold_price") else None,
            source="import",
        )
        listing, was_created = upsert_listing(session, record)
        if was_created:
            created += 1
        else:
            updated += 1
        if listing.product_key:
            keys.add(listing.product_key)
    snapshots = record_snapshots_for_keys(session, keys)
    session.commit()
    return {
        "fetched": created + updated,
        "created": created,
        "updated": updated,
        "snapshots": snapshots,
    }


def list_market_listings(
    session: Session,
    *,
    marketplace: str | None = None,
    category: str | None = None,
    status: str | None = None,
    query: str | None = None,
    limit: int = 200,
) -> list[MarketListing]:
    stmt = select(MarketListing).order_by(MarketListing.id.desc())
    if marketplace:
        stmt = stmt.where(MarketListing.marketplace == marketplace)
    if category:
        stmt = stmt.where(MarketListing.category == category)
    if status == "sold":
        stmt = stmt.where(MarketListing.availability == "sold")
    elif status == "available":
        stmt = stmt.where(MarketListing.availability != "sold")
    rows = list(session.scalars(stmt).all())
    if query:
        rows = [row for row in rows if keyword_match(row.title, query)]
    return rows[:limit]


def market_overview(session: Session) -> dict:
    listings = list(session.scalars(select(MarketListing)).all())
    by_marketplace: dict[str, int] = {}
    for listing in listings:
        by_marketplace[listing.marketplace] = by_marketplace.get(listing.marketplace, 0) + 1
    active = [l for l in listings if l.availability != "sold"]
    sold = [l for l in listings if l.availability == "sold"]
    return {
        "total_listings": len(listings),
        "active_listings": len(active),
        "sold_listings": len(sold),
        "marketplaces": len(by_marketplace),
        "by_marketplace": by_marketplace,
        "listings_with_images": sum(1 for l in listings if l.image_urls),
    }
