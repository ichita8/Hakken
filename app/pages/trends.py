from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.components.formatting import money
from app.database.connection import SessionLocal
from app.services.trends import category_trends, product_trend


def register() -> None:
    @ui.page("/trends")
    def trends() -> None:
        user = require_user()
        if user is None:
            return
        page_frame(
            "Trend prediction",
            "RIM-Forecast reads price, demand, supply, search activity, and sell-through changes.",
            user,
        )
        with SessionLocal() as session:
            categories = category_trends(session)
        if not categories:
            ui.label(
                "No trend history yet. Load the demo market on the Market page, then refresh."
            ).classes("text-slate-500")
        else:
            ui.label("Category trends (90 days)").classes("text-xl font-semibold")
            for trend in categories:
                with ui.card().classes("w-full max-w-4xl"):
                    with ui.row().classes("w-full items-center justify-between"):
                        ui.label(trend["category"]).classes("text-lg font-semibold")
                        ui.label(
                            f"{trend['price_change_pct']:+.1f}% · {trend['direction'].upper()}"
                        ).classes("font-bold")
                    ui.label(trend["conclusion"]).classes("text-sm text-slate-600")
                    ui.label(
                        f"Latest {money(trend['latest_price'])} · "
                        f"30-day projection {money(trend['projected_price_30d'])} · "
                        f"Demand {trend['demand_change_pct']:+.0f}% · "
                        f"Supply {trend['supply_change_pct']:+.0f}% · "
                        f"Search {trend['search_change_pct']:+.0f}% · "
                        f"Sell-through {trend['sell_through_change_pct']:+.0f}%"
                    ).classes("text-sm text-slate-500")

        ui.label("Product lookup").classes("text-xl font-semibold mt-4")
        with ui.row().classes("items-center gap-3 w-full max-w-4xl"):
            query = ui.input("Product name (e.g. Nikon Coolpix 990)").classes("flex-1")
            result_box = ui.column().classes("w-full max-w-4xl gap-2")

            def lookup() -> None:
                result_box.clear()
                with SessionLocal() as session:
                    result = product_trend(session, query.value or "")
                with result_box:
                    if not result.get("found"):
                        ui.label(str(result.get("summary", "No trend found."))).classes(
                            "text-slate-500"
                        )
                        return
                    with ui.card().classes("w-full"):
                        ui.label(result["product_name"]).classes("text-lg font-semibold")
                        ui.label(result["conclusion"]).classes("text-sm text-slate-700")
                        ui.label(
                            f"90-day price {money(result['first_price'])} -> {money(result['latest_price'])} "
                            f"({result['price_change_pct']:+.1f}%) · "
                            f"30-day projection {money(result['projected_price_30d'])}"
                        ).classes("text-sm text-slate-500")

            ui.button("Predict trend", on_click=lookup).props("color=primary")
