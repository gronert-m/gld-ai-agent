"""Finish a reviewed survey: draft, logged Stata checks, repairs, publish."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import textwrap

import approved_values
import export_do
import export_verify

# Added (2026-10-27, check audit): the screen lines of the flags of the
# export. A flag does not stop the export. The do-file goes to Programs when
# it passes Stata and has the standard GLD file name.
# Owner, 2026-10-26: "checks flag, never block".
NAME_STAYS = ("The do-file stays in Work, because only a do-file with the "
              "standard GLD file name goes to Programs.")
LOG_GAP_NOTE = ("The do-file goes to Programs when it passes Stata. "
                "repair-summary.json in the run folder records the gap.")
# The width of a screen line (plan_page.LINE_LIMIT).
LINE_LIMIT = 99
# Added (2026-10-28, readable export): the flag line of the blocks that went
# back to their saved block because Stata did not pass their plain form, and
# the folders of the drafts of that check. The check is free. A plain block
# never starts a paid repair or a model call.
# CHANGED (2026-10-28, readable export, check round 2): the words are true
# also when every plain block goes back after the second check.
# CHANGED (2026-11-14, plain do-file): the second try writes the block in
# the plain helper form. Before, it used the saved block.
SAVED_FLAG = ("Stata did not pass the draft with the plain blocks, so the do-file "
              "writes {blocks} of {names} in the plain helper form.")
SAVED_FOLDER = "saved-blocks-{number}"
# The most free Stata checks of the drafts with saved blocks, after the
# first check.
MAX_SAVED_CHECKS = 2
# Added (2026-10-29, evaluation): the line of an export with no repair. The
# evaluation run (eval_run.py) makes the do-file of the proposal and starts
# no paid repair. Owner, 2026-10-28: "I just want it a proposal".
NO_REPAIR_LINE = ("The evaluation starts no repair, so the do-file stays as "
                  "the agents wrote it.")
# Added (2026-11-14, repair question): a failed Stata check asks one
# question before the billable repair. Only a typed yes starts it.
REPAIR_INTRO = "Stata found a problem that the agent can try to repair."
REPAIR_TABLE = "These variables differ from the approved replay (replay value -> final value):"
REPAIR_LIMITS = "The repair is billable: at most {requests} requests and {drafts} drafts."
REPAIR_TOKENS = "Request 1 has about {first:,} tokens. A later request can have about {later:,}."
REPAIR_NO_TOKENS = "Code could not count the tokens of the requests."
REPAIR_ASK = "Type yes to start the repair, or press Enter to keep the draft in Work: "
NO_REPAIR_STARTED = "No repair started. The draft and the logs stay in Work."
REPAIRED_FLAG = ("The repair agent changed the do-file, and Stata passed it. The do-file "
                 "now differs from the code of the cards. The report shows the repair.")


def _names(names) -> str:
    """"a", "a and b" or "a, b and c"."""
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _saved_blocks(result, report, verify, event):
    """Build the draft again with the saved blocks when the first Stata check
    of a draft with plain blocks fails, and check it again, for free.
    CHANGED (2026-11-14, plain do-file): a block that goes back gets the
    plain helper form (export_do.FORM_HELPER), with no tempvar. Before, it
    got its saved block.

    Added (2026-10-28, readable export). Owner, 2026-10-28: "we would convert
    those codes into like a readable format". The first try keeps the saved
    block of the variable that the report names, when it is a plain block
    and the draft has other plain blocks. Then every plain block goes back to
    its saved block. There are at most MAX_SAVED_CHECKS more checks. It
    returns (the result, its report, the variables that went back). With
    no failed check or no plain block, it returns the same result and no
    variable, and no Stata check runs."""
    plain = [record.variable for record in getattr(result, "records", ())
             if getattr(record, "form", "") == export_do.FORM_PLAIN]
    if report.get("status") != "failed" or not plain:
        return result, report, []
    named = (report.get("repair") or {}).get("block")
    tries = [[named]] if named in plain and len(plain) > 1 else []
    tries.append(plain)
    root = result.path.parent.parent
    for number, names in enumerate(tries[:MAX_SAVED_CHECKS], start=1):
        result = export_do.export_survey(
            result.survey, run_dir=root / SAVED_FOLDER.format(number=number),
            saved={name: export_do.STATA_REASON for name in names})
        event("saved_blocks", candidate=str(result.path), variables=list(names))
        report = verify(result)
        if report.get("status") == "passed":
            return result, report, names
    return result, report, plain


def _labels_flag(count: int) -> str:
    """The flag line of ``count`` label differences."""
    if count == 1:
        return ("One label differs from the expected label. The do-file keeps it, "
                "and the report lists it.")
    return (f"{count} labels differ from the expected labels. The do-file keeps "
            "them, and the report lists each one.")


def _dim(screen, text: str) -> None:
    """One dim text that wraps at its words, each line in the same column.
    No text is cut. Added (2026-10-27, check audit)."""
    for piece in textwrap.wrap(" ".join(str(text).split()), width=LINE_LIMIT - 4,
                               break_long_words=False, break_on_hyphens=False) or [""]:
        screen.dim(piece)


def _flag(screen, text: str, subs=()) -> None:
    """One flag line that wraps at its words, with each next line under the
    first letter of the text. Each of ``subs`` is a point under the flag
    with the dim dash. No text is cut. Added (2026-10-27, check audit)."""
    marks = getattr(screen, "marks", None) or {"flag": "flag", "sub": "-"}
    styled = getattr(screen, "styled", False)
    lead = len(marks["flag"]) + 1 if styled else max(6, len(marks["flag"]))
    room = max(20, LINE_LIMIT - 4 - lead)
    pieces = textwrap.wrap(" ".join(str(text).split()), width=room,
                           break_long_words=False, break_on_hyphens=False) or [""]
    screen.mark("flag", pieces[0], whole=True)
    for piece in pieces[1:]:
        screen.line(" " * lead + screen.c("y", piece))
    dash = marks.get("sub", "-")
    for sub in subs:
        parts = textwrap.wrap(" ".join(str(sub).split()), width=room - len(dash) - 1,
                              break_long_words=False, break_on_hyphens=False) or [""]
        screen.line(" " * lead + screen.c("dim", dash) + " " + parts[0])
        for part in parts[1:]:
            screen.line(" " * (lead + len(dash) + 1) + part)


def _repair_yes(screen, result, report, event, table=()) -> bool:
    """Ask the repair question. True only after a typed yes.

    Added (2026-11-14, repair question). The question names the limits and
    the tokens of request 1 and of a later request. The code does not read
    Screen.interactive, so the end of input on a run with no terminal ends
    as a no does."""
    import export_repair
    import plan_page  # noqa: PLC0415 - the one question color
    screen.line(REPAIR_INTRO)
    # Added (2026-11-14, table of differences): the table of the last check.
    if table:
        screen.line(REPAIR_TABLE)
        for line in table:
            screen.line(line)
    screen.line(REPAIR_LIMITS.format(requests=export_repair.MAX_REQUESTS,
                                     drafts=export_repair.MAX_REPAIRS))
    try:
        first, later = export_repair.request_tokens(result, report)
        screen.line(REPAIR_TOKENS.format(first=first, later=later))
    except Exception:  # noqa: BLE001 - the count only informs the question
        screen.line(REPAIR_NO_TOKENS)
    # CHANGED (2026-11-14, question color): the repair question uses the
    # question color, as every other question does.
    answer = screen.ask(REPAIR_ASK, color=plan_page.theme.QUESTION_COLOR)
    agreed = (answer or "").strip().lower() == "yes"
    event("repair_question", answer="yes" if agreed else "no")
    return agreed


def _amount(count, word: str) -> str:
    """"1 row" or "61,412 rows"."""
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"


def _harmonized_data(screen, result, published: Path, stata_exe) -> int:
    """Run the do-file in Programs, and show the harmonized data that it
    made. Added (2026-11-20, harmonized data). It gives 0 when the data is
    in Data/Harmonized, and 2 with one flag line when it is not. The
    do-file stays in Programs in both cases. The run asks no question.
    Owner, 2026-11-16: "the export should be automatic, yes." """
    screen.line("Making the harmonized data in Data/Harmonized…")
    made = export_verify.make_harmonized(
        result, published, stata_exe=stata_exe,
        before_stata=lambda info: screen.line(f"Stata log: {info['log_path']}"))
    if made.get("status") != "passed":
        _flag(screen, made.get("flag") or export_verify.NOT_STARTED_FLAG)
        return 2
    for name in made.get("replaced") or ():
        _flag(screen, export_verify.DATA_REPLACED_FLAG.format(name=name))
    rows, columns = made.get("rows"), made.get("columns")
    counts = (f" ({_amount(rows, 'row')}, {_amount(columns, 'column')})"
              if isinstance(rows, int) and isinstance(columns, int) else "")
    screen.line(f"Harmonized data ready: {made['data_path']}{counts}")
    return 0


def run(survey: Path, screen, *, stata_exe: str | None = None,
        runner_factory=None, repair: bool = True) -> int:
    """Retain every attempt and publish only exact verified candidate bytes.

    CHANGED (2026-10-29, evaluation): ``repair`` False starts no repair
    session and makes no model call. When Stata fails, one line
    (NO_REPAIR_LINE) says so, and the export ends with the draft it has.
    The line about billable repair requests does not show. The default
    keeps the repair. Owner, 2026-10-28: "I just want it a proposal... I
    don't want it to have so much blockers."
    """
    root = None
    # Added (2026-11-14, table of differences): the table lines of the last
    # Stata check, for the repair question.
    table: list[str] = []

    def event(message, **details):
        # Write the progress log before starting an operation that can fail.
        if root is not None:
            with (root / "run.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(),
                                         "event": message, **details}) + "\n")

    def verify(result):
        screen.line("Running in Stata…")
        event("verification_started", candidate=str(result.path))
        def before_stata(info):
            event("stata_started", **info)
            screen.line(f"Stata log: {info['log_path']}")
        table.clear()
        report = export_verify.verify_export(result, stata_exe=stata_exe,
                                             before_stata=before_stata,
                                             show_table=table.extend)
        event("verification_finished", candidate=str(result.path),
              status=report.get("status"), phase=report.get("phase"))
        return report

    try:
        screen.line("Creating the draft do-file…")
        result = export_do.export_survey(survey)
        root = result.path.parent.parent
        event("draft_created", candidate=str(result.path))
        screen.line(f"Draft: {result.path}")
        screen.line(f"Run folder: {root}")
        # Added (2026-11-14, plain do-file): one dim line names the raw
        # columns that the rename step of the do-file renamed.
        renamed = tuple(getattr(result, "renamed", ()) or ())
        if renamed:
            count = "1 raw column" if len(renamed) == 1 else f"{len(renamed)} raw columns"
            _dim(screen, export_do.RENAMED_LINE.format(
                count=count, names=", ".join(f"{old} to {new}" for old, new in renamed)))
        # Added (2026-11-12, saved approved values): one dim line with the
        # count of the variables that used their saved values and of the
        # variables that were computed again. A values file that code could
        # not write gets one dim line too, and the export goes on.
        used = getattr(result, "values_used", ())
        computed = getattr(result, "values_computed", ())
        if used or computed:
            _dim(screen, approved_values.count_line(len(used), len(computed)))
        for note in getattr(result, "values_notes", ()):
            _dim(screen, note)
        # CHANGED (2026-10-28, readable export): the flags of the plain form,
        # for example a render that failed. A flag does not stop the export.
        # Owner, 2026-10-26: "checks flag, never block".
        for flag in getattr(result, "form_flags", ()):
            _flag(screen, flag)
        # CHANGED (2026-10-27, check audit): folder names that give no
        # standard GLD file name are a flag. The draft keeps a fallback name
        # in Work, Stata still checks it, and no paid repair starts, because
        # the draft cannot go to Programs.
        name_flag = getattr(result, "name_flag", "")
        if name_flag:
            event("name_flag", candidate=str(result.path))
            _flag(screen, name_flag)
        publishable = result.status == "ready_for_verification" and not name_flag
        if publishable and repair:
            # CHANGED (2026-11-14, repair question): no repair starts
            # automatically. The run asks first.
            screen.dim("Local Stata checks are free. If a check fails, the run asks "
                       "one question before a billable repair.")
        report = verify(result)
        # Added (2026-11-14, the minlaborage compare): a flag of the final
        # compare shows one time.
        for flag in report.get("compare_flags") or ():
            _flag(screen, flag)
        # CHANGED (2026-10-28, readable export): when the first check fails
        # and the draft holds plain blocks, the draft is built again with the
        # saved blocks and checked again, for free, before the repair path.
        # So a plain block never starts a paid repair.
        # Owner, 2026-10-28: "we would convert those codes into like
        # a readable format".
        result, report, reverted = _saved_blocks(result, report, verify, event)
        if reverted:
            _flag(screen, SAVED_FLAG.format(
                names=_names(reverted),
                blocks="the block" if len(reverted) == 1 else "the blocks"))
            screen.line(f"Draft: {result.path}")
            name_flag = getattr(result, "name_flag", "")
            publishable = result.status == "ready_for_verification" and not name_flag
        if report.get("status") == "failed":
            diagnostic = report.get("repair") or {}
            codes = ", ".join(f"r({code})" for code in diagnostic.get("r_codes", []))
            block = diagnostic.get("block")
            if codes or block:
                screen.line(f"Stata error: {codes or 'output comparison failed'}; "
                            f"last checked block: {block or 'see the log'}.")
        log_complete = True
        # CHANGED (2026-10-29, evaluation): with repair False, one line and
        # no repair session.
        if report.get("status") != "passed" and report.get("repairable") \
                and publishable and not repair:
            event("repair_not_started")
            screen.line(NO_REPAIR_LINE)
        elif report.get("status") != "passed" and report.get("repairable") and publishable \
                and not _repair_yes(screen, result, report, event, table):
            # Added (2026-11-14, repair question): each answer other than
            # yes, and the end of input, ends here with exit 2 below.
            screen.line(NO_REPAIR_STARTED)
        elif report.get("status") != "passed" and report.get("repairable") and publishable:
            import export_repair
            screen.line("Stata found a problem. The agent is checking where it stopped…")
            event("repair_started")
            session = export_repair.RepairSession(result, report, verify=verify,
                        say=screen.line, runner_factory=runner_factory)
            result, report = session.run()
            log_complete = session.audit_complete
            event("repair_finished", status=report.get("status"),
                  repairs=session.repairs, reason=session.stop_reason,
                  audit_complete=log_complete)
            # CHANGED (2026-10-27, check audit): a gap in the repair request
            # log is a flag. Before, it kept a do-file that passed Stata in
            # Work and the export ended with exit 2.
            log_flags = list(getattr(session, "log_flags", ()))
            if not log_complete:
                _flag(screen, " ".join(log_flags) or export_repair.LOG_UNSAVED)
                _dim(screen, LOG_GAP_NOTE)
            if session.stop_reason and report.get("status") != "passed" \
                    and session.stop_reason not in log_flags:
                screen.mark("flag", session.stop_reason, whole=True)
            # Added (2026-11-14, repair question): a passed repair publishes
            # as before, with one flag line.
            if report.get("status") == "passed":
                _flag(screen, REPAIRED_FLAG)
        screen.line(f"Report: {result.report_path}")
        if report.get("status") != "passed":
            screen.mark("flag", report.get("reason") or "The do-file is not verified.", whole=True)
            screen.dim("All drafts and logs are kept in Work. Nothing was copied to Programs.")
            event("needs_attention", candidate=str(result.path))
            return 2
        # CHANGED (2026-10-27, check audit): a label difference is a flag of
        # a passed report, and the do-file still goes to Programs. Before, it
        # failed the verification and started a paid repair.
        label_flags = list(report.get("label_flags") or [])
        if result.status != "ready_for_verification":
            screen.mark("flag", "Stata checks passed, but variables still need review. "
                        "The draft stays in Work; see the report.", whole=True)
            if label_flags:
                _flag(screen, _labels_flag(len(label_flags)), label_flags)
            event("pending_review", candidate=str(result.path))
            return 2
        screen.line("Stata checks passed. The assembly and approved variable values match.")
        if label_flags:
            _flag(screen, _labels_flag(len(label_flags)), label_flags)
        if name_flag:
            _flag(screen, NAME_STAYS)
            event("name_kept_in_work", candidate=str(result.path))
            return 2
        screen.line("Saving in Programs folder…")
        # CHANGED (2026-11-20, overwrite in Programs): a program of the same
        # name is replaced with no question, and one flag line names it.
        # Owner, 2026-11-16: "If it already holds a file, then just overwrite."
        replaced: list[str] = []
        published = export_verify.publish_export(result, replaced=replaced)
        event("published", path=str(published), label_flags=len(label_flags),
              repair_log_complete=log_complete)
        for name in replaced:
            _flag(screen, export_verify.PROGRAM_REPLACED_FLAG.format(name=name))
        screen.line(f"Do-file ready: {published}")
        return _harmonized_data(screen, result, published, stata_exe)
    except KeyboardInterrupt:
        event("interrupted")
        screen.mark("flag", "Full test run interrupted. Saved drafts and logs were kept.", whole=True)
        return 130
    except (export_do.ExportError, export_verify.ExportVerificationError,
            OSError, ValueError) as error:
        # A failed event write must not hide the actual failure or destroy files.
        try:
            event("stopped", error_type=type(error).__name__)
        except OSError:
            pass
        screen.mark("fail", f"Do-file export stopped: {error}", whole=True)
        screen.dim("Saved proposals, approvals and any draft files were kept.")
        return 1
