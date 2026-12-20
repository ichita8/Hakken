from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.components.formatting import money, percent
from app.database.connection import SessionLocal
from app.services.alerts import scan_arbitrage_alerts
from app.services.arbitrage import find_arbitrage


def register() -> None:
    @ui.page("/arbitrage")
    def arbitrage() -> None:
        user = require_user()
        if user is None:
            return
        page_frame(
            "Cross-market arbitrage",
            "Buy on the cheapest marketplace and resell where buyers pay more.",
            user,
        )
        with SessionLocal() as session:
            opportunities = find_arbitrage(session)
        with ui.row().classes("gap-3"):

            def scan() -> None:
                with SessionLocal() as session:
                    created = scan_arbitrage_alerts(session, user_id=user.id)
                ui.notify(f"{created} new arbitrage alert(s).", type="positive")
                ui.navigate.to("/alerts")

            ui.button(
                "Create alerts from opportunities", icon="notifications", on_click=scan
            ).props("color=primary")
        if not opportunities:
            ui.label(
                "No arbitrage opportunities found. Load the demo market on the Market page, then refresh."
            ).classes("text-slate-500")
            return
        for opp in opportunities:
            with ui.card().classes("w-full max-w-4xl"):
                with ui.row().classes("w-full items-center justify-between gap-4"):
                    with ui.column().classes("gap-1"):
                        ui.label(opp["product"]).classes("text-lg font-semibold")
                        ui.label(
                            f"Buy on {opp['buy_marketplace']} for {money(opp['buy_price'], 2)} "
                            f"({opp['buy_condition']}) -> sell on {opp['sell_marketplace']} "
                            f"around {money(opp['resale_price'], 2)}"
                        ).classes("text-sm text-slate-600")
                        ui.label(
                            f"Fees {money(opp['fees'], 2)} ({percent(opp['fee_pct'])}), "
                            f"shipping {money(opp['shipping'], 2)} · {opp['basis']}"
                        ).classes("text-sm text-slate-500")
                    with ui.column().classes("items-end gap-1"):
                        ui.label(f"Profit {money(opp['net_profit'], 2)}").classes(
                            "text-lg font-bold text-emerald-700"
                        )
                        ui.label(f"ROI {percent(opp['roi'])}").classes("text-sm")
                        ui.label(f"Score {opp['opportunity_score']}/100").classes(
                            "text-xs text-slate-500"
                        )
