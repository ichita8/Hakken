"""Deterministic financial, scoring, negotiation, and capital allocation logic."""

import math
from dataclasses import dataclass
from typing import Any

MARKETPLACES = [
    "eBay",
    "Chrono24",
    "Facebook Marketplace",
    "Craigslist",
    "Mercari",
    "Depop",
    "Vestiaire Collective",
    "The RealReal",
    "StockX",
    "GOAT",
    "Reverb",
    "Etsy",
    "Poshmark",
    "Local",
    "Other",
]
CATEGORIES = [
    "Watches",
    "Sneakers",
    "Bags",
    "Cameras",
    "Guitars",
    "Electronics",
    "Jewelry",
    "Toys & Collectibles",
    "Tools",
    "Automotive",
    "Books & Media",
    "Clothing",
    "Home & Furniture",
    "Other",
]
CONDITIONS = [
    "New / Sealed",
    "Like New / Open Box",
    "Excellent",
    "Good / Used",
    "Fair / Worn",
    "For Parts / Defective",
    "Unknown",
]
DECISIONS = ["BUY", "NEGOTIATE", "WATCH", "AVOID"]


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else default
    except (TypeError, ValueError):
        return default


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def target_roi_from_prefs(prefs: dict | None) -> float:
    prefs = prefs or {}
    explicit = _number(prefs.get("target_roi_min"))
    if explicit > 0:
        return explicit / 100
    return {
        "conservative": 0.25,
        "moderate": 0.15,
        "aggressive": 0.08,
    }.get(prefs.get("risk_tolerance"), 0.15)


def opportunity_label(score: float) -> str:
    if score >= 90:
        return "Exceptional"
    if score >= 75:
        return "Strong"
    if score >= 60:
        return "Interesting"
    if score >= 40:
        return "Weak"
    return "Avoid"


@dataclass(frozen=True)
class FinancialResult:
    sale_price: float
    fees: float
    shipping: float
    other: float
    gross_profit: float
    net_profit: float
    roi: float
    max_acquisition_price: float


def compute_financials(
    market_valuation: dict, asking_price: float, target_roi: float = 0.15
) -> FinancialResult:
    mv = market_valuation or {}
    sale_price = _number(mv.get("fast_sale_price")) or _number(mv.get("fair_market_value"))
    fee_pct = clamp(_number(mv.get("estimated_marketplace_fee_pct")), 0, 40)
    fees = round(sale_price * fee_pct / 100, 2)
    shipping = max(0, _number(mv.get("estimated_shipping_cost")))
    other = max(0, _number(mv.get("estimated_other_costs")))
    gross = round(sale_price - asking_price, 2)
    net = round(sale_price - asking_price - fees - shipping - other, 2)
    roi = round(net / asking_price * 100, 1) if asking_price > 0 else 0.0
    proceeds = sale_price - fees - shipping - other
    if target_roi > -1:
        max_acq = max(
            0,
            round(
                min(proceeds / (1 + target_roi), proceeds - max(sale_price * 0.1, 5)),
                2,
            ),
        )
    else:
        max_acq = 0
    return FinancialResult(sale_price, fees, shipping, other, gross, net, roi, max_acq)


def _score_from_margin(margin: float) -> float:
    if margin >= 30:
        return 100
    if margin >= 0:
        return 20 + margin / 30 * 80
    return max(0, 20 + margin * 0.4)


def _score_from_roi(roi: float) -> float:
    if roi >= 50:
        return 100
    if roi >= 0:
        return 20 + roi / 50 * 80
    return max(0, 20 + roi * 0.4)


def compute_score(ai: dict, financials: FinancialResult) -> dict:
    mv = ai.get("market_valuation") or {}
    risk_level = (ai.get("risk") or {}).get("level", "Medium")
    margin = financials.net_profit / financials.sale_price * 100 if financials.sale_price > 0 else 0
    subs = {
        "profit": _score_from_margin(margin),
        "roi": _score_from_roi(financials.roi),
        "demand": clamp(_number(mv.get("demand_liquidity"), 40), 0, 100),
        "risk": {"Low": 90, "Medium": 55, "High": 20}.get(risk_level, 20),
        "confidence": clamp(_number(ai.get("data_confidence"), 50), 0, 100),
        "margin": margin,
    }
    score = round(
        clamp(
            0.40 * subs["profit"]
            + 0.25 * subs["roi"]
            + 0.15 * subs["demand"]
            + 0.10 * subs["risk"]
            + 0.10 * subs["confidence"],
            0,
            100,
        )
    )
    return {"score": score, "subscores": subs}


def build_explanation(score: int, fin: FinancialResult, ai: dict) -> str:
    margin = fin.net_profit / fin.sale_price * 100 if fin.sale_price > 0 else 0.0
    parts = []
    if margin >= 15:
        parts.append("the estimated margin is strong")
    elif margin > 0:
        parts.append("the estimated margin is modest")
    else:
        parts.append("the estimated margin is negative at the asking price")
    if fin.sale_price > 0 and fin.net_profit > 0:
        parts.append("the asking price is below the estimated resale proceeds")
    else:
        parts.append("the asking price is at or above estimated resale proceeds")
    if (ai.get("market_valuation") or {}).get("confidence", 0) >= 60:
        parts.append("the available market evidence is relatively strong")
    else:
        parts.append("comparable market data is limited, lowering confidence")
    return f"Hakken scored this opportunity {score}/100 because " + ", ".join(parts) + "."


def compute_decision(score: int, fin: FinancialResult, ai: dict, asking_price: float) -> str:
    # Without reliable data, do not recommend spending capital.
    valuation_confidence = _number((ai.get("market_valuation") or {}).get("confidence"), 100)
    if _number(ai.get("data_confidence"), 100) < 30 or valuation_confidence < 30:
        return "AVOID"
    if fin.net_profit <= 0:
        return "NEGOTIATE" if 0 < fin.max_acquisition_price < asking_price else "AVOID"
    risk = (ai.get("risk") or {}).get("level", "High")
    if risk == "High":
        return "WATCH" if score >= 55 else "AVOID"
    if score >= 75:
        return "BUY"
    if score >= 55:
        return "NEGOTIATE" if asking_price > fin.max_acquisition_price else "WATCH"
    if score >= 40:
        return "WATCH"
    return "AVOID"


def build_negotiation_plan(
    asking_price: float, fin: FinancialResult, ai: dict, target_roi: float = 0.15
) -> dict:
    """Build an offer, acceptance estimate, expected profit, and walk-away price."""
    del ai, target_roi  # Reserved for future negotiation and preference models.
    proceeds = round(fin.sale_price - fin.fees - fin.shipping - fin.other, 2)
    walk_away = fin.max_acquisition_price
    if walk_away <= 0 or proceeds <= 0:
        return {
            "needed": False,
            "recommended_offer": 0.0,
            "probability_accepted": 0,
            "expected_profit": 0.0,
            "walk_away_price": 0.0,
            "summary": "Do not make an offer. Fees and costs exceed resale proceeds.",
            "message": "",
        }
    if asking_price <= walk_away:
        offer = round(asking_price, 2)
        probability = 95
        summary = "The asking price is already within your maximum buy price."
        message = (
            f"Hi, I would like to buy this at your asking price of ${offer:,.0f}. "
            "I can pay right away."
        )
    else:
        offer = max(1.0, float(math.floor(walk_away)))
        offer = min(offer, round(asking_price, 2))
        discount_pct = (asking_price - offer) / asking_price * 100
        if discount_pct <= 5:
            probability = 85
        elif discount_pct <= 10:
            probability = 70
        elif discount_pct <= 15:
            probability = 55
        elif discount_pct <= 25:
            probability = 40
        else:
            probability = 25
        summary = (
            f"Offer ${offer:,.0f} ({discount_pct:.0f}% below asking). "
            f"Walk away above ${walk_away:,.0f}."
        )
        message = (
            f"Hi, I am interested in your listing. Would you accept ${offer:,.0f}? "
            "I can pay right away and handle the transaction today."
        )
    return {
        "needed": asking_price > walk_away,
        "recommended_offer": offer,
        "probability_accepted": probability,
        "expected_profit": round(proceeds - offer, 2),
        "walk_away_price": walk_away,
        "summary": summary,
        "message": message,
    }


def allocate_capital(budget: float, opportunities: list[dict]) -> dict:
    """Pick opportunities within a budget, best score first, to maximize expected profit."""
    remaining = round(max(0.0, _number(budget)), 2)
    candidates = []
    for opp in opportunities or []:
        decision = str(opp.get("decision", "")).upper()
        if decision not in {"BUY", "NEGOTIATE"}:
            continue
        price = max(0.0, _number(opp.get("asking_price")))
        if price <= 0:
            continue
        candidates.append(
            {
                "title": str(opp.get("title", "Untitled")),
                "decision": decision,
                "asking_price": round(price, 2),
                "opportunity_score": _number(opp.get("opportunity_score")),
                "expected_profit": round(_number(opp.get("net_profit")), 2),
            }
        )
    candidates.sort(
        key=lambda o: (
            o["decision"] != "BUY",
            -o["opportunity_score"],
            -o["expected_profit"],
        )
    )
    selected = []
    for opp in candidates:
        if opp["asking_price"] > remaining:
            continue
        remaining = round(remaining - opp["asking_price"], 2)
        selected.append(
            {
                **opp,
                "allocated": opp["asking_price"],
            }
        )
    allocated = round(sum(o["allocated"] for o in selected), 2)
    return {
        "budget": round(max(0.0, _number(budget)), 2),
        "allocated": allocated,
        "remaining": round(max(0.0, _number(budget)) - allocated, 2),
        "expected_profit": round(sum(o["expected_profit"] for o in selected), 2),
        "selected": selected,
    }
