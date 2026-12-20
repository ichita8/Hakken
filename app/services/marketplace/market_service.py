"""Marketplace sync, listing inventory, and snapshot storage."""

import hashlib
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import MarketListing, MarketSnapshot
from app.services.marketplace.base import ListingRecord
from app.services.seller_dna import update_seller_from_listing
from app.services.text_utils import keyword_match, product_key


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

    if record.demand_score is not None and record.source != "demo":
        session.add(
            MarketSnapshot(
                product_key=listing.product_key,
                product_name=record.title,
                category=record.category,
                marketplace=record.marketplace,
                price=record.sold_price or record.price,
                demand_score=float(record.demand_score),
                supply_count=int(record.supply_count or 0),
                search_activity=float(record.search_activity or 50),
                sell_through_rate=float(record.sell_through_rate or 0),
                observed_at=now,
            )
        )
    return listing, created


def sync_connector(session: Session, connector, query: str | None = None, limit: int = 50) -> dict:
    records = connector.fetch(query=query, limit=limit)
    created = 0
    updated = 0
    for record in records:
        _, was_created = upsert_listing(session, record)
        if was_created:
            created += 1
        else:
            updated += 1
    session.commit()
    return {
        "connector": getattr(connector, "name", "unknown"),
        "fetched": len(records),
        "created": created,
        "updated": updated,
    }


def ensure_demo_snapshots(session: Session) -> int:
    from app.services.marketplace.connectors import DemoConnector

    existing = session.scalar(select(func.count(MarketSnapshot.id))) or 0
    if existing:
        return 0
    rows = DemoConnector().snapshots()
    for row in rows:
        session.add(MarketSnapshot(**row))
    session.commit()
    return len(rows)


def sync_demo_market(session: Session) -> dict:
    from app.services.marketplace.connectors import DemoConnector

    result = sync_connector(session, DemoConnector())
    result["snapshots"] = ensure_demo_snapshots(session)
    return result


def sync_ebay_market(session: Session, query: str, limit: int = 20) -> dict:
    from app.services.marketplace.connectors import get_connector

    return sync_connector(session, get_connector("ebay"), query=query, limit=limit)


def import_listings(session: Session, items: list[dict]) -> dict:
    created = 0
    updated = 0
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
        _, was_created = upsert_listing(session, record)
        if was_created:
            created += 1
        else:
            updated += 1
    session.commit()
    return {"fetched": created + updated, "created": created, "updated": updated}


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
