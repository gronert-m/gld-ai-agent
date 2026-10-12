"""The text rules of the document tools: the fold of a search, and the pages
that need their image.

Added (2026-10-02, document access). Owner, 2026-10-01: "if it's Thai ...
it can try using it in its local language ... And lastly, if it's not
machine readable, if it's a scanned document, then that's when we have to
really just go look into it."

* ``fold`` puts a text in the form that a search compares: NFKC, then
  casefold, then each run of white space becomes one space. NFKC also
  joins a decomposed accent and turns full-width digits into digits.
* ``fold_tight`` removes every space of the folded text. The second pass
  of a search uses it, so "L I N E N U M B E R" matches "line number".
* ``needs_image`` says whether a page needs its image: its stripped text
  has fewer than IMAGE_TEXT_CHARS characters, its text holds U+0000 (pypdf
  gives U+0000 for a character that the font does not cover), or it holds
  an image of IMAGE_PIXELS pixels or more.
* ``page_rows`` gives the first line of each page that is not a running
  header (a line on half of the pages or more) and that has 4 letters or
  more, cut to 80 characters (spec build/page_map_generic.py).
* ``bookmarks`` gives two levels of the outline of a PDF.

This module reads PDF objects and text only. It makes no model call and no
network call, and it writes no file.
"""
from __future__ import annotations

from collections import Counter
import re
import unicodedata
from typing import Any

# A page with fewer stripped text characters than this needs its image.
IMAGE_TEXT_CHARS = 200
# A page that holds an image of this many pixels or more needs its image.
IMAGE_PIXELS = 500_000
# The cut of one line of the page map and of one bookmark title.
LINE_CHARS = 80
# The bookmark rows of one PDF.
MAX_BOOKMARKS = 60

_SPACE = re.compile(r"\s+")


def fold(text: Any) -> str:
    """NFKC, then casefold, then each run of white space is one space."""
    folded = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return " ".join(folded.split())


def fold_tight(text: Any) -> str:
    """``fold`` with every space removed."""
    return _SPACE.sub("", fold(text))


def _largest_image(page: Any) -> int:
    """The pixels of the largest image of the page resources, or 0."""
    try:
        resources = page.get("/Resources")
        resources = resources.get_object() if resources is not None else None
        objects = resources.get("/XObject") if resources is not None else None
        objects = objects.get_object() if objects is not None else None
        if not objects:
            return 0
        largest = 0
        for key in objects:
            item = objects[key].get_object()
            if item.get("/Subtype") != "/Image":
                continue
            largest = max(largest, int(item.get("/Width", 0))
                          * int(item.get("/Height", 0)))
        return largest
    except Exception:  # noqa: BLE001 - a page that does not parse has none
        return 0


def needs_image(page: Any, text: str | None) -> bool:
    """True when the page needs its image (see the module note)."""
    raw = text or ""
    if len(raw.strip()) < IMAGE_TEXT_CHARS or "\x00" in raw:
        return True
    return _largest_image(page) >= IMAGE_PIXELS


def _lines(text: str | None) -> list[str]:
    return [" ".join(line.split()) for line in (text or "").splitlines()
            if line.strip()]


def page_rows(texts: list[str | None]) -> list[dict[str, Any]]:
    """One row {"page", "first_line"} for each page text. ``first_line`` is
    None when the page has no such line."""
    counts: Counter = Counter()
    for text in texts:
        counts.update(set(_lines(text)))
    half = max(2, (len(texts) + 1) // 2)
    rows = []
    for number, text in enumerate(texts, 1):
        first = next((line for line in _lines(text)
                      if counts[line] < half
                      and sum(char.isalpha() for char in line) >= 4), None)
        rows.append({"page": number,
                     "first_line": first[:LINE_CHARS] if first else None})
    return rows


def bookmarks(reader: Any) -> list[dict[str, Any]]:
    """Two levels of the outline: at most MAX_BOOKMARKS rows of {"title",
    "page"}. A PDF with no outline, or one that does not parse, gives []."""
    found: list[dict[str, Any]] = []
    try:
        outline = reader.outline
    except Exception:  # noqa: BLE001 - no outline
        return found

    def walk(items: Any, depth: int) -> None:
        for item in items or []:
            if len(found) >= MAX_BOOKMARKS:
                return
            if isinstance(item, list):
                if depth < 2:
                    walk(item, depth + 1)
                continue
            try:
                title = " ".join(str(item.title).split())
                page = reader.get_destination_page_number(item) + 1
            except Exception:  # noqa: BLE001 - an entry with no page
                continue
            if title and page >= 1:
                found.append({"title": title[:LINE_CHARS], "page": page})

    walk(outline, 1)
    return found


__all__ = ["IMAGE_PIXELS", "IMAGE_TEXT_CHARS", "bookmarks", "fold",
           "fold_tight", "needs_image", "page_rows"]
