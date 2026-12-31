"""Remove `sessions` rows that ended long ago. OFF by default; nothing schedules it.

    python -m app.services.session_purge            # dry run: counts, deletes nothing
    python -m app.services.session_purge --apply    # deletes, only when switched on

Two environment variables, read when the command runs (kept here and not in
`app.config.Settings` for the reason `refresh_grace` gives):

- `SESSION_PURGE_ENABLED`: `--apply` is refused unless this is `true`. The dry
  run is always allowed.
- `SESSION_PURGE_AFTER_DAYS`: how long an ended session is kept, 90 by default.

WHICH ROWS. A session is removable once its `expires_at`, and its `revoked_at`
if it has one, are both older than that term. Never on a revocation alone: a
row can be revoked while its refresh token has days left, and the bulk
revocations (`UPDATE … SET revoked = true`) write nothing to Redis, so until
`expires_at` that row is the record that refuses the token.

REUSE DETECTION needs the row while a refresh token of its family can still be
presented. `expires_at` is the expiry of the newest one, so from then on every
token of the family fails its own `exp` before any lookup. A term shorter than
one full token lifetime is refused, which leaves that much margin.

WHY 90 DAYS. Nothing in the sign-in path needs an ended row. What reads it is
«recent activity» on the account page, a person's data export and whoever looks
into a sign-in its owner does not recognise. A quarter leaves room for that
without keeping addresses and browsers indefinitely.

Prints counts only, never a row.
"""

import argparse
import asyncio
import os
import sys
from datetime import datetime, timedelta
from typing import Any, List, Optional

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Session
from app.services.token_revocation import access_token_ttl, refresh_token_ttl

DEFAULT_PURGE_AFTER_DAYS = 90


class PurgeRefused(Exception):
    """The purge is switched off, or its settings make no sense. Nothing was deleted."""


def purge_enabled() -> bool:
    return os.getenv("SESSION_PURGE_ENABLED", "false").strip().lower() == "true"


def purge_after() -> timedelta:
    """How long an ended session is kept. Refuses a term reuse detection could notice."""
    raw = os.getenv("SESSION_PURGE_AFTER_DAYS", str(DEFAULT_PURGE_AFTER_DAYS))
    try:
        term = timedelta(days=int(raw))
    except (ValueError, OverflowError) as error:
        raise PurgeRefused("SESSION_PURGE_AFTER_DAYS is not a usable number of days") from error
    shortest = timedelta(seconds=max(refresh_token_ttl(), access_token_ttl()))
    if term < shortest:
        raise PurgeRefused(
            f"SESSION_PURGE_AFTER_DAYS is shorter than a token's lifetime ({shortest})"
        )
    return term


def ended_before(cutoff: datetime) -> Any:
    """SQL condition: sessions that expired, and were not revoked later, before `cutoff`."""
    return and_(
        Session.expires_at < cutoff,
        or_(Session.revoked_at.is_(None), Session.revoked_at < cutoff),
    )


async def purge_ended_sessions(db: AsyncSession, *, apply: bool = False) -> int:
    """Count the removable sessions or, with `apply`, delete them in one transaction."""
    if apply and not purge_enabled():
        raise PurgeRefused("the session purge is switched off (SESSION_PURGE_ENABLED)")
    # Naive UTC, like every datetime Janua stores.
    removable = ended_before(datetime.utcnow() - purge_after())
    if not apply:
        return await db.scalar(select(func.count()).select_from(Session).where(removable)) or 0
    result = await db.execute(
        delete(Session).where(removable).execution_options(synchronize_session=False)
    )
    await db.commit()
    return result.rowcount


async def _run(apply: bool) -> int:
    from app.database import AsyncSessionLocal, engine

    try:
        async with AsyncSessionLocal() as db:
            return await purge_ended_sessions(db, apply=apply)
    finally:
        await engine.dispose()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Remove sessions that ended long ago.")
    parser.add_argument("--apply", action="store_true", help="delete (default: only count)")
    apply = parser.parse_args(argv).apply
    try:
        count = asyncio.run(_run(apply))
    except PurgeRefused as refusal:
        print(f"nothing deleted: {refusal}", file=sys.stderr)
        return 2
    print(f"{'deleted' if apply else 'dry run, would delete'}: {count} ended sessions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
