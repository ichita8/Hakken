"""Marketplace connectors: live eBay Browse API and a deterministic demo source."""

import logging
import time
from datetime import UTC, datetime, timedelta

import httpx

from app.config import settings
from app.services.marketplace.base import ListingRecord

logger = logging.getLogger(__name__)

EBAY_TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
EBAY_SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
_token_cache: dict[str, tuple[str, float]] = {}

EBAY_CONDITIONS = {
    "new": "New / Sealed",
    "brand new": "New / Sealed",
    "open box": "Like New / Open Box",
    "certified - refurbished": "Excellent",
    "excellent - refurbished": "Excellent",
    "very good - refurbished": "Excellent",
    "good - refurbished": "Good / Used",
    "refurbished": "Excellent",
    "used": "Good / Used",
    "pre-owned": "Good / Used",
    "for parts or not working": "For Parts / Defective",
    "parts or not working": "For Parts / Defective",
    "damaged": "For Parts / Defective",
}


def _map_ebay_condition(raw: object) -> str:
    text = str(raw or "").strip().lower()
    if not text:
        return "Unknown"
    for key, mapped in EBAY_CONDITIONS.items():
        if key in text:
            return mapped
    return text.title()[:80]


class EBayConnector:
    """Fetches live listings from the eBay Browse API (needs eBay app keys)."""

    name = "eBay"

    def __init__(self, client_id: str, client_secret: str, timeout: float = 30.0) -> None:
        self.client_id = client_id
        self.client_secret = client_secret
        self.timeout = timeout

    def _token(self) -> str:
        cached = _token_cache.get(self.client_id)
        if cached and cached[1] > time.time() + 30:
            return cached[0]
        response = httpx.post(
            EBAY_TOKEN_URL,
            auth=(self.client_id, self.client_secret),
            data={
                "grant_type": "client_credentials",
                "scope": "https://api.ebay.com/oauth/api_scope",
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()
        token = data["access_token"]
        _token_cache[self.client_id] = (token, time.time() + float(data.get("expires_in", 7200)))
        return token

    def fetch(self, query: str | None = None, limit: int = 20) -> list[ListingRecord]:
        if not query:
            raise ValueError("An eBay search query is required.")
        response = httpx.get(
            EBAY_SEARCH_URL,
            headers={
                "Authorization": f"Bearer {self._token()}",
                "X-EBAY-C-MARKETPLACE-ID": "EBAY_US",
            },
            params={"q": query, "limit": max(1, min(limit, 100))},
            timeout=self.timeout,
        )
        response.raise_for_status()
        items = response.json().get("itemSummaries", []) or []
        records: list[ListingRecord] = []
        for item in items:
            price = (item.get("price") or {}).get("value")
            if price is None:
                continue
            seller = item.get("seller") or {}
            shipping_options = item.get("shippingOptions") or []
            shipping = 0.0
            if shipping_options:
                shipping = float(
                    ((shipping_options[0].get("shippingCost") or {}).get("value")) or 0
                )
            location = item.get("itemLocation") or {}
            images = []
            if (item.get("image") or {}).get("imageUrl"):
                images.append(item["image"]["imageUrl"])
            images.extend(item.get("additionalImages") or [])
            listed_at = None
            if item.get("itemCreationDate"):
                try:
                    listed_at = datetime.fromisoformat(
                        item["itemCreationDate"].replace("Z", "+00:00")
                    ).replace(tzinfo=None)
                except ValueError:
                    listed_at = None
            aspects = item.get("localizedAspects") or []
            aspect_text = ", ".join(
                f"{a.get('name')}: {a.get('value')}"
                for a in aspects
                if isinstance(a, dict) and a.get("name") and a.get("value")
            )
            description = str(item.get("shortDescription", "") or "")
            if item.get("subtitle"):
                description = f"{item['subtitle']}. {description}".strip()
            if aspect_text:
                description = f"{description}\nItem specifics: {aspect_text}".strip()
            seller_name = str(seller.get("username", "") or "")
            feedback_score = seller.get("feedbackScore")
            feedback_pct = seller.get("feedbackPercentage")
            seller_stats = None
            if seller_name and (feedback_score is not None or feedback_pct is not None):
                flags = []
                try:
                    if feedback_score is not None and int(feedback_score) < 10:
                        flags.append("Seller has very few feedback ratings.")
                    if feedback_pct is not None and float(feedback_pct) < 95:
                        flags.append("Seller feedback score is below 95%.")
                except (TypeError, ValueError):
                    pass
                seller_stats = {
                    "transactions": int(float(feedback_score or 0)),
                    "acceptance_rate": float(feedback_pct) if feedback_pct is not None else None,
                    "suspicious_flags": flags,
                }
            records.append(
                ListingRecord(
                    marketplace="eBay",
                    external_id=str(item.get("itemId", "")),
                    title=str(item.get("title", "")).strip(),
                    price=float(price),
                    description=description,
                    url=str(item.get("itemWebUrl") or item.get("itemAffiliateWebUrl") or ""),
                    image_urls=[u for u in images if u][:6],
                    category=str(
                        item.get("categoryPath")
                        or (item.get("leafCategories") or [{}])[0].get("categoryName")
                        or "Other"
                    )
                    .split("|")[-1]
                    .strip()
                    or "Other",
                    condition=_map_ebay_condition(item.get("condition")),
                    seller_name=seller_name,
                    seller_external_id=str(seller.get("username", "") or ""),
                    location=", ".join(
                        str(location.get(k, ""))
                        for k in ("city", "stateOrProvince", "country")
                        if location.get(k)
                    ),
                    shipping_cost=shipping,
                    listed_at=listed_at,
                    seller_stats=seller_stats,
                    engagement={"currency": (item.get("price") or {}).get("currency", "USD")},
                    source="ebay",
                )
            )
        return records


class DemoConnector:
    """Deterministic sample market used to exercise every workflow without API keys."""

    name = "demo"

    def fetch(self, query: str | None = None, limit: int = 50) -> list[ListingRecord]:
        now = datetime.now(UTC).replace(tzinfo=None)
        records = self._records(now)
        if query:
            tokens = [t for t in query.lower().split() if t]
            records = [r for r in records if all(t in r.title.lower() for t in tokens)]
        return records[:limit]

    def snapshots(self, now: datetime | None = None) -> list[dict]:
        now = now or datetime.now(UTC).replace(tzinfo=None)
        rows: list[dict] = []
        # product_name, category, marketplace, [prices oldest -> newest],
        # demand %, supply %, search %, sell-through %
        series = [
            (
                "Nikon Coolpix 990",
                "Cameras",
                "eBay",
                [183.0, 201.0, 224.0, 247.0],
                [50, 58, 65.5],
                [50, 47, 43],
                [50, 60, 71],
                [40, 43.5, 47.2],
            ),
            (
                "Sony WH-1000XM5",
                "Electronics",
                "eBay",
                [240.0, 252.0, 268.0, 275.0],
                [50, 55, 60],
                [50, 52, 55],
                [50, 56, 62],
                [40, 46, 52],
            ),
            (
                "Rolex Submariner",
                "Watches",
                "Chrono24",
                [9200.0, 9180.0, 9250.0, 9300.0],
                [50, 49, 48],
                [50, 51, 53],
                [50, 48, 47],
                [35, 34, 33],
            ),
            (
                "Air Jordan 1 Retro",
                "Sneakers",
                "StockX",
                [310.0, 298.0, 280.0, 265.0],
                [50, 46, 42],
                [50, 56, 61],
                [50, 45, 41],
                [45, 41, 37],
            ),
            (
                "Fender Stratocaster",
                "Guitars",
                "Reverb",
                [1200.0, 1215.0, 1235.0, 1260.0],
                [50, 52, 54],
                [50, 49, 48],
                [50, 53, 56],
                [30, 31, 33],
            ),
            (
                "Louis Vuitton Neverfull",
                "Bags",
                "Poshmark",
                [1150.0, 1140.0, 1160.0, 1180.0],
                [50, 51, 52],
                [50, 50, 49],
                [50, 51, 53],
                [38, 39, 40],
            ),
        ]
        offsets = [90, 60, 30, 0]
        for name, category, marketplace, prices, demand, supply, search, sell in series:
            key = self._key(name)
            for idx, days_ago in enumerate(offsets):
                rows.append(
                    {
                        "product_key": key,
                        "product_name": name,
                        "category": category,
                        "marketplace": marketplace,
                        "price": prices[idx],
                        "demand_score": demand[idx - 1] if idx > 0 else 50,
                        "supply_count": int(round(supply[idx - 1])) if idx > 0 else 50,
                        "search_activity": search[idx - 1] if idx > 0 else 50,
                        "sell_through_rate": sell[idx - 1] if idx > 0 else 40,
                        "observed_at": now - timedelta(days=days_ago),
                    }
                )
        return rows

    @staticmethod
    def _key(title: str) -> str:
        from app.services.text_utils import product_key

        return product_key(title)

    def _records(self, now: datetime) -> list[ListingRecord]:
        def rec(
            marketplace: str,
            external_id: str,
            title: str,
            price: float,
            category: str,
            condition: str,
            seller: str,
            description: str,
            **extra,
        ) -> ListingRecord:
            image_urls = list(extra.pop("image_urls", []))
            defaults = {
                "url": f"https://example.com/{marketplace.lower().replace(' ', '-')}/{external_id}",
                "shipping_cost": 0.0
                if marketplace in {"Facebook Marketplace", "OfferUp", "Craigslist", "Local"}
                else 12.0,
                "listed_at": now - timedelta(days=int(extra.pop("days_listed", 5))),
                "source": "demo",
            }
            defaults.update(extra)
            return ListingRecord(
                marketplace=marketplace,
                external_id=f"demo-{external_id}",
                title=title,
                price=price,
                description=description,
                category=category,
                condition=condition,
                seller_name=seller,
                seller_external_id=seller.lower().replace(" ", "-"),
                location=defaults.pop("location", "United States"),
                image_urls=image_urls,
                **defaults,
            )

        kenji = {
            "transactions": 82,
            "acceptance_rate": 74,
            "avg_discount_pct": 14,
            "response_minutes": 25,
            "listing_accuracy": 62,
            "shipping_reliability": 96,
            "return_rate": 2,
            "category_focus": "Electronics",
            "suspicious_flags": [],
        }
        risky = {
            "transactions": 3,
            "acceptance_rate": 40,
            "avg_discount_pct": 5,
            "response_minutes": 240,
            "listing_accuracy": 33,
            "shipping_reliability": 60,
            "return_rate": 25,
            "suspicious_flags": ["Young account with very few transactions."],
        }
        return [
            rec(
                "Mercari",
                "1001",
                "Sony WH-1000XM5 Wireless Headphones Black",
                120.0,
                "Electronics",
                "Excellent",
                "Kenji S.",
                "Sony WH-1000XM5 with case and cable. Works perfectly.",
                seller_stats=kenji,
                image_urls=["https://images.example.com/xm5-front.jpg"],
                demand_score=68,
                supply_count=12,
                search_activity=72,
                sell_through_rate=58,
            ),
            rec(
                "Facebook Marketplace",
                "1002",
                "Sony WH-1000XM5 headphones",
                140.0,
                "Electronics",
                "Good / Used",
                "Marcus L.",
                "Headphones with charging cable. Small scratch on headband.",
                seller_stats={
                    "transactions": 12,
                    "acceptance_rate": 60,
                    "category_focus": "Electronics",
                },
                demand_score=64,
                supply_count=12,
                search_activity=72,
                sell_through_rate=55,
            ),
            rec(
                "OfferUp",
                "1003",
                "Sony WH-1000XM5 wireless headphones",
                150.0,
                "Electronics",
                "Excellent",
                "Dana R.",
                "Like new, used a few times.",
                demand_score=64,
                supply_count=12,
                search_activity=70,
                sell_through_rate=52,
            ),
            rec(
                "eBay",
                "1004",
                "Sony WH-1000XM5 Wireless Headphones - Silver",
                320.0,
                "Electronics",
                "Like New / Open Box",
                "tech_deals",
                "Open box, complete with case.",
                status="sold",
                sold_price=320.0,
                sold_at=now - timedelta(days=9),
                shipping_cost=14.0,
                seller_stats={
                    "transactions": 214,
                    "acceptance_rate": 85,
                    "category_focus": "Electronics",
                },
                demand_score=70,
                supply_count=12,
                search_activity=72,
                sell_through_rate=62,
            ),
            rec(
                "eBay",
                "1010",
                "Nikon Nikkor 50mm f/1.2 AI-S Lens 1980s",
                171.0,
                "Cameras",
                "Good / Used",
                "lens_house",
                "Vintage Nikon manual focus lens. Front and rear caps included. Glass is clean.",
                seller_stats={
                    "transactions": 148,
                    "acceptance_rate": 80,
                    "avg_discount_pct": 9,
                    "category_focus": "Cameras",
                },
                image_urls=["https://images.example.com/nikkor-50.jpg"],
                demand_score=62,
                supply_count=8,
                search_activity=66,
                sell_through_rate=48,
            ),
            rec(
                "eBay",
                "1011",
                "Nikon Nikkor 50mm f/1.2 AI-S Lens",
                264.0,
                "Cameras",
                "Excellent",
                "optics_pro",
                "Sold with caps.",
                status="sold",
                sold_price=264.0,
                sold_at=now - timedelta(days=14),
                shipping_cost=18.0,
                seller_stats={
                    "transactions": 400,
                    "acceptance_rate": 82,
                    "category_focus": "Cameras",
                },
                demand_score=64,
                supply_count=8,
                search_activity=66,
                sell_through_rate=50,
            ),
            rec(
                "eBay",
                "1020",
                "Nikon Coolpix 990 Digital Camera",
                247.0,
                "Cameras",
                "Excellent",
                "retro_cam_co",
                "Tested, works. Includes battery and charger. Rising collectible.",
                seller_stats={
                    "transactions": 95,
                    "acceptance_rate": 78,
                    "category_focus": "Cameras",
                },
                demand_score=66,
                supply_count=4,
                search_activity=71,
                sell_through_rate=47,
            ),
            rec(
                "Mercari",
                "1021",
                "Nikon Coolpix 990 camera",
                195.0,
                "Cameras",
                "Good / Used",
                "Hana M.",
                "Works, some wear on body.",
                demand_score=60,
                supply_count=4,
                search_activity=65,
                sell_through_rate=42,
            ),
            rec(
                "Chrono24",
                "1030",
                "Rolex Submariner Date 116610LN",
                9300.0,
                "Watches",
                "Excellent",
                "watch_vault",
                "Full set with box and papers.",
                shipping_cost=35.0,
                seller_stats={
                    "transactions": 320,
                    "acceptance_rate": 88,
                    "avg_discount_pct": 6,
                    "category_focus": "Watches",
                },
                demand_score=48,
                supply_count=5,
                search_activity=47,
                sell_through_rate=33,
            ),
            rec(
                "Local",
                "1031",
                "Rolex Submariner Date 116610LN",
                8400.0,
                "Watches",
                "Good / Used",
                "Private seller",
                "No box. Local pickup only.",
                seller_stats=risky,
                demand_score=45,
                supply_count=5,
                search_activity=47,
                sell_through_rate=30,
            ),
            rec(
                "StockX",
                "1040",
                "Air Jordan 1 Retro High OG Chicago",
                265.0,
                "Sneakers",
                "New / Sealed",
                "StockX",
                "Verified authentic. Deadstock.",
                shipping_cost=15.0,
                demand_score=42,
                supply_count=6,
                search_activity=41,
                sell_through_rate=37,
            ),
            rec(
                "GOAT",
                "1041",
                "Air Jordan 1 Retro High OG Chicago size 10",
                290.0,
                "Sneakers",
                "Like New / Open Box",
                "kickz_nyc",
                "Worn once.",
                seller_stats={
                    "transactions": 60,
                    "acceptance_rate": 70,
                    "category_focus": "Sneakers",
                },
                demand_score=44,
                supply_count=6,
                search_activity=42,
                sell_through_rate=39,
            ),
            rec(
                "Reverb",
                "1050",
                "Fender American Professional II Stratocaster",
                1260.0,
                "Guitars",
                "Excellent",
                "amp_exchange",
                "Sunburst finish, case included.",
                shipping_cost=60.0,
                seller_stats={
                    "transactions": 180,
                    "acceptance_rate": 76,
                    "category_focus": "Guitars",
                },
                demand_score=54,
                supply_count=5,
                search_activity=56,
                sell_through_rate=33,
            ),
            rec(
                "Depop",
                "1060",
                "Vintage Carhartt Detroit Jacket",
                95.0,
                "Clothing",
                "Good / Used",
                "thrift_king",
                "Broken zipper, well worn.",
                seller_stats={
                    "transactions": 22,
                    "acceptance_rate": 65,
                    "category_focus": "Clothing",
                },
                demand_score=58,
                supply_count=9,
                search_activity=61,
                sell_through_rate=54,
            ),
            rec(
                "Poshmark",
                "1061",
                "Louis Vuitton Neverfull MM Monogram",
                1180.0,
                "Bags",
                "Excellent",
                "luxe_closet",
                "Includes dust bag and receipt.",
                seller_stats={"transactions": 140, "acceptance_rate": 80, "category_focus": "Bags"},
                demand_score=52,
                supply_count=5,
                search_activity=53,
                sell_through_rate=40,
            ),
            rec(
                "Whatnot",
                "1062",
                "Pokemon Charizard Base Set Holo",
                310.0,
                "Toys & Collectibles",
                "Good / Used",
                "card_live",
                "Raw card, light edge wear.",
                seller_stats={
                    "transactions": 75,
                    "acceptance_rate": 72,
                    "category_focus": "Toys & Collectibles",
                },
                demand_score=61,
                supply_count=7,
                search_activity=64,
                sell_through_rate=44,
            ),
            rec(
                "Etsy",
                "1063",
                "Handmade Leather Tool Roll",
                48.0,
                "Tools",
                "New / Sealed",
                "craft_works",
                "Handmade vegetable-tanned leather.",
                seller_stats={"transactions": 38, "acceptance_rate": 84, "category_focus": "Tools"},
                demand_score=50,
                supply_count=6,
                search_activity=51,
                sell_through_rate=49,
            ),
            rec(
                "The RealReal",
                "1064",
                "Gucci GG Marmont Matelasse Shoulder Bag",
                890.0,
                "Bags",
                "Excellent",
                "The RealReal",
                "Authenticated by The RealReal.",
                seller_stats={
                    "transactions": 1000,
                    "acceptance_rate": 90,
                    "category_focus": "Bags",
                },
                demand_score=53,
                supply_count=4,
                search_activity=55,
                sell_through_rate=42,
            ),
            rec(
                "Vestiaire Collective",
                "1065",
                "Prada Re-Nylon Crossbody Bag",
                640.0,
                "Bags",
                "Like New / Open Box",
                "paris_wardrobe",
                "Minor wear.",
                seller_stats={"transactions": 45, "acceptance_rate": 68, "category_focus": "Bags"},
                demand_score=50,
                supply_count=4,
                search_activity=50,
                sell_through_rate=41,
            ),
            rec(
                "Craigslist",
                "1066",
                "DeWalt 20V Max Cordless Drill Kit",
                85.0,
                "Tools",
                "Good / Used",
                "tools_guy",
                "Two batteries and charger. Lightly used.",
                seller_stats={"transactions": 15, "acceptance_rate": 55, "category_focus": "Tools"},
                demand_score=58,
                supply_count=10,
                search_activity=60,
                sell_through_rate=57,
            ),
            rec(
                "Facebook Marketplace",
                "1070",
                "Sony replica noise cancelling headphones",
                55.0,
                "Electronics",
                "Unknown",
                "Quick Deals",
                "Clone version. No returns.",
                seller_stats=risky,
                listed_at=None,
                demand_score=40,
                supply_count=12,
                search_activity=50,
                sell_through_rate=30,
            ),
        ]


def get_connector(name: str):
    if name == "demo":
        return DemoConnector()
    if name == "ebay":
        if not (settings.ebay_client_id and settings.ebay_client_secret):
            raise RuntimeError("Set EBAY_CLIENT_ID and EBAY_CLIENT_SECRET in .env to sync eBay.")
        return EBayConnector(settings.ebay_client_id, settings.ebay_client_secret)
    raise ValueError(f"Unknown connector: {name}")
