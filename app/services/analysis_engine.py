"""Listing analysis pipeline: identify, value, assess risk, and decide."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from statistics import median
from typing import Any, Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Analysis, MarketListing
from app.services.financial_engine import (
    _number,
    build_explanation,
    build_negotiation_plan,
    clamp,
    compute_decision,
    compute_financials,
    compute_score,
    opportunity_label,
    target_roi_from_prefs,
)
from app.services.seller_dna import build_seller_dna
from app.services.text_utils import title_tokens
from app.services.trends import category_trends, product_trend

logger = logging.getLogger(__name__)

KNOWN_BRANDS = [
    "Apple",
    "Sony",
    "Nikon",
    "Canon",
    "Leica",
    "Fujifilm",
    "Panasonic",
    "Rolex",
    "Omega",
    "Seiko",
    "Tudor",
    "Casio",
    "Garmin",
    "Nike",
    "Adidas",
    "New Balance",
    "Jordan",
    "Yeezy",
    "Louis Vuitton",
    "Gucci",
    "Prada",
    "Chanel",
    "Hermes",
    "Coach",
    "Samsung",
    "Google",
    "Microsoft",
    "Dell",
    "HP",
    "Lenovo",
    "Bose",
    "JBL",
    "Marshall",
    "Fender",
    "Gibson",
    "Ibanez",
    "Yamaha",
    "Roland",
    "Korg",
    "Dyson",
    "KitchenAid",
    "Le Creuset",
    "DeWalt",
    "Makita",
    "Milwaukee",
    "Snap-on",
    "Pokemon",
    "Lego",
    "Funko",
    "Hot Wheels",
    "Panini",
    "Topps",
]

MARKETPLACE_FEES = {
    "ebay": 13.25,
    "chrono24": 6.5,
    "facebook marketplace": 5.0,
    "craigslist": 0.0,
    "mercari": 10.0,
    "depop": 10.0,
    "vestiaire collective": 12.0,
    "therealreal": 20.0,
    "stockx": 9.0,
    "goat": 9.5,
    "reverb": 5.5,
    "etsy": 6.5,
    "poshmark": 20.0,
    "local": 0.0,
    "other": 10.0,
}

LOCAL_MARKETPLACES = {"facebook marketplace", "craigslist", "local"}

CATEGORY_LIQUIDITY = {
    "watches": 50,
    "sneakers": 70,
    "bags": 45,
    "cameras": 60,
    "guitars": 45,
    "electronics": 65,
    "jewelry": 40,
    "toys & collectibles": 55,
    "tools": 55,
    "automotive": 45,
    "books & media": 40,
    "clothing": 55,
    "home & furniture": 35,
    "other": 50,
}

CATEGORY_SHIPPING = {
    "watches": 12.0,
    "sneakers": 15.0,
    "bags": 18.0,
    "cameras": 18.0,
    "guitars": 60.0,
    "electronics": 15.0,
    "jewelry": 10.0,
    "toys & collectibles": 12.0,
    "tools": 20.0,
    "automotive": 35.0,
    "books & media": 8.0,
    "clothing": 10.0,
    "home & furniture": 45.0,
    "other": 15.0,
}

CONDITION_SCORES = {
    "New / Sealed": 10.0,
    "Like New / Open Box": 9.0,
    "Excellent": 8.0,
    "Good / Used": 6.5,
    "Fair / Worn": 4.5,
    "For Parts / Defective": 2.0,
    "Unknown": 5.0,
}

SUSPICIOUS_TERMS = [
    "replica",
    "reproduction",
    "fake",
    "clone",
    "counterfeit",
    "inspired",
    "unauthorized",
]
POSITIVE_AUTH_TERMS = [
    "authentic",
    "authenticity",
    "receipt",
    "serial",
    "original box",
    "with tags",
    "certificate",
    "certified",
]


@dataclass
class ListingInput:
    title: str
    asking_price: float
    marketplace: str = "Other"
    category: str = "Other"
    condition: str = "Unknown"
    description: str = ""
    listing_url: str = ""
    image_urls: list[str] = field(default_factory=list)
    expected_resale_value: float | None = None
    user_id: int | None = None
    risk_tolerance: str = "moderate"
    target_roi_min: float | None = None
    seller_name: str = ""


class AnalysisProvider(Protocol):
    name: str

    def analyze(self, listing: ListingInput) -> dict[str, Any]: ...


def _find_terms(text: str, terms: list[str]) -> list[str]:
    return [term for term in terms if re.search(rf"\b{re.escape(term)}\b", text)]


class HeuristicProvider:
    """Deterministic fallback used when no AI provider is configured or reachable."""

    name = "heuristic"

    def analyze(self, listing: ListingInput) -> dict[str, Any]:
        title = " ".join((listing.title or "").split())
        combined = f"{title} {listing.description or ''}".lower()
        identification = self._identify(title)
        condition = self._condition(listing.condition)
        authenticity = self._authenticity(combined)
        valuation = self._valuation(listing)
        risk = self._risk(listing, valuation, combined, authenticity)
        confidence = round(
            (identification["confidence"] + condition["confidence"] + valuation["confidence"]) / 3
        )
        return {
            "identification": identification,
            "condition": condition,
            "authenticity": authenticity,
            "market_valuation": valuation,
            "risk": risk,
            "data_confidence": confidence,
        }

    def _identify(self, title: str) -> dict[str, Any]:
        lower = title.lower()
        brand = next(
            (b for b in KNOWN_BRANDS if re.search(rf"\b{re.escape(b.lower())}\b", lower)),
            "",
        )
        product = title or "Unknown product"
        model = product
        if brand:
            model = re.sub(rf"\b{re.escape(brand)}\b", "", product, flags=re.I).strip(" -")
        return {
            "product": product,
            "brand": brand or "Unknown",
            "model": model or "Unknown",
            "variant": "",
            "year": "",
            "color": "",
            "accessories": [],
            "confidence": 65 if brand else 40,
            "evidence": "Parsed from the listing title. Add photos and an AI provider for item-level identification.",
        }

    def _condition(self, claimed: str) -> dict[str, Any]:
        score = CONDITION_SCORES.get(claimed, 5.0)
        known = claimed in CONDITION_SCORES and claimed != "Unknown"
        return {
            "claimed": claimed,
            "score_out_of_10": score,
            "summary": f"Seller claims: {claimed}. No photo inspection has been done.",
            "issues": [],
            "confidence": 60 if known else 25,
        }

    def _authenticity(self, combined: str) -> dict[str, Any]:
        suspicious = _find_terms(combined, SUSPICIOUS_TERMS)
        positive = _find_terms(combined, POSITIVE_AUTH_TERMS)
        if suspicious:
            return {
                "verdict": "Suspicious",
                "confidence": 65,
                "indicators": [f"Listing mentions: {term}" for term in suspicious],
            }
        if positive:
            return {
                "verdict": "Likely authentic",
                "confidence": 55,
                "indicators": [f"Listing mentions: {term}" for term in positive],
            }
        return {
            "verdict": "Unverified",
            "confidence": 30,
            "indicators": ["No authenticity signals in the listing text."],
        }

    def _valuation(self, listing: ListingInput) -> dict[str, Any]:
        user_value = _number(listing.expected_resale_value)
        if user_value > 0:
            fair_market_value = round(user_value, 2)
            confidence = 75
            basis = (
                "Based on the expected resale value you supplied. "
                "Connect an AI provider and sold-comparable data for a verified valuation."
            )
        else:
            fair_market_value = round(max(0.0, listing.asking_price), 2)
            confidence = 20
            basis = (
                "Fallback: no valuation data is available. "
                "The asking price is used as a low-confidence placeholder."
            )
        marketplace_key = (listing.marketplace or "other").lower()
        category_key = (listing.category or "other").lower()
        fee_pct = MARKETPLACE_FEES.get(marketplace_key, MARKETPLACE_FEES["other"])
        shipping = (
            0.0
            if marketplace_key in LOCAL_MARKETPLACES
            else CATEGORY_SHIPPING.get(category_key, CATEGORY_SHIPPING["other"])
        )
        liquidity = CATEGORY_LIQUIDITY.get(category_key, CATEGORY_LIQUIDITY["other"])
        days_low = max(2, round(30 - liquidity * 0.25))
        days_high = max(days_low + 1, round(60 - liquidity * 0.45))
        return {
            "fair_market_value": fair_market_value,
            "resale_low": round(fair_market_value * 0.95, 2),
            "resale_high": round(fair_market_value * 1.10, 2),
            "fast_sale_price": round(fair_market_value * 0.87, 2),
            "estimated_marketplace_fee_pct": fee_pct,
            "estimated_shipping_cost": shipping,
            "estimated_other_costs": 0.0,
            "demand_liquidity": liquidity,
            "days_to_sell_low": days_low,
            "days_to_sell_high": days_high,
            "confidence": confidence,
            "basis": basis,
        }

    def _risk(
        self,
        listing: ListingInput,
        valuation: dict[str, Any],
        combined: str,
        authenticity: dict[str, Any],
    ) -> dict[str, Any]:
        score = 15
        concerns: list[str] = []
        fair_value = valuation["fair_market_value"]
        if valuation["confidence"] >= 50 and fair_value > 0:
            price_ratio = listing.asking_price / fair_value
            if price_ratio < 0.5:
                score += 35
                concerns.append("Price is more than 50% below the estimated market value.")
            elif price_ratio < 0.65:
                score += 20
                concerns.append("Price is well below the estimated market value.")
        suspicious = _find_terms(combined, SUSPICIOUS_TERMS)
        if suspicious:
            score += 30
            concerns.append(
                "Listing text contains authenticity warning terms: " + ", ".join(suspicious) + "."
            )
        if authenticity["verdict"] == "Suspicious":
            score += 15
        if not (listing.description or "").strip():
            score += 5
            concerns.append("No description was provided.")
        if listing.condition == "Unknown":
            score += 5
            concerns.append("Condition is unknown.")
        if not concerns:
            concerns.append("No major risk signals found in the listing data.")
        score = round(clamp(score, 0, 100))
        level = "Low" if score <= 30 else "Medium" if score <= 60 else "High"
        return {
            "score": score,
            "level": level,
            "concerns": concerns,
        }


AI_SYSTEM_PROMPT = """You are Hakken, a resale intelligence analyst.
Return only a JSON object with these keys:
identification, condition, authenticity, market_valuation, risk, data_confidence.
identification: product, brand, model, variant, year, color, accessories (list),
confidence (0-100), evidence.
condition: claimed, score_out_of_10, summary, issues (list), confidence (0-100).
authenticity: verdict, confidence (0-100), indicators (list).
market_valuation: fair_market_value, resale_low, resale_high, fast_sale_price,
estimated_marketplace_fee_pct, estimated_shipping_cost, estimated_other_costs,
demand_liquidity (0-100), days_to_sell_low, days_to_sell_high, confidence (0-100), basis.
risk: score (0-100), level (Low, Medium, or High), concerns (list).
data_confidence (0-100).
Use only the facts in the listing. State uncertainty in the confidence fields."""


class OpenAICompatibleProvider:
    """Calls any OpenAI-compatible chat completions endpoint and parses JSON."""

    name = "openai-compatible"

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def analyze(self, listing: ListingInput) -> dict[str, Any]:
        payload = {
            "title": listing.title,
            "description": listing.description,
            "asking_price": listing.asking_price,
            "marketplace": listing.marketplace,
            "category": listing.category,
            "condition": listing.condition,
            "expected_resale_value": listing.expected_resale_value,
            "image_urls": listing.image_urls,
        }
        user_content: Any = "Analyze this listing:\n" + json.dumps(payload, ensure_ascii=True)
        if listing.image_urls:
            user_content = [
                {"type": "text", "text": user_content},
                *[
                    {"type": "image_url", "image_url": {"url": url}}
                    for url in listing.image_urls[:4]
                ],
            ]
        response = httpx.post(
            f"{self.base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": AI_SYSTEM_PROMPT},
                    {"role": "user", "content": user_content},
                ],
            },
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        result = json.loads(content)
        if not isinstance(result, dict):
            raise ValueError("AI response was not a JSON object.")
        return result


def normalize_ai_result(raw: dict[str, Any], listing: ListingInput) -> dict[str, Any]:
    """Fill missing sections from the fallback and coerce numeric fields."""
    base = HeuristicProvider().analyze(listing)
    raw = raw if isinstance(raw, dict) else {}
    sections = ("identification", "condition", "authenticity", "market_valuation", "risk")
    data: dict[str, Any] = {}
    for section in sections:
        value = raw.get(section)
        data[section] = value if isinstance(value, dict) else base[section]

    ident = data["identification"]
    for key in ("product", "brand", "model", "variant", "year", "color", "evidence"):
        ident[key] = str(ident.get(key) or base["identification"].get(key) or "")
    ident["accessories"] = (
        ident.get("accessories") if isinstance(ident.get("accessories"), list) else []
    )
    ident["confidence"] = round(clamp(_number(ident.get("confidence"), 50), 0, 100))

    condition = data["condition"]
    condition["claimed"] = str(condition.get("claimed") or listing.condition)
    condition["summary"] = str(condition.get("summary") or "")
    condition["issues"] = (
        condition.get("issues") if isinstance(condition.get("issues"), list) else []
    )
    condition["score_out_of_10"] = clamp(_number(condition.get("score_out_of_10"), 5), 0, 10)
    condition["confidence"] = round(clamp(_number(condition.get("confidence"), 30), 0, 100))

    auth = data["authenticity"]
    auth["verdict"] = str(auth.get("verdict") or "Unverified")
    auth["indicators"] = auth.get("indicators") if isinstance(auth.get("indicators"), list) else []
    auth["confidence"] = round(clamp(_number(auth.get("confidence"), 30), 0, 100))

    mv = data["market_valuation"]
    fallback_mv = base["market_valuation"]
    fair_value = _number(mv.get("fair_market_value"))
    if fair_value <= 0:
        fair_value = fallback_mv["fair_market_value"]
    mv["fair_market_value"] = round(fair_value, 2)
    mv["resale_low"] = round(max(0.0, _number(mv.get("resale_low"), fair_value * 0.95)), 2)
    mv["resale_high"] = round(max(0.0, _number(mv.get("resale_high"), fair_value * 1.1)), 2)
    fast = _number(mv.get("fast_sale_price"))
    mv["fast_sale_price"] = round(fast if fast > 0 else fair_value * 0.87, 2)
    mv["estimated_marketplace_fee_pct"] = clamp(
        _number(
            mv.get("estimated_marketplace_fee_pct"), fallback_mv["estimated_marketplace_fee_pct"]
        ),
        0,
        40,
    )
    mv["estimated_shipping_cost"] = max(
        0.0,
        _number(mv.get("estimated_shipping_cost"), fallback_mv["estimated_shipping_cost"]),
    )
    mv["estimated_other_costs"] = max(0.0, _number(mv.get("estimated_other_costs"), 0.0))
    mv["demand_liquidity"] = clamp(
        _number(mv.get("demand_liquidity"), fallback_mv["demand_liquidity"]), 0, 100
    )
    mv["days_to_sell_low"] = max(
        1, round(_number(mv.get("days_to_sell_low"), fallback_mv["days_to_sell_low"]))
    )
    mv["days_to_sell_high"] = max(
        mv["days_to_sell_low"] + 1,
        round(_number(mv.get("days_to_sell_high"), fallback_mv["days_to_sell_high"])),
    )
    mv["confidence"] = round(
        clamp(_number(mv.get("confidence"), fallback_mv["confidence"]), 0, 100)
    )
    mv["basis"] = str(mv.get("basis") or fallback_mv["basis"])

    risk = data["risk"]
    risk_score = round(clamp(_number(risk.get("score"), 50), 0, 100))
    level = str(risk.get("level") or "").strip().capitalize()
    if level not in {"Low", "Medium", "High"}:
        level = "Low" if risk_score <= 30 else "Medium" if risk_score <= 60 else "High"
    risk["score"] = risk_score
    risk["level"] = level
    risk["concerns"] = risk.get("concerns") if isinstance(risk.get("concerns"), list) else []

    default_confidence = round(
        (ident["confidence"] + condition["confidence"] + mv["confidence"]) / 3
    )
    data["data_confidence"] = round(
        clamp(_number(raw.get("data_confidence"), default_confidence), 0, 100)
    )
    return data


def get_provider() -> AnalysisProvider:
    if settings.ai_api_key:
        return OpenAICompatibleProvider(
            api_key=settings.ai_api_key,
            base_url=settings.ai_base_url,
            model=settings.ai_model,
            timeout_seconds=settings.ai_timeout_seconds,
        )
    return HeuristicProvider()


def find_comps(session: Session, listing: ListingInput, limit: int = 8) -> list[dict]:
    """Find stored market listings for the same product by token overlap."""
    wanted = set(title_tokens(listing.title))
    if not wanted:
        return []
    comps: list[dict] = []
    for row in session.scalars(select(MarketListing)).all():
        have = set(title_tokens(row.title))
        if not have:
            continue
        shared = wanted & have
        if len(shared) < 2:
            continue
        if len(shared) / len(wanted) < 0.6 and len(shared) / len(have) < 0.6:
            continue
        is_sold = row.availability == "sold" and bool(row.sold_price)
        comps.append(
            {
                "source": row.marketplace,
                "title": row.title,
                "price": row.sold_price if is_sold else row.price,
                "date": (row.sold_at or row.listed_at or row.first_seen_at).strftime("%Y-%m-%d")
                if (row.sold_at or row.listed_at or row.first_seen_at)
                else "",
                "condition": row.condition,
                "url": row.url,
                "type": "sold" if is_sold else "asking",
            }
        )
    comps.sort(key=lambda c: (c["type"] != "sold", c["price"]))
    return comps[:limit]


def _has_reused_images(session: Session, listing: ListingInput) -> bool:
    images = {url for url in listing.image_urls if url}
    if not images:
        return False
    for row in session.scalars(select(MarketListing)).all():
        others = set(row.image_urls or [])
        if others & images:
            if row.title.strip().lower() != listing.title.strip().lower():
                return True
    return False


def enrich_with_market(session: Session, listing: ListingInput, ai: dict) -> dict:
    """Apply stored comps, seller DNA, image reuse checks, and RIM-Risk scoring."""
    mv = ai["market_valuation"]
    comps = find_comps(session, listing)
    sold_comps = [c for c in comps if c["type"] == "sold"]
    if not (_number(listing.expected_resale_value) > 0) and sold_comps:
        fair_value = round(median([c["price"] for c in sold_comps]), 2)
        mv["fair_market_value"] = fair_value
        mv["resale_low"] = round(fair_value * 0.95, 2)
        mv["resale_high"] = round(fair_value * 1.10, 2)
        mv["fast_sale_price"] = round(fair_value * 0.87, 2)
        mv["confidence"] = round(min(85, 50 + 10 * len(sold_comps)))
        mv["basis"] = f"Median of {len(sold_comps)} sold comparable(s) from the market database."
        ai["data_confidence"] = round(
            (ai["identification"]["confidence"] + ai["condition"]["confidence"] + mv["confidence"])
            / 3
        )
    mv["comps"] = comps

    combined = f"{listing.title} {listing.description or ''}".lower()
    score = 15
    concerns: list[str] = []
    fair_value = _number(mv.get("fair_market_value"))
    if mv.get("confidence", 0) >= 50 and fair_value > 0 and listing.asking_price > 0:
        ratio = listing.asking_price / fair_value
        if ratio < 0.5:
            score += 35
            concerns.append("Price is more than 50% below the estimated market floor.")
        elif ratio < 0.65:
            score += 20
            concerns.append("Price is well below the estimated market value.")
    suspicious = _find_terms(combined, SUSPICIOUS_TERMS)
    if suspicious:
        score += 30
        concerns.append(
            "Listing text contains authenticity warning terms: " + ", ".join(suspicious) + "."
        )
    if ai["authenticity"].get("verdict") == "Suspicious":
        score += 15
    if not (listing.description or "").strip():
        score += 5
        concerns.append("No description was provided.")
    if listing.condition == "Unknown":
        score += 5
        concerns.append("Condition is unknown.")
    if _has_reused_images(session, listing):
        score += 15
        concerns.append("Images appear to be reused across multiple listings.")
    if listing.seller_name:
        dna = build_seller_dna(session, listing.marketplace, listing.seller_name)
        ai["seller_dna"] = dna
        flags = dna.get("fraud_indicators") or []
        if flags:
            score += 10
            concerns.append("Seller DNA flags: " + " ".join(str(f) for f in flags))
    for existing in ai["risk"].get("concerns") or []:
        if existing not in concerns and not str(existing).startswith("No major"):
            concerns.append(str(existing))
    if not concerns:
        concerns.append("No major risk signals found in the listing data.")
    score = round(clamp(score, 0, 100))
    ai["risk"] = {
        "score": score,
        "level": "Low" if score <= 30 else "Medium" if score <= 60 else "High",
        "concerns": concerns,
    }
    return ai


def _forecast_for(session: Session, listing: ListingInput) -> dict:
    trend = product_trend(session, listing.title)
    if trend.get("found"):
        return trend
    for row in category_trends(session):
        if row["category"].lower() == (listing.category or "").lower():
            return {"found": True, "query": listing.title, **row}
    return {"found": False, "query": listing.title, "summary": trend.get("summary", "")}


def run_analysis(
    session: Session, listing: ListingInput, provider: AnalysisProvider | None = None
) -> Analysis:
    """Run the five-dimension analysis, save it, and return the stored record."""
    provider = provider or get_provider()
    is_fallback = provider.name == "heuristic"
    try:
        ai = normalize_ai_result(provider.analyze(listing), listing)
    except Exception:
        logger.exception("AI provider failed. Using the deterministic fallback.")
        ai = normalize_ai_result(HeuristicProvider().analyze(listing), listing)
        is_fallback = True
    ai = enrich_with_market(session, listing, ai)
    ai["forecast"] = _forecast_for(session, listing)
    target_roi = target_roi_from_prefs(
        {"target_roi_min": listing.target_roi_min, "risk_tolerance": listing.risk_tolerance}
    )
    financials = compute_financials(ai["market_valuation"], listing.asking_price, target_roi)
    score = compute_score(ai, financials)
    decision = compute_decision(score["score"], financials, ai, listing.asking_price)
    negotiation = build_negotiation_plan(listing.asking_price, financials, ai, target_roi)
    mv = ai["market_valuation"]
    ai["opportunity"] = {
        "score": score["score"],
        "label": opportunity_label(score["score"]),
        "subscores": score["subscores"],
    }
    ai["financials"] = {
        "sale_price": financials.sale_price,
        "fees": financials.fees,
        "shipping": financials.shipping,
        "other": financials.other,
        "gross_profit": financials.gross_profit,
        "net_profit": financials.net_profit,
        "roi": financials.roi,
        "max_acquisition_price": financials.max_acquisition_price,
        "target_roi": target_roi,
    }
    ai["negotiation"] = negotiation
    explanation = build_explanation(score["score"], financials, ai)
    verdict = ai["authenticity"].get("verdict", "Unverified")
    authenticity_risk = {
        "Suspicious": "High",
        "Likely authentic": "Low",
    }.get(verdict, "Medium")
    analysis = Analysis(
        user_id=listing.user_id,
        title=listing.title.strip(),
        description=listing.description or "",
        asking_price=listing.asking_price,
        marketplace=listing.marketplace,
        listing_url=listing.listing_url or "",
        condition=listing.condition,
        image_urls=list(listing.image_urls or []),
        category=listing.category,
        brand=ai["identification"]["brand"],
        model=ai["identification"]["model"],
        variant=ai["identification"]["variant"],
        year=ai["identification"]["year"],
        identification_confidence=ai["identification"]["confidence"],
        condition_overall=ai["condition"].get("summary") or listing.condition,
        condition_confidence=ai["condition"]["confidence"],
        authenticity_risk=authenticity_risk,
        authenticity_confidence=ai["authenticity"]["confidence"],
        positive_signals=(
            list(ai["authenticity"].get("indicators") or [])
            if verdict == "Likely authentic"
            else []
        ),
        warning_signals=(
            list(ai["authenticity"].get("indicators") or []) if verdict == "Suspicious" else []
        ),
        fair_market_value=mv["fair_market_value"],
        resale_low=mv["resale_low"],
        resale_high=mv["resale_high"],
        fast_sale_price=mv["fast_sale_price"],
        expected_sale_price=financials.sale_price,
        max_acquisition_price=financials.max_acquisition_price,
        marketplace_fees=financials.fees,
        shipping_cost=financials.shipping,
        other_costs=financials.other,
        gross_profit=financials.gross_profit,
        net_profit=financials.net_profit,
        roi=financials.roi,
        demand_liquidity=mv["demand_liquidity"],
        opportunity_score=score["score"],
        decision=decision,
        risk_level=ai["risk"]["level"],
        data_confidence=ai["data_confidence"],
        negotiation_max_price=financials.max_acquisition_price,
        negotiation_message=negotiation["message"],
        score_explanation=explanation,
        layers=ai,
        is_fallback=is_fallback,
        status="completed",
    )
    session.add(analysis)
    session.commit()
    session.refresh(analysis)
    return analysis
