"""Free reading choices and line pointers. Failure keeps whole-page access.

CHANGED (2026-10-17, codebook map): the variable blocks of a codebook, for
a survey with no file in Doc/Questionnaires (see the part "the codebook
maps" below).
"""
from __future__ import annotations

import copy
import hashlib
import re
from pathlib import Path
from typing import Any

import docmap_outline as outline
import docmap_store as store
import docmap_topics as topics

MARGIN = 3
IMAGE_TOKENS = 3000
REQUEST_TOKENS = 1000
MAPPING_OUTPUT_TOKENS = 3000
_MEASURES: dict[tuple, dict] = {}


def usable_text(text: str | None) -> bool:
    return len((text or "").strip()) >= outline.document_text.IMAGE_TEXT_CHARS and "\x00" not in (text or "")


def decide(pages: outline.Pages, *, agents: int = 9, limit: int | None = None) -> dict:
    """Estimate before a paid read. Costs are assumptions, not billed tokens.

    Each agent is estimated to read one equal share, with 25% overlap for
    filters and margins. Each share adds one request. The map adds one read
    and 3,000 output tokens. Images use the existing map estimate.
    """
    import gld_settings
    import session_limits

    threshold = gld_settings.heavy_page_tokens()
    tokens = [int((len(text or "") + 3) // 4) for text in pages.texts]
    scans = [i for i, text in enumerate(pages.texts, 1) if not usable_text(text)]
    image_count = len(set(pages.image_pages) | set(scans))
    total = sum(tokens) + IMAGE_TOKENS * image_count
    attach = max(1, agents) * total
    blocks = int(total * 2.25) + (max(1, agents) + 1) * REQUEST_TOKENS + MAPPING_OUTPUT_TOKENS
    measures = {"pages": len(tokens), "text_tokens": tokens, "scan_pages": scans,
                "heavy_page_tokens": threshold, "attach_estimate": attach,
                "blocks_estimate": blocks}
    try:
        limit = session_limits.attach_max_pages() if limit is None else limit
    except ValueError:
        limit = 0
    if pages.problem or not tokens or not any(tokens):
        mode, reason = "pages", "text_unknown"
    elif len(tokens) > limit:
        mode, reason = "pages", "above_attach_limit"
    elif max(tokens) >= threshold and blocks < attach:
        mode, reason = "blocks", "dense_text"
    elif max(tokens) < threshold and not scans:
        mode, reason = "attach", "light"
    else:
        mode, reason = "pages", "text_unknown" if scans else "fallback"
    return {"mode": mode, "reason": reason, "decided_by": "code", "measures": measures}


def measure(path: Path, sha: str = "") -> dict:
    """Read once per unchanged PDF and threshold in this process. No write."""
    import gld_settings
    import session_limits

    try:
        stat = path.stat()
        key = (str(path), sha, stat.st_size, stat.st_mtime_ns,
               gld_settings.heavy_page_tokens(), session_limits.attach_max_pages())
        if key not in _MEASURES:
            _MEASURES[key] = decide(outline.read_pages(path))
        return copy.deepcopy(_MEASURES[key])
    except Exception:
        return decide(outline.Pages(problem="Text measure unavailable"), limit=0)


def select(blocks: list[dict], ids: list[str]) -> list[dict]:
    """Resolve ids and ranges in the model's order. Never infer boundaries."""
    names = [block["block_id"] for block in blocks]
    chosen = []
    for name in ids:
        if name in names:
            selected = [blocks[names.index(name)]]
        else:
            selected = []
            for first, start in enumerate(names):
                for last in range(first, len(names)):
                    if name == f"{start}-{names[last]}":
                        selected = blocks[first:last + 1]
                        break
                if selected:
                    break
        for block in selected:
            if block not in chosen:
                chosen.append(block)
    return chosen


def keep(entry: Any, texts: list[str]) -> dict | None:
    """Read pointers from a block answer. Unusable pointers mean pages.

    This is parsing only. No quote search, semantic boundary check, or retry.
    A line past the end stays: the read tool returns its whole page.
    """
    try:
        result = copy.deepcopy(entry)
        blocks = result["blocks"]
        if not isinstance(blocks, list) or not blocks:
            return None
        seen = set()
        for block in blocks:
            name = block["block_id"]
            if not isinstance(name, str) or not name.strip() or name in seen:
                return None
            seen.add(name)
            if block["kind"] not in {"question", "heading", "table", "note"}:
                return None
            if block["agent"] not in (*topics.AGENTS, None):
                return None
            for field in ("page", "first_line", "end_page", "last_line"):
                if type(block[field]) is not int or block[field] < 1:
                    return None
            if not block["page"] <= block["end_page"] <= len(texts):
                return None
            if block["page"] == block["end_page"] and block["first_line"] > block["last_line"]:
                return None
            block["lines_on_page"] = len((texts[block["page"] - 1] or "").splitlines())
        sections = result.get("sections", {})
        if not isinstance(sections, dict):
            return None
        for agent, section in sections.items():
            if agent not in topics.AGENTS or not isinstance(section, dict):
                return None
            ids = section.get("blocks", [])
            if not isinstance(ids, list) or any(not isinstance(value, str) for value in ids):
                return None
            if not ids:
                ids = [block["block_id"] for block in blocks if block["agent"] == agent]
            if any(not select(blocks, [name]) for name in ids):
                return None
            section["blocks"] = ids
            section["pages"] = [[b["page"], b["end_page"]] for b in select(blocks, ids)]
        # Preserve blocks even if the model omitted the section entry.
        for agent in topics.AGENTS:
            own = [b for b in blocks if b["agent"] == agent]
            if own and agent not in sections:
                sections[agent] = {"blocks": [b["block_id"] for b in own],
                                   "pages": [[b["page"], b["end_page"]] for b in own],
                                   "filter": [], "not_printed": []}
        result["sections"] = sections
        return result
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def excerpt(block: dict, page: int, text: str | None) -> dict:
    """Cut raw extracted lines, with three lines of context on both ends."""
    lines = (text or "").splitlines()
    count = len(lines)
    first = block["first_line"] if page == block["page"] else 1
    last = block["last_line"] if page == block["end_page"] else count
    whole = not count or first > count or last > count
    low, high = (1, count) if whole else (max(1, first - MARGIN), min(count, last + MARGIN))
    note = (f"whole page {page}: the question pointer has no usable lines"
            if whole else f"excerpt of page {page}, lines {low}-{high} of {count}: "
            "read the whole page if the question looks cut")
    return {"block_id": block["block_id"], "page": page,
            "lines": f"{low}-{high}", "lines_on_page": count,
            "note": note, "text": "\n".join(lines[low - 1:high])}


def flag(held: dict, code: str, *, agent: str | None = None,
         page: int | None = None) -> dict | None:
    """Add one code-written, value-free flag for this document and place."""
    name = held.get("document", {}).get("file", "document")
    said = {"fallback_pages": f"{name}   map failed: read by pages",
            "scan_page": f"{name}   page {page} is a scan: read whole",
            "read_past": f"{agent} also used page {page}, which its map did not cover: added to the next map"}[code]
    flags = held.setdefault("flags", [])
    if any((item.get("code"), item.get("agent"), item.get("page")) ==
           (code, agent, page) for item in flags):
        return None
    item = {"code": code, "agent": agent, "page": page, "said": said}
    flags.append(item)
    return item


def save_flag(folder: Path | None, held: dict, code: str, **kwargs: Any) -> dict | None:
    if code == "fallback_pages":
        held.setdefault("reading", {}).update(mode="pages", reason="fallback")
        held["status"] = store.OUTLINE_ONLY
    item = flag(held, code, **kwargs)
    if item and folder is not None:
        try:
            latest = store.load(folder, held["document"]["sha256"]) or held
            if latest is not held:
                if code == "fallback_pages":
                    latest.setdefault("reading", {}).update(mode="pages", reason="fallback")
                    latest["status"] = store.OUTLINE_ONLY
                flag(latest, code, **kwargs)
            store.save(folder, latest)
        except Exception:
            pass
    return item


def load_for(survey: Path, sha: str) -> dict | None:
    """A current map, or None. No new checks can stop a find."""
    try:
        import docmap_mapper as mapper
        held = store.load(store.folder_for(survey), sha)
        return held if store.is_valid(held, mapper.prompt_sha256()) else None
    except Exception:
        return None


def has_blocks(held: dict | None) -> bool:
    return bool(held and held.get("reading", {}).get("mode") == "blocks"
                and held.get("status") in store.MODEL_STATUSES and held.get("blocks"))


def question_count(held: dict) -> int:
    return sum(block.get("kind") == "question" for block in held.get("blocks", []))


# CHANGED (2026-10-20, codebook tabs): the sentence about a codebook that
# the map reads by tab.
CODEBOOK_TOOL_TEXT = (
    "Read the codebook entry of each named variable: its name, its label and "
    "its value codes, with three context lines. The block id is the variable "
    "name. For a codebook that the map reads by tab, the block id is an id "
    "from its tabs list. Use read_questionnaire_pages or "
    "read_questionnaire_file whenever an entry looks cut or the map does not "
    "answer.")


def tool_schema(*, codebook: bool = False, document_ids: list[str] | None = None) -> dict:
    """The read_blocks tool. ``codebook`` (every map is a codebook map)
    gives the codebook words and the list of the codebook ids. Without it,
    the schema is the one of before (Added 2026-10-17, codebook map)."""
    description = (CODEBOOK_TOOL_TEXT if codebook else
                   "Read mapped question ids or ranges with three context lines. "
                   "Use read_questionnaire_pages whenever a question looks cut or a map does not answer.")
    document = {"type": "string"}
    if codebook and document_ids:
        document = {"type": "string", "enum": sorted(document_ids)}
    return {"name": "read_blocks", "description": description,
            "input_schema": {"type": "object", "properties": {
                "document_id": document,
                "block_ids": {"type": "array", "items": {"type": "string"}}},
                "required": ["document_id", "block_ids"], "additionalProperties": False}}


# ---------------------------------------------------------------------------
# the codebook maps (Added 2026-10-17, codebook map)
# ---------------------------------------------------------------------------
#
# Owner, 2026-10-17: "Can you also add a doc map? So if there's no
# questionnaire, you can use create a doc map out of the codebook." Only a
# survey with no file in Doc/Questionnaires gets a codebook map. A PDF
# codebook gets its variable blocks from the paid map (reading reason
# CODEBOOK). An Excel, CSV or text codebook gets them from code for free
# (reading reason CODEBOOK_ROWS): its rows already hold the name, the label
# and the value codes of each variable.

CODEBOOK = "codebook"
CODEBOOK_ROWS = "codebook_rows"
# The version of the row rule. A change of row_blocks changes it, so a
# saved row map of the old rule is not valid.
ROWS_KEY = hashlib.sha256(b"codebook rows, rule 1").hexdigest()
# A variable name: a letter or "_" first, then letters, digits and . _ $ # @.
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.$#@]{0,63}")
# The cells of a workbook row: "A: text | B: text".
_WORKBOOK_CELL = re.compile(r"(?:^| \| )([A-Z]{1,3}): ")
# A text line that starts a variable: the name at the line start, then a
# tab, two spaces or more, ":", "=", " - ", or the line end.
_TEXT_NAME = re.compile(r"(\S+?)(?:\t|  +|\s*[:=]\s|\s+-\s|\s*$)")
# Fewer names than this, or names that repeat, give no block map.
MIN_VARIABLES = 3
DISTINCT_SHARE = 0.9
# CHANGED (2026-10-20, codebook tabs): a row codebook with no variable
# column (row_blocks gives None) gets one code-written flag, and a workbook
# with two or more tabs gets one tab block for each tab (tab_blocks). Owner,
# 2026-10-20: "just flag it, but still send it out to the agent, or maybe
# try, at least by tabs, if there are multiple tabs, we should be able to
# index that in the doc or variable map".
NO_VARIABLE_COLUMN = "no_variable_column"
NO_COLUMN_BY_TAB = ("This codebook has no variable column that code can read. "
                    "The agents read it by tab.")
NO_COLUMN_WHOLE = ("This codebook has no variable column that code can read. "
                   "The agents read the whole file.")
TAB_KIND = "table"
# A tab longer than this gets one block for each part, so one read gives no
# more text than one part of the file tool (section_session.FILE_PART_CHARS).
TAB_PART_CHARS = 20_000


def is_codebook(held: dict | None) -> bool:
    """True for a codebook map (a PDF or a row codebook)."""
    reason = ((held or {}).get("reading") or {}).get("reason")
    return reason in (CODEBOOK, CODEBOOK_ROWS)


def _row_cells(row: Any) -> list[tuple[str, str]]:
    """(column, text) of the cells of one row, in order. A workbook row
    keeps its column letters; a CSV row numbers its cells; a text line gives
    its first word when the word stands alone as a name would."""
    text = str(getattr(row, "text", "") or "")
    place = str(getattr(row, "place", "") or "")
    if getattr(row, "sheet", None) is not None:
        marks = list(_WORKBOOK_CELL.finditer(text))
        cells = []
        for index, mark in enumerate(marks):
            end = marks[index + 1].start() if index + 1 < len(marks) else len(text)
            cells.append((mark.group(1), text[mark.end():end].strip()))
        return cells
    if place.startswith("row "):
        return [(str(index), cell.strip()) for index, cell in enumerate(text.split(" | "))]
    if text[:1].isspace():
        return []
    found = _TEXT_NAME.match(text)
    return [("0", found.group(1))] if found else []


def row_blocks(rows: Any) -> list[dict] | None:
    """The variable blocks of the rows of one codebook file, or None.

    Code decides the columns by structure and reads no word. A cell is a
    workbook column, a cell of a CSV row, or the first word of a text line
    (_row_cells). The name column is the leftmost column with at least
    MIN_VARIABLES distinct variable names (NAME) that do not repeat
    (DISTINCT_SHARE): a variable name stands once in a codebook, while a
    value label such as a yes or a no repeats. A block starts at each row
    whose name cell holds a name, and it runs to the row before the next
    one in the same sheet, so it holds the label and the value codes that
    follow. The first row of a sheet with no digit is its heading. Line
    numbers count the rows of the file from 1, as page 1 of the file. A
    file with no such column gives None."""
    rows = list(rows or ())
    cells = [_row_cells(row) for row in rows]
    columns: dict[str, list[str]] = {}
    for found in cells:
        for key, value in found:
            if NAME.fullmatch(value):
                columns.setdefault(key, []).append(value)

    def place(key: str) -> tuple[int, str]:
        return (int(key), "") if key.isdigit() else (len(key), key)

    column = next((key for key in sorted(columns, key=place)
                   if len(set(columns[key])) >= MIN_VARIABLES
                   and len(set(columns[key])) >= DISTINCT_SHARE * len(columns[key])),
                  None)
    if column is None:
        return None
    starts: list[tuple[int, str]] = []
    for index, found in enumerate(cells):
        value = dict(found).get(column, "")
        if NAME.fullmatch(value):
            starts.append((index, value))
    first_of_sheet = {}
    for index, row in enumerate(rows):
        first_of_sheet.setdefault(getattr(row, "sheet", None), index)
    blocks: list[dict] = []
    used: dict[str, int] = {}
    for number, (index, name) in enumerate(starts):
        end = starts[number + 1][0] - 1 if number + 1 < len(starts) else len(rows) - 1
        sheet = getattr(rows[index], "sheet", None)
        while end > index and getattr(rows[end], "sheet", None) != sheet:
            end -= 1
        used[name] = used.get(name, 0) + 1
        block_id = name if used[name] == 1 else f"{name}#{used[name]}"
        heading = (first_of_sheet.get(sheet) == index
                   and not any(ch.isdigit() for ch in str(rows[index].text)))
        blocks.append({"block_id": block_id,
                       "kind": "heading" if heading else "question",
                       "agent": None, "page": 1, "first_line": index + 1,
                       "end_page": 1, "last_line": end + 1,
                       "lines_on_page": len(rows), "sheet": sheet})
    return blocks


def tab_blocks(rows: Any) -> list[dict] | None:
    """One tab block for each tab of a workbook with two or more tabs that
    hold rows, or None (Added 2026-10-20, codebook tabs).

    Code reads no word. The block id is the tab name, and the block runs
    from the first row of the tab to its last row. A tab whose rows are
    longer than TAB_PART_CHARS gets one block for each part, with the ids
    "<tab> part 1", "<tab> part 2" and so on. Line numbers count the rows of
    the file from 1, as row_blocks does."""
    rows = list(rows or ())
    spans: dict[str, list[int]] = {}
    for index, row in enumerate(rows):
        sheet = getattr(row, "sheet", None)
        if sheet is not None:
            spans.setdefault(str(sheet), []).append(index)
    if len(spans) < 2:
        return None
    found: list[dict] = []
    for sheet, indexes in spans.items():
        parts: list[list[int]] = [[]]
        size = 0
        for index in indexes:
            cost = len(" ".join(str(rows[index].line()).split())) + 1
            if parts[-1] and size + cost > TAB_PART_CHARS:
                parts.append([])
                size = 0
            parts[-1].append(index)
            size += cost
        for number, part in enumerate(parts, 1):
            found.append({"block_id": sheet if len(parts) == 1 else f"{sheet} part {number}",
                          "kind": TAB_KIND, "agent": None, "page": 1,
                          "first_line": part[0] + 1, "end_page": 1,
                          "last_line": part[-1] + 1, "lines_on_page": len(rows),
                          "sheet": sheet})
    return found


def tab_count(held: dict | None) -> int:
    """The tabs of a row codebook map that code made by tab, or 0 (Added
    2026-10-20, codebook tabs). A tab with parts counts once."""
    if not has_blocks(held) or (held.get("reading") or {}).get("reason") != CODEBOOK_ROWS:
        return 0
    found = held.get("blocks") or []
    if not all(item.get("kind") == TAB_KIND for item in found):
        return 0
    return len({item.get("sheet") for item in found})


def no_column_flag(held: dict | None) -> str | None:
    """The text of the flag of a row codebook with no variable column, or
    None (Added 2026-10-20, codebook tabs)."""
    for item in (held or {}).get("flags") or []:
        if isinstance(item, dict) and item.get("code") == NO_VARIABLE_COLUMN:
            return str(item.get("said") or "") or None
    return None


def block_lines(rows: Any) -> str:
    """The text of the rows of a file as the block reader numbers them:
    one row a line, each run of white space as one space."""
    return "\n".join(" ".join(row.line().split()) for row in rows)


def row_map(path: Path, sha: str, *, folder: str = "Technical",
            doc_type: str | None = None) -> dict:
    """The free block map of one row codebook (a map record of the store).
    A file that does not read, or holds no variable list, gives a record
    with no block and its ``problem`` (Added 2026-10-17, codebook map).

    CHANGED (2026-10-20, codebook tabs): a file whose rows read but hold no
    variable column gets one flag (NO_VARIABLE_COLUMN). A workbook with two
    or more tabs then gets its tab blocks (tab_blocks), so the agents read
    one tab with read_blocks. A file with one tab keeps no block, and the
    agents read the whole file. The file stays in the document set in both
    cases. A file with a variable column keeps its variable blocks."""
    held_outline, problem = outline.rows_outline(path)
    suffix = Path(path).suffix.lower()
    record = {
        "schema_version": store.SCHEMA_VERSION, "status": store.OUTLINE_ONLY,
        "document": {"sha256": sha, "file": Path(path).name, "folder": folder,
                     "kind": "workbook" if suffix in {".xls", ".xlsx", ".xlsm"} else "text",
                     "pages": 0, "doc_type": doc_type},
        "outline": held_outline, "features": {},
        "reading": {"mode": "pages", "reason": CODEBOOK_ROWS, "decided_by": "code"},
        "flags": [], "receipt": {"mapped_at": store.now(), "calls": 0},
    }
    if problem:
        record["document"]["problem"] = problem
        return record
    try:
        import survey_tools  # noqa: PLC0415

        found = survey_tools.document_rows(Path(path))
        blocks = row_blocks(found.rows) if found.problem is None else None
        tabs = tab_blocks(found.rows) if found.problem is None and not blocks else None
        read = found.problem is None
    except Exception:  # noqa: BLE001 - no rows give no block
        blocks, tabs, read = None, None, False
    if not blocks and read:
        record["flags"].append({"code": NO_VARIABLE_COLUMN, "agent": None,
                                "page": None,
                                "said": NO_COLUMN_BY_TAB if tabs else NO_COLUMN_WHOLE})
        if tabs:
            record.update(status=store.MAPPED, blocks=tabs, sections={},
                          summary=f"A codebook with {len(tabs)} tab blocks and "
                                  "no variable column.")
            record["reading"]["mode"] = "blocks"
            record["receipt"]["prompt_sha256"] = ROWS_KEY
        return record
    if not blocks:
        return record
    record.update(status=store.MAPPED, blocks=blocks, sections={},
                  summary=f"A codebook with {sum(b['kind'] == 'question' for b in blocks)} variables.")
    record["reading"]["mode"] = "blocks"
    record["receipt"]["prompt_sha256"] = ROWS_KEY
    return record


_ROW_MAPS: dict[tuple, dict] = {}


def cached_row_map(path: Path, sha: str, **kwargs: Any) -> dict:
    """row_map, once per unchanged file in this process. No write."""
    try:
        stat = Path(path).stat()
        key = (str(path), sha, stat.st_size, stat.st_mtime_ns)
    except OSError:
        return row_map(path, sha, **kwargs)
    if key not in _ROW_MAPS:
        _ROW_MAPS[key] = row_map(path, sha, **kwargs)
    return copy.deepcopy(_ROW_MAPS[key])


def select_variables(blocks: list[dict], ids: list[str]) -> list[dict]:
    """The blocks of a codebook map for the asked names: the exact name, or
    the same name in any case, with each repeat ("name#2") of it."""
    chosen = []
    for name in ids:
        key = str(name).casefold()
        found = [block for block in blocks
                 if str(block["block_id"]).split("#")[0].casefold() == key
                 or str(block["block_id"]).casefold() == key]
        for block in found:
            if block not in chosen:
                chosen.append(block)
    return chosen
