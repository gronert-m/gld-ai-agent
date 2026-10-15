"""The code checks of a model answer, and the findings of code.

Added (2026-10-06, document map). Code checks every page number and every
quote of a mapping answer before the map is saved:

* each file of the call has one entry, and no other file has one;
* each page range is inside the file and inside the pages of the call;
* each quote is on its cited page (quote_fold: document_text.fold_tight,
  without private use, format and symbol characters). A quote of one word
  and ANCHOR_ID_CHARS characters or fewer is a question id, and it must
  stand at the start of a line of that page;
* the anchor of a section is on a page of the section ranges. The anchor
  is the only evidence of the ranges, so a section whose anchor is missing
  or refuted keeps no range (document-map-CHALLENGE.md point 11);
* ``not_printed`` holds only the keys of its agent
  (docmap_topics.keys_of), and no key that the section also gives as a
  fact.

A claim on a page with no text layer cannot be checked. It gets the check
"image", and the reader reads that page as an image. Every other claim gets
"checked" or "refuted". Two values and "image" are all a reader needs
(document-map-CHALLENGE.md point 4).

``check_answer`` runs in two modes. In the repair mode it returns the
errors, and the adapter sends them to the model in the repair message, so
each failed page and quote is named. In the keep mode (after the last
repair) it keeps every claim and marks each failed one "refuted".

``features`` gives two findings of code for the whole document, from the
free outline. Code proves no absence. Each absence gets the check "hint",
because a questionnaire can print a form that the patterns of the outline
do not know (check round 3):

* skip_rules: absent only when the document has an id shape, every page
  has text, no page has a routing line, and no line names an id after its
  start or holds only an id (the outline ``id_mentions``). Code does not
  find routing in words with no id, such as "End the interview", or in a
  column of codes;
* code_lists: absent only when every page has text and no page has a
  coded option line. The outline knows only "1." and "1)", and a
  questionnaire can print "[1] Yes", "1 - Yes" or "Yes ..... 1". The slice
  does not show this absence (docmap_use).

The model's ``not_printed`` keys are hints too, because a word search does
not prove that a document does not print a topic (design section "Three
facts", challenge point 1).

This module makes no model call and writes no file.
"""
from __future__ import annotations

import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import docmap_outline as outline_module  # noqa: E402
import docmap_topics as topics  # noqa: E402

document_text = outline_module.document_text

CHECKED = "checked"
REFUTED = "refuted"
IMAGE = "image"
# The check of an absence that code found on every page but cannot prove.
HINT = "hint"
ANCHOR_ID_CHARS = 8
MAX_ERRORS = 30
QUOTE_SHOWN = 60


@dataclass
class Part:
    """One document, or one chunk of a long document, in one call.

    ``label`` is the file name that the model sees. ``pages`` are the pages
    of this call. ``texts`` hold the text of every page of the file, so a
    quote is checked on the page text. ``total`` is the page count of the
    file."""

    label: str
    sha256: str
    total: int
    pages: list[int]
    texts: list[str]
    image_pages: list[int] = field(default_factory=list)


# The character classes that a quote check ignores on both sides: private
# use and format characters (a PDF font gives U+F0E8 for the arrow of
# "1. Yes  A1.5" in GEO 2024), unassigned characters and symbols, such as an
# arrow that the model writes for that glyph.
_IGNORED = frozenset({"Co", "Cf", "Cn", "So", "Sm", "Sk"})


def quote_fold(text: Any) -> str:
    """document_text.fold_tight, then without the characters of _IGNORED."""
    return "".join(char for char in document_text.fold_tight(text)
                   if unicodedata.category(char) not in _IGNORED)


def _shown(quote: Any) -> str:
    said = " ".join(str(quote or "").split())
    return said if len(said) <= QUOTE_SHOWN else said[:QUOTE_SHOWN - 3] + "..."


def quote_check(part: Part, page: Any, quote: Any) -> tuple[str, str]:
    """(check, error) of one quote on one page. The error is "" when the
    check passes or the page has no text."""
    if not isinstance(page, int) or isinstance(page, bool) \
            or not 1 <= page <= part.total:
        return REFUTED, (f"{part.label}: page {page} is outside the file "
                         f"(pages 1-{part.total})")
    if page not in part.pages:
        return REFUTED, (f"{part.label}: page {page} was not sent in this "
                         "call. Cite only the pages under a \"[page N]\" "
                         "header of this file")
    if page in part.image_pages:
        return IMAGE, ""
    text = part.texts[page - 1] if page - 1 < len(part.texts) else ""
    said = str(quote or "")
    folded = quote_fold(said)
    if not folded:
        return REFUTED, f"{part.label} page {page}: the quote is empty"
    if len(said.split()) == 1 and len(folded) <= ANCHOR_ID_CHARS:
        pattern = re.compile(r"^\s*" + re.escape(said.strip()) + r"(?![0-9])",
                             re.M | re.I)
        if pattern.search(text or ""):
            return CHECKED, ""
        return REFUTED, (f"{part.label} page {page}: the id \"{_shown(said)}\" "
                         "is not at the start of a line of that page")
    if folded in quote_fold(text):
        return CHECKED, ""
    return REFUTED, (f"{part.label} page {page}: the quote \"{_shown(said)}\" "
                     "is not on that page. Copy the words exactly as the page "
                     "prints them")


def _in_ranges(page: Any, ranges: list[list[int]]) -> bool:
    return isinstance(page, int) and any(low <= page <= high
                                         for low, high in ranges)


def _range_errors(part: Part, agent: str, ranges: Any
                  ) -> tuple[list[list[int]], list[str]]:
    kept: list[list[int]] = []
    errors: list[str] = []
    for item in ranges or []:
        if not (isinstance(item, list) and len(item) == 2
                and all(isinstance(value, int) and not isinstance(value, bool)
                        for value in item)):
            errors.append(f"{part.label}: {agent} pages must be [first, last] "
                          "pairs")
            continue
        low, high = item
        if low > high:
            errors.append(f"{part.label}: {agent} pages {low}-{high} run "
                          "backward")
            continue
        if low < 1 or high > part.total:
            errors.append(f"{part.label}: {agent} pages {low}-{high} are "
                          f"outside the file (pages 1-{part.total})")
            continue
        outside = [page for page in range(low, high + 1)
                   if page not in part.pages]
        if outside:
            errors.append(f"{part.label}: {agent} pages {low}-{high} hold "
                          f"page {outside[0]}, which was not sent in this call")
            continue
        kept.append([low, high])
    return kept, errors


def _point(part: Part, item: Any, where: str, errors: list[str],
           ranges: list[list[int]] | None = None) -> dict[str, Any] | None:
    """One checked point {page, quote[, value], check}, or None."""
    if not isinstance(item, dict):
        return None
    page, quote = item.get("page"), item.get("quote")
    check, error = quote_check(part, page, quote)
    if not error and ranges is not None and not _in_ranges(page, ranges):
        check, error = REFUTED, (f"{part.label}: the {where} on page {page} is "
                                 "not on a page of the section ranges")
    if error:
        errors.append(error if where in error else f"{error} ({where})")
    held = {"page": page, "quote": quote, "check": check}
    if "value" in item:
        held["value"] = item.get("value")
    if "block_id" in item:
        held["block_id"] = item["block_id"]
    return held


def _section(part: Part, agent: str, entry: Any, errors: list[str]
             ) -> dict[str, Any]:
    entry = entry if isinstance(entry, dict) else {}
    ranges, problems = _range_errors(part, agent, entry.get("pages"))
    errors.extend(problems)
    held: dict[str, Any] = {"pages": ranges}
    anchor = _point(part, entry.get("anchor"), f"{agent} anchor", errors,
                    ranges)
    if anchor is not None:
        held["anchor"] = anchor
    if anchor is None or anchor["check"] == REFUTED:
        held["pages"] = []
    filters = [_point(part, item, f"{agent} filter", errors)
               for item in entry.get("filter") or []]
    held["filter"] = [item for item in filters if item is not None]
    for name in topics.FACTS:
        point = _point(part, entry.get(name), f"{agent} {name}", errors)
        held[name] = point
    allowed = set(topics.keys_of(agent))
    listed = []
    for key in entry.get("not_printed") or []:
        if key not in allowed:
            errors.append(f"{part.label}: {agent} not_printed holds "
                          f"\"{_shown(key)}\", which is not a key of {agent}. "
                          f"Use only: {', '.join(topics.keys_of(agent))}")
            continue
        if key in topics.FACTS and held.get(key) is not None:
            errors.append(f"{part.label}: {agent} gives {key} and also lists "
                          "it in not_printed")
            continue
        if key not in listed:
            listed.append(key)
    held["not_printed"] = listed
    return held


def check_answer(answer: Any, parts: list[Part]
                 ) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """(errors, kept). ``kept`` maps each label to its checked entry
    {"summary", "sections"}; each failed claim is marked "refuted" there.
    ``errors`` is empty when every claim passed."""
    errors: list[str] = []
    kept: dict[str, dict[str, Any]] = {}
    labels = {part.label: part for part in parts}
    documents = answer.get("documents") if isinstance(answer, dict) else None
    seen: set[str] = set()
    for document in documents or []:
        if not isinstance(document, dict):
            continue
        label = str(document.get("file") or "")
        part = labels.get(label)
        if part is None:
            errors.append(f"the answer names the file \"{_shown(label)}\", "
                          "which is not in this call. Use the file names of "
                          "the \"[file ...]\" headers")
            continue
        if label in seen:
            errors.append(f"the answer gives the file {label} twice")
            continue
        seen.add(label)
        sections = document.get("sections")
        sections = sections if isinstance(sections, dict) else {}
        held_sections: dict[str, Any] = {}
        for agent in topics.AGENTS:
            if agent in sections:
                held_sections[agent] = _section(part, agent, sections[agent],
                                                errors)
        kept[label] = {"summary": str(document.get("summary") or ""),
                       "sections": held_sections}
    for label in labels:
        if label not in seen:
            errors.append(f"the answer has no entry for the file {label}")
    return errors[:MAX_ERRORS], kept


def features(outline: dict[str, Any], pages: int) -> dict[str, Any]:
    """The two document-level findings of code (see the module note). An
    absence is always a hint."""
    images = list(outline.get("image_pages") or [])
    routing = sorted(int(page) for page in outline.get("routing_lines") or {})
    options = sorted(int(page) for page in outline.get("option_lines") or {})
    every_page_text = not images and pages > 0
    found: dict[str, Any] = {}
    if routing:
        found["skip_rules"] = {"state": "present", "pages": routing,
                               "source": "code"}
    elif every_page_text and outline.get("id_shape") \
            and not outline.get("id_mentions"):
        found["skip_rules"] = {"state": "absent", "check": HINT,
                               "source": "code"}
    else:
        found["skip_rules"] = {"state": "unknown", "source": "code"}
    if options:
        found["code_lists"] = {"state": "present", "pages": options,
                               "source": "code"}
    elif every_page_text:
        found["code_lists"] = {"state": "absent", "check": HINT,
                               "source": "code"}
    else:
        found["code_lists"] = {"state": "unknown", "source": "code"}
    return found


def merge_parts(chunks: list[dict[str, Any]]) -> dict[str, Any]:
    """One document entry from the kept entries of its chunks.

    The section pages and filters are the union. A fact comes from the
    first chunk that gives it "checked", else the first that gives it. A key
    is in not_printed only when every chunk lists it or has no section of
    that agent, and no chunk gives it as a fact."""
    summary = next((chunk.get("summary") for chunk in chunks
                    if chunk.get("summary")), "")
    sections: dict[str, Any] = {}
    for agent in topics.AGENTS:
        held = [chunk["sections"][agent] for chunk in chunks
                if agent in (chunk.get("sections") or {})]
        if not held:
            continue
        merged: dict[str, Any] = {
            "pages": [pair for entry in held for pair in entry.get("pages") or []],
            "filter": [point for entry in held
                       for point in entry.get("filter") or []]}
        anchors = [entry["anchor"] for entry in held if entry.get("anchor")]
        if anchors:
            merged["anchor"] = next((point for point in anchors
                                     if point.get("check") == CHECKED),
                                    anchors[0])
        for name in topics.FACTS:
            given = [entry.get(name) for entry in held if entry.get(name)]
            merged[name] = next((point for point in given
                                 if point.get("check") == CHECKED),
                                given[0] if given else None)
        listed = []
        for key in topics.keys_of(agent):
            if key in topics.FACTS and merged.get(key) is not None:
                continue
            if all(key in (chunk.get("sections", {}).get(agent, {})
                           .get("not_printed") or [])
                   or agent not in (chunk.get("sections") or {})
                   for chunk in chunks):
                listed.append(key)
        merged["not_printed"] = listed
        sections[agent] = merged
    return {"summary": summary, "sections": sections}


__all__ = ["CHECKED", "HINT", "IMAGE", "Part", "REFUTED", "check_answer",
           "features", "merge_parts", "quote_check"]
