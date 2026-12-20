"""Session helpers for the NiceGUI pages."""

from nicegui import app, ui

from app.database.connection import SessionLocal
from app.models import User


def current_user() -> User | None:
    try:
        user_id = app.storage.user.get("user_id")
    except Exception:
        return None
    if not user_id:
        return None
    with SessionLocal() as session:
        user = session.get(User, int(user_id))
        if user is not None:
            session.expunge(user)
            return user
    return None


def require_user() -> User | None:
    user = current_user()
    if user is None:
        ui.navigate.to("/login")
    return user


def sign_in_user(user_id: int) -> None:
    app.storage.user.update({"user_id": int(user_id)})


def sign_out_user() -> None:
    app.storage.user.clear()
