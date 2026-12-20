from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class Analysis(Base):
    __tablename__ = "analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    asking_price: Mapped[float] = mapped_column(Float)
    marketplace: Mapped[str] = mapped_column(String(80), default="Other")
    listing_url: Mapped[str] = mapped_column(Text, default="")
    condition: Mapped[str] = mapped_column(String(80), default="Unknown")
    image_urls: Mapped[list] = mapped_column(JSON, default=list)
    category: Mapped[str] = mapped_column(String(100), default="Other")
    brand: Mapped[str] = mapped_column(String(120), default="")
    model: Mapped[str] = mapped_column(String(160), default="")
    variant: Mapped[str] = mapped_column(String(160), default="")
    year: Mapped[str] = mapped_column(String(20), default="")
    identification_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    condition_overall: Mapped[str] = mapped_column(String(160), default="")
    condition_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    authenticity_risk: Mapped[str] = mapped_column(String(20), default="Unknown")
    authenticity_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    positive_signals: Mapped[list] = mapped_column(JSON, default=list)
    warning_signals: Mapped[list] = mapped_column(JSON, default=list)
    fair_market_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    resale_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    resale_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    fast_sale_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    expected_sale_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_acquisition_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    marketplace_fees: Mapped[float | None] = mapped_column(Float, nullable=True)
    shipping_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    other_costs: Mapped[float | None] = mapped_column(Float, nullable=True)
    gross_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    roi: Mapped[float | None] = mapped_column(Float, nullable=True)
    demand_liquidity: Mapped[float | None] = mapped_column(Float, nullable=True)
    opportunity_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    decision: Mapped[str] = mapped_column(String(20), default="WATCH")
    risk_level: Mapped[str] = mapped_column(String(20), default="Unknown")
    data_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    negotiation_max_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    negotiation_message: Mapped[str] = mapped_column(Text, default="")
    score_explanation: Mapped[str] = mapped_column(Text, default="")
    layers: Mapped[dict] = mapped_column(JSON, default=dict)
    is_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(30), default="completed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user = relationship("User", back_populates="analyses")
