from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.database.connection import SessionLocal
from app.services.alerts import (
    list_alerts,
    mark_alert_read,
    mark_all_read,
    scan_arbitrage_alerts,
    unread_count,
)


def register() -> None:
    @ui.page("/alerts")
    def alerts() -> None:
        user = require_user()
        if user is None:
            return
        page_frame(
            "Real-time alerts",
            "High-value opportunities and arbitrage signals that match your account.",
            user,
        )
        with SessionLocal() as session:
            rows = list_alerts(session, user.id)
            unread = unread_count(session, user.id)
        ui.label(f"Unread alerts: {unread}").classes("font-semibold")
        with ui.row().classes("gap-3"):

            def scan() -> None:
                with SessionLocal() as session:
                    created = scan_arbitrage_alerts(session, user_id=user.id)
                ui.notify(f"{created} new alert(s).", type="positive")
                ui.navigate.to("/alerts")

            ui.button("Scan market now", icon="radar", on_click=scan).props("color=primary")

            def read_all() -> None:
                with SessionLocal() as session:
                    mark_all_read(session, user.id)
                ui.navigate.to("/alerts")

            ui.button("Mark all read", on_click=read_all).props("outline")
        if not rows:
            ui.label("No alerts yet. Run analyses or scan the market for opportunities.").classes(
                "text-slate-500"
            )
            return
        for alert in rows:
            with ui.card().classes("w-full max-w-4xl"):
                with ui.row().classes("w-full items-center justify-between gap-4"):
                    with ui.column().classes("gap-1"):
                        label = alert.title if alert.is_read else f"● {alert.title}"
                        ui.label(label).classes("text-base font-semibold")
                        ui.label(alert.message).classes("text-sm text-slate-600")
                        ui.label(
                            f"{alert.category} · {alert.severity} · score "
                            f"{alert.opportunity_score or 0:.0f}/100"
                        ).classes("text-xs text-slate-500")
                    with ui.row().classes("gap-2"):
                        if alert.analysis_id:
                            ui.link("Open report", f"/analysis/{alert.analysis_id}").classes(
                                "text-sm self-center"
                            )

                        def mark_read(alert_id: int = alert.id) -> None:
                            with SessionLocal() as session:
                                mark_alert_read(session, alert_id, user.id)
                            ui.navigate.to("/alerts")

                        if not alert.is_read:
                            ui.button("Mark read", on_click=mark_read).props("flat")
