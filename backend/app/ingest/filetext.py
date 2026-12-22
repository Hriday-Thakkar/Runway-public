"""The text of a course file the extension downloaded (A6, `docs/canvas-ingest-spec.md` 3.6).

The extension fetches the bytes from the student's own Canvas session; this module turns them into
plain text so the syllabus extractor (`app.ai.syllabus`) can read them. Nothing here calls a model
and nothing here trusts the file:

- A file is judged by its first bytes, not by its name or the type Canvas reported.
- Hard limits stop a hostile or broken file from costing much: 10 MB of bytes, 120 PDF pages, 50 MB
  of unzipped Word content, and at most `MAX_TEXT_CHARS` of text kept.
- Any exception from a parser is caught and becomes a status, never a failed request; no file text
  is logged.
- A PDF with no text layer (a scan) is reported as `unsupported` with the reason `no_text_layer`.
  OCR is out of scope; the student pastes the text instead.
- The text is stored verbatim as untrusted data: it reaches the model only as an `UntrustedBlock`
  after the code-side injection scan (`app.ai.syllabus.extract_syllabus`).

    extract_file_text(name, content_type, data) -> FileText
"""

from __future__ import annotations

import html
import io
import re
import zipfile
from dataclasses import dataclass

from app.ai.untrusted import sanitize_text

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 120
MAX_UNZIPPED_BYTES = 50 * 1024 * 1024
MAX_ZIP_MEMBERS = 2_000
MAX_TEXT_CHARS = 200_000
MIN_TEXT_CHARS = 20  # fewer characters than this is a page of page numbers, not a syllabus

STATUS_OK = "ok"
STATUS_UNSUPPORTED = "unsupported"
STATUS_BLOCKED = "blocked"
STATUS_ERROR = "error"


@dataclass(frozen=True)
class FileText:
    status: str  # ok | unsupported | blocked | error
    kind: str | None = None  # pdf | docx | html | text
    text: str | None = None
    reason: str | None = None  # a short code, never file text


def _kind(name: str, content_type: str | None, data: bytes) -> str | None:
    head = data[:8]
    lower = name.lower()
    ctype = (content_type or "").lower()
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"PK\x03\x04"):
        # A Word file is a zip with word/document.xml; a different zip is not ours to open.
        if lower.endswith(".docx") or "wordprocessingml" in ctype:
            return "docx"
        return None
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return None  # an old binary .doc: not read
    if lower.endswith((".html", ".htm")) or ctype.startswith("text/html"):
        return "html"
    if lower.endswith(".txt") or ctype.startswith("text/plain"):
        return "text"
    return None


def _clean(text: str) -> str:
    text, _ = sanitize_text(text, MAX_TEXT_CHARS)
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _pdf_text(data: bytes) -> FileText:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted:
        try:
            if not reader.decrypt(""):  # a PDF locked only against editing opens with no password
                return FileText(STATUS_BLOCKED, "pdf", reason="encrypted")
        except Exception:  # noqa: BLE001 - an unsupported cipher is the same answer
            return FileText(STATUS_BLOCKED, "pdf", reason="encrypted")
    pages = []
    for page in list(reader.pages)[:MAX_PDF_PAGES]:
        try:
            pages.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001 - one bad page does not lose the others
            pages.append("")
    text = _clean("\n\n".join(pages))
    if len(text) < MIN_TEXT_CHARS:
        return FileText(STATUS_UNSUPPORTED, "pdf", reason="no_text_layer")
    return FileText(STATUS_OK, "pdf", text=text)


def _docx_text(data: bytes) -> FileText:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_ZIP_MEMBERS or sum(i.file_size for i in infos) > MAX_UNZIPPED_BYTES:
            return FileText(STATUS_UNSUPPORTED, "docx", reason="too_large_unzipped")
        if "word/document.xml" not in {i.filename for i in infos}:
            return FileText(STATUS_UNSUPPORTED, "docx", reason="not_a_word_file")
    from docx import Document

    document = Document(io.BytesIO(data))
    lines = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            cells = []
            for cell in row.cells:
                if not cells or cell.text != cells[-1]:  # a merged cell repeats: say it once
                    cells.append(cell.text)
            lines.append("  ".join(c.strip() for c in cells))
    text = _clean("\n".join(lines))
    if len(text) < MIN_TEXT_CHARS:
        return FileText(STATUS_UNSUPPORTED, "docx", reason="no_text")
    return FileText(STATUS_OK, "docx", text=text)


def _html_text(data: bytes) -> FileText:
    raw = data.decode("utf-8", errors="replace")
    raw = re.sub(r"<(script|style)\b[\s\S]*?</\1>", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.IGNORECASE)
    raw = re.sub(r"</(td|th)>", " ", raw, flags=re.IGNORECASE)
    raw = re.sub(
        r"</(p|div|li|h[1-6]|tr|table|ul|ol|blockquote|pre)>", "\n", raw, flags=re.IGNORECASE
    )
    text = _clean(html.unescape(re.sub(r"<[^>]+>", "", raw)))
    if len(text) < MIN_TEXT_CHARS:
        return FileText(STATUS_UNSUPPORTED, "html", reason="no_text")
    return FileText(STATUS_OK, "html", text=text)


def _plain_text(data: bytes) -> FileText:
    text = _clean(data.decode("utf-8", errors="replace"))
    if len(text) < MIN_TEXT_CHARS:
        return FileText(STATUS_UNSUPPORTED, "text", reason="no_text")
    return FileText(STATUS_OK, "text", text=text)


def extract_file_text(name: str, content_type: str | None, data: bytes) -> FileText:
    """The text of one file, or why there is none. Never raises."""
    if not data:
        return FileText(STATUS_UNSUPPORTED, reason="empty")
    if len(data) > MAX_FILE_BYTES:
        return FileText(STATUS_UNSUPPORTED, reason="too_large")
    kind = _kind(name or "", content_type, data)
    if kind is None:
        return FileText(STATUS_UNSUPPORTED, reason="unsupported_type")
    try:
        if kind == "pdf":
            return _pdf_text(data)
        if kind == "docx":
            return _docx_text(data)
        if kind == "html":
            return _html_text(data)
        return _plain_text(data)
    except Exception:  # noqa: BLE001 - a damaged or hostile file is a status, not a failed request
        return FileText(STATUS_ERROR, kind, reason="unreadable")
