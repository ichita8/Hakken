"""Real-time opportunity alerts."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Alert, Analysis, User
from app.services.arbitrage import find_arbitrage


def list_alerts(
    session: Session, user_id: int | None, unread_only: bool = False, limit: int = 100
) -> list[Alert]:
    stmt = select(Alert).order_by(Alert.created_at.desc(), Alert.id.desc())
    if user_id is not None:
        stmt = stmt.where(Alert.user_id == user_id)
    if unread_only:
        stmt = stmt.where(Alert.is_read.is_(False))
    return list(session.scalars(stmt).all())[:limit]


def unread_count(session: Session, user_id: int | None) -> int:
    return len(list_alerts(session, user_id, unread_only=True, limit=1000))


def mark_alert_read(session: Session, alert_id: int, user_id: int | None = None) -> bool:
    alert = session.get(Alert, alert_id)
    if alert is None or (user_id is not None and alert.user_id != user_id):
        return False
    alert.is_read = True
    session.commit()
    return True


def mark_all_read(session: Session, user_id: int | None) -> int:
    count = 0
    for alert in list_alerts(session, user_id, unread_only=True, limit=1000):
        alert.is_read = True
        count += 1
    session.commit()
    return count


def notify_for_analysis(session: Session, analysis: Analysis) -> Alert | None:
    if analysis.user_id is None:
        return None
    if analysis.decision not in {"BUY", "NEGOTIATE"} or (analysis.opportunity_score or 0) < 80:
        return None
    existing = session.scalars(
        select(Alert).where(Alert.analysis_id == analysis.id, Alert.category == "opportunity")
    ).first()
    if existing:
        return existing
    severity = "high" if (analysis.opportunity_score or 0) >= 90 else "medium"
    alert = Alert(
        user_id=analysis.user_id,
        analysis_id=analysis.id,
        title=f"HIGH OPPORTUNITY FOUND | {analysis.title}",
        message=(
            f"Listed ${analysis.asking_price:,.0f} | Estimated value "
            f"${analysis.fair_market_value or 0:,.0f} | Potential profit "
            f"${analysis.net_profit or 0:,.0f} | Confidence "
            f"{analysis.data_confidence or 0:.0f}% | Opportunity score "
            f"{analysis.opportunity_score or 0:.0f}/100 -> {analysis.decision}"
        ),
        severity=severity,
        opportunity_score=analysis.opportunity_score,
        category="opportunity",
    )
    session.add(alert)
    session.commit()
    session.refresh(alert)
    return alert


def scan_arbitrage_alerts(session: Session, user_id: int | None = None, min_score: int = 80) -> int:
    opportunities = find_arbitrage(session)
    users = [session.get(User, user_id)] if user_id else list(session.scalars(select(User)).all())
    created = 0
    six_hours_ago = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=6)
    for opp in opportunities:
        if opp["opportunity_score"] < min_score:
            continue
        for user in users:
            if user is None:
                continue
            existing = session.scalars(
                select(Alert).where(
                    Alert.user_id == user.id,
                    Alert.listing_id == opp["buy_listing_id"],
                    Alert.created_at >= six_hours_ago,
                )
            ).first()
            if existing:
                continue
            session.add(
                Alert(
                    user_id=user.id,
                    listing_id=opp["buy_listing_id"],
                    title=f"ARBITRAGE FOUND | {opp['product']}",
                    message=(
                        f"Buy on {opp['buy_marketplace']} for ${opp['buy_price']:,.0f}. "
                        f"Sell on {opp['sell_marketplace']} around ${opp['resale_price']:,.0f}. "
                        f"Potential profit ${opp['net_profit']:,.0f} ({opp['roi']:.0f}% ROI). "
                        f"Score {opp['opportunity_score']}/100."
                    ),
                    severity="high" if opp["roi"] >= 50 else "medium",
                    opportunity_score=opp["opportunity_score"],
                    category="arbitrage",
                )
            )
            created += 1
    session.commit()
    return created
