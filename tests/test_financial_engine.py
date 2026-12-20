from app.services.financial_engine import (
    allocate_capital,
    build_negotiation_plan,
    compute_decision,
    compute_financials,
    compute_score,
    opportunity_label,
    target_roi_from_prefs,
)


def test_target_roi_preference_mapping() -> None:
    assert target_roi_from_prefs({"risk_tolerance": "conservative"}) == 0.25
    assert target_roi_from_prefs({"risk_tolerance": "moderate"}) == 0.15
    assert target_roi_from_prefs({"risk_tolerance": "aggressive"}) == 0.08
    assert target_roi_from_prefs({"target_roi_min": 30, "risk_tolerance": "moderate"}) == 0.30


def test_financials_match_original_formula() -> None:
    result = compute_financials(
        {
            "fast_sale_price": 200,
            "estimated_marketplace_fee_pct": 13,
            "estimated_shipping_cost": 10,
            "estimated_other_costs": 5,
        },
        asking_price=100,
        target_roi=0.15,
    )
    assert result.sale_price == 200
    assert result.fees == 26
    assert result.gross_profit == 100
    assert result.net_profit == 59
    assert result.roi == 59.0
    assert result.max_acquisition_price == 138.26


def test_fee_percentage_is_clamped() -> None:
    result = compute_financials({"fair_market_value": 100, "estimated_marketplace_fee_pct": 99}, 50)
    assert result.fees == 40


def test_scoring_and_decision_are_deterministic() -> None:
    ai = {
        "market_valuation": {"demand_liquidity": 90},
        "risk": {"level": "Low"},
        "data_confidence": 90,
    }
    fin = compute_financials({"fast_sale_price": 200, "estimated_marketplace_fee_pct": 5}, 50)
    score = compute_score(ai, fin)
    assert 0 <= score["score"] <= 100
    assert compute_decision(score["score"], fin, ai, 50) in {"BUY", "NEGOTIATE", "WATCH", "AVOID"}


def test_negative_profit_does_not_become_buy() -> None:
    ai = {
        "market_valuation": {"demand_liquidity": 10},
        "risk": {"level": "Low"},
        "data_confidence": 50,
    }
    fin = compute_financials({"fast_sale_price": 80, "estimated_marketplace_fee_pct": 15}, 100)
    score = compute_score(ai, fin)
    assert compute_decision(score["score"], fin, ai, 100) in {"NEGOTIATE", "AVOID"}


def test_low_confidence_data_is_avoid() -> None:
    ai = {
        "market_valuation": {"demand_liquidity": 90},
        "risk": {"level": "Low"},
        "data_confidence": 20,
    }
    fin = compute_financials({"fast_sale_price": 200, "estimated_marketplace_fee_pct": 5}, 50)
    score = compute_score(ai, fin)
    assert compute_decision(score["score"], fin, ai, 50) == "AVOID"


def test_opportunity_labels_follow_the_outline_bands() -> None:
    assert opportunity_label(95) == "Exceptional"
    assert opportunity_label(90) == "Exceptional"
    assert opportunity_label(89) == "Strong"
    assert opportunity_label(75) == "Strong"
    assert opportunity_label(74) == "Interesting"
    assert opportunity_label(60) == "Interesting"
    assert opportunity_label(59) == "Weak"
    assert opportunity_label(40) == "Weak"
    assert opportunity_label(39) == "Avoid"


def test_negotiation_plan_recommends_an_offer_below_asking() -> None:
    fin = compute_financials(
        {
            "fast_sale_price": 200,
            "estimated_marketplace_fee_pct": 10,
            "estimated_shipping_cost": 10,
        },
        asking_price=180,
        target_roi=0.15,
    )
    plan = build_negotiation_plan(180, fin, {})
    assert plan["needed"] is True
    assert 0 < plan["recommended_offer"] <= fin.max_acquisition_price
    assert plan["walk_away_price"] == fin.max_acquisition_price
    assert plan["expected_profit"] >= 0
    assert 0 < plan["probability_accepted"] < 100
    assert "180" in plan["summary"] or "Offer" in plan["summary"]
    assert plan["message"]


def test_negotiation_plan_for_a_good_price_accepts_asking() -> None:
    fin = compute_financials({"fast_sale_price": 200, "estimated_marketplace_fee_pct": 10}, 50)
    plan = build_negotiation_plan(50, fin, {})
    assert plan["needed"] is False
    assert plan["recommended_offer"] == 50
    assert plan["probability_accepted"] == 95


def test_negotiation_plan_blocks_unprofitable_offers() -> None:
    fin = compute_financials(
        {"fast_sale_price": 10, "estimated_shipping_cost": 20}, asking_price=50
    )
    plan = build_negotiation_plan(50, fin, {})
    assert plan["recommended_offer"] == 0
    assert plan["probability_accepted"] == 0
    assert plan["message"] == ""


def test_capital_allocation_picks_best_opportunities_within_budget() -> None:
    opportunities = [
        {
            "title": "A",
            "decision": "BUY",
            "asking_price": 95,
            "opportunity_score": 88,
            "net_profit": 100,
        },
        {
            "title": "B",
            "decision": "BUY",
            "asking_price": 120,
            "opportunity_score": 92,
            "net_profit": 150,
        },
        {
            "title": "C",
            "decision": "NEGOTIATE",
            "asking_price": 50,
            "opportunity_score": 70,
            "net_profit": 20,
        },
        {
            "title": "D",
            "decision": "WATCH",
            "asking_price": 10,
            "opportunity_score": 99,
            "net_profit": 500,
        },
    ]
    plan = allocate_capital(300, opportunities)
    assert [item["title"] for item in plan["selected"]] == ["B", "A", "C"]
    assert plan["allocated"] == 265
    assert plan["remaining"] == 35
    assert plan["expected_profit"] == 270
