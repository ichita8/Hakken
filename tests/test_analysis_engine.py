import pytest
from sqlalchemy import select

from app.models import Analysis
from app.services.analysis_engine import (
    HeuristicProvider,
    ListingInput,
    OpenAICompatibleProvider,
    run_analysis,
)


def make_listing(**overrides) -> ListingInput:
    data = {
        "title": "Sony WH-1000XM5 Wireless Headphones",
        "asking_price": 95.0,
        "marketplace": "eBay",
        "category": "Electronics",
        "condition": "Excellent",
        "description": "Black headphones in excellent condition with case and cable.",
        "expected_resale_value": 275.0,
    }
    data.update(overrides)
    return ListingInput(**data)


def test_analysis_persists_and_recommends_buy_for_a_strong_deal(session) -> None:
    listing = make_listing()
    analysis = run_analysis(session, listing)
    assert analysis.id is not None
    stored = session.scalars(select(Analysis)).one()
    assert stored.title == listing.title
    assert stored.brand == "Sony"
    assert stored.fair_market_value == 275.0
    assert stored.net_profit > 0
    assert stored.roi > 50
    assert stored.decision == "BUY"
    assert stored.opportunity_score >= 75
    assert stored.is_fallback is True
    assert stored.layers["negotiation"]["recommended_offer"] == 95.0
    assert stored.layers["opportunity"]["label"] == "Strong"


def test_missing_valuation_never_recommends_a_purchase(session) -> None:
    listing = make_listing(expected_resale_value=None)
    analysis = run_analysis(session, listing)
    assert analysis.is_fallback is True
    assert analysis.decision == "AVOID"
    assert analysis.layers["market_valuation"]["confidence"] == 20
    assert "Fallback" in analysis.layers["market_valuation"]["basis"]


def test_overpriced_listing_is_not_a_buy(session) -> None:
    listing = make_listing(asking_price=400.0)
    analysis = run_analysis(session, listing)
    assert analysis.net_profit < 0
    assert analysis.decision in {"NEGOTIATE", "AVOID"}
    assert analysis.layers["negotiation"]["recommended_offer"] <= analysis.max_acquisition_price


def test_suspicious_terms_raise_risk_and_block_buy(session) -> None:
    listing = make_listing(
        title="Sony replica headphones",
        description="Clone of the original model.",
    )
    analysis = run_analysis(session, listing)
    assert analysis.risk_level == "High"
    assert analysis.decision != "BUY"
    risk = analysis.layers["risk"]
    assert risk["score"] >= 60
    assert any("authenticity" in concern.lower() for concern in risk["concerns"])


def test_provider_failure_falls_back_without_crashing(session) -> None:
    class BrokenProvider:
        name = "broken"

        def analyze(self, listing):
            raise RuntimeError("provider unavailable")

    analysis = run_analysis(session, make_listing(), provider=BrokenProvider())
    assert analysis.is_fallback is True
    assert analysis.decision == "BUY"


def test_custom_provider_result_is_normalized_and_saved(session, monkeypatch) -> None:
    payload = {
        "identification": {
            "product": "Nikon Nikkor 50mm f/1.2 AI-S",
            "brand": "Nikon",
            "model": "Nikkor 50mm f/1.2 AI-S",
            "variant": "AI-S",
            "year": "1980s",
            "color": "Black",
            "accessories": ["Front cap", "Rear cap"],
            "confidence": 97,
            "evidence": "Visible engraving and barrel geometry.",
        },
        "condition": {
            "claimed": "Good / Used",
            "score_out_of_10": 7.8,
            "summary": "Minor wear on the barrel.",
            "issues": ["Small scratches"],
            "confidence": 85,
        },
        "authenticity": {
            "verdict": "Likely authentic",
            "confidence": 91,
            "indicators": ["Correct serial range"],
        },
        "market_valuation": {
            "fair_market_value": 264,
            "resale_low": 251,
            "resale_high": 289,
            "fast_sale_price": 229,
            "estimated_marketplace_fee_pct": 13.25,
            "estimated_shipping_cost": 18,
            "estimated_other_costs": 0,
            "demand_liquidity": 60,
            "days_to_sell_low": 8,
            "days_to_sell_high": 15,
            "confidence": 94,
            "basis": "Sold-comparable model.",
        },
        "risk": {
            "score": 18,
            "level": "Low",
            "concerns": ["Seller has limited history."],
        },
        "data_confidence": 92,
    }

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"choices": [{"message": {"content": __import__("json").dumps(payload)}}]}

    monkeypatch.setattr("app.services.analysis_engine.httpx.post", lambda *a, **k: FakeResponse())
    provider = OpenAICompatibleProvider("test-key", "https://example.test/v1", "test-model")
    listing = make_listing(
        title="Nikon lens old",
        asking_price=171.0,
        marketplace="eBay",
        category="Cameras",
        condition="Good / Used",
        expected_resale_value=None,
    )
    analysis = run_analysis(session, listing, provider=provider)
    assert analysis.is_fallback is False
    assert analysis.brand == "Nikon"
    assert analysis.model == "Nikkor 50mm f/1.2 AI-S"
    assert analysis.fair_market_value == 264
    assert analysis.net_profit == pytest.approx(229 - 171 - 30.34 - 18, abs=0.05)
    assert analysis.data_confidence == 92
    assert analysis.decision in {"BUY", "NEGOTIATE", "WATCH", "AVOID"}


def test_heuristic_identification_uses_title_brand() -> None:
    result = HeuristicProvider().analyze(
        ListingInput(title="Rolex Submariner Date 41mm", asking_price=9000)
    )
    assert result["identification"]["brand"] == "Rolex"
    assert "Submariner" in result["identification"]["model"]
