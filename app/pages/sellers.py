from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.database.connection import SessionLocal
from app.services.seller_dna import build_seller_dna, list_sellers


def register() -> None:
    @ui.page("/sellers")
    def sellers() -> None:
        user = require_user()
        if user is None:
            return
        page_frame(
            "Seller DNA",
            "Observed seller behavior: pricing, negotiation, listing quality, and risk signals.",
            user,
        )
        with SessionLocal() as session:
            records = list_sellers(session)
            rows = [
                (
                    build_seller_dna(session, seller.marketplace, seller.name),
                    seller,
                )
                for seller in records
            ]
            for dna, seller in rows:
                session.expunge(seller)
        if not rows:
            ui.label(
                "No sellers recorded yet. Load the demo market or sync a marketplace."
            ).classes("text-slate-500")
            return
        for dna, seller in rows:
            with ui.card().classes("w-full max-w-4xl"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label(f"{dna['name']} · {dna['marketplace']}").classes(
                        "text-lg font-semibold"
                    )
                    ui.label(f"{dna.get('listings_observed', 0)} listings observed").classes(
                        "text-sm text-slate-500"
                    )
                ui.label(dna.get("summary", "")).classes("text-sm text-slate-600")
                ui.label(
                    f"Transactions {dna.get('transactions', 0)} · "
                    f"Acceptance {dna.get('acceptance_rate') if dna.get('acceptance_rate') is not None else '—'}% · "
                    f"Avg discount {dna.get('avg_negotiated_discount') if dna.get('avg_negotiated_discount') is not None else '—'}% · "
                    f"Response {dna.get('response_minutes') if dna.get('response_minutes') is not None else '—'} min · "
                    f"Listing accuracy {dna.get('listing_accuracy') if dna.get('listing_accuracy') is not None else '—'}% · "
                    f"Shipping {dna.get('shipping_reliability') if dna.get('shipping_reliability') is not None else '—'}% · "
                    f"Returns {dna.get('return_rate') if dna.get('return_rate') is not None else '—'}%"
                ).classes("text-sm text-slate-500")
                for flag in dna.get("fraud_indicators", []):
                    ui.label(f"• {flag}").classes("text-sm text-rose-700")
