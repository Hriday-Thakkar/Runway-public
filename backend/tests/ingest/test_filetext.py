"""Text from a downloaded course file (A6, docs/canvas-ingest-spec.md 3.6): what is read, what is
refused and why, and that a hostile file is a status, never an error."""

from __future__ import annotations

import io
import zipfile

import pytest

from app.ingest import filetext
from app.ingest.filetext import extract_file_text
from tests.ingest.file_fixtures import (
    GRADING_LINES,
    make_docx,
    make_locked_pdf,
    make_pdf,
    make_scanned_pdf,
)


def test_a_pdf_with_a_text_layer_gives_its_text():
    result = extract_file_text(
        "ECON 480 - Syllabus.pdf", "application/pdf", make_pdf([GRADING_LINES])
    )
    assert result.status == "ok" and result.kind == "pdf" and result.reason is None
    assert "Problem sets 25%" in result.text and "A: 93 AB: 88" in result.text
    assert "December 14" in result.text


def test_every_page_of_a_pdf_is_read_in_order():
    pdf = make_pdf(
        [["Page one grading text, thirty characters."], ["Page two grading text, twenty five."]]
    )
    text = extract_file_text("s.pdf", None, pdf).text
    assert text.index("Page one") < text.index("Page two")


def test_a_file_is_judged_by_its_bytes_not_its_name_or_reported_type():
    pdf = make_pdf([GRADING_LINES])
    assert extract_file_text("notes.txt", "text/plain", pdf).kind == "pdf"  # %PDF- wins over .txt
    # plain text under a .pdf name is not guessed at
    plain = extract_file_text("s.pdf", "application/pdf", b"just some plain text here, long enough")
    assert (plain.status, plain.reason) == ("unsupported", "unsupported_type")


def test_a_scanned_pdf_has_no_text_layer_and_says_so():
    result = extract_file_text("scan.pdf", "application/pdf", make_scanned_pdf())
    assert (result.status, result.reason, result.text) == ("unsupported", "no_text_layer", None)


def test_a_password_protected_pdf_is_blocked_not_guessed_at():
    result = extract_file_text("locked.pdf", "application/pdf", make_locked_pdf())
    assert (result.status, result.reason) == ("blocked", "encrypted")


def test_a_word_file_gives_paragraphs_and_table_rows_with_cells_kept_apart():
    docx = make_docx(
        ["BIO 200 Syllabus, Fall 2026. Grading is below."],
        [["A", "93", "100"], ["AB", "88", "92.9"]],
    )
    result = extract_file_text("BIO 200 - Syllabus.docx", None, docx)
    assert result.status == "ok" and result.kind == "docx"
    assert "BIO 200 Syllabus" in result.text and "A 93 100" in result.text
    assert "AB 88 92.9" in result.text


def test_html_and_plain_text_files_are_read():
    html = (
        b"<html><body><h1>Course Syllabus</h1><p>Grades are below.</p>"
        b"<table><tr><td>A</td><td>93</td></tr></table></body></html>"
    )
    got = extract_file_text("s.html", "text/html", html)
    assert got.status == "ok" and "A 93" in got.text and "<" not in got.text
    assert (
        extract_file_text(
            "s.txt", "text/plain", b"Exams 60%, quizzes 40%. Late work loses 10%."
        ).status
        == "ok"
    )


@pytest.mark.parametrize(
    "name, ctype, data, reason",
    [
        ("empty.pdf", "application/pdf", b"", "empty"),
        ("notes.xlsx", "application/zip", b"PK\x03\x04" + b"0" * 100, "unsupported_type"),
        ("old.doc", "application/msword", b"\xd0\xcf\x11\xe0" + b"0" * 100, "unsupported_type"),
        ("pic.png", "image/png", b"\x89PNG\r\n\x1a\n" + b"0" * 100, "unsupported_type"),
        (
            "big.pdf",
            "application/pdf",
            b"%PDF-1.4" + b"0" * (filetext.MAX_FILE_BYTES + 1),
            "too_large",
        ),
    ],
)
def test_files_that_are_not_read_say_why(name, ctype, data, reason):
    got = extract_file_text(name, ctype, data)
    assert got.status == "unsupported" and got.reason == reason and got.text is None


@pytest.mark.parametrize(
    "data",
    [b"%PDF-1.7\n" + b"\x00garbage" * 50, b"%PDF-", b"PK\x03\x04" + b"\xff" * 300],
)
def test_a_damaged_file_is_an_error_status_never_an_exception(data):
    got = extract_file_text("broken.pdf" if data.startswith(b"%") else "broken.docx", None, data)
    assert got.status in ("error", "unsupported") and got.text is None


def test_a_zip_that_claims_far_too_much_is_not_unzipped():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<w:document/>")
        z.writestr("big.bin", b"\0" * (60 * 1024 * 1024))  # compresses to almost nothing
    got = extract_file_text("bomb.docx", None, buffer.getvalue())
    assert (got.status, got.reason) == ("unsupported", "too_large_unzipped")


def test_the_text_is_cleaned_and_capped_and_hidden_characters_are_removed():
    nasty = "Grading 60% exams.‮​\x00 Late work loses 10%. " + "x" * 300_000
    got = extract_file_text("s.txt", "text/plain", nasty.encode())
    assert len(got.text) <= filetext.MAX_TEXT_CHARS
    assert "‮" not in got.text and "​" not in got.text and "\x00" not in got.text


def test_a_pdf_longer_than_the_page_limit_is_read_up_to_the_limit():
    pages = [
        [f"Page {i} of a long syllabus with grading detail."]
        for i in range(filetext.MAX_PDF_PAGES + 5)
    ]
    text = extract_file_text("long.pdf", None, make_pdf(pages)).text
    assert (
        f"Page {filetext.MAX_PDF_PAGES - 1} of" in text
        and f"Page {filetext.MAX_PDF_PAGES + 1} of" not in text
    )
