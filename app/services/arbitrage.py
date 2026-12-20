"""Cross-marketplace arbitrage detection."""

from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MarketListing
from app.services.analysis_engine import MARKETPLACE_FEES

DEFAULT_SHIPPING = 15.0


def _fee_pct(marketplace: str) -> float:
    return MARKETPLACE_FEES.get((marketplace or "other").lower(), 10.0)


def find_arbitrage(session: Session, min_roi_pct: float = 10.0, limit: int = 50) -> list[dict]:
    listings = list(session.scalars(select(MarketListing)).all())
    groups: dict[str, list[MarketListing]] = {}
    for listing in listings:
        if listing.product_key:
            groups.setdefault(listing.product_key, []).append(listing)
    opportunities: list[dict] = []
    for key, rows in groups.items():
        active = sorted(
            [r for r in rows if r.availability != "sold" and r.price > 0],
            key=lambda r: r.price,
        )
        if not active:
            continue
        buy = active[0]
        sold = [r for r in rows if r.availability == "sold" and r.sold_price]
        if sold:
            resale_price = float(median(r.sold_price for r in sold))
            sell_marketplace = max(sold, key=lambda r: r.sold_price or 0).marketplace
            basis = f"Median of {len(sold)} sold listing(s)."
            confidence = 80
        else:
            asks = [r for r in active if r.marketplace != buy.marketplace]
            if not asks:
                continue
            top = max(asks, key=lambda r: r.price)
            resale_price = top.price * 0.85
            sell_marketplace = top.marketplace
            basis = "Conservative 15% discount to the highest asking price on another marketplace."
            confidence = 45
        if sell_marketplace == buy.marketplace:
            continue
        fee_pct = _fee_pct(sell_marketplace)
        shipping = (
            DEFAULT_SHIPPING
            if sell_marketplace.lower()
            not in {"facebook marketplace", "offerup", "craigslist", "local"}
            else 0.0
        )
        fees = round(resale_price * fee_pct / 100, 2)
        net_profit = round(resale_price - fees - shipping - buy.price, 2)
        roi = round(net_profit / buy.price * 100, 1) if buy.price > 0 else 0.0
        if net_profit <= 0 or roi < min_roi_pct:
            continue
        score = round(min(100.0, 45 + roi * 0.35 + (confidence - 45) * 0.2))
        opportunities.append(
            {
                "product": buy.title,
                "product_key": key,
                "category": buy.category,
                "buy_marketplace": buy.marketplace,
                "buy_price": round(buy.price, 2),
                "buy_url": buy.url,
                "buy_listing_id": buy.id,
                "buy_condition": buy.condition,
                "sell_marketplace": sell_marketplace,
                "resale_price": round(resale_price, 2),
                "fee_pct": fee_pct,
                "fees": fees,
                "shipping": shipping,
                "net_profit": net_profit,
                "roi": roi,
                "opportunity_score": score,
                "confidence": confidence,
                "basis": basis,
                "comparable_count": len(rows),
            }
        )
    opportunities.sort(key=lambda row: (row["net_profit"], row["roi"]), reverse=True)
    return opportunities[:limit]
