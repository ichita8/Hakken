"""Portfolio persistence, analytics, and dashboard metrics."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Analysis, PortfolioItem
from app.services.financial_engine import DECISIONS


def add_portfolio_item(
    session: Session,
    *,
    title: str,
    acquisition_price: float,
    category: str = "Other",
    marketplace_bought: str = "",
    listing_price: float | None = None,
    notes: str = "",
    analysis_id: str = "",
    user_id: int | None = None,
) -> PortfolioItem:
    item = PortfolioItem(
        user_id=user_id,
        title=title.strip(),
        category=category,
        marketplace_bought=marketplace_bought,
        analysis_id=analysis_id,
        acquisition_price=acquisition_price,
        listing_price=listing_price,
        notes=notes,
        status="active",
    )
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def list_portfolio_items(session: Session, user_id: int | None = None) -> list[PortfolioItem]:
    stmt = select(PortfolioItem).order_by(PortfolioItem.id.desc())
    if user_id is not None:
        stmt = stmt.where(PortfolioItem.user_id == user_id)
    return list(session.scalars(stmt).all())


def get_portfolio_item(session: Session, item_id: int) -> PortfolioItem | None:
    return session.get(PortfolioItem, item_id)


def mark_item_listed(
    session: Session, item: PortfolioItem, listing_price: float | None = None
) -> PortfolioItem:
    item.status = "listed"
    if listing_price is not None:
        item.listing_price = listing_price
    session.commit()
    session.refresh(item)
    return item


def update_portfolio_item(session: Session, item: PortfolioItem, **fields) -> PortfolioItem:
    allowed = {"title", "category", "listing_price", "notes", "marketplace_bought"}
    for key, value in fields.items():
        if key in allowed:
            setattr(item, key, value)
    session.commit()
    session.refresh(item)
    return item


def mark_item_sold(
    session: Session,
    item: PortfolioItem,
    *,
    sold_price: float,
    fees_paid: float = 0.0,
    shipping_paid: float = 0.0,
    sold_date: date | None = None,
) -> PortfolioItem:
    item.sold_price = sold_price
    item.fees_paid = fees_paid
    item.shipping_paid = shipping_paid
    item.sold_date = sold_date or date.today()
    item.status = "sold"
    session.commit()
    session.refresh(item)
    return item


def delete_portfolio_item(session: Session, item: PortfolioItem) -> None:
    session.delete(item)
    session.commit()


def portfolio_summary(session: Session, user_id: int | None = None) -> dict:
    items = list_portfolio_items(session, user_id)
    sold = [i for i in items if i.status == "sold" and i.sold_price is not None]
    active = [i for i in items if i.status != "sold"]
    realized_profit = round(sum(i.realized_profit or 0.0 for i in sold), 2)
    active_invested = round(sum(i.acquisition_price for i in active), 2)
    total_invested = round(sum(i.acquisition_price for i in items), 2)

    rois = []
    holding_days = []
    for item in sold:
        if item.acquisition_price > 0:
            rois.append((item.realized_profit or 0.0) / item.acquisition_price * 100)
        if item.sold_date and item.created_at:
            holding_days.append(max(0, (item.sold_date - item.created_at.date()).days))
    avg_roi = round(sum(rois) / len(rois), 1) if rois else 0.0
    win_rate = (
        round(sum(1 for i in sold if (i.realized_profit or 0.0) > 0) / len(sold) * 100, 1)
        if sold
        else 0.0
    )
    avg_holding = round(sum(holding_days) / len(holding_days), 1) if holding_days else 0.0

    profit_by_category: dict[str, float] = {}
    for item in sold:
        profit_by_category[item.category] = profit_by_category.get(item.category, 0.0) + (
            item.realized_profit or 0.0
        )
    best_category = ""
    if profit_by_category:
        best_category = max(profit_by_category, key=lambda c: profit_by_category[c])

    return {
        "total_purchases": len(items),
        "active_inventory": len(active),
        "listed_inventory": sum(1 for i in active if i.status == "listed"),
        "sold_count": len(sold),
        "active_invested": active_invested,
        "total_invested": total_invested,
        "realized_profit": realized_profit,
        "avg_roi": avg_roi,
        "win_rate": win_rate,
        "avg_holding_days": avg_holding,
        "best_category": best_category,
    }


def portfolio_analytics(session: Session, user_id: int | None = None) -> dict:
    items = list_portfolio_items(session, user_id)
    sold = [i for i in items if i.status == "sold" and i.sold_price is not None]
    fastest = []
    for item in sold:
        days = None
        if item.sold_date and item.created_at:
            days = max(0, (item.sold_date - item.created_at.date()).days)
        fastest.append(
            {
                "title": item.title,
                "days": days,
                "profit": item.realized_profit,
                "category": item.category,
            }
        )
    fastest = [row for row in fastest if row["days"] is not None]
    fastest.sort(key=lambda row: row["days"])

    by_category: dict[str, dict] = {}
    for item in sold:
        entry = by_category.setdefault(
            item.category, {"category": item.category, "profit": 0.0, "sales": 0}
        )
        entry["profit"] = round(entry["profit"] + (item.realized_profit or 0.0), 2)
        entry["sales"] += 1
    categories = sorted(by_category.values(), key=lambda row: row["profit"], reverse=True)

    revenue: dict[str, float] = {}
    for item in sold:
        if item.sold_date and item.sold_price:
            month = item.sold_date.strftime("%Y-%m")
            revenue[month] = round(revenue.get(month, 0.0) + item.sold_price, 2)
    revenue_over_time = [{"month": k, "revenue": v} for k, v in sorted(revenue.items())]
    return {
        "fastest_selling": fastest[:5],
        "category_performance": categories,
        "revenue_over_time": revenue_over_time,
    }


def analysis_summary(session: Session, user_id: int | None = None) -> dict:
    stmt = select(Analysis)
    if user_id is not None:
        stmt = stmt.where(Analysis.user_id == user_id)
    rows = list(session.scalars(stmt).all())
    counts = {decision: 0 for decision in DECISIONS}
    for row in rows:
        if row.decision in counts:
            counts[row.decision] += 1
    scores = [row.opportunity_score for row in rows if row.opportunity_score is not None]
    return {
        "total_analyses": len(rows),
        "fallback_analyses": sum(1 for row in rows if row.is_fallback),
        "decision_counts": counts,
        "buy_count": counts.get("BUY", 0),
        "average_score": round(sum(scores) / len(scores)) if scores else 0,
        "potential_profit": round(
            sum(row.net_profit or 0.0 for row in rows if (row.net_profit or 0.0) > 0), 2
        ),
    }
