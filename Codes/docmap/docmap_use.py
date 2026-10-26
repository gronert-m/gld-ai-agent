"""The map slice of one agent, and the free recall check.

Added (2026-10-06, document map). Owner, 2026-10-06: "each find agent can
prioritize the information provided in that page map before scrolling
elsewhere ... like if they're looking for skip patterns, then no skip
patterns then it should say that already so the lstatus agent doesnt need
to read again".

``slice_for(survey, documents, agent)`` gives the ``document_map`` part of
the opening of a find or of the LS read, or None. The rules:

* Only a stored map with model facts (status "mapped" or "partial") and the
  current prompt hash counts. A survey with no such map gets no slice, so
  its opening keeps its bytes (document-map-CHALLENGE.md point 10). An
  outline-only map adds nothing.
* A present fact gives its page and its quote. The reader reads that page
  first; the map is a pointer, never a page read (point 5: "read first",
  not "read only").
* Every absence is a hint: ``not_printed``, "no questions of this agent"
  and ``no_routing``. A hint never lets the reader skip a page or a
  document, and the reader searches one time before it accepts it (point
  1, check round 3).
* ``no_routing`` comes from code: no routing line and no id mention on any
  page (docmap_claims.features). Code does not know every routing form,
  such as routing in words with no id or a column of codes, so it stays a
  hint. The slice leaves it out when a section of the map holds a
  skip_rules quote that code did not refute.
* The slice does not show the absence of coded options. The outline knows
  only the option forms "1." and "1)", and a reader copies each option
  with its code from the pages that it reads, so that hint saves no read.
* A claim that the code check refuted is left out, so the reader treats it
  as unknown. A claim that an earlier find contradicted (recall.jsonl) is
  left out too.

``recall_check(survey, documents, agent, result, source=)`` runs after an
accepted find or LS read. It is free: code compares the pages and the facts
that the find cited with the map, and appends one line for each mapped
document that the find cited to recall.jsonl (point 6). ``recall_lines``
gives the recall of each agent for the command.

Nothing here makes a model call, and nothing here stops a run: each public
function catches its own errors.
"""
from __future__ import annotations

import sys
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Mapping

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import docmap_claims as claims  # noqa: E402
import docmap_store as store  # noqa: E402
import docmap_topics as topics  # noqa: E402
import docmap_blocks as blocks  # noqa: E402

QUOTE_CHARS = 120
# The recall facts: the field of a find question and the map fact it shows.
FIND_FACTS = (("routing", "skip_rules"), ("universe", "universe"),
              ("reference_period", "reference_period"))
NO_QUESTIONS = "no_questions"
NO_ROUTING = "no_routing"


def _ranges(pages: Iterable[int]) -> str:
    """"2-3, 15-16" from [2, 3, 15, 16]."""
    numbers = sorted({int(page) for page in pages})
    found: list[str] = []
    start = previous = None
    for number in numbers:
        if start is None:
            start = previous = number
        elif number == previous + 1:
            previous = number
        else:
            found.append(str(start) if start == previous else f"{start}-{previous}")
            start = previous = number
    if start is not None:
        found.append(str(start) if start == previous else f"{start}-{previous}")
    return ", ".join(found)


def _pages_of(pairs: Iterable[Any]) -> list[int]:
    found: list[int] = []
    for pair in pairs or []:
        if isinstance(pair, (list, tuple)) and len(pair) == 2:
            found.extend(range(int(pair[0]), int(pair[1]) + 1))
    return found


def _point_text(point: Any) -> str | None:
    """'p3: "last 7 days"', with the value first when there is one. None for
    a refuted or empty point."""
    if not isinstance(point, Mapping) or point.get("check") == claims.REFUTED:
        return None
    quote = " ".join(str(point.get("quote") or "").split())
    if len(quote) > QUOTE_CHARS:
        quote = quote[:QUOTE_CHARS - 3] + "..."
    said = f'p{point.get("page")}: "{quote}"'
    value = point.get("value")
    if value not in (None, ""):
        said = f"{value} ({said})"
    if point.get("check") == claims.IMAGE:
        said += " (image page: read it as an image)"
    return said


def _folder(survey: Path | str, folder: Path | str | None) -> Path | None:
    if folder is not None:
        return Path(folder)
    try:
        return store.folder_for(survey)
    except Exception:  # noqa: BLE001 - no Work folder gives no map
        return None


def _prompt_sha() -> str | None:
    try:
        import docmap_mapper  # noqa: PLC0415

        return docmap_mapper.prompt_sha256()
    except Exception:  # noqa: BLE001 - no prompt gives no valid map
        return None


def _manifest_items(documents: Any) -> list[dict[str, Any]]:
    manifest = getattr(documents, "manifest", None)
    if manifest is None and isinstance(documents, Mapping):
        manifest = documents.get("questionnaires", documents)
    manifest = manifest if isinstance(manifest, Mapping) else {}
    return [dict(item) for item in [*(manifest.get("documents") or []),
                                    *(manifest.get("files") or [])]
            if isinstance(item, Mapping) and item.get("sha256")]


def _latest_recall(folder: Path) -> dict[tuple[str, str], dict[str, Any]]:
    found: dict[tuple[str, str], dict[str, Any]] = {}
    for line in store.read_lines(folder, store.RECALL):
        key = (str(line.get("sha256")), str(line.get("agent")))
        found[key] = line
    return found


def _model_routing(held: Mapping[str, Any]) -> bool:
    """True when a section of any agent holds a skip_rules quote that code
    did not refute. Such a quote contradicts a code absence of routing."""
    for section in (held.get("sections") or {}).values():
        point = section.get("skip_rules") if isinstance(section, Mapping) else None
        if isinstance(point, Mapping) and point.get("check") != claims.REFUTED:
            return True
    return False


CODEBOOK_HINT = ("one block for each variable: its name, its label and its "
                 "value codes. Call read_blocks with variable names as block ids.")
# CHANGED (2026-10-20, codebook tabs): the hint of a codebook that code
# mapped by tab, because it has no variable column. The entry lists the tab
# block ids under "tabs", so the rule "read the listed blocks first" of the
# prompts does not read every tab.
TAB_HINT = ("code found no variable column in this codebook, so it has one "
            "block for each tab (a long tab has one block for each part). "
            "Call read_blocks with an id from tabs to read that tab.")


def _codebook_entry(item: Mapping[str, Any], held: Mapping[str, Any],
                    agent: str) -> dict[str, Any]:
    """The slice entry of a codebook map (Added 2026-10-17, codebook map).
    It names the variable blocks of the agent when the model listed them,
    and never gives a "none" hint: a row codebook has no agent list."""
    if blocks.tab_count(held):
        return {"document_id": str(item.get("id")),
                "file": PurePosixPath(str(item.get("ref"))).name,
                "reading": "blocks", "codebook": TAB_HINT,
                "tabs": [str(block["block_id"]) for block in held.get("blocks") or []]}
    entry: dict[str, Any] = {
        "document_id": str(item.get("id")),
        "file": PurePosixPath(str(item.get("ref"))).name,
        "reading": "blocks", "codebook": CODEBOOK_HINT,
        "variables": blocks.question_count(held),
    }
    if held.get("status") == store.PARTIAL:
        entry["map"] = "partial: some pages are not mapped"
    section = (held.get("sections") or {}).get(agent) or {}
    if section.get("blocks"):
        entry["blocks"] = list(section["blocks"])
        pages = _pages_of(section.get("pages"))
        if pages:
            entry["pages"] = _ranges(pages)
    return entry


def _entry(item: Mapping[str, Any], held: Mapping[str, Any], agent: str,
           recall: Mapping[str, Any] | None, extra_agent: str | None = None) -> dict[str, Any]:
    """The slice entry of one mapped document."""
    if blocks.is_codebook(held):
        return _codebook_entry(item, held, agent)
    refuted = set((recall or {}).get("refuted") or [])
    entry: dict[str, Any] = {
        "document_id": str(item.get("id")),
        "file": PurePosixPath(str(item.get("ref"))).name,
    }
    if held.get("status") == store.PARTIAL:
        entry["map"] = "partial: some pages are not mapped"
    if held.get("summary"):
        entry["summary"] = str(held["summary"])
    section = (held.get("sections") or {}).get(agent)
    own_pages: set[int] = set()
    if section is None:
        if NO_QUESTIONS not in refuted:
            entry["questions"] = "none (hint)"
    else:
        if blocks.has_blocks(held):
            entry["blocks"] = section.get("blocks", [])
            entry["reading"] = "blocks"
        pages = _pages_of(section.get("pages"))
        own_pages = set(pages) | {
            int(point["page"]) for point in section.get("filter") or []
            if isinstance(point, Mapping) and isinstance(point.get("page"), int)
            and point.get("check") != claims.REFUTED}
        if pages:
            entry["pages"] = _ranges(pages)
        anchor = _point_text(section.get("anchor"))
        if anchor:
            entry["anchor"] = anchor
        filters = [text for text in (_point_text(point)
                                     for point in section.get("filter") or [])
                   if text]
        if filters:
            entry["filter_pages"] = filters
        facts = {}
        for name in topics.FACTS:
            if name in refuted:
                continue
            text = _point_text(section.get(name))
            if text:
                facts[name] = text
        if facts:
            entry["facts"] = facts
        hints = [key for key in section.get("not_printed") or []
                 if key not in refuted]
        if hints:
            entry["not_printed"] = hints
    outside = [int(page) for page in (recall or {}).get("outside") or []]
    if outside:
        entry["earlier_find"] = ("an earlier find of this agent also cited "
                                 f"pages {_ranges(outside)}")
    extra = sorted({int(flag["page"]) for flag in held.get("flags", [])
                    if flag.get("code") == "read_past" and flag.get("agent") in {agent, extra_agent}
                    and isinstance(flag.get("page"), int)})
    if extra:
        entry["extra_pages"] = extra
    outline = held.get("outline") or {}
    features = held.get("features") or {}
    routing = features.get("skip_rules") or {}
    if routing.get("state") == "present" and routing.get("pages"):
        # The pages of the section and its filters that print a routing
        # line (code, document_map outline).
        mine = [page for page in routing["pages"] if int(page) in own_pages]
        if mine:
            entry["routing_pages"] = _ranges(mine)
    elif routing.get("state") == "absent" \
            and NO_ROUTING not in refuted and not _model_routing(held):
        # A hint: the prompt tells the reader to search one time.
        entry[NO_ROUTING] = True
    images = outline.get("image_pages") or []
    if images:
        entry["image_pages"] = _ranges(images)
    return entry


def slice_for(survey: Path | str, documents: Any, agent: str, *,
              folder: Path | str | None = None,
              extra_agent: str | None = None) -> dict[str, Any] | None:
    """The ``document_map`` part of an opening for ``agent``, or None when
    no listed document has a valid map with model facts."""
    try:
        where = _folder(survey, folder)
        if where is None or not where.is_dir():
            return None
        current = _prompt_sha()
        recall = _latest_recall(where)
        mapped: list[dict[str, Any]] = []
        missing: list[str] = []
        # CHANGED (2026-10-17, codebook map): a codebook map counts only
        # when the document set holds it (document_access gives it to a
        # survey with no questionnaire file). The set also holds the free
        # map of a row codebook, which code builds in memory.
        given = getattr(documents, "block_maps", None) or {}
        for item in _manifest_items(documents):
            sha = str(item.get("sha256"))
            held = store.load(where, sha)
            ref = PurePosixPath(str(item.get("ref")))
            codebook = given.get(str(item.get("id")))
            if codebook is not None and blocks.is_codebook(codebook):
                held = held if blocks.is_codebook(held) else codebook
            elif blocks.is_codebook(held):
                held = None
            if held is not None and held.get("status") in store.MODEL_STATUSES \
                    and store.is_valid(held, current):
                mapped.append(_entry(item, held, str(agent),
                                     recall.get((sha, str(agent))), extra_agent))
            elif ref.suffix.lower() == ".pdf" and "Questionnaires" in ref.parts:
                missing.append(ref.name)
        if not mapped:
            return None
        found: dict[str, Any] = {"section": str(agent), "documents": mapped}
        if missing:
            found["not_mapped"] = missing
        return found
    except Exception:  # noqa: BLE001 - a broken map never stops a session
        return None


# ---------------------------------------------------------------------------
# the free recall check (challenge point 6)
# ---------------------------------------------------------------------------


def _cited(result: Mapping[str, Any]) -> dict[str, dict[str, set[int]]]:
    """{document_id: {"pages": {...}, "skip_rules": {...}, ...}} of a find
    or an extract."""
    found: dict[str, dict[str, set[int]]] = {}

    def add(document_id: Any, page: Any, *names: str) -> None:
        if not isinstance(document_id, str) or not isinstance(page, int) \
                or isinstance(page, bool):
            return
        held = found.setdefault(document_id, {"pages": set()})
        held["pages"].add(page)
        for name in names:
            held.setdefault(name, set()).add(page)

    for question in result.get("questions") or []:
        if not isinstance(question, Mapping):
            continue
        names = [fact for field, fact in FIND_FACTS
                 if isinstance(question.get(field), str)
                 and question.get(field).strip()]
        add(question.get("document_id"), question.get("page"), *names)
    universe = result.get("labor_universe")
    if isinstance(universe, Mapping):
        add(universe.get("document_id"), universe.get("page"), "universe")
    return found


def recall_check(survey: Path | str, documents: Any, agent: str,
                 result: Any, *, source: str,
                 folder: Path | str | None = None,
                 sections: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """Compare an accepted find or LS read with the maps, and append one
    line for each mapped document that it cited to recall.jsonl. Returns
    the lines. Never raises."""
    try:
        if not isinstance(result, Mapping):
            return []
        where = _folder(survey, folder)
        if where is None or not where.is_dir():
            return []
        current = _prompt_sha()
        cited = _cited(result)
        lines: list[dict[str, Any]] = []
        for item in _manifest_items(documents):
            held_cited = cited.get(str(item.get("id")))
            if not held_cited:
                continue
            sha = str(item.get("sha256"))
            held = store.load(where, sha)
            if held is None or held.get("status") not in store.MODEL_STATUSES \
                    or not store.is_valid(held, current):
                continue
            if blocks.is_codebook(held) and str(item.get("id")) not in (
                    getattr(documents, "block_maps", None) or {}):
                # CHANGED (2026-10-17, codebook map): a codebook map that the
                # document set does not hold is not checked.
                continue
            pages = held_cited["pages"]
            section = (held.get("sections") or {}).get(str(agent))
            if sections is not None:
                # A bundled find owns the union of its sections, not an
                # invented section named TIER1 in the document map.
                selected = [held.get("sections", {}).get(code, {}) for code in sections]
                section = {"pages": [pair for entry in selected for pair in entry.get("pages", [])],
                           "filter": [point for entry in selected for point in entry.get("filter", [])],
                           "not_printed": []}
            refuted: list[str] = []
            if section is None:
                inside: set[int] = set()
                refuted.append(NO_QUESTIONS)
            else:
                inside = set(_pages_of(section.get("pages")))
                inside |= {int(point.get("page")) for point in
                           section.get("filter") or []
                           if isinstance(point, Mapping)
                           and isinstance(point.get("page"), int)}
                listed = set(section.get("not_printed") or [])
                for _field, fact in FIND_FACTS:
                    if fact in listed and held_cited.get(fact):
                        refuted.append(fact)
            routing = (held.get("features") or {}).get("skip_rules") or {}
            if routing.get("state") == "absent" and held_cited.get("skip_rules"):
                refuted.append(NO_ROUTING)
            outside = sorted(page for page in pages if page not in inside)
            line = {
                "when": store.now(), "sha256": sha,
                "file": PurePosixPath(str(item.get("ref"))).name,
                "agent": str(agent), "source": str(source),
                "cited": sorted(pages), "outside": outside,
                "recall": round((len(pages) - len(outside)) / len(pages), 3),
                "refuted": refuted,
            }
            store.append_line(where, store.RECALL, line)
            if blocks.has_blocks(held):
                line["flags"] = [flag for page in outside
                                 if (flag := blocks.save_flag(where, held, "read_past",
                                                              agent=str(agent), page=page))]
            lines.append(line)
        return lines
    except Exception:  # noqa: BLE001 - the check is free and never stops a run
        return []


def recall_lines(folder: Path | str) -> list[str]:
    """One line for each document and agent of recall.jsonl (the latest
    check), for the command."""
    found = []
    for path in sorted(Path(folder).glob("*.json")):
        held = store.load(folder, path.stem)
        if not held:
            continue
        name = held["document"]["file"]
        mode = held.get("reading", {}).get("mode", "pages")
        # CHANGED (2026-10-20, codebook tabs): a codebook mapped by tab.
        detail = (f"by tab   {blocks.tab_count(held)} tabs" if blocks.tab_count(held)
                  else f"by {'variable' if blocks.is_codebook(held) else 'question'}   "
                  f"{blocks.question_count(held)} mapped" if blocks.has_blocks(held)
                  else "whole" if mode == "attach" else "by page")
        flags = held.get("flags", [])
        found.append(f"{name}   {detail}" + ("   no flag" if not flags else ""))
        for flag in flags:
            agent, page = flag.get("agent"), flag.get("page")
            if flag.get("code") == "read_past":
                said = f"{agent}    page {page}   used by the {agent} find, not in its map: added to the next map"
            elif flag.get("code") == "scan_page":
                said = f"page {page} is a scan: read whole"
            elif flag.get("code") == "fallback_pages":
                said = "map failed: read by pages"
            else:
                said = flag["said"]
            found.append("  ⚑ " + said)
    if found:
        return found
    for (sha, agent), line in sorted(_latest_recall(Path(folder)).items(),
                                     key=lambda pair: (pair[0][1], pair[0][0])):
        refuted = ", ".join(line.get("refuted") or []) or "none"
        found.append(
            f"{agent}  {line.get('file')}: recall {line.get('recall')}, "
            f"{len(line.get('cited') or [])} cited page(s), outside the map: "
            f"{_ranges(line.get('outside') or []) or 'none'}; contradicted: "
            f"{refuted}")
    return found


__all__ = ["recall_check", "recall_lines", "slice_for"]
