import json

from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.database.connection import SessionLocal
from app.services.alerts import scan_arbitrage_alerts
from app.services.analysis_service import preferences_for_user
from app.services.listing_pipeline import analyze_listing_id
from app.services.marketplace.market_service import (
    import_listings,
    import_url_listing,
    list_market_listings,
    market_overview,
    sync_demo_market,
    sync_ebay_market,
)


def register() -> None:
    @ui.page("/market")
    def market() -> None:
        user = require_user()
        if user is None:
            return
        page_frame(
            "Market intelligence",
            "Monitor marketplace listings, seller data, and sell signals in one place.",
            user,
        )
        with SessionLocal() as session:
            overview = market_overview(session)
            listings = list_market_listings(session, limit=100)
            rows = [
                {
                    "id": row.id,
                    "marketplace": row.marketplace,
                    "title": row.title,
                    "price": row.sold_price
                    if row.availability == "sold" and row.sold_price
                    else row.price,
                    "category": row.category,
                    "condition": row.condition,
                    "seller": row.seller_name,
                    "status": row.availability,
                }
                for row in listings
            ]
        with ui.grid(columns=4).classes("w-full max-w-6xl"):
            for label, value in [
                ("Listings tracked", str(overview["total_listings"])),
                ("Active listings", str(overview["active_listings"])),
                ("Sold listings", str(overview["sold_listings"])),
                ("Marketplaces", str(overview["marketplaces"])),
            ]:
                with ui.card().classes("w-full shadow-sm"):
                    ui.label(label).classes("text-sm text-slate-500")
                    ui.label(value).classes("text-2xl font-bold")

        with ui.card().classes("w-full max-w-5xl"):
            ui.label("Sync marketplaces").classes("text-lg font-semibold")
            ui.label(
                "Live connectors need API keys. Demo data is deterministic and safe for testing every workflow."
            ).classes("text-sm text-slate-500")
            with ui.row().classes("items-center gap-3"):

                def load_demo() -> None:
                    with SessionLocal() as session:
                        result = sync_demo_market(session)
                        alerts = scan_arbitrage_alerts(session)
                    ui.notify(
                        f"Demo market loaded: {result['fetched']} listings, "
                        f"{result.get('snapshots', 0)} snapshots, {alerts} alerts.",
                        type="positive",
                    )
                    ui.navigate.to("/market")

                ui.button("Load demo market", icon="download", on_click=load_demo).props(
                    "color=primary"
                )

                def refresh_list() -> None:
                    ui.navigate.to("/market")

                ui.button("Refresh", icon="refresh", on_click=refresh_list).props("outline")
            with ui.row().classes("items-center gap-3 w-full"):
                ebay_query = ui.input(
                    "eBay search (live API needs EBAY_CLIENT_ID and EBAY_CLIENT_SECRET)"
                ).classes("flex-1")

                def sync_ebay() -> None:
                    query = (ebay_query.value or "").strip()
                    if not query:
                        ui.notify("Enter an eBay search query.", type="warning")
                        return
                    try:
                        with SessionLocal() as session:
                            result = sync_ebay_market(session, query)
                            alerts = scan_arbitrage_alerts(session)
                    except Exception as exc:
                        ui.notify(f"eBay sync failed: {exc}", type="negative")
                        return
                    ui.notify(
                        f"eBay sync: {result['fetched']} listings, {alerts} alerts.",
                        type="positive",
                    )
                    ui.navigate.to("/market")

                ui.button("Sync eBay", icon="sync", on_click=sync_ebay).props("outline")

            with ui.row().classes("items-center gap-3 w-full"):
                scrape_url = ui.input(
                    "Add a listing from a URL (reads public page data: JSON-LD, Open Graph, HTML)"
                ).classes("flex-1")

                def add_from_url() -> None:
                    target = (scrape_url.value or "").strip()
                    if not target:
                        ui.notify("Paste a listing URL.", type="warning")
                        return
                    try:
                        with SessionLocal() as session:
                            result = import_url_listing(session, target)
                    except ValueError as exc:
                        ui.notify(f"Could not read that listing: {exc}", type="negative")
                        return
                    ui.notify(
                        f"Added from {result['marketplace']}: {result['title'][:60]} "
                        f"({result['price']:.2f}).",
                        type="positive",
                    )
                    ui.navigate.to("/market")

                ui.button("Add from URL", icon="link", on_click=add_from_url).props("outline")

            import_box = ui.textarea(
                "Import listings as JSON (list of objects with title, price, marketplace, category, condition, seller_name, url, sold_price, status)"
            ).classes("w-full")

            def run_import() -> None:
                try:
                    data = json.loads(import_box.value or "[]")
                    if not isinstance(data, list):
                        raise ValueError("JSON must be a list of listing objects.")
                except (ValueError, json.JSONDecodeError) as exc:
                    ui.notify(f"Import failed: {exc}", type="negative")
                    return
                with SessionLocal() as session:
                    result = import_listings(session, data)
                ui.notify(
                    f"Imported {result['fetched']} listings "
                    f"({result['created']} new, {result['updated']} updated).",
                    type="positive",
                )
                ui.navigate.to("/market")

            ui.button("Import JSON", icon="upload", on_click=run_import).props("outline")

            with ui.row().classes("items-center gap-3"):
                listing_id = ui.number("Listing ID to analyze", min=1, precision=0)
                analyze_next = ui.checkbox("Analyze all active listings without an analysis")

                def analyze_listing() -> None:
                    prefs = preferences_for_user(user)
                    with SessionLocal() as session:
                        if analyze_next.value:
                            from app.services.listing_pipeline import analyze_active_listings

                            results = analyze_active_listings(
                                session, user_id=user.id, prefs=prefs, limit=10
                            )
                            if not results:
                                ui.notify("No new active listings to analyze.", type="warning")
                                return
                            ui.notify(
                                f"Analyzed {len(results)} listings. See Alerts and History.",
                                type="positive",
                            )
                            ui.navigate.to("/history")
                            return
                        if not listing_id.value:
                            ui.notify("Enter a listing ID.", type="warning")
                            return
                        analysis = analyze_listing_id(
                            session,
                            int(listing_id.value),
                            user_id=user.id,
                            prefs=prefs,
                        )
                        if analysis is None:
                            ui.notify("Listing not found.", type="negative")
                            return
                        target_id = analysis.id
                    ui.navigate.to(f"/analysis/{target_id}")

                ui.button("Analyze listing", icon="analytics", on_click=analyze_listing).props(
                    "color=primary"
                )

        if not rows:
            ui.label("No market listings yet. Load the demo market or sync eBay to start.").classes(
                "text-slate-500"
            )
            return
        ui.label("Listings").classes("text-xl font-semibold mt-4")
        ui.table(
            columns=[
                {"name": "id", "label": "ID", "field": "id"},
                {"name": "marketplace", "label": "Marketplace", "field": "marketplace"},
                {"name": "title", "label": "Title", "field": "title"},
                {"name": "price", "label": "Price", "field": "price"},
                {"name": "category", "label": "Category", "field": "category"},
                {"name": "condition", "label": "Condition", "field": "condition"},
                {"name": "seller", "label": "Seller", "field": "seller"},
                {"name": "status", "label": "Status", "field": "status"},
            ],
            rows=rows,
            row_key="id",
            pagination=25,
        ).classes("w-full max-w-6xl")
