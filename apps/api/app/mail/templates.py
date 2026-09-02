"""Outbound message bodies.

Built in Python rather than Jinja because there are two of them and they are
short. When the set grows past a handful, they move to
``app/mail/templates/*.html.j2`` alongside the report templates.
"""

from __future__ import annotations

from app.core.constants import APP_NAME
from app.mail.contracts import EmailMessage

_SIGNATURE = f"— The {APP_NAME} platform"


def password_reset(
    *, to: str, full_name: str, reset_url: str, expires_minutes: int
) -> EmailMessage:
    """The password-reset message.

    States the expiry explicitly, and says plainly what to do if the request was
    not theirs — the two things a recipient actually needs to know.
    """
    text = f"""Hello {full_name},

Someone asked to reset the password for your {APP_NAME} account.

Reset it here:
{reset_url}

This link works once and expires in {expires_minutes} minutes.

If this wasn't you, no action is needed — your password has not changed, and the
link above is useless without access to this mailbox.

{_SIGNATURE}
"""

    html = f"""<!doctype html>
<html>
  <body style="margin:0;padding:24px;background:#09090b;color:#fafafa;font-family:ui-sans-serif,system-ui,sans-serif;">
    <div style="max-width:480px;margin:0 auto;background:#111113;border:1px solid #27272a;border-radius:12px;padding:32px;">
      <h1 style="margin:0 0 16px;font-size:20px;font-weight:600;">Reset your password</h1>
      <p style="margin:0 0 16px;line-height:1.6;color:#a1a1aa;">Hello {full_name}, someone asked to reset the password for your {APP_NAME} account.</p>
      <p style="margin:0 0 24px;">
        <a href="{reset_url}" style="display:inline-block;background:#6366f1;color:#ffffff;text-decoration:none;padding:10px 20px;border-radius:8px;font-weight:500;">Reset password</a>
      </p>
      <p style="margin:0 0 16px;line-height:1.6;color:#a1a1aa;font-size:14px;">This link works once and expires in {expires_minutes} minutes.</p>
      <p style="margin:0;line-height:1.6;color:#71717a;font-size:14px;">If this wasn't you, no action is needed. Your password has not changed.</p>
    </div>
  </body>
</html>
"""
    return EmailMessage(
        to=to,
        subject=f"Reset your {APP_NAME} password",
        text_body=text,
        html_body=html,
    )


def password_changed(*, to: str, full_name: str) -> EmailMessage:
    """Sent after any successful password change.

    A notification the user did not ask for is the only way they find out about a
    change they did not make, so this is sent on every path — reset and
    self-service change alike.
    """
    text = f"""Hello {full_name},

The password on your {APP_NAME} account was just changed, and every other signed-in
session was signed out.

If this wasn't you, reset your password immediately and tell your administrator.

{_SIGNATURE}
"""
    html = f"""<!doctype html>
<html>
  <body style="margin:0;padding:24px;background:#09090b;color:#fafafa;font-family:ui-sans-serif,system-ui,sans-serif;">
    <div style="max-width:480px;margin:0 auto;background:#111113;border:1px solid #27272a;border-radius:12px;padding:32px;">
      <h1 style="margin:0 0 16px;font-size:20px;font-weight:600;">Your password was changed</h1>
      <p style="margin:0 0 16px;line-height:1.6;color:#a1a1aa;">Hello {full_name}, the password on your {APP_NAME} account was just changed, and every other signed-in session was signed out.</p>
      <p style="margin:0;line-height:1.6;color:#71717a;font-size:14px;">If this wasn't you, reset your password immediately and tell your administrator.</p>
    </div>
  </body>
</html>
"""
    return EmailMessage(
        to=to,
        subject=f"Your {APP_NAME} password was changed",
        text_body=text,
        html_body=html,
    )
