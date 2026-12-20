from nicegui import ui

from app.components.app_shell import page_frame
from app.components.auth_guard import require_user
from app.components.formatting import decision_classes, money, percent
from app.database.connection import SessionLocal
from app.models import Analysis
from app.services.analysis_service import delete_analysis, list_analyses
from app.services.exit_plan import build_exit_plan
from app.services.portfolio_service import add_portfolio_item


def _section(title: str) -> None:
    ui.label(title).classes("text-xl font-semibold text-slate-900 mt-6")


def _field(label: str, value: str) -> None:
    with ui.column().classes("gap-0"):
        ui.label(label).classes("text-xs tracking-wide text-slate-500")
        ui.label(value).classes("text-base font-semibold")


def register() -> None:
    @ui.page("/history")
    def history() -> None:
        user = require_user()
        if user is None:
            return
        page_frame("Analysis history", "Every saved analysis, newest first.", user)
        with SessionLocal() as session:
            rows = list_analyses(session, user.id)
            if not rows:
                ui.label("No analyses yet. Run your first analysis from the Analyze page.").classes(
                    "text-slate-500"
                )
                ui.button("Analyze a listing", on_click=lambda: ui.navigate.to("/analyze")).props(
                    "color=primary"
                )
                return
            for row in rows:
                with ui.card().classes("w-full max-w-4xl"):
                    with ui.row().classes("w-full items-center justify-between gap-4"):
                        with ui.column().classes("gap-1"):
                            ui.link(row.title, f"/analysis/{row.id}").classes(
                                "text-lg font-semibold text-slate-900"
                            )
                            ui.label(
                                f"{row.marketplace} · {row.category} · asking {money(row.asking_price)} · {row.decision}"
                            ).classes("text-sm text-slate-500")
                        with ui.row().classes("items-center gap-4"):
                            ui.label(f"Score {row.opportunity_score:.0f}").classes(
                                "text-sm font-semibold"
                            )
                            ui.label(row.decision).classes(
                                "text-xs font-bold px-3 py-1 rounded-full "
                                + decision_classes(row.decision)
                            )

    @ui.page("/analysis/{analysis_id}")
    def report(analysis_id: str) -> None:
        user = require_user()
        if user is None:
            return
        try:
            record_id = int(analysis_id)
        except ValueError:
            page_frame("Analysis report", "Invalid analysis reference.", user)
            return
        with SessionLocal() as session:
            row = session.get(Analysis, record_id)
            if row is None or (row.user_id is not None and row.user_id != user.id):
                page_frame(
                    "Analysis report",
                    f"No analysis found with reference {analysis_id}.",
                    user,
                )
                return
            layers = row.layers or {}
            ident = layers.get("identification", {})
            condition = layers.get("condition", {})
            auth = layers.get("authenticity", {})
            mv = layers.get("market_valuation", {})
            risk = layers.get("risk", {})
            opportunity = layers.get("opportunity", {})
            negotiation = layers.get("negotiation", {})
            fin = layers.get("financials", {})
            forecast = layers.get("forecast", {})
            seller_dna = layers.get("seller_dna", {})
            comps = mv.get("comps", [])
            exit_plan = build_exit_plan(
                title=row.title,
                category=row.category,
                condition=row.condition,
                acquisition_price=row.asking_price,
                layers=layers,
                preferred_marketplaces=list(user.preferred_marketplaces or []),
            )

            page_frame(
                row.title,
                f"{row.marketplace} · {row.category} · asking {money(row.asking_price)}",
                user,
            )
            if row.is_fallback:
                ui.label(
                    "Fallback analysis: no AI provider was used. Valuation confidence is limited."
                ).classes(
                    "w-full max-w-5xl text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded px-4 py-2"
                )
            with ui.row().classes("w-full max-w-5xl items-center gap-6"):
                with ui.card().classes("items-center px-8"):
                    ui.label("DECISION").classes("text-xs tracking-widest text-slate-500")
                    ui.label(row.decision).classes(
                        "text-2xl font-black px-4 py-1 rounded-full "
                        + decision_classes(row.decision)
                    )
                with ui.card().classes("items-center px-8"):
                    ui.label("OPPORTUNITY SCORE").classes("text-xs tracking-widest text-slate-500")
                    ui.label(f"{row.opportunity_score:.0f}/100").classes(
                        "text-3xl font-black text-slate-900"
                    )
                    ui.label(str(opportunity.get("label", ""))).classes("text-sm text-slate-500")
                with ui.card().classes("items-center px-8"):
                    ui.label("NET PROFIT").classes("text-xs tracking-widest text-slate-500")
                    ui.label(money(row.net_profit)).classes("text-3xl font-black text-slate-900")
                    ui.label(f"ROI {percent(row.roi)}").classes("text-sm text-slate-500")
            if row.score_explanation:
                ui.label(row.score_explanation).classes("text-slate-600 max-w-5xl")

            with ui.column().classes("w-full max-w-5xl gap-2"):
                _section("1. What exactly is this?")
                ui.label(
                    f"{ident.get('brand', 'Unknown')} · {ident.get('model', 'Unknown')}"
                ).classes("font-semibold")
                ui.label(f"Identification confidence: {ident.get('confidence', 0)}/100").classes(
                    "text-sm text-slate-500"
                )
                if ident.get("evidence"):
                    ui.label(str(ident["evidence"])).classes("text-sm text-slate-500")

                _section("2. What is it actually worth?")
                with ui.row().classes("gap-8 flex-wrap"):
                    _field("Fair market value", money(mv.get("fair_market_value")))
                    _field(
                        "Expected resale range",
                        f"{money(mv.get('resale_low'))} – {money(mv.get('resale_high'))}",
                    )
                    _field("Fast-sale price", money(mv.get("fast_sale_price")))
                    _field("Maximum buy price", money(row.max_acquisition_price))
                ui.label(f"Valuation confidence: {mv.get('confidence', 0)}/100").classes(
                    "text-sm text-slate-500"
                )
                if mv.get("basis"):
                    ui.label(str(mv["basis"])).classes("text-sm text-slate-500")
                with ui.row().classes("gap-8 mt-2 flex-wrap"):
                    ui.label(f"Sale price: {money(fin.get('sale_price'))}")
                    ui.label(f"Marketplace fees: {money(fin.get('fees'))}")
                    ui.label(f"Shipping: {money(fin.get('shipping'))}")
                    ui.label(f"Other costs: {money(fin.get('other'))}")
                    ui.label(f"Gross profit: {money(fin.get('gross_profit'))}")
                if comps:
                    ui.label("Comparable listings and sales").classes("font-semibold mt-3")
                    for comp in comps:
                        ui.label(
                            f"{comp.get('type', 'asking').upper()} · {comp.get('source')} · "
                            f"{comp.get('title')} · {money(comp.get('price'))} · "
                            f"{comp.get('condition')} · {comp.get('date')}"
                        ).classes("text-sm text-slate-600")

                _section("3. What could go wrong?")
                ui.label(
                    f"Risk: {risk.get('score', 0)}/100 ({risk.get('level', 'Unknown')}) · "
                    f"Authenticity: {auth.get('verdict', 'Unverified')} "
                    f"({auth.get('confidence', 0)}/100)"
                ).classes("font-semibold")
                for concern in risk.get("concerns", []):
                    ui.label(f"• {concern}").classes("text-sm text-slate-600")
                for signal in row.positive_signals or []:
                    ui.label(f"✓ Positive signal: {signal}").classes("text-sm text-emerald-700")
                for signal in row.warning_signals or []:
                    ui.label(f"! Warning signal: {signal}").classes("text-sm text-rose-700")
                if seller_dna.get("found"):
                    ui.label("Seller DNA").classes("font-semibold mt-2")
                    ui.label(seller_dna.get("summary", "")).classes("text-sm text-slate-600")
                    for flag in seller_dna.get("fraud_indicators", []):
                        ui.label(f"• {flag}").classes("text-sm text-slate-600")

                _section("4. How quickly can it be resold?")
                ui.label(
                    f"Expected days to sell: {mv.get('days_to_sell_low', '—')}–{mv.get('days_to_sell_high', '—')} days · "
                    f"Demand and liquidity: {mv.get('demand_liquidity', 0)}/100"
                )
                ui.label(
                    f"Seller-claimed condition: {condition.get('claimed', row.condition)} · "
                    f"Estimated condition: {condition.get('score_out_of_10', '—')}/10 · "
                    f"{condition.get('summary', '')}"
                ).classes("text-sm text-slate-600")
                if forecast.get("found"):
                    ui.label("Trend forecast").classes("font-semibold mt-2")
                    ui.label(str(forecast.get("conclusion", ""))).classes("text-sm text-slate-600")

                _section("5. What should I do?")
                if negotiation.get("message"):
                    ui.label(str(negotiation.get("summary", ""))).classes("font-semibold")
                    with ui.row().classes("gap-8 flex-wrap"):
                        _field(
                            "Recommended offer",
                            money(negotiation.get("recommended_offer")),
                        )
                        _field(
                            "Probability accepted",
                            percent(negotiation.get("probability_accepted"), 0),
                        )
                        _field("Expected profit", money(negotiation.get("expected_profit")))
                        _field("Walk-away price", money(negotiation.get("walk_away_price")))
                    ui.label(f"Suggested message: {negotiation['message']}").classes(
                        "text-sm text-slate-600 bg-slate-50 rounded px-3 py-2"
                    )
                else:
                    ui.label(str(negotiation.get("summary", "No action recommended."))).classes(
                        "font-semibold"
                    )

                _section("6. Exit plan (if you buy)")
                with ui.row().classes("gap-8 flex-wrap"):
                    _field(
                        "Recommended listing price",
                        money(exit_plan["recommended_listing_price"]),
                    )
                    _field("Quick-sale price", money(exit_plan["quick_sale_price"]))
                    _field("Best marketplace", exit_plan["best_marketplace"])
                    _field("Expected sale time", exit_plan["expected_sale_time"])
                    _field("Expected profit", money(exit_plan["expected_profit"]))
                ui.label(f"Listing title: {exit_plan['listing_title']}").classes(
                    "text-sm text-slate-600"
                )
                ui.label(f"Shipping: {exit_plan['shipping_recommendation']}").classes(
                    "text-sm text-slate-600"
                )
                ui.label("Photo checklist: " + "; ".join(exit_plan["photo_checklist"])).classes(
                    "text-sm text-slate-600"
                )

            with ui.row().classes("gap-3 mt-6"):
                with ui.dialog() as add_dialog, ui.card().classes("gap-3"):
                    ui.label("Add to portfolio").classes("text-lg font-semibold")
                    acquisition = ui.number(
                        "Acquisition price (USD)",
                        min=0,
                        precision=2,
                        value=row.asking_price,
                    ).classes("w-full")

                    def add_to_portfolio() -> None:
                        with SessionLocal() as session:
                            add_portfolio_item(
                                session,
                                title=row.title,
                                acquisition_price=float(acquisition.value or row.asking_price),
                                category=row.category,
                                marketplace_bought=row.marketplace,
                                listing_price=exit_plan["recommended_listing_price"],
                                analysis_id=str(row.id),
                                user_id=user.id,
                            )
                        add_dialog.close()
                        ui.notify("Added to portfolio.", type="positive")
                        ui.navigate.to("/portfolio")

                    ui.button("Add item", on_click=add_to_portfolio).props("color=primary")
                ui.button("Add to portfolio", icon="inventory_2", on_click=add_dialog.open).props(
                    "outline"
                )

                def remove() -> None:
                    with SessionLocal() as session:
                        db_row = session.get(type(row), row.id)
                        if db_row is not None:
                            delete_analysis(session, db_row)
                    ui.navigate.to("/history")

                ui.button("Delete analysis", icon="delete", on_click=remove).props(
                    "flat color=negative"
                )
                if row.listing_url:
                    ui.link("View original listing", row.listing_url).classes("text-sm self-center")
