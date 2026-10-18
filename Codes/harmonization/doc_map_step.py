"""The document map before the first find of a harmonization run.

Added (2026-10-17, doc map before the find). Owner, 2026-10-17: "ok so
before the fill agent starts, it should check if there is a doc map and if
not it runs". Before this step, only a readiness run made the map
(readiness_blocks.ask_map), and only when its doc review ran in the same
run. A survey that skipped that step went to the find and the fill with no
map, and the agents read whole pages.

The plan page (plan_page.PlanPage.doc_map_lines, with ``page_lines``):

* when a document has no valid map and a paid map will run, one line under
  the documents block names the files and the most calls of the estimate,
  for example (invented) "Doc map: codebook.pdf has no map yet. The run
  makes it first, 3 calls at most (billable).". The yes of the page covers
  this paid map, so the run asks no other question;
* when an Excel, CSV or text codebook gets its free map, one line says so:
  "Doc map: the run makes the map of codebook.xlsx first. It is free.";
* the page reads the plan with docmap_mapper.prepare(save=False), so it
  writes no file. The plan-only page shows the same lines and runs nothing.

The run (``before_finds``), after the start check of run_start and before
the first agent, once per command (also for --section and --tier):

1. docmap_mapper.prepare(survey) saves the free outlines and the free
   variable blocks at once, and copies a valid map of the same file from
   another survey. A map that exists and is valid is not made again.
2. The paid map runs for the call groups of the plan with the adapter, the
   limits, the stuck stop and the receipts of readiness
   (docmap_mapper.run_map). It runs only for the files that the plan page
   named, and the consent goes in the start log with the words "billable
   model calls: document map".
3. With no model connection, one line says that the paid map is skipped.
   The free maps are still made.
4. A failure never stops the run. One flag line names the file and the
   reason, and the agents read whole pages. A Doc file that cannot be read
   is named, with the OneDrive line when the file attributes say so
   (document_access.online_only).

The finds and the fills of the same run read the new maps:
document_access.document_set keys its cache on the map folder.

The harmonization command (harmonize.main) gives the live ``Step``. A direct
call of harmonize.run or continue_with_run with no step (the scripted tests
of the run) has no map step, so no test reaches the gateway. A test gives a
Step with a scripted adapter.
"""
from __future__ import annotations

import sys
import textwrap
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "readiness", CODES / "docmap"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

RULE = "document map"
CONSENT_QUESTION = "billable model calls: document map"
PAID_LINE = ("Doc map: {names} {has} no map yet. The run makes {it} first, "
             "{calls} at most (billable).")
FREE_LINE = "Doc map: the run makes the {maps} of {names} first. {it} free."
RUN_LINE = "Doc map: the run maps {names} now, {calls} at most (billable)."
NO_BACKEND_LINE = ("Doc map: there is no model connection, so the run makes "
                   "no paid map of {names}. The agents read whole pages.")
NOT_NAMED_LINE = ("Doc map: the plan page did not name {names}, so the run "
                  "makes no paid map now. The agents read whole pages.")
FAILED_LINE = "Doc map: {name} has no map: {reason}. The agents read whole pages."
STEP_FAILED = ("Doc map: the map step failed ({reason}). The agents read "
               "whole pages.")
UNREAD_LINE = "Doc map: Doc/{folder}/{name} could not be read, so it has no map."
STOPPED_LINE = "Doc map: the step stopped: {reason}."
# The page texts of each PDF that a plan read in this process, by sha256, so
# the plan page that shows again and the run after the yes read a PDF once.
_PAGES: dict[str, Any] = {}
# The plain words of a reason of docmap_mapper.run_map.
REASONS = {"map failed: read by pages": "the model answer could not be used"}


def _mapper() -> Any:
    import docmap_mapper  # noqa: PLC0415

    return docmap_mapper


def live_backend() -> str | None:
    """"wb_gateway" when a model call can be made (the team name is set,
    gateway_sign_in.model_route), else None. It is the rule of readiness
    (run_readiness.detect_model_backend)."""
    try:
        import gateway_sign_in  # noqa: PLC0415
    except ImportError:
        return None
    return "wb_gateway" if gateway_sign_in.model_route() else None


def live_adapter(limit: int) -> Any:
    """The live adapter of the map, with a budget of ``limit`` sends."""
    return _mapper().build_adapter(limit)


class Step:
    """The doc map step of one harmonization command. ``backend`` gives
    the model route or None, and ``adapter(limit)`` gives the adapter of
    the paid map. ``named`` holds the sha256 of each file whose paid map
    the plan page named, or None before the page showed."""

    def __init__(self, *, backend: Callable[[], str | None] = live_backend,
                 adapter: Callable[[int], Any] = live_adapter) -> None:
        self.backend = backend
        self.adapter = adapter
        self.named: frozenset[str] | None = None

    def has_backend(self) -> bool:
        try:
            return bool(self.backend())
        except Exception:  # noqa: BLE001 - no route means no paid map
            return False


def _and(names: list[str]) -> str:
    names = list(dict.fromkeys(names))
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _count(number: int, word: str) -> str:
    return f"{number:,} {word}" + ("" if number == 1 else "s")


def paid_line(plan: Any) -> str:
    names = [document.file for document in plan.to_map]
    one = len(set(names)) == 1
    return PAID_LINE.format(names=_and(names), has="has" if one else "have",
                            it="it" if one else "them",
                            calls=_count(plan.max_calls, "call"))


def free_names(plan: Any) -> list[str]:
    """The Excel, CSV or text codebooks whose free map the plan writes and
    that get variable blocks."""
    return [document.file for document in plan.documents
            if getattr(document, "codebook", False) and document.kind != "pdf"
            and document.file in plan.outlined and document.file in plan.coded]


def free_line(names: list[str]) -> str:
    one = len(set(names)) == 1
    return FREE_LINE.format(maps="map" if one else "maps", names=_and(names),
                            it="It is" if one else "They are")


def plan_of(survey: Path | str, *, save: bool) -> Any:
    """docmap_mapper.prepare, with the page texts that this process read
    before. ``save`` False writes no file."""
    mapper = _mapper()
    documents = mapper.documents_to_map(survey, save=save)
    for document in documents:
        if document.kind == "pdf" and document.pages is None:
            document.pages = _PAGES.get(document.sha256)
    plan = mapper.prepare(survey, documents=documents, save=save)
    for document in documents:
        if document.pages is not None:
            _PAGES[document.sha256] = document.pages
    return plan


def preview(survey: Path | str) -> Any:
    """The plan of the map with no file written, or None on an error."""
    try:
        return plan_of(survey, save=False)
    except Exception:  # noqa: BLE001 - the run names the error
        return None


def page_lines(survey: Path | str, step: Step | None) -> list[tuple[str, bool]]:
    """The lines of the plan page, each with True for the paid line. The
    page names the paid files in ``step.named``; the run maps only them."""
    if step is None:
        return []
    step.named = frozenset()
    plan = preview(survey)
    if plan is None:
        return []
    lines: list[tuple[str, bool]] = []
    if plan.groups and step.has_backend():
        lines.append((paid_line(plan), True))
        step.named = frozenset(document.sha256 for document in plan.to_map)
    free = free_names(plan)
    if free:
        lines.append((free_line(free), False))
    return lines


def unread_files(survey: Path) -> list[tuple[str, Path]]:
    """(folder, path) of each Doc file of the map that does not open: the
    files of Doc/Questionnaires, and of Doc/Technical when the survey has
    no questionnaire file. The map list skips such a file with no word."""
    import document_access  # noqa: PLC0415
    import progress  # noqa: PLC0415

    mapper = _mapper()
    kinds = frozenset({".pdf"}) | mapper.ROW_EXTENSIONS
    folders = [mapper.QUESTIONNAIRES]
    if not mapper.has_questionnaire(survey, save=False):
        folders.append(mapper.TECHNICAL)
    found = []
    for folder in folders:
        try:
            paths = progress.doc_folder_files(survey, folder, kinds, save=False)
        except OSError:
            continue
        for path in paths:
            if not document_access._opens(path):
                found.append((folder, path))
    return found


def _show(screen: Any, lines: list[str]) -> None:
    """The lines of docmap_view: a ✓ line is a done mark, a ⚑ line a flag."""
    for line in lines:
        if line.startswith("✓ "):
            screen.mark("done", line[2:])
        elif line.startswith("⚑ "):
            screen.mark("flag", line[2:], whole=True)
        else:
            screen.line(line)


def record_consent(survey: Path, plan: Any) -> None:
    """One consent entry in the start log: the yes of the plan page covers
    the paid map. A record that cannot be written never stops the run."""
    try:
        import card_log  # noqa: PLC0415
        import runlog  # noqa: PLC0415

        log = runlog.RunLog(card_log.harmonization_root(survey), "start",
                            survey.resolve().name)
        log.record("consent", actor="person", outcome="done", answer="yes",
                   question=CONSENT_QUESTION, given="the yes of the plan page",
                   files=[document.file for document in plan.to_map],
                   max_calls=plan.max_calls)
    except Exception:  # noqa: BLE001 - a log never stops a run
        pass


def before_finds(survey: Path | str, screen: Any, step: Step | None) -> None:
    """The doc map step of the run, before the first find or fill. Nothing
    happens with no step. It never raises, except for a Ctrl-C."""
    if step is None:
        return
    survey = Path(survey)
    shown: list[bool] = []

    def head() -> None:
        if not shown:
            shown.append(True)
            screen.rule(RULE)

    try:
        _before_finds(survey, screen, step, head)
    except KeyboardInterrupt:
        raise
    except Exception as error:  # noqa: BLE001 - the map never stops the run
        head()
        screen.mark("flag", STEP_FAILED.format(reason=type(error).__name__),
                    whole=True)


def _before_finds(survey: Path, screen: Any, step: Step,
                  head: Callable[[], None]) -> None:
    import document_access  # noqa: PLC0415
    import docmap_store as store  # noqa: PLC0415
    import docmap_view  # noqa: PLC0415

    for folder, path in unread_files(survey):
        head()
        screen.mark("flag", UNREAD_LINE.format(folder=folder, name=path.name),
                    whole=True)
        if document_access.online_only(path):
            screen.dim(document_access.ONLINE_ONLY_LINE, 4)
    try:
        plan = plan_of(survey, save=True)
    except Exception as error:  # noqa: BLE001 - the map never stops the run
        head()
        screen.mark("flag", STEP_FAILED.format(reason=type(error).__name__),
                    whole=True)
        return
    for name in free_names(plan):
        document = next(item for item in plan.documents if item.file == name)
        head()
        _show(screen, docmap_view.map_lines(
            store.load(plan.folder, document.sha256) or {}))
    if not plan.groups:
        return
    head()
    names = _and([document.file for document in plan.to_map])
    if not step.has_backend():
        screen.mark("flag", NO_BACKEND_LINE.format(names=names), whole=True)
        return
    if step.named is None or any(document.sha256 not in step.named
                                 for document in plan.to_map):
        screen.mark("flag", NOT_NAMED_LINE.format(names=names), whole=True)
        return
    record_consent(survey, plan)
    said = RUN_LINE.format(names=names, calls=_count(plan.max_calls, "call"))
    for text in textwrap.wrap(said, 95) or [said]:
        screen.line(text)
    _paid(survey, screen, step, plan)


def _paid(survey: Path, screen: Any, step: Step, plan: Any) -> None:
    """The paid map of the plan: the progress lines, the live line, then one
    line for each file. A failed call gives one flag line for each file."""
    import docmap_store as store  # noqa: PLC0415
    import docmap_view  # noqa: PLC0415
    import run_common  # noqa: PLC0415

    mapper = _mapper()
    live = run_common._LiveLine(screen, label="doc map")

    def hear(event: str, *, number: int, total: int, files: list[str],
             said: str) -> None:
        if event == "start":
            text = f"call {number} of {total}: {', '.join(files)}"
            # The plain form with a clock prints the live line itself.
            if not live.log:
                screen.dim(text)
            live.step("map", text)

    try:
        adapter = step.adapter(plan.max_calls * (1 + mapper.SERVER_RETRIES))
        result = mapper.run_map(plan, adapter, survey_id=survey.name,
                                on_group=hear)
    except Exception as error:  # noqa: BLE001 - the map never stops the run
        reason = f"the map step failed ({type(error).__name__})"
        live.close()
        for document in plan.to_map:
            screen.mark("flag", FAILED_LINE.format(name=document.file,
                                                   reason=reason), whole=True)
        return
    finally:
        # A Ctrl-C also ends the live line and its timer.
        live.close()
    failed = {name: REASONS.get(reason, reason) for name, reason in result.stopped}
    for document in plan.to_map:
        if document.file in failed and document.file not in result.partial:
            screen.mark("flag", FAILED_LINE.format(
                name=document.file, reason=failed[document.file]), whole=True)
            continue
        held = store.load(plan.folder, document.sha256)
        if held:
            _show(screen, [line for line in docmap_view.map_lines(held)
                           if not line.startswith("⚑ ")])
    if result.refuted:
        screen.dim(f"{result.refuted:,} claim(s) failed the code check; the "
                   "agents treat them as unknown.")
    if result.stop_reason:
        screen.mark("flag", STOPPED_LINE.format(reason=result.stop_reason),
                    whole=True)


__all__ = ["CONSENT_QUESTION", "FREE_LINE", "PAID_LINE", "Step",
           "before_finds", "free_line", "free_names", "live_adapter",
           "live_backend", "page_lines", "paid_line", "preview",
           "record_consent", "unread_files"]
