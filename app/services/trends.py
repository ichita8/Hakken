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
        if len(rows) < 2:
            continue
        first, last = rows[0], rows[-1]
        price_change = _pct_change(first.price, last.price)
        demand_change = _pct_change(first.demand_score, last.demand_score)
        supply_change = _pct_change(first.supply_count, last.supply_count)
        search_change = _pct_change(first.search_activity, last.search_activity)
        sell_change = _pct_change(first.sell_through_rate, last.sell_through_rate)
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
                "product_name": last.product_name,
                "direction": direction,
                "price_change_pct": price_change,
                "demand_change_pct": demand_change,
                "supply_change_pct": supply_change,
                "search_change_pct": search_change,
                "sell_through_change_pct": sell_change,
                "latest_price": round(last.price, 2),
                "first_price": round(first.price, 2),
                "projected_price_30d": round(last.price * (1 + (price_change / 100) * 0.5), 2),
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
