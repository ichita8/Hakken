from nicegui import ui

from app.components.auth_guard import current_user, sign_out_user

NAV_ITEMS = [
    ("Dashboard", "/dashboard", "dashboard"),
    ("Analyze", "/analyze", "search"),
    ("Market", "/market", "storefront"),
    ("Arbitrage", "/arbitrage", "swap_horiz"),
    ("Trends", "/trends", "trending_up"),
    ("Alerts", "/alerts", "notifications"),
    ("Portfolio", "/portfolio", "inventory_2"),
    ("Capital", "/capital", "account_balance_wallet"),
    ("Sellers", "/sellers", "badge"),
    ("Learning", "/learning", "model_training"),
    ("Settings", "/settings", "settings"),
]


def page_frame(title: str, subtitle: str = "", user=None) -> None:
    if user is None:
        user = current_user()
    with ui.header().classes("items-center justify-between bg-[#101820] text-white px-6 py-3"):
        with ui.row().classes("items-center gap-3"):
            ui.label("HAKKEN").classes("text-xl font-black tracking-[0.22em]")
            ui.label("RESALE INTELLIGENCE").classes("text-[10px] tracking-[0.2em] text-slate-400")
        with ui.row().classes("items-center gap-3"):
            if user is not None:
                ui.label(user.display_name or user.email).classes("text-xs text-slate-300")
            else:
                ui.button("Sign in", on_click=lambda: ui.navigate.to("/login")).props(
                    "flat color=white"
                )
    with ui.left_drawer(value=True).classes("bg-[#17232d] text-white p-3"):
        ui.label("WORKSPACE").classes("text-xs tracking-widest text-slate-400 mb-3")
        for label, route, icon in NAV_ITEMS:
            ui.button(
                label,
                icon=icon,
                on_click=lambda r=route: ui.navigate.to(r),
            ).props("flat align=left").classes("w-full text-left text-white")
        ui.separator().classes("my-4 opacity-30")
        if user is not None:

            def logout() -> None:
                sign_out_user()
                ui.navigate.to("/")

            ui.button("Sign out", icon="logout", on_click=logout).props("flat align=left").classes(
                "w-full text-white"
            )
        else:
            ui.button("Sign in", icon="login", on_click=lambda: ui.navigate.to("/login")).props(
                "flat align=left"
            ).classes("w-full text-white")
    with ui.column().classes("w-full max-w-7xl mx-auto p-6 md:p-10 gap-4"):
        ui.label(title).classes("text-3xl font-bold text-slate-900")
        if subtitle:
            ui.label(subtitle).classes("text-slate-500")
