from datetime import date

from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.components.formatting import money, percent
from app.database.connection import SessionLocal
from app.models import Analysis
from app.services.exit_plan import build_exit_plan
from app.services.financial_engine import CATEGORIES, MARKETPLACES
from app.services.learning import record_outcome_for_sale
from app.services.portfolio_service import (
    add_portfolio_item,
    delete_portfolio_item,
    get_portfolio_item,
    list_portfolio_items,
    mark_item_listed,
    mark_item_sold,
    portfolio_analytics,
    portfolio_summary,
)


def register() -> None:
    @ui.page("/portfolio")
    def portfolio() -> None:
        user = require_user()
        if user is None:
            return
        page_frame(
            "Portfolio",
            "Track inventory, acquisition costs, listings, completed sales, and realized profit.",
            user,
        )
        with SessionLocal() as session:
            summary = portfolio_summary(session, user.id)
            analytics = portfolio_analytics(session, user.id)
            rows = []
            for item in list_portfolio_items(session, user.id):
                analysis = None
                if item.analysis_id.isdigit():
                    analysis = session.get(Analysis, int(item.analysis_id))
                layers = analysis.layers if analysis else {}
                plan = build_exit_plan(
                    title=item.title,
                    category=item.category,
                    condition=analysis.condition if analysis else "Good / Used",
                    acquisition_price=item.acquisition_price,
                    layers=layers,
                    preferred_marketplaces=list(user.preferred_marketplaces or []),
                )
                session.expunge(item)
                rows.append((item, plan))
        with ui.grid(columns=4).classes("w-full max-w-6xl"):
            for label, value in [
                ("Realized profit", money(summary["realized_profit"], 2)),
                ("Capital in active inventory", money(summary["active_invested"], 2)),
                ("Active inventory", str(summary["active_inventory"])),
                ("Average ROI (sold)", percent(summary["avg_roi"])),
            ]:
                with ui.card().classes("w-full shadow-sm"):
                    ui.label(label).classes("text-sm text-slate-500")
                    ui.label(value).classes("text-2xl font-bold")

        with ui.card().classes("w-full max-w-4xl"):
            ui.label("Add inventory item").classes("text-lg font-semibold")
            title = ui.input("Item title *").classes("w-full")
            with ui.row().classes("w-full gap-4"):
                acquisition = ui.number("Acquisition price (USD) *", min=0, precision=2).classes(
                    "flex-1"
                )
                listing_price = ui.number(
                    "Planned listing price (USD)", min=0, precision=2
                ).classes("flex-1")
            with ui.row().classes("w-full gap-4"):
                category = ui.select(CATEGORIES, value="Other", label="Category").classes("flex-1")
                marketplace = ui.select(MARKETPLACES, value="eBay", label="Bought from").classes(
                    "flex-1"
                )
            notes = ui.input("Notes").classes("w-full")

            def add_item() -> None:
                if not (title.value or "").strip():
                    ui.notify("Enter an item title.", type="warning")
                    return
                if not acquisition.value or acquisition.value <= 0:
                    ui.notify("Enter an acquisition price above zero.", type="warning")
                    return
                with SessionLocal() as session:
                    add_portfolio_item(
                        session,
                        title=title.value.strip(),
                        acquisition_price=float(acquisition.value),
                        category=category.value,
                        marketplace_bought=marketplace.value,
                        listing_price=(
                            float(listing_price.value)
                            if listing_price.value and listing_price.value > 0
                            else None
                        ),
                        notes=notes.value or "",
                        user_id=user.id,
                    )
                ui.navigate.to("/portfolio")

            ui.button("Add item", icon="add", on_click=add_item).props("color=primary")

        if analytics["fastest_selling"] or analytics["category_performance"]:
            with ui.card().classes("w-full max-w-4xl"):
                ui.label("Portfolio analytics").classes("text-lg font-semibold")
                if analytics["fastest_selling"]:
                    ui.label(
                        "Fastest-selling: "
                        + "; ".join(
                            f"{row['title']} ({row['days']} days, {money(row['profit'], 2)})"
                            for row in analytics["fastest_selling"]
                        )
                    ).classes("text-sm text-slate-600")
                if analytics["category_performance"]:
                    ui.label(
                        "Category profit: "
                        + "; ".join(
                            f"{row['category']}: {money(row['profit'], 2)} ({row['sales']} sales)"
                            for row in analytics["category_performance"]
                        )
                    ).classes("text-sm text-slate-600")
                if analytics["revenue_over_time"]:
                    ui.label(
                        "Revenue over time: "
                        + "; ".join(
                            f"{row['month']}: {money(row['revenue'], 2)}"
                            for row in analytics["revenue_over_time"]
                        )
                    ).classes("text-sm text-slate-600")
                ui.label(
                    f"Win rate {percent(summary['win_rate'])} · Average holding period "
                    f"{summary['avg_holding_days']:.1f} days · Best category {summary['best_category'] or '—'}"
                ).classes("text-sm text-slate-600")

        ui.label("Inventory").classes("text-xl font-semibold mt-4")
        if not rows:
            ui.label("No items yet. Add an item to start tracking your flipping business.").classes(
                "text-slate-500"
            )
            return
        for item, plan in rows:
            with ui.card().classes("w-full max-w-4xl"):
                with ui.row().classes("w-full items-center justify-between gap-4"):
                    with ui.column().classes("gap-1"):
                        ui.label(item.title).classes("text-lg font-semibold")
                        details = (
                            f"{item.status.upper()} · {item.category} · "
                            f"bought {money(item.acquisition_price, 2)}"
                        )
                        if item.marketplace_bought:
                            details += f" on {item.marketplace_bought}"
                        if item.status == "sold":
                            details += (
                                f" · sold {money(item.sold_price, 2)} · profit "
                                f"{money(item.realized_profit, 2)}"
                            )
                        elif item.listing_price:
                            details += f" · list at {money(item.listing_price, 2)}"
                        ui.label(details).classes("text-sm text-slate-600")
                        if item.notes:
                            ui.label(item.notes).classes("text-sm text-slate-500")
                    with ui.row().classes("gap-2 items-center"):
                        if item.status == "active":

                            def mark_listed(
                                item_id: int = item.id,
                                price: float = plan["recommended_listing_price"],
                            ) -> None:
                                with SessionLocal() as session:
                                    db_item = get_portfolio_item(session, item_id)
                                    if db_item is not None:
                                        mark_item_listed(session, db_item, price)
                                ui.navigate.to("/portfolio")

                            ui.button("Mark listed", on_click=mark_listed).props("outline")
                        if item.status != "sold":
                            with ui.dialog() as dialog, ui.card().classes("gap-3"):
                                ui.label(f"Mark sold: {item.title}").classes(
                                    "text-lg font-semibold"
                                )
                                sold_price = ui.number(
                                    "Sold price (USD) *", min=0, precision=2
                                ).classes("w-full")
                                fees = ui.number("Fees (USD)", min=0, precision=2, value=0).classes(
                                    "w-full"
                                )
                                shipping = ui.number(
                                    "Shipping cost (USD)", min=0, precision=2, value=0
                                ).classes("w-full")
                                negotiated = ui.checkbox("I negotiated this price")

                                def confirm_sale(
                                    item_id: int = item.id,
                                    sold_price=sold_price,
                                    fees=fees,
                                    shipping=shipping,
                                    negotiated=negotiated,
                                    dialog=dialog,
                                ) -> None:
                                    if not sold_price.value or sold_price.value <= 0:
                                        ui.notify("Enter a sold price above zero.", type="warning")
                                        return
                                    with SessionLocal() as session:
                                        db_item = get_portfolio_item(session, item_id)
                                        if db_item is not None:
                                            mark_item_sold(
                                                session,
                                                db_item,
                                                sold_price=float(sold_price.value),
                                                fees_paid=float(fees.value or 0),
                                                shipping_paid=float(shipping.value or 0),
                                                sold_date=date.today(),
                                            )
                                            record_outcome_for_sale(
                                                session,
                                                db_item,
                                                negotiation_accepted=True
                                                if negotiated.value
                                                else None,
                                            )
                                    dialog.close()
                                    ui.navigate.to("/portfolio")

                                ui.button("Save sale", on_click=confirm_sale).props("color=primary")
                            ui.button("Mark sold", on_click=dialog.open).props("outline")

                        def remove_item(item_id: int = item.id) -> None:
                            with SessionLocal() as session:
                                db_item = get_portfolio_item(session, item_id)
                                if db_item is not None:
                                    delete_portfolio_item(session, db_item)
                            ui.navigate.to("/portfolio")

                        ui.button("Delete", icon="delete", on_click=remove_item).props(
                            "flat color=negative"
                        )
                if item.status != "sold":
                    with ui.expansion("Exit plan").classes("w-full"):
                        ui.label(
                            f"List at {money(plan['recommended_listing_price'])} "
                            f"(quick sale {money(plan['quick_sale_price'])}) on {plan['best_marketplace']}."
                        ).classes("text-sm font-semibold")
                        ui.label(f"Listing title: {plan['listing_title']}").classes(
                            "text-sm text-slate-600"
                        )
                        ui.label(
                            f"Expected sale time: {plan['expected_sale_time']} · "
                            f"Expected profit: {money(plan['expected_profit'])}"
                        ).classes("text-sm text-slate-600")
                        ui.label(f"Description:\n{plan['description']}").classes(
                            "text-sm text-slate-600 whitespace-pre-line"
                        )
                        ui.label("Photo checklist: " + "; ".join(plan["photo_checklist"])).classes(
                            "text-sm text-slate-600"
                        )
                        ui.label(f"Shipping: {plan['shipping_recommendation']}").classes(
                            "text-sm text-slate-600"
                        )
