from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class PortfolioItem(Base):
    __tablename__ = "portfolio_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(300))
    category: Mapped[str] = mapped_column(String(100), default="Other")
    marketplace_bought: Mapped[str] = mapped_column(String(80), default="")
    analysis_id: Mapped[str] = mapped_column(String(80), default="")
    acquisition_price: Mapped[float] = mapped_column(Float)
    listing_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    sold_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    sold_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    fees_paid: Mapped[float] = mapped_column(Float, default=0)
    shipping_paid: Mapped[float] = mapped_column(Float, default=0)
    status: Mapped[str] = mapped_column(String(20), default="active")
    notes: Mapped[str] = mapped_column(Text, default="")
    image_urls: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user = relationship("User", back_populates="portfolio_items")

    @property
    def realized_profit(self) -> float | None:
        if self.status != "sold" or self.sold_price is None:
            return None
        return round(
            self.sold_price - self.acquisition_price - self.fees_paid - self.shipping_paid, 2
        )
