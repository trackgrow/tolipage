import hashlib
import os
import requests
import smtplib
from datetime import timedelta
from email.message import EmailMessage

from flask import (
    current_app, flash, redirect, render_template, request, url_for
)
from flask_login import current_user, login_user
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app import app, db, User, safe_next_url, base_url


# 30-day persistent login
app.config["REMEMBER_COOKIE_DURATION"] = timedelta(days=30)
app.config["REMEMBER_COOKIE_HTTPONLY"] = True
app.config["REMEMBER_COOKIE_SAMESITE"] = "Lax"
app.config["REMEMBER_COOKIE_SECURE"] = (
    os.environ.get("COOKIE_SECURE", "true").lower() == "true"
)

RESET_SALT = "tolipage-password-reset-v1"
RESET_MAX_AGE = 3600


def serializer():
    return URLSafeTimedSerializer(
        app.config["SECRET_KEY"],
        salt=RESET_SALT
    )


def fingerprint(user):
    return hashlib.sha256(user.password_hash.encode()).hexdigest()[:16]


def send_reset_email(user, reset_url):
    api_key = os.environ.get("BREVO_API_KEY", "")
    if api_key:
        requests.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": api_key},
            json={"sender": {"email": os.environ["MAIL_DEFAULT_SENDER"]},
                  "to": [{"email": user.email}],
                  "subject": "Reset your Tolipage password",
                  "textContent": f"Open this link within one hour:\n{reset_url}"},
            timeout=20,
        ).raise_for_status()
        return
    host = os.environ.get("MAIL_SERVER", "smtp.gmail.com")
    port = int(os.environ.get("MAIL_PORT", "587"))
    username = os.environ.get("MAIL_USERNAME", "")
    password = os.environ.get("MAIL_PASSWORD", "")
    sender = os.environ.get("MAIL_DEFAULT_SENDER", username)

    if not username or not password or not sender:
        raise RuntimeError("SMTP settings are missing.")

    msg = EmailMessage()
    msg["Subject"] = "Reset your Tolipage password"
    msg["From"] = sender
    msg["To"] = user.email
    msg.set_content(
        "We received a request to reset your Tolipage password.\n\n"
        "Open this link within one hour:\n"
        f"{reset_url}\n\n"
        "If you did not request this, ignore this email."
    )

    with smtplib.SMTP(host, port, timeout=20) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(username, password)
        server.send_message(msg)


def register_fixed():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or len(name) > 100 or not email or len(email) > 180:
            flash("Please enter valid account details.", "error")
            return render_template("auth.html", mode="register")

        if len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
            return render_template("auth.html", mode="register")

        existing = User.query.filter(
            func.lower(User.email) == email
        ).first()

        if existing:
            flash("This email already has an account. Please log in.", "error")
            return render_template("auth.html", mode="register")

        user = User(name=name, email=email)
        user.set_password(password)
        db.session.add(user)

        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("This email already has an account. Please log in.", "error")
            return render_template("auth.html", mode="register")

        login_user(user, remember=True, duration=timedelta(days=30))
        return redirect(url_for("dashboard"))

    return render_template("auth.html", mode="register")


def login_fixed():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter(
            func.lower(User.email) == email
        ).first()

        if user and user.check_password(password):
            login_user(user, remember=True, duration=timedelta(days=30))
            return redirect(
                safe_next_url(request.args.get("next"))
                or url_for("dashboard")
            )

        flash("Email or password is incorrect.", "error")

    return render_template("auth.html", mode="login")


# Replace existing login and registration handlers.
app.view_functions["register"] = register_fixed
app.view_functions["login"] = login_fixed


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()

        user = User.query.filter(
            func.lower(User.email) == email
        ).first() if email else None

        if user:
            try:
                token = serializer().dumps({
                    "user_id": user.id,
                    "email": user.email,
                    "pw": fingerprint(user)
                })

                reset_url = (
                    base_url()
                    + url_for("reset_password", token=token)
                )

                send_reset_email(user, reset_url)

            except Exception:
                current_app.logger.exception(
                    "Password reset email could not be sent."
                )

        flash(
            "If an account exists, a password reset link will be sent.",
            "success"
        )
        return redirect(url_for("forgot_password"))

    return render_template("forgot_password.html")


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    try:
        data = serializer().loads(token, max_age=RESET_MAX_AGE)
        user = db.session.get(User, int(data["user_id"]))

        if not user or user.email.lower() != data["email"].lower() or data["pw"] != fingerprint(user):
            raise BadSignature("Invalid account")

    except SignatureExpired:
        flash("Reset link expired. Please request a new link.", "error")
        return redirect(url_for("forgot_password"))

    except (BadSignature, KeyError, ValueError, TypeError):
        flash("Invalid reset link. Please request a new one.", "error")
        return redirect(url_for("forgot_password"))

    if request.method == "POST":
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        if len(password) < 8:
            flash("Password must have at least 8 characters.", "error")

        elif password != confirm:
            flash("Passwords do not match.", "error")

        else:
            user.set_password(password)
            db.session.commit()

            flash("Password updated. Please log in.", "success")
            return redirect(url_for("login"))

    return render_template("reset_password.html", token=token)
      
