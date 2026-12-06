from datetime import datetime, timezone
from typing import Optional


def utc_now() -> datetime:
    """Return current UTC datetime (naive UTC for consistent SQLite storage/comparison)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def parse_datetime(value) -> Optional[datetime]:
    """Parse ISO string or datetime object into aware UTC datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    if isinstance(value, str):
        try:
            clean = value.strip().replace(" ", "T")
            if clean.endswith("Z"):
                clean = clean[:-1] + "+00:00"
            dt = datetime.fromisoformat(clean)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except Exception:
            return None
    return None


def to_iso(value) -> Optional[str]:
    """Convert datetime or string to ISO-8601 string."""
    dt = parse_datetime(value)
    return dt.isoformat() if dt else None


def format_relative_time(dt_value, stale_hours: float = 6.0) -> dict:
    """Compute freshness status, hours elapsed, and human-readable label."""
    dt = parse_datetime(dt_value)
    if not dt:
        return {
            "is_stale": True,
            "hours_ago": None,
            "time_label": "Never updated",
        }

    now = datetime.now(timezone.utc)
    delta_secs = max(0.0, (now - dt).total_seconds())
    hours_ago = delta_secs / 3600.0

    if delta_secs < 60:
        label = "Just now"
    elif delta_secs < 3600:
        mins = int(delta_secs / 60)
        label = f"{mins} min{'s' if mins > 1 else ''} ago"
    elif hours_ago < 24:
        hrs = int(hours_ago)
        label = f"{hrs} hour{'s' if hrs > 1 else ''} ago"
    else:
        days = int(hours_ago / 24)
        label = f"{days} day{'s' if days > 1 else ''} ago"

    return {
        "is_stale": hours_ago > stale_hours,
        "hours_ago": round(hours_ago, 2),
        "time_label": label,
    }
