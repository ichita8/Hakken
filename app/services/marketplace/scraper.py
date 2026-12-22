"""Listing page scraper: read title, price, description, images, seller, and condition
from a public listing page.

It reads structured data that marketplaces publish for search engines:
- schema.org JSON-LD (Product / Offer / AggregateOffer)
- Open Graph and Twitter meta tags
- the HTML <title> tag

It does not log in, solve captchas, or bypass blocks. When a site does not
publish structured data, or blocks the request, the scraper raises a clear
error and the user can enter the details by hand.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

import httpx

from app.services.marketplace.base import ListingRecord

USER_AGENT = "Mozilla/5.0 (compatible; HakkenBot/1.0; +https://github.com/ichita8/hakken)"
MAX_PAGE_BYTES = 1_500_000
TIMEOUT_SECONDS = 15.0

MARKETPLACE_DOMAINS = [
    ("ebay.", "eBay"),
    ("mercari.", "Mercari"),
    ("depop.com", "Depop"),
    ("facebook.com", "Facebook Marketplace"),
    ("offerup.com", "OfferUp"),
    ("craigslist.org", "Craigslist"),
    ("poshmark.com", "Poshmark"),
    ("whatnot.com", "Whatnot"),
    ("etsy.com", "Etsy"),
    ("stockx.com", "StockX"),
    ("goat.com", "GOAT"),
    ("reverb.com", "Reverb"),
    ("chrono24.", "Chrono24"),
    ("therealreal.com", "The RealReal"),
    ("vestiairecollective.com", "Vestiaire Collective"),
]

CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("Watches", ("watch", "rolex", "seiko", "omega", "chronograph", "submariner")),
    (
        "Cameras",
        ("camera", "lens", "nikkor", "canon", "nikon", "leica", "fujifilm", "tripod", "flash"),
    ),
    ("Guitars", ("guitar", "stratocaster", "les paul", "amplifier", "pedal", "bass")),
    (
        "Electronics",
        (
            "headphone",
            "earbud",
            "laptop",
            "macbook",
            "iphone",
            "ipad",
            "console",
            "playstation",
            "xbox",
            "speaker",
            "monitor",
            "airpods",
        ),
    ),
    ("Sneakers", ("sneaker", "jordan", "air max", "yeezy", "dunk", "shoe", "nike", "adidas")),
    ("Bags", ("bag", "handbag", "tote", "backpack", "wallet", "purse", "neverfull")),
    ("Jewelry", ("ring", "necklace", "bracelet", "earring", "gold chain", "pendant")),
    (
        "Toys & Collectibles",
        ("lego", "pokemon", "funko", "hot wheels", "trading card", "comic", "figure"),
    ),
    ("Tools", ("drill", "saw", "wrench", "tool", "dewalt", "makita", "milwaukee")),
    ("Automotive", ("car part", "tire", "wheel rim", "headlight", "motorcycle")),
    ("Books & Media", ("book", "vinyl", "record", "dvd", "blu-ray", "comic book")),
    ("Clothing", ("jacket", "shirt", "hoodie", "jeans", "dress", "coat", "carhartt")),
    ("Home & Furniture", ("chair", "table", "lamp", "sofa", "rug", "desk", "mirror")),
]

SCHEMA_CONDITIONS = {
    "newcondition": "New / Sealed",
    "usedcondition": "Good / Used",
    "refurbishedcondition": "Excellent",
    "damagedcondition": "For Parts / Defective",
}


class _PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.json_ld: list[str] = []
        self.title = ""
        self._in_title = False
        self._in_json_ld = False
        self._buffer: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): (value or "") for key, value in attrs}
        if tag == "meta":
            key = (
                values.get("property") or values.get("name") or values.get("itemprop") or ""
            ).lower()
            content = values.get("content", "")
            if key and content:
                self.meta.setdefault(key, content)
        elif tag == "title":
            self._in_title = True
        elif tag == "script":
            script_type = values.get("type", "").lower()
            if script_type == "application/ld+json":
                self._in_json_ld = True
                self._buffer = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "script" and self._in_json_ld:
            self._in_json_ld = False
            text = "".join(self._buffer).strip()
            if text:
                self.json_ld.append(text)

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        if self._in_json_ld:
            self._buffer.append(data)


def detect_marketplace(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    for pattern, name in MARKETPLACE_DOMAINS:
        if pattern in host:
            return name
    return "Other"


def infer_category(text: str) -> str:
    lower = f" {text.lower()} "
    for category, keywords in CATEGORY_KEYWORDS:
        if any(re.search(rf"\b{re.escape(keyword)}s?\b", lower) for keyword in keywords):
            return category
    return "Other"


def parse_price(value: Any) -> float | None:
    """Turn values like '$1,299.00', '1299', or 1299 into a positive float."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return round(float(value), 2) if float(value) > 0 else None
    text = str(value).strip()
    if not text:
        return None
    match = re.search(r"\d[\d.,\s]*\d|\d", text)
    if not match:
        return None
    number = match.group(0).replace(" ", "").replace(" ", "").rstrip(".,")
    if "," in number and "." in number:
        number = number.replace(",", "")
    elif "," in number:
        # '1,299' is a thousands separator; '90,00' is a decimal comma.
        parts = number.split(",")
        if len(parts) == 2 and len(parts[1]) in {1, 2}:
            number = f"{parts[0]}.{parts[1]}"
        else:
            number = number.replace(",", "")
    elif number.count(".") > 1:
        number = number.replace(".", "")
    try:
        result = float(number)
    except ValueError:
        return None
    return round(result, 2) if result > 0 else None


def parse_currency(text: str, fallback: str = "USD") -> str:
    value = str(text or "").upper()
    if "EUR" in value or "€" in value:
        return "EUR"
    if "GBP" in value or "£" in value:
        return "GBP"
    if "CAD" in value:
        return "CAD"
    if "AUD" in value:
        return "AUD"
    if "USD" in value or "$" in value:
        return "USD"
    return fallback


def _iter_json_ld_nodes(data: Any):
    if isinstance(data, list):
        for item in data:
            yield from _iter_json_ld_nodes(item)
    elif isinstance(data, dict):
        yield data
        if "@graph" in data:
            yield from _iter_json_ld_nodes(data["@graph"])


def _product_node(html: str) -> dict[str, Any]:
    parser = _PageParser()
    try:
        parser.feed(html)
    except Exception:
        return {}
    for block in parser.json_ld:
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        for node in _iter_json_ld_nodes(data):
            types = node.get("@type")
            types = types if isinstance(types, list) else [types]
            names = {str(t).lower() for t in types if t}
            if names & {"product", "productgroup", "individualproduct", "vehicle"}:
                return {**node, "__meta": parser.meta, "__title": parser.title.strip()}
    return {"__meta": parser.meta, "__title": parser.title.strip()}


def _first(value: Any) -> Any:
    if isinstance(value, list):
        return value[0] if value else None
    return value


def _image_urls(value: Any) -> list[str]:
    urls: list[str] = []
    items = value if isinstance(value, list) else [value]
    for item in items:
        if isinstance(item, str) and item.startswith(("http://", "https://")):
            urls.append(item)
        elif isinstance(item, dict):
            for key in ("url", "contentUrl", "thumbnailUrl"):
                candidate = item.get(key)
                if isinstance(candidate, str) and candidate.startswith(("http://", "https://")):
                    urls.append(candidate)
                    break
    return list(dict.fromkeys(urls))


def _map_condition(raw: Any) -> str:
    text = str(raw or "").strip().lower()
    for key, mapped in SCHEMA_CONDITIONS.items():
        if key in text:
            return mapped
    for candidate in (
        "New / Sealed",
        "Like New / Open Box",
        "Excellent",
        "Good / Used",
        "Fair / Worn",
        "For Parts / Defective",
    ):
        if candidate.lower() == text:
            return candidate
    if "refurb" in text:
        return "Excellent"
    if "new" in text:
        return "New / Sealed"
    if "used" in text or "pre-owned" in text or "preowned" in text:
        return "Good / Used"
    if "parts" in text or "damaged" in text:
        return "For Parts / Defective"
    return "Unknown"


def parse_listing_page(html: str, url: str) -> ListingRecord:
    """Parse a listing page into a normalized record. Raises ValueError if unusable."""
    node = _product_node(html)
    meta: dict[str, str] = node.get("__meta", {})
    page_title = str(node.get("__title") or "").strip()

    title = str(node.get("name") or "").strip()
    if not title:
        title = (meta.get("og:title") or meta.get("twitter:title") or page_title).strip()
    title = " ".join(title.split())[:300]
    if not title:
        raise ValueError("The page has no product title.")

    offers = node.get("offers") if node else None
    offer = _first(offers) if isinstance(offers, (dict, list)) else {}
    if isinstance(offer, dict) and isinstance(offer.get("offers"), (dict, list)):
        offer = _first(offer["offers"]) or {}
    offer = offer if isinstance(offer, dict) else {}

    price = None
    for candidate in (
        offer.get("price"),
        offer.get("lowPrice"),
        node.get("price") if node else None,
        meta.get("product:price:amount"),
        meta.get("og:price:amount"),
        meta.get("twitter:data1"),
    ):
        price = parse_price(candidate)
        if price is not None:
            break
    if price is None:
        raise ValueError(
            "The page does not show a price in its structured data. Enter the price by hand."
        )

    currency = parse_currency(
        " ".join(
            str(v or "")
            for v in (
                offer.get("priceCurrency"),
                meta.get("product:price:currency"),
                meta.get("og:price:currency"),
                meta.get("twitter:data2"),
            )
        )
        or str(offer.get("price") or ""),
        fallback="USD",
    )

    description = str(node.get("description") or "").strip()
    if not description:
        description = (meta.get("og:description") or meta.get("description") or "").strip()
    description = " ".join(description.split())[:4000]

    images = _image_urls(node.get("image") if node else None)
    for key in ("og:image", "og:image:secure_url", "twitter:image"):
        candidate = meta.get(key)
        if candidate and candidate.startswith(("http://", "https://")):
            images.append(candidate)
    images = list(dict.fromkeys(images))[:6]

    seller = (node.get("seller") if node else None) or offer.get("seller")
    seller_name = ""
    if isinstance(seller, dict):
        seller_name = str(seller.get("name") or "").strip()
    if not seller_name:
        seller_name = str(meta.get("og:site_name") or "").strip()

    category_raw = node.get("category") if node else None
    category = infer_category(
        " ".join(
            str(v or "") for v in (title, description, category_raw, meta.get("product:category"))
        )
    )

    item_url = str(offer.get("url") or node.get("url") or url).strip()
    if not item_url.startswith(("http://", "https://")):
        item_url = url

    sku = str(node.get("sku") or node.get("productID") or "").strip()
    external_id = sku or hashlib.sha1(item_url.encode()).hexdigest()[:16]

    return ListingRecord(
        marketplace=detect_marketplace(url),
        external_id=external_id[:200],
        title=title,
        price=price,
        description=description,
        url=item_url,
        image_urls=images,
        category=category or "Other",
        condition=_map_condition(
            offer.get("itemCondition") or (node.get("itemCondition") if node else None)
        ),
        seller_name=seller_name[:200],
        seller_external_id="",
        location="",
        shipping_cost=0.0,
        listed_at=None,
        source="scrape",
        engagement={"currency": currency},
    )


def _validate_url(url: str) -> str:
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Enter a full listing URL that starts with http:// or https://.")
    host = parsed.hostname.lower()
    if host in {"localhost", "localhost.localdomain"}:
        raise ValueError("Local addresses are not allowed.")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise ValueError(f"Cannot find the host {host}.") from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
            or address.is_unspecified
        ):
            raise ValueError("Private or local network addresses are not allowed.")
    return url


def scrape_listing(url: str) -> ListingRecord:
    """Fetch a public listing page and return a normalized listing record."""
    safe_url = _validate_url(url)
    try:
        response = httpx.get(
            safe_url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "en-US,en;q=0.8",
            },
            follow_redirects=True,
            timeout=TIMEOUT_SECONDS,
        )
    except httpx.HTTPError as exc:
        raise ValueError(f"Could not load the listing page: {exc}") from exc
    if response.status_code >= 400:
        raise ValueError(
            f"The site returned HTTP {response.status_code}. It may block automated requests."
        )
    content_type = response.headers.get("content-type", "").lower()
    if content_type and "html" not in content_type:
        raise ValueError("The URL is not an HTML listing page.")
    html = response.text[:MAX_PAGE_BYTES]
    record = parse_listing_page(html, str(response.url) if hasattr(response, "url") else safe_url)
    record.url = record.url or safe_url
    return record


def scrape_to_form(url: str) -> dict[str, Any]:
    """Return scraped data in the shape of the Analyze form fields."""
    record = scrape_listing(url)
    return {
        "title": record.title,
        "asking_price": record.price,
        "description": record.description,
        "marketplace": record.marketplace,
        "category": record.category,
        "condition": record.condition,
        "seller_name": record.seller_name,
        "listing_url": record.url or url,
        "image_urls": list(record.image_urls or []),
        "fetched_at": datetime.now(UTC).isoformat(),
    }
