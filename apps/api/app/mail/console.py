"""Development mailer: writes the message to the log instead of sending it."""

from __future__ import annotations

from app.core.logging import get_logger
from app.mail.contracts import EmailMessage

logger = get_logger(__name__)


class ConsoleMailer:
    """Logs the message, including any link it contains.

    This is the correct default for a machine with no mail server. It is not a
    stub: the full body is written, so a developer can copy the reset link
    straight out of the terminal and complete the flow end to end.

    ``config.py`` refuses to start in production with this selected, so it cannot
    be left on by accident where it would silently discard real mail.
    """

    name = "console"

    async def send(self, message: EmailMessage) -> None:
        logger.info(
            "email_not_sent_console_mailer",
            to=message.to,
            subject=message.subject,
            body=message.text_body,
        )
