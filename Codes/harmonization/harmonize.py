"""The entry command of the harmonization block: one front door.

    python3 Codes/harmonization/harmonize.py <survey folder>
    python3 Codes/harmonization/harmonize.py <survey folder> --status

The bare command starts the autopilot of pilot.py. The pilot shows
the plan, asks for one typed yes, and drives the whole run: each
step runs as a child process whose prompts reach the person. See
pilot.py for the rules. --plain gives the pilot its plain form too.

With --status the command only reads the survey folder and shows the
status screen of the mock (screen 17). The screen uses the words and
the counts of the run:

* What the survey folder holds: the raw datasets, the questionnaires,
  the technical reports and the template do-file.
* The run: the run bar with the task percentage (progress.Tasks), the
  approved count, and the three steps (prepare the data, encode the
  questionnaires, code the sections). A step that waits for an
  earlier step folds into one dim line.
* The next line: the command that goes on, with one sentence that
  says what it does. The status starts no step.

When cards exist, the status screen offers one key. Enter opens the
review of review.py, which is free and offline. Any other input exits
after the status.

``chain_status`` and ``next_step`` stay as data for the free
diagnosis of request_log.py.

The status is read-only. No model call, no network call and no file
write happens in this module. The screen goes through the theme of
theme.py on a terminal, and --plain or GLD_PLAIN gives the plain form.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
ROOT = CODES.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import benchmarks  # noqa: E402
import question_index  # noqa: E402
import revisions  # noqa: E402
import theme  # noqa: E402

# The modules the printed commands name, relative to the repo root.
# Every printed command is built from these paths, and a test parses
# each printed command against its module's own argparse.
PREP_MODULE = Path("Codes/readiness/run_harmonization_prep.py")
ENCODE_MODULE = Path("Codes/harmonization/question_index.py")
SECTION_MODULE = Path("Codes/harmonization/section_agent.py")
VARIABLE_MODULE = Path("Codes/harmonization/variable_agent.py")
FIDELITY_MODULE = Path("Codes/harmonization/fidelity.py")
REVIEW_MODULE = Path("Codes/harmonization/review.py")

# The GLD schema folder the section and variable commands read.
GLD_SCHEMA = Path("Environment Prepping") / "GLD Schema"

# The first schema section the candidates command names. The owner
# changes it to the section he works on.
FIRST_SECTION = "DEM"

# A survey master folder, the same pattern survey_paths keeps.
_MASTER = re.compile(r"[A-Za-z]{3}_\d{4}_[A-Za-z0-9-]+_V\d+_M(?:_V\d+_A_GLD)?")

# The review states the loop treats as still waiting, as review.py
# defines them, repeated here so discovery stays import-light.
_PENDING_STATES = {"pending", "pending_review"}


def missing_folder_text(survey: Path | str) -> tuple[str, str]:
    """The two lines that the run and --status print for a survey
    folder that does not exist (the mock, screen 1)."""
    return (_durable(f"The survey folder {survey} does not exist."),
            "Check the path and the quotes. Nothing ran.")


def _durable(text: str) -> str:
    """The text with any Windows drive alias replaced by the durable
    path. Elsewhere the helper does nothing."""
    path = str(CODES / "readiness")
    if path not in sys.path:
        sys.path.insert(0, path)
    try:
        from short_paths import durable_text  # noqa: PLC0415
    except ImportError:
        return text
    return durable_text(text)


def _command(module: Path, *arguments: Any) -> str:
    # The interpreter that runs this process runs the child too. A
    # bare python3 does not exist on Windows, where a store decoy
    # prints "Python was not found" instead (measured 2026-09-25).
    parts = [sys.executable, str(module)] + [str(a) for a in arguments]
    return " ".join(shlex.quote(part) for part in parts)


def _step(name: str, *, done: bool, detail: str = "",
          command: str | None = None, billable: bool = False,
          optional: bool = False, sub: list[str] | None = None) -> dict:
    return {"name": name, "done": done, "detail": detail,
            "command": command, "billable": billable,
            "optional": optional, "sub": sub or [], "state": ""}


# ---------------------------------------------------------------------------
# discovery (read-only)
# ---------------------------------------------------------------------------


def _roots(survey: Path) -> list[Path]:
    """The survey folder and its master or harmonized folders."""
    held = [survey]
    try:
        held += sorted(p for p in survey.iterdir()
                       if p.is_dir() and _MASTER.fullmatch(p.name))
    except OSError:
        pass
    return held


def _files_under(survey: Path, *tail: str) -> list[Path]:
    """The files under the tail folder of every root, copies once.

    The GLD convention copies the Doc folder into the derived
    folder, so the same document sits under two roots. A file whose
    name and bytes match an earlier find counts once, and the first
    root's copy (the master) wins. Two different files that share a
    name both stay, because a name proves nothing.
    """
    found: list[Path] = []
    seen: dict[str, bytes] = {}
    for root in _roots(survey):
        folder = root.joinpath(*tail)
        if not folder.is_dir():
            continue
        try:
            batch = sorted(p for p in folder.iterdir()
                           if p.is_file() and not p.name.startswith("."))
        except OSError:
            continue
        for path in batch:
            digest = _content_digest(path)
            if path.name in seen and seen[path.name] == digest:
                continue
            seen[path.name] = digest
            found.append(path)
    return found


def _content_digest(path: Path) -> bytes:
    """A digest of the file bytes, or a marker when unreadable."""
    try:
        with open(path, "rb") as handle:
            digest = hashlib.sha256()
            for piece in iter(lambda: handle.read(1 << 20), b""):
                digest.update(piece)
        return digest.digest()
    except OSError:
        return b"unreadable:" + str(path).encode("utf-8", "replace")


def _pdfs_under(survey: Path, *tail: str) -> list[Path]:
    return [p for p in _files_under(survey, *tail)
            if p.suffix.lower() == ".pdf"]


def _questionnaire_documents(survey: Path) -> tuple[list[Path], bool]:
    """The questionnaire documents and whether doc-review filed them.

    The doc-review filed list wins when it names any file. Without it
    the PDFs under Doc/Questionnaires stand in.
    """
    try:
        filed = question_index.questionnaire_candidates(survey)
    except Exception:
        filed = None
    if filed:
        return filed, True
    return _pdfs_under(survey, "Doc", "Questionnaires"), False


def _encode_state(survey: Path,
                  documents: list[Path]) -> list[dict[str, Any]]:
    """One row per questionnaire document: encoded or pending."""
    try:
        indexes = question_index.load_indexes(survey)
    except Exception:
        indexes = {}
    complete = {slug: index for slug, index in indexes.items()
                if not index.get("unread_pages")}
    by_name = {Path(str(index.get("document") or "")).name: slug
               for slug, index in complete.items()}
    rows = []
    for path in documents:
        encoded = (path.name in by_name
                   or question_index.slugify(path.name) in complete)
        rows.append({"name": path.name, "path": path, "encoded": encoded})
    return rows


def _load_cards(cards_dir: Path) -> tuple[list[dict], str | None]:
    if not cards_dir.is_dir():
        return [], None
    try:
        return revisions.load_current(cards_dir), None
    except Exception as exc:
        return [], f"the cards could not be read: {exc}"


def _card_counts(cards: list[dict]) -> dict[str, int]:
    approved = sum(1 for c in cards
                   if (c.get("review") or {}).get("state") == "approved")
    flagged = sum(1 for c in cards
                  if (c.get("checker") or {}).get("verdict") == "flag")
    pending = len(cards) - approved
    return {"total": len(cards), "approved": approved,
            "flagged": flagged, "pending": pending}


def _first_candidate_variable(candidate_files: list[Path]) -> str:
    for path in candidate_files:
        try:
            artifact = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        entries = artifact.get("entries")
        if isinstance(entries, dict) and entries:
            return sorted(entries)[0]
    return "age"


def _benchmark_states(cache: Path, cards_dir: Path,
                      cards: list[dict]) -> dict[str, int]:
    """The D6 per-card counts. A failure never breaks the screen."""
    try:
        return benchmarks.card_states(cache, cards_dir,
                                      ROOT / GLD_SCHEMA, cards)
    except Exception:  # noqa: BLE001 - discovery stays read-only
        return {"declared": 0, "attached": 0}


def discover(survey: Path) -> dict[str, Any]:
    """Every fact the screen shows, from one read-only walk."""
    survey = Path(survey)
    work_harm = question_index.harmonization_folder(survey)
    documents, filed = _questionnaire_documents(survey)
    cards_dir = work_harm / "cards"
    cards, cards_problem = _load_cards(cards_dir)
    cache = work_harm / benchmarks.CACHE_NAME
    if not cache.is_file():
        beside = benchmarks.cache_path(survey)
        if beside.is_file():
            cache = beside
    prep = work_harm.parent / "harmonization-prep"
    try:
        candidate_files = sorted(work_harm.glob("candidates-*.json"))
    except OSError:
        candidate_files = []
    return {
        "survey": survey,
        "raw": _files_under(survey, "Data", "Original"),
        "documents": documents,
        "filed_by_doc_review": filed,
        "technical": _files_under(survey, "Doc", "Technical"),
        "classification": prep / "dataset-classification.json",
        "plan": prep / "assembly-plan.json",
        "manifest": (question_index.index_folder(survey)
                     / question_index.MANIFEST_NAME),
        "encode": _encode_state(survey, documents),
        "benchmarks_path": cache,
        "benchmarks_fetched": cache.is_file(),
        "benchmark_states": _benchmark_states(cache, cards_dir, cards),
        "candidate_files": candidate_files,
        "cards_dir": cards_dir,
        "cards": cards,
        "cards_problem": cards_problem,
        "card_counts": _card_counts(cards),
        "template_do": work_harm / f"{survey.name}_ALL.do",
    }


# ---------------------------------------------------------------------------
# the chain status
# ---------------------------------------------------------------------------


def chain_status(found: dict[str, Any],
                 survey_argument: str | None = None) -> list[dict]:
    """One entry per chain step, in order, with its command.

    Each entry carries name, state (done, pending, blocked on <step>,
    or the optional wording), the command that runs the step, and
    whether that command is billable. Only the first pending required
    step's command is printed; the rest stay data.
    """
    survey_arg = str(survey_argument or found["survey"])
    prep_command = _command(PREP_MODULE, survey_arg)
    schema = str(GLD_SCHEMA)

    steps = []
    steps.append(_step("prep-2 classification",
                       done=found["classification"].is_file(),
                       command=prep_command))
    steps.append(_step("prep-2 assembly", done=found["plan"].is_file(),
                       command=prep_command))

    rows = found["encode"]
    unencoded = [row for row in rows if not row["encoded"]]
    sub = [f"{row['name']}: "
           + ("encoded" if row["encoded"] else "pending")
           for row in rows]
    if not rows:
        encode_done = False
        encode_detail = ("no questionnaire PDF was found under "
                         "Doc/Questionnaires")
        encode_command = None
    else:
        encode_done = not unencoded
        encode_detail = (f"{len(rows) - len(unencoded)} of {len(rows)} "
                         "encoded")
        first = unencoded[0]["path"] if unencoded else rows[0]["path"]
        encode_command = _command(ENCODE_MODULE, survey_arg,
                                  "--document", first)
    steps.append(_step("encode questionnaires", done=encode_done,
                       detail=encode_detail, command=encode_command,
                       billable=True, sub=sub))

    steps.append(_step(
        "fetch benchmarks", done=found["benchmarks_fetched"],
        detail=("fetched" if found["benchmarks_fetched"]
                else "not fetched; optional, not a blocker"),
        optional=True))

    steps.append(_step(
        "section candidates", done=bool(found["candidate_files"]),
        command=_command(SECTION_MODULE, survey_arg, "candidates",
                         "--section", FIRST_SECTION,
                         "--gld-schema", schema),
        billable=True))

    counts = found["card_counts"]
    steps.append(_step(
        "variable coding (cards)", done=counts["total"] > 0,
        detail=(f"{counts['total']} cards ({counts['approved']} "
                f"approved, {counts['flagged']} flagged, "
                f"{counts['pending']} pending)"
                if counts["total"] else ""),
        command=_command(VARIABLE_MODULE, survey_arg,
                         _first_candidate_variable(
                             found["candidate_files"]),
                         "--gld-schema", schema,
                         "--candidates",
                         (found["candidate_files"][0]
                          if found["candidate_files"]
                          else found["cards_dir"].parent
                          / f"candidates-{FIRST_SECTION.lower()}.json")),
        billable=True))

    cards = found["cards"]
    # The engine writes "stata_agrees": null into each new card, and
    # only the Stata check writes true or false. So null and a missing
    # key both mean that Stata did not check the card yet (the same
    # rule as progress.Tasks).
    unstamped = [c for c in cards
                 if (c.get("numbers") or {}).get("stata_agrees") is None]
    fidelity_section = str(unstamped[0].get("section")) if unstamped \
        else (str(cards[0].get("section")) if cards else FIRST_SECTION)
    steps.append(_step(
        "Stata fidelity", done=bool(cards) and not unstamped,
        detail=(f"{len(cards) - len(unstamped)} of {len(cards)} cards "
                "stamped" if cards else ""),
        command=_command(FIDELITY_MODULE, survey_arg,
                         "--section", fidelity_section)))

    steps.append(_step(
        "review", done=bool(cards) and counts["pending"] == 0,
        detail=(f"{counts['approved']} of {counts['total']} approved"
                if cards else ""),
        command=_command(REVIEW_MODULE, survey_arg)))

    first_pending = None
    for step in steps:
        if step["done"]:
            step["state"] = "done"
        elif step["optional"]:
            step["state"] = step["detail"] or "optional"
        elif first_pending is None:
            first_pending = step
            step["state"] = "pending"
        else:
            step["state"] = f"blocked on {first_pending['name']}"
    return steps


def next_step(steps: list[dict]) -> dict | None:
    """The first pending required step, or None when the chain is
    complete."""
    for step in steps:
        if step["state"] == "pending":
            return step
    return None


# ---------------------------------------------------------------------------
# the status screen (the mock, screen 17)
# ---------------------------------------------------------------------------

# The one key of the status screen. Enter opens the review of every
# section, free and offline.
OFFER = "Press Enter to review the cards. Any other key exits."

# The width of the screen, and the columns of the survey folder block:
# the label, the count, then the names from column 26.
_COLUMNS = 100
_VALUE_COLUMN = 26


def template_count(path: Path) -> int | None:
    """The number of cards in the template do-file, from its header
    line "* cards: N", or None when the header does not say."""
    try:
        with Path(path).open(encoding="utf-8") as handle:
            for _ in range(8):
                line = handle.readline()
                if line.startswith("* cards: "):
                    return int(line.split()[2])
    except (OSError, ValueError, IndexError):
        return None
    return None


def _benchmark_line(found: dict[str, Any]) -> str:
    """The benchmark state of the cards as one line: the fetch state,
    plus the count of the declared cards that carry their rates.

    The status screen no longer prints this line: its row gives the
    rates for each source (the mock, screen 17). The line stays for
    its callers (test_benchmark_pipeline.py holds its words)."""
    if not found["benchmarks_fetched"]:
        return "not fetched (optional)"
    states = found.get("benchmark_states") or {}
    declared = int(states.get("declared") or 0)
    if not declared:
        return "fetched"
    attached = int(states.get("attached") or 0)
    line = f"fetched, on {attached} of {declared} declared cards"
    pending = declared - attached
    if pending:
        line += f" ({pending} pending sweep)"
    return line


def _benchmark_counts(path: Path) -> tuple[tuple[int, int],
                                           tuple[int, int]] | None:
    """(WDI found, WDI asked) and (ILOSTAT found, ILOSTAT asked) from
    the saved benchmark rates, or None when the file cannot be read."""
    try:
        cache = benchmarks.read_cache(path) or {}
    except (OSError, ValueError):
        return None
    sources = cache.get("sources") if isinstance(cache, dict) else None
    if not isinstance(sources, dict):
        return None
    held = []
    for name in ("wdi", "ilostat"):
        values = (sources.get(name) or {}).get("values") \
            if isinstance(sources.get(name), dict) else None
        values = values if isinstance(values, dict) else {}
        held.append((sum(1 for value in values.values()
                         if value is not None), len(values)))
    return held[0], held[1]


def _failed_variables(work: Path) -> set[str]:
    """The variables whose last coding session failed (the failure
    records of the run). Empty when the records cannot be read."""
    try:
        import request_log  # noqa: PLC0415

        return {str(row.get("variable"))
                for row in request_log.failed_variable_cards(work)}
    except Exception:  # noqa: BLE001 - a missing record names nothing
        return set()


def _list_names(names: list[str], limit: int = 5) -> str:
    if len(names) > limit:
        return ", ".join(names[:limit]) + f" and {len(names) - limit} more"
    return ", ".join(names)


class _Status:
    """The writer of the status screen: styled on a terminal, plain
    otherwise. The plain form prints the same words with no color, no
    box and no glyph."""

    def __init__(self, styled: bool, glyph_set: str) -> None:
        self.styled = styled
        self.marks = theme.GLYPH_SETS[glyph_set]
        self.lines: list[str] = []

    def c(self, color: str, text: str) -> str:
        return theme.paint(color, text) if self.styled else str(text)

    @property
    def sep(self) -> str:
        return (" " + self.c("dim", "·") + " ") if self.styled else ", "

    def glyph(self, kind: str) -> str:
        return self.marks[kind] + " " if self.styled else ""

    def add(self, text: str = "") -> None:
        self.lines.extend(str(text).split("\n"))

    def rule(self, title: str) -> None:
        self.add("")
        self.add(theme.rule(title) if self.styled
                 else theme.plain_rule(title))

    def folder_row(self, label: str, count: str, names: list[str],
                   tail: str = "") -> None:
        """One row of the survey folder block. The names wrap between
        two names, never inside one, and a wrapped row starts at the
        value column."""
        head = f"  {label:<20}{count:<4}"
        rows: list[str] = []
        current = ""
        for position, name in enumerate(names):
            piece = name + ("," if position < len(names) - 1 else "")
            trial = f"{current} {piece}" if current else piece
            if current and _VALUE_COLUMN + len(trial) > _COLUMNS:
                rows.append(current)
                current = piece
            else:
                current = trial
        if current or not rows:
            rows.append(current)
        if tail:
            rows[-1] = (rows[-1] + " " + tail) if rows[-1] else tail
        self.add(head + rows[0])
        for row in rows[1:]:
            self.add(" " * _VALUE_COLUMN + row)

    def step(self, number: int, label: str, value: str) -> None:
        self.add(f"  {self.c('c', str(number))}  {label:<28}{value}"
                 .rstrip())

    def sub(self, label: str, value: str) -> None:
        self.add(f"       {label:<28}{value}")


def status_screen(found: dict[str, Any], tasks: Any, survey_argument: str,
                  *, styled: bool, glyph_set: str) -> str:
    """The whole status screen (the mock, screen 17): the survey
    folder block, the run bar with the approved count, the three
    steps and the next line. It reads files only."""
    import progress  # noqa: PLC0415

    out = _Status(styled, glyph_set)
    survey = Path(found["survey"])
    title = f"GLD HARMONIZATION · {survey.name} · status"
    out.add(theme.box(title) if styled else theme.plain_box(title))

    # -- what the survey folder holds ------------------------------------
    out.rule("what the survey folder holds")
    raw = [path.name for path in found["raw"]]
    out.folder_row("raw datasets", str(len(raw)), raw or [
        "none found under " + str(Path("Data", "Original"))])
    documents = [path.name for path in found["documents"]]
    filed = out.c("dim", "(filed by doc-review)") \
        if found["filed_by_doc_review"] and documents else ""
    out.folder_row("questionnaires", str(len(documents)), documents or [
        "none found under " + str(Path("Doc", "Questionnaires"))], filed)
    technical = [path.name for path in found["technical"]]
    out.folder_row("technical reports", str(len(technical)),
                   technical or ["none found"])
    template = Path(found["template_do"])
    if template.is_file():
        held = template_count(template)
        _, of = tasks.approved()
        tail = (out.c("dim", f"({held} of {progress.count(of, 'variable')})")
                if held is not None else "")
        base = tasks.work.parent.parent
        try:
            shown = str(template.relative_to(base))
        except ValueError:
            shown = str(template)
        out.folder_row("template", "", [shown], tail)

    # -- the run ---------------------------------------------------------
    out.rule("the run")
    out.add("  " + progress.run_line(tasks, plain=not styled))
    approved, of = tasks.approved()
    share = (100 * approved) // of if of else 0
    out.add(f"  approved {approved:,} of {of:,} variables ({share}%)")
    if tasks.cards_problem:
        out.add("  " + out.c("r", out.glyph("fail") + "The run cannot read "
                                  "the saved cards in "
                                  + str(Path("Work", "harmonization",
                                             "cards")) + "."))
        out.add("    " + out.c("dim", tasks.cards_problem))
    out.add("")

    sections = tasks.sections()
    docs = tasks.questionnaires()
    encoded = [q for q in docs if q.encoded]
    bill = out.c("y", "(billable)")
    free = out.c("dim", "(free)")
    out.step(1, "prepare the data",
             out.c("g", out.glyph("done") + "done") if tasks.prep_done
             else "to do")
    if not docs:
        value = out.c("y", out.glyph("flag") + "none found")
    elif len(encoded) == len(docs):
        value = out.c("g", out.glyph("done")
                      + f"{len(encoded)} of {len(docs)}")
        if all(q.questions is not None for q in encoded):
            questions = sum(q.questions or 0 for q in encoded)
            value += (" " + out.c("dim", "· " + progress.count(
                questions, "question")) if styled
                else ", " + progress.count(questions, "question"))
    else:
        value = f"{len(encoded)} of {len(docs)} {bill}"
    out.step(2, "encode the questionnaires", value)

    variables = sum(len(sp.targets) for sp in sections)
    coded = sum(len(sp.coded) for sp in sections)
    started = any(sp.has_sources or sp.coded or sp.stale_source
                  for sp in sections)
    failed_names = _failed_variables(tasks.work)
    uncoded = [name for sp in sections for name in sp.uncoded]
    failed = [name for name in uncoded if name in failed_names]
    rest = [name for name in uncoded if name not in failed_names]
    if not started:
        out.step(3, "code the sections",
                 f"0 of {variables:,} variables coded {bill}")
    else:
        out.step(3, "code the sections", "")
        cache = found["benchmarks_path"]
        if found["benchmarks_fetched"]:
            counts = _benchmark_counts(cache)
            if counts is None:
                value = out.c("g", out.glyph("done") + "saved")
            else:
                (wdi, wdi_of), (ilo, ilo_of) = counts
                value = out.c("g", out.glyph("done")
                              + f"WDI {wdi} of {wdi_of}"
                              + (" · " if styled else ", ")
                              + f"ILOSTAT {ilo} of {ilo_of}")
        else:
            value = "not fetched yet " + free
        out.sub("benchmark rates", value)
        found_sources = sum(1 for sp in sections if sp.has_sources)
        if found_sources == len(sections):
            value = out.c("g", out.glyph("done") + f"{found_sources} of "
                          + progress.count(len(sections), "section"))
        else:
            value = (f"{found_sources} of "
                     f"{progress.count(len(sections), 'section')} {bill}")
        out.sub("source search", value)
        if not uncoded:
            value = out.c("g", out.glyph("done")
                          + f"{coded:,} of {variables:,} coded")
        else:
            value = f"{coded:,} of {variables:,} coded"
            if failed:
                value += out.sep + out.c("r", out.glyph("fail") + "no card: "
                                         + _list_names(failed))
            if rest:
                value += " " + bill
        out.sub("code the variables", value)
        differs = [name for sp in sections for name in sp.differs]
        unstamped = sum(len(sp.unstamped) for sp in sections)
        agrees = sum(len(sp.agrees) for sp in sections)
        if not coded:
            value = out.c("dim", "no card yet")
        elif differs:
            value = out.c("r", out.glyph("fail") + f"Stata differs on "
                          f"{len(differs)} of {coded} cards: "
                          + _list_names(differs))
        elif unstamped:
            value = (f"{unstamped} of {progress.count(coded, 'card')} "
                     + ("has" if unstamped == 1 else "have")
                     + f" no Stata result yet {free}")
        else:
            value = out.c("g", out.glyph("done")
                          + f"Stata agrees on {agrees} of {coded} cards")
        out.sub("Stata check", value)
        skipped = [name for sp in sections for name in sp.skipped]
        waiting = sum(len(sp.waiting) for sp in sections)
        if not coded:
            value = out.c("dim", "no card yet")
        else:
            value = f"{approved:,} of {of:,} approved"
            if skipped:
                value += out.sep + out.c("y", out.glyph("flag")
                                         + f"{len(skipped)} skipped: "
                                         + _list_names(skipped))
            if waiting:
                value += out.sep + progress.count(waiting, "card") + (
                    " waits" if waiting == 1 else " wait")
        out.sub("your review", value)
        over = [name for sp in sections for name in sp.approved
                if any(isinstance(flag, dict) and flag.get("kind")
                       == "benchmark"
                       for flag in (tasks.cards[name].get("checker") or {})
                       .get("flags") or [])]
        if over:
            out.add(" " * 35 + out.c("y", out.glyph("flag").strip())
                    + (" " if styled else "")
                    + f"{len(over)} approved over a benchmark flag")
    if not tasks.prep_done:
        out.add("  " + out.c("dim", "Steps 2 and 3 wait for step 1."))
    elif docs and len(encoded) < len(docs):
        out.add("  " + out.c("dim", "Step 3 waits for step 2."))

    # -- next ------------------------------------------------------------
    out.add("")
    command = out.c("b", progress.front_door(survey_argument))
    unstamped = sum(len(sp.unstamped) for sp in sections)
    differs = any(sp.differs for sp in sections)
    if not tasks.work_left() and approved == of and of and not differs:
        out.add("  " + out.c("g", out.glyph("done")
                             + "The survey is complete.")
                + f" All {of:,} variables have an approved card, and Stata "
                  "agrees on each card.")
    else:
        other_billable = (not tasks.prep_done
                          or any(not q.encoded for q in docs)
                          or any(not sp.has_sources for sp in sections)
                          or bool(rest))
        if other_billable or not tasks.work_left():
            sentence = "It shows the plan and asks one yes."
        else:
            parts: list[str] = []
            if failed:
                parts.append(f"codes {_list_names(failed)} (billable)")
            if unstamped:
                parts.append("runs the Stata check (free)")
            skipped = [name for sp in sections for name in sp.skipped]
            waiting = sum(len(sp.waiting) for sp in sections)
            if waiting:
                parts.append("opens the review of the cards that wait")
            elif len(skipped) == 1:
                parts.append("opens the skipped card")
            elif skipped:
                parts.append("opens the skipped cards")
            sentence = ("It " + " and ".join(parts) + "." if parts
                        else "It shows the plan and asks one yes.")
        out.add(f"  next: {command}  " + out.c("dim", sentence))
    return _durable("\n".join(out.lines))


# ---------------------------------------------------------------------------
# the command
# ---------------------------------------------------------------------------


def _module_by_path(name: str, filename: str):
    import importlib.util  # noqa: PLC0415

    module = sys.modules.get(name)
    if module is None:
        spec = importlib.util.spec_from_file_location(
            name, HERE / filename)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return module


def _review_module():
    return _module_by_path("harmonization_review", "review.py")


def _pilot_module():
    return _module_by_path("harmonization_pilot", "pilot.py")


def run(survey_dir: Path | str, *, plain: bool = False,
        stream: Any = None, ask: Callable | None = None,
        loop_factory: Callable | None = None,
        gld_schema: Path | str | None = None) -> int:
    """The status command: show the status screen, then offer the
    review of the cards.

    ``ask`` reads one line (the tests inject a scripted keyboard) and
    ``loop_factory`` builds the review loop (the tests inject one).
    ``gld_schema`` is the GLD Schema folder that names the variables
    (the default is GLD_SCHEMA_DIR, or the repository's own). The
    return value is the exit code.
    """
    import progress  # noqa: PLC0415

    stream = stream if stream is not None else sys.stdout
    survey = Path(survey_dir)
    themed_on = (not plain and theme.stream_wants(stream)
                 and theme.enable_vt())
    glyph_set = theme.glyph_set(stream) if themed_on else "plain"
    if not survey.is_dir():
        first, second = missing_folder_text(survey)
        if themed_on:
            mark = theme.glyphs(glyph_set)["fail"]
            print("  " + theme.paint("r", f"{mark} {first}"), file=stream)
            print("    " + second, file=stream)
        else:
            print(f"{'FAIL':<6}{first}", file=stream)
            print("  " + second, file=stream)
        return 1
    found = discover(survey)
    # The status reads the disk as it is: no questionnaire is skipped
    # and no saved result is marked stale, because no run is going on.
    tasks = progress.Tasks(survey, gld_schema, skipped=(),
                           stale={"sources": {}, "cards": {}})
    print(status_screen(found, tasks, str(survey_dir), styled=themed_on,
                        glyph_set=glyph_set), file=stream)
    if not found["cards"]:
        return 0
    print("", file=stream)
    print("  " + (theme.paint("b", OFFER) if themed_on else OFFER),
          file=stream)
    prompt = ("harmonization " + theme.glyphs(glyph_set)["live"] + " "
              if themed_on else "harmonization > ")
    try:
        answer = str((ask or input)(theme.paint("b", prompt) if themed_on
                                    else prompt) or "")
    except EOFError:
        return 0
    if answer.strip():
        return 0
    if loop_factory is not None:
        loop_factory().run()
        return 0
    review = _review_module()
    review.ReviewLoop(survey, cards_dir=found["cards_dir"],
                      ask=ask, stream=stream, plain=plain).run()
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder the run works on")
    parser.add_argument("--status", action="store_true",
                        help="show the status of the survey and exit; "
                             "nothing runs")
    parser.add_argument("--plain", action="store_true",
                        help="show the plain screen: no color, no box "
                             "glyphs and no live lines")
    parser.add_argument("--gld-schema", type=Path,
                        default=ROOT / GLD_SCHEMA,
                        help="the GLD Schema folder with the VAR "
                             "pages (default: the repository's own)")
    parser.add_argument("--headless", action="store_true",
                        help="a requested run with no keyboard: the "
                             "plan prints, no question is asked, and "
                             "the per-section review is skipped")
    parser.add_argument("--consent-recorded", action="store_true",
                        help="the request file recorded the billable "
                             "consent (--allow-billable "
                             "harmonization); without it a headless "
                             "run stops before the first billable "
                             "step")
    args = parser.parse_args(argv)
    if args.status:
        sys.exit(run(args.survey_dir, plain=args.plain,
                     gld_schema=args.gld_schema))
    sys.exit(_pilot_module().run(args.survey_dir,
                                 gld_schema=args.gld_schema,
                                 headless=args.headless,
                                 consent_recorded=args.consent_recorded,
                                 plain=args.plain))


if __name__ == "__main__":
    main()
