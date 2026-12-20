from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.components.formatting import money, percent
from app.database.connection import SessionLocal
from app.services.analysis_service import opportunity_rows
from app.services.financial_engine import allocate_capital


def register() -> None:
    @ui.page("/capital")
    def capital() -> None:
        user = require_user()
        if user is None:
            return
        page_frame(
            "Capital allocation",
            "Tell Hakken your budget. It ranks the best opportunities that fit your capital.",
            user,
        )
        with SessionLocal() as session:
            opportunities = opportunity_rows(session, user.id)
        with ui.card().classes("w-full max-w-4xl"):
            budget = ui.number(
                "Available budget (USD)",
                min=0,
                precision=2,
                value=user.buying_budget or 1000,
            ).classes("w-full")
            ui.label(f"{len(opportunities)} BUY or NEGOTIATE analyses available.").classes(
                "text-sm text-slate-500"
            )
            result_box = ui.column().classes("w-full gap-2")

            def run() -> None:
                result_box.clear()
                plan = allocate_capital(float(budget.value or 0), opportunities)
                with result_box:
                    ui.label(
                        f"Allocated {money(plan['allocated'], 2)} of {money(plan['budget'], 2)} · "
                        f"remaining {money(plan['remaining'], 2)} · expected profit "
                        f"{money(plan['expected_profit'], 2)}"
                    ).classes("font-semibold")
                    if not plan["selected"]:
                        ui.label(
                            "No opportunities fit this budget. Raise the budget or analyze more listings."
                        ).classes("text-sm text-slate-500")
                    for item in plan["selected"]:
                        ui.label(
                            f"{item['title']} · {item['decision']} · score "
                            f"{item['opportunity_score']:.0f} · buy {money(item['asking_price'], 2)} "
                            f"· expected profit {money(item['expected_profit'], 2)}"
                        ).classes("text-sm text-slate-600")

            ui.button("Allocate capital", icon="account_balance_wallet", on_click=run).props(
                "color=primary"
            )
        if opportunities:
            ui.label("Current opportunities").classes("text-xl font-semibold mt-4")
            for opp in opportunities:
                ui.label(
                    f"{opp['title']} · {opp['decision']} · asking {money(opp['asking_price'], 2)} · "
                    f"profit {money(opp['net_profit'], 2)} · ROI {percent(opp['roi'])} · "
                    f"score {opp['opportunity_score']:.0f}"
                ).classes("text-sm text-slate-700")
