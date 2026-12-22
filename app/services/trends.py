"""RIM-Forecast powered trend prediction from market snapshots."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MarketSnapshot
from app.services.text_utils import keyword_match


def _pct_change(first: float, last: float) -> float:
    if not first:
        return 0.0
    return round((last - first) / first * 100, 1)


def _direction(change: float) -> str:
    if change > 2:
        return "rising"
    if change < -2:
        return "falling"
    return "stable"


def category_trends(session: Session, window_days: int = 90) -> list[dict]:
    # Add one day of margin so the oldest snapshot is not cut off by clock drift.
    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=window_days + 1)
    snapshots = list(
        session.scalars(
            select(MarketSnapshot)
            .where(MarketSnapshot.observed_at >= cutoff)
            .order_by(MarketSnapshot.observed_at.asc())
        ).all()
    )
    grouped: dict[str, list[MarketSnapshot]] = {}
    for snap in snapshots:
        grouped.setdefault(snap.category, []).append(snap)
    results = []
    for category, rows in grouped.items():
        # Compare each product's own history, then average across products so a
        # category with many items is not dominated by one product mix change.
        by_product: dict[str, list[MarketSnapshot]] = {}
        for snap in rows:
            by_product.setdefault(snap.product_key or snap.product_name, []).append(snap)
        changes: list[dict[str, float]] = []
        latest_prices: list[float] = []
        latest_name = rows[-1].product_name
        for product_rows in by_product.values():
            product_rows.sort(key=lambda s: s.observed_at)
            if len(product_rows) < 2:
                continue
            first, last = product_rows[0], product_rows[-1]
            changes.append(
                {
                    "price": _pct_change(first.price, last.price),
                    "demand": _pct_change(first.demand_score, last.demand_score),
                    "supply": _pct_change(first.supply_count, last.supply_count),
                    "search": _pct_change(first.search_activity, last.search_activity),
                    "sell": _pct_change(first.sell_through_rate, last.sell_through_rate),
                }
            )
            latest_prices.append(last.price)
            latest_name = last.product_name
        if not changes:
            continue
        count = len(changes)
        price_change = round(sum(c["price"] for c in changes) / count, 1)
        demand_change = round(sum(c["demand"] for c in changes) / count, 1)
        supply_change = round(sum(c["supply"] for c in changes) / count, 1)
        search_change = round(sum(c["search"] for c in changes) / count, 1)
        sell_change = round(sum(c["sell"] for c in changes) / count, 1)
        latest_price = round(sorted(latest_prices)[len(latest_prices) // 2], 2)
        direction = _direction(price_change)
        if direction == "rising":
            verb = "increased"
        elif direction == "falling":
            verb = "decreased"
        else:
            verb = "stayed near"
        results.append(
            {
                "category": category,
                "product_name": latest_name,
                "products": count,
                "direction": direction,
                "price_change_pct": price_change,
                "demand_change_pct": demand_change,
                "supply_change_pct": supply_change,
                "search_change_pct": search_change,
                "sell_through_change_pct": sell_change,
                "latest_price": latest_price,
                "first_price": round(latest_price / (1 + price_change / 100), 2)
                if price_change != -100
                else 0.0,
                "projected_price_30d": round(latest_price * (1 + (price_change / 100) * 0.5), 2),
                "conclusion": (
                    f"Prices for {category.lower()} have {verb} "
                    f"{abs(price_change):.0f}% over the last {window_days} days. "
                    f"Demand is {_direction(demand_change)}, supply is {_direction(supply_change)}, "
                    f"and search activity is {search_change:+.0f}%."
                ),
            }
        )
    results.sort(key=lambda row: row["price_change_pct"], reverse=True)
    return results


def product_trend(session: Session, query: str, window_days: int = 90) -> dict:
    # Add one day of margin so the oldest snapshot is not cut off by clock drift.
    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=window_days + 1)
    snapshots = list(
        session.scalars(
            select(MarketSnapshot)
            .where(MarketSnapshot.observed_at >= cutoff)
            .order_by(MarketSnapshot.observed_at.asc())
        ).all()
    )
    matches = [s for s in snapshots if keyword_match(s.product_name, query)]
    if not matches:
        return {
            "found": False,
            "query": query,
            "summary": "No trend history found for this product. Sync a marketplace or add snapshots first.",
        }
    # Keep one product only, so rows from different products never mix.
    groups: dict[str, list[MarketSnapshot]] = {}
    for snap in matches:
        groups.setdefault(snap.product_key or snap.product_name, []).append(snap)
    matches = max(groups.values(), key=len)
    matches.sort(key=lambda s: s.observed_at)
    first, last = matches[0], matches[-1]
    price_change = _pct_change(first.price, last.price)
    demand_change = _pct_change(first.demand_score, last.demand_score)
    supply_change = _pct_change(first.supply_count, last.supply_count)
    search_change = _pct_change(first.search_activity, last.search_activity)
    sell_change = _pct_change(first.sell_through_rate, last.sell_through_rate)
    projection = round(last.price * (1 + (price_change / 100) * 0.5), 2)
    if price_change > 8 and demand_change > 8 and supply_change <= 0:
        signal = "Emerging category. Early-stage demand acceleration detected."
    elif price_change > 2:
        signal = "Uptrend. Demand is stronger than supply."
    elif price_change < -2:
        signal = "Downtrend. Prices are falling."
    else:
        signal = "Stable. No clear trend signal."
    return {
        "found": True,
        "query": query,
        "product_name": last.product_name,
        "category": last.category,
        "marketplace": last.marketplace,
        "first_price": round(first.price, 2),
        "latest_price": round(last.price, 2),
        "price_change_pct": price_change,
        "demand_change_pct": demand_change,
        "supply_change_pct": supply_change,
        "search_change_pct": search_change,
        "sell_through_change_pct": sell_change,
        "projected_price_30d": projection,
        "direction": _direction(price_change),
        "signal": signal,
        "conclusion": (
            f"{last.product_name} | 90-day price: ${first.price:,.0f} -> ${last.price:,.0f} | "
            f"Demand: {demand_change:+.0f}% | Supply: {supply_change:+.0f}% | "
            f"Search activity: {search_change:+.0f}% | Sell-through: {sell_change:+.0f}%. "
            f"AI conclusion: {signal}"
        ),
    }
