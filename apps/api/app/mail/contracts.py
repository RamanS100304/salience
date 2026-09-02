"""The mail contract.

Zero framework imports, exactly like ``app/ai/contracts.py``. Services depend on
``Mailer``; the composition root decides which implementation satisfies it.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from pydantic import BaseModel, EmailStr, Field


class EmailMessage(BaseModel):
    """One outbound message.

    Both a plain-text and an HTML body are always supplied. Text-only clients
    exist, and a password-reset email that renders as a blank page is a support
    ticket.
    """

    to: EmailStr
    subject: str = Field(min_length=1, max_length=200)
    text_body: str = Field(min_length=1)
    html_body: str = Field(min_length=1)


@runtime_checkable
class Mailer(Protocol):
    """Delivers a message, or raises.

    Implementations must not swallow failures: the service layer decides whether
    a delivery failure is fatal (it is not, for a password reset — the response
    is 202 regardless, so the endpoint cannot be used to probe for accounts).
    """

    name: str

    async def send(self, message: EmailMessage) -> None: ...
