from nicegui import ui

from app.components.auth_guard import current_user


def register() -> None:
    @ui.page("/")
    def landing() -> None:
        user = current_user()
        with ui.column().classes(
            "w-full min-h-screen items-center justify-center bg-[#101820] text-white p-8"
        ):
            ui.label("HAKKEN").classes("text-5xl md:text-7xl font-black tracking-[0.25em]")
            ui.label("RESALE INTELLIGENCE").classes("text-sm tracking-[0.45em] text-cyan-300 mt-2")
            ui.label(
                "Discover the value others miss. Should you buy this, and what is the most profitable way to turn it into cash?"
            ).classes("text-center text-slate-300 mt-8 max-w-xl")
            with ui.row().classes("mt-8 gap-3"):
                if user is not None:
                    ui.button(
                        "Open dashboard", on_click=lambda: ui.navigate.to("/dashboard")
                    ).props("color=primary")
                else:
                    ui.button("Create account", on_click=lambda: ui.navigate.to("/register")).props(
                        "color=primary"
                    )
                    ui.button("Sign in", on_click=lambda: ui.navigate.to("/login")).props(
                        "outline color=white"
                    )
            ui.label(
                "Python edition · market intelligence, valuation, risk, forecasts, alerts, and portfolio tools."
            ).classes("text-xs text-slate-500 mt-12")
