from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.database.connection import SessionLocal
from app.services.alerts import notify_for_analysis
from app.services.analysis_engine import ListingInput, run_analysis
from app.services.financial_engine import CATEGORIES, CONDITIONS, MARKETPLACES


def register() -> None:
    @ui.page("/analyze")
    def analyze() -> None:
        user = require_user()
        if user is None:
            return
        page_frame(
            "Analyze a listing",
            "Enter what you know. Hakken values the item, scores the opportunity, and tells you what to do.",
            user,
        )
        preferred_categories = list(user.preferred_categories or [])
        preferred_marketplaces = list(user.preferred_marketplaces or [])
        with ui.card().classes("w-full max-w-3xl"):
            title = ui.input("Product title *").classes("w-full")
            with ui.row().classes("w-full gap-4"):
                asking = ui.number("Asking price (USD) *", min=0, precision=2).classes("flex-1")
                resale = ui.number(
                    "Expected resale value (USD, optional)", min=0, precision=2
                ).classes("flex-1")
            with ui.row().classes("w-full gap-4"):
                marketplace = ui.select(
                    MARKETPLACES,
                    value=preferred_marketplaces[0] if preferred_marketplaces else "eBay",
                    label="Marketplace",
                ).classes("flex-1")
                category = ui.select(
                    CATEGORIES,
                    value=preferred_categories[0] if preferred_categories else "Other",
                    label="Category",
                ).classes("flex-1")
            with ui.row().classes("w-full gap-4"):
                condition = ui.select(
                    CONDITIONS, value="Unknown", label="Seller-claimed condition"
                ).classes("flex-1")
                seller = ui.input("Seller name (optional)").classes("flex-1")
            url = ui.input("Listing URL").classes("w-full")
            image_urls = ui.textarea("Image URLs (optional, one per line, up to 4)").classes(
                "w-full"
            )
            description = ui.textarea("Description").classes("w-full")
            ui.label(
                "Hakken uses stored sold comps when available. Without comps or a resale value, it uses a low-confidence fallback and does not recommend a purchase."
            ).classes("text-sm text-slate-500")

            def submit() -> None:
                if not (title.value or "").strip():
                    ui.notify("Enter a product title.", type="warning")
                    return
                if not asking.value or asking.value <= 0:
                    ui.notify("Enter an asking price above zero.", type="warning")
                    return
                images = [
                    line.strip() for line in (image_urls.value or "").splitlines() if line.strip()
                ][:4]
                listing = ListingInput(
                    title=title.value.strip(),
                    asking_price=float(asking.value),
                    marketplace=marketplace.value,
                    category=category.value,
                    condition=condition.value,
                    description=description.value or "",
                    listing_url=url.value or "",
                    image_urls=images,
                    expected_resale_value=(
                        float(resale.value) if resale.value and resale.value > 0 else None
                    ),
                    user_id=user.id,
                    risk_tolerance=user.risk_tolerance or "moderate",
                    target_roi_min=user.target_roi_min,
                    seller_name=(seller.value or "").strip(),
                )
                with SessionLocal() as session:
                    analysis = run_analysis(session, listing)
                    notify_for_analysis(session, analysis)
                    analysis_id = analysis.id
                ui.navigate.to(f"/analysis/{analysis_id}")

            ui.button("Run analysis", icon="analytics", on_click=submit).props("color=primary")
