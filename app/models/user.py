from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str] = mapped_column(String(255), default="")
    risk_tolerance: Mapped[str] = mapped_column(String(20), default="moderate")
    target_roi_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    buying_budget: Mapped[float | None] = mapped_column(Float, nullable=True)
    preferred_categories: Mapped[list] = mapped_column(JSON, default=list)
    preferred_marketplaces: Mapped[list] = mapped_column(JSON, default=list)
    geography: Mapped[str] = mapped_column(String(160), default="")
    desired_liquidity: Mapped[str] = mapped_column(String(20), default="medium")
    experience_level: Mapped[str] = mapped_column(String(20), default="intermediate")
    preferred_item_size: Mapped[str] = mapped_column(String(40), default="")
    available_storage: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    analyses = relationship("Analysis", back_populates="user", cascade="all, delete-orphan")
    portfolio_items = relationship(
        "PortfolioItem", back_populates="user", cascade="all, delete-orphan"
    )
