"""Production mailer: real SMTP delivery."""

from __future__ import annotations

import smtplib
import ssl
from asyncio import to_thread
from email.message import EmailMessage as MimeMessage

from app.core.config import Settings
from app.core.exceptions import ExternalServiceError
from app.core.logging import get_logger
from app.mail.contracts import EmailMessage

logger = get_logger(__name__)


class SmtpMailer:
    """Sends over SMTP with STARTTLS.

    ``smtplib`` is synchronous, so the blocking call is pushed to a worker thread
    rather than stalling the event loop. Mail volume here is one message per
    password reset, so a thread per send is entirely adequate; if that ever
    changes, this class is the only thing that has to change.
    """

    name = "smtp"

    def __init__(self, settings: Settings) -> None:
        if not settings.SMTP_HOST:
            raise ValueError("SmtpMailer requires SMTP_HOST")
        self._host = settings.SMTP_HOST
        self._port = settings.SMTP_PORT
        self._user = settings.SMTP_USER
        self._password = settings.SMTP_PASSWORD
        self._from = settings.SMTP_FROM

    def _build(self, message: EmailMessage) -> MimeMessage:
        mime = MimeMessage()
        mime["From"] = self._from
        mime["To"] = message.to
        mime["Subject"] = message.subject
        mime.set_content(message.text_body)
        mime.add_alternative(message.html_body, subtype="html")
        return mime

    def _send_blocking(self, mime: MimeMessage) -> None:
        context = ssl.create_default_context()
        with smtplib.SMTP(self._host, self._port, timeout=15) as server:
            server.starttls(context=context)
            if self._user and self._password:
                server.login(self._user, self._password)
            server.send_message(mime)

    async def send(self, message: EmailMessage) -> None:
        try:
            await to_thread(self._send_blocking, self._build(message))
        except (smtplib.SMTPException, OSError) as exc:
            logger.error("email_delivery_failed", to=message.to, error=str(exc))
            raise ExternalServiceError("Could not deliver the email.") from exc

        logger.info("email_sent", to=message.to, subject=message.subject)
