"""The free outline of one document, built by code.

Added (2026-10-06, document map). Code builds the outline before any model
call, and it costs no token. The mapper saves it at once with status
"outline_only", so a later failure still leaves the free facts.

For a PDF the outline holds:

* ``text_pages`` and ``image_pages``: a page needs its image when
  document_text.needs_image says so (little text, U+0000, or a large image);
* ``first_lines`` (document_text.page_rows) and ``bookmarks``;
* ``id_shape``: the shape of the printed question ids. Code tries the fixed
  list ID_SHAPES at the start of each line and keeps the shape with the most
  distinct ids, MIN_IDS or more. None when no shape has enough;
* ``ids_by_page``: the printed ids at a line start, for each page;
* ``routing_lines``: the count of routing lines on each page. A routing line
  holds an arrow symbol, or "go to", "skip to" or "pass to". A coded option
  line is also a routing line when it holds a private-use glyph, or when it
  ends with "continue", "end" or an id of the shape. The id can follow any
  character that is not a letter or a digit, and it can have a letter or an
  "(a)" after it, or a closing bracket. GEO 2024 prints the glyph U+F0E8
  glued to the id ("B26" on page 5) and "C7 (a)", and GEO 2019 prints
  "B7D";
* ``id_mentions``: the count of lines on each page that name an id of the
  shape after the start of the line, for example "If No, proceed to B5" or
  "Si la respuesta es 2, pase a P8". A line that holds only an id of the
  shape is also a mention: pypdf gives the target of a skip column, such
  as "B3" after "2. No", as a line of its own. Such a line can print
  routing that the routing rule does not know, so it withholds the hint
  of no routing (docmap_claims.features);
* ``option_lines``: the count of coded option lines on each page, for
  example "1. Yes" or "97. Other". Only the forms "1." and "1)" count;
* ``text_hashes``: a short hash of the folded text of each page with text,
  so a reader and the mapper know a page with the same text.

A file that is not a PDF gets its rows and sheets from
survey_tools.document_rows.

Code proves no absence from this outline. A page with no routing line, no
id mention and no coded option line can still print routing in words
("End the interview"), a column of codes, or options such as "[1] Yes",
"1 - Yes" or "Yes ..... 1". So docmap_claims.features gives each absence
as a hint, and a reader searches one time before it accepts one (check
round 3).

This module reads files only. It makes no model call and no network call,
and it writes no file.
"""
from __future__ import annotations

import hashlib
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (CODES / "harmonization", CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import document_text  # noqa: E402

# Version 2 (2026-10-07): the wider routing rule and ``id_mentions``.
# Version 3 (2026-10-07): a line that holds only an id is an id mention.
OUTLINE_VERSION = 3
# A shape counts when it finds this many distinct ids or more.
MIN_IDS = 5
# The first rows of a file that is not a PDF.
MAX_FIRST_ROWS = 20
# The characters of a page text hash.
HASH_CHARS = 12
# A page with fewer folded characters than this gets no text hash.
HASH_MIN_CHARS = 40

# (name, the id at a line start, the id at a line end). The start form
# needs a separator after the id and text after it.
ID_SHAPES: tuple[tuple[str, str, str], ...] = (
    ("letter-dotted", r"^\s*([A-Z]\.?\d{1,2}(?:\.\d{1,2})*)\.\s+\S",
     r"[A-Z]\.?\d{1,2}(?:\.\d{1,2})*"),
    ("letter-number", r"^\s*([A-Z]{1,3}\d{1,3}[a-z]?)[.):]?\s+\S",
     r"[A-Z]{1,3}\d{1,3}[a-z]?"),
    ("number-dotted", r"^\s*(\d{1,2}(?:\.\d{1,2})+)\.?\s+\S",
     r"\d{1,2}(?:\.\d{1,2})+"),
)
_START = {name: re.compile(start, re.M) for name, start, _ in ID_SHAPES}
# The target id at the end of an option line: after any character that is
# not a letter or a digit ("(A3)", "[A3]", ">>A3", a glyph glued to "B26"),
# with an optional letter ("B7D") and an optional "(a)" or closing bracket.
_END = {name: re.compile(r"(?:^|\W)(" + end + r")[A-Za-z]?\s*"
                         r"(?:\(\s*[a-z]\s*\)|[)\]])?\s*$")
        for name, _, end in ID_SHAPES}
# An id of the shape anywhere in a line, not inside a longer word or number.
_MENTION = {name: re.compile(r"(?<![A-Za-z0-9])(" + end + r")(?![0-9])")
            for name, _, end in ID_SHAPES}
# A line that holds only an id of the shape, such as the target "B3" of a
# skip column. The start form needs text after the id, so this line is
# never a question start.
_BARE = {name: re.compile(r"^\s*(" + end + r")[A-Za-z]?\s*"
                          r"(?:\(\s*[a-z]\s*\))?\s*[.):\]]?\s*$")
         for name, _, end in ID_SHAPES}
# A coded option in the form "1. Yes" or "1)". Other forms do not match, so
# a page with no match is no proof that the page prints no code.
OPTION_LINE = re.compile(r"^\s*\d{1,3}[.)]\s+\S")
# "->", the Unicode blocks Arrows, Supplemental Arrows-A and Supplemental
# Arrows-B, the arrows of Dingbats (U+2794-U+27BF), the first arrows of
# Miscellaneous Symbols and Arrows, and the pointers U+25B6 and U+25BA.
ARROW = re.compile("->|[\u2190-\u21ff\u2794-\u27bf\u27f0-\u27ff"
                   "\u2900-\u297f\u2b00-\u2b11\u25b6\u25ba]")
# A private-use glyph of a symbol font. GEO 2024 gives U+F0E8 for its arrow.
PRIVATE_USE = re.compile("[\ue000-\uf8ff]")
GO_TO = re.compile(r"\b(?:go|skip|pass)\s+to\b", re.I)
END_MARKER = re.compile(r"\b(?:continue|end)\s*$", re.I)


@dataclass
class Pages:
    """The page texts of one PDF and the pages that need their image."""

    texts: list[str] = field(default_factory=list)
    image_pages: list[int] = field(default_factory=list)
    bookmarks: list[dict[str, Any]] = field(default_factory=list)
    problem: str = ""


def read_pages(path: Path | str) -> Pages:
    """The text of each page of a PDF. A PDF that does not open gives no
    page and the reason."""
    try:
        from pypdf import PdfReader  # noqa: PLC0415

        reader = PdfReader(str(path))
    except Exception as error:  # noqa: BLE001 - the reason is the fact
        return Pages(problem=f"The PDF does not open ({type(error).__name__}).")
    found = Pages(bookmarks=document_text.bookmarks(reader))
    for number, page in enumerate(reader.pages, 1):
        try:
            text = page.extract_text() or ""
        except Exception:  # noqa: BLE001 - a page that fails has no text
            text = ""
        found.texts.append(text)
        if document_text.needs_image(page, text):
            found.image_pages.append(number)
    return found


def _lines(text: str) -> list[str]:
    return [line for line in str(text or "").splitlines() if line.strip()]


def id_shape(texts: list[str]) -> str | None:
    """The name of the id shape with the most distinct ids at a line start,
    or None when no shape finds MIN_IDS."""
    best, count = None, 0
    for name, _, _ in ID_SHAPES:
        found = set()
        for text in texts:
            found.update(_START[name].findall(text or ""))
        if len(found) >= MIN_IDS and len(found) > count:
            best, count = name, len(found)
    return best


def ids_on(text: str, shape: str | None) -> list[str]:
    """The printed ids at a line start of one page, in order, once each."""
    if shape is None:
        return []
    return list(dict.fromkeys(_START[shape].findall(text or "")))


def is_option_line(line: str) -> bool:
    return bool(OPTION_LINE.match(line))


def is_routing_line(line: str, shape: str | None) -> bool:
    """True for a line that prints routing (see the module note)."""
    if ARROW.search(line) or GO_TO.search(line):
        return True
    if not is_option_line(line):
        return False
    if PRIVATE_USE.search(line) or END_MARKER.search(line):
        return True
    if shape is not None:
        found = _END[shape].search(line)
        # The code of the option itself is no id: "1. 2.3" ends with the
        # option text, so the id must come after the first word.
        if found and found.start(1) > len(line) - len(line.lstrip()) + 3:
            return True
    return False


def names_an_id(line: str, shape: str | None) -> bool:
    """True for a line that names an id of the shape after the start of the
    line, or that holds only an id of the shape (see the module note). The
    id that starts a question line does not count."""
    if shape is None:
        return False
    if _BARE[shape].match(line):
        return True
    begin = len(line) - len(line.lstrip())
    leading = _START[shape].match(line)
    if leading:
        begin = leading.end(1)
    for found in _MENTION[shape].finditer(line, begin):
        if found.start(1) > len(line) - len(line.lstrip()):
            return True
    return False


def text_hash(text: str) -> str | None:
    folded = document_text.fold_tight(text)
    if len(folded) < HASH_MIN_CHARS:
        return None
    return hashlib.sha256(folded.encode("utf-8")).hexdigest()[:HASH_CHARS]


def pdf_outline(pages: Pages) -> dict[str, Any]:
    """The outline of one PDF from its page texts."""
    texts = pages.texts
    shape = id_shape(texts)
    ids: dict[str, list[str]] = {}
    routing: dict[str, int] = {}
    mentions: dict[str, int] = {}
    options: dict[str, int] = {}
    hashes: dict[str, str] = {}
    for number, text in enumerate(texts, 1):
        key = str(number)
        found = ids_on(text, shape)
        if found:
            ids[key] = found
        lines = _lines(text)
        count = sum(1 for line in lines if is_routing_line(line, shape))
        if count:
            routing[key] = count
        count = sum(1 for line in lines if names_an_id(line, shape))
        if count:
            mentions[key] = count
        count = sum(1 for line in lines if is_option_line(line))
        if count:
            options[key] = count
        held = text_hash(text)
        if held is not None and number not in pages.image_pages:
            hashes[key] = held
    image = set(pages.image_pages)
    return {
        "outline_version": OUTLINE_VERSION,
        "text_pages": [number for number in range(1, len(texts) + 1)
                       if number not in image],
        "image_pages": sorted(image),
        "first_lines": [{"page": row["page"], "line": row["first_line"]}
                        for row in document_text.page_rows(texts)],
        "bookmarks": list(pages.bookmarks),
        "id_shape": shape,
        "ids_by_page": ids,
        "routing_lines": routing,
        "id_mentions": mentions,
        "option_lines": options,
        "text_hashes": hashes,
    }


def rows_outline(path: Path | str) -> tuple[dict[str, Any], str]:
    """The outline of a file that is not a PDF: its rows and sheets, from
    survey_tools.document_rows. Returns (outline, problem)."""
    try:
        import survey_tools  # noqa: PLC0415

        found = survey_tools.document_rows(Path(path))
    except Exception as error:  # noqa: BLE001 - the reason is the fact
        return {"outline_version": OUTLINE_VERSION, "rows": 0}, (
            f"The file does not read ({type(error).__name__}).")
    if found.problem is not None:
        return {"outline_version": OUTLINE_VERSION, "rows": 0}, str(found.problem)
    rows = list(found.rows)
    sheets = []
    for name in dict.fromkeys(row.sheet for row in rows if row.sheet is not None):
        sheets.append({"name": name,
                       "rows": sum(1 for row in rows if row.sheet == name)})
    first = []
    for row in rows[:MAX_FIRST_ROWS]:
        try:
            line = row.line()
        except Exception:  # noqa: BLE001 - a row with no line form
            line = str(row)
        first.append(" ".join(str(line).split())[:document_text.LINE_CHARS])
    outline: dict[str, Any] = {"outline_version": OUTLINE_VERSION,
                               "rows": len(rows), "first_rows": first}
    if sheets:
        outline["sheets"] = sheets
    return outline, ""


__all__ = ["ID_SHAPES", "MIN_IDS", "OUTLINE_VERSION", "Pages", "id_shape",
           "ids_on", "is_option_line", "is_routing_line", "names_an_id",
           "pdf_outline", "read_pages", "rows_outline", "text_hash"]
