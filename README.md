**Hakken — Resale Intelligence**
Discover the value others miss.

Hakken is a fully Python resale intelligence platform. It answers one question for every listing: Should I buy this, and if so, what is the most profitable way to turn it into cash?

*Stack*
* Python 3.13
* NiceGUI (Python UI on FastAPI)
* SQLAlchemy 2 + SQLite locally, PostgreSQL in production
* Pydantic Settings
* Pytest + Ruff
* GitHub Actions CI

*Market data: what works without keys*
* Demo market (Market page, "Load demo market"): 21 listings across 15 marketplaces, seller profiles, and 90 days of trend snapshots. It exercises every feature with no external keys.
* eBay live sync: needs eBay developer keys. The connector uses the official Browse API.
* Other marketplaces: use the JSON import box on the Market page or POST /api/market/import. Hakken does not scrape marketplaces. Direct connectors for Mercari, Depop, Poshmark, Whatnot, and others need official API access or data agreements.
* Sold comps: when sold listings are stored, valuations use their median. Hakken does not invent sold prices. Without comps or an expected resale value, the analysis returns AVOID with low confidence.
