"""Email one-time codes. Development console delivery is never enabled in production."""
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import secrets
import smtplib
import ssl

from flask import current_app, has_request_context, request
from werkzeug.security import generate_password_hash

from app.models import User
from extensions import db


class EmailDeliveryUnavailable(Exception):
    pass


class OtpCooldown(Exception):
    def __init__(self, seconds):
        self.seconds = seconds


def send_job_otp(email, code, booking_id):
    """Deliver an arrival code without persisting its plaintext anywhere."""
    host = current_app.config.get("SMTP_HOST")
    sender = current_app.config.get("SMTP_SENDER")
    use_tls = current_app.config.get("SMTP_USE_TLS", True)
    use_ssl = current_app.config.get("SMTP_USE_SSL", False)
    console = not (host and sender)
    if console and not (current_app.debug or current_app.testing):
        raise EmailDeliveryUnavailable("SMTP must be configured outside development and test mode.")
    if not console and not (use_tls or use_ssl) and not (current_app.debug or current_app.testing):
        raise EmailDeliveryUnavailable("Production OTP delivery requires SMTP TLS or SSL.")
    if console:
        current_app.logger.warning("DEVELOPMENT ARRIVAL OTP for booking #%s, %s: %s", booking_id, email, code)
        return "console"
    message = EmailMessage()
    message["Subject"] = f"LocalMate arrival code for booking #{booking_id}"
    message["From"] = sender
    message["To"] = email
    message.set_content(f"Your 6-digit arrival code for booking #{booking_id} is {code}. It expires at the end of today.")
    try:
        port = int(current_app.config.get("SMTP_PORT", 587))
        connection = smtplib.SMTP_SSL(host, port, timeout=15, context=ssl.create_default_context()) if use_ssl else smtplib.SMTP(host, port, timeout=15)
        with connection as smtp:
            if use_tls and not use_ssl:
                smtp.starttls(context=ssl.create_default_context())
            username = current_app.config.get("SMTP_USER")
            if username:
                smtp.login(username, current_app.config.get("SMTP_PASSWORD") or "")
            smtp.send_message(message)
    except Exception as exc:
        current_app.logger.exception("Arrival OTP email delivery failed")
        raise EmailDeliveryUnavailable("Arrival code email could not be sent.") from exc
    return "email"


def issue_email_otp(user, enforce_cooldown=True):
    user = User.query.filter_by(id=user.id).with_for_update().one()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if enforce_cooldown and user.otp_last_sent_at:
        elapsed = (now - user.otp_last_sent_at).total_seconds()
        if elapsed < 60:
            raise OtpCooldown(max(1, int(60 - elapsed)))

    host = current_app.config.get("SMTP_HOST")
    sender = current_app.config.get("SMTP_SENDER")
    use_tls = current_app.config.get("SMTP_USE_TLS", True)
    use_ssl = current_app.config.get("SMTP_USE_SSL", False)
    console_delivery = not (host and sender)
    if console_delivery and not (current_app.debug or current_app.testing):
        raise EmailDeliveryUnavailable("SMTP must be configured outside development and test mode.")
    if not console_delivery and not (use_tls or use_ssl) and not (current_app.debug or current_app.testing):
        raise EmailDeliveryUnavailable("Production OTP delivery requires SMTP TLS or SSL.")

    code = f"{secrets.randbelow(1_000_000):06d}"
    if console_delivery:
        current_app.logger.warning("DEVELOPMENT OTP for %s: %s (expires in 10 minutes)", user.email, code)
    else:
        message = EmailMessage()
        message["Subject"] = "Your LocalMate verification code"
        message["From"] = sender
        message["To"] = user.email
        message.set_content(
            f"Your LocalMate verification code is {code}. It expires in 10 minutes. "
            "If you did not request it, you can ignore this email."
        )
        try:
            smtp_port = int(current_app.config.get("SMTP_PORT", 587))
            if use_ssl:
                smtp_connection = smtplib.SMTP_SSL(host, smtp_port, timeout=15,
                    context=ssl.create_default_context())
            else:
                smtp_connection = smtplib.SMTP(host, smtp_port, timeout=15)
            with smtp_connection as smtp:
                if use_tls and not use_ssl:
                    smtp.starttls(context=ssl.create_default_context())
                username = current_app.config.get("SMTP_USER")
                if username:
                    smtp.login(username, current_app.config.get("SMTP_PASSWORD") or "")
                smtp.send_message(message)
        except Exception as exc:
            current_app.logger.exception("OTP email delivery failed")
            raise EmailDeliveryUnavailable("OTP email could not be sent.") from exc

    user.otp_hash = generate_password_hash(f"{user.id}:{code}")
    user.otp_expires_at = now + timedelta(minutes=10)
    user.otp_attempts = 0
    user.otp_last_sent_at = now
    dev_codes = current_app.extensions.setdefault("dev_email_otp_codes", {})
    if (current_app.config.get("DEV_OTP_AUTOFILL", False) and
            (current_app.debug or current_app.testing) and has_request_context() and
            request.remote_addr == "127.0.0.1"):
        dev_codes[user.id] = {"code": code, "expires_at": user.otp_expires_at}
    else:
        dev_codes.pop(user.id, None)
    db.session.commit()
    return "console" if console_delivery else "email"
