"""Marketplace connector contract and normalized listing record."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol


@dataclass
class ListingRecord:
    marketplace: str
    external_id: str
    title: str
    price: float
    description: str = ""
    url: str = ""
    image_urls: list[str] = field(default_factory=list)
    category: str = "Other"
    condition: str = "Unknown"
    seller_name: str = ""
    seller_external_id: str = ""
    location: str = ""
    shipping_cost: float = 0.0
    listed_at: datetime | None = None
    status: str = "available"
    sold_price: float | None = None
    sold_at: datetime | None = None
    price_changes: list[dict] = field(default_factory=list)
    engagement: dict = field(default_factory=dict)
    source: str = "import"
    seller_stats: dict | None = None
    demand_score: float | None = None
    supply_count: int | None = None
    search_activity: float | None = None
    sell_through_rate: float | None = None


class MarketplaceConnector(Protocol):
    name: str

    def fetch(self, query: str | None = None, limit: int = 50) -> list[ListingRecord]: ...


SUPPORTED_MARKETPLACES = [
    "Mercari",
    "Depop",
    "Facebook Marketplace",
    "eBay",
    "OfferUp",
    "Craigslist",
    "Poshmark",
    "Whatnot",
    "Etsy",
    "StockX",
    "GOAT",
    "Reverb",
    "Chrono24",
    "The RealReal",
    "Vestiaire Collective",
    "Local",
]
