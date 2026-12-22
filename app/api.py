"""Optional JSON API for workflows and automation. Enabled when API_KEY is set."""

import hmac
from typing import Any

from fastapi import Depends, Header, HTTPException
from nicegui import app
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.database.connection import SessionLocal
from app.models import Analysis, User
from app.services.analysis_engine import ListingInput, run_analysis
from app.services.analysis_service import list_analyses
from app.services.arbitrage import find_arbitrage
from app.services.financial_engine import allocate_capital
from app.services.learning import accuracy_report
from app.services.listing_pipeline import analyze_active_listings
from app.services.marketplace.connectors import DemoConnector
from app.services.marketplace.market_service import (
    import_listings,
    import_url_listing,
    list_market_listings,
    market_overview,
    sync_demo_market,
    sync_ebay_market,
)
from app.services.seller_dna import build_seller_dna, list_sellers
from app.services.trends import category_trends, product_trend


def _get_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    if not settings.api_key:
        raise HTTPException(status_code=503, detail="API is disabled. Set API_KEY in .env.")
    if not x_api_key or not hmac.compare_digest(x_api_key, settings.api_key):
        raise HTTPException(status_code=401, detail="Invalid API key.")


class AnalyzeRequest(BaseModel):
    title: str
    asking_price: float = Field(gt=0)
    marketplace: str = "Other"
    category: str = "Other"
    condition: str = "Unknown"
    description: str = ""
    listing_url: str = ""
    image_urls: list[str] = []
    expected_resale_value: float | None = None
    seller_name: str = ""


class ListingsImportRequest(BaseModel):
    listings: list[dict[str, Any]]


class ScrapeRequest(BaseModel):
    url: str = Field(min_length=8)


class CapitalRequest(BaseModel):
    budget: float = Field(ge=0)
    opportunities: list[dict[str, Any]] | None = None


def _analysis_dict(row: Analysis) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "asking_price": row.asking_price,
        "marketplace": row.marketplace,
        "category": row.category,
        "condition": row.condition,
        "brand": row.brand,
        "model": row.model,
        "fair_market_value": row.fair_market_value,
        "resale_low": row.resale_low,
        "resale_high": row.resale_high,
        "fast_sale_price": row.fast_sale_price,
        "max_acquisition_price": row.max_acquisition_price,
        "net_profit": row.net_profit,
        "roi": row.roi,
        "opportunity_score": row.opportunity_score,
        "decision": row.decision,
        "risk_level": row.risk_level,
        "data_confidence": row.data_confidence,
        "is_fallback": row.is_fallback,
        "score_explanation": row.score_explanation,
        "layers": row.layers,
    }


def register_api() -> None:
    guard = [Depends(require_api_key)]

    @app.get("/api/analyses", dependencies=guard)
    def api_analyses(limit: int = 50, session: Session = Depends(_get_session)) -> list[dict]:
        return [_analysis_dict(row) for row in list_analyses(session, limit=min(limit, 200))]

    @app.get("/api/analyses/{analysis_id}", dependencies=guard)
    def api_analysis(analysis_id: int, session: Session = Depends(_get_session)) -> dict:
        row = session.get(Analysis, analysis_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Analysis not found.")
        return _analysis_dict(row)

    @app.post("/api/analyze", dependencies=guard)
    def api_analyze(body: AnalyzeRequest, session: Session = Depends(_get_session)) -> dict:
        analysis = run_analysis(session, ListingInput(**body.model_dump()))
        return _analysis_dict(analysis)

    @app.get("/api/market/overview", dependencies=guard)
    def api_market_overview(session: Session = Depends(_get_session)) -> dict:
        return market_overview(session)

    @app.get("/api/market/listings", dependencies=guard)
    def api_market_listings(
        marketplace: str | None = None,
        category: str | None = None,
        query: str | None = None,
        limit: int = 100,
        session: Session = Depends(_get_session),
    ) -> list[dict]:
        rows = list_market_listings(
            session,
            marketplace=marketplace,
            category=category,
            query=query,
            limit=min(limit, 500),
        )
        return [
            {
                "id": row.id,
                "marketplace": row.marketplace,
                "title": row.title,
                "price": row.price,
                "sold_price": row.sold_price,
                "category": row.category,
                "condition": row.condition,
                "seller_name": row.seller_name,
                "availability": row.availability,
                "url": row.url,
            }
            for row in rows
        ]

    @app.post("/api/market/sync-demo", dependencies=guard)
    def api_sync_demo(session: Session = Depends(_get_session)) -> dict:
        return sync_demo_market(session)

    @app.post("/api/market/sync-ebay", dependencies=guard)
    def api_sync_ebay(
        query: str, limit: int = 20, session: Session = Depends(_get_session)
    ) -> dict:
        try:
            return sync_ebay_market(session, query, limit=min(limit, 100))
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/api/market/import", dependencies=guard)
    def api_import(body: ListingsImportRequest, session: Session = Depends(_get_session)) -> dict:
        return import_listings(session, body.listings)

    @app.post("/api/market/scrape", dependencies=guard)
    def api_scrape(body: ScrapeRequest, session: Session = Depends(_get_session)) -> dict:
        try:
            return import_url_listing(session, body.url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/market/analyze-active", dependencies=guard)
    def api_analyze_active(session: Session = Depends(_get_session)) -> list[dict]:
        results = analyze_active_listings(session, limit=10)
        return [_analysis_dict(row) for row in results]

    @app.get("/api/arbitrage", dependencies=guard)
    def api_arbitrage(
        min_roi_pct: float = 10.0, session: Session = Depends(_get_session)
    ) -> list[dict]:
        return find_arbitrage(session, min_roi_pct=min_roi_pct)

    @app.get("/api/trends/categories", dependencies=guard)
    def api_trends(session: Session = Depends(_get_session)) -> list[dict]:
        return category_trends(session)

    @app.get("/api/trends/product", dependencies=guard)
    def api_product_trend(query: str, session: Session = Depends(_get_session)) -> dict:
        return product_trend(session, query)

    @app.get("/api/sellers", dependencies=guard)
    def api_sellers(session: Session = Depends(_get_session)) -> list[dict]:
        return [
            build_seller_dna(session, seller.marketplace, seller.name)
            for seller in list_sellers(session)
        ]

    @app.get("/api/accuracy", dependencies=guard)
    def api_accuracy(session: Session = Depends(_get_session)) -> dict:
        report = accuracy_report(session)
        report.pop("outcomes", None)
        return report

    @app.post("/api/capital/allocate", dependencies=guard)
    def api_capital(body: CapitalRequest, session: Session = Depends(_get_session)) -> dict:
        opportunities = body.opportunities
        if opportunities is None:
            rows = list_analyses(session, limit=500)
            opportunities = [
                {
                    "title": row.title,
                    "decision": row.decision,
                    "asking_price": row.asking_price,
                    "opportunity_score": row.opportunity_score or 0,
                    "net_profit": row.net_profit or 0,
                }
                for row in rows
            ]
        return allocate_capital(body.budget, opportunities)

    @app.get("/api/demo-catalog", dependencies=guard)
    def api_demo_catalog() -> dict:
        return {"listings": len(DemoConnector().fetch(limit=100))}

    @app.get("/api/users", dependencies=guard)
    def api_users_count(session: Session = Depends(_get_session)) -> dict:
        return {"users": session.query(User).count()}
