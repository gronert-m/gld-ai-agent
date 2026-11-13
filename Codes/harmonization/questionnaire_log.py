"""The questionnaire log: what earlier sessions found in the documents.

Added (2026-10-02, document access). Owner, 2026-10-01: "I didn't mean it
to send the questionnaire every time I wanted it to log information from
the questionnaire and read previous conversations if it's applicable".

Two files hold the log, and one reader reads both:

* prep's file, which the label fill writes:
  Work/harmonization-prep/labels/questionnaire-reads.jsonl
  (reviewed_labels.artifact_path(survey).parent / LOG_NAME);
* harmonization's file, Work/harmonization/questionnaire-reads.jsonl. It is
  append-only. Harmonization writes only under Work/harmonization, so it
  keeps its own file. Prep reads only its own file, so prep does not change.

A harmonization line holds the document's sha256 and ref, the page, the
sheet, the kind ("question" or "layout"), the source ("find:<S>",
"lstatus-read" or "DDI <file>"), the payload revision, the grounding that
code computed, and the accepted item without its document id. The log holds
document text and names only: no shortlist, no applies_if, no evidence_refs,
no column profile and no data value.

The reader keeps a line only when its sha256 matches a listed document, and
it maps the line to the current id of that document. A changed document has
a new sha256, so its old lines drop out of the index and stay in the file.

A logged entry never counts as a page read. The find and the reader get the
index (``index``) to choose their pages, and the tool read_questionnaire_log
(``reply``) for the logged universe and routing.

CHANGED (2026-10-02, owner addition, section 17): a DDI .xml codebook (root
codeBook) of Doc/Questionnaires or Doc/Technical is read by code once per
survey: for each variable its name, label, question text (qstnLit, with
preQTxt and ivuInstr), universe and categories. ``ensure_ddi`` writes these
into harmonization's file with the source "DDI <file>" and the location of
the variable in the XML. No sumStat and no frequency block is copied. Owner,
2026-10-02: "If there are two codebooks, it should prioritize reading the
xml over the pdf".

No model call and no network call happens here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Callable, Iterable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness", HERE.parent / "varprofile"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import document_text  # noqa: E402

LOG_NAME = "questionnaire-reads.jsonl"
TOOL = "read_questionnaire_log"
PREP_SOURCE = "prep"
DDI_SOURCE = "DDI {file}"
EXTRACT_SOURCE = "lstatus-read"
FIND_SOURCE = "find:{section}"
# The printed ids of one index row, then "+N more".
MAX_INDEX_IDS = 40
# The pages of one log read, and the characters of one reply.
MAX_LOG_PAGES = 12
MAX_REPLY_CHARS = 20_000
# A cut of the long texts of a DDI entry in a reply.
DDI_TEXT_CHARS = 200
WRITE_FAILED = ("The questionnaire log could not be written ({reason}). The "
                "find is saved.")
READ_FAILED = ("The questionnaire log could not be written ({reason}). The "
               "extract is saved.")
REPLY_CUT = ("The reply holds {shown} of the {total} entries of these pages. "
             "Ask for fewer pages, or search the file.")
UNKNOWN_DOCUMENT = ("The log has no entry for this document id. The log index "
                    "names the documents and pages that it holds.")
BAD_PAGES = "pages must be 1-{most} distinct page numbers."
KINDS = ("question", "layout")
GROUNDINGS = ("verified", "visual_only", "unverified")


# ---------------------------------------------------------------------------
# the DDI codebook (section 17)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DDIVariable:
    """One var element of a DDI codebook: names and document text only."""

    name: str
    label: str | None
    question: str | None
    pre_question: str | None
    instruction: str | None
    universe: str | None
    codes: tuple[tuple[str, str], ...]
    location: str


@dataclass(frozen=True)
class DDICodebook:
    """The variables of one DDI .xml codebook, in file order."""

    name: str
    variables: tuple[DDIVariable, ...] = field(default_factory=tuple)

    def names(self) -> list[str]:
        return [item.name for item in self.variables]


# The parse of each file, by its (path, size, mtime_ns).
_DDI: dict[tuple[str, int, int], tuple[DDICodebook | None, str]] = {}


def _text(element: Any) -> str | None:
    """The text of an element and its children, with each run of white
    space as one space."""
    words = " ".join(" ".join(element.itertext()).split())
    return words or None


def is_ddi(path: Path | str) -> bool | None:
    """True when the XML root is codeBook, False for another root, None
    when the file does not parse."""
    import xml.etree.ElementTree as ET  # noqa: PLC0415
    import label_sources  # noqa: PLC0415

    target = Path(path)
    if label_sources._ddi_guard(target):
        return None
    try:
        for _event, element in ET.iterparse(str(target), events=("start",)):
            return label_sources._ddi_local(element.tag) == "codeBook"
    except (ET.ParseError, OSError):
        return None
    return None


def read_codebook(path: Path | str) -> tuple[DDICodebook | None, str]:
    """(the codebook, "") or (None, why the file was not read).

    The guard of label_sources.read_ddi applies: a file over its size cap
    or with XML entities is not parsed. The tag rules of read_ddi apply too:
    the first labl of a var is its label, and a catgry needs a catValu and
    a labl. Only the var elements of dataDscr are read, so no sumStat and
    no catStat is copied."""
    import xml.etree.ElementTree as ET  # noqa: PLC0415
    import label_sources  # noqa: PLC0415

    target = Path(path)
    try:
        stat = target.stat()
        key = (str(target), stat.st_size, stat.st_mtime_ns)
    except OSError as error:
        return None, f"it does not open ({type(error).__name__})"
    if key in _DDI:
        return _DDI[key]
    reason = label_sources._ddi_guard(target)
    if reason:
        _DDI[key] = (None, reason)
        return _DDI[key]
    local = label_sources._ddi_local
    variables: list[DDIVariable] = []
    try:
        first = True
        for event, element in ET.iterparse(str(target), events=("start", "end")):
            tag = local(element.tag)
            if first:
                first = False
                if tag != "codeBook":
                    _DDI[key] = (None, f"its root is {tag}, not codeBook")
                    return _DDI[key]
                continue
            if event != "end" or tag != "var":
                continue
            name = " ".join((element.get("name") or "").split())
            if not name:
                element.clear()
                continue
            label = question = pre = instruction = universe = None
            codes: list[tuple[str, str]] = []
            for child in element:
                child_tag = local(child.tag)
                if child_tag == "labl" and label is None:
                    label = _text(child)
                elif child_tag == "universe" and universe is None:
                    universe = _text(child)
                elif child_tag == "qstn":
                    for part in child.iter():
                        part_tag = local(part.tag)
                        if part_tag == "qstnLit" and question is None:
                            question = _text(part)
                        elif part_tag == "preQTxt" and pre is None:
                            pre = _text(part)
                        elif part_tag == "ivuInstr" and instruction is None:
                            instruction = _text(part)
                elif child_tag == "catgry":
                    value = code_label = None
                    for part in child:
                        part_tag = local(part.tag)
                        if part_tag == "catValu" and value is None:
                            value = " ".join((part.text or "").split()) or None
                        elif part_tag == "labl" and code_label is None:
                            code_label = _text(part)
                    if value and code_label:
                        codes.append((value, code_label))
            variables.append(DDIVariable(
                name=name, label=label, question=question, pre_question=pre,
                instruction=instruction, universe=universe,
                codes=tuple(codes),
                location=f"codeBook/dataDscr/var[@name='{name}']"))
            element.clear()
    except ET.ParseError as error:
        _DDI[key] = (None, f"it is not well-formed XML ({error})")
        return _DDI[key]
    if not variables:
        _DDI[key] = (None, "it is a codeBook with no var element")
        return _DDI[key]
    _DDI[key] = (DDICodebook(name=target.name, variables=tuple(variables)), "")
    return _DDI[key]


def ddi_rows(path: Path | str) -> Any:
    """The rows of a DDI codebook for the file tool
    (survey_tools.DocumentRows): one row for each variable, at the place
    "var <name>", with its label, question, universe and codes.

    CHANGED (2026-10-03, guard round 2): a file that is the household list,
    by its name or by its header line, gives no rows and
    household_guard.REFUSAL as the reason, and it is not parsed. A copy of
    the list named report.xml comes here and not to document_rows. Owner,
    2026-10-03: "the household id should he stored somewhere but not in the
    output"."""
    import survey_tools  # noqa: PLC0415
    import household_guard  # noqa: PLC0415  (beside survey_tools)
    import row_values_guard  # noqa: PLC0415  (beside survey_tools)

    target = Path(path)
    if household_guard.refused(target, target.absolute()):
        return survey_tools.DocumentRows((), household_guard.REFUSAL, False)
    # A file that holds row values gives no rows either (2026-11-12).
    if row_values_guard.holds_row_values(target, target.absolute()):
        return survey_tools.DocumentRows((), row_values_guard.REASON, False)
    codebook, reason = read_codebook(path)
    if codebook is None:
        return survey_tools.DocumentRows(
            (), f"{Path(path).name!r} cannot be read: {reason}.", False)
    rows = []
    for item in codebook.variables:
        parts = [f"{item.name}: {item.label or ''}".rstrip(": ").rstrip()]
        for word, value in (("pre-question", item.pre_question),
                            ("question", item.question),
                            ("instruction", item.instruction),
                            ("universe", item.universe)):
            if value:
                parts.append(f"{word}: {value}")
        if item.codes:
            parts.append("codes: " + "; ".join(f"{code} = {label}"
                                               for code, label in item.codes))
        rows.append(survey_tools.DocumentRow(None, f"var {item.name}",
                                             " | ".join(parts)))
    return survey_tools.DocumentRows(tuple(rows), None, False)


# ---------------------------------------------------------------------------
# the files
# ---------------------------------------------------------------------------


def prep_log(survey: Path | str) -> Path | None:
    """Prep's file, or None when the survey has no prep labels folder."""
    try:
        import reviewed_labels  # noqa: PLC0415

        return reviewed_labels.artifact_path(survey).parent / LOG_NAME
    except Exception:  # noqa: BLE001 - no prep folder means no prep log
        return None


def harmonization_log(root: Path | str) -> Path:
    """Harmonization's file in Work/harmonization."""
    return Path(root) / LOG_NAME


def harmonization_root(survey: Path | str) -> Path | None:
    """Work/harmonization of the survey, or None when it cannot be found."""
    try:
        import plan_choices  # noqa: PLC0415

        return Path(plan_choices.plan_file(Path(survey).resolve())).parent.absolute()
    except Exception:  # noqa: BLE001 - no Work folder means no log
        return None


def _lines(path: Path | None) -> list[dict[str, Any]]:
    """The records of one file. A line that does not parse is skipped."""
    if path is None:
        return []
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    found = []
    for line in text.splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            found.append(record)
    return found


# ---------------------------------------------------------------------------
# the reader
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    """One logged item, mapped to the current id of its document."""

    document_id: str
    sha256: str
    page: int
    sheet: str | None
    kind: str
    source: str
    grounding: str | None
    item: dict
    logged_at: str
    order: int

    def identity(self) -> str:
        """The folded printed id, else the folded id; the folded name of a
        layout item."""
        if self.kind == "layout":
            return document_text.fold(self.item.get("name"))
        for key in ("printed_id", "id", "source_variable"):
            value = self.item.get(key)
            if isinstance(value, str) and value.strip():
                return document_text.fold(value)
        return ""

    def shown_id(self) -> str | None:
        """The id that the index shows: the printed id, the id or the name."""
        keys = ("name",) if self.kind == "layout" else ("printed_id", "id")
        for key in keys:
            value = self.item.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()[:64]
        return None


def _targets(manifest: Mapping[str, Any]) -> dict[str, tuple[str, int]]:
    """{sha256: (current id, pages)} of every listed document."""
    found: dict[str, tuple[str, int]] = {}
    for key in ("documents", "files"):
        for item in manifest.get(key) or []:
            if not isinstance(item, Mapping):
                continue
            sha = item.get("sha256")
            if isinstance(sha, str) and sha not in found:
                pages = item.get("pages", 1)
                found[sha] = (str(item.get("id")),
                              pages if isinstance(pages, int) else 1)
    return found


def _page(value: Any, pages: int) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not 1 <= value <= pages:
        return None
    return value


def read_entries(survey: Path | str, manifest: Mapping[str, Any], *,
                 root: Path | str | None = None) -> list[Entry]:
    """The entries of prep's file and harmonization's file whose sha256
    matches a listed document, without duplicates. Prep's file is read
    first. Of two lines with the same sha256, page, sheet, kind and folded
    printed id (or id, or name), the newest one stays."""
    targets = _targets(manifest)
    if not targets:
        return []
    raw: list[Entry] = []
    order = 0
    for record in _lines(prep_log(survey)):
        target = targets.get(record.get("document_sha256"))
        page = _page(record.get("page"), target[1]) if target else None
        if target is None or page is None:
            continue
        question_id = record.get("question_id")
        variable = record.get("source_variable")
        item = {
            "printed_id": question_id if isinstance(question_id, str)
            and len(question_id) <= 64 else None,
            "source_variable": variable if isinstance(variable, str)
            and len(variable) <= 128 else None,
        }
        order += 1
        raw.append(Entry(target[0], record["document_sha256"], page, None,
                         "question", PREP_SOURCE, None, item,
                         str(record.get("logged_at") or ""), order))
    home = Path(root) if root is not None else harmonization_root(survey)
    for record in _lines(harmonization_log(home) if home is not None else None):
        target = targets.get(record.get("document_sha256"))
        page = _page(record.get("page"), target[1]) if target else None
        item = record.get("item")
        kind = record.get("kind")
        source = record.get("source")
        sheet = record.get("sheet")
        if (target is None or page is None or not isinstance(item, dict)
                or kind not in KINDS or not isinstance(source, str)
                or not (sheet is None or isinstance(sheet, str))):
            continue
        grounding = record.get("grounding")
        order += 1
        raw.append(Entry(target[0], record["document_sha256"], page, sheet,
                         kind, source,
                         grounding if grounding in GROUNDINGS else None,
                         dict(item), str(record.get("logged_at") or ""), order))
    kept: dict[tuple[Any, ...], Entry] = {}
    for entry in raw:
        key = (entry.sha256, entry.page, entry.sheet, entry.kind,
               entry.identity())
        held = kept.get(key)
        if held is None or (entry.logged_at, entry.order) \
                >= (held.logged_at, held.order):
            kept[key] = entry
    return sorted(kept.values(), key=lambda entry: (
        entry.document_id, entry.page, entry.sheet or "", entry.order))


def index(entries: Sequence[Entry], attached: Iterable[str] = (),
          workbooks: Iterable[str] = ()) -> list[dict[str, Any]]:
    """The log index: one row {document_id, page, sheet (workbooks only),
    ids} for each logged page of a document that the session does not
    attach, sorted by document and page. ``ids`` lists at most
    MAX_INDEX_IDS printed ids, then "+N more"."""
    skip = set(attached)
    books = set(workbooks)
    rows: dict[tuple[str, int, str | None], list[str]] = {}
    for entry in entries:
        if entry.document_id in skip:
            continue
        key = (entry.document_id, entry.page,
               entry.sheet if entry.document_id in books else None)
        ids = rows.setdefault(key, [])
        shown = entry.shown_id()
        if shown is not None and shown not in ids:
            ids.append(shown)
    result = []
    for (document_id, page, sheet), ids in sorted(
            rows.items(), key=lambda pair: (pair[0][0], pair[0][1],
                                            pair[0][2] or "")):
        row: dict[str, Any] = {"document_id": document_id, "page": page}
        if sheet is not None:
            row["sheet"] = sheet
        shown = ids[:MAX_INDEX_IDS]
        if len(ids) > MAX_INDEX_IDS:
            shown.append(f"+{len(ids) - MAX_INDEX_IDS} more")
        row["ids"] = shown
        result.append(row)
    return result


def tool_schema() -> dict[str, Any]:
    """The schema of read_questionnaire_log. The document id is a string,
    and code checks it."""
    return {
        "name": TOOL,
        "description": (
            "Read what earlier sessions found on the pages of one document: "
            "the question ids, the universe, the routing and the reference "
            "period, or the variables of a codebook. It is free and local. "
            "Use it to choose pages. A logged entry is not a page read. "
            f"Give at most {MAX_LOG_PAGES} pages."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "document_id": {"type": "string", "minLength": 1,
                                "maxLength": 128},
                "pages": {"type": "array", "minItems": 1,
                          "maxItems": MAX_LOG_PAGES, "uniqueItems": True,
                          "items": {"type": "integer", "minimum": 1}},
            },
            "required": ["document_id"],
            "additionalProperties": False,
        },
    }


def _cut(value: Any) -> Any:
    if isinstance(value, str) and len(value) > DDI_TEXT_CHARS:
        return value[:DDI_TEXT_CHARS] + "..."
    return value


def compact(entry: Entry) -> dict[str, Any]:
    """The reply shape of one entry."""
    item = entry.item
    if entry.source == PREP_SOURCE:
        return {"printed_id": item.get("printed_id"),
                "source_variable": item.get("source_variable"),
                "page": entry.page, "source": PREP_SOURCE}
    if entry.kind == "layout":
        shown = {"name": item.get("name"), "label": item.get("label"),
                 "page": entry.page, "sheet": entry.sheet,
                 "source": entry.source, "grounding": entry.grounding}
        if entry.source.startswith("DDI "):
            shown.update({"question": _cut(item.get("question")),
                          "universe": _cut(item.get("universe")),
                          "codes": len(item.get("codes") or []),
                          "location": item.get("location")})
        return shown
    shown = {key: item.get(key) for key in (
        "id", "printed_id", "universe", "routing", "reference_period")}
    shown.update({"page": entry.page, "source": entry.source,
                  "grounding": entry.grounding})
    if entry.sheet is not None:
        shown["sheet"] = entry.sheet
    return shown


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def reply(entries: Sequence[Entry], arguments: Any,
          attached: Iterable[str] = ()) -> tuple[str, tuple[Any, ...] | None]:
    """The reply of one log read and its read key. A refusal has the key
    None. The reply holds at most MAX_REPLY_CHARS characters; above that,
    it holds the first entries and a note that asks for fewer pages."""
    skip = set(attached)
    arguments = arguments if isinstance(arguments, Mapping) else {}
    document_id = arguments.get("document_id")
    held = [entry for entry in entries
            if entry.document_id == document_id and document_id not in skip]
    if not isinstance(document_id, str) or not held:
        return _canonical({"status": "refused", "reason": UNKNOWN_DOCUMENT}), None
    pages = arguments.get("pages")
    if pages is not None:
        if (not isinstance(pages, list) or not 1 <= len(pages) <= MAX_LOG_PAGES
                or any(isinstance(page, bool) or not isinstance(page, int)
                       or page < 1 for page in pages)
                or len(set(pages)) != len(pages)):
            return _canonical({"status": "refused", "reason": BAD_PAGES.format(
                most=MAX_LOG_PAGES)}), None
        held = [entry for entry in held if entry.page in set(pages)]
    body: dict[str, Any] = {"document_id": document_id,
                            "note": "A logged entry is not a page read.",
                            "entries": []}
    size = len(_canonical(body))
    shown: list[dict[str, Any]] = []
    for entry in held:
        piece = compact(entry)
        cost = len(_canonical(piece)) + 1
        if size + cost > MAX_REPLY_CHARS - 200:
            break
        shown.append(piece)
        size += cost
    body["entries"] = shown
    if len(shown) < len(held):
        body["more"] = REPLY_CUT.format(shown=len(shown), total=len(held))
    key = ("log", document_id, tuple(sorted(pages)) if pages else None)
    return _canonical(body), key


# ---------------------------------------------------------------------------
# the writer
# ---------------------------------------------------------------------------


def _records(manifest: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    found: dict[str, Mapping[str, Any]] = {}
    for key in ("documents", "files"):
        for item in manifest.get(key) or []:
            if isinstance(item, Mapping) and isinstance(item.get("id"), str):
                found.setdefault(item["id"], item)
    return found


def grounding(item: Mapping[str, Any], page_text: str | None, *,
              pdf: bool, kind: str, folded: str | None = None) -> str:
    """The grounding of one logged item on its page text.

    visual_only: the page is a PDF page, and its text has fewer than
    document_text.IMAGE_TEXT_CHARS (200) characters after a strip.
    verified: every needle of the item is in the page text (fold_tight
    compare). unverified: else, and also when the item has no needle.

    The needles do not depend on the file type. A question item, of a PDF
    or of another file, has one needle: its text_original, or its text_en
    when text_original is not a string or is blank. A layout item has its
    name and its label. A needle that is not a string, or is blank, is left
    out.

    CHANGED (2026-10-03, hotfix): ``folded`` is the page text after
    fold_tight, when the caller folded it already (lines_for folds each
    cited page once)."""
    text = page_text or ""
    if pdf and len(text.strip()) < document_text.IMAGE_TEXT_CHARS:
        return "visual_only"
    haystack = document_text.fold_tight(text) if folded is None else folded
    if kind == "layout":
        needles = [item.get("name"), item.get("label")]
    else:
        original = item.get("text_original")
        needles = [original if isinstance(original, str) and original.strip()
                   else item.get("text_en")]
    needles = [document_text.fold_tight(value) for value in needles
               if isinstance(value, str) and value.strip()]
    if needles and all(needle in haystack for needle in needles):
        return "verified"
    return "unverified"


def lines_for(result: Mapping[str, Any], manifest: Mapping[str, Any],
              page_text: Callable[[str, int], str | None], *,
              source: str, payload_revision: str,
              pdf_ids: Iterable[str],
              progress: Callable[[int, int], None] | None = None
              ) -> list[dict[str, Any]]:
    """One line for each accepted question and layout item of a find or an
    extract. ``page_text`` gives the text of one cited page (a file gives
    its whole text as page 1).

    CHANGED (2026-10-03, hotfix): each cited page is read and folded once.
    Before, the whole text of a file was read and folded again for each
    item, and a codebook find of a few thousand items held the screen on
    "checking the find result" for minutes. Owner, 2026-10-03: "its been
    checking the find result for 10 minutes now.. whsts goin gon".
    ``progress`` hears (item number, item count) before each item."""
    records = _records(manifest)
    pdfs = set(pdf_ids)
    now = datetime.now(timezone.utc).isoformat()
    found = []
    items = [("question", item) for item in result.get("questions") or []]
    items += [("layout", item) for item in result.get("layout_variables") or []]
    pages: dict[tuple[Any, int], tuple[str | None, str]] = {}
    for number, (kind, item) in enumerate(items, 1):
        if progress is not None:
            progress(number, len(items))
        if not isinstance(item, Mapping):
            continue
        document_id = item.get("document_id")
        record = records.get(document_id)
        page = item.get("page")
        if record is None or not isinstance(page, int):
            continue
        if (document_id, page) not in pages:
            try:
                text = page_text(document_id, page)
            except Exception:  # noqa: BLE001 - an unreadable page grounds nothing
                text = None
            pages[(document_id, page)] = (text,
                                          document_text.fold_tight(text or ""))
        text, folded = pages[(document_id, page)]
        found.append({
            "logged_at": now,
            "document_sha256": record.get("sha256"),
            "document_ref": record.get("ref"),
            "page": page,
            "sheet": item.get("sheet") if kind == "layout" else None,
            "kind": kind,
            "source": source,
            "payload_revision": payload_revision,
            "grounding": grounding(item, text, pdf=document_id in pdfs,
                                   kind=kind, folded=folded),
            "item": {key: value for key, value in item.items()
                     if key != "document_id"},
        })
    return found


def append(root: Path | str, lines: Sequence[Mapping[str, Any]]) -> int:
    """Append the lines to harmonization's file. Returns the count. An
    error goes to the caller, which keeps its saved work."""
    if not lines:
        return 0
    import section_session  # noqa: PLC0415

    home = Path(root)
    target = harmonization_log(home)
    section_session._assert_confined_output(target, home)
    target.parent.mkdir(parents=True, exist_ok=True)
    section_session._assert_confined_output(target, home)
    with target.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("".join(_canonical(dict(line)) + "\n" for line in lines))
    return len(lines)


def ddi_lines(codebook: DDICodebook, *, sha256: str, ref: str
              ) -> list[dict[str, Any]]:
    """One line for each variable of a DDI codebook."""
    now = datetime.now(timezone.utc).isoformat()
    source = DDI_SOURCE.format(file=codebook.name)
    found = []
    for item in codebook.variables:
        found.append({
            "logged_at": now, "document_sha256": sha256, "document_ref": ref,
            "page": 1, "sheet": None, "kind": "layout", "source": source,
            "payload_revision": None, "grounding": "verified",
            "item": {"name": item.name, "label": item.label,
                     "codes": [{"code": code, "label": label}
                               for code, label in item.codes],
                     "question": item.question,
                     "pre_question": item.pre_question,
                     "instruction": item.instruction,
                     "universe": item.universe,
                     "location": item.location},
        })
    return found


def ensure_ddi(root: Path | str, ddi: Iterable[Mapping[str, Any]]) -> int:
    """Write the variables of each DDI codebook into harmonization's file,
    once per codebook: a codebook whose sha256 already has lines with its
    DDI source is not written again. ``ddi`` holds {"path", "sha256",
    "ref"} records. Returns the lines written."""
    items = list(ddi)
    if not items:
        return 0
    done = {(record.get("document_sha256"), record.get("source"))
            for record in _lines(harmonization_log(root))}
    lines: list[dict[str, Any]] = []
    for record in items:
        codebook, _reason = read_codebook(record["path"])
        if codebook is None:
            continue
        source = DDI_SOURCE.format(file=codebook.name)
        if (record["sha256"], source) in done:
            continue
        lines += ddi_lines(codebook, sha256=record["sha256"], ref=record["ref"])
    return append(root, lines)


__all__ = [
    "DDICodebook", "DDIVariable", "Entry", "LOG_NAME", "TOOL", "append",
    "compact", "ddi_lines", "ddi_rows", "ensure_ddi", "grounding",
    "harmonization_log", "harmonization_root", "index", "is_ddi",
    "lines_for", "prep_log", "read_codebook", "read_entries", "reply",
    "tool_schema",
]
