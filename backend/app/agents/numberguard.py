"""The number guard (contract section 1 `numbersChecked`). See README.md "Number guard".

Every number in model-written text must appear in a tool result of the same run, otherwise the
text is not shown (null). Pure functions, no I/O, linear time.

The text reader FAILS CLOSED: it reads only forms it understands and rejects the whole text
when anything else could carry a number.

Digits. The text is split on whitespace into chunks; leading `(` `"` and trailing
`. , ; : ! ? ) "` are stripped. A chunk holding an ASCII digit must then be exactly one of:
- `\\d+`, `\\d+.\\d+`, `\\d{1,3}(,\\d{3})+` (thousands), `\\d{1,2}:\\d{2}` (time, both parts read),
- optionally followed by one suffix: `st nd rd th` (ordinal), `am pm h` (time), or `%`,
- or `\\d+-<letters>` ("2-hour"; the letters are read as a word).
Anything else touching a digit (`/ ^ ' _ + - e x ×`, letters, a second dot) fails the text, as
does a number over 30 digits. Each digit chunk is checked on its own value ("5 0" needs 5 and 0);
a digit chunk next to a scale word ("2 hundred") or an operator ("2 x 3", "3 times") fails.

Words (ASCII letters, case-insensitive). Read as values:
- cardinals zero..nineteen, twenty..ninety (also glued "twentyone"), hundred, thousand,
  million, billion. A run of them (joined by spaces or hyphens, and "and" after a scale word)
  is one phrase that needs every part AND its total: "two hundred five" needs 2, 100, 5, 205;
  "twenty-one" needs 20, 1, 21.
- ordinals first..nineteenth, twentieth..ninetieth, hundredth, thousandth (their value; may
  end a phrase: "twenty-first" needs 20, 1, 21). An ordinal after "a"/"an", after a number or
  after a unit word ("one third") is a fraction and fails.
Fail the text: `FAIL_WORDS` (half, quarter, twice, double, couple, pair, dozen, hundreds, ...),
plural ordinals ("thirds"), "point" or an operator word next to a number, and an all-capital
Roman numeral of two or more letters ("XII").

Any character with a Unicode numeric value that is not an ASCII digit (`½ ² Ⅻ ① 五 ١`) fails.
Values are compared as `Decimal`: 09 == 9, 11.0 == 11, 0.80 == 0.8.
"""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from types import MappingProxyType
from typing import Any

from app.agents.types import MAX_EXPLANATION_CHARS, Explanation
from app.ai.untrusted import sanitize_text

MAX_DIGITS = 30

# What `guard_explanation` is given for an explanation that may hold no number at all.
NO_NUMBERS: frozenset[Decimal] = frozenset()

_SMALL = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
         "eighty": 80, "ninety": 90}  # fmt: skip
_SCALES = {"hundred": 100, "thousand": 1000, "million": 10**6, "billion": 10**9}
_ORD_SMALL = (
    "zeroth first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
    "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth"
).split()
_ORD_TENS = {"twentieth": 20, "thirtieth": 30, "fortieth": 40, "fiftieth": 50, "sixtieth": 60,
             "seventieth": 70, "eightieth": 80, "ninetieth": 90}  # fmt: skip
_ORD_SCALES = {"hundredth": 100, "thousandth": 1000}

_cardinals: dict[str, int] = {w: i for i, w in enumerate(_SMALL)}
_cardinals.update(_TENS)
_cardinals.update({t + u: tv + i for t, tv in _TENS.items() for i, u in enumerate(_SMALL[1:10], 1)})
_cardinals.update(_SCALES)
CARDINALS: MappingProxyType[str, int] = MappingProxyType(_cardinals)
_ordinals: dict[str, int] = {w: i for i, w in enumerate(_ORD_SMALL)}
_ordinals.update(_ORD_TENS)
_ordinals.update(_ORD_SCALES)
ORDINALS: MappingProxyType[str, int] = MappingProxyType(_ordinals)
NUMBER_WORDS: MappingProxyType[str, int] = MappingProxyType({**_cardinals, **_ordinals})

# Quantity words that hide a number: any of them fails the text.
FAIL_WORDS = frozenset(
    "half halves halved quarter quarters twice thrice double doubled doubles triple tripled "
    "triples quadruple quadrupled couple couples pair pairs dozen dozens tens hundreds "
    "thousands millions billions fortnight".split()
)
# "thirds", "fifths": fractions. ("firsts" and "seconds" are not fractions.)
PLURAL_ORDINALS = frozenset(
    w + "s" for w in list(_ORD_SMALL[3:]) + list(_ORD_TENS) + list(_ORD_SCALES)
)
# Words that combine numbers: fail when next to a number.
OPERATOR_WORDS = frozenset("times plus minus multiplied divided squared cubed point".split())
_OPERATOR_SYMBOLS = frozenset({"x", "X", "×", "*", "/", "^", "+", "=", "÷", "−", "-"})

_REMOVED_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp", "Co", "Cn"})
_LEAD = '("'
_TRAIL = '.,;:!?)"'
_NUMBER_FORM = re.compile(
    r"(?P<n>\d{1,3}(?:,\d{3})+|\d{1,2}:\d{2}|\d+(?:\.\d+)?)"
    r"(?P<suffix>st|nd|rd|th|am|pm|h|%)?",
    re.IGNORECASE,
)
_HYPHEN_UNIT = re.compile(r"(?P<n>\d+)-(?P<w>[A-Za-z]+)")
_ASCII_DIGIT = re.compile(r"[0-9]")
_WORD = re.compile(r"[A-Za-z]+")
_ROMAN = re.compile(r"M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})")

# Links and e-mail addresses (checked on the sanitised text, so a zero-width character cannot
# split "http"). Fixed strings and single character classes only: linear.
_LINK = re.compile(r"https?:|://|www\.", re.IGNORECASE)
_EMAIL_AT = re.compile(r"[^\s@]@[^\s@]")


class _Fail(Exception):
    pass


def _strip_invisible(text: str) -> str:
    """The character removal of `sanitize_text` (controls, format, separators, private use,
    unassigned; tab and newline stay), without its tag rewrite and length cut. Categories are
    looked up once per distinct character."""
    drop = {
        ord(c): None
        for c in set(text)
        if c not in "\n\t" and unicodedata.category(c) in _REMOVED_CATEGORIES
    }
    return text.translate(drop) if drop else text


def _has_unreadable_numeric(text: str) -> bool:
    """A character with a numeric value that is not an ASCII digit (½ ² Ⅻ ① 五 ١ １)."""
    return any(
        unicodedata.numeric(c, None) is not None and not ("0" <= c <= "9") for c in set(text)
    )


def _dec(raw: str) -> Decimal:
    digits = raw.replace(",", "")
    if sum(1 for c in digits if c != ".") > MAX_DIGITS:
        raise _Fail
    return Decimal(digits)


# Token kinds: ("num", values), ("word", lowercase), ("op",), ("brk",) for punctuation that
# ends a phrase.
_Tok = tuple[str, Any]


def _tokenise(text: str) -> list[_Tok]:
    toks: list[_Tok] = []
    for chunk in text.split():
        core = chunk.lstrip(_LEAD)
        stripped_lead = len(core) != len(chunk)
        end = core.rstrip(_TRAIL)
        stripped_trail = len(end) != len(core)
        core = end
        if stripped_lead:
            toks.append(("brk", None))
        if not core:
            toks.append(("brk", None))
            continue
        if core in _OPERATOR_SYMBOLS:
            toks.append(("op", None))
        elif _ASCII_DIGIT.search(core):
            m = _NUMBER_FORM.fullmatch(core)
            if m is not None:
                n = m.group("n")
                if ":" in n:
                    hh, mm = n.split(":")
                    toks.append(("num", (_dec(hh), _dec(mm))))
                else:
                    toks.append(("num", (_dec(n),)))
            else:
                h = _HYPHEN_UNIT.fullmatch(core)
                if h is None:
                    raise _Fail  # a digit in a form we do not read
                toks.append(("num", (_dec(h.group("n")),)))
                toks.append(("word", h.group("w").lower()))
        else:
            if len(core) >= 2 and core.isupper() and _ROMAN.fullmatch(core):
                raise _Fail  # "XII"
            words = _WORD.findall(core)
            joined_by_hyphens = all(c.isalpha() or c == "-" for c in core)
            for i, w in enumerate(words):
                if i and not joined_by_hyphens:
                    toks.append(("brk", None))
                toks.append(("word", w.lower()))
        if stripped_trail:
            toks.append(("brk", None))
    return toks


def _is_num(t: _Tok | None) -> bool:
    return t is not None and (t[0] == "num" or (t[0] == "word" and t[1] in NUMBER_WORDS))


def numbers_in(text: str) -> frozenset[Decimal] | None:
    """The numbers written in `text` (digit forms, number words), as values. None when the text
    holds any number form the reader does not accept (the guard then fails)."""
    if not isinstance(text, str):
        return None
    text = _strip_invisible(text)
    if _has_unreadable_numeric(text):
        return None
    try:
        toks = _tokenise(text)
        return frozenset(_read(toks))
    except _Fail:
        return None


def _read(toks: list[_Tok]) -> set[Decimal]:
    out: set[Decimal] = set()
    n = len(toks)

    def at(i: int) -> _Tok | None:
        return toks[i] if 0 <= i < n else None

    def word(i: int) -> str | None:
        t = at(i)
        return t[1] if t is not None and t[0] == "word" else None

    def check_neighbours(first: int, last: int) -> None:
        """A number between `first` and `last` (token indexes) must not touch an operator."""
        for j in (first - 1, last + 1):
            t = at(j)
            if t is not None and (t[0] == "op" or (t[0] == "word" and t[1] in OPERATOR_WORDS)):
                raise _Fail

    i = 0
    while i < n:
        kind, val = toks[i]
        if kind == "word" and (val in FAIL_WORDS or val in PLURAL_ORDINALS):
            raise _Fail
        if kind == "num":
            out.update(val)
            nxt = word(i + 1)
            if nxt in _SCALES or (nxt in ORDINALS and nxt not in ("first", "second")):
                raise _Fail  # "2 hundred", "3 fifth"
            check_neighbours(i, i)
            i += 1
            continue
        if kind == "word" and val in NUMBER_WORDS:
            i = _read_phrase(toks, i, out, word, at)
            continue
        i += 1
    return out


def _read_phrase(toks: list[_Tok], i: int, out: set[Decimal], word: Any, at: Any) -> int:
    """Read a run of number words from `i`; add every part and the total; return the index
    after the run."""
    start = i
    parts: list[str] = []
    while True:
        w = word(i)
        if w is None:
            break
        if w in CARDINALS:
            parts.append(w)
            i += 1
            continue
        if w in ORDINALS:
            parts.append(w)
            i += 1
            break  # an ordinal ends the phrase
        if w == "and" and parts and parts[-1] in _SCALES and word(i + 1) in CARDINALS:
            i += 1
            continue
        break
    if parts[0] in ORDINALS and word(start - 1) in ("a", "an"):
        raise _Fail  # "a third"
    prev = at(start - 1)
    if parts[0] in ORDINALS and prev is not None and prev[0] == "num":
        raise _Fail  # "3 fifths" written as "3 fifth"
    for a, b in zip(parts, parts[1:], strict=False):
        if b in ORDINALS and NUMBER_WORDS[a] < 20:
            raise _Fail  # "one third", "two fifth"
    total = current = 0
    for w in parts:
        v = NUMBER_WORDS[w]
        out.add(Decimal(v))
        if w in _SCALES or w in _ORD_SCALES:
            if v >= 1000:
                total += (current or 1) * v
                current = 0
            else:
                current = (current or 1) * v
        else:
            current += v
    out.add(Decimal(total + current))
    for j in (start - 1, i):
        t = at(j)
        if t is not None and (t[0] == "op" or (t[0] == "word" and t[1] in OPERATOR_WORDS)):
            raise _Fail
    return i


# Keys whose string values are ISO dates or datetimes split into parts for the pool.
DATE_KEYS = frozenset(
    {"due", "due_before", "first_block", "first_block_before", "week_start", "start", "end"}
)


def _date_parts(value: str) -> tuple[int, ...]:
    """(year, month, day) of an ISO date, (year, month, day, hour, minute) of an ISO datetime,
    () for anything else. The UTC offset is not a number."""
    try:
        if len(value) == 10:
            d = date.fromisoformat(value)
            return (d.year, d.month, d.day)
        dt = datetime.fromisoformat(value)
    except ValueError:
        return ()
    return (dt.year, dt.month, dt.day, dt.hour, dt.minute)


def numbers_from_payload(payload: Any) -> frozenset[Decimal]:
    """The verified number pool from one parsed tool result (JSON value): JSON numbers, and the
    parts of ISO dates under `DATE_KEYS`. Other strings give nothing. Iterative, so deep JSON
    cannot hit the recursion limit."""
    found: set[Decimal] = set()
    stack: list[tuple[str | None, Any]] = [(None, payload)]
    while stack:
        key, v = stack.pop()
        if isinstance(v, bool) or v is None:
            continue
        if isinstance(v, int):
            found.add(abs(Decimal(v)))
        elif isinstance(v, float):
            if math.isfinite(v):
                found.add(abs(Decimal(repr(v))))
        elif isinstance(v, str):
            if key in DATE_KEYS:
                found.update(Decimal(p) for p in _date_parts(v))
        elif isinstance(v, dict):
            stack.extend((k if isinstance(k, str) else None, x) for k, x in v.items())
        elif isinstance(v, (list, tuple)):
            stack.extend((key, x) for x in v)
    return frozenset(found)


def _has_link_or_email(text: str) -> bool:
    return _LINK.search(text) is not None or _EMAIL_AT.search(text) is not None


_FAILED = Explanation(text=None, state="ai", numbers_checked=False)


def guard_explanation(text: str | None, allowed: frozenset[Decimal]) -> Explanation:
    """`Explanation(text, "ai", True)` when every number in `text` is in `allowed` and the text
    passes the other checks; otherwise `Explanation(None, "ai", False)`. An empty or missing
    text gives `Explanation(None, "ai", False)`."""
    if not isinstance(text, str) or len(text) > MAX_EXPLANATION_CHARS:
        return _FAILED
    clean = sanitize_text(text, MAX_EXPLANATION_CHARS)[0].strip()
    if not clean or _has_link_or_email(clean):
        return _FAILED
    found = numbers_in(clean)
    if found is None:
        return _FAILED
    if not found <= frozenset(allowed):
        return _FAILED
    return Explanation(text=clean, state="ai", numbers_checked=True)
