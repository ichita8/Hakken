from nicegui import ui
from sqlalchemy import select

from app.components.auth_guard import current_user, sign_in_user
from app.database.connection import SessionLocal
from app.models import User
from app.services.auth_service import (
    authenticate,
    make_reset_token,
    register_user,
    reset_password,
)


def register() -> None:
    @ui.page("/login")
    def login() -> None:
        if current_user() is not None:
            ui.navigate.to("/dashboard")
            return
        with ui.column().classes("w-full max-w-md mx-auto p-8 gap-3"):
            ui.label("Sign in to Hakken").classes("text-3xl font-bold")
            email = ui.input("Email").classes("w-full")
            password = ui.input("Password", password=True).classes("w-full")

            def submit() -> None:
                with SessionLocal() as session:
                    user = authenticate(session, email.value or "", password.value or "")
                    if user is None:
                        ui.notify("Email or password is not correct.", type="negative")
                        return
                    sign_in_user(user.id)
                ui.navigate.to("/dashboard")

            ui.button("Sign in", on_click=submit).props("color=primary").classes("w-full")
            ui.link("Create account", "/register")
            ui.link("Forgot password?", "/forgot-password")

    @ui.page("/register")
    def register_page() -> None:
        if current_user() is not None:
            ui.navigate.to("/dashboard")
            return
        with ui.column().classes("w-full max-w-md mx-auto p-8 gap-3"):
            ui.label("Create your account").classes("text-3xl font-bold")
            name = ui.input("Name").classes("w-full")
            email = ui.input("Email").classes("w-full")
            password = ui.input("Password (8+ characters)", password=True).classes("w-full")

            def submit() -> None:
                try:
                    with SessionLocal() as session:
                        user = register_user(
                            session,
                            email.value or "",
                            password.value or "",
                            name.value or "",
                        )
                        sign_in_user(user.id)
                except ValueError as exc:
                    ui.notify(str(exc), type="negative")
                    return
                ui.navigate.to("/dashboard")

            ui.button("Create account", on_click=submit).props("color=primary").classes("w-full")
            ui.link("I already have an account", "/login")

    @ui.page("/forgot-password")
    def forgot_password() -> None:
        with ui.column().classes("w-full max-w-md mx-auto p-8 gap-3"):
            ui.label("Password recovery").classes("text-3xl font-bold")
            ui.label(
                "Email delivery is not connected yet. Hakken creates a single-use reset link below."
            ).classes("text-sm text-amber-800")
            email = ui.input("Account email").classes("w-full")
            link_box = ui.column().classes("w-full")

            def submit() -> None:
                link_box.clear()
                with SessionLocal() as session:
                    user = session.scalars(
                        select(User).where(User.email == (email.value or "").strip().lower())
                    ).first()
                if user is None:
                    ui.notify("No account uses that email.", type="warning")
                    return
                token = make_reset_token(user.email)
                with link_box:
                    ui.label("Reset link (valid for 1 hour):").classes("text-sm")
                    ui.link(f"/reset-password/{token}", f"/reset-password/{token}").classes(
                        "text-xs break-all"
                    )

            ui.button("Create reset link", on_click=submit).props("color=primary")

    @ui.page("/reset-password")
    def reset_password_page() -> None:
        with ui.column().classes("w-full max-w-md mx-auto p-8 gap-3"):
            ui.label("Reset password").classes("text-3xl font-bold")
            ui.label("Open the reset link from the forgot password page.").classes("text-slate-500")

    @ui.page("/reset-password/{token}")
    def reset_password_with_token(token: str) -> None:
        with ui.column().classes("w-full max-w-md mx-auto p-8 gap-3"):
            ui.label("Choose a new password").classes("text-3xl font-bold")
            password = ui.input("New password (8+ characters)", password=True).classes("w-full")

            def submit() -> None:
                try:
                    with SessionLocal() as session:
                        reset_password(session, token, password.value or "")
                except ValueError as exc:
                    ui.notify(str(exc), type="negative")
                    return
                ui.notify("Password updated. You can sign in now.", type="positive")
                ui.navigate.to("/login")

            ui.button("Update password", on_click=submit).props("color=primary")
