from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base


class MarketListing(Base):
    __tablename__ = "market_listings"
    __table_args__ = (
        UniqueConstraint("marketplace", "external_id", name="uq_market_listing_external"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    marketplace: Mapped[str] = mapped_column(String(80), index=True)
    external_id: Mapped[str] = mapped_column(String(200))
    product_key: Mapped[str] = mapped_column(String(220), index=True, default="")
    title: Mapped[str] = mapped_column(String(400))
    description: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text, default="")
    image_urls: Mapped[list] = mapped_column(JSON, default=list)
    price: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    category: Mapped[str] = mapped_column(String(100), default="Other")
    condition: Mapped[str] = mapped_column(String(80), default="Unknown")
    seller_name: Mapped[str] = mapped_column(String(200), default="")
    seller_external_id: Mapped[str] = mapped_column(String(200), default="")
    location: Mapped[str] = mapped_column(String(200), default="")
    shipping_cost: Mapped[float] = mapped_column(Float, default=0.0)
    listed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    price_changes: Mapped[list] = mapped_column(JSON, default=list)
    engagement: Mapped[dict] = mapped_column(JSON, default=dict)
    availability: Mapped[str] = mapped_column(String(30), default="available")
    sold_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    sold_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="import")
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MarketSnapshot(Base):
    __tablename__ = "market_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_key: Mapped[str] = mapped_column(String(220), index=True)
    product_name: Mapped[str] = mapped_column(String(300), default="")
    category: Mapped[str] = mapped_column(String(100), index=True, default="Other")
    marketplace: Mapped[str] = mapped_column(String(80), default="Other")
    price: Mapped[float] = mapped_column(Float, default=0.0)
    demand_score: Mapped[float] = mapped_column(Float, default=50.0)
    supply_count: Mapped[int] = mapped_column(Integer, default=0)
    search_activity: Mapped[float] = mapped_column(Float, default=50.0)
    sell_through_rate: Mapped[float] = mapped_column(Float, default=0.0)
    observed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


class Seller(Base):
    __tablename__ = "sellers"
    __table_args__ = (
        UniqueConstraint("marketplace", "seller_key", name="uq_seller_marketplace_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    marketplace: Mapped[str] = mapped_column(String(80), index=True)
    seller_key: Mapped[str] = mapped_column(String(220), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    transactions: Mapped[int] = mapped_column(Integer, default=0)
    acceptance_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_discount_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    response_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    listing_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    shipping_reliability: Mapped[float | None] = mapped_column(Float, nullable=True)
    return_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    category_focus: Mapped[str] = mapped_column(String(120), default="")
    suspicious_flags: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    analysis_id: Mapped[int | None] = mapped_column(
        ForeignKey("analyses.id", ondelete="SET NULL"), nullable=True
    )
    listing_id: Mapped[int | None] = mapped_column(
        ForeignKey("market_listings.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300))
    message: Mapped[str] = mapped_column(Text, default="")
    severity: Mapped[str] = mapped_column(String(20), default="info")
    opportunity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    category: Mapped[str] = mapped_column(String(40), default="opportunity")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
