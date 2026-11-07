from datetime import datetime, timezone

from rest_framework.exceptions import ValidationError


def ms_param(value: str) -> datetime:
    """A query parameter holding epoch milliseconds."""
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc)
    except (ValueError, OverflowError, OSError) as exc:
        raise ValidationError("Enter the date range as epoch milliseconds.") from exc
