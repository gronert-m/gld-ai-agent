"""Step 2.9 - Full-path orchestrator (read path + optional WRITE path).

Runs the read path (2.1 -> 2.7) and then the filing write path (2.9). Dry-run is
the DEFAULT: with no ``--live`` flag the tool reports the intended moves and
touches no survey file. ``--live`` actually renames and files the ``auto_file``
documents into their Doc subfolders, safely (copy -> verify -> remove, never
overwrite), and stops on the first failure.

The audit log reuses the review/audit shapes from ``review.render`` and patches
the ``mode`` and ``verification`` fields to reflect what really happened:
  * mode: 'live' vs 'dry_run'
  * action 'filed' + verification 'passed' on files actually filed in live mode
  * dry-run leaves verification empty (nothing moved)
"""
from __future__ import annotations

import argparse
import copy
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from contracts import load_contracts, DEFAULT_CONTRACTS_DIR
import classifier_config as classifier_config_mod
import doc_check
import filing as filing_mod
import run_read_path
from vendored import atomic_text, atomic_json

MODULE_DIR = Path(__file__).resolve().parent


_DEFAULT_HALT_REASON = "Batch halted before filing; nothing moved."


def _halt_reason(base_entries: list[dict[str, Any]]) -> str:
    """Name the batch stop for a halted-run's downgraded auto_file rows.

    The render appends one batch-stop entry (``action: blocked`` with an empty
    ``from_name``) carrying the "Batch halted: <codes>" reason. Reuse that so the
    downgraded rows name the same stop; fall back to a generic message if it is
    absent.
    """
    for entry in base_entries:
        if entry.get("action") == "blocked" and not entry.get("from_name"):
            reason = entry.get("review_reason")
            if reason:
                return str(reason)
    return _DEFAULT_HALT_REASON


def build_audit(
    base_entries: list[dict[str, Any]],
    filing_report: filing_mod.FilingReport,
    live: bool,
    attribution: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Patch the dry-run audit entries to reflect the filing outcome.

    ``base_entries`` come from ``review.render`` (mode dry_run, verification
    empty). We copy them and set:
      * mode -> 'live' or 'dry_run'
      * for a 'filed' entry whose source was actually filed in live mode,
        verification -> 'passed'
      * when a live batch HALTED (``filing_report.halted``): the batch never
        filed anything, so every would-be 'filed' entry becomes a 'blocked'
        entry with verification empty and a review_reason naming the batch
        stop. Nothing moved, so nothing may claim ``action: filed``.
      * when a live per-file filing FAILED mid-batch (``filing_report.failed``):
        - the failing file's entry becomes a 'blocked' entry carrying
          verification 'failed' and the error message (the batch-stop record);
        - the auto_file files that were never attempted
          (``filing_report.not_attempted``) become 'skipped': they were left in
          place and no action was taken.
    Everything else (from_name, to_name, destination, blocking_conditions,
    versions, ...) is already correct from the render.

    ``attribution`` is the classifier provenance (mode, model id, prompt
    version, page policy, config hash). It is stamped on every entry beside the
    contract ``versions`` block, because "which rules were used" and "which
    model and prompt produced this answer" are the same question a year from
    now, and neither is recoverable after the fact.
    """
    mode = "live" if live else "dry_run"
    filed_files = filing_report.filed_files  # empty in dry-run / halted
    failed = filing_report.failed if live else None
    failed_name = failed["from_name"] if failed else None
    not_attempted = set(filing_report.not_attempted) if live else set()
    halted = bool(filing_report.halted) and live
    halt_reason = _halt_reason(base_entries) if halted else ""
    entries = copy.deepcopy(base_entries)
    for entry in entries:
        entry["mode"] = mode
        if attribution:
            entry["classifier"] = dict(attribution)
        if entry.get("action") != "filed":
            continue
        name = entry.get("file")
        if halted:
            # The batch halted before filing: nothing moved, so this would-be
            # 'filed' row is blocked, not filed. Left in place, no verification.
            entry["action"] = "blocked"
            entry["verification"] = ""
            entry["to_name"] = ""
            entry["destination"] = ""
            entry["review_reason"] = halt_reason
        elif live and name in filed_files:
            entry["verification"] = "passed"
        elif failed is not None and name == failed_name:
            # The file whose filing failed: one blocked entry, verification
            # failed, with the error message. It was left in place.
            entry["action"] = "blocked"
            entry["verification"] = "failed"
            entry["error"] = failed["error"]
            entry["to_name"] = ""
            entry["destination"] = ""
            entry["review_reason"] = "Filing operation failed its check; batch stopped."
        elif name in not_attempted:
            # Never attempted because the batch stopped first: left in place.
            entry["action"] = "skipped"
            entry["verification"] = ""
            entry["to_name"] = ""
            entry["destination"] = ""
        else:
            # dry-run, halted, or non-filed entries keep verification empty.
            entry["verification"] = ""
    return entries


def _write_outputs(
    result: run_read_path.ReadPathResult,
    audit_entries: list[dict[str, Any]],
    out_dir: Path,
    run_id: str,
) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "review_table.md"
    csv_path = out_dir / "review_table.csv"
    log_path = out_dir / f"doc_actions_{run_id}.log"
    atomic_text(md_path, result.render.markdown)
    atomic_text(csv_path, result.render.csv)
    atomic_json(log_path, audit_entries)
    return {"markdown": md_path, "csv": csv_path, "audit": log_path}


def _log_home(out_dir: Path | str | None,
              metadata_dir: Path | str | None = None) -> Path | None:
    """Where the document log lives.

    The pipeline passes its metadata folder, so doc_log.jsonl lands
    beside data_log.jsonl, which is where the harmonization-prep gate
    reads it. A standalone run keeps the log in --out, which is what
    every earlier run did.
    """
    if metadata_dir:
        return Path(metadata_dir)
    return Path(out_dir) if out_dir else None


def _waivers_file(out_dir: Path | str | None,
                  metadata_dir: Path | str | None = None) -> Path | None:
    """Where the waivers live: the metadata folder when the pipeline
    names one, else the metadata sibling of --out."""
    if metadata_dir:
        return Path(metadata_dir) / "waivers.json"
    return Path(out_dir).parent / "metadata" / "waivers.json" if out_dir else None


def run_full(
    doc_dir: Path | str,
    responses_path: Path | str | None,
    contracts: Any,
    run_id: str,
    timestamp: str,
    live: bool,
    config: Any = None,
    provider: Any = None,
    decide_live: Any = None,
    out_dir: Path | str | None = None,
    confirm_fn: Any = None,
    metadata_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Run the read path then the filing write path.

    ``doc_root`` (where files land) is the parent of ``doc_dir`` (the Doc
    folder's survey root). Returns a dict with the read-path result, the filing
    report, and the patched audit entries.

    ``live`` is FILING only. It is deliberately a different switch from the
    classifier's mode: a live classifier run reads documents and proposes
    names, and still moves nothing unless ``live`` is set here. The two are
    never derived from one another.

    ``decide_live`` is the seam where a person is asked. It is called with the
    finished read-path result, AFTER everything has been decided and BEFORE
    anything moves, and whatever it returns becomes ``live``. That ordering is
    the point: the screen shows what would happen, the answer settles whether
    it does, and a refusal costs nothing because nothing has been touched yet.
    Left as None, the run keeps whatever ``live`` it was given.
    """
    result = run_read_path.run_read_path(
        doc_dir, responses_path, contracts, run_id, timestamp,
        config=config, provider=provider,
    )
    state, asked, plan = "", False, []
    if decide_live is not None:
        answer = decide_live(result)
        if isinstance(answer, tuple):
            live, state = bool(answer[0]), str(answer[1])
            asked = bool(answer[2]) if len(answer) > 2 else False
            plan = list(answer[3]) if len(answer) > 3 else []
        else:
            live = bool(answer)
    doc_root = Path(doc_dir).resolve().parent

    # The interactive flow. The plan was SHOWN by the screen; nothing has
    # been asked yet. First the agent question, then each action on its
    # own, each answer logged, each outcome said out loud, and the screen
    # printed again at the end so the person sees what the survey looks
    # like NOW. --live never enters here: it consented to filing the names
    # on screen and nothing else, so disk actions stay behind typed yeses.
    executed = None
    approved_renames: set[str] = set()
    executed_any = False
    archived_any = False
    log_home = _log_home(out_dir, metadata_dir)
    log = _log(log_home, result, run_id) if log_home else None
    if asked and plan:
        live = False
        confirm = confirm_fn or input

        def offer_agent() -> None:
            nonlocal result
            if not out_dir:
                return
            opened = doc_check.ask_agent_first(confirm)
            # BOTH answers are logged, unlike a plan action's yes: an
            # agent session leaves no action record in this log to serve
            # as proof, and the reader of doc_log.md needs the cause
            # marker for whatever the session then changed.
            if log is not None:
                log.record("consent", actor="person",
                           outcome="done" if opened else "declined",
                           answer="yes" if opened else "no",
                           question=doc_check.AGENT_QUESTION)
            if not opened:
                return
            subprocess.run(_agent_command(out_dir, doc_dir, metadata_dir))
            # The agent can waive, rename, move and convert, so the rows
            # in hand describe a survey that may no longer exist. Read it
            # again (cached) before any action is judged against it.
            result = run_read_path.run_read_path(
                doc_dir, responses_path, contracts, run_id, timestamp,
                config=config, provider=provider,
            )

        offer_agent()
        for index, step in enumerate(plan, 1):
            if not doc_check.ask_action(step, index, len(plan), confirm):
                # A decline is a decision, and decisions are what the log
                # keeps. The yes needs no twin entry: the action's own
                # record is its proof.
                if log is not None:
                    log.record("consent", actor="person", outcome="declined",
                               answer="no", question=step["sentence"][:120])
                continue
            if step.get("kind") in ("convert", "archive_duplicate",
                                    "move_readme"):
                outcome = doc_check.execute_plan([step], doc_dir, log)
                if outcome.get("failed"):
                    doc_check.say_failed(outcome["failed"][0][1])
                    offer_agent()
                else:
                    done = (outcome.get("converted") or
                            outcome.get("archived") or
                            outcome.get("moved") or [step["file"]])[0]
                    doc_check.say_done(done)
                    executed_any = True
                    if step["kind"] == "archive_duplicate":
                        archived_any = True
                executed = outcome if executed is None else executed
            else:
                approved_renames.add(step["file"])
        if archived_any:
            # Duplicate copies left for the archive, so the collision that
            # halted the batch is gone. Read the survey again rather than
            # hand-editing rows, so the filing judges what is there
            # through the same path as always. Cached, so an untouched
            # document costs nothing.
            result = run_read_path.run_read_path(
                doc_dir, responses_path, contracts, run_id, timestamp,
                config=config, provider=provider,
            )
        live = bool(approved_renames)

    rows_to_file = result.rows
    if asked and plan:
        # Only what the person approved, one by one. The re-read can
        # propose a file the plan never showed, a freshly converted
        # document for one, and filing it would move something nobody
        # agreed to.
        rows_to_file = [row for row in result.rows
                        if row.get("recommended_action") != "auto_file"
                        or row.get("original_filename") in approved_renames]

    filing_report = filing_mod.run_filing(
        rows_to_file,
        blocking_halt=result.blocking.halt,
        doc_root=doc_root,
        live=live,
    )
    if asked and plan:
        for rec in filing_report.records:
            doc_check.say_done(f"filed {rec.get('from_name')} as "
                               f"{Path(str(rec.get('to'))).name}")
        if filing_report.failed:
            doc_check.say_failed(str(filing_report.failed))
            offer_agent()
        if executed_any or filing_report.records:
            # The screen again, so HR that was settled reads as AF or WA
            # now instead of the person scrolling up to a stale table.
            result = run_read_path.run_read_path(
                doc_dir, responses_path, contracts, run_id, timestamp,
                config=config, provider=provider,
            )
            waivers_path = _waivers_file(out_dir, metadata_dir)
            print()
            # The state the run RECORDS is this one, after the actions,
            # not the one the first screen showed. The harmonization-prep
            # gate reads it from the log, and a survey a person just
            # settled must not stay recorded as needing a person. The
            # plan is recomputed and rewritten for the same reason: a
            # settled action must leave proposed_actions.json.
            remaining = build_plan(
                result, contracts, doc_dir,
                doc_check.load_waivers(waivers_path, doc_dir))
            state = doc_check.terminal_report(
                result.manifest, result.rows, result.summary, contracts,
                doc_dir, report_path=None, save_to=out_dir,
                waivers_path=waivers_path, plan=remaining)
            save_plan_json(out_dir, result, state, remaining)
    audit_entries = build_audit(
        result.render.audit_entries,
        filing_report,
        live,
        attribution=result.summary.get("attribution"),
    )
    return {
        "result": result,
        "filing": filing_report,
        "audit_entries": audit_entries,
        "state": state,
        "asked": asked,
        "live": live,
        "plan": plan,
        "executed": executed,
    }


def runlog_module() -> Any:
    """The log module, imported late because docreview runs standalone."""
    readiness = Path(__file__).resolve().parents[1] / "readiness"
    if str(readiness) not in sys.path:
        sys.path.insert(0, str(readiness))
    import runlog  # noqa: PLC0415

    return runlog


def _conversion_log(out_dir: Path, doc_dir: Path, contracts: Any,
                    run_id: str | None) -> Any:
    """A log for the steps that run BEFORE the read path.

    The survey id comes from the folder name rather than the manifest,
    which does not exist yet. A folder whose name will not parse still
    gets a log, under the folder's own name, because a conversion that
    happened is worth recording whatever the folder is called.
    """
    try:
        survey = (doc_check.folder_report(doc_dir, contracts).survey_id
                  or doc_dir.parent.name or "unknown survey")
        return runlog_module().RunLog(out_dir, "doc", survey,
                                      run_id=run_id or None)
    except Exception:
        return None


def _log(out_dir: Path, result: Any, run_id: str | None) -> Any:
    """The document log for this run, or None when it cannot be opened."""
    try:
        survey = getattr(result.manifest, "survey_id", None) or "unknown survey"
        return runlog_module().RunLog(out_dir, "doc", survey, run_id=run_id or None)
    except Exception:
        return None


def record_run(out_dir: Path, result: Any, state: str, filing: Any,
               doc_dir: Path, run_id: str | None = None,
               metadata_dir: Path | str | None = None) -> None:
    """Everything this doc-review run did, in the document log.

    One entry for the run, one per document filed, one per document left
    for a person, and one when the batch was blocked. Reading a document
    is not an entry: that is the review table's business.
    """
    log = _log(_log_home(out_dir, metadata_dir), result, run_id)
    if log is None:
        return
    by_name = {row.get("original_filename"): row for row in result.rows}
    # A waived file must not be logged as waiting for a person: the
    # person decided, and the waiver is that decision's record. Logging
    # needs_human anyway would grow the "still waiting" note run after
    # run for a file nobody is waiting on.
    waivers = doc_check.load_waivers(_waivers_file(out_dir, metadata_dir),
                                     doc_dir)
    voided = doc_check.voided_waivers(_waivers_file(out_dir, metadata_dir),
                                      doc_dir)
    summary = result.summary or {}
    if state == "BLOCKED" and not summary.get("halted"):
        # The screen said BLOCKED, the person approved the plan, and the
        # re-read found no halt left. Both halves are true and the log
        # says both, because "BLOCKED" beside a filed document reads as a
        # contradiction and "REVIEW" would erase what the person fixed.
        state = "BLOCKED, then resolved by the confirmed actions"
    log.record("run", check="Doc check", state=state,
               files=summary.get("total_files"),
               auto=summary.get("auto_file"),
               human=summary.get("needs_human"),
               waived=len(waivers) or None,
               classifier=(summary.get("attribution") or {}).get("model")
               or summary.get("classifier_mode"))
    for name, reason in sorted(voided.items()):
        # The file changed, so its waiver died with the old content. The
        # finding is back, and this entry is the only place that connects
        # the return to the decision that used to cover it.
        log.record("waiver_void", file=name,
                   why="the file changed since the waiver", reason=reason)
    # Consent is logged PER ACTION now, in the approval loop itself: a
    # decline writes a consent entry there, and an approval needs no twin
    # entry because the action's own record is its proof. The batch
    # question this block used to describe no longer exists.
    if summary.get("halted"):
        log.record("blocked", outcome="blocked",
                   codes=list(summary.get("batch_conditions") or []))
    filed = {rec.get("from_name") for rec in getattr(filing, "records", [])} \
        if getattr(filing, "mode", "") == "live" else set()
    for rec in getattr(filing, "records", []) if filed else []:
        row = by_name.get(rec.get("from_name"), {})
        log.record("filed", **{
            "from": rec.get("from_name"),
            "to": runlog_module().within(rec.get("to"), Path(doc_dir).parent),
            "type": row.get("type"),
            "certainty": row.get("certainty"),
            "verified": True,
        })
    failed = getattr(filing, "failed", None)
    if failed:
        # The person approved this rename one by one, and the yes has no
        # twin entry by design: the filed record is its proof. When the
        # filing FAILS, that proof never lands, so without these entries
        # the decision and the attempt both vanish from the log.
        log.record("not_filed", outcome="failed",
                   **{"from": failed.get("from_name"),
                      "why": failed.get("error")})
        for name in getattr(filing, "not_attempted", []) or []:
            log.record("not_filed", outcome="skipped",
                       **{"from": name,
                          "why": f"the batch stopped after "
                                 f"{failed.get('from_name')} failed"})
    for row in result.rows:
        if row.get("recommended_action") == "needs_human":
            if str(row.get("original_filename") or "") in waivers:
                continue
            log.record("needs_human", outcome="skipped",
                       file=row.get("original_filename"),
                       why=(row.get("blocking_conditions") or ["a person must decide"])[0]
                       if isinstance(row.get("blocking_conditions"), list)
                       else row.get("blocking_conditions"))


def _local_screen(doc_dir: Path | str, contracts: Any, reason: str) -> None:
    """The free half of the doc-check screen, after the classifier failed.

    The questionnaire, the ReadMe and the folder checks cost nothing and are
    still true. Printing nothing at all hides a missing ReadMe behind an
    unrelated sign-in failure. A fault in this screen must not replace the
    real error above it, so it is caught and named.
    """
    try:
        doc_check.local_report(doc_dir, contracts, reason)
    except Exception as exc:  # noqa: BLE001 - never mask the real failure
        print(f"(the local checks could not run either: {type(exc).__name__}: {exc})",
              file=sys.stderr)


def _ui_or_none() -> Any:
    try:
        readiness = Path(__file__).resolve().parents[1] / "readiness"
        if str(readiness) not in sys.path:
            sys.path.insert(0, str(readiness))
        import ui  # noqa: PLC0415

        return ui
    except Exception:
        return None


def _agent_command(out_dir: Path | str, doc_dir: Path | str,
                   metadata_dir: Path | str | None = None) -> list[str]:
    """The doc-check agent's command line, from inside doc-review.

    The chat reads whatever report folders it is given; here that is this
    run's docreview folder, the survey root, and the metadata folder when
    the pipeline layout provides one. Provider follows the backend that
    exists, the same rule the pipeline applies.
    """
    readiness = Path(__file__).resolve().parents[1] / "readiness"
    provider = "company"
    if not os.environ.get("WB_TEAM_NAME") and os.environ.get("ANTHROPIC_API_KEY"):
        provider = "anthropic"
    command = [sys.executable, str(readiness / "readiness_chat.py"),
               "--docs", str(out_dir),
               "--survey", str(Path(doc_dir).resolve().parent),
               "--provider", provider]
    metadata = (Path(metadata_dir) if metadata_dir
                else Path(out_dir).parent / "metadata")
    if metadata.is_dir():
        command += ["--data", str(metadata)]
    return command


def _history(out_dir: Path | str | None) -> Any:
    """What earlier runs did, or None. Never fatal: a screen that cannot
    read the log still has everything it needs to judge the survey."""
    if not out_dir:
        return None
    try:
        return runlog_module().History(out_dir, "doc")
    except Exception:
        return None


def build_plan(result: Any, contracts: Any, doc_dir: Path | str,
               waivers: dict[str, str]) -> list[dict[str, Any]]:
    """The action plan for this read result, halts applied.

    A batch halted ONLY by byte-identical duplicates is a batch the plan
    can unblock: archiving the copies removes the collision, and the
    re-read after execution judges the survey as it then is. Any other
    halt stands, so the renames come OFF the plan for it: showing a
    rename that filing will then refuse would buy a yes with a promise
    the run cannot keep. The ReadMe move and the disk actions survive
    every halt; none of them files anything.
    """
    actions = doc_check.actions_of(result.rows, contracts, waivers)
    plan = doc_check.action_plan(result.rows, actions, doc_dir, contracts)
    summary = result.summary or {}
    if summary.get("halted"):
        conditions = set(summary.get("batch_conditions") or [])
        covered = {step["file"] for step in plan
                   if step["kind"] == "archive_duplicate"}
        covered |= {step["duplicate_of"] for step in plan
                    if step["kind"] == "archive_duplicate"}
        colliding = {row["original_filename"] for row in result.rows
                     if "duplicate_proposed_filename"
                     in (row.get("blocking_conditions") or [])}
        resolvable = (conditions == {"duplicate_proposed_filename"}
                      and colliding and colliding <= covered)
        if not resolvable:
            plan = [step for step in plan if step["kind"] != "rename"]
    return plan


def save_plan_json(out_dir: Path | str | None, result: Any, state: str,
                   plan: list[dict[str, Any]]) -> None:
    """proposed_actions.json: the numbered offers, for the agent.

    Rewritten by the final screen too, so a settled action leaves the
    list instead of standing as last week's stale offer.
    """
    if not out_dir:
        return
    atomic_json(Path(out_dir) / "proposed_actions.json", {
        "what": "the actions this run proposes, numbered as the person "
                "sees them; 'do proposed action N' means the action "
                "with n=N in THIS file",
        "survey": result.manifest.survey_id,
        "state": state,
        "actions": [{"n": number, **step}
                    for number, step in enumerate(plan, 1)],
    })


def screen_and_ask(result: Any, contracts: Any, doc_dir: Path | str,
                   ask: bool, default: bool = False,
                   out_dir: Path | str | None = None,
                   metadata_dir: Path | str | None = None) -> bool:
    """Print the doc-check screen and LIST the proposed actions.

    Returns (live_default, state, interactive, plan). Nothing is asked
    here any more: run_full asks the agent question first and then each
    action on its own, so a person can convert the .doc, decline the
    rename beside it, and have both answers land in the log.
    ``interactive`` is true only when a person is at the keyboard, which
    is what separates typed answers from consent given on the command
    line (--live is already in the shell history).

    Nothing has moved when this runs, so every answer is safe and a no
    costs only the reading.

    ``default`` is the answer when nothing is asked, and it is what carries
    consent given up front on the command line. Returning a flat False here
    instead would quietly turn a --live run into a dry run.

    The question is asked ONLY when the batch is not blocked and there is a
    rename to make. A clean survey with nothing to file is never asked, so a
    good run does not stop for a keystroke.

    A blocked batch is not asked about, and this function does NOT turn the
    answer into a no. run_filing already refuses to move anything while
    blocking_halt is true, and that is the check that must decide it: forcing
    live off here would record the halted run as a dry run, and its audit
    would then say ``filed`` about files that never moved.
    """
    waivers_path = _waivers_file(out_dir, metadata_dir)
    plan = build_plan(result, contracts, doc_dir,
                      doc_check.load_waivers(waivers_path, doc_dir))
    # The plan prints INSIDE the screen, directly under the issues, and
    # is written down for the agent: "do proposed action 2" in the chat
    # means action n=2 in proposed_actions.json, nothing else. Written on
    # every run, an empty list included, so the agent never reads last
    # week's offers about files that have since moved.
    state = doc_check.terminal_report(
        result.manifest, result.rows, result.summary, contracts, doc_dir,
        report_path=None, history=_history(_log_home(out_dir, metadata_dir)),
        save_to=out_dir, waivers_path=waivers_path, plan=plan,
    )
    save_plan_json(out_dir, result, state, plan)
    if not ask or not plan:
        return default, state, False, []
    # Nothing is asked yet. run_full asks the agent question first and
    # then each action on its own, so the person can convert the .doc,
    # decline the rename beside it, and have both answers land in the log.
    return default, state, True, plan


def _print_summary(bundle: dict[str, Any], paths: dict[str, Path], live: bool) -> None:
    result = bundle["result"]
    filing_report: filing_mod.FilingReport = bundle["filing"]
    s = result.summary
    mode = "LIVE" if live else "DRY RUN"
    print(f"=== GLD document-review FULL PATH ({mode}) ===")
    print(f"Survey: {result.manifest.survey_id}  context: {result.manifest.folder_context}")
    # Two independent switches, printed together so nobody confuses them.
    run_read_path.print_classifier_banner(s)
    print(f"Filing: {'LIVE (files will move)' if live else 'dry run (nothing moves)'}")
    print(f"Intake files: {s['total_files']}")
    print(f"  auto_file   : {s['auto_file']}")
    print(f"  needs_human : {s['needs_human']}")
    print(f"Batch halted: {s['halted']}")
    if s["batch_conditions"]:
        print(f"  batch conditions: {', '.join(s['batch_conditions'])}")
    if filing_report.halted:
        print("Filing: NOTHING moved (batch halted).")
    elif live:
        print(f"Filing (live): {len(filing_report.filed_files)} file(s) renamed and moved:")
        for rec in filing_report.records:
            print(f"  filed  {rec['from_name']}  ->  {rec['to']}  (verified)")
        if filing_report.failed:
            print(f"  FAILED {filing_report.failed['from_name']}: {filing_report.failed['error']}")
            if filing_report.not_attempted:
                print(f"  not attempted (left in place): {', '.join(filing_report.not_attempted)}")
    else:
        print(f"Filing (dry run): {len(filing_report.records)} intended move(s), nothing moved:")
        for rec in filing_report.records:
            print(f"  would file  {rec['from_name']}  ->  {rec['to']}")
    print(f"Review table (md) : {paths['markdown']}")
    print(f"Review table (csv): {paths['csv']}")
    print(f"Audit log         : {paths['audit']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="GLD document-review full path (dry run by default; --live files)."
    )
    parser.add_argument("--doc-dir", required=True, help="Path to a survey Doc folder.")
    parser.add_argument("--responses", default=None,
                        help="Path to responses.json (fixture mode). Ignored in live mode.")
    parser.add_argument("--model-config", default=None,
                        help="Path to a classifier config YAML. Omitted means the committed "
                             "fixture-mode default, which never calls a model. A live config "
                             "makes the CLASSIFIER call a model; it does NOT file anything, "
                             "which still needs --live.")
    parser.add_argument("--contracts-dir", default=str(DEFAULT_CONTRACTS_DIR),
                        help="Path to the frozen contracts (Environment Prepping).")
    parser.add_argument("--out", default=str(MODULE_DIR / "out"),
                        help="Output directory (inside the module; never the survey folder).")
    parser.add_argument("--metadata-dir", default=None,
                        help="The pipeline's metadata folder. The document log and the "
                             "waivers live there, beside data_log.jsonl, which is where "
                             "the harmonization-prep gate reads them. Left unset, the "
                             "log stays in --out and the waivers beside it.")
    parser.add_argument("--run-id", default="RUN_LOCAL", help="Injected run id (deterministic).")
    parser.add_argument("--timestamp", default="1970-01-01T00:00:00Z",
                        help="Injected ISO timestamp (deterministic).")
    parser.add_argument("--live", action="store_true",
                        help="Consent given up front: file the documents without asking. "
                             "This is the FILING switch only; it never turns the classifier on.")
    parser.add_argument("--no-ask", action="store_true",
                        help="Print the screen and file nothing. Use it to look before "
                             "deciding, and in a run with no keyboard.")
    args = parser.parse_args(argv)

    contracts = load_contracts(args.contracts_dir)
    try:
        config = classifier_config_mod.load_classifier_config(args.model_config)
    except classifier_config_mod.ConfigError as exc:
        print(f"ERROR: classifier config: {exc}", file=sys.stderr)
        return 2
    run_read_path.warn_if_responses_ignored(args.responses, config)

    # Before anything is rated. A document converted here is read and
    # classified in this run; left alone it is reported unreadable and
    # somebody opens it by hand later. Skipped when consent was given up
    # front or refused outright, so a scripted run never stops here.
    if not args.live and not args.no_ask:
        # The log is opened HERE, before the read path, because a
        # conversion changes the survey before any report is written and a
        # run that dies later must not lose the note about it.
        doc_check.offer_conversion(
            Path(args.doc_dir),
            log=_conversion_log(_log_home(args.out, args.metadata_dir),
                                Path(args.doc_dir),
                                contracts, args.run_id))

    # The screen prints on every path. What changes is whether it then asks:
    # --live is consent given up front, --no-ask refuses to ask at all, and
    # the everyday run shows the screen and waits for a typed yes.
    def decide(result: Any) -> bool:
        return screen_and_ask(result, contracts, args.doc_dir,
                              ask=not args.live and not args.no_ask,
                              default=args.live, out_dir=args.out,
                              metadata_dir=args.metadata_dir)

    # (the closure above returns the 4-tuple run_full unpacks)

    try:
        bundle = run_full(
            args.doc_dir, args.responses, contracts, args.run_id, args.timestamp,
            live=args.live, config=config, decide_live=decide,
            out_dir=args.out, metadata_dir=args.metadata_dir,
        )
    except run_read_path.CostGuardExceeded as exc:
        # Before any model call and before any file moved.
        print(f"REFUSED: {exc}", file=sys.stderr)
        _local_screen(args.doc_dir, contracts, f"the cost guard refused the run ({exc})")
        return 2
    except run_read_path.classifier_errors() as exc:
        # The classifier failed, so the read path never finished. Filing runs
        # only on a completed read path, so nothing moved.
        print(f"ERROR: the classifier failed; nothing was filed: {exc}", file=sys.stderr)
        _local_screen(args.doc_dir, contracts, "the classifier failed")
        return 3
    paths = _write_outputs(bundle["result"], bundle["audit_entries"], Path(args.out), args.run_id)
    record_run(Path(args.out), bundle["result"], bundle.get("state") or "",
               bundle["filing"], Path(args.doc_dir), args.run_id,
               metadata_dir=args.metadata_dir)
    # The filing report is the truth about what moved, not the flag that was
    # typed: an answer of no turns a --live-less run into a dry run, and the
    # summary has to say what actually happened.
    _print_summary(bundle, paths, live=bundle["filing"].mode == "live")
    # A live per-file failure is a nonzero exit, but only AFTER outputs (audit
    # log + review table) are written, so the failure is never silent.
    if bundle["filing"].failed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
