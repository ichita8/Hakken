from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.components.formatting import money
from app.database.connection import SessionLocal
from app.services.learning import accuracy_report


def _show(value, suffix: str = "") -> str:
    if value is None:
        return "No data yet"
    return f"{value}{suffix}"


def register() -> None:
    @ui.page("/learning")
    def learning() -> None:
        user = require_user()
        if user is None:
            return
        page_frame(
            "Continuous learning",
            "Every completed sale records a real outcome. Hakken measures prediction accuracy over time.",
            user,
        )
        with SessionLocal() as session:
            report = accuracy_report(session, user.id)
            outcomes = [
                (
                    o.product_title,
                    o.predicted_value,
                    o.actual_sale_price,
                    o.predicted_net_profit,
                    o.actual_net_profit,
                    o.predicted_days_low,
                    o.predicted_days_high,
                    o.actual_days_to_sell,
                    o.predicted_decision,
                )
                for o in report["outcomes"]
            ]
        ui.label(f"Recorded outcomes: {report['sample_count']}").classes("text-lg font-semibold")
        with ui.grid(columns=3).classes("w-full max-w-6xl"):
            for label, value in [
                (
                    "Valuation error (MAPE)",
                    _show(report["valuation_accuracy"]["mean_abs_pct_error"], "%"),
                ),
                (
                    "Valuation within 15%",
                    _show(report["valuation_accuracy"]["within_15_pct_rate"], "%"),
                ),
                (
                    "Profit error (MAE)",
                    money(report["profit_accuracy"]["mean_abs_error"], 2)
                    if report["profit_accuracy"]["mean_abs_error"] is not None
                    else "No data yet",
                ),
                (
                    "Sale time inside predicted range",
                    _show(report["sale_time_accuracy"]["within_predicted_range_rate"], "%"),
                ),
                (
                    "Condition score error",
                    _show(report["condition_accuracy"]["mean_abs_error_out_of_10"], "/10"),
                ),
                (
                    "Negotiation acceptance",
                    _show(report["negotiation_accuracy"]["acceptance_rate"], "%"),
                ),
                ("Realized win rate", _show(report["realized_win_rate"], "%")),
            ]:
                with ui.card().classes("w-full shadow-sm"):
                    ui.label(label).classes("text-sm text-slate-500")
                    ui.label(str(value)).classes("text-xl font-bold")
        ui.label(
            "Record outcomes by marking a portfolio item as sold. Link the analysis to compare predictions with real results."
        ).classes("text-sm text-slate-500")
        if not outcomes:
            return
        ui.label("Outcome history").classes("text-xl font-semibold mt-4")
        ui.table(
            columns=[
                {"name": "title", "label": "Product", "field": "title"},
                {"name": "predicted_value", "label": "Predicted value", "field": "predicted_value"},
                {"name": "actual_sale", "label": "Actual sale", "field": "actual_sale"},
                {
                    "name": "predicted_profit",
                    "label": "Predicted profit",
                    "field": "predicted_profit",
                },
                {"name": "actual_profit", "label": "Actual profit", "field": "actual_profit"},
                {"name": "days", "label": "Days (actual vs range)", "field": "days"},
                {"name": "decision", "label": "Decision", "field": "decision"},
            ],
            rows=[
                {
                    "title": title,
                    "predicted_value": money(predicted_value, 2),
                    "actual_sale": money(actual_sale, 2),
                    "predicted_profit": money(predicted_profit, 2),
                    "actual_profit": money(actual_profit, 2),
                    "days": (
                        f"{actual_days} (predicted {low}-{high})"
                        if actual_days is not None
                        else "—"
                    ),
                    "decision": decision,
                }
                for (
                    title,
                    predicted_value,
                    actual_sale,
                    predicted_profit,
                    actual_profit,
                    low,
                    high,
                    actual_days,
                    decision,
                ) in outcomes
            ],
            row_key="title",
        ).classes("w-full max-w-6xl")
