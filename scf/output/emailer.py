"""Optional SMTP email delivery of the full markdown briefing."""

from __future__ import annotations

import smtplib
from email.mime.text import MIMEText

from ..failures import note_failure


def send(settings, subject: str, body_md: str) -> bool:
    if not (settings.smtp_host and settings.email_to):
        return False
    try:
        msg = MIMEText(body_md, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = settings.smtp_user or "scf-command"
        msg["To"] = settings.email_to
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as s:
            s.starttls()
            if settings.smtp_user:
                s.login(settings.smtp_user, settings.smtp_pass)
            s.sendmail(msg["From"], [settings.email_to], msg.as_string())
        return True
    except Exception as e:
        note_failure("SMTP", str(e))
        return False
