from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.database.connection import SessionLocal
from app.services.alerts import notify_for_analysis
from app.services.analysis_engine import ListingInput, run_analysis
from app.services.financial_engine import CATEGORIES, CONDITIONS, MARKETPLACES
from app.services.marketplace.scraper import scrape_listing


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
            ui.label("Start from a listing link (optional)").classes("text-sm font-semibold")
            ui.label(
                "Paste a public eBay, Mercari, Poshmark, Reverb, Etsy, or other listing URL. Hakken reads the page's public data and fills the form."
            ).classes("text-xs text-slate-500")
            with ui.row().classes("w-full items-end gap-2"):
                url = ui.input("Listing URL").classes("flex-1")
                fetch_button = ui.button("Fetch details", icon="download").props("outline")

            ui.separator().classes("my-2")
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
            image_urls = ui.textarea("Image URLs (optional, one per line, up to 4)").classes(
                "w-full"
            )
            description = ui.textarea("Description").classes("w-full")

            def fetch_from_url() -> None:
                target = (url.value or "").strip()
                if not target:
                    ui.notify("Paste a listing URL first.", type="warning")
                    return
                try:
                    record = scrape_listing(target)
                except ValueError as exc:
                    ui.notify(str(exc), type="negative")
                    return
                title.value = record.title
                asking.value = record.price
                url.value = record.url or target
                description.value = record.description or ""
                seller.value = record.seller_name or ""
                image_urls.value = "\n".join(record.image_urls or [])
                marketplace.value = (
                    record.marketplace if record.marketplace in MARKETPLACES else "Other"
                )
                category.value = record.category if record.category in CATEGORIES else "Other"
                condition.value = record.condition if record.condition in CONDITIONS else "Unknown"
                ui.notify(f"Filled from {record.marketplace}: {record.title[:60]}", type="positive")

            fetch_button.on_click(fetch_from_url)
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
