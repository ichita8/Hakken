"""Small formatting helpers shared by the UI pages."""

DECISION_CLASSES = {
    "BUY": "bg-emerald-100 text-emerald-900",
    "NEGOTIATE": "bg-sky-100 text-sky-900",
    "WATCH": "bg-amber-100 text-amber-900",
    "AVOID": "bg-rose-100 text-rose-900",
}


def money(value: float | int | None, decimals: int = 0) -> str:
    if value is None:
        return "—"
    return f"${value:,.{decimals}f}"


def percent(value: float | int | None, decimals: int = 1) -> str:
    if value is None:
        return "—"
    return f"{value:,.{decimals}f}%"


def decision_classes(decision: str) -> str:
    return DECISION_CLASSES.get(decision, "bg-slate-200 text-slate-900")
