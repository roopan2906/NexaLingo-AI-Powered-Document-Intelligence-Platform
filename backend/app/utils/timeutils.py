from datetime import datetime, timezone


def utcnow() -> datetime:
    """Naive UTC timestamp (stored consistently across SQLite/PostgreSQL)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
