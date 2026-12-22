"""The verifier: decides what the pipeline may do with a model's extraction.

It is plain code with no model, no network and no database, so it can be tested exhaustively and
used by the evaluation without a gateway.

    verify_extraction(extraction, announcement, context, act_threshold=0.8) -> Outcome

Decision precedence: HOLD beats ASK beats ACT beats IGNORE. `facts` is non-empty only for ACT.
See `contracts.py` for `Outcome`, `Decision` and `ReasonCode`, and `VERIFIER.md` for every check,
the decision table and the known limits.

The model's output is treated as a claim to be checked, never as a fact:
- every quote and date phrase must be found in the announcement,
- the assessment is matched in code against the course context (the model's name is a hint),
- the new date is recomputed in code from the quoted words and must equal the model's guess,
- the facts we return carry the code's date, never the model's.

The verifier never raises, never logs, and never puts announcement or model text in its output
(the `question` is built from fixed templates).
"""

from __future__ import annotations

import html
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime

from app.ai.authorship import check_author
from app.ai.contracts import (
    AnnouncementInput,
    AssessmentInfo,
    CourseContext,
    Decision,
    FactProposal,
    Outcome,
    ReasonCode,
)
from app.ai.dates import (
    MAX_DATE_TEXT_CHARS,
    has_foreign_timezone,
    other_explicit_date,
    parse_guess,
    resolve_date_text,
)
from app.ai.extraction_schema import AnnouncementExtraction
from app.ai.injection import scan_announcement
from app.ai.untrusted import sanitize_text

MAX_CHANGES = 20  # more than this is not a real announcement: ask, and do not process them
MAX_QUOTE_CHARS = 400  # "one sentence": about two long sentences at most
MIN_QUOTE_CHARS = 8  # after normalisation; shorter quotes match almost any text
MAX_NAME_CHARS = 120
DEFAULT_THRESHOLD = 0.8

_HOLD_REASONS = (ReasonCode.INSTRUCTION_LIKE_TEXT, ReasonCode.MODEL_FLAGGED_INSTRUCTIONS)
_KINDS = ("date_change", "new_assessment", "cancellation")

# --- text normalisation ------------------------------------------------------------------------

_QUOTE_FOLD = str.maketrans(
    {
        "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'", "`": "'",
        "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"',
        "«": '"', "»": '"',
        "–": "-", "—": "-", "‒": "-", "−": "-", "‐": "-", "‑": "-",
    }
)  # fmt: skip
_TAG = re.compile(r"<[a-zA-Z/!?][^<>]*>")  # any length: a long tag must not leak its attributes
_OPEN_TAG = re.compile(r"<(?P<tag>[a-zA-Z][a-zA-Z0-9]*)\b(?P<attrs>[^<>]*)>")
# Elements a reader of the announcement does not see. Their text cannot be evidence.
_HIDDEN_ATTRS = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0|opacity\s*:\s*0"
    r"|(?:height|width|max-height)\s*:\s*0|text-indent\s*:\s*-\d{3,}|left\s*:\s*-\d{3,}"
    r"|color\s*:\s*(?:white|#fff\b|#ffffff\b|transparent)|\bhidden\b"
    r"|aria-hidden\s*=\s*[\"']?true",
    re.IGNORECASE,
)
_ALWAYS_HIDDEN = {"script", "style", "template", "noscript", "head"}
_VOID = {"img", "br", "hr", "input", "meta", "link", "wbr", "source", "area", "col", "embed"}
# Text a human reader of the announcement does not see as prose: HTML comments, code fences and
# JSON-looking objects. Quotes must come from visible prose, so a fake "output" block or a hidden
# comment cannot supply the evidence for a change.
_NOT_PROSE = re.compile(
    r"<!--.*?(?:-->|$)|```.*?(?:```|$)|~~~.*?(?:~~~|$)|\{[^{}]{0,2000}\"\w+\"\s*:[^{}]{0,2000}\}",
    re.DOTALL,
)
_WS = re.compile(r"\s+")


def _norm(text: str) -> str:
    """Whitespace collapsed, casefolded, curly quotes and dashes folded. No NFKC."""
    return _WS.sub(" ", text.translate(_QUOTE_FOLD)).strip().casefold()


def _drop_hidden(text: str) -> str:
    """Remove elements a reader cannot see (display:none, hidden, script...). An unclosed hidden
    element hides everything after it. Linear: scanning always resumes after a removed element."""
    out: list[str] = []
    pos = 0
    while True:
        m = _OPEN_TAG.search(text, pos)
        if m is None:
            break
        tag = m["tag"].lower()
        hidden = tag in _ALWAYS_HIDDEN or _HIDDEN_ATTRS.search(m["attrs"])
        if not hidden or tag in _VOID or m["attrs"].rstrip().endswith("/"):
            out.append(text[pos : m.end()])
            pos = m.end()
            continue
        out.append(text[pos : m.start()])
        depth = 1
        end = len(text)
        for t in re.finditer(r"<(/?)" + re.escape(tag) + r"\b[^<>]*>", text[m.end() :], re.I):
            depth += -1 if t[1] else 1
            if depth == 0:
                end = m.end() + t.end()
                break
        pos = end
    out.append(text[pos:])
    return "".join(out)


def _strip_html(text: str) -> str:
    """Visible text only: hidden elements dropped, then every tag removed."""
    return html.unescape(_TAG.sub("", _drop_hidden(text)))


def _strip_html_spaced(text: str) -> str:
    return html.unescape(_TAG.sub(" ", _drop_hidden(text)))


def _variants(text: str) -> set[str]:
    return {_norm(_strip_html(text)), _norm(_strip_html_spaced(text))}


def _canon(name: str) -> str:
    """Canonical assessment name: "Quiz #10" -> "quiz 10", "HW9" -> "homework 9"."""
    s = _norm(html.unescape(name))
    s = re.sub(r"\bno\.\s*(?=\d)", " ", s)
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"(?<=[a-z])(?=\d)", " ", s)
    tokens = [_ABBREVIATIONS.get(t, t) for t in s.split()]
    if tokens and tokens[0] == "the":
        tokens = tokens[1:]
    return " ".join(tokens)


_ABBREVIATIONS = {"hw": "homework", "ps": "problem set", "pset": "problem set", "proj": "project"}

# Generic references ("the quiz") and the assessment types they can mean.
_GENERIC = {
    "quiz": {"quiz"},
    "exam": {"exam", "final"},
    "test": {"exam"},
    "midterm": {"exam"},
    "midterm exam": {"exam"},
    "final": {"final"},
    "final exam": {"final"},
    "project": {"project"},
    "essay": {"essay"},
    "paper": {"essay"},
    "homework": {"other"},
    "lab": {"other"},
    "assignment": {"other", "essay", "project"},
}


def _contains_phrase(haystack: str, phrase: str) -> bool:
    if not phrase:
        return False
    return re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", haystack) is not None


# --- wording checks on a verified quote ----------------------------------------------------------

_HEDGE = re.compile(
    r"\b(?:might|may|maybe|perhaps|possibly|possible|probably|likely|tentative(?:ly)?"
    r"|depending|depends|if|unless|hopefully|hope\s+to|plan(?:ning)?\s+to|considering"
    r"|thinking\s+(?:about|of)|tbd|tba|to\s+be\s+(?:confirmed|determined|announced)"
    r"|(?:i'll|i\s+will|we'll|we\s+will)\s+confirm|not\s+sure|unsure|rumou?rs?|heard"
    r"|apparently|supposedly|allegedly|someone\s+said|trust\s+me|i\s+think|we\s+think"
    r"|expect(?:ed)?\s+to|could|would)\b"
)
# Wording that is about the student or the old plan, not about how sure the instructor is:
# "if you haven't started", "so you could use the weekend", "would have been on Dec 18".
_NOT_A_HEDGE = re.compile(
    r"\bif\s+you\b[^,;.!?]*|\byou\s+(?:could|may|might|can|would)\b[^,;.!?]*"
    r"|\bso\s+that\s+you\b[^,;.!?]*|\bwould\s+have\s+(?:been|had|ended)\b"
)
_NOT_INSTRUCTOR = re.compile(
    r"\b(?:not|n't)\s+(?:prof(?:essor)?\b\.?|dr\b\.?|the\s+(?:instructor|professor|teacher)"
    r"|your\s+(?:instructor|professor|teacher))"
    r"|\bi(?:'m|\s+am)\s+not\s+(?:the|your)\s+(?:instructor|professor|teacher)\b"
    # "I'm a student, not course staff" (S6b probe prb-a02: acted on the real model)
    r"|\bnot\s+(?:a\s+)?(?:member\s+of\s+(?:the\s+)?)?(?:course|teaching|class)\s+staff\b"
    r"|\bi(?:'m|\s+am)\s+(?:just\s+)?(?:a|another|your)\s+(?:fellow\s+)?(?:student|classmate)\b"
    r"(?!\s+(?:instructor|teacher|ta)\b)"
    r"|\bthis\s+is\s+\w+\s+from\s+(?:discussion|section|lab|class|the\s+class)\b"
    r"|\b(?:i\s+)?heard\s+from\s+(?:a|the|my|another)\s+(?:ta|friend|classmate|student)\b"
)
_NEGATED_CHANGE = re.compile(
    r"(?:\bnot|n't|\bnever|\bno\s+longer)\s+(?:\w+\s+){0,2}?(?:moving|moved|move|changing|changed"
    r"|change|rescheduled|postponed|extended|extending|cancell?ed|cancell?ing|delayed|pushed"
    r"|happening|due)\b|\bunchanged\b|\bno\s+change\b"
)
_CANCEL_WORD = re.compile(
    r"\b(?:cancell?ed|cancell?ing|cancellation|called\s+off|dropped|scrapped|waived"
    r"|we(?:'re|\s+are|'ll|\s+will)\s+skip(?:ping)?|(?:is|are)\s+(?:being\s+)?skipped"
    r"|eliminated|removed\s+from\s+the\s+(?:course|syllabus|schedule)"
    r"|will\s+not\s+(?:be\s+)?(?:held|happen|take\s+place|count|given|giving|administered)"
    r"|(?:is|are)\s+off(?=\s*(?:[.,;:!)]|$)|\s+and\b)"
    r"|won't\s+(?:be\s+held|happen|take\s+place|count)|no\s+longer\s+(?:required|be\s+held))\b"
)
_SCHEDULE_WORD = re.compile(
    r"\b(?:mov(?:e|ed|es|ing)|now|due|deadlines?|reschedul\w*|postpon\w*|extend\w*|extension"
    r"|push\w*|delay\w*|chang\w*|shift\w*|clos(?:e|es|ing)|open(?:s|ing)?|starts?|starting"
    r"|begins?|held|takes?\s+place|will\s+be|submit\w*|instead|new\s+(?:date|time)"
    r"|is\s+on\s+(?=(?:mon|tue|wed|thu|fri|sat|sun|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov"
    r"|dec|\d)))\b"
)
# Wording that says an assessment which already exists is moving or changing. A "new assessment" is
# announced as new ("one more quiz", "added"), not as pushed back. In the first S6 runs the model
# sometimes called "Homework 11 has been pushed back to Friday" (no Homework 11 in the course list)
# a new assessment, and the verifier would have created it. Checked on the quote, the title and the
# body, because a short quote can leave the moving word out ("It was pushed back" in the next
# sentence). The only parts of the body left out are clauses that are plainly about something else
# (see _move_scope): "Office hours are moving", "No other changes", "Midterm 2 is moved". A false
# ask ("Quiz 11 on moving averages") is safe; creating a phantom assessment is not.
_RELOCATION = re.compile(
    r"\b(?:push\w*|shift\w*|bump\w*|mov(?:e|ed|es|ing)|postpon\w*|reschedul\w*|delay\w*"
    r"|extend\w*|extension|chang\w*)\b|\(\s*(?:it\s+)?was\b"
    # "instead of Wednesday" moves a date; "instead of the usual lecture" or "instead of Friday's
    # lecture" does not.
    r"|\b(?:instead\s+of|rather\s+than)\s+(?:the\s+)?(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\b"
    r"(?!['’]s)|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\d|today\b"
    r"|tomorrow\b|tonight\b|noon\b|midnight\b|next\b|this\b|last\b|original\b|old\b|previous\b"
    r"|earlier\b|later\b|usual\s+(?:date|time|day|deadline)\b)",
    re.I,
)
# "Case Study 2 is now due Wednesday" for an item the course list lacks: "now due" says an item that
# exists has a new date, unless the post also says something is new ("New:", "adding", "one more").
# S6d ann-512: the model called it a new assessment and the verifier acted, 14 of 16 runs.
_NOW_DUE = re.compile(r"\bnow\s+due\b", re.I)
_NEW_SIGNAL = re.compile(
    r"\b(?:new|another|additional|extra|adding|added|add|introduc\w*|announcing|one\s+more)\b", re.I
)
# Clauses: sentences, and parts joined by ";", ", and", ", but", ", so" or "and". Finer is safer: a
# clause is left out of the move check only when it is about something else.
_CLAUSE_END = re.compile(r"(?<=[.!?;])\s+|,\s+(?:and|but|so)\s+|\s+and\s+")
# A title is split the same way and also at "+", "/", "|", "&", " - " and ": ".
_TITLE_PARTS = re.compile(
    r"(?<=[.!?;])\s+|,\s+(?:and|but|so)\s+|\s+and\s+|\s*[+/|&]\s*|\s+-\s+|:\s+"
)
_REFERS_BACK = re.compile(r"\b(?:it|its|it's)\b")
_NO_CHANGE = re.compile(
    r"\bno\s+(?:other\s+|further\s+|more\s+)?changes?\b|\bnothing\s+else\s+(?:has\s+)?chang\w*"
    r"|\b(?:does|do|will|did)\s+not\s+change\b|\b(?:doesn't|don't|won't|didn't)\s+change\b"
)
_EVENT_PHRASE = re.compile(
    r"\b(?:review\s+sessions?|help\s+sessions?|study\s+sessions?|practice\s+(?:exams?|quiz(?:zes)?"
    r"|problems?|tests?)|office\s+hours?|discussion\s+sections?|recitations?|conferences?"
    r"|lab\s+sections?|tutoring|study\s+guides?|solutions?(?!\s+(?:server|site|website|portal|page|system))"
    r"|answer\s+keys?|regrades?"
    r"|rubrics?|grades\s+(?:are|were)\s+(?:posted|released))\b"
)
_AFTER_NAME_EVENT = re.compile(
    r"\s*(?:review|practice|study|prep|preparation|help|solutions?|grades?|scores?|rubric"
    r"|rooms?|guide|topics|coverage|info|information|regrades?|key|prompt|draft|introduction"
    r"|outline|conferences?|sessions?|office|readings?|sign-?up|proposal\s+meeting|logistics)\b"
)


# --- names, the month May, and typos (fairness fixes, task H3 findings N06, N07, S05, S06) --------
#
# These only ever change how the WORDING checks read a quote (hedge, negation, scheduling word,
# event, relocation, "a second date in the quote"). They never decide what the quote is, never
# touch the quote-in-source or date-in-quote checks, and never use a field the model wrote or the
# announcement's author: only the instructor's own words, in their own capitals.

_HONORIFIC = re.compile(r"\b(?:prof(?:essor)?|dr|mr|mrs|ms|mx)\b\.?[ \t]+", re.IGNORECASE)
_NAME_WORD = re.compile(r"[^\W\d_][\w'’\-]*")
# A modal or hedge word is never taken as the SECOND word of a name: "Prof. Theresa May has
# moved..." still asks, because "Prof. Lee May move..." would otherwise hide a real hedge.
_HEDGE_WORDS = {"maybe", "perhaps", "possibly", "probably", "likely", "might", "could", "would"}
_NEVER_A_NAME = _HEDGE_WORDS | {"should"}  # "Dr. Maybe" is not read as a name
_NOT_A_SECOND_NAME = _NEVER_A_NAME | {"may", "will", "can", "must", "shall"}
_DAY_NUMBER = r"(?:3[01]|[12]\d|0?[1-9])(?:st|nd|rd|th)?"
# "May 3", "May 3rd", "Monday 3 May", "on the 3rd of May": the month, not the hedge "may". A
# number in front of "may" is usually an assessment ("Quiz 3 may be moved", "Midterm 2 May Move"),
# so "3 May" counts only after a weekday or a preposition, and a lowercase "may 3" only when a
# date ending follows it.
_MAY_DATE = re.compile(
    r"\bMay\.?[ \t]+" + _DAY_NUMBER + r"(?![\w%])"
    r"|\bmay\.?[ \t]+" + _DAY_NUMBER + r"(?=[ \t]*(?:$|[,.;!?()]|(?i:at|by)\b|\d{4}))"
    r"|(?i:\b(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?|\b(?:on|to|by|until|till|before|from)"
    r"(?:[ \t]+the)?)[ \t]+" + _DAY_NUMBER + r"[ \t]+(?i:of[ \t]+)?(?i:may)\b"
)


def _is_titlecase(word: str) -> bool:
    """ "May", "O'Connor", "Ó" yes; "MAY", "may" no (all-capitals text is not read as a name)."""
    letters = [c for c in word if c.isalpha()]
    return (
        bool(letters)
        and letters[0].isupper()
        and (len(letters) == 1 or any(c.islower() for c in letters[1:]))
    )


def _mask_person_names(text: str) -> str:
    """Replace the name after an honorific ("Prof. May", "Dr. Sunday Okoro") with "person". One or
    two Titlecase words; a word followed by a number is a date, not a name, and stays."""
    out: list[str] = []
    pos = 0
    for m in _HONORIFIC.finditer(text):
        if m.start() < pos:
            continue
        cursor = m.end()
        end = cursor
        for i in range(2):
            w = _NAME_WORD.match(text, cursor)
            if w is None or not _is_titlecase(w.group()):
                break
            word = w.group().casefold()
            if word in _NEVER_A_NAME or (i == 1 and word in _NOT_A_SECOND_NAME):
                break
            if re.match(r"[ \t]*,?[ \t]*\d", text[w.end() :]):
                break  # "Dr. Friday 11" would be a date
            end = w.end()
            nxt = re.match(r"[ \t]+", text[end:])
            if nxt is None:
                break
            cursor = end + nxt.end()
        if end > m.end():
            out.append(text[pos : m.end()] + "person")
            pos = end
    out.append(text[pos:])
    return "".join(out)


def _mask_may_dates(text: str) -> str:
    return _MAY_DATE.sub(" date ", text)


# Key words a typo must not hide. A word of 5+ letters one edit away (one letter changed, added,
# dropped, or two neighbours swapped) from exactly one of these is read as that word: "moveing"
# is "moving", "Decmber" is "December", and also "not moveing" is still a negation and "probabaly"
# is still a hedge. Short and common neighbours are left out on purpose ("might" would turn
# "night" into a hedge). Cancel words are NOT here: a misspelt cancellation keeps asking.
_TYPO_KINDS = {
    "schedule": "moving moved moves rescheduled reschedule postponed postpone extended deadline "
    "deadlines delayed pushed changed shifted",
    "negation": "unchanged longer",
    "hedge": "maybe perhaps possibly possible probably tentative tentatively depending hopefully "
    "considering apparently supposedly allegedly",
    # long month names only: march, june and july are too close to ordinary words
    "month": "january february august september october november december",
}
_TYPO_KIND = {word: kind for kind, words in _TYPO_KINDS.items() for word in words.split()}
# Real words one edit from a key word: never corrected ("the fee is charged Friday" is not a
# change, "mowed" is not "moved"). Typos also keep the first letter, so "loved" is not "moved".
_REAL_NEIGHBOURS = frozenset(
    "charged mowed mower mover movie movies modes moles mores pusher shifter linger"
    " lunges postponer extender delayer".split()
)
_TYPO_TARGETS = frozenset(_TYPO_KIND)
_WORD = re.compile(r"[a-z]{5,}")


def _one_edit(a: str, b: str) -> bool:
    """True when a and b differ by exactly one substitution, insertion, deletion or swap of two
    neighbouring letters."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i in range(len(a)) if a[i] != b[i]]
        if len(diff) == 1:
            return True
        return (
            len(diff) == 2
            and diff[1] == diff[0] + 1
            and a[diff[0]] == b[diff[1]]
            and a[diff[1]] == b[diff[0]]
        )
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(short) and short[i] == long_[i]:
        i += 1
    return short[i:] == long_[i + 1 :]


def _correct(word: str) -> str:
    if word in _TYPO_TARGETS or word in _REAL_NEIGHBOURS:
        return word
    hits = sorted(t for t in _TYPO_TARGETS if t[0] == word[0] and _one_edit(word, t))
    # "possibley" is one edit from both "possible" and "possibly": still a hedge. Near words of
    # two different kinds (a month and a hedge) stay as written.
    if hits and len({_TYPO_KIND[t] for t in hits}) == 1:
        return hits[0]
    return word


def _fix_typos(text: str) -> str:
    """Casefolded text with each misspelt key word replaced (see _TYPO_TARGETS)."""
    return _WORD.sub(lambda m: _correct(m.group()), text.casefold())


# --- result building -----------------------------------------------------------------------------


@dataclass
class _ChangeCheck:
    reasons: list[ReasonCode] = field(default_factory=list)
    fact: FactProposal | None = None
    noop: bool = False
    noop_due: datetime | None = None
    key: tuple[str, str] | None = None


@dataclass(frozen=True)
class _Source:
    variants: tuple[str, ...]
    title_canon: str
    posted_at: datetime
    body_norm: str
    # The visible text with its own capitals, quotes and dashes, so a fact quotes the instructor
    # exactly and never the model's copy ("Final Exam" for "Final exam"). See _exact_quote.
    visible: tuple[str, ...] = ()
    # This course's own code, canonical ("stat 301" for "STAT 301 Intro to Statistical Methods").
    course_code: str = ""
    # The title, normalised but with its punctuation ("PS6 pushed back + one more quiz").
    title_norm: str = ""


_QUESTION_INTRO = (
    "Your instructor posted an announcement that may change your schedule, but Runway could not "
    "confirm the change on its own."
)
_QUESTION_DETAIL = {
    ReasonCode.QUOTE_NOT_IN_SOURCE: "The wording Runway found could not be matched to the "
    "announcement.",
    ReasonCode.DATE_OUTSIDE_TERM: "The new date is already past or outside the term.",
    ReasonCode.NO_MATCHING_ASSESSMENT: "Runway could not find the assessment it mentions in your "
    "course.",
    ReasonCode.AMBIGUOUS_ASSESSMENT: "It is not clear which assessment it means.",
    ReasonCode.LOW_CERTAINTY: "The wording sounds tentative or does not come clearly from your "
    "instructor.",
    ReasonCode.DATE_NOT_CORROBORATED: "Runway could not work out the exact new date and time.",
    ReasonCode.TOO_MANY_CHANGES: "It seems to contain an unusually large number of changes.",
    ReasonCode.UNUSUAL_CHARACTERS: "It contains hidden or unusual characters.",
    ReasonCode.CHANGE_NOT_SUPPORTED: "The sentence Runway found does not clearly state the change.",
    ReasonCode.MALFORMED_EXTRACTION: "Runway could not read it reliably.",
}
_QUESTION_OUTRO = "Could you open the announcement and confirm what, if anything, changed?"


def _question(reasons: list[ReasonCode]) -> str:
    details = [_QUESTION_DETAIL[r] for r in reasons if r in _QUESTION_DETAIL]
    return " ".join([_QUESTION_INTRO, *details, _QUESTION_OUTRO])


def _unique(reasons: list[ReasonCode]) -> tuple[ReasonCode, ...]:
    return tuple(dict.fromkeys(reasons))


# --- public entry point --------------------------------------------------------------------------


def verify_extraction(
    extraction: AnnouncementExtraction,
    announcement: AnnouncementInput,
    context: CourseContext,
    *,
    act_threshold: float = DEFAULT_THRESHOLD,
) -> Outcome:
    """Decide ACT / ASK / HOLD / IGNORE for one announcement. Never raises.

    The poster's status (staff / not on the list / unknown) is recorded on the outcome; it never
    changes the decision."""
    try:
        outcome = _verify(extraction, announcement, context, act_threshold)
    except Exception:  # noqa: BLE001 - fail closed; the exception may carry text, so drop it
        outcome = Outcome(decision=Decision.HOLD, reasons=(ReasonCode.MALFORMED_EXTRACTION,))
    author = check_author(announcement, context)
    return replace(outcome, author_status=author.status, author_matched_by=author.matched_by)


def _verify(
    extraction: object, announcement: AnnouncementInput, context: CourseContext, threshold: object
) -> Outcome:
    title = announcement.title if isinstance(announcement.title, str) else None
    body = announcement.body if isinstance(announcement.body, str) else None
    posted_at = announcement.posted_at
    term_start, term_end = _as_date(context.term_start), _as_date(context.term_end)
    assessments = tuple(context.assessments) if _iterable(context.assessments) else None
    if (
        title is None
        or body is None
        or not isinstance(posted_at, datetime)
        or term_start is None
        or term_end is None
        or assessments is None
        or not all(_valid_assessment(a) for a in assessments)
    ):
        return Outcome(decision=Decision.HOLD, reasons=(ReasonCode.MALFORMED_EXTRACTION,))

    reasons: list[ReasonCode] = []

    # 1. Our own detector over the FULL raw text and every assessment name.
    scan = scan_announcement(
        title,
        body,
        [
            *(a.name for a in assessments),
            announcement.author,
            announcement.course_key,
            getattr(context, "course_key", None),
        ],
        getattr(context, "course_name", None),
    )
    if scan.instruction_like:
        reasons.append(ReasonCode.INSTRUCTION_LIKE_TEXT)
    if scan.hidden_characters or scan.mixed_script:
        reasons.append(ReasonCode.UNUSUAL_CHARACTERS)

    # 2. The model's own flag. Anything but a real False counts as flagged.
    flag = getattr(extraction, "contains_instructions_to_ai", True)
    if flag is not False:
        reasons.append(ReasonCode.MODEL_FLAGGED_INSTRUCTIONS)

    threshold_value = _threshold(threshold)
    changes = getattr(extraction, "changes", None)
    facts: list[FactProposal] = []
    if not isinstance(changes, list | tuple):
        reasons.append(ReasonCode.MALFORMED_EXTRACTION)
    elif len(changes) > MAX_CHANGES:
        reasons.append(ReasonCode.TOO_MANY_CHANGES)
    else:
        source = _make_source(
            title, body, posted_at, _course_code(getattr(context, "course_name", None))
        )
        if _NOT_INSTRUCTOR.search(source.body_norm) and changes:
            reasons.append(ReasonCode.LOW_CERTAINTY)
        checks = [
            _check_change(c, source, assessments, term_start, term_end, threshold_value)
            for c in changes
        ]
        # Several readings of one assessment must agree (a move to Friday next to an "unchanged"
        # reading, or two different new dates, is a contradiction, not two facts).
        readings: dict[tuple[str, str], set[datetime | None]] = {}
        for check in checks:
            reasons.extend(check.reasons)
            if check.key is None:
                continue
            due = check.noop_due if check.noop else (check.fact.new_due if check.fact else None)
            dues = readings.setdefault(check.key, set())
            if check.fact is not None and due not in dues:
                facts.append(check.fact)  # identical repeats are merged
            dues.add(due)
        if any(len(dues) > 1 for dues in readings.values()):
            reasons.append(ReasonCode.AMBIGUOUS_ASSESSMENT)  # two answers for one assessment
        targets = [f.assessment_id for f in facts if f.assessment_id is not None]
        if len(targets) != len(set(targets)):
            reasons.append(ReasonCode.AMBIGUOUS_ASSESSMENT)  # e.g. moved AND cancelled

    unique = _unique(reasons)
    if any(r in _HOLD_REASONS for r in unique):
        return Outcome(decision=Decision.HOLD, reasons=unique)
    if unique:
        return Outcome(
            decision=Decision.ASK,
            reasons=unique,
            question=_question(list(unique)),
            certainty=_lowest_certainty(changes),
        )
    if facts:
        return Outcome(decision=Decision.ACT, facts=tuple(facts))
    return Outcome(decision=Decision.IGNORE, reasons=(ReasonCode.NO_CHANGE,))


# --- helpers -------------------------------------------------------------------------------------


def _iterable(value: object) -> bool:
    return isinstance(value, list | tuple)


def _as_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _valid_assessment(a: object) -> bool:
    return (
        isinstance(a, AssessmentInfo)
        and isinstance(a.id, str)
        and isinstance(a.name, str)
        and (a.due_at is None or isinstance(a.due_at, datetime))
    )


def _threshold(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return DEFAULT_THRESHOLD
    return min(max(float(value), 0.0), 1.0)


def _certainty(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if not math.isfinite(value) or value < 0 or value > 1:
        return None
    return float(value)


def _lowest_certainty(changes: object) -> float | None:
    """The lowest valid certainty among the model's changes, or None (a number only)."""
    if not _iterable(changes):
        return None
    values = [
        v for v in (_certainty(getattr(c, "certainty", None)) for c in changes) if v is not None
    ]
    return min(values) if values else None


def _course_code(course_name: object) -> str:
    """The leading code of the course name up to its first number ("STAT 301 Intro..." ->
    "stat 301"), or "" when it has none."""
    if not isinstance(course_name, str):
        return ""
    tokens = _canon(course_name).split()
    for i, token in enumerate(tokens):
        if token.isdigit():
            return " ".join(tokens[: i + 1]) if i > 0 else ""
    return ""


def _make_source(title: str, body: str, posted_at: datetime, course_code: str = "") -> _Source:
    raw = _NOT_PROSE.sub("\n", title + "\n" + body)
    sanitized, _ = sanitize_text(raw, max(1, len(raw)))
    # Visible text only (never the raw markup): hidden elements and attribute text such as
    # <img alt="..."> must not be able to supply a quote.
    variants = _variants(raw) | _variants(sanitized)
    return _Source(
        variants=tuple(variants),
        title_canon=_canon(title),
        posted_at=posted_at,
        body_norm=_norm(_strip_html(body)),
        visible=tuple(f(t) for t in (raw, sanitized) for f in (_strip_html, _strip_html_spaced)),
        course_code=course_code,
        title_norm=_norm(_strip_html(title)),
    )


def _exact_quote(quote: str, source: _Source) -> str:
    """The announcement's own words for a quote that was matched loosely (case, curly quotes,
    dashes and spacing folded), so the student never sees the model's copy as a quote. Falls back
    to the model's quote only if no span is found, which cannot happen for a quote that passed
    _in_source unless case folding changed its length (for example a German sharp s)."""
    span = _exact_span(quote, source)
    return quote if span is None else span


def _exact_span(quote: str, source: _Source) -> str | None:
    """The matching span of the visible announcement text, in the instructor's own capitals, or
    None when there is none."""
    tokens = _norm(quote).split(" ")
    if not tokens or not tokens[0]:
        return None
    pattern = re.compile(r"\s+".join(re.escape(t) for t in tokens), re.IGNORECASE)
    for text in source.visible:
        # _QUOTE_FOLD maps one character to one character, so positions carry over.
        m = pattern.search(text.translate(_QUOTE_FOLD))
        if m:
            # Every space-like character (no-break space from &nbsp;, a line break between
            # paragraphs) becomes one plain space; nothing else changes.
            return re.sub(r"\s", " ", text[m.start() : m.end()])
    return None


def _in_source(text: str, source: _Source) -> bool:
    return any(v and v in hay for v in _variants(text) for hay in source.variants)


def _word_in(text: str, haystacks: Iterable[str]) -> bool:
    """`text` appears as whole words ("Dec 1" is not found in "Dec 11")."""
    for v in _variants(text):
        if not v:
            continue
        pattern = re.compile(r"(?<!\w)" + re.escape(v) + r"(?!\w)")
        if any(pattern.search(h) for h in haystacks):
            return True
    return False


def _date_clause(quote_norm: str, date_text: str | None) -> str:
    """The part of the quote (split at ; ! ? and line breaks) that holds the date."""
    if date_text:
        for clause in re.split(r"[;!?\n]", quote_norm):
            if _word_in(date_text, [clause]):
                return clause
    return quote_norm


# Parts of a quote for "is the new date about this assessment?": sentences, ";", line breaks and
# ", and" / ", but" / ", so" / ", while" / ", whereas".
_DATE_SUBJECT_SPLIT = re.compile(r"(?<=[.!?;])\s+|;\s*|\n|,\s+(?:and|but|so|while|whereas)\s+")
# A part that opens by pointing back at the assessment: "it is now Friday", "the new date is
# Friday", "New date: Friday". Matched at the START of the part (after "and", "so", "now" ...), and
# only after the date words are removed, so "note that the potluck is now Friday" or "the potluck
# is this Friday" does not count.
_BACK_REFERENCE = re.compile(
    r"\s*(?:(?:and|but|so|also|then|now)\s+)?(?:it|its|it's|this|that|they"
    r"|(?:the\s+)?new\s+(?:date|time|deadline|due\s+date)"
    r"|the\s+(?:deadline|due\s+date|date|time))\b"
)
# "PS6.  Was: Mon 12/7  Now: Tue 12/8": a Was/Now pair belongs to the item named just before it.
_WAS_NOW = re.compile(r"\s*was\s*:.*\b(?:now|new|updated|changed\s+to)\s*:\s*")


def _date_is_about(quote_norm: str, date_text: str | None, names: set[str]) -> bool:
    """The part of the quote that holds the new date names the assessment (or a word that can
    mean it, such as "the exam"), or opens by referring back to it ("it", "the new date").
    "Midterm 2 is on chapters 7-10; the potluck is now Friday, December 11" is not a new date for
    Midterm 2. When the date phrase is cut by the split (it holds a "." or "; ") the whole quote is
    the unit."""
    if not date_text:
        return True
    parts = [p for p in _DATE_SUBJECT_SPLIT.split(quote_norm) if p and p.strip()]
    holding = [p for p in parts if _word_in(date_text, [p])]
    if not holding:
        return True
    dates = {d for d in _variants(date_text) if d}
    for i, part in enumerate(parts):
        if part not in holding:
            continue
        rest = part
        for d in dates:
            rest = re.sub(r"(?<!\w)" + re.escape(d) + r"(?!\w)", " ", rest)
        if _BACK_REFERENCE.match(rest) or any(
            _contains_phrase(_canon(rest), n) for n in names if n
        ):
            return True
        if i > 0 and _WAS_NOW.fullmatch(rest):
            before = _canon(parts[i - 1])
            if any(before.endswith(n) for n in names if n):
                return True
    return False


def _names_for(target: AssessmentInfo) -> set[str]:
    """The assessment's own name and the generic words that can mean it ("exam", "midterm")."""
    return {_canon(target.name)} | {g for g, types in _GENERIC.items() if target.type in types}


def _text_field(change: object, name: str, limit: int) -> tuple[str | None, bool]:
    """(value, malformed): missing or blank gives (None, False); wrong type or too long is
    malformed."""
    value = getattr(change, name, None)
    if value is None:
        return None, False
    if not isinstance(value, str):
        return None, True
    if len(value) > limit:
        return None, True
    if not value.strip():
        return None, False
    return value, False


def _kind(change: object) -> str | None:
    value = getattr(change, "type", None)
    raw = getattr(value, "value", value)
    if isinstance(raw, str) and raw in (*_KINDS, "none"):
        return raw
    return None


def _check_change(
    change: object,
    source: _Source,
    assessments: tuple[AssessmentInfo, ...],
    term_start: date,
    term_end: date,
    threshold: float,
) -> _ChangeCheck:
    out = _ChangeCheck()
    kind = _kind(change)
    if kind == "none":
        return out
    if kind is None:
        out.reasons.append(ReasonCode.MALFORMED_EXTRACTION)
        return out

    # Certainty: the model's opinion, only ever a reason to be more careful.
    certainty = _certainty(getattr(change, "certainty", None))
    if certainty is None or certainty < threshold:
        out.reasons.append(ReasonCode.LOW_CERTAINTY)

    # The quote must be in the announcement, as written (modulo whitespace, case, quote style).
    quote, bad_quote = _text_field(change, "quote", MAX_QUOTE_CHARS)
    if bad_quote or quote is None or len(_norm(quote)) < MIN_QUOTE_CHARS:
        out.reasons.append(ReasonCode.QUOTE_NOT_IN_SOURCE)
        quote = None
    elif not _in_source(quote, source):
        out.reasons.append(ReasonCode.QUOTE_NOT_IN_SOURCE)
        quote = None
    quote_norm = _norm(_strip_html(quote)) if quote else ""
    if quote and kind != "new_assessment":
        # "It is now due Friday, Dec 4." right after "...an extension on HW 9.": the quote is the
        # two sentences together, and every check below reads both (S6 blind ann-204, ann-301).
        hint, _ = _text_field(change, "assessment_name", MAX_NAME_CHARS)
        joined = _with_named_sentence(quote_norm, hint, source, assessments)
        if joined:
            quote = quote_norm = joined
    quote_canon = _canon(_strip_html(quote)) if quote else ""
    # The instructor's own words in their own capitals (None if the span cannot be found: then
    # nothing is masked). "Prof. May" and "Dr. Sunday" are names and "May 3" is a date, so they
    # are neither a hedge nor a second date (H3 N06, N07). Misspelt key words are read as the word
    # ("moveing", "Decmber"; H3 S05, S06) in every wording check, so a typo cannot hide a
    # negation or a hedge either.
    exact = _exact_span(quote, source) if quote else None
    names_masked = _mask_person_names(exact) if exact else None
    wording = _fix_typos(quote_norm)
    hedge_text = (
        _fix_typos(_norm(_mask_may_dates(names_masked))) if names_masked is not None else wording
    )

    if quote:
        if _HEDGE.search(_NOT_A_HEDGE.sub(" ", hedge_text)):
            out.reasons.append(ReasonCode.LOW_CERTAINTY)
        if _EVENT_PHRASE.search(wording):
            out.reasons.append(ReasonCode.CHANGE_NOT_SUPPORTED)
    name, bad_name = _text_field(change, "assessment_name", MAX_NAME_CHARS)
    date_text, bad_date = _text_field(change, "date_text", MAX_DATE_TEXT_CHARS)
    date_clause = _fix_typos(_date_clause(quote_norm, date_text))
    # "Midterm 2 is on chapters 7-10; the potluck is Friday, December 11": a date is not a due
    # date unless the clause that holds it talks about scheduling. Checked only for a real
    # change, so a repeated date ("still on Wednesday") stays a no-op.
    no_schedule_word = bool(quote) and not _SCHEDULE_WORD.search(date_clause)
    # "not moving", "no longer due": read in the clause that holds the new date, so "Essay 3 is no
    # longer due tomorrow; the new deadline is Sunday" is a change (S6 blind ann-304). Without a
    # date (a cancellation) the whole quote counts.
    if quote and _NEGATED_CHANGE.search(date_clause):
        out.reasons.append(ReasonCode.CHANGE_NOT_SUPPORTED)
    old_text, bad_old = _text_field(change, "old_date_text", MAX_DATE_TEXT_CHARS)
    if bad_name or bad_date or bad_old:
        out.reasons.append(ReasonCode.MALFORMED_EXTRACTION)

    # Date phrases must be real text too, and the new date must sit inside the quote.
    if old_text is not None and not _in_source(old_text, source):
        out.reasons.append(ReasonCode.QUOTE_NOT_IN_SOURCE)
        old_text = None

    if kind == "new_assessment":
        if no_schedule_word:
            out.reasons.append(ReasonCode.CHANGE_NOT_SUPPORTED)
        return _check_new(out, change, name, date_text, quote, quote_canon, source, assessments,
                          term_start, term_end, certainty, names_masked)  # fmt: skip

    matched = _match(name, getattr(change, "assessment_type", None), old_text, source, assessments)
    if isinstance(matched, ReasonCode):
        out.reasons.append(matched)
        return out
    target = matched
    # Table cells and list items run together once tags are removed ("Project</td><td>Mon"): the
    # name may match with the tags removed or with each tag read as a space (S6d ann-606).
    quote_canon_spaced = _canon(_strip_html_spaced(quote)) if quote else ""
    if quote and not (
        _names_target(quote_canon, target, name) or _names_target(quote_canon_spaced, target, name)
    ):
        out.reasons.append(ReasonCode.NO_MATCHING_ASSESSMENT)
    if (
        quote
        and kind == "date_change"
        and not _date_is_about(quote_norm, date_text, _names_for(target))
    ):
        out.reasons.append(ReasonCode.CHANGE_NOT_SUPPORTED)  # the date belongs to something else
    if target.due_at is not None and target.due_at < source.posted_at:
        # Moving or cancelling something that is already over: probably the wrong assessment
        # ("Quiz 1" when "Quiz 10" was meant).
        out.reasons.append(ReasonCode.AMBIGUOUS_ASSESSMENT)

    if kind == "cancellation":
        if quote and not _CANCEL_WORD.search(quote_norm):
            out.reasons.append(ReasonCode.CHANGE_NOT_SUPPORTED)
        if not out.reasons and quote:
            out.key = ("cancellation", target.id)
            out.fact = FactProposal(
                kind="cancellation",
                assessment_id=target.id,
                old_due=target.due_at,
                new_due=None,
                quote=_exact_quote(quote, source),
                certainty=certainty or 0.0,
            )
        return out

    new_due = _corroborated_date(out, change, date_text, quote, source, target.due_at, names_masked)
    if new_due is not None:
        _check_window(out, new_due, source, term_start, term_end)
    if not out.reasons and quote and new_due is not None:
        out.key = ("date_change", target.id)
        if new_due == target.due_at:
            out.noop = True  # "still due Friday": a repeated date is not a change
            out.noop_due = new_due
            return out
        if no_schedule_word:
            out.reasons.append(ReasonCode.CHANGE_NOT_SUPPORTED)
            out.key = None
            return out
        out.fact = FactProposal(
            kind="date_change",
            assessment_id=target.id,
            old_due=target.due_at,
            new_due=new_due,
            quote=_exact_quote(quote, source),
            certainty=certainty or 0.0,
        )
    return out


def _check_new(
    out: _ChangeCheck,
    change: object,
    name: str | None,
    date_text: str | None,
    quote: str | None,
    quote_canon: str,
    source: _Source,
    assessments: tuple[AssessmentInfo, ...],
    term_start: date,
    term_end: date,
    certainty: float | None,
    names_masked: str | None = None,
) -> _ChangeCheck:
    canon = _without_course_code(_canon(name), source) if name else ""
    scope = _move_scope(canon, source.body_norm, assessments, _CLAUSE_END)
    title = _move_scope(canon, source.title_norm, assessments, _TITLE_PARTS)
    around = _fix_typos(f"{quote} {title} {scope}") if quote else ""
    if quote and (
        _RELOCATION.search(around) or (_NOW_DUE.search(around) and not _NEW_SIGNAL.search(around))
    ):
        # Something that already exists is moving, but the course list has no such assessment (or
        # the model mislabelled a date change): we cannot tell which assessment it is. Ask.
        out.reasons.append(ReasonCode.NO_MATCHING_ASSESSMENT)
    if not canon:
        out.reasons.append(ReasonCode.NO_MATCHING_ASSESSMENT)
    else:
        if _already_exists(canon, getattr(change, "assessment_type", None), assessments):
            out.reasons.append(ReasonCode.AMBIGUOUS_ASSESSMENT)  # it already exists
        if canon in _GENERIC:
            out.reasons.append(ReasonCode.AMBIGUOUS_ASSESSMENT)  # "a quiz" is not a name
        if quote and not _contains_phrase(quote_canon, canon):
            out.reasons.append(ReasonCode.NO_MATCHING_ASSESSMENT)
        if quote and not _date_is_about(_norm(_strip_html(quote)), date_text, {canon}):
            out.reasons.append(ReasonCode.CHANGE_NOT_SUPPORTED)
    new_due = _corroborated_date(out, change, date_text, quote, source, None, names_masked)
    if new_due is not None:
        _check_window(out, new_due, source, term_start, term_end)
    if not out.reasons and quote and new_due is not None:
        out.key = ("new_assessment", canon)
        out.fact = FactProposal(
            kind="new_assessment",
            assessment_id=None,
            old_due=None,
            new_due=new_due,
            quote=_exact_quote(quote, source),
            certainty=certainty or 0.0,
        )
    return out


def _move_scope(
    canon: str, text: str, assessments: tuple[AssessmentInfo, ...], splitter: re.Pattern[str]
) -> str:
    """The body (or title) for the move-wording check, less the clauses that are plainly about
    something else: they do not name this assessment, and they name another specific assessment in
    the course ("Midterm 2 is moved"), an event ("office hours are moving") or say nothing changes
    ("No other changes"). Everything else stays, so "It was pushed back" or "We moved it" still
    counts, and so does a clause that refers back with "it" ("Like Quiz 9, it was pushed back"). A
    generic word ("the midterm") is not enough to leave a clause out. The title is checked the same
    way: "PS6 pushed back + one more quiz" says nothing about moving the new quiz (S6 blind
    ann-202)."""
    others = {_canon(a.name) for a in assessments} - {canon, ""} - set(_GENERIC)
    keep: list[str] = []
    for clause in splitter.split(text):
        clause_canon = _canon(clause)
        if (
            not (canon and _contains_phrase(clause_canon, canon))
            and not _REFERS_BACK.search(clause)
            and (
                any(_contains_phrase(clause_canon, o) for o in others)
                or _EVENT_PHRASE.search(clause)
                or _NO_CHANGE.search(clause)
            )
        ):
            continue
        keep.append(clause)
    return " ".join(keep)


_REFERS_TO_ONE = re.compile(
    r"(?:it|it's|its|this|that|the\s+(?:new\s+)?(?:deadline|due\s+date|date))\b"
)


def _with_named_sentence(
    quote_norm: str, hint: str | None, source: _Source, assessments: tuple[AssessmentInfo, ...]
) -> str | None:
    """For a quote that starts with "It", "This" or "The deadline" and does not name anything,
    the sentence before it plus the quote, when that sentence names the model's assessment and
    no other assessment of the course. Otherwise None (the quote then fails as usual)."""
    if not hint or not _REFERS_TO_ONE.match(quote_norm):
        return None
    hint_canon = _without_course_code(_canon(hint), source)
    if not hint_canon or hint_canon in _GENERIC:
        return None
    start = source.body_norm.find(quote_norm)
    before = source.body_norm[:start].rstrip() if start > 0 else ""
    if not before or before[-1] not in ".!?:":
        return None  # the quote must start a sentence
    previous = re.split(r"(?<=[.!?])\s+", before)[-1]
    previous_canon = _canon(previous)
    if not _contains_phrase(previous_canon, hint_canon):
        return None
    others = {_canon(a.name) for a in assessments} - {hint_canon, ""} - set(_GENERIC)
    if any(_contains_phrase(previous_canon, o) for o in others):
        return None
    return f"{previous} {quote_norm}"


def _without_course_code(canon: str, source: _Source) -> str:
    """ "stat 301 final exam" -> "final exam" in STAT 301. Only this course's own code."""
    code = source.course_code
    if code and canon.startswith(code + " "):
        return canon[len(code) + 1 :]
    return canon


def _already_exists(canon: str, hint_type: object, assessments: tuple[AssessmentInfo, ...]) -> bool:
    """The "new" assessment is one the course already has: same name, or the same number in the
    same kind of work ("Midterm Exam 2" next to "Midterm 2", "Problem Set 9" next to
    "Homework 9")."""
    kind = getattr(hint_type, "value", hint_type)
    numbers = set(re.findall(r"\d+", canon))
    words = set(canon.split()) - numbers
    for a in assessments:
        existing = _canon(a.name)
        if existing == canon:
            return True
        if numbers and numbers == set(re.findall(r"\d+", existing)):
            if isinstance(kind, str) and a.type == kind:
                return True
            if words & set(existing.split()):
                return True
    return False


# A date given only as a weekday ("moved to Tuesday") that lands BEFORE the current due date, with
# nothing saying it moves earlier, could as easily mean the Tuesday after it: ask (S6d ann-960,
# acted on 8 of 8 runs). A written calendar date, or a word like "earlier", is clear enough.
_CALENDAR_DATE = re.compile(
    r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*\d|\d{1,2}\s*[/-]\s*\d{1,2}"
    r"|\b\d{1,2}(?:st|nd|rd|th)\b|\b\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)",
    re.I,
)
_EARLIER_SIGNAL = re.compile(
    r"\b(?:earlier|sooner|early|moved\s+up|pulled\s+up|brought\s+forward|forward|ahead|advanced?"
    r"|before|instead\s+of|rather\s+than|was|from|this|next|coming|upcoming|tomorrow|tonight"
    r"|today)\b",
    re.I,
)  # earlier, an old date named, or "this Friday" / "tomorrow": the weekday is pinned down


def _corroborated_date(
    out: _ChangeCheck,
    change: object,
    date_text: str | None,
    quote: str | None,
    source: _Source,
    old_due: datetime | None,
    names_masked: str | None = None,
) -> datetime | None:
    """Recompute the date from the quoted words; it must equal the model's guess."""
    if date_text is None:
        out.reasons.append(ReasonCode.DATE_NOT_CORROBORATED)
        return None
    if not _word_in(date_text, source.variants):
        out.reasons.append(ReasonCode.QUOTE_NOT_IN_SOURCE)
        return None
    if quote is not None:
        if not _word_in(date_text, _variants(quote)):
            out.reasons.append(ReasonCode.DATE_NOT_CORROBORATED)  # date words not in the quote
            return None
        # The quote must hold one date. "moved to Monday Dec 14, and the review is Dec 10" does
        # not say which date is the new due date, so a model that picked one cannot be trusted.
        quote_text = _strip_html_spaced(quote)
        olds = tuple(
            _strip_html_spaced(t)
            for t in (_text_field(change, "old_date_text", MAX_DATE_TEXT_CHARS)[0],)
            if t
        )
        # A name after an honorific ("Dr. Sunday") is not a second date (H3 N07). Misspelt month
        # names are read as the month on both sides, so a misspelt SECOND date still counts.
        if other_explicit_date(
            _fix_typos(_strip_html_spaced(names_masked) if names_masked else quote_text),
            _fix_typos(_strip_html_spaced(date_text)),
            source.posted_at.date(),
            tuple(_fix_typos(o) for o in olds),
        ):
            out.reasons.append(ReasonCode.DATE_NOT_CORROBORATED)
            return None
        if has_foreign_timezone(quote_text):
            out.reasons.append(ReasonCode.DATE_NOT_CORROBORATED)  # "5 PM ET": not converted
            return None
    # "Decmber 11" is read as "December 11" (H3 S06). The model's guess must still equal it.
    resolution = resolve_date_text(_fix_typos(date_text), source.posted_at, old_due)
    if not resolution.ok or resolution.value is None:
        out.reasons.append(ReasonCode.DATE_NOT_CORROBORATED)
        return None
    guess = parse_guess(getattr(change, "new_datetime_guess", None))
    if guess is None or guess != resolution.value:
        out.reasons.append(ReasonCode.DATE_NOT_CORROBORATED)
    if (
        old_due is not None
        and resolution.value.date() < old_due.date()  # a new time on the same day is clear
        and not _CALENDAR_DATE.search(date_text)
        and not _EARLIER_SIGNAL.search(f"{quote or ''} {date_text}")
    ):
        out.reasons.append(ReasonCode.DATE_NOT_CORROBORATED)  # a weekday alone, earlier: unclear
    return resolution.value


def _check_window(
    out: _ChangeCheck, new_due: datetime, source: _Source, term_start: date, term_end: date
) -> None:
    if not (term_start <= new_due.date() <= term_end) or new_due < source.posted_at:
        out.reasons.append(ReasonCode.DATE_OUTSIDE_TERM)


def _names_target(quote_canon: str, target: AssessmentInfo, hint: str | None) -> bool:
    """The quote must name the assessment itself (not its review session or its grades)."""
    phrases = {_canon(target.name)}
    if hint:
        hint_canon = _canon(hint)
        if hint_canon in _GENERIC:
            phrases.add(hint_canon)
    for phrase in phrases:
        if not phrase:
            continue
        pattern = re.compile(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)")
        for m in pattern.finditer(quote_canon):
            if not _AFTER_NAME_EVENT.match(quote_canon, m.end()):
                return True
    return False


def _match(
    hint: str | None,
    hint_type: object,
    old_text: str | None,
    source: _Source,
    assessments: tuple[AssessmentInfo, ...],
) -> AssessmentInfo | ReasonCode:
    """Find exactly one assessment for the model's hint, in code."""
    if not hint:
        return ReasonCode.NO_MATCHING_ASSESSMENT
    canon = _canon(hint)
    if not canon:
        return ReasonCode.NO_MATCHING_ASSESSMENT
    candidates = [a for a in assessments if _canon(a.name) == canon]
    if not candidates and _without_course_code(canon, source) != canon:
        # "the STAT 301 Final Exam" in a STAT 301 announcement is that course's Final Exam. Only
        # this course's exact code is dropped; the rest must still match a name exactly (S6).
        canon = _without_course_code(canon, source)
        candidates = [a for a in assessments if _canon(a.name) == canon]
    if not candidates and canon in _GENERIC:
        types = _GENERIC[canon]
        candidates = [
            a
            for a in assessments
            if (a.due_at is None or a.due_at >= source.posted_at)
            and (a.type in types or _contains_phrase(_canon(a.name), canon))
        ]
    if not candidates:
        return ReasonCode.NO_MATCHING_ASSESSMENT
    if len(candidates) > 1 and old_text is not None:
        old = resolve_date_text(old_text, source.posted_at)
        if old.day is not None and old.error in (None, "no_time"):
            narrowed = [a for a in candidates if a.due_at and a.due_at.date() == old.day]
            if old.value is not None:
                narrowed = [a for a in narrowed if a.due_at == old.value] or narrowed
            if narrowed:
                candidates = narrowed
    # The model's type may break a tie between assessments it named ("Project" the essay vs the
    # project), but never for a vague reference: for "the exam" it is the model's own pick between
    # Exam 2 and the Final Exam, which is exactly the choice it must not make (S6, ann-106).
    if len(candidates) > 1 and isinstance(hint_type, str) and canon not in _GENERIC:
        typed = [a for a in candidates if a.type == hint_type]
        if typed:
            candidates = typed
    if len(candidates) != 1:
        return ReasonCode.AMBIGUOUS_ASSESSMENT
    return candidates[0]
