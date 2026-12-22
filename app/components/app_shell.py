from nicegui import ui

from app.components.auth_guard import current_user
from app.database.connection import SessionLocal
from app.services.alerts import unread_count

# Grouped navigation: (section title, [(label, route, icon), ...]).
NAV_SECTIONS = [
    (
        "OVERVIEW",
        [
            ("Dashboard", "/dashboard", "dashboard"),
            ("Analyze", "/analyze", "search"),
            ("History", "/history", "history"),
        ],
    ),
    (
        "MARKET",
        [
            ("Market", "/market", "storefront"),
            ("Arbitrage", "/arbitrage", "swap_horiz"),
            ("Trends", "/trends", "trending_up"),
            ("Sellers", "/sellers", "badge"),
        ],
    ),
    (
        "BUSINESS",
        [
            ("Portfolio", "/portfolio", "inventory_2"),
            ("Capital", "/capital", "account_balance_wallet"),
            ("Alerts", "/alerts", "notifications"),
            ("Learning", "/learning", "model_training"),
        ],
    ),
    ("ACCOUNT", [("Settings", "/settings", "settings")]),
]

# Backwards-compatible flat list.
NAV_ITEMS = [item for _, items in NAV_SECTIONS for item in items]


def _active_route() -> str:
    try:
        return ui.context.client.request.url.path or ""
    except Exception:
        return ""


def page_frame(title: str, subtitle: str = "", user=None) -> None:
    if user is None:
        user = current_user()
    path = _active_route()
    alerts = 0
    if user is not None:
        try:
            with SessionLocal() as session:
                alerts = unread_count(session, user.id)
        except Exception:
            alerts = 0

    with ui.header().classes("items-center justify-between bg-[#101820] text-white px-4 py-3"):
        with ui.row().classes("items-center gap-3"):
            ui.link("HAKKEN", "/dashboard" if user is not None else "/").classes(
                "text-xl font-black tracking-[0.22em] text-white no-underline"
            )
            ui.label("RESALE INTELLIGENCE").classes(
                "hidden sm:block text-[10px] tracking-[0.2em] text-slate-400"
            )
        with ui.row().classes("items-center gap-2"):
            if user is not None:
                ui.button(
                    "Analyze", icon="search", on_click=lambda: ui.navigate.to("/analyze")
                ).props("unelevated color=primary size=sm")
                ui.label(user.display_name or user.email).classes(
                    "hidden md:block text-xs text-slate-300"
                )
            else:
                ui.button("Sign in", on_click=lambda: ui.navigate.to("/login")).props(
                    "flat color=white"
                )
    with ui.left_drawer(value=True, bordered=True).classes("bg-[#17232d] text-white p-3"):
        for section, items in NAV_SECTIONS:
            ui.label(section).classes(
                "text-[10px] font-semibold tracking-[0.18em] text-slate-400 mt-3 mb-1 px-2"
            )
            for label, route, icon in items:
                active = path == route or (route == "/history" and path.startswith("/analysis/"))
                if label == "Alerts" and alerts:
                    label = f"Alerts ({alerts})"
                button = ui.button(
                    label,
                    icon=icon,
                    on_click=lambda r=route: ui.navigate.to(r),
                ).props("flat align=left no-caps dense")
                classes = "w-full justify-start rounded-md text-sm "
                if active:
                    classes += "bg-cyan-500/20 text-cyan-200 font-semibold"
                else:
                    classes += "text-slate-200"
                button.classes(classes)
        ui.separator().classes("my-4 opacity-30")
        if user is not None:

            def logout() -> None:
                ui.navigate.to("/auth/logout")

            ui.button("Sign out", icon="logout", on_click=logout).props(
                "flat align=left no-caps dense"
            ).classes("w-full justify-start text-slate-300 text-sm")
        else:
            ui.button("Sign in", icon="login", on_click=lambda: ui.navigate.to("/login")).props(
                "flat align=left no-caps dense"
            ).classes("w-full justify-start text-slate-200 text-sm")
    with ui.column().classes("w-full max-w-7xl mx-auto p-6 md:p-10 gap-4"):
        ui.label(title).classes("text-3xl font-bold text-slate-900")
        if subtitle:
            ui.label(subtitle).classes("text-slate-500")
