"""Exit optimization: turn an owned or analyzed item into a sell plan."""

CATEGORY_BEST_MARKETPLACE = {
    "Watches": "Chrono24",
    "Sneakers": "StockX",
    "Bags": "Poshmark",
    "Cameras": "eBay",
    "Guitars": "Reverb",
    "Electronics": "eBay",
    "Jewelry": "Etsy",
    "Toys & Collectibles": "eBay",
    "Tools": "Facebook Marketplace",
    "Automotive": "eBay",
    "Books & Media": "Etsy",
    "Clothing": "Depop",
    "Home & Furniture": "Facebook Marketplace",
    "Other": "eBay",
}

CATEGORY_SHIPPING_ADVICE = {
    "Guitars": "Use a hard case or double-boxed guitar carton with insurance. Local pickup is a good option.",
    "Home & Furniture": "Offer local pickup first. Use freight shipping only for high-value items.",
    "Watches": "Ship insured with signature required. Use a small rigid box.",
    "Sneakers": "Double-box the original box. Include tracking and signature for values over $200.",
    "Electronics": "Use anti-static wrap, bubble wrap, and a rigid box. Add insurance.",
    "Bags": "Stuff the bag to keep its shape, wrap in dust bag, and ship insured.",
    "Cameras": "Wrap the lens and body separately. Use a rigid box with padding and insurance.",
}

PHOTO_CHECKLIST = [
    "Front view of the item in good light",
    "Back view showing labels, serial number, or model number",
    "Close-up of any scratches, wear, or defects",
    "All included accessories laid out together",
    "Original packaging or box (if available)",
    "Proof that the item works (screen on, sound, or movement)",
]


def build_exit_plan(
    *,
    title: str,
    category: str,
    condition: str,
    acquisition_price: float,
    layers: dict | None = None,
    preferred_marketplaces: list[str] | None = None,
) -> dict:
    layers = layers or {}
    mv = layers.get("market_valuation") or {}
    ident = layers.get("identification") or {}
    financials = layers.get("financials") or {}
    fair_value = float(mv.get("fair_market_value") or 0) or round(acquisition_price * 1.3, 2)
    fast_sale = float(mv.get("fast_sale_price") or 0) or round(fair_value * 0.9, 2)
    best = CATEGORY_BEST_MARKETPLACE.get(category, "eBay")
    if preferred_marketplaces and best not in preferred_marketplaces and preferred_marketplaces:
        best = preferred_marketplaces[0]
    brand = ident.get("brand") or ""
    model = ident.get("model") or ""
    base_title = f"{brand} {model}".strip() or title
    listing_title = f"{base_title} - {condition} - Tested & Ready to Ship"[:120]
    description = (
        f"{base_title} in {condition.lower()} condition.\n\n"
        f"Category: {category}\n"
        f"Condition: {condition}\n"
        "Everything shown in the photos is included. Please review the photos for exact condition.\n\n"
        "Ships within 1 business day with tracking. Message me with any questions."
    )
    days_low = mv.get("days_to_sell_low") or 7
    days_high = mv.get("days_to_sell_high") or 21
    expected_profit = financials.get("net_profit")
    if expected_profit is None:
        expected_profit = round(fast_sale * 0.9 - acquisition_price, 2)
    return {
        "recommended_listing_price": round(fair_value, 2),
        "quick_sale_price": round(fast_sale, 2),
        "best_marketplace": best,
        "listing_title": listing_title,
        "description": description,
        "photo_checklist": list(PHOTO_CHECKLIST),
        "shipping_recommendation": CATEGORY_SHIPPING_ADVICE.get(
            category, "Use a rigid box, bubble wrap, tracking, and insurance for values over $100."
        ),
        "expected_sale_time": f"{days_low}-{days_high} days",
        "expected_profit": round(expected_profit, 2),
    }
