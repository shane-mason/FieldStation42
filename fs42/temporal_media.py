import calendar
import re
from datetime import date, datetime

from fs42.slot_reader import SlotReader

_HOUR_RANGE = re.compile(r"\s*(\d{1,2})\s*-\s*(\d{1,2})\s*")


def get_day_parts():
    # imported here because station_manager is heavy and not every caller needs it
    from fs42.station_manager import StationManager, DEFAULT_DAY_PARTS

    try:
        return StationManager().get_day_parts()
    except KeyError:
        return DEFAULT_DAY_PARTS


def date_match(name, today):
    """Rank a month, date or date range name for today, lowest first. None if it doesn't match anything"""
    if name.lower() == today.strftime("%B").lower():
        return (2, 0)

    if not SlotReader._date_key_matches(name, datetime.combine(today, datetime.min.time())):
        return None

    if " - " not in name:
        return (0, 0)

    try:
        start, end = (
            datetime.strptime(f"{today.year} {part.strip()}", "%Y %B %d").date()
            for part in name.split(" - ")
        )
    except ValueError:
        return None

    if start <= end:
        width = (end - start).days
    else:
        width = (date(today.year, 12, 31) - start).days + (end - date(today.year, 1, 1)).days + 1

    # Ranges shorter than the month override it; longer ones defer to it.
    month_days = calendar.monthrange(today.year, today.month)[1]
    return (1, width) if width < month_days else (3, width)


def is_date_name(name):
    name = name.strip()
    return name.lower() in {month.lower() for month in calendar.month_name[1:]} or SlotReader.is_date_key(name)


def _normalize(name):
    return name.strip().lower().replace(" ", "_")


def _named_day_part(name, day_parts):
    wanted = _normalize(name)
    return next((key for key in day_parts if _normalize(key) == wanted), None)


def _hour_range(name):
    match = _HOUR_RANGE.fullmatch(name)
    if not match:
        return None
    start, end = map(int, match.groups())
    return (start, end) if start <= 23 and end <= 23 else None


def is_named_daypart(name, day_parts):
    return _named_day_part(name, day_parts) is not None


def is_daypart_name(name, day_parts):
    return is_named_daypart(name, day_parts) or _hour_range(name) is not None


def is_temporal_name(name, day_parts):
    return is_date_name(name) or is_daypart_name(name, day_parts)


def is_matching_daypart(name, day_parts, now):
    hour = now.hour
    key = _named_day_part(name, day_parts)

    if key is not None:
        definition = day_parts[key]
        if isinstance(definition, (range, list, tuple)):
            # ranges may run past midnight, e.g. range(23, 26)
            return hour in definition or (hour + 24) in definition
        if not isinstance(definition, dict):
            return False
        start, end = definition["start_hour"], definition["end_hour"]
    else:
        hours = _hour_range(name)
        if hours is None:
            return False
        start, end = hours

    if start < end:
        return start <= hour < end
    return hour >= start or hour < end
