"""Calendar rules shared by wiki compilation and retrospective exports."""
from datetime import datetime
from zoneinfo import ZoneInfo


def saved_timezone(db):
    from .profile import load_profile
    profile = load_profile(db)
    return profile['timezone'] if profile else 'UTC'


def local_datetime(value, timezone, *, allow_date=False):
    """Convert aware source timestamps; date-only fixtures are already local dates.

    Naive timestamps are excluded rather than interpreted in the host timezone.
    Never substitute updated_at for the creation/first-message timestamp.
    """
    try:
        value = str(value or '')
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            if allow_date and len(value) == 10:
                return parsed.replace(tzinfo=ZoneInfo(timezone))
            return None
        return parsed.astimezone(ZoneInfo(timezone))
    except ValueError:
        return None
