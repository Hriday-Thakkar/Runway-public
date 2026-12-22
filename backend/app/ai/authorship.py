"""Who posted an announcement: staff, not on the staff list, or unknown (plain code, no model).

Canvas gives an announcement an `author` with a user id and a display name, but no role, and the
author is sometimes empty (`author: {}`, seen in four of fourteen surveyed courses, nine of one
course's twenty delayed posts). The staff list comes from the roster the extension sends. The id is
the primary key; a name match is the backup, used only when Canvas sent no id (a post that names a
different id never becomes staff because its display name equals a professor's).

The result never changes ACT / ASK / HOLD / IGNORE. Announcements can only be posted by staff in
Canvas, so Runway acts either way and shows the status on the card and in the admin trace. Names
are compared exactly after normalising case, accents, titles ("Prof.", "Dr.") and "Last, First"
order. There is no fuzzy matching: an edit-distance match could turn a student into staff.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from app.ai.contracts import AnnouncementInput, AuthorStatus, CourseContext, StaffMember

_TITLES = frozenset({"prof", "professor", "dr", "mr", "mrs", "ms", "mx", "ta", "instructor"})


@dataclass(frozen=True)
class AuthorCheck:
    status: AuthorStatus
    matched_by: Literal["id", "name"] | None = None


def _name_key(name: object) -> frozenset[str]:
    """The set of lower-case name words without titles and one-letter initials."""
    if not isinstance(name, str):
        return frozenset()
    text = unicodedata.normalize("NFKD", name).casefold()
    text = "".join(c for c in text if not unicodedata.combining(c))
    words = re.findall(r"[^\W\d_]+", text)
    return frozenset(w for w in words if w not in _TITLES and len(w) > 1)


def _id_key(value: object) -> str | None:
    if isinstance(value, bool) or not isinstance(value, int | str):
        return None
    text = str(value).strip()
    return text or None


def check_author(announcement: AnnouncementInput, context: CourseContext) -> AuthorCheck:
    """Judge the poster against `context.staff`. Never raises."""
    try:
        staff = [m for m in context.staff if isinstance(m, StaffMember)]
        author_id = _id_key(getattr(announcement, "author_id", None))
        author_key = _name_key(getattr(announcement, "author", None))
        if not staff or (author_id is None and not author_key):
            return AuthorCheck(AuthorStatus.UNKNOWN)
        if author_id is not None:
            if author_id in {_id_key(m.id) for m in staff}:
                return AuthorCheck(AuthorStatus.STAFF, "id")
            return AuthorCheck(AuthorStatus.NOT_ON_LIST)
        if author_key and any(_name_key(m.name) == author_key for m in staff):
            return AuthorCheck(AuthorStatus.STAFF, "name")
        return AuthorCheck(AuthorStatus.NOT_ON_LIST)
    except Exception:  # noqa: BLE001 - a bad roster must not stop an announcement
        return AuthorCheck(AuthorStatus.UNKNOWN)
