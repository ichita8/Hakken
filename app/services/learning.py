"""Continuous learning: record real outcomes and measure prediction accuracy."""

from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Analysis, Outcome, PortfolioItem


def record_outcome_for_sale(
    session: Session,
    item: PortfolioItem,
    *,
    analysis: Analysis | None = None,
    negotiation_offered: float | None = None,
    negotiation_accepted: bool | None = None,
    actual_condition_score: float | None = None,
    actual_fraud_confirmed: bool | None = None,
    notes: str = "",
) -> Outcome:
    if analysis is None and (item.analysis_id or "").isdigit():
        analysis = session.get(Analysis, int(item.analysis_id))
    outcome = session.scalars(select(Outcome).where(Outcome.portfolio_item_id == item.id)).first()
    if outcome is None:
        outcome = Outcome(portfolio_item_id=item.id, user_id=item.user_id)
        session.add(outcome)
    outcome.analysis_id = analysis.id if analysis else None
    outcome.product_title = item.title
    outcome.actual_sale_price = item.sold_price
    outcome.actual_net_profit = item.realized_profit
    if item.sold_date and item.created_at:
        outcome.actual_days_to_sell = max(0, (item.sold_date - item.created_at.date()).days)
    layers = (analysis.layers or {}) if analysis else {}
    mv = layers.get("market_valuation") or {}
    cond = layers.get("condition") or {}
    outcome.predicted_value = (
        analysis.fair_market_value
        if analysis
        else (item.listing_price or item.acquisition_price * 1.3)
    )
    outcome.predicted_net_profit = analysis.net_profit if analysis else None
    outcome.predicted_days_low = mv.get("days_to_sell_low")
    outcome.predicted_days_high = mv.get("days_to_sell_high")
    outcome.predicted_decision = analysis.decision if analysis else ""
    outcome.predicted_risk_level = analysis.risk_level if analysis else ""
    outcome.predicted_condition_score = cond.get("score_out_of_10")
    outcome.negotiation_offered = negotiation_offered
    outcome.negotiation_accepted = negotiation_accepted
    outcome.actual_condition_score = actual_condition_score
    outcome.actual_fraud_confirmed = actual_fraud_confirmed
    outcome.notes = notes
    session.commit()
    session.refresh(outcome)
    return outcome


def accuracy_report(session: Session, user_id: int | None = None) -> dict:
    stmt = select(Outcome)
    if user_id is not None:
        stmt = stmt.where(Outcome.user_id == user_id)
    outcomes = [o for o in session.scalars(stmt).all()]
    value_errors = [
        abs(o.predicted_value - o.actual_sale_price) / o.actual_sale_price * 100
        for o in outcomes
        if o.predicted_value and o.actual_sale_price
    ]
    profit_errors = [
        abs(o.predicted_net_profit - o.actual_net_profit)
        for o in outcomes
        if o.predicted_net_profit is not None and o.actual_net_profit is not None
    ]
    days_hits = [
        1
        for o in outcomes
        if o.actual_days_to_sell is not None
        and o.predicted_days_low is not None
        and o.predicted_days_high is not None
        and o.predicted_days_low <= o.actual_days_to_sell <= o.predicted_days_high
    ]
    condition_errors = [
        abs(o.predicted_condition_score - o.actual_condition_score)
        for o in outcomes
        if o.predicted_condition_score is not None and o.actual_condition_score is not None
    ]
    negotiable = [o for o in outcomes if o.negotiation_accepted is not None]
    wins = [o for o in outcomes if (o.actual_net_profit or 0) > 0]
    sells = [o for o in outcomes if o.actual_sale_price]
    return {
        "sample_count": len(outcomes),
        "valuation_accuracy": {
            "mean_abs_pct_error": round(mean(value_errors), 1) if value_errors else None,
            "within_15_pct_rate": (
                round(sum(1 for e in value_errors if e <= 15) / len(value_errors) * 100, 1)
                if value_errors
                else None
            ),
            "samples": len(value_errors),
        },
        "profit_accuracy": {
            "mean_abs_error": round(mean(profit_errors), 2) if profit_errors else None,
            "samples": len(profit_errors),
        },
        "sale_time_accuracy": {
            "within_predicted_range_rate": (
                round(len(days_hits) / len(outcomes) * 100, 1) if outcomes else None
            ),
            "samples": len(outcomes),
        },
        "condition_accuracy": {
            "mean_abs_error_out_of_10": (
                round(mean(condition_errors), 2) if condition_errors else None
            ),
            "samples": len(condition_errors),
        },
        "negotiation_accuracy": {
            "acceptance_rate": (
                round(
                    sum(1 for o in negotiable if o.negotiation_accepted) / len(negotiable) * 100,
                    1,
                )
                if negotiable
                else None
            ),
            "samples": len(negotiable),
        },
        "realized_win_rate": round(len(wins) / len(sells) * 100, 1) if sells else None,
        "outcomes": outcomes,
    }
