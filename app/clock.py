"""Shared Berlin clock for all features.

Features must never call datetime.now() directly. Endpoints take the current
time with Depends(now) and pass that one value to business functions, so every
check in a request uses the same instant and tests can fix the time with
app.dependency_overrides[now].
"""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")


def to_berlin_naive(moment: datetime) -> datetime:
    """Convert a timezone-aware datetime to Berlin local time without a timezone.

    Naive datetimes are rejected, because Python would treat them as the host
    machine's local time and the result would depend on where the code runs.
    """
    if moment.tzinfo is None:
        raise ValueError("moment must have a timezone")
    return moment.astimezone(BERLIN).replace(tzinfo=None)


def now() -> datetime:
    """Return the current Berlin local time without a timezone.

    Use as a FastAPI dependency: Depends(now). Never call datetime.now() in features.
    """
    return to_berlin_naive(datetime.now(timezone.utc))
