"""Session helpers for the NiceGUI pages.

The login is a signed, HttpOnly cookie (``hakken_session``) that contains the
user id and an expiry. It lasts 30 days and is signed with ``SECRET_KEY``, so
it survives browser restarts and server deploys without server-side session
files.
"""

from nicegui import app, ui

from app.database.connection import SessionLocal
from app.models import User
from app.services.auth_service import verify_session_token

SESSION_COOKIE = "hakken_session"
SESSION_DAYS = 30
SESSION_MAX_AGE = SESSION_DAYS * 24 * 60 * 60
# Legacy keys from the old server-side storage session. Keep reading them so
# existing logins keep working after the upgrade.
LEGACY_USER_KEY = "user_id"


def _stored_user_id() -> int | None:
    try:
        token = ui.context.client.request.cookies.get(SESSION_COOKIE)
    except Exception:
        token = None
    if token:
        user_id = verify_session_token(token)
        if user_id:
            return user_id
    for store in (app.storage.browser, app.storage.user):
        try:
            value = store.get(LEGACY_USER_KEY)
            if value:
                return int(value)
        except Exception:
            continue
    return None


def current_user() -> User | None:
    user_id = _stored_user_id()
    if not user_id:
        return None
    with SessionLocal() as session:
        user = session.get(User, user_id)
        if user is not None:
            session.expunge(user)
            return user
    return None


def require_user() -> User | None:
    user = current_user()
    if user is None:
        ui.navigate.to("/login")
    return user
