"""Analysis queries and user-scoped opportunity lists."""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Alert, Analysis, User


def list_analyses(session: Session, user_id: int | None = None, limit: int = 100) -> list[Analysis]:
    stmt = select(Analysis).order_by(Analysis.id.desc())
    if user_id is not None:
        stmt = stmt.where(Analysis.user_id == user_id)
    return list(session.scalars(stmt).all())[:limit]


def get_analysis(session: Session, analysis_id: int) -> Analysis | None:
    return session.get(Analysis, analysis_id)


def delete_analysis(session: Session, analysis: Analysis) -> None:
    # Keep alerts readable after their report is deleted.
    session.execute(update(Alert).where(Alert.analysis_id == analysis.id).values(analysis_id=None))
    session.delete(analysis)
    session.commit()


def opportunity_rows(session: Session, user_id: int | None = None) -> list[dict]:
    rows = list_analyses(session, user_id, limit=500)
    return [
        {
            "id": row.id,
            "title": row.title,
            "decision": row.decision,
            "asking_price": row.asking_price,
            "opportunity_score": row.opportunity_score or 0,
            "net_profit": row.net_profit or 0,
            "roi": row.roi or 0,
        }
        for row in rows
        if row.decision in {"BUY", "NEGOTIATE"}
    ]


def preferences_for_user(user: User | None) -> dict:
    if user is None:
        return {"risk_tolerance": "moderate", "target_roi_min": None}
    return {
        "risk_tolerance": user.risk_tolerance or "moderate",
        "target_roi_min": user.target_roi_min,
        "preferred_categories": list(user.preferred_categories or []),
        "preferred_marketplaces": list(user.preferred_marketplaces or []),
        "buying_budget": user.buying_budget,
    }
