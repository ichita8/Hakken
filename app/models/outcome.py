from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base


class Outcome(Base):
    """Prediction versus real transaction outcome, used to measure model accuracy."""

    __tablename__ = "outcomes"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    analysis_id: Mapped[int | None] = mapped_column(
        ForeignKey("analyses.id", ondelete="SET NULL"), nullable=True
    )
    portfolio_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("portfolio_items.id", ondelete="SET NULL"), nullable=True
    )
    product_title: Mapped[str] = mapped_column(String(300), default="")
    predicted_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_sale_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    predicted_net_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_net_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    predicted_days_low: Mapped[int | None] = mapped_column(Integer, nullable=True)
    predicted_days_high: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_days_to_sell: Mapped[int | None] = mapped_column(Integer, nullable=True)
    predicted_decision: Mapped[str] = mapped_column(String(20), default="")
    negotiation_offered: Mapped[float | None] = mapped_column(Float, nullable=True)
    negotiation_accepted: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    predicted_risk_level: Mapped[str] = mapped_column(String(20), default="")
    actual_fraud_confirmed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    predicted_condition_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_condition_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
