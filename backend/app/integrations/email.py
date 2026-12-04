"""Configured SMTP adapter; no clinical information is included in account messages."""

import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import quote

from app.core.config import get_settings
from app.integrations.providers import ProviderUnavailable


def send_action(email, purpose, token):
    cfg = get_settings()
    if purpose not in {"verify", "reset"} or not cfg.smtp_host or cfg.mail_mode != "smtp":
        raise ProviderUnavailable("Configured SMTP delivery is unavailable")
    message = EmailMessage()
    message["From"] = cfg.mail_from
    message["To"] = email
    message["Subject"] = (
        "BetterHealth account verification"
        if purpose == "verify"
        else "BetterHealth account recovery"
    )
    message.set_content(
        "Continue your requested account action: "
        + cfg.public_url.rstrip("/")
        + "/login#purpose="
        + purpose
        + "&token="
        + quote(token, safe="")
        + "\nIf you did not request this, disregard this message."
    )
    try:
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if cfg.smtp_user:
                smtp.login(cfg.smtp_user, cfg.smtp_password)
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException):
        raise ProviderUnavailable("SMTP delivery unavailable") from None
    return {"delivery": "smtp"}
