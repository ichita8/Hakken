from datetime import date, datetime, timedelta

from app.services.portfolio_service import (
    add_portfolio_item,
    delete_portfolio_item,
    list_portfolio_items,
    mark_item_sold,
    portfolio_summary,
)


def test_add_mark_sold_and_summarize(session) -> None:
    sold_item = add_portfolio_item(
        session,
        title="Nikon Nikkor 50mm",
        acquisition_price=171.0,
        category="Cameras",
        marketplace_bought="eBay",
        listing_price=264.0,
    )
    active_item = add_portfolio_item(
        session,
        title="Sony WH-1000XM5",
        acquisition_price=95.0,
        category="Electronics",
    )
    assert len(list_portfolio_items(session)) == 2
    assert active_item.status == "active"

    sold_item.created_at = datetime.now() - timedelta(days=10)
    session.commit()
    mark_item_sold(
        session,
        sold_item,
        sold_price=264.0,
        fees_paid=30.0,
        shipping_paid=18.0,
        sold_date=date.today(),
    )
    assert sold_item.status == "sold"
    assert sold_item.realized_profit == 45.0

    summary = portfolio_summary(session)
    assert summary["total_purchases"] == 2
    assert summary["active_inventory"] == 1
    assert summary["sold_count"] == 1
    assert summary["active_invested"] == 95.0
    assert summary["realized_profit"] == 45.0
    assert summary["avg_roi"] == 26.3
    assert summary["win_rate"] == 100.0
    assert summary["avg_holding_days"] >= 9
    assert summary["best_category"] == "Cameras"


def test_win_rate_and_losses(session) -> None:
    winner = add_portfolio_item(session, title="Winner", acquisition_price=100.0)
    loser = add_portfolio_item(session, title="Loser", acquisition_price=100.0)
    mark_item_sold(session, winner, sold_price=180.0, fees_paid=20.0, shipping_paid=10.0)
    mark_item_sold(session, loser, sold_price=90.0, fees_paid=10.0)
    summary = portfolio_summary(session)
    assert summary["realized_profit"] == 30.0
    assert summary["win_rate"] == 50.0
    assert summary["active_inventory"] == 0


def test_delete_item(session) -> None:
    item = add_portfolio_item(session, title="Temp", acquisition_price=10.0)
    delete_portfolio_item(session, item)
    assert list_portfolio_items(session) == []
