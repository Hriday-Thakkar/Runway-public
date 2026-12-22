"""Date resolver: recomputes a due date from the words of an announcement, in code.

The model's `new_datetime_guess` is only a guess. The verifier acts on a date only when this module
can rebuild the same date and time from `date_text` alone (plus the announcement's `posted_at` and,
for a date change, the assessment's current due date). Anything this module does not understand is
an error, never a best guess: an unreadable date becomes a question for the student.

Pure functions, no I/O, no dependencies beyond the standard library. All datetimes are naive local
times of the student's timezone (DST is not modelled: we only ever add whole days, or whole hours
to a naive datetime).

    resolve_date_text(text, posted_at, old_due=None) -> Resolution
    parse_guess(text) -> datetime | None

Supported (case-insensitive, HTML tags and entities removed first):
- explicit dates: "December 11", "Dec. 11th", "11 December", "15 December 2026", "12/11", "12-11",
  "12/11/26", "2026-12-11", "2026-12-11 17:00", optionally with a weekday ("Friday, December
  11", "Fri 12-11"); a weekday that does not match the date is an error.
- relative dates, resolved from `posted_at`: "today", "tonight", "tomorrow", "the day after
  tomorrow", "this Friday", "next Wednesday", "Wednesday of next week", "next week Wednesday",
  "Thursday this week", a bare weekday ("Thursday"), "one week from today", "a week from Monday",
  "two weeks from tomorrow", "in 3 days", "5 days from now".
- shifts of the current due date (date changes only): "extended by 24 hours", "pushed back a week",
  "moved back by 2 days", "a day later", "one week earlier".
- times: "11:00 am", "11am", "7:15 p.m.", "23:59", "07:45", "noon", "same time" / "usual time"
  (keep the old time of day). A date change with no time at all
  keeps the old time of day.
- old-date phrases are ignored when reading the new date: "instead of Friday", "rather than ...",
  "(was Wednesday)", "from Wednesday Dec 9 to Friday, December 11".

Deliberately unsupported (error): "next Wednesday" when it could mean this week or next week, a
bare weekday equal to the posting day, machine-format "2026-12-01T08:00" (the shape of injected
fake output, never how an instructor writes), "this Monday" when Monday has passed, two different
dates or times in the same phrase, "at 5" without am/pm, "11:59" without am/pm, "midnight" (it
means 00:00 or the end of the day; the real model reads it all three ways), "end of day", "after
the break", ordinal weeks ("week 14"), and text longer than `MAX_DATE_TEXT_CHARS`.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

MAX_DATE_TEXT_CHARS = 300

# Error codes (stable strings, never announcement text).
ERR_EMPTY = "empty"
ERR_TOO_LONG = "too_long"
ERR_NO_DATE = "no_date"
ERR_MULTIPLE_DATES = "multiple_dates"
ERR_WEEKDAY_MISMATCH = "weekday_mismatch"
ERR_AMBIGUOUS_RELATIVE = "ambiguous_relative"
ERR_NO_TIME = "no_time"
ERR_AMBIGUOUS_TIME = "ambiguous_time"
ERR_MULTIPLE_TIMES = "multiple_times"
ERR_NEEDS_OLD_DUE = "needs_old_due"
ERR_INVALID = "invalid"
ERR_MACHINE_FORMAT = "machine_format"
ERR_INTERNAL = "internal"
ERR_TIMEZONE = "timezone"

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}  # fmt: skip
_WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
_NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fourteen": 14, "twenty-four": 24,
    "forty-eight": 48, "seventy-two": 72,
}  # fmt: skip

_MONTH = (
    r"(?P<mon>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_WD = (
    r"(?:mon(?:day)?|tue(?:s(?:day)?)?|wed(?:nesday)?|thu(?:r(?:s(?:day)?)?)?|fri(?:day)?"
    r"|sat(?:urday)?|sun(?:day)?)"
)
_NUM = (
    r"(?:\d{1,3}|an?|one|two|three|four|five|six|seven|eight|nine|ten|fourteen|twenty-four"
    r"|forty-eight|seventy-two)"
)
_ORD = r"(?:st|nd|rd|th)?"

_ISO = re.compile(
    r"(?<![\d/.-])(?P<y>\d{4})-(?P<m>\d{1,2})-(?P<d>\d{1,2})"
    r"(?:(?P<sep>[t ])(?P<hh>\d{1,2}):(?P<mm>\d{2}))?(?![\d/-])"
)
_MONTH_DAY = re.compile(
    r"\b" + _MONTH + r"\s*(?P<d>\d{1,2})" + _ORD + r"(?![\d:])(?:\s*,?\s*(?P<y>\d{4})(?!\d))?"
)
_DAY_MONTH = re.compile(
    r"(?<![\d/.:-])(?P<d>\d{1,2})"
    + _ORD
    + r"\s+(?:of\s+)?"
    + _MONTH
    + r"(?:\s*,?\s*(?P<y>\d{4})(?!\d))?"
)
_NUMERIC = re.compile(
    r"(?<![\d/.:-])(?P<m>\d{1,2})\s*(?P<sep>[/-])\s*(?P<d>\d{1,2})(?:(?P=sep)(?P<y>\d{4}|\d{2}))?"
    r"(?![\d/.:-])(?!\s*(?:[ap]\.?m\b|o'?clock|hours?\b|minutes?\b|%))"
)

_WEEKDAY_WORD = re.compile(r"\b(?P<wd>" + _WD + r")\b\.?")

# Relative phrases. Each is consumed (blanked) after it is read, so its weekday word is not read
# again as a bare weekday.
_REL_WEEKDAY_NEXT_WEEK = re.compile(
    r"\b(?P<wd>"
    + _WD
    + r")\s+(?:of\s+)?next\s+week\b|\bnext\s+week(?:'s)?\s*,?\s*(?:on\s+)?(?P<wd2>"
    + _WD
    + r")\b"
)
_REL_WEEKDAY_THIS_WEEK = re.compile(
    r"\b(?P<wd>"
    + _WD
    + r")\s+(?:of\s+)?this\s+week\b|\bthis\s+week(?:'s)?\s*,?\s*(?:on\s+)?(?P<wd2>"
    + _WD
    + r")\b"
)
_REL_FROM = re.compile(
    r"\b(?P<n>" + _NUM + r")\s+(?P<unit>days?|weeks?)\s+from\s+"
    r"(?P<base>today|now|tomorrow|tonight|(?:this\s+|next\s+)?" + _WD + r")\b"
)
_REL_IN = re.compile(r"\bin\s+(?P<n>" + _NUM + r")\s+(?P<unit>days?|weeks?)\b")
_REL_NEXT = re.compile(r"\bnext\s+(?P<wd>" + _WD + r")\b")
_REL_THIS = re.compile(r"\bthis\s+(?P<coming>coming\s+)?(?P<wd>" + _WD + r")\b")
_REL_DAY_AFTER_TOMORROW = re.compile(r"\b(?:the\s+)?day\s+after\s+tomorrow\b")
_REL_TOMORROW = re.compile(r"\btomorrow\b")
_REL_TODAY = re.compile(r"\b(?:today|tonight|this\s+evening)\b")
_SHIFT = re.compile(
    r"\b(?:extended|extend|pushed\s+back|push\s+back|pushed|moved\s+back|delayed|postponed|"
    r"moved\s+up|pulled\s+forward|brought\s+forward)?\s*(?:by\s+)?(?P<n>" + _NUM + r")\s+"
    r"(?P<unit>hours?|days?|weeks?)(?:\s+(?P<dir>later|earlier|extension))?\b"
)
_SHIFT_CONTEXT = re.compile(
    r"\b(?:extended|extend|extension|pushed|push|moved|delayed|postponed|later|earlier|"
    r"brought|pulled)\b"
)

# "5 pm", "11:59 p.m.", and the short "11:59p" / "9:30a" (only right after minutes: "5p" stays
# unreadable).
_TIME_AMPM = re.compile(
    r"(?<![\d:])(?P<h>\d{1,2})(?::(?P<m>\d{2}))?"
    r"(?:\s*(?P<ap>[ap])\.?\s?m\b\.?|(?<=:\d\d)(?P<ap2>[ap])\b)"
)
_TIME_24 = re.compile(r"(?<![\d:/.-])(?P<h>\d{1,2}):(?P<m>\d{2})(?![\d:])")
_TIME_NOON = re.compile(r"\b(?:noon|midday|12\s+noon)\b")
_TIME_MIDNIGHT = re.compile(r"\bmidnight\b")
_TIME_SAME = re.compile(
    r"\b(?:same|usual|regular|normal|original)\s+(?:time|deadline|due\s+time|hour)\b"
    r"|\bsame\s+time\s+as\s+(?:before|usual)\b"
)
_TIME_BARE = re.compile(
    r"\b(?:at|by|until|till|before|starting|from)\s+(?P<h>\d{1,2})(?![\d:])"
    r"(?!\s*(?:[ap]\.?m\b|hours?\b|days?\b|weeks?\b|minutes?\b|%|st\b|nd\b|rd\b|th\b|/|-|"
    + _MONTH
    + r"))"
)

_MONTH_PLAIN = _MONTH.replace("(?P<mon>", "(?:")
_OLD_PAREN = re.compile(r"\(\s*(?:was|previously|originally|formerly|not)\b[^()]*\)")
_OLD_INSTEAD = re.compile(r"\b(?:instead\s+of|rather\s+than|in\s+place\s+of)\b[^,;()]*")
_OLD_WAS = re.compile(
    r"\b(?:it\s+)?(?:was|previously|originally|formerly|would\s+have\s+been)\s+(?:due\s+)?"
    r"(?:on\s+)?(?=" + _WD + r"|" + _MONTH + r"|\d)"
    # a comma is part of the old date when a date follows it ("Wednesday, Dec 9")
    r"(?:[^,;()]|,(?=\s*(?:" + _MONTH_PLAIN + r"|\d)))*"
)
_OLD_NOT = re.compile(
    r"\bnot\s+(?:"
    + _WD
    + r"\.?,?\s+)?(?:"
    + _MONTH_PLAIN
    + r"\s*\d{1,2}|\d{1,2}\s+(?:of\s+)?"
    + _MONTH_PLAIN
    + r"|\d{1,2}/\d{1,2}(?:/\d{2,4})?|"
    + _WD
    + r")"
    + _ORD
    + r"(?:,?\s+(?:at\s+)?\d{1,2}(?::\d{2})?\s*[ap]\.?m\b\.?)?"
)
_FROM_TO = re.compile(r"(?<!week )(?<!weeks )(?<!days )(?<!day )\bfrom\b(?P<old>[^,;()]*?)\bto\b")

_TAG = re.compile(r"<[^<>]{0,300}>")
_QUOTE_FOLD = str.maketrans(
    {
        "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'",
        "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"', "\u2033": '"',
        "\u2013": "-", "\u2014": "-", "\u2012": "-", "\u2212": "-", "\u2010": "-", "\u2011": "-",
    }
)  # fmt: skip


@dataclass(frozen=True)
class Resolution:
    """The result of reading a date phrase.

    `day` is the calendar date (set whenever a date was read); `value` is the full datetime (set
    only when a time could be determined too). `error` is one of the ERR_* codes or None.
    """

    value: datetime | None = None
    day: date | None = None
    error: str | None = None
    time_from_old: bool = False

    @property
    def ok(self) -> bool:
        return self.error is None and self.value is not None


def clean_date_text(text: str) -> str:
    """Lowercase, HTML entities decoded, tags removed, quotes/dashes folded, spaces collapsed."""
    text = html.unescape(text)
    text = _TAG.sub(" ", text)
    text = text.translate(_QUOTE_FOLD)
    text = "".join(" " if ch.isspace() else ch for ch in text)
    return re.sub(r" +", " ", text).strip().casefold()


def _num(word: str) -> int | None:
    if word.isdigit():
        return int(word)
    return _NUMBER_WORDS.get(word)


def _weekday(word: str) -> int:
    return _WEEKDAYS[word[:3]]


def _month(word: str) -> int:
    return _MONTHS[word[:3]]


def _closest_year(month: int, day: int, anchor: date) -> date | None:
    best: date | None = None
    for year in (anchor.year - 1, anchor.year, anchor.year + 1):
        try:
            cand = date(year, month, day)
        except ValueError:
            continue
        if best is None or abs((cand - anchor).days) < abs((best - anchor).days):
            best = cand
    if best is not None and abs((best - anchor).days) > 183:
        return None  # "February 29" in a non-leap year: do not jump to another year
    return best


def _make_date(year: int | None, month: int, day: int, anchor: date) -> date | None:
    if year is None:
        return _closest_year(month, day, anchor)
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _blank(text: str, start: int, end: int) -> str:
    return text[:start] + " " * (end - start) + text[end:]


def _strip_old(text: str) -> str:
    """Remove phrases that describe the OLD date so they are not read as the new one."""
    text = _OLD_PAREN.sub(" ", text)
    text = _OLD_INSTEAD.sub(" ", text)
    text = _OLD_WAS.sub(" ", text)
    text = _OLD_NOT.sub(" ", text)
    text = _FROM_TO.sub(" to ", text)
    return text


def _week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _next_strictly_after(today: date, wd: int) -> date:
    delta = (wd - today.weekday()) % 7
    return today + timedelta(days=delta or 7)


def _on_or_after(today: date, wd: int) -> date:
    return today + timedelta(days=(wd - today.weekday()) % 7)


def _bare_weekday(today: date, wd: int) -> date | None:
    """A weekday on its own ("Thursday"): the next one. Ambiguous on that same weekday."""
    if wd == today.weekday():
        return None
    return _next_strictly_after(today, wd)


class _Unreadable(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _explicit_dates(text: str, anchor: date) -> tuple[str, list[date], list[time]]:
    """Find explicit calendar dates. Returns the text with them blanked, the dates, and any time
    written inside an ISO datetime."""
    found: list[date] = []
    times: list[time] = []
    for m in list(_ISO.finditer(text)):
        d = _make_date(int(m["y"]), int(m["m"]), int(m["d"]), anchor)
        if d is None:
            raise _Unreadable(ERR_INVALID)
        found.append(d)
        if m["sep"] == "t":
            # "2026-12-01T08:00" is how a program (or an injected fake output) writes a date,
            # not how an instructor does. Never act on it.
            raise _Unreadable(ERR_MACHINE_FORMAT)
        if m["hh"] is not None:
            hh, mm = int(m["hh"]), int(m["mm"])
            if hh > 23 or mm > 59:
                raise _Unreadable(ERR_INVALID)
            times.append(time(hh, mm))
        text = _blank(text, m.start(), m.end())
    for pattern in (_MONTH_DAY, _DAY_MONTH):
        for m in list(pattern.finditer(text)):
            year = int(m["y"]) if m["y"] else None
            d = _make_date(year, _month(m["mon"]), int(m["d"]), anchor)
            if d is None:
                raise _Unreadable(ERR_INVALID)
            found.append(d)
            text = _blank(text, m.start(), m.end())
    for m in list(_NUMERIC.finditer(text)):
        month, day = int(m["m"]), int(m["d"])
        if not (1 <= month <= 12 and 1 <= day <= 31):
            continue  # not a date (for example a score "45/50" is never in a date phrase)
        year = None
        if m["y"]:
            year = int(m["y"]) + (2000 if len(m["y"]) == 2 else 0)
        d = _make_date(year, month, day, anchor)
        if d is None:
            raise _Unreadable(ERR_INVALID)
        found.append(d)
        text = _blank(text, m.start(), m.end())
    return text, found, times


def _relative_dates(text: str, today: date) -> tuple[str, list[date]]:
    found: list[date] = []

    def consume(pattern: re.Pattern[str], fn) -> None:
        nonlocal text
        for m in list(pattern.finditer(text)):
            found.append(fn(m))
            text = _blank(text, m.start(), m.end())

    def next_week(m: re.Match[str]) -> date:
        if today.weekday() == 6:
            raise _Unreadable(ERR_AMBIGUOUS_RELATIVE)  # on a Sunday "next week" is unclear
        wd = _weekday(m["wd"] or m["wd2"])
        return _week_start(today) + timedelta(days=7 + wd)

    def this_week(m: re.Match[str]) -> date:
        wd = _weekday(m["wd"] or m["wd2"])
        d = _week_start(today) + timedelta(days=wd)
        if d < today:
            raise _Unreadable(ERR_AMBIGUOUS_RELATIVE)
        return d

    def base_day(base: str) -> date:
        if base in ("today", "now", "tonight"):
            return today
        if base == "tomorrow":
            return today + timedelta(days=1)
        parts = base.split()
        wd = _weekday(parts[-1])
        if parts[0] == "next":
            return _resolve_next(today, wd)
        if parts[0] == "this":
            return _resolve_this(today, wd)
        d = _bare_weekday(today, wd)
        if d is None:
            raise _Unreadable(ERR_AMBIGUOUS_RELATIVE)
        return d

    def from_base(m: re.Match[str]) -> date:
        n = _num(m["n"])
        if n is None or n > 60:
            raise _Unreadable(ERR_INVALID)
        days = n * (7 if m["unit"].startswith("week") else 1)
        return base_day(re.sub(r"\s+", " ", m["base"])) + timedelta(days=days)

    def in_n(m: re.Match[str]) -> date:
        n = _num(m["n"])
        if n is None or n > 60:
            raise _Unreadable(ERR_INVALID)
        return today + timedelta(days=n * (7 if m["unit"].startswith("week") else 1))

    consume(_REL_WEEKDAY_NEXT_WEEK, next_week)
    consume(_REL_WEEKDAY_THIS_WEEK, this_week)
    consume(_REL_FROM, from_base)
    consume(_REL_IN, in_n)
    consume(_REL_NEXT, lambda m: _resolve_next(today, _weekday(m["wd"])))
    consume(_REL_THIS, lambda m: _resolve_this_coming(today, m))
    consume(_REL_DAY_AFTER_TOMORROW, lambda m: today + timedelta(days=2))
    consume(_REL_TOMORROW, lambda m: today + timedelta(days=1))
    consume(_REL_TODAY, lambda m: today)
    return text, found


def _resolve_next(today: date, wd: int) -> date:
    """ "next Wednesday": accepted only when "the coming Wednesday" and "Wednesday of next week"
    are the same day; otherwise it is ambiguous (for example said on a Monday)."""
    if today.weekday() == 6:
        raise _Unreadable(ERR_AMBIGUOUS_RELATIVE)  # a Sunday reader may mean tomorrow or in 6 days
    coming = _next_strictly_after(today, wd)
    of_next_week = _week_start(today) + timedelta(days=7 + wd)
    if coming != of_next_week:
        raise _Unreadable(ERR_AMBIGUOUS_RELATIVE)
    return coming


def _resolve_this(today: date, wd: int) -> date:
    """ "this Friday": the Friday of the current week, which must not have passed."""
    coming = _on_or_after(today, wd)
    of_this_week = _week_start(today) + timedelta(days=wd)
    if coming != of_this_week:
        raise _Unreadable(ERR_AMBIGUOUS_RELATIVE)
    return coming


def _resolve_this_coming(today: date, m: re.Match[str]) -> date:
    """ "this Friday" is the Friday of this week, which must not have passed. "this coming Monday"
    said on a Tuesday is the next Monday; said on a Monday it is unclear (today or next week)."""
    wd = _weekday(m["wd"])
    if not m["coming"]:
        return _resolve_this(today, wd)
    if today.weekday() == wd:
        raise _Unreadable(ERR_AMBIGUOUS_RELATIVE)
    return _next_strictly_after(today, wd)


def _shift(text: str, old_due: datetime | None) -> tuple[str, list[datetime]]:
    """ "extended by 24 hours", "pushed back a week", "a day later": the old due date moved."""
    out: list[datetime] = []
    for m in list(_SHIFT.finditer(text)):
        span = m.group(0)
        if not (_SHIFT_CONTEXT.search(span) or re.search(r"\bby\b", span)):
            continue  # "2 hours" alone is a duration, not a new date
        n = _num(m["n"])
        if n is None or n > 400:
            raise _Unreadable(ERR_INVALID)
        if old_due is None:
            raise _Unreadable(ERR_NEEDS_OLD_DUE)
        unit = m["unit"]
        delta = (
            timedelta(hours=n)
            if unit.startswith("hour")
            else timedelta(days=n * (7 if unit.startswith("week") else 1))
        )
        backward = m["dir"] == "earlier" or re.search(r"\b(?:moved up|pulled|brought)\b", span)
        out.append(old_due - delta if backward else old_due + delta)
        text = _blank(text, m.start(), m.end())
    return text, out


def _times(text: str) -> tuple[list[time], bool]:
    """Times written in the text, and whether "same time" was said."""
    found: list[time] = []
    for m in list(_TIME_AMPM.finditer(text)):
        h = int(m["h"])
        mm = int(m["m"]) if m["m"] else 0
        if not (1 <= h <= 12) or mm > 59:
            raise _Unreadable(ERR_INVALID)
        h = h % 12 + (12 if (m["ap"] or m["ap2"]) == "p" else 0)
        found.append(time(h, mm))
        text = _blank(text, m.start(), m.end())
    for m in list(_TIME_24.finditer(text)):
        raw_h = m["h"]
        h, mm = int(raw_h), int(m["m"])
        if h > 23 or mm > 59:
            raise _Unreadable(ERR_INVALID)
        if 1 <= h <= 11 and not raw_h.startswith("0"):
            raise _Unreadable(ERR_AMBIGUOUS_TIME)  # "11:59" without am/pm
        found.append(time(h, mm))
        text = _blank(text, m.start(), m.end())
    for m in list(_TIME_NOON.finditer(text)):
        found.append(time(12, 0))
        text = _blank(text, m.start(), m.end())
    if _TIME_MIDNIGHT.search(text):
        raise _Unreadable(ERR_AMBIGUOUS_TIME)  # "at midnight": 00:00 or 23:59? never guess
    if _TIME_BARE.search(text):
        raise _Unreadable(ERR_AMBIGUOUS_TIME)  # "at 5"
    same = bool(_TIME_SAME.search(text))
    return found, same


# Times are course-local (US Central). A different zone, or two zones, is not converted: ask.
_TZ_WORD = re.compile(
    r"(?<![\w.])(?:utc|gmt|[ecmp][sd]?t|eastern|central|mountain|pacific|zulu)(?![\w])"
)
_COURSE_TZ = {"ct", "cst", "cdt", "central"}


def has_foreign_timezone(text: str) -> bool:
    """True if the text names a time zone other than the course's (US Central), or several."""
    zones = {m.group(0) for m in _TZ_WORD.finditer(clean_date_text(text))}
    return bool(zones - _COURSE_TZ) or len(zones) > 1


# "will open Monday, Dec 7 and is due ...": the date of an opening is not a competing due date.
_OPENING = re.compile(
    r"\b(?:open(?:s|ing|ed)?|available|releases?d?|starts?|starting|begins?|posted)\b"
    r"[^;()]*?(?=\band\b|;|$)"
)


_RANGE = re.compile(r"(?<![\d-])\d{1,2}\s*-\s*\d{1,2}(?![\d-])")


def other_explicit_date(
    quote: str, date_text: str, anchor: date, old_texts: tuple[str, ...] = ()
) -> bool:
    """True if the quote holds a date besides `date_text`: a calendar date, or a weekday or
    relative day ("tomorrow") naming a different day. Old dates do not count: the
    ones the model named (`old_texts`), "was Dec 10", "not Dec 11", "from X to", and the date of
    an opening. Unreadable remainders count as another date."""
    try:
        q, d = clean_date_text(quote), clean_date_text(date_text)
        if not d or len(q) > 2000:
            return True
        pattern = re.compile(r"(?<!\w)" + re.escape(d) + r"(?!\w)")
        remainder, hits = pattern.subn(" ", q)
        if not hits:
            return True
        for old in old_texts:
            o = clean_date_text(old)
            if o:
                remainder = re.sub(r"(?<!\w)" + re.escape(o) + r"(?!\w)", " ", remainder)
        remainder = _OPENING.sub(" ", remainder)
        remainder = _RANGE.sub(" ", remainder)  # "chapters 7-10" is a range, not July 10
        rest, found, _ = _explicit_dates(_strip_old(remainder), anchor)
        if found:
            return True
        # Weekdays and relative days compete too ("moves to Friday, and Quiz 9 is now on
        # Wednesday"), unless they name the same day as `date_text` ("Fri" next to "12/11").
        target = _named_day(d, anchor)
        rest, relative = _relative_dates(rest, anchor)
        if any(day != target for day in relative):
            return True
        return any(
            target is None or _weekday(m["wd"]) != target.weekday()
            for m in _WEEKDAY_WORD.finditer(rest)
            if m["wd"] not in ("sat", "sun")  # ordinary English words ("sat the exam")
        )
    except _Unreadable:
        return True


def _named_day(text: str, anchor: date) -> date | None:
    """The one calendar day a cleaned date phrase names, or None."""
    try:
        work, explicit, _ = _explicit_dates(_strip_old(text), anchor)
        work, relative = _relative_dates(work, anchor)
    except _Unreadable:
        return None
    days = set(explicit) | set(relative)
    if not days:
        weekdays = {_weekday(m["wd"]) for m in _WEEKDAY_WORD.finditer(work)}
        if len(weekdays) == 1:
            return _bare_weekday(anchor, weekdays.pop())
    return days.pop() if len(days) == 1 else None


def _resolve(text: str, posted_at: datetime, old_due: datetime | None) -> Resolution:
    cleaned = clean_date_text(text)
    if not cleaned:
        return Resolution(error=ERR_EMPTY)
    if has_foreign_timezone(cleaned):
        return Resolution(error=ERR_TIMEZONE)
    today = posted_at.date()
    work = _strip_old(cleaned)

    work, shifted = _shift(work, old_due)
    work, explicit, iso_times = _explicit_dates(work, today)
    # Weekdays written next to an explicit date are checked against it, so read relative
    # phrases first (they consume their own weekday words).
    work, relative = _relative_dates(work, today)
    weekdays = [_weekday(m["wd"]) for m in _WEEKDAY_WORD.finditer(work)]
    times, same_time = _times(work)
    times += iso_times

    days = {d for d in explicit} | set(relative) | {dt.date() for dt in shifted}
    if len(shifted) > 1 and len({dt for dt in shifted}) > 1:
        return Resolution(error=ERR_MULTIPLE_DATES)
    if not days:
        distinct_wd = set(weekdays)
        if len(distinct_wd) > 1:
            return Resolution(error=ERR_MULTIPLE_DATES)
        if not distinct_wd:
            # "the exam starts at 7:15pm instead of 7:30": one new time and no day means the
            # day stays what it was. Two times, "same time" or no old date: not read.
            if len(set(times)) == 1 and not same_time and old_due is not None:
                days = {old_due.date()}
            else:
                return Resolution(error=ERR_NO_DATE)
        else:
            bare = _bare_weekday(today, distinct_wd.pop())
            if bare is None:
                return Resolution(error=ERR_AMBIGUOUS_RELATIVE)
            days = {bare}
        weekdays = []
    if len(days) > 1:
        return Resolution(error=ERR_MULTIPLE_DATES)
    day = next(iter(days))
    if any(wd != day.weekday() for wd in weekdays):
        return Resolution(day=day, error=ERR_WEEKDAY_MISMATCH)

    distinct_times = set(times)
    if len(distinct_times) > 1:
        return Resolution(day=day, error=ERR_MULTIPLE_TIMES)
    if shifted:
        value = shifted[0]
        if distinct_times and distinct_times != {value.time()}:
            return Resolution(day=day, error=ERR_MULTIPLE_TIMES)
        return Resolution(value=value, day=day)
    if distinct_times:
        t = distinct_times.pop()
        if same_time and old_due is not None and old_due.time() != t:
            return Resolution(day=day, error=ERR_MULTIPLE_TIMES)
        return Resolution(value=datetime.combine(day, t), day=day)
    if old_due is not None:
        # "same time", or no time at all on a date change: keep the old time of day.
        return Resolution(value=datetime.combine(day, old_due.time()), day=day, time_from_old=True)
    return Resolution(day=day, error=ERR_NO_TIME)


def resolve_date_text(
    text: object, posted_at: datetime, old_due: datetime | None = None
) -> Resolution:
    """Read a date phrase. Never raises; returns a Resolution with `error` set on failure."""
    try:
        if not isinstance(text, str):
            return Resolution(error=ERR_EMPTY)
        if len(text) > MAX_DATE_TEXT_CHARS:
            return Resolution(error=ERR_TOO_LONG)
        if not isinstance(posted_at, datetime):
            return Resolution(error=ERR_INTERNAL)
        if old_due is not None and not isinstance(old_due, datetime):
            old_due = None
        return _resolve(text, posted_at, old_due)
    except _Unreadable as exc:
        return Resolution(error=exc.code)
    except (ValueError, OverflowError, KeyError, TypeError, IndexError):
        return Resolution(error=ERR_INTERNAL)


_GUESS = re.compile(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?")


def parse_guess(text: object) -> datetime | None:
    """Parse the model's "YYYY-MM-DDTHH:MM" guess (seconds allowed and must be zero)."""
    if not isinstance(text, str) or len(text) > 40:
        return None
    m = _GUESS.fullmatch(text.strip())
    if not m:
        return None
    try:
        if m[6] and int(m[6]) != 0:
            return None
        return datetime(int(m[1]), int(m[2]), int(m[3]), int(m[4]), int(m[5]))
    except ValueError:
        return None
