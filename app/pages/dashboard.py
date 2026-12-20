from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.components.formatting import decision_classes, money, percent
from app.database.connection import SessionLocal
from app.services.alerts import unread_count
from app.services.analysis_service import list_analyses
from app.services.financial_engine import DECISIONS
from app.services.portfolio_service import analysis_summary, portfolio_summary
from app.services.trends import category_trends


def _metric(label: str, value: str) -> None:
    with ui.card().classes("w-full shadow-sm"):
        ui.label(label).classes("text-sm text-slate-500")
        ui.label(value).classes("text-2xl font-bold")


def register() -> None:
    @ui.page("/dashboard")
    def dashboard() -> None:
        user = require_user()
        if user is None:
            return
        page_frame("Dashboard", "Your resale intelligence terminal.", user)
        with SessionLocal() as session:
            portfolio = portfolio_summary(session, user.id)
            analyses = analysis_summary(session, user.id)
            alerts = unread_count(session, user.id)
            trends = category_trends(session)[:3]
            recent = list_analyses(session, user.id, limit=5)
            all_rows = list_analyses(session, user.id, limit=200)
            top = sorted(all_rows, key=lambda row: row.opportunity_score or 0, reverse=True)[:5]
            recent_rows = [
                (r.id, r.title, r.asking_price, r.opportunity_score or 0, r.decision)
                for r in recent
            ]
            top_rows = [
                (r.id, r.title, r.asking_price, r.opportunity_score or 0, r.decision) for r in top
            ]
        with ui.grid(columns=4).classes("w-full max-w-6xl"):
            _metric("Total analyses", str(analyses["total_analyses"]))
            _metric("BUY opportunities", str(analyses["buy_count"]))
            _metric("Avg opportunity score", f"{analyses['average_score']}/100")
            _metric("Potential profit", money(analyses["potential_profit"]))
        with ui.grid(columns=4).classes("w-full max-w-6xl"):
            _metric("Realized profit", money(portfolio["realized_profit"], 2))
            _metric("Capital in active inventory", money(portfolio["active_invested"], 2))
            _metric("Active inventory", str(portfolio["active_inventory"]))
            _metric("Unread alerts", str(alerts))
        with ui.grid(columns=4).classes("w-full max-w-6xl"):
            _metric("Average ROI (sold)", percent(portfolio["avg_roi"]))
            _metric("Win rate (sold)", percent(portfolio["win_rate"]))
            _metric("Average holding period", f"{portfolio['avg_holding_days']:.1f} days")
            _metric("Best category", portfolio["best_category"] or "—")

        with ui.row().classes("w-full max-w-6xl gap-4 items-start"):
            with ui.card().classes("flex-1 min-w-[300px]"):
                ui.label("Recent analyses").classes("text-lg font-semibold")
                if not recent_rows:
                    ui.label("No analyses yet.").classes("text-sm text-slate-500")
                for rid, title, price, score, decision in recent_rows:
                    ui.link(f"{score:.0f} · {title} · {money(price)}", f"/analysis/{rid}").classes(
                        "block text-sm"
                    )
            with ui.card().classes("flex-1 min-w-[300px]"):
                ui.label("Top opportunities").classes("text-lg font-semibold")
                if not top_rows:
                    ui.label("Run an analysis to see ranked opportunities.").classes(
                        "text-sm text-slate-500"
                    )
                for rid, title, price, score, decision in top_rows:
                    with ui.row().classes("items-center gap-2"):
                        ui.label(f"{score:.0f}").classes("font-mono font-bold")
                        ui.link(f"{title} · {money(price)}", f"/analysis/{rid}").classes("text-sm")
                        ui.label(decision).classes(
                            "text-xs font-bold px-2 py-0.5 rounded-full "
                            + decision_classes(decision)
                        )
            with ui.card().classes("flex-1 min-w-[300px]"):
                ui.label("Market trends").classes("text-lg font-semibold")
                if not trends:
                    ui.label("Load the demo market to see trends.").classes(
                        "text-sm text-slate-500"
                    )
                for trend in trends:
                    ui.label(
                        f"{trend['category']}: {trend['price_change_pct']:+.1f}% "
                        f"({trend['direction']})"
                    ).classes("text-sm")
                ui.link("Open trends", "/trends").classes("text-sm")


def _decision_breakdown(analyses: dict) -> None:
    for decision in DECISIONS:
        ui.label(f"{decision}: {analyses['decision_counts'].get(decision, 0)}").classes(
            "text-slate-700"
        )
