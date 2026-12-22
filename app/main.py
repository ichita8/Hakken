import logging

from nicegui import app, ui

from app.api import register_api
from app.config import settings
from app.database.connection import initialize_database
from app.pages import (
    alerts,
    analysis_views,
    analyze,
    arbitrage,
    auth,
    capital,
    dashboard,
    landing,
    learning,
    market,
    portfolio,
    sellers,
    trends,
)
from app.pages import settings as settings_page

logging.basicConfig(level=logging.INFO)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "application": settings.app_name, "environment": settings.app_env}


def register_pages() -> None:
    landing.register()
    auth.register()
    dashboard.register()
    analyze.register()
    analysis_views.register()
    market.register()
    arbitrage.register()
    trends.register()
    alerts.register()
    portfolio.register()
    capital.register()
    sellers.register()
    learning.register()
    settings_page.register()


def _warn_about_production_config() -> None:
    if settings.app_env != "production":
        return
    if settings.secret_key == "development-only-change-me":
        logging.getLogger(__name__).warning(
            "SECRET_KEY is still the development default. Set a long random value."
        )
    if settings.database_url.startswith("sqlite"):
        logging.getLogger(__name__).warning(
            "DATABASE_URL uses SQLite. Data is lost on hosts without a persistent disk. "
            "Use PostgreSQL (for example ${{Postgres.DATABASE_URL}} on Railway)."
        )


if __name__ in {"__main__", "app.main"}:
    _warn_about_production_config()
    initialize_database()
    register_pages()
    register_api()
    ui.run(
        title=settings.app_name,
        host="0.0.0.0" if settings.app_env == "production" else settings.host,
        port=settings.port,
        reload=False,
        show=False,
        storage_secret=settings.secret_key,
    )
