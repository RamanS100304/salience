"""Demo dataset.

Creates one account per role so RBAC can be exercised the moment the stack is
running, without anyone hand-crafting a row in psql.

Two properties make this safe to run repeatedly:

* **Idempotent.** Existing accounts are left alone. Re-running never overwrites a
  password someone has changed.
* **Refused in production.** Seeding well-known credentials into a deployed
  environment is how demo accounts become an incident, so the script exits
  rather than trusting the operator to remember.

    python -m app.db.seed           # the three accounts
    python -m app.db.seed --demo    # and the demo dataset (M6, app/db/demo.py)

``--demo`` adds three subjects and twelve conversations over twelve weeks,
owned by the seeded Researcher and analysed through the configured provider,
so the dashboard has something to draw. It is idempotent in the same way.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass

from app.core.config import get_settings
from app.core.database import dispose_engine, get_sessionmaker
from app.core.logging import configure_logging, get_logger
from app.core.permissions import Role
from app.core.security import hash_password
from app.db.demo import DEMO_OWNER_EMAIL, DemoState, demo_state, seed_demo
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


async def seed(*, demo: bool = False) -> int:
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

        owner = await users.get_by_email(DEMO_OWNER_EMAIL)
        state = await demo_state(session, owner.id) if demo and owner is not None else None

    demo_analysed = 0
    if state is DemoState.PARTIAL:
        print(
            "The demo dataset is only partly there: a previous run stopped part-way.\n"
            f"Delete the subjects 'Demo A', 'Demo B' and 'Demo C' ({DEMO_OWNER_EMAIL}) "
            "in the app, then run this again.",
            file=sys.stderr,
        )
        await dispose_engine()
        return 1
    if state is DemoState.ABSENT and owner is not None:
        print("Writing the demo dataset; every subject turn is analysed, which takes a while.")
        demo_analysed = await seed_demo(session_factory, owner.id, settings)

    await dispose_engine()

    print()
    print("Salience demo accounts")
    print("=" * 62)
    for account in DEMO_ACCOUNTS:
        outcome = "created" if account.email in created else "already existed"
        print(f"  {account.role.value:<11} {account.email:<36} {outcome}")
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

    if state is DemoState.ABSENT:
        print(f"  demo dataset: written, {demo_analysed} turns analysed")
        print()
    elif state is DemoState.COMPLETE:
        print(f"  demo dataset: already present for {DEMO_OWNER_EMAIL}, left alone")
        print()

    logger.info(
        "seed_completed",
        created=len(created),
        skipped=len(skipped),
        demo="written"
        if state is DemoState.ABSENT
        else (state.value if state else "not requested"),
    )
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m app.db.seed", description=__doc__.split("\n")[0]
    )
    parser.add_argument(
        "--demo", action="store_true", help="also write the demo dataset (app/db/demo.py)"
    )
    raise SystemExit(asyncio.run(seed(demo=parser.parse_args().demo)))


if __name__ == "__main__":
    main()
