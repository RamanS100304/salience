"""Demo dataset.

Creates one account per role so RBAC can be exercised the moment the stack is
running, without anyone hand-crafting a row in psql.

Two properties make this safe to run repeatedly:

* **Idempotent.** Existing accounts are left alone. Re-running never overwrites a
  password someone has changed.
* **Refused in production.** Seeding well-known credentials into a deployed
  environment is how demo accounts become an incident, so the script exits
  rather than trusting the operator to remember.

    python -m app.db.seed
"""

from __future__ import annotations

import asyncio
import os
import sys
from dataclasses import dataclass

from app.core.config import get_settings
from app.core.database import dispose_engine, get_sessionmaker
from app.core.logging import configure_logging, get_logger
from app.core.permissions import Role
from app.core.security import hash_password
from app.models.user import User
from app.models.user_settings import UserSettings
from app.repositories.user_repository import UserRepository

logger = get_logger(__name__)

#: Overridable, so a shared demo environment need not use the published value.
DEFAULT_PASSWORD = os.environ.get("SEED_PASSWORD", "Salience-Demo-2026!")

#: RFC 2606 reserves example.com for documentation, so these addresses are
#: syntactically valid and cannot reach a real mailbox. A plausible-looking
#: domain here would risk emailing a stranger the moment SMTP is configured.


@dataclass(frozen=True, slots=True)
class DemoAccount:
    email: str
    full_name: str
    role: Role


DEMO_ACCOUNTS: tuple[DemoAccount, ...] = (
    DemoAccount("admin@salience.example.com", "Ada Admin", Role.ADMIN),
    DemoAccount("researcher@salience.example.com", "Rita Researcher", Role.RESEARCHER),
    DemoAccount("reviewer@salience.example.com", "Ravi Reviewer", Role.REVIEWER),
)


async def seed() -> int:
    settings = get_settings()
    configure_logging(settings)

    if settings.is_production:
        print("Refusing to seed demo accounts in production.", file=sys.stderr)
        return 1

    created: list[str] = []
    skipped: list[str] = []

    session_factory = get_sessionmaker()
    async with session_factory() as session:
        users = UserRepository(session)

        for account in DEMO_ACCOUNTS:
            if await users.email_exists(account.email):
                skipped.append(account.email)
                continue

            user = User(
                email=account.email,
                full_name=account.full_name,
                password_hash=hash_password(DEFAULT_PASSWORD),
                role=account.role,
                is_active=True,
            )
            user.settings = UserSettings()
            await users.add(user)
            created.append(account.email)

        await session.commit()

    await dispose_engine()

    print()
    print("Salience demo accounts")
    print("=" * 62)
    for account in DEMO_ACCOUNTS:
        state = "created" if account.email in created else "already existed"
        print(f"  {account.role.value:<11} {account.email:<36} {state}")
    print("=" * 62)
    # Printed on every run, not only when something was created. A re-run that
    # skips every account is exactly when someone has forgotten the password,
    # and a seed script that withholds it at that moment is useless.
    print(f"  password: {DEFAULT_PASSWORD}")
    if skipped:
        print("  Accounts marked 'already existed' keep the password they were")
        print("  created with - the one above, unless it has since been changed.")
    print("  Change it, or set SEED_PASSWORD, before sharing this environment.")
    print()

    logger.info("seed_completed", created=len(created), skipped=len(skipped))
    return 0


def main() -> None:
    raise SystemExit(asyncio.run(seed()))


if __name__ == "__main__":
    main()
