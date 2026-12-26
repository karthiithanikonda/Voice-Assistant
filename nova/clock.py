"""Times and dates in plain English: 'in 20 minutes', 'tomorrow at 9 am', '15 August 2027'."""

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, available_timezones

from .text import digits

PLACES = {
    "usa": "America/New_York", "united states": "America/New_York", "america": "America/New_York", "washington": "America/New_York",
    "california": "America/Los_Angeles", "san francisco": "America/Los_Angeles", "texas": "America/Chicago", "uk": "Europe/London",
    "england": "Europe/London", "united kingdom": "Europe/London", "uae": "Asia/Dubai", "japan": "Asia/Tokyo", "china": "Asia/Shanghai",
    "beijing": "Asia/Shanghai", "australia": "Australia/Sydney", "france": "Europe/Paris", "germany": "Europe/Berlin", "canada": "America/Toronto",
    "russia": "Europe/Moscow", "saudi arabia": "Asia/Riyadh", "pakistan": "Asia/Karachi", "sri lanka": "Asia/Colombo", "nepal": "Asia/Kathmandu",
    "bangladesh": "Asia/Dhaka", "south korea": "Asia/Seoul", "italy": "Europe/Rome", "spain": "Europe/Madrid", "india": "Asia/Kolkata",
    "delhi": "Asia/Kolkata", "mumbai": "Asia/Kolkata", "hyderabad": "Asia/Kolkata", "guntur": "Asia/Kolkata", "chennai": "Asia/Kolkata",
    "bangalore": "Asia/Kolkata", "vijayawada": "Asia/Kolkata", "new zealand": "Pacific/Auckland", "brazil": "America/Sao_Paulo",
}  # fmt: skip
SPAN = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600, "day": 86400, "week": 604800}
MONTHS = "january february march april may june july august september october november december".split()
DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


def zone(place: str) -> tuple[str, ZoneInfo] | None:
    place = place.lower().strip(" ?.")
    if place in PLACES:
        return place.title() if len(place) > 3 else place.upper(), ZoneInfo(PLACES[place])
    wanted = place.replace(" ", "_")
    for name in available_timezones():
        if name.lower().rsplit("/", 1)[-1] == wanted and "/" in name:
            return place.title(), ZoneInfo(name)
    return None


def clock(moment: datetime) -> str:
    return moment.strftime("%I:%M %p").lstrip("0")


def day(moment: date) -> str:
    return f"{moment.strftime('%A')}, {moment.day} {moment.strftime('%B %Y')}"


def span(text: str) -> tuple[int, str] | None:
    """'1 hour and 20 minutes' as seconds, with the words that were matched."""
    text = re.sub(r"\bhalf an hour\b", "30 minutes", digits(text), flags=re.I)
    text = re.sub(r"\ban? (hour|minute|day|week)\b", r"1 \1", text, flags=re.I)
    pattern = r"(\d+(?:\.\d+)?)\s*-?\s*(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?)\b"
    found = re.search(rf"{pattern}(?:(?:\s+and\s+|\s*,?\s*){pattern})?(?:\s+and a half)?", text, re.I)
    if not found:
        return None
    pairs = re.findall(pattern, found[0], re.I)
    seconds = sum(float(count) * SPAN[unit.lower().rstrip("s")] for count, unit in pairs)
    if found[0].endswith("and a half"):
        seconds += SPAN[pairs[-1][1].lower().rstrip("s")] / 2
    return round(seconds), found[0]


def spoken_span(seconds: int) -> str:
    parts = []
    for name, size in (("day", 86400), ("hour", 3600), ("minute", 60), ("second", 1)):
        count, seconds = divmod(seconds, size)
        if count:
            parts.append(f"{count} {name}{'s' if count > 1 else ''}")
    return " and ".join(parts[:2]) or "0 seconds"


def when(text: str, now: datetime) -> tuple[datetime, str] | None:
    """Find a moment in the text. Returns it with the text that is left."""
    text = digits(re.sub(r"\b([ap])\.?\s?m\b\.?", r"\1m", text, flags=re.I))
    if (inside := re.search(r"\b(?:in|after)\s+(?=\d|an?\b|half)", text, re.I)) and (length := span(text[inside.end() :])):
        rest = re.sub(r"\b(?:in|after)\s+(?:half an hour|an? \w+|[\d.]+\s*\w+(?:\s+and\s+(?:a half|[\d.]+\s*\w+))?)", " ", text, count=1, flags=re.I)
        return now + timedelta(seconds=length[0]), _squeeze(rest)
    base, said_day = now, False
    if found := re.search(rf"\b(?:on |this |next )?(today|tomorrow|tonight|{'|'.join(DAYS)})\b", text, re.I):
        word = found[1].lower()
        ahead = 1 if word == "tomorrow" else 0 if word in ("today", "tonight") else (DAYS.index(word) - now.weekday()) % 7 or 7
        base, said_day = now + timedelta(days=ahead), True
        text = text.replace(found[0], " tonight " if word == "tonight" else " ", 1)
    elif (dated := a_date(text, now.date())) and (found := DATE.search(text)):
        base, said_day = datetime.combine(dated, now.time()), True
        text = re.sub(r"\bon\s*$", "", text[: found.start()]) + " " + text[found.end() :]
    night = bool(re.search(r"\btonight\b|\b(?:in the |at )(?:evening|night|afternoon)\b", text, re.I))
    morning = bool(re.search(r"\bin the morning\b", text, re.I))
    text = re.sub(r"\btonight\b|\b(?:in the |at )(?:evening|night|afternoon|morning)\b", " ", text, flags=re.I)
    if re.search(r"\b(?:at )?(?:noon|midday)\b", text, re.I):
        hour, minute, half = 12, 0, "pm"
        text = re.sub(r"\b(?:at )?(?:noon|midday)\b", " ", text, flags=re.I)
    elif found := re.search(
        r"\b(?:(?:at|by|for)\s+)(\d{1,2})(?:[:. ](\d{2}))?\s*(am|pm|o'?clock)?(?!\d|\s*(?:minutes?|hours?))|\b(\d{1,2})(?:[:. ](\d{2}))?\s*(am|pm|o'?clock)\b",
        text, re.I,
    ):  # fmt: skip
        hour, minute, half = int(found[1] or found[4]), int(found[2] or found[5] or 0), (found[3] or found[6] or "").lower()
        text = text.replace(found[0], " ", 1)
    elif said_day:
        hour, minute, half = (20, 0, "") if night else (9, 0, "")
    else:
        return None
    if hour > 23 or minute > 59:
        return None
    if half == "pm" and hour < 12 or night and hour < 12 and half != "am":
        hour += 12
    elif half == "am" and hour == 12:
        hour = 0
    moment = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if moment <= now and not said_day:
        # "at 6" said in the afternoon means this evening, not tomorrow morning.
        if half not in ("am", "pm") and not morning and hour < 12 and moment + timedelta(hours=12) > now:
            moment += timedelta(hours=12)
        else:
            moment += timedelta(days=1)
    return moment, _squeeze(text)


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip(" ,.")


DATE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({'|'.join(MONTHS)})(?:,?\s+(\d{{4}}))?\b|\b({'|'.join(MONTHS)})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b", re.I)
FESTIVALS = {"new year": (1, 1), "republic day": (26, 1), "independence day": (15, 8), "gandhi jayanti": (2, 10), "christmas": (25, 12), "sankranti": (14, 1), "teachers day": (5, 9), "children's day": (14, 11)}


def a_date(text: str, today: date) -> date | None:
    """A named day. Without a year, the next one that has not passed."""
    found = DATE.search(text)
    if found:
        number, month = int(found[1] or found[5]), MONTHS.index((found[2] or found[4]).lower()) + 1
        year = found[3] or found[6]
    else:
        match = next((day for name, day in FESTIVALS.items() if name in text.lower()), None)
        if not match:
            return None
        (number, month), year = match, None
    try:
        if year:
            return date(int(year), month, number)
        this_year = date(today.year, month, number)
        return this_year if this_year >= today else date(today.year + 1, month, number)
    except ValueError:
        return None
