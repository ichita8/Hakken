from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.database.connection import SessionLocal
from app.models import User
from app.services.auth_service import update_preferences
from app.services.financial_engine import CATEGORIES, MARKETPLACES


def register() -> None:
    @ui.page("/settings")
    def settings_page() -> None:
        user = require_user()
        if user is None:
            return
        page_frame(
            "Settings",
            "Personalize your buying strategy. Hakken uses these preferences for default ROI, negotiation limits, and personalization.",
            user,
        )
        with ui.card().classes("w-full max-w-2xl"):
            display_name = ui.input("Display name", value=user.display_name or "").classes("w-full")
            with ui.row().classes("w-full gap-4"):
                budget = ui.number(
                    "Buying budget (USD)",
                    min=0,
                    precision=2,
                    value=user.buying_budget,
                ).classes("flex-1")
                target_roi = ui.number(
                    "Target ROI (%)",
                    min=0,
                    max=500,
                    value=user.target_roi_min,
                ).classes("flex-1")
            with ui.row().classes("w-full gap-4"):
                risk = ui.select(
                    ["conservative", "moderate", "aggressive"],
                    value=user.risk_tolerance or "moderate",
                    label="Risk tolerance",
                ).classes("flex-1")
                liquidity = ui.select(
                    ["fast", "medium", "slow"],
                    value=user.desired_liquidity or "medium",
                    label="Desired liquidity",
                ).classes("flex-1")
            with ui.row().classes("w-full gap-4"):
                experience = ui.select(
                    ["beginner", "intermediate", "expert"],
                    value=user.experience_level or "intermediate",
                    label="Experience",
                ).classes("flex-1")
                size = ui.input(
                    "Preferred item size", value=user.preferred_item_size or ""
                ).classes("flex-1")
            categories = ui.select(
                CATEGORIES,
                multiple=True,
                value=list(user.preferred_categories or []),
                label="Preferred categories",
            ).classes("w-full")
            marketplaces = ui.select(
                MARKETPLACES,
                multiple=True,
                value=list(user.preferred_marketplaces or []),
                label="Preferred marketplaces",
            ).classes("w-full")
            geography = ui.input(
                "Geography (city, region, or country)",
                value=user.geography or "",
            ).classes("w-full")
            storage = ui.input("Available storage", value=user.available_storage or "").classes(
                "w-full"
            )

            def save() -> None:
                with SessionLocal() as session:
                    db_user = session.get(User, user.id)
                    if db_user is None:
                        return
                    update_preferences(
                        session,
                        db_user,
                        display_name=(display_name.value or "").strip(),
                        buying_budget=float(budget.value) if budget.value else None,
                        target_roi_min=(float(target_roi.value) if target_roi.value else None),
                        risk_tolerance=risk.value,
                        desired_liquidity=liquidity.value,
                        experience_level=experience.value,
                        preferred_item_size=size.value or "",
                        preferred_categories=list(categories.value or []),
                        preferred_marketplaces=list(marketplaces.value or []),
                        geography=geography.value or "",
                        available_storage=storage.value or "",
                    )
                ui.notify("Preferences saved.", type="positive")

            ui.button("Save preferences", icon="save", on_click=save).props("color=primary")
