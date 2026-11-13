"""The preamble of the do-file: fill it, show it and save it.

Added (2026-11-12, preamble). Owner, 2026-11-12: "the preamble, which is
... lines 1 to 37 of the do file template, we should be able to fill that
out ... a stage where it autofills the preamble. The default will be Stata
19 and author is World Bank Jobs Group. Data collection from and to is just
whatever is indicated in month, or otherwise it could be an information we
collect from the questionnaire ... the official report, or whatever. Source
of the data set is always the statistics office of that country. The sample
size and individual, those are things you can get from HHID and PID.
Sampling method is something that we can pick up from the documentation. If
not, let's just say two-stage sampling design. ... Let's just fill out ISIC,
ISCO, and ICLS if we're not sure about what INDUS and OCCUP is."

The step runs after the last card and before the draft do-file (``step``).

1. Code fills the fields that the saved run gives (``code_fields``): the
   counts of the approved hhid and pid, the first and the last month of the
   approved int_month and int_year, and the approved versions.
2. One model session reads the documents of the survey for the other
   fields (``DocumentSession``). It gets the field list and the document
   tools. It gets no data value and no count.
3. The owner defaults fill a field that neither gave (``DEFAULTS``).
4. The screen shows each field with its value and its source, and the
   person accepts or changes a field (``review``).

The record is Work/harmonization/preamble.json. The export writes its
fields on the tag lines of the preamble (``write``). A survey with no record
exports as before.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import textwrap
from typing import Any, Callable, Mapping, Sequence

import rotation_panel
import session_limits

HERE = Path(__file__).resolve().parent
RECORD_FILE = "preamble.json"
REQUEST_LOG = "preamble-requests.jsonl"
SCHEMA_VERSION = "1.0"
PROMPT_PATH = HERE / "prompts" / "preamble.md"
TOOL = "submit_preamble"
LINE_LIMIT = 99

# The fields of the preamble, in the order of the template.
FIELDS = (
    "Program name", "Application", "Author(s)", "Date created", "Country",
    "Survey Title", "Survey Year", "Study ID", "Data collection from",
    "Data collection to", "Source of dataset", "Sample size (HH)",
    "Sample size (IND)", "Sampling method", "Geographic coverage", "Currency",
    "ICLS Version", "ISCED Version", "ISCO Version", "OCCUP National",
    "ISIC Version", "INDUS National",
)
# The export sets these two when it writes the do-file, so the record
# changes them only when the person typed a value.
EXPORT_FIELDS = ("Program name", "Date created")
# The approved variables that code reads.
VARIABLES = ("hhid", "pid", "int_month", "int_year", "icls_v", "isced_version",
             "isco_version", "isic_version")
VERSIONS = {"ICLS Version": "icls_v", "ISCED Version": "isced_version",
            "ISCO Version": "isco_version", "ISIC Version": "isic_version"}
MONTHS = ("Data collection from", "Data collection to")
NOT_FILLED = "Not filled in"

# The owner defaults (2026-11-12).
APPLICATION = "Stata 19"
AUTHOR = "World Bank Jobs Group (gld@worldbank.org)"
DEFAULTS = {"Sampling method": "Two-stage sampling design",
            "Source of dataset": "National Statistics Office of {country}"}

# What the model session looks for in the documents. The text of each field
# goes into the request. It names no survey and no country.
DOCUMENT_FIELDS = {
    "Data collection from": "The first month of the fieldwork, as MM/YYYY.",
    "Data collection to": "The last month of the fieldwork, as MM/YYYY.",
    "Source of dataset": ("The name of the national statistics office that "
                          "collected the survey."),
    "Sampling method": ("The sample design in a few words, for example the "
                        "number of stages and the stratification."),
    "Geographic coverage": ("The lowest geographic level at which the survey "
                            "is representative."),
    "Currency": "The currency of the wage and income questions.",
    "Study ID": ("The identifier of the study in a microdata library or a "
                 "data catalogue, when a document prints one."),
    "OCCUP National": ("The name and the version of the national "
                       "classification of occupations of the survey. Answer "
                       "not found when no document names one."),
    "INDUS National": ("The name and the version of the national "
                       "classification of industries of the survey. Answer "
                       "not found when no document names one."),
}
MAX_VALUE_CHARS = 200
MAX_REFUSALS = 3
_MONTH = re.compile(r"(0[1-9]|1[0-2])/[0-9]{4}")

# Who set a field.
CODE, DOCUMENTS, DEFAULT, PERSON, NOBODY = "code", "documents", "default", "person", "nobody"
DEFAULT_SOURCE = "default, not from a document"
PERSON_SOURCE = "typed by the person"
NOT_FOUND_SOURCE = "not found in the documents"
NOT_READ_SOURCE = "the documents were not read"
NO_APPROVAL_SOURCE = "no approved value"

# The screen lines.
TITLE = "preamble of the do-file"
DOCUMENTS_QUESTION = ("Type yes to fill the preamble from the documents "
                      "(Enter fills it from the data and the defaults): ")
READING_LINE = ("Reading the documents for the preamble, with at most "
                "{limit} requests…")
READ_LINE = "The documents step used {requests}."
READ_FAILED = ("The documents step stopped ({reason}). The preamble uses the "
               "data and the defaults.")
STEP_FAILED = ("The preamble step did not run ({reason}). The do-file keeps "
               "the preamble fields that it has.")
SAVED_LINE = "The do-file uses the saved preamble: {path}"
CHANGED_LINE = ("The data gives a new value for {fields} since the saved "
                "preamble.")
ACCEPT_PROMPT = ("Press Enter to accept the preamble, or type the number of a "
                 "field to change it: ")
VALUE_PROMPT = "New value of {field}: "
BAD_NUMBER = "Type a number from 1 to {count}, or press Enter."
KEPT_LINE = "{field} keeps its value."
INTERRUPTED_LINE = "The preamble step was interrupted. No do-file was made."


# ---------------------------------------------------------------------------
# the fields that code fills
# ---------------------------------------------------------------------------

def _missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and value != value:
        return True
    return isinstance(value, str) and not value.strip()


def _whole(value: Any) -> int | None:
    """The whole number of one cell, or None."""
    if _missing(value) or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")) \
            or number != int(number):
        return None
    return int(number)


def collection_months(months: Sequence[Any] | None,
                      years: Sequence[Any] | None) -> tuple[str, str] | None:
    """(the first, the last) month of the interviews as MM/YYYY, from the
    rows that have a month and a year, or None."""
    if months is None or years is None:
        return None
    found = []
    for month, year in zip(months, years):
        month, year = _whole(month), _whole(year)
        if month is not None and year is not None and 1 <= month <= 12:
            found.append((year, month))
    if not found:
        return None
    first, last = min(found), max(found)
    return f"{first[1]:02d}/{first[0]}", f"{last[1]:02d}/{last[0]}"


def distinct(values: Sequence[Any]) -> int:
    """The count of the distinct values that are not missing."""
    return len({value for value in values if not _missing(value)})


def version_text(value: Any) -> str:
    """A version code of the data in the form of the preamble: isco_2008
    gives ISCO-08, isic_4 gives ISIC Rev. 4 and isced_2011 gives ISCED-2011.
    Any other text stays."""
    text = " ".join(str(value).split())
    match = re.fullmatch(r"(?i)isco[_ -]?([0-9]{4})", text)
    if match:
        return f"ISCO-{match[1][2:]}"
    match = re.fullmatch(r"(?i)isic[_ -]?([0-9]+(?:\.[0-9]+)?)", text)
    if match:
        return f"ISIC Rev. {match[1]}"
    match = re.fullmatch(r"(?i)isced[_ -]?([0-9]{4})", text)
    if match:
        return f"ISCED-{match[1]}"
    return text


def _version(values: Sequence[Any]) -> str | None:
    found = sorted({version_text(value) for value in values if not _missing(value)})
    return " / ".join(found) or None


def code_fields(facts: Mapping[str, Any],
                panel: Mapping[str, Any] | None = None) -> dict[str, tuple[str, str] | None]:
    """The value and the source of each field that code fills, or None for
    a field that the saved run does not give.

    ``facts`` is export_do.preamble_facts: the approved columns ("values"),
    the row count of the assembled data ("rows") and the locals of the
    survey folder ("locals"). ``panel`` is the record of rotation_panel.py.
    For a rotation panel, each count says what it counts."""
    values = facts.get("values") or {}
    locals_ = facts.get("locals") or {}
    rows = int(facts.get("rows") or 0)
    rotation = isinstance(panel, Mapping) \
        and panel.get("verdict") == rotation_panel.ROTATION_PANEL
    found: dict[str, tuple[str, str] | None] = {}
    for field, name in (("Country", "country"), ("Survey Title", "survey"),
                        ("Survey Year", "year")):
        found[field] = (locals_[name], "survey folder name") if locals_.get(name) else None
    months = collection_months(values.get("int_month"), values.get("int_year"))
    for field, value in zip(MONTHS, months or (None, None)):
        found[field] = (value, "approved int_month and int_year") if value else None
    households = None
    if "hhid" in values:
        count = distinct(values["hhid"])
        text = str(count)
        if rotation:
            # hhid leaves the time part out when the household grain holds
            # it, so each household counts one time.
            text += (" households, each counted once over the periods (rotation panel)"
                     if rotation_panel.household_period(panel)
                     else " distinct values of hhid over all periods (rotation panel)")
        households = (text, "data, distinct hhid")
    found["Sample size (HH)"] = households
    persons = None
    if "pid" in values:
        text = str(distinct(values["pid"]))
        if rotation:
            text += " distinct values of pid over all periods (rotation panel)"
        persons = (text, "data, distinct pid")
    elif rows:
        text = str(rows)
        if rotation:
            text += " records over all periods (rotation panel)"
        persons = (text, "data, row count")
    found["Sample size (IND)"] = persons
    for field, name in VERSIONS.items():
        text = _version(values[name]) if name in values else None
        found[field] = (text, f"approved card of {name}") if text else None
    return found


# ---------------------------------------------------------------------------
# the record
# ---------------------------------------------------------------------------

def one_line(value: Any) -> str:
    """A value as one line that is safe inside the comment of the preamble:
    the comment marks of Stata get a space."""
    text = " ".join(str(value).split())
    return text.replace("*/", "* /").replace("/*", "/ *")


def record_path(survey: Path | str) -> Path:
    import run_common  # noqa: PLC0415

    return run_common._harmonization_root(Path(survey)) / RECORD_FILE


def load(survey: Path | str) -> dict[str, Any] | None:
    """The saved record, or None when it is missing or not a record."""
    try:
        found = json.loads(record_path(survey).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - no record, so the export of before
        return None
    fields = found.get("fields") if isinstance(found, dict) else None
    if not isinstance(fields, list) or not all(
            isinstance(entry, dict) and entry.get("field") in FIELDS
            and isinstance(entry.get("value"), str) for entry in fields):
        return None
    return found


def save(survey: Path | str, record: Mapping[str, Any]) -> Path:
    import run_common  # noqa: PLC0415
    import section_session  # noqa: PLC0415

    root = run_common._harmonization_root(Path(survey))
    path = root / RECORD_FILE
    section_session._atomic_json(
        path, {**record, "saved_at": datetime.now(timezone.utc).isoformat()}, root=root)
    return path


def _fallback(field: str, country: str, read: bool) -> dict[str, Any]:
    """A field that neither code nor a document gave: its default, or
    NOT_FILLED."""
    if field in DEFAULTS:
        return {"value": DEFAULTS[field].format(country=country).strip(),
                "source": DEFAULT_SOURCE, "set_by": DEFAULT}
    if field in DOCUMENT_FIELDS:
        return {"value": NOT_FILLED, "set_by": NOBODY,
                "source": NOT_FOUND_SOURCE if read else NOT_READ_SOURCE}
    return {"value": NOT_FILLED, "source": NO_APPROVAL_SOURCE, "set_by": NOBODY}


def _export_field(field: str, facts: Mapping[str, Any]) -> dict[str, Any]:
    if field == "Program name":
        return {"value": str(facts.get("name") or NOT_FILLED), "source": "file name",
                "set_by": CODE}
    return {"value": datetime.now(timezone.utc).date().isoformat(),
            "source": "date of the export", "set_by": CODE}


def build(facts: Mapping[str, Any], code: Mapping[str, tuple[str, str] | None],
          answers: Mapping[str, Mapping[str, Any]], *, read: bool) -> dict[str, Any]:
    """The record of a first preamble. ``answers`` holds the accepted
    answers of the documents step, and ``read`` says that the step ran."""
    country = str((facts.get("locals") or {}).get("country") or "the country")
    fields = []
    for field in FIELDS:
        entry: dict[str, Any] = {"field": field}
        answer = answers.get(field) or {}
        if field in EXPORT_FIELDS:
            entry.update(_export_field(field, facts))
        elif field == "Application":
            entry.update(value=APPLICATION, source="default", set_by=DEFAULT)
        elif field == "Author(s)":
            entry.update(value=AUTHOR, source="default", set_by=DEFAULT)
        elif code.get(field):
            entry.update(value=code[field][0], source=code[field][1], set_by=CODE)
        elif answer.get("found"):
            page = answer.get("page")
            entry.update(value=one_line(answer["value"]), set_by=DOCUMENTS,
                         document=answer["file"], page=page,
                         source=answer["file"] + (f", page {page}" if page else ""))
        else:
            entry.update(_fallback(field, country, read))
        if field in code:
            entry["code_value"] = code[field][0] if code[field] else None
        fields.append(entry)
    return {"schema_version": SCHEMA_VERSION, "survey": Path(str(facts.get("survey") or "")).name,
            "documents_read": read, "fields": fields}


def refresh(saved: Mapping[str, Any], facts: Mapping[str, Any],
            code: Mapping[str, tuple[str, str] | None]) -> tuple[dict[str, Any], list[str]]:
    """The saved record with the values that code computes now, and the
    fields whose code value changed. A field that the person typed keeps its
    value, and its source names the new value of the data."""
    country = str((facts.get("locals") or {}).get("country") or "the country")
    held = {entry["field"]: dict(entry) for entry in saved["fields"]}
    read = bool(saved.get("documents_read"))
    fields, changed = [], []
    for field in FIELDS:
        entry = held.get(field) or {"field": field, **_fallback(field, country, read)}
        if field in EXPORT_FIELDS and entry.get("set_by") != PERSON:
            entry.update(_export_field(field, facts))
        elif field in code:
            new = code[field][0] if code[field] else None
            if entry.get("code_value") != new:
                changed.append(field)
                entry["code_value"] = new
                if entry.get("set_by") == PERSON:
                    entry["source"] = PERSON_SOURCE + (
                        f"; the data now gives {new}" if new else "")
                elif new is not None:
                    entry = {"field": field, "value": new, "source": code[field][1],
                             "set_by": CODE, "code_value": new}
                else:
                    entry = {"field": field, **_fallback(field, country, read),
                             "code_value": None}
        fields.append(entry)
    return {**saved, "fields": fields}, changed


def write(text: str, record: Mapping[str, Any]) -> str:
    """The preamble ``text`` of the do-file with each field of the record on
    the line of its tag. A field of EXPORT_FIELDS keeps the value of the
    export, unless the person typed one."""
    for entry in record.get("fields") or []:
        field = entry["field"]
        if field in EXPORT_FIELDS and entry.get("set_by") != PERSON:
            continue
        value = one_line(entry["value"]) or NOT_FILLED
        tag = re.escape(field)
        text = re.sub(rf"(?m)^(<_{tag}_>[ \t]*).*?([ \t]*</?_{tag}_>[ \t]*)$",
                      lambda match: match[1] + value + match[2], text, count=1)
    return text


# ---------------------------------------------------------------------------
# the documents step
# ---------------------------------------------------------------------------

def tool_schema(fields: Sequence[str]) -> dict[str, Any]:
    return {
        "name": TOOL,
        "description": ("Send the answer of each field. An answer that a "
                        "document gives has its document and its page. The "
                        "runtime checks the fields, the documents and the pages."),
        "input_schema": {
            "type": "object", "additionalProperties": False, "required": ["answers"],
            "properties": {"answers": {
                "type": "array", "minItems": 1,
                "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["field", "found", "value", "document_id", "page"],
                    "properties": {
                        "field": {"type": "string", "enum": list(fields)},
                        "found": {"type": "boolean"},
                        "value": {"type": ["string", "null"],
                                  "maxLength": MAX_VALUE_CHARS},
                        "document_id": {"type": ["string", "null"]},
                        "page": {"type": ["integer", "null"], "minimum": 1},
                    }}}},
        },
    }


class DocumentSession:
    """One model session that answers the preamble fields from the
    documents of the survey.

    The request holds the survey id, the field list and the document list.
    It holds no data value and no count. The tools are the document tools of
    the find. An accepted answer stays when a later answer is refused. The
    session ends when each field has an answer, after MAX_REFUSALS refused
    calls in a row, or at session_limits.MAX_PREAMBLE_REQUESTS requests."""

    def __init__(self, survey: Path, shared: Mapping[str, Any], fields: Sequence[str], *,
                 runner_factory: Callable[..., Any] | None = None) -> None:
        import document_access  # noqa: PLC0415
        import section_session  # noqa: PLC0415

        self.survey = Path(survey)
        self.fields = list(fields)
        documents = document_access.document_set(self.survey, shared)
        holder = documents.holder()
        self.provider = section_session.QuestionnaireToolProvider(
            holder, section_session.resolve_questionnaire_paths(self.survey, holder),
            page_form="once", offered=documents.pdf_ids, attached=())
        self.pages = section_session.questionnaire_page_counts(holder)
        self.files = {str(item.get("id")): Path(str(item.get("ref"))).name
                      for item in [*self.provider.manifest, *self.provider.file_manifest]}
        self.pdfs = set(documents.pdf_ids)
        self.tools = [*self.provider.tool_schemas(), tool_schema(self.fields)]
        self.runner_factory = runner_factory
        self.answers: dict[str, dict[str, Any]] = {}
        self.refusals = 0
        self.requests = 0
        survey_block = shared.get("survey") if isinstance(shared.get("survey"), Mapping) else {}
        self.opening = json.dumps({
            "message_type": "preamble_task",
            "survey": {"id": survey_block.get("id") or self.survey.name},
            "fields": [{"field": field, "asks": DOCUMENT_FIELDS[field]}
                       for field in self.fields],
            "documents": [{"document_id": identity, "file": name,
                           **({"pages": self.pages[identity]}
                              if identity in self.pdfs else {})}
                          for identity, name in self.files.items()],
        }, sort_keys=True)

    @property
    def has_documents(self) -> bool:
        return bool(self.files)

    def should_stop(self) -> bool:
        return all(field in self.answers for field in self.fields) \
            or self.refusals >= MAX_REFUSALS

    def _problem(self, answer: Any) -> str | None:
        """Why one answer is refused, or None."""
        if not isinstance(answer, Mapping) or answer.get("field") not in self.fields:
            return "The answer names no field of the list."
        field = answer["field"]
        if answer.get("found") is not True:
            return None
        value = answer.get("value")
        if not isinstance(value, str) or not value.strip() or len(value) > MAX_VALUE_CHARS:
            return f"{field}: give the value in at most {MAX_VALUE_CHARS} characters."
        if field in MONTHS and not _MONTH.fullmatch(value.strip()):
            return f"{field}: give the month as MM/YYYY."
        identity, page = answer.get("document_id"), answer.get("page")
        if identity not in self.files:
            return f"{field}: name the listed document that gives the value."
        if identity in self.pdfs and (isinstance(page, bool) or not isinstance(page, int)
                                      or not 1 <= page <= self.pages[identity]):
            return f"{field}: give the page of the document that gives the value."
        return None

    def _submit(self, arguments: Any) -> str:
        answers = arguments.get("answers") if isinstance(arguments, Mapping) else None
        if not isinstance(answers, list) or not answers:
            self.refusals += 1
            return json.dumps({"status": "refused", "reason": "Send the list of answers."})
        problems = []
        for answer in answers:
            problem = self._problem(answer)
            if problem:
                problems.append(problem)
                continue
            found = answer.get("found") is True
            identity = answer.get("document_id") if found else None
            self.answers[answer["field"]] = {
                "found": found, "value": answer.get("value") if found else None,
                "document_id": identity, "file": self.files.get(identity),
                "page": answer.get("page") if found and identity in self.pdfs else None}
        open_fields = [field for field in self.fields if field not in self.answers]
        if problems:
            self.refusals += 1
        else:
            self.refusals = 0
        return json.dumps({"status": "refused" if problems else "saved",
                           "problems": problems, "fields_without_answer": open_fields})

    def dispatch(self, name: str, arguments: Mapping[str, Any]) -> Any:
        import section_session  # noqa: PLC0415

        if self.should_stop():
            return json.dumps({"status": "stopped"})
        if name == TOOL:
            return self._submit(arguments)
        if self.provider.handles(name):
            try:
                return self.provider.dispatch(name, arguments, request=self.requests + 1)
            except section_session.SectionSessionError as error:
                return json.dumps({"status": "refused", "reason": str(error)})
        return section_session.unknown_tool_reply(self.tools)

    def _observe(self, record: Mapping[str, Any]) -> None:
        self.requests += 1
        self.log(record)

    def run(self) -> dict[str, dict[str, Any]]:
        import readiness_chat  # noqa: PLC0415
        import run_common  # noqa: PLC0415
        import section_session  # noqa: PLC0415

        root = run_common._harmonization_root(self.survey)
        self.log = section_session.ValueFreeRequestLog(
            root / REQUEST_LOG, agent="preamble", variable="preamble",
            section="preamble", attempt_id="preamble", output_root=root)
        readiness_chat.assert_no_gated_tools(self.tools)
        build = self.runner_factory or readiness_chat.build_runner
        runner = build("company", PROMPT_PATH.read_text(encoding="utf-8"), self.tools,
                       self.dispatch, observer=self._observe)
        runner.configure_limits(max_requests=session_limits.MAX_PREAMBLE_REQUESTS,
                                should_stop=self.should_stop)
        section_session.set_server_retries(runner, session_limits.SERVER_RETRIES)
        runner.run_turn(self.opening, retry_text=lambda: self.opening)
        return self.answers


# ---------------------------------------------------------------------------
# the screen
# ---------------------------------------------------------------------------

def field_lines(number: int, entry: Mapping[str, Any]) -> list[str]:
    """The screen lines of one field: its number, its name, its value and
    its source in brackets. A long value wraps under its first letter. No
    text is cut."""
    head = f"{number:>2}  {entry['field']:<20}  "
    body = f"{entry['value']} [{entry.get('source') or ''}]"
    pieces = textwrap.wrap(body, width=LINE_LIMIT - 4 - len(head),
                           break_long_words=False, break_on_hyphens=False) or [""]
    return [head + pieces[0], *(" " * len(head) + piece for piece in pieces[1:])]


def show(screen: Any, record: Mapping[str, Any]) -> None:
    screen.blank()
    screen.rule(TITLE)
    for number, entry in enumerate(record["fields"], start=1):
        for line in field_lines(number, entry):
            screen.line(line)


def _question_color() -> str:
    """The color of a question, as at every other call of screen.ask
    (plan_page.theme.QUESTION_COLOR). Added (2026-11-13, check of release
    24). The import waits until a question shows."""
    import plan_page  # noqa: PLC0415
    return plan_page.theme.QUESTION_COLOR


def review(screen: Any, record: dict[str, Any]) -> dict[str, Any]:
    """Show the preamble and take the changes of the person. Enter and the
    end of input accept it. A number, or a number and a value, changes one
    field."""
    show(screen, record)
    fields = record["fields"]
    while True:
        answer = screen.ask(ACCEPT_PROMPT, color=_question_color())
        if answer is None or not answer.strip():
            return record
        number, _space, value = answer.strip().partition(" ")
        if not (number.isascii() and number.isdigit() and 1 <= int(number) <= len(fields)):
            screen.dim(BAD_NUMBER.format(count=len(fields)))
            continue
        entry = fields[int(number) - 1]
        if not value.strip():
            value = screen.ask(VALUE_PROMPT.format(field=entry["field"]),
                               color=_question_color())
            if value is None:
                return record
        value = one_line(value)
        if not value:
            screen.dim(KEPT_LINE.format(field=entry["field"]))
            continue
        entry.pop("document", None)
        entry.pop("page", None)
        entry.update(value=value, source=PERSON_SOURCE, set_by=PERSON)
        for line in field_lines(int(number), entry):
            screen.line(line)


# ---------------------------------------------------------------------------
# the step
# ---------------------------------------------------------------------------

def _names(names: Sequence[str]) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _read_documents(survey: Path, screen: Any, facts: Mapping[str, Any],
                    code: Mapping[str, Any], *, ask_first: bool,
                    runner_factory: Callable[..., Any] | None
                    ) -> tuple[dict[str, dict[str, Any]], bool]:
    """(the accepted answers, True when the documents step ran)."""
    shared = facts.get("shared")
    wanted = [field for field in DOCUMENT_FIELDS if not code.get(field)]
    if not isinstance(shared, Mapping) or not wanted:
        return {}, False
    try:
        session = DocumentSession(survey, shared, wanted, runner_factory=runner_factory)
    except Exception as error:  # noqa: BLE001 - a flag, and the step goes on
        screen.mark("flag", READ_FAILED.format(reason=type(error).__name__), whole=True)
        return {}, False
    if not session.has_documents:
        return {}, False
    if ask_first:
        answer = screen.ask(DOCUMENTS_QUESTION, color=_question_color())
        if answer is None or answer.strip().lower() != "yes":
            return {}, False
    screen.line(READING_LINE.format(limit=session_limits.MAX_PREAMBLE_REQUESTS))
    try:
        session.run()
    except Exception as error:  # noqa: BLE001 - the accepted answers stay
        screen.mark("flag", READ_FAILED.format(reason=type(error).__name__), whole=True)
    count = session.requests
    screen.dim(READ_LINE.format(requests=f"{count} request" + ("" if count == 1 else "s")))
    return session.answers, True


def step(survey: Path | str, screen: Any, *, ask_first: bool = True,
         runner_factory: Callable[..., Any] | None = None) -> dict[str, Any] | None:
    """Fill, show and save the preamble of the survey, before the export.

    With no saved record, code fills its fields, the documents step fills
    the others, and the screen shows the preamble. ``ask_first`` asks one
    question before the documents step (the export that the person starts).
    The whole run does not ask, because its run page names the step. With a
    saved record, the screen shows again only when a value that code
    computes changed. It returns the record, or None when the step could
    not run. Then the export writes the preamble that it wrote before."""
    import export_do  # noqa: PLC0415

    survey = Path(survey).resolve()
    try:
        facts = {**export_do.preamble_facts(survey), "survey": str(survey)}
        code = code_fields(facts, rotation_panel.read_record(survey))
        saved = load(survey)
        if saved is not None:
            record, changed = refresh(saved, facts, code)
            if not changed:
                screen.dim(SAVED_LINE.format(path=record_path(survey)))
                return record
            screen.dim(CHANGED_LINE.format(fields=_names(changed)))
        else:
            answers, read = _read_documents(survey, screen, facts, code, ask_first=ask_first,
                                            runner_factory=runner_factory)
            record = build(facts, code, answers, read=read)
        record = review(screen, record)
        save(survey, record)
        return record
    except KeyboardInterrupt:
        raise
    except Exception as error:  # noqa: BLE001 - a flag, and the export goes on
        screen.mark("flag", STEP_FAILED.format(reason=type(error).__name__), whole=True)
        return None
