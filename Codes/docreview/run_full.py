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
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from contracts import load_contracts, DEFAULT_CONTRACTS_DIR
import classifier_config as classifier_config_mod
import decide as decide_mod
import doc_check
import filing as filing_mod
import intake as intake_mod
import readability as readability_mod
import response_provider as provider_mod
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
    submitted: set[str] | None = None,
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

    ``submitted`` names the auto_file sources the caller handed to filing.
    An interactive run withholds a declined, withdrawn, or changed rename
    from filing, and its entry must not keep ``action: filed``: it becomes
    ``skipped``, with ``to_name`` and ``destination`` cleared, because the
    file did not move. None means every row was submitted, which is what a
    non-interactive run does.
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
        elif submitted is not None and name not in submitted:
            # The caller withheld this row from filing: the person declined
            # it, or the re-read withdrew or changed it after the yes. The
            # file did not move, so the entry may not claim 'filed'.
            entry["action"] = "skipped"
            entry["verification"] = ""
            entry["to_name"] = ""
            entry["destination"] = ""
            entry["review_reason"] = ("The file was not filed in this run; "
                                      "it stays in place.")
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
        elif live:
            # A live run reached the end of the branches with a 'filed'
            # entry that filing never confirmed. Nothing moved for it, so
            # nothing may claim ``action: filed``.
            entry["action"] = "skipped"
            entry["verification"] = ""
            entry["to_name"] = ""
            entry["destination"] = ""
            entry["review_reason"] = ("The file was not filed in this run; "
                                      "it stays in place.")
        else:
            # A dry-run entry keeps 'filed' with an empty verification: the
            # mode field already says that nothing moves in a dry run.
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
    max_model_calls: int | None = None,
    gld_dir: Path | str | None = None,
    offer_readme: bool = False,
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

    One provider serves the whole session. It is built here when the caller
    did not pass one, and the same object is threaded through the opening
    read, every refresh, and the closing read. Every refresh inside the
    session is cached-only: a cache miss is carried as "not yet classified",
    never sent. The one place a fresh billable call can happen after the
    opening read is the classify gate's typed yes.

    ``max_model_calls`` caps the billable calls on the provider's shared
    call budget. 0 is legal and means cached answers only: a send would
    raise instead of billing.

    ``offer_readme`` is True when a person is at the keyboard (no --live,
    no --no-ask). A missing provenance ReadMe is then offered for writing
    right after the screen (added 2026-10-09, ReadMe writer). After a
    write the survey is read again (cached) and the screen shows again, so
    the filing goes on in the same run.
    """
    if config is None:
        config = classifier_config_mod.default_config()
    if provider is None:
        provider = provider_mod.coerce_provider(
            responses_path if responses_path is not None
            else getattr(config, "responses_path"),
            config,
            contracts,
        )
    waivers_path = _waivers_file(out_dir, metadata_dir)

    def coverage(read: Any) -> Any:
        # This runs after EVERY read, before any plan, screen, summary,
        # or audit is derived from it. A waived row whose blocking
        # findings are all covered by its waiver rejoins the flow as a
        # filing candidate; a row with any other finding stays with a
        # person.
        return decide_mod.apply_waiver_coverage(
            read, doc_check.load_waivers(waivers_path, doc_dir), contracts)

    result = coverage(run_read_path.run_read_path(
        doc_dir, responses_path, contracts, run_id, timestamp,
        config=config, provider=provider, max_model_calls=max_model_calls,
    ))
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
    # The approval keeps the WHOLE sentence the yes covered: the file,
    # the target name, and the destination. Filing later checks the
    # refreshed row against these, because a yes on one sentence is not
    # consent to whatever a re-read proposes afterwards.
    approved_renames: dict[str, tuple[str, str]] = {}
    executed_any = False
    # A declined or failed archive leaves a halted batch blocked, and
    # run_filing refuses every rename while the halt stands. The flag
    # stops the rename questions on that path, so no yes is collected
    # that filing must refuse. The check also reads the current halted
    # state, because an agent detour can settle the halt and its
    # re-read then clears the block.
    archive_refused = False
    log_home = _log_home(out_dir, metadata_dir)
    log = _log(log_home, result, run_id) if log_home else None
    # The session's own outcome records. The closing recap is built from
    # these, never by diffing screens.
    session: dict[str, Any] = {"converted": [], "classified": 0,
                               "archived": [], "waived": [], "filed": [],
                               "declined": [], "pending_classify": []}
    def refresh(current: Any) -> tuple[Any, str]:
        """Re-read the survey, best effort. Returns (result, problem).

        Every refresh inside the session is CACHED-ONLY: the provider
        serves memory and the disk cache and never calls, so a re-read
        can never bill a classification nobody consented to. A cache
        miss is carried as "not yet classified" by the read path. The
        one place a fresh call can happen is the classify gate.

        A refresh can fail where the first read could not: a freshly
        converted document is new to the classifier, and in fixture mode
        the canned answers do not know it. Files have MOVED by the time
        any refresh runs, so an exception here must never escape: it
        would crash the run into the "classifier failed; nothing was
        filed" handler AFTER things were filed, and lose the run and
        filed entries from the log. A filesystem fault is caught for the
        same reason: the surveys live in a synced folder, so a transient
        lock or a vanished file can break the re-read, and the run
        record must survive it.
        """
        try:
            return coverage(run_read_path.run_read_path(
                doc_dir, responses_path, contracts, run_id, timestamp,
                config=config, provider=provider, cached_only=True)), ""
        except (OSError, *run_read_path.classifier_errors()) as exc:
            return current, str(exc)

    if (offer_readme and decide_live is not None
            and getattr(result.manifest, "readme_location", "") is None):
        # Added (2026-10-09, ReadMe writer): the offer comes right after
        # the screen that said "No ReadMe", before any other question.
        if doc_check.offer_readme(doc_dir, contracts.readme_filename(),
                                  doc_check.ReadmeIO(confirm_fn), log):
            result, problem = refresh(result)
            if problem:
                doc_check.say_warn("the survey could not be re-read after "
                                   f"the ReadMe: {problem}")
            elif getattr(result.manifest, "readme_location", "") is not None:
                doc_check.say_done("ReadMe in Doc/Technical. The filing "
                                   "goes on.")
                answer = decide_live(result)
                if isinstance(answer, tuple):
                    live, state = bool(answer[0]), str(answer[1])
                    asked = bool(answer[2]) if len(answer) > 2 else False
                    plan = list(answer[3]) if len(answer) > 3 else []
                else:
                    live = bool(answer)

    agent_ran = False
    if asked:
        live = False
        confirm = confirm_fn or input
        if confirm_fn is None and _auto() is not None:
            # A run with --auto: each question gets its automatic answer.
            confirm = _auto().typed
        first_offer = True
        # One sentence, one question, once per session. A step that was
        # already asked (yes or no) never comes back in a later phase.
        asked_sentences: set[str] = set()
        # The back feature of the vertical screen: the answers of the
        # action questions so far, and whether the agent question was the
        # first question of this run of doc-review.
        flow = {"actions": 0, "agent_first": False}
        # Every answered action of the session, in order, for back across
        # the phases: (step, effect).
        session_answers: list[tuple[dict[str, Any], str]] = []

        def open_agent(findings: list[dict[str, str]] | None) -> None:
            """Write the open actions and the next steps, run the doc
            agent, and read the survey again.

            ``findings`` None means the rows that the screen holds. The
            next steps are then the open actions, and after them each held
            finding with no action. A list names the findings that the
            agent opens for (the year question, a failed action, a failed
            filing), and the next steps hold only those findings.

            CHANGED (2026-10-29, next steps): the agent question and the
            year question used two copies of this code, and the year copy
            kept the steps that the disk shows as settled. The owner:
            "doc check doesn't really walk me through what to do next".
            """
            nonlocal result
            waivers = doc_check.load_waivers(waivers_path, doc_dir)
            named = findings is not None
            if findings is None:
                findings = held_findings(result, contracts, waivers)
            # The agent reads proposed_actions.json; rewrite it from the
            # current rows first, so it never re-offers an action this
            # run's loop already executed. The rows in hand can predate
            # an executed action, so a step the disk already shows as
            # settled comes off the list before the write.
            open_plan = [step for step in build_plan(result, contracts,
                                                     doc_dir, waivers)
                         if not doc_check.step_stale(step, doc_dir)]
            numbered = numbered_plan(open_plan)
            steps = next_steps(numbered,
                               open_findings(findings, doc_dir, waivers),
                               named)
            save_plan_json(out_dir, result, state, open_plan, steps)
            subprocess.run(_agent_command(out_dir, doc_dir, metadata_dir,
                                          findings))
            # The agent can waive, rename, move and convert, so the rows
            # in hand describe a survey that may no longer exist. Read it
            # again (cached) before any action is judged against it.
            result, problem = refresh(result)
            if problem:
                doc_check.say_warn("the survey could not be re-read after "
                                   f"the agent: {problem}")

        def offer_agent(again: bool = False,
                        findings: list[dict[str, str]] | None = None
                        ) -> None:
            """The agent question, and the agent on a yes.

            CHANGED (2026-10-09, agent finding context): the agent gets
            the findings that the screen showed before the question.
            ``findings`` names them (a failure line); None means the rows
            that the screen holds."""
            nonlocal agent_ran, first_offer
            if not out_dir:
                return
            first = doc_check._ASKED[0] == 0 or again
            opened = doc_check.ask_agent_first(confirm, brief=not first_offer,
                                               first=first)
            if first_offer and first:
                flow["agent_first"] = True
            first_offer = False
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
            agent_ran = True
            open_agent(findings)

        def rebuild_plan() -> list[dict[str, Any]]:
            plan_now = build_plan(result, contracts, doc_dir,
                                  doc_check.load_waivers(waivers_path,
                                                         doc_dir))
            # An action that came after the screen gets its number now, so
            # its question in the vertical screen, proposed_actions.json
            # and the next steps of the agent give it the same number.
            numbered_plan(plan_now)
            return plan_now

        def refresh_after(what: str) -> None:
            nonlocal result
            result, problem = refresh(result)
            if problem:
                doc_check.say_warn("the survey could not be re-read after "
                                   f"the {what}: {problem}")

        def classify_gate() -> None:
            """Phase 2: the typed-yes gate for billable classification.

            The gate arms only for a model-backed provider. Fixture
            answers are free, so fixture mode re-reads the new files
            with no question. ``provider.misses`` is the one counting
            authority; the guard is compared BEFORE the question, so a
            yes is never collected that the guard refuses; both answers
            are logged; and the gate's live re-read catches a failure as
            a refresh problem, so the run always reaches its record.
            The classified count comes from a second ``misses`` call
            after the re-read. A file the packet builder skips stays a
            miss and is never claimed as classified.
            """
            nonlocal result
            if not getattr(provider, "wants_packets", False) \
                    or not hasattr(provider, "misses"):
                refresh_after("conversion")
                return
            records = _model_bound_files(doc_dir, contracts)
            missing = provider.misses(records)
            if not missing:
                return
            # The re-read's cost guard counts EVERY model-bound file,
            # cached ones included, so the pre-question comparison must
            # count the same way. Comparing only the misses could still
            # collect a yes the guard then refuses.
            limit = run_read_path._cost_limit(config)
            if limit is not None and len(records) > limit:
                doc_check.say_warn(
                    f"{len(missing)} file(s) are not classified yet, but "
                    f"a live re-read would send {len(records)} files and "
                    f"cost.max_files_per_run is {limit}. No question is "
                    "asked. The files wait for the next run.")
                session["pending_classify"] = list(missing)
                return
            if doc_check.blocks_mode():
                # CHANGED (2026-10-02, screens build): the question in the
                # DOCUMENTS block, with the one prompt form.
                view = doc_check.block_view()
                view.question(f"Classify the {len(missing)} new file(s)? "
                              "It is billable, and back cannot undo it.",
                              [", ".join(missing)])
                answer = view.prompt("Type yes to run it (Enter skips):",
                                     back=False,
                                     why_not="the conversion ran") or ""
            else:
                print()
                print(f"{len(missing)} file(s) are not classified yet: "
                      + ", ".join(missing) + ".")
                print("Classifying them makes billable model calls. A no "
                      "defers them to the next run.")
                try:
                    answer = str(confirm("  Type yes to classify them now: "))
                except EOFError:
                    answer = ""
            # CHANGED (2026-10-15, reply style): the one yes rule of
            # ui.is_yes (doc_check._yes). It was "yes" only. Owner,
            # 2026-10-15: "make sure that yes, y, yeah, yup, etc. is
            # recognized".
            yes = doc_check._yes(answer)
            if log is not None:
                log.record("consent", actor="person",
                           outcome="done" if yes else "declined",
                           answer="yes" if yes else "no",
                           question=doc_check.CLASSIFY_GATE_QUESTION)
            if not yes:
                doc_check.say_skipped("not classified. The files wait for "
                                      "the next run.")
                session["pending_classify"] = list(missing)
                return
            try:
                fresh = run_read_path.run_read_path(
                    doc_dir, responses_path, contracts, run_id, timestamp,
                    config=config, provider=provider, cached_only=False)
            except (OSError, run_read_path.CostGuardExceeded,
                    *run_read_path.classifier_errors()) as exc:
                doc_check.say_warn("the new files could not be classified: "
                                   f"{exc}. They wait for the next run.")
                session["pending_classify"] = list(missing)
                return
            result = coverage(fresh)
            # The re-read can leave a file unclassified: the packet
            # builder skips a converted file with too little text, and
            # a skipped file stays a miss. Ask the provider again and
            # count only the files that stopped being misses, so the
            # recap never claims a classification that did not happen.
            try:
                after = set(provider.misses(
                    _model_bound_files(doc_dir, contracts)))
            except OSError as exc:
                # The recount reads the same directory the fresh read
                # just read, so this failure is unlikely. Claim nothing
                # rather than guess: an uncounted classification is a
                # smaller error than a claimed one that never happened.
                doc_check.say_warn("the classified files could not be "
                                   f"recounted: {exc}.")
                after = set(missing)
            session["classified"] += sum(
                1 for name in missing if name not in after)

        def undo_step(step: dict[str, Any], effect: str) -> str | None:
            """Put back what one answer of this session did, for back.

            Returns the line that says what back undid, "" when the answer
            changed nothing on disk, or None when back cannot undo it (a
            conversion, which wrote a new file). CHANGED (2026-10-02,
            screens build): the owner, 2026-10-02: "we need a back feature
            so if we make a mistake, we can go back."."""
            nonlocal archive_refused
            kind = str(step.get("kind") or "")
            name = str(step.get("file") or "")
            if effect == "declined":
                sentence = str(step.get("sentence") or "")
                if sentence in session["declined"]:
                    session["declined"].remove(sentence)
                if kind == "archive_duplicate":
                    archive_refused = False
                return ""
            if effect == "approved":
                approved_renames.pop(name, None)
                return ""
            if effect != "executed":
                return ""
            if kind == "convert":
                return None
            doc = Path(doc_dir)
            if kind == "archive_duplicate":
                home = (doc_check.step_archive_home(step)[0]
                        or doc_check.DEFAULT_ARCHIVE_HOME)
                # A spare that took a numbered name in the archive comes
                # back from that name, so back never moves the older file
                # of the same name (added 2026-10-07, archive rule).
                held = str(step.get("_archived_as") or name)
                source = doc_check.doc_archive(doc, home) / held
                # The file goes back to the folder it came from: the top
                # of Doc, or the Doc subfolder its "location" names.
                folder = doc_check.step_folder(step, doc)[0]
                if folder is None:
                    return None
                target = folder / name
                where = f"{doc_check.archive_shown(home)}/{held}"
            elif kind == "move_readme":
                source = doc / Path(doc_check.TECHNICAL).name / name
                came = str(step.get("_came_from") or "Doc")
                target = (doc / name if came == "Doc"
                          else doc / Path(doc_check.QUESTIONNAIRES).name / name)
                where = f"Doc/{Path(doc_check.TECHNICAL).name}/{name}"
            else:
                return ""
            if target.exists() or not source.is_file():
                return None
            source.replace(target)
            if log is not None:
                log.record("moved", actor="person",
                           **{"from": where,
                              "to": str(target.relative_to(doc.parent))
                              .replace("\\", "/"),
                              "why": "undone with back"})
            if kind == "archive_duplicate" and name in session["archived"]:
                session["archived"].remove(name)
            return (f"undone: {name} is back in "
                    f"{target.parent.relative_to(doc.parent).as_posix()}")

        def run_steps(steps: list[dict[str, Any]],
                      kinds: set[str] | None = None) -> dict[str, int]:
            """Ask and run the given plan steps, one question each.

            Returns a count per executed kind. A rename yes is stored as
            an approval; filing later checks the refreshed row against
            the exact sentence the yes covered. A decline is logged as a
            consent entry; the action's own record is the proof of a
            yes. A sentence already asked this session is skipped.

            CHANGED (2026-10-02, screens build): the answer "back" at a
            question returns to the question before in this list and
            undoes its answer: an approval is dropped, an archive or a
            ReadMe move goes back. A conversion cannot be undone, so back
            stops there with one line. At the first question of the list,
            back goes to the caller.
            """
            nonlocal executed, executed_any, archive_refused
            counts = {"convert": 0, "archive_duplicate": 0,
                      "move_readme": 0, "rename": 0}
            chosen = [s for s in steps
                      if kinds is None or s.get("kind") in kinds]
            total = len(chosen)
            # (position, step, effect) of each question answered here.
            answered: list[tuple[int, dict[str, Any], str]] = []
            catch = _back_error()
            position = 0
            while position < len(chosen):
                index = position + 1
                step = chosen[position]
                if step.get("sentence") in asked_sentences:
                    position += 1
                    continue
                stale = doc_check.step_stale(step, doc_dir)
                if stale:
                    # Settled between the screen and this question,
                    # usually by the agent. Asking would spend a yes on
                    # nothing and then log a false failure.
                    doc_check.say_skipped(f"[{index}/{total}] {stale}; "
                                          "not asked.")
                    position += 1
                    continue
                if (step.get("kind") == "rename" and archive_refused
                        and (result.summary or {}).get("halted")):
                    # The archive that would resolve the halt did not
                    # run, so filing refuses every rename. Asking now
                    # would collect a yes the run cannot honor.
                    doc_check.say_skipped(
                        f"[{index}/{total}] the batch is still blocked, "
                        "so filing would refuse this rename; not asked.")
                    position += 1
                    continue
                try:
                    approved_now = doc_check.ask_action(step, index, total,
                                                        confirm)
                except catch:
                    if not answered:
                        raise
                    before, held, effect = answered[-1]
                    said = undo_step(held, effect)
                    if said is None:
                        doc_check.block_view().dim(
                            "Back cannot go before this question: "
                            f"{held.get('file')} was converted, and back "
                            "does not remove a new file.")
                        continue
                    answered.pop()
                    if session_answers:
                        session_answers.pop()
                    flow["actions"] -= 1
                    if effect == "approved":
                        counts["rename"] -= 1
                    elif effect == "executed" and held.get("kind") in counts:
                        counts[str(held.get("kind"))] -= 1
                    asked_sentences.discard(str(held.get("sentence") or ""))
                    sentence = str(held.get("sentence") or "")
                    shown = (doc_check._SHOWN_PLAN.index(sentence) + 1
                             if sentence in doc_check._SHOWN_PLAN
                             else before + 1)
                    doc_check.block_view().undone(
                        said or f"back to action {shown}")
                    position = before
                    continue
                asked_sentences.add(str(step.get("sentence") or ""))
                if not approved_now:
                    if log is not None:
                        log.record("consent", actor="person",
                                   outcome="declined", answer="no",
                                   question=step["sentence"][:120])
                    doc_check.say_skipped("skipped.")
                    session["declined"].append(str(step["sentence"]))
                    if step.get("kind") == "archive_duplicate":
                        archive_refused = True
                    answered.append((position, step, "declined"))
                    session_answers.append((step, "declined"))
                    flow["actions"] += 1
                    position += 1
                    continue
                if step.get("kind") in ("convert", "archive_duplicate",
                                        "move_readme"):
                    if step.get("kind") == "move_readme":
                        step = dict(step, _came_from=(
                            "Doc" if (Path(doc_dir) / str(step["file"]))
                            .is_file() else "Questionnaires"))
                    outcome = doc_check.execute_plan([step], doc_dir, log)
                    if outcome.get("failed"):
                        doc_check.say_failed(outcome["failed"][0][1])
                        if step.get("kind") == "archive_duplicate":
                            archive_refused = True
                        offer_agent(findings=[finding_of(
                            str(step.get("file") or ""),
                            FAILED_WORDS.get(str(step.get("kind")),
                                             "the action failed"),
                            str(outcome["failed"][0][1]))])
                        answered.append((position, step, "failed"))
                        session_answers.append((step, "failed"))
                        flow["actions"] += 1
                    else:
                        done = (outcome.get("converted") or
                                outcome.get("archived") or
                                outcome.get("moved") or [step["file"]])[0]
                        renamed = (outcome.get("archived_as") or {}).get(
                            str(step["file"]))
                        if renamed and step["kind"] == "archive_duplicate":
                            # A name clash in the archive: the file took a
                            # numbered name, and back must know it.
                            step = dict(step, _archived_as=renamed)
                            done = f"{done} as {renamed}"
                        if doc_check.blocks_mode():
                            # The vertical screen names what happened.
                            done = {"convert": "converted",
                                    "archive_duplicate": "archived",
                                    "move_readme": "moved"}.get(
                                        str(step["kind"]), "done") \
                                + " " + str(done)
                        doc_check.say_done(done)
                        for name, why in outcome.get("archive_failed", []):
                            # The conversion landed; only the tidy-up
                            # move did not. Said as a partial outcome,
                            # never as a failure of the whole action.
                            doc_check.say_warn(f"{name} converted, but the "
                                               f"original could not be "
                                               f"archived: {why}")
                        executed_any = True
                        counts[step["kind"]] += 1
                        if step["kind"] == "convert":
                            session["converted"].append(
                                (step["file"],
                                 str(step.get("target") or "")))
                        elif step["kind"] == "archive_duplicate":
                            session["archived"].append(step["file"])
                        answered.append((position, step, "executed"))
                        session_answers.append((step, "executed"))
                        flow["actions"] += 1
                    executed = outcome if executed is None else executed
                else:
                    approved_renames[step["file"]] = (
                        str(step.get("target") or ""),
                        str(step.get("destination") or "Doc"))
                    counts["rename"] += 1
                    answered.append((position, step, "approved"))
                    session_answers.append((step, "approved"))
                    flow["actions"] += 1
                position += 1
            return counts

        def phase(steps: list[dict[str, Any]],
                  kinds: set[str] | None = None) -> dict[str, int]:
            """run_steps, and back at its first question. Back goes to
            the agent question when no question came between them. After
            an action of an earlier phase, back undoes it (_PhaseBack),
            and a conversion stops back with one line."""
            catch = _back_error()
            while True:
                try:
                    return run_steps(steps, kinds)
                except catch:
                    if flow["actions"] == 0 and flow["agent_first"]:
                        doc_check.block_view().undone(
                            "back to the doc agent question")
                        offer_agent(again=True)
                        continue
                    if not session_answers:
                        doc_check.block_view().dim(
                            "Back cannot go before this question.")
                        continue
                    held, effect = session_answers[-1]
                    said = undo_step(held, effect)
                    if said is None:
                        doc_check.block_view().dim(
                            "Back cannot go before this question: "
                            f"{held.get('file')} was converted, and back "
                            "does not remove a new file.")
                        continue
                    session_answers.pop()
                    flow["actions"] -= 1
                    asked_sentences.discard(str(held.get("sentence") or ""))
                    doc_check.block_view().undone(
                        said or "back to the action before")
                    raise _PhaseBack()

        if plan:
            offer_agent()
        if agent_ran:
            # The agent may have DONE some of the offers, so the plan is
            # rebuilt before anyone is asked about it, and the file the
            # agent reads is rewritten to match. The [n/N] prompts carry
            # the full sentences, so renumbering cannot mislead.
            plan = rebuild_plan()
            save_plan_json(out_dir, result, state, plan)
            if not plan:
                doc_check.say_skipped("the agent settled every proposed "
                                      "action.")
        # CHANGED (2026-10-02, screens build): back at the first question
        # of a phase can undo the last action of an earlier phase (an
        # archive or a ReadMe move goes back, a decline is asked again).
        # The phases then run again from the first one; a question already
        # answered this session is not asked again.
        while True:
            try:
                # Phase 1: the conversions, asked first and in ONE place. Every
                # in-session conversion meets the classify gate that follows.
                converted_count = phase(plan, {"convert"})["convert"]
                # Phase 2: the classify gate for the files the conversions made.
                if converted_count:
                    classify_gate()
                    # Rebuild point R1: the re-read can add steps for the new
                    # files; they join before phase 3.
                    plan = rebuild_plan()
                # Phase 3: the archives (filed-keep copies and twins).
                if phase(plan, {"archive_duplicate"})["archive_duplicate"]:
                    # Rebuild point R2: duplicate copies left for the archive,
                    # so the collision that halted the batch is gone. Read the
                    # survey again rather than hand-editing rows, so the filing
                    # judges what is there through the same path as always.
                    # Cached, so an untouched document costs nothing.
                    refresh_after("archive")

                # Phase 4: the year conversation, after the mechanical actions,
                # so a file the person just archived is never asked about. The
                # agent detour logs the same consent entry as the offer above
                # and counts as an agent run, so the closing refresh and the
                # recorded state follow whatever the session changed.
                waived_before = set(doc_check.load_waivers(waivers_path, doc_dir))

                def spawn_for_year(findings: list[dict[str, str]]) -> None:
                    nonlocal agent_ran
                    if not out_dir:
                        return
                    if log is not None:
                        log.record("consent", actor="person", outcome="done",
                                   answer="yes", question=doc_check.AGENT_QUESTION)
                    agent_ran = True
                    # The next steps hold the one finding of the year
                    # question.
                    open_agent(findings)

                year_changed = False
                if waivers_path and ask_year_questions(
                        lambda: result.rows, doc_dir, waivers_path,
                        confirm, log, spawn_for_year):
                    executed_any = True
                    year_changed = True
                session["waived"] = sorted(
                    set(doc_check.load_waivers(waivers_path, doc_dir))
                    - waived_before)
                # Phase 5, rebuild point R3: the waivers reload and the rows
                # re-judge through the coverage pass inside the refresh. A row
                # whose blocking findings are all covered by its waiver rejoins
                # the flow as a filing candidate.
                if year_changed:
                    refresh_after("year conversation")
                # Phase 6: the FULL plan, rebuilt from the refreshed rows. Steps
                # freed by a waiver and steps for files created this session
                # join here; a sentence already asked this session is not asked
                # again.
                plan = rebuild_plan()
                late = phase(plan)
                if late["convert"]:
                    # A conversion that only appeared in the full plan meets the
                    # same gate as a phase-1 conversion.
                    classify_gate()
                if late["archive_duplicate"]:
                    refresh_after("archive")
                break
            except _PhaseBack:
                refresh_after("back")
                plan = rebuild_plan()
                continue
        live = bool(approved_renames)

    rows_to_file = result.rows
    submitted = None
    if asked and plan:
        # Only what the person approved, one by one, and only under the
        # exact name and destination the yes covered. The re-read can
        # propose a file the plan never showed, and it can change or
        # withdraw a proposal after the yes; filing any of those would
        # move something nobody agreed to.
        rows_to_file = []
        matched: set[str] = set()
        for row in result.rows:
            if row.get("recommended_action") != "auto_file":
                rows_to_file.append(row)
                continue
            name = str(row.get("original_filename") or "")
            approved = approved_renames.get(name)
            if approved is None:
                continue
            matched.add(name)
            target, destination = approved
            proposed = str(row.get("proposed_filename") or "")
            dest_now = str(row.get("destination") or "Doc")
            if proposed != target or dest_now != destination:
                doc_check.say_warn(
                    f"the approved rename of {name} is not filed: the "
                    f"yes covered {target} in {destination}, and the "
                    f"re-read now proposes {proposed or '(no name)'} in "
                    f"{dest_now}. The file stays in place.")
                if log is not None:
                    log.record("not_filed", outcome="skipped",
                               **{"from": name,
                                  "why": (f"the re-read proposed "
                                          f"{proposed or '(no name)'} in "
                                          f"{dest_now}, and the yes "
                                          f"covered {target} in "
                                          f"{destination}")})
                continue
            rows_to_file.append(row)
        for name in sorted(set(approved_renames) - matched):
            # The re-read withdrew the proposal after the yes: the row
            # is no longer auto_file, or the file left the survey. The
            # approval must not vanish without a word.
            doc_check.say_warn(
                f"the approved rename of {name} is not filed: the "
                "re-read withdrew the proposal. The file stays in "
                "place.")
            if log is not None:
                log.record("not_filed", outcome="skipped",
                           **{"from": name,
                              "why": "the re-read withdrew the proposal "
                                     "after the approval"})
        submitted = {str(r.get("original_filename") or "")
                     for r in rows_to_file
                     if r.get("recommended_action") == "auto_file"}

    filing_report = filing_mod.run_filing(
        rows_to_file,
        blocking_halt=result.blocking.halt,
        doc_root=doc_root,
        live=live,
    )
    # What filing actually judged. The closing refresh replaces `result`,
    # and building the audit or the filed log entries from the refreshed
    # rows would lose every filed file: they are not at the top of Doc
    # any more, so the refreshed render has no entries for them.
    pre_filing = result
    if asked and plan:
        for rec in filing_report.records:
            doc_check.say_done(f"filed {rec.get('from_name')} as "
                               f"{Path(str(rec.get('to'))).name} (verified)")
        if filing_report.failed:
            # The red line carries the error sentence, never the raw
            # failure dict: say_failed prints its text word for word.
            doc_check.say_failed(f"{filing_report.failed['from_name']}: "
                                 f"{filing_report.failed['error']}")
            offer_agent(findings=[finding_of(
                str(filing_report.failed["from_name"]), "the filing failed",
                str(filing_report.failed["error"]))])
    remaining: list[dict[str, Any]] | None = None
    if (executed_any or filing_report.filed_files or agent_ran
            or (live and filing_report.failed)):
        # The screen again, so HR that was settled reads as AF or WA now,
        # the state the run RECORDS is the one AFTER the actions (the
        # harmonization-prep gate reads it from the log), and a settled
        # action leaves proposed_actions.json. Runs on --live too: files
        # moved, so the first screen no longer describes the survey. A
        # failed live filing also runs it: a verified copy can land
        # before the source is removed, so the disk can differ from the
        # first screen even when zero files were counted as filed. This
        # rebuild point (R4) is the closing read, cached-only like every
        # refresh.
        result, refresh_problem = refresh(result)
        if not doc_check.blocks_mode():
            print()
        if refresh_problem:
            # The disk changed and the re-read could not follow. The
            # closing screen shows the survey as last read, says so, and
            # proposed_actions.json keeps its last honest content rather
            # than being rebuilt from stale rows.
            doc_check.say_warn("the closing screen could not be refreshed: "
                               f"{refresh_problem}. It shows the survey as "
                               "it was last read.")
            remaining = None
        else:
            remaining = build_plan(
                result, contracts, doc_dir,
                doc_check.load_waivers(waivers_path, doc_dir))
        state = doc_check.terminal_report(
            result.manifest, result.rows, result.summary, contracts,
            doc_dir, report_path=None,
            history=_history(_log_home(out_dir, metadata_dir)),
            save_to=out_dir, waivers_path=waivers_path, plan=remaining,
            closing=True)
        if not refresh_problem:
            save_plan_json(out_dir, result, state, remaining)
    recap = ""
    if asked:
        # The promotion offer sits HERE, inside the interactive close,
        # after the closing rebuild and before the recap. The placement
        # is structural consent hygiene: --live and --no-ask make
        # ``asked`` False, so neither ever reaches the offer, and the
        # outcome lands in the session dict the recap reads. The offer
        # fires only when the CLOSING plan is empty and the state is
        # PROCEED, because state_of counts HR rows only and PROCEED
        # alone can coexist with declined proposed actions.
        closing_plan = remaining if remaining is not None else plan
        if not closing_plan and state == "PROCEED":
            offer_promotion(doc_dir, waivers_path, out_dir, confirm,
                            log, session, gld_dir=gld_dir)
        # The session recap: two short blocks after the closing screen
        # and before the summary, built from the session's own outcome
        # records. The chat's run_doc_check composes its own answer
        # from the saved screen and action files, not from this text.
        if getattr(filing_report, "mode", "") == "live":
            session["filed"] = [
                (str(rec.get("from_name") or ""),
                 Path(str(rec.get("to") or "")).name)
                for rec in filing_report.records]
        recap = session_recap(
            session,
            remaining if remaining is not None else plan,
            result.rows,
            doc_check.load_waivers(waivers_path, doc_dir))
        if not doc_check.blocks_mode():
            # CHANGED (2026-10-02, screens build): the vertical screen of
            # harmonization-readiness has no recap. Each action said its
            # outcome when it ran, and the closing of readiness lists
            # what stays open.
            print()
            print(recap)
    audit_entries = build_audit(
        pre_filing.render.audit_entries,
        filing_report,
        live,
        attribution=pre_filing.summary.get("attribution"),
        submitted=submitted,
    )
    return {
        "result": result,
        "filed_rows": pre_filing.rows,
        "filing": filing_report,
        "audit_entries": audit_entries,
        "state": state,
        "asked": asked,
        "live": live,
        "plan": plan,
        "executed": executed,
        "recap": recap,
    }


def _model_bound_files(doc_dir: Path | str, contracts: Any) -> list[Any]:
    """The intake records with a question only the model can answer.

    The same rule the read path uses to build packets, so the classify
    gate's count and the re-read's cost never disagree. The records
    carry name and sha256, which is what ``provider.misses`` keys on.
    """
    manifest = intake_mod.scan(doc_dir, contracts.readme_filename(), contracts)
    return [rec for rec in manifest.files
            if run_read_path.needs_the_model(
                rec.name, readability_mod.rate(rec.path), contracts)]


def session_recap(session: dict[str, Any],
                  plan: list[dict[str, Any]] | None,
                  rows: list[dict[str, Any]],
                  waivers: dict[str, str]) -> str:
    """The closing recap: what the session changed, and what stays open.

    Built from the session's own outcome records, never by diffing
    screens. ``plan`` is the closing plan; its sentences are the open
    proposed actions. A file that needs a person is listed once, with
    its note; a file whose billable yes was declined is named with that
    reason; an action declined this session is named as still open. A
    waived file is settled and is not listed.
    """
    done: list[str] = []
    for source, target in session.get("converted") or []:
        done.append(f"converted {source} to {target}")
    classified = int(session.get("classified") or 0)
    if classified:
        done.append(f"classified {classified} file(s) after the "
                    "billable yes")
    for name in session.get("archived") or []:
        done.append(f"archived {name}")
    for name in session.get("waived") or []:
        done.append(f"waived {name}")
    for source, target in session.get("filed") or []:
        done.append(f"filed {source} as {target}")
    promoted = session.get("promoted")
    if promoted:
        count, target_name = promoted
        done.append(f"copied the settled Doc into {target_name}/Doc "
                    f"({count} file(s), verified)")

    declined = [str(s) for s in session.get("declined") or []]
    pending_classify = [str(n) for n in session.get("pending_classify")
                        or []]
    pending: list[str] = []
    listed: set[str] = set()
    for step in plan or []:
        sentence = str(step.get("sentence") or "")
        if sentence in declined:
            # The declined line below names it; one listing per matter.
            continue
        pending.append(f"proposed: {sentence}")
        listed.add(str(step.get("file") or ""))
    for row in rows or []:
        if row.get("recommended_action") != "needs_human":
            continue
        name = str(row.get("original_filename") or "")
        if not name or name in waivers or name in listed:
            continue
        listed.add(name)
        if name in pending_classify:
            pending.append(f"{name} is not classified yet; the billable "
                           "yes was declined this session.")
            continue
        codes = row.get("blocking_conditions") or []
        if codes:
            note = ", ".join(str(c).replace("_", " ") for c in codes)
        else:
            note = (str(row.get("evidence_summary") or "").strip()
                    or "a person must decide")
        pending.append(f"{name}: {note.rstrip('.')}.")
    for name in pending_classify:
        # The closing rows can miss these when the closing refresh
        # failed; the decline still leaves them open.
        if name not in listed:
            listed.add(name)
            pending.append(f"{name} is not classified yet; the billable "
                           "yes was declined this session.")
    for sentence in declined:
        pending.append(f"declined this session, still open: {sentence}")
    if session.get("promotion_pending"):
        pending.append(str(session["promotion_pending"]))

    lines = ["Done this session:"]
    if done:
        lines += [f"  {item}." for item in done]
    else:
        lines.append("  nothing changed.")
    lines.append("")
    if pending:
        lines.append("Still pending:")
        lines += [f"  {item}" for item in pending]
    else:
        lines.append("Nothing is pending. The doc check is settled.")
    return "\n".join(lines)


def _save_promotion_block(out_dir: Path | str | None,
                          block: dict[str, Any]) -> None:
    """Write the promotion outcome into doc_check_screen.json.

    The block is what run_readiness's pending computation reads, so the
    board can carry "the settled Doc is not yet copied" without hashing
    the target tree itself. Best effort, never fatal: the screen json
    has its own kind of writer, and losing the block must not lose the
    run.
    """
    if not out_dir:
        return
    path = Path(out_dir) / doc_check.SCREEN_FILENAME
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(blob, dict):
        return
    blob["promotion"] = block
    try:
        atomic_json(path, blob)
    except OSError:
        pass


def offer_promotion(doc_dir: Path | str, waivers_path: Path | str | None,
                    out_dir: Path | str | None, confirm: Any, log: Any,
                    session: dict[str, Any],
                    gld_dir: Path | str | None = None) -> None:
    """The one closing offer: copy the settled Doc into the _A_GLD folder.

    Runs only at the interactive close, when the closing plan is empty
    and the state is PROCEED. Discovery is read-only, the copies run
    only after the typed yes, and nothing in the master moves or
    changes. A typed no is logged as a consent decline and the offer
    returns on the next settled run. An answer that never arrives
    (EOF, so a run with no keyboard) is logged as skipped with the
    reason, never as a decline nobody made.
    """
    # The offer exists only for a Doc that sits in a master (_M)
    # folder. run_readiness's doc_dir fallbacks (survey/Doc, */Doc)
    # can hand this run a Doc with no _M parent, and a settled sitting
    # there must close quietly, not warn about a promotion that does
    # not apply.
    _, context = intake_mod.parse_folder_name(
        Path(doc_dir).resolve().parent.name)
    if context != "master":
        return
    waivers = doc_check.load_waivers(waivers_path, doc_dir)
    chosen = Path(gld_dir) if gld_dir else None
    target, problem = doc_check.find_promotion_target(doc_dir, chosen)
    if target is None:
        # The offer is replaced by one plain line naming what was
        # looked for, or which candidates are ambiguous.
        if not doc_check.blocks_mode():
            print()
        doc_check.say_warn(f"the settled Doc was not offered for "
                           f"copying: {problem}")
        _save_promotion_block(out_dir, {"target": None,
                                        "problem": problem})
        return
    manifest = doc_check.promotion_manifest(doc_dir, target, waivers)
    # CHANGED (2026-10-20, exact mirror): the block also counts the files
    # that move to the archive and the files that are replaced. The
    # readiness pending item reads all three counts.
    block: dict[str, Any] = {
        "target": target.name,
        "to_copy": len(manifest.to_copy),
        "to_replace": len(manifest.to_replace),
        "to_archive": len(manifest.to_archive),
        "already_there": len(manifest.already_there),
        "held": len(manifest.held),
        "target_only": len(manifest.target_only),
    }
    if not manifest.outstanding:
        if manifest.already_there:
            if not doc_check.blocks_mode():
                print()
            doc_check.say_skipped(
                f"the settled Doc is already in {target.name}/Doc "
                f"({len(manifest.already_there)} file(s) identical); "
                "nothing to copy.")
        _adaptation_only(doc_dir, manifest, gld_dir, others=False)
        _save_promotion_block(out_dir, dict(block,
                                            outcome="already there"))
        return
    if not doc_check.blocks_mode():
        print()
    for shown, why in manifest.held:
        doc_check.say_warn(f"held, not copied: {shown}: {why}")
    for shown in ([] if doc_check.blocks_mode() else manifest.target_only):
        doc_check.say_skipped(
            f"in the adaptation only, left untouched: {shown}")
    moves = doc_check.promotion_move_lines(manifest)
    for line in ([] if doc_check.blocks_mode() else moves):
        doc_check.say_warn(line)
    try:
        if doc_check.blocks_mode():
            # CHANGED (2026-10-02, screens build): the question in the
            # DOCUMENTS block, with the one prompt form.
            # CHANGED (2026-10-20, exact mirror): the count holds the
            # replaced files too, and the facts name each file that moves
            # to the archive, before the yes.
            view = doc_check.block_view()
            moved = len(manifest.to_archive) + len(manifest.to_replace)
            view.question(
                f"Copy Doc into the adaptation folder? "
                f"{len(manifest.to_copy) + len(manifest.to_replace)} "
                "document(s)."
                + (f" {moved} old file(s) move to the Archive."
                   if moved else "")
                + " The master does not change.",
                [f"{len(manifest.already_there)} already there "
                 "and identical." if manifest.already_there else "",
                 *moves,
                 "Nothing is deleted." if moves else ""])
            answer = view.prompt("Type yes to copy (Enter skips):",
                                 back=False,
                                 why_not="the documents are settled")
            if answer is None:
                raise EOFError
        else:
            print(doc_check.promotion_question(manifest))
            answer = confirm("  Copy them now? (y/n): ")
    except EOFError:
        if log is not None:
            log.record("doc_promotion", outcome="skipped",
                       target=target.name, why="no keyboard")
        session["promotion_pending"] = doc_check.PROMOTION_PENDING_REASON
        _adaptation_only(doc_dir, manifest, gld_dir)
        _save_promotion_block(out_dir, dict(block, outcome="skipped"))
        return
    if not doc_check._yes(answer):
        if log is not None:
            log.record("consent", actor="person", outcome="declined",
                       answer="no",
                       question=doc_check.PROMOTION_QUESTION)
        doc_check.say_skipped("not copied. The offer returns on the "
                              "next settled run.")
        session["promotion_pending"] = doc_check.PROMOTION_PENDING_REASON
        _adaptation_only(doc_dir, manifest, gld_dir)
        _save_promotion_block(out_dir, dict(block, outcome="declined"))
        return
    summary = doc_check.run_promotion(manifest, log=log)
    if doc_check.blocks_mode() and summary["archived"]:
        doc_check.say_done(f"moved {len(summary['archived'])} old file(s) "
                           "to the Archive")
    for record in ([] if doc_check.blocks_mode() else summary["archived"]):
        doc_check.say_done(f"moved {record['shown']} to {record['to']} "
                           f"({record['why']})")
    if doc_check.blocks_mode() and summary["records"]:
        # The vertical screen says the count. The document log keeps each
        # copy with its sha256.
        doc_check.say_done(f"copied {len(summary['records'])}")
    for record in ([] if doc_check.blocks_mode() else summary["records"]):
        shown = doc_check._container_rel(Path(str(record["to"])),
                                         target.parent)
        doc_check.say_done(f"copied {record['from_name']} to {shown} "
                           "(verified)")
    for shown, why in summary["held_now"]:
        doc_check.say_failed(f"{shown}: {why}")
    if summary["held_now"]:
        doc_check.say_warn(
            doc_check.mirror_incomplete_sentence(summary["held_now"]))
        session["promotion_pending"] = doc_check.PROMOTION_PENDING_REASON
    session["promoted"] = (len(summary["records"]), target.name)
    _adaptation_only(doc_dir, manifest, gld_dir)
    # After the run every to_copy file was either copied or held, so
    # to_copy is 0 on this snapshot. The next run recomputes it fresh,
    # which is how a cleared lock brings a held file back.
    _save_promotion_block(out_dir, dict(
        block, outcome="copied", to_copy=0, to_replace=0, to_archive=0,
        copied=len(summary["records"]),
        archived=len(summary["archived"]),
        held=len(summary["held_files"])))


def _adaptation_only(doc_dir: Path | str, manifest: Any,
                     gld_dir: Path | str | None = None, *,
                     others: bool = True) -> None:
    """The files in the adaptation folder only, on the vertical screen.

    CHANGED (2026-10-03, screens build, verifier round 1): the old names
    get one flag after the copy question (BRAINSTORM section 3.3: "The
    copy never deletes, so the closing gets the same item.").
    harmonization-readiness reads the same old names from the disk for its
    closing (doc_check.old_names). Each other file there only keeps its
    dim line when the copy question was asked (``others``). The long
    screen prints its lines before the question, as before, and nothing
    here."""
    if not doc_check.blocks_mode():
        return
    old = doc_check.old_names(doc_dir, Path(gld_dir) if gld_dir else None)
    if old:
        doc_check.say_warn(doc_check.old_names_sentence(len(old)))
    for shown in (manifest.target_only if others else []):
        if shown not in old:
            doc_check.say_skipped(
                f"in the adaptation only, left untouched: {shown}")


def runlog_module() -> Any:
    """The log module, imported late because docreview runs standalone."""
    readiness = Path(__file__).resolve().parents[1] / "readiness"
    if str(readiness) not in sys.path:
        sys.path.insert(0, str(readiness))
    import runlog  # noqa: PLC0415

    return runlog


def _budget_errors() -> tuple[type[BaseException], ...]:
    """The call-budget refusal, when the model adapter is loaded.

    Looked up in ``sys.modules`` like ``classifier_errors``: a fixture
    run never loads ``model_adapter``. The empty tuple matches nothing
    in an except clause, which is the correct behavior for that case.
    """
    model_adapter = sys.modules.get("model_adapter")
    if model_adapter is None:
        return ()
    return (model_adapter.CallBudgetExceeded,)


def _log(out_dir: Path, result: Any, run_id: str | None) -> Any:
    """The document log for this run, or None when it cannot be opened."""
    try:
        survey = getattr(result.manifest, "survey_id", None) or "unknown survey"
        return runlog_module().RunLog(out_dir, "doc", survey, run_id=run_id or None)
    except Exception:
        return None


# The flags of the last _recorded_screen call: {"flags": [...],
# "flag_codes": [...]}. Added 2026-10-27 (check audit). A module dict keeps
# the return shape of _recorded_screen for its callers.
_RECORDED_FLAGS: dict[str, list[str]] = {}


def _recorded_screen(out_dir: Path | str | None,
                     state: str) -> tuple[list[str] | None, int | str]:
    """(why, unfiled) for the run entry, from this run's saved files.

    why is the reasons list of doc_check_screen.json, and unfiled is the
    number of rename actions in proposed_actions.json. A rename action is
    a classified document that this run did not file. Each file counts
    only when its state equals the recorded state, so a file left from an
    earlier screen is never read as this run's. When proposed_actions.json
    does not match, unfiled is "unknown", and the readiness rule does not
    trust it.
    """
    why: list[str] | None = None
    unfiled: int | str = "unknown"
    _RECORDED_FLAGS.clear()
    if not out_dir:
        return why, unfiled
    try:
        screen = json.loads((Path(out_dir) / doc_check.SCREEN_FILENAME)
                            .read_text(encoding="utf-8"))
        if isinstance(screen, dict) and screen.get("state") == state:
            why = [str(item) for item in (screen.get("reasons") or [])]
            # Added 2026-10-27 (check audit): the flags of the screen and
            # their codes, for the run entry (record_run).
            _RECORDED_FLAGS["flags"] = [str(item) for item
                                        in (screen.get("flags") or [])]
            _RECORDED_FLAGS["flag_codes"] = [
                str(item) for item in (screen.get("flag_codes") or [])]
    except (OSError, ValueError):
        pass
    try:
        plan = json.loads((Path(out_dir) / "proposed_actions.json")
                          .read_text(encoding="utf-8"))
        if isinstance(plan, dict) and plan.get("state") == state:
            unfiled = sum(1 for action in (plan.get("actions") or [])
                          if isinstance(action, dict)
                          and action.get("kind") == "rename")
    except (OSError, ValueError):
        pass
    return why, unfiled


def record_run(out_dir: Path, result: Any, state: str, filing: Any,
               doc_dir: Path, run_id: str | None = None,
               metadata_dir: Path | str | None = None,
               filed_rows: list[dict[str, Any]] | None = None) -> None:
    """Everything this doc-review run did, in the document log.

    One entry for the run, one per document filed, one per document left
    for a person, and one when the batch was blocked. Reading a document
    is not an entry: that is the review table's business.
    """
    log = _log(_log_home(out_dir, metadata_dir), result, run_id)
    if log is None:
        return
    # The filed entries carry type and certainty from the rows filing
    # JUDGED; the refreshed result no longer lists a filed file at all.
    by_name = {row.get("original_filename"): row
               for row in (filed_rows if filed_rows is not None
                           else result.rows)}
    # A waived file must not be logged as waiting for a person: the
    # person decided, and the waiver is that decision's record. Logging
    # needs_human anyway would grow the "still waiting" note run after
    # run for a file nobody is waiting on.
    waivers = doc_check.load_waivers(_waivers_file(out_dir, metadata_dir),
                                     doc_dir)
    voided = doc_check.voided_waivers(_waivers_file(out_dir, metadata_dir),
                                      doc_dir)
    summary = result.summary or {}
    # The state is recorded EXACTLY as the closing screen said it. A
    # composite like "BLOCKED, then resolved..." used to be written here,
    # and the harmonization-prep gate, which string-matches "PROCEED",
    # then refused a survey the person had just settled. The story of a
    # resolved halt lives in the blocked/archived/filed entries above it.
    why, unfiled = _recorded_screen(out_dir, state)
    log.record("run", check="Doc check", state=state,
               files=summary.get("total_files"),
               auto=summary.get("auto_file"),
               human=summary.get("needs_human"),
               waived=len(waivers) or None,
               classifier=(summary.get("attribution") or {}).get("model")
               or summary.get("classifier_mode"),
               # The readiness rule reads these three. why is the
               # screen's reasons, unfiled the classified documents this
               # run left unfiled, and waived_files the waivers it applied.
               why=why, unfiled=unfiled, waived_files=sorted(waivers),
               # Added 2026-10-27 (check audit): the flags of the screen,
               # for the readiness record, and their codes, for a step
               # that acts on one, such as the ReadMe offer of prep.
               flags=_RECORDED_FLAGS.get("flags") or None,
               flag_codes=_RECORDED_FLAGS.get("flag_codes") or None)
    for name, reason in sorted(voided.items()):
        # CHANGED (2026-10-27, check audit): the waiver of a changed file
        # died with the old content. It still counts now, and this entry
        # records the flag. The kind name stays for the readers of the
        # log. The owner's rule of 2026-10-17: a record follows its file.
        log.record("waiver_void", file=name,
                   why=WAIVER_CHANGED_WHY, reason=reason)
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


class _PhaseBack(Exception):
    """Back undid an action of an earlier phase: run the phases again."""


def _back_error() -> tuple[type[BaseException], ...]:
    """The exception of the answer "back" in the vertical screen, or none
    when the screen is the long one."""
    if not doc_check.blocks_mode():
        return ()
    return (doc_check.block_module().Back,)


def _auto() -> Any:
    """auto_run of Codes/readiness in a run with --auto, else None. Added
    (2026-11-12, --auto)."""
    if os.environ.get("GLD_AUTO", "").strip() != "1":
        return None
    try:
        readiness = Path(__file__).resolve().parents[1] / "readiness"
        if str(readiness) not in sys.path:
            sys.path.insert(0, str(readiness))
        import auto_run  # noqa: PLC0415

        return auto_run
    except Exception:  # noqa: BLE001 - the keyboard is closed then
        return None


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
                   metadata_dir: Path | str | None = None,
                   findings: list[dict[str, Any]] | None = None
                   ) -> list[str]:
    """The doc-check agent's command line, from inside doc-review.

    The chat reads whatever report folders it is given; here that is this
    run's docreview folder, the survey root, and the metadata folder when
    the pipeline layout provides one. The provider is always "company", the
    World Bank gateway, which is the only model route. Without WB_TEAM_NAME
    the chat stops before it builds a client and says so.

    CHANGED (2026-10-09, agent finding context): ``findings`` are the
    findings that the screen showed before the agent question. Each one
    goes to the chat as --context (context_args). With no findings, the
    command is as before.

    CHANGED (2026-10-29, next steps): the command gives --next-steps. The
    chat prints the next steps that open_agent wrote into
    proposed_actions.json, and the agent starts with the first one.
    """
    readiness = Path(__file__).resolve().parents[1] / "readiness"
    command = [sys.executable, str(readiness / "readiness_chat.py"),
               "--docs", str(out_dir),
               "--doc-dir", str(Path(doc_dir).resolve()),
               "--survey", str(Path(doc_dir).resolve().parent),
               "--provider", "company", "--next-steps"]
    metadata = (Path(metadata_dir) if metadata_dir
                else Path(out_dir).parent / "metadata")
    if metadata.is_dir():
        command += ["--data", str(metadata)]
    return command + context_args(findings or [])


# The most findings that one agent command carries, and the most
# characters of one reason. The findings travel on the command line, and a
# Windows command line holds at most 32,767 characters.
CONTEXT_FINDINGS = 10
CONTEXT_REASON_CHARS = 1000
CONTEXT_CUT_NOTE = "(The review table has the full text.)"
# The finding in words of an action that failed on the screen.
FAILED_WORDS = {"convert": "the conversion failed",
                "archive_duplicate": "the archive failed",
                "move_readme": "the move failed"}


def finding_of(name: str, finding: str, reason: str = "") -> dict[str, str]:
    """One finding for the agent: the file, the finding in words, and the
    reason that the screen showed. The words come from the review rows and
    the screen, never from the person."""
    reason = " ".join(str(reason or "").split())
    if len(reason) > CONTEXT_REASON_CHARS:
        cut = reason[:CONTEXT_REASON_CHARS].rsplit(" ", 1)[0]
        reason = f"{cut} {CONTEXT_CUT_NOTE}"
    return {"file": str(name), "finding": " ".join(str(finding).split()),
            "reason": reason}


def row_finding(row: dict[str, Any]) -> dict[str, str]:
    """The finding of one review row: its codes in words, and its
    evidence, as the notes of the screen show them."""
    codes = doc_check._codes_of(row)
    words = ", ".join(code.replace("_", " ") for code in codes)
    if not words:
        words = ("the classifier was not sure enough to file it"
                 if row.get("certainty") == "review"
                 else "a person has to decide")
    return finding_of(str(row.get("original_filename") or ""), words,
                      str(row.get("evidence_summary") or ""))


def held_findings(result: Any, contracts: Any,
                  waivers: dict[str, str]) -> list[dict[str, str]]:
    """The findings of the rows that the screen holds (BL, then HR), in
    the order of the screen."""
    rows = [row for row in (getattr(result, "rows", None) or [])
            if row.get("original_filename")]
    actions = doc_check.actions_of(rows, contracts, waivers)
    order = {"BL": 0, "HR": 1}
    held = [row for row in rows
            if actions.get(row["original_filename"]) in order]
    held.sort(key=lambda row: (order[actions[row["original_filename"]]],
                               row["original_filename"]))
    return [row_finding(row) for row in held]


def numbered_plan(plan: list[dict[str, Any]]
                  ) -> list[tuple[int, dict[str, Any]]]:
    """Each action of the plan with its number in this run
    (doc_check.action_number)."""
    return [(doc_check.action_number(step), step) for step in plan]


# The finding words of a failed action or a failed filing. A next step for
# one of them says to find out why, and not to decide on the file.
FAILED_FINDINGS = frozenset(FAILED_WORDS.values()) | {
    "the action failed", "the filing failed"}


def open_findings(findings: list[dict[str, str]], doc_dir: Path | str,
                  waivers: dict[str, str]) -> list[dict[str, str]]:
    """The findings that the disk does not show as settled: the file is
    not waived, and it is still in Doc."""
    return [item for item in findings
            if item.get("file") and item["file"] not in waivers
            and doc_check.intake_file(doc_dir, item["file"]) is not None]


def finding_step(finding: dict[str, str]) -> str:
    """The words of one next step for a finding: the file, the finding,
    the first sentence of its reason, and what the person can do."""
    name = finding["file"]
    words = str(finding.get("finding") or "").rstrip(".")
    if words in FAILED_FINDINGS:
        text = f"Find out why {words} for {name}."
    elif words in ("", "a person has to decide"):
        text = f"Decide on {name}."
    else:
        text = f"Decide on {name}: {words}."
    reason = doc_check._first_sentence(str(finding.get("reason") or ""))
    if reason:
        reason = reason[0].upper() + reason[1:]
        text += f" {reason}" + ("" if reason.endswith(".") else ".")
    if YEAR_MISMATCH_CODE.replace("_", " ") in words:
        text += " Waive it, archive it, or ask me to read it."
    return text


def finding_step_number(finding: dict[str, str]) -> int:
    """The step number of one finding in this run (doc_check.finding_number).
    The next steps and the archive question of the year conversation both
    use it, so the file has one number on the screen."""
    return doc_check.finding_number(
        finding["file"], str(finding.get("finding") or "").rstrip("."))


def next_steps(numbered: list[tuple[int, dict[str, Any]]],
               findings: list[dict[str, str]], named: bool
               ) -> list[dict[str, Any]]:
    """The next steps that the doc agent shows when it opens.

    Without ``named``: each open action, with its number and the sentence
    of its question, and then each finding whose file is on no action. With
    ``named``: only the findings, because the agent opens for them. A
    finding takes its number from doc_check.finding_number, the same list
    as the numbers of the actions. It keeps that number for the rest of
    the run, and an action that comes later gets a number after it. Added
    2026-10-29 (next steps).
    """
    steps: list[dict[str, Any]] = []
    covered: set[str] = set()
    if not named:
        for number, step in numbered:
            steps.append({"step": number, "action": number,
                          "text": str(step.get("sentence") or "")})
            covered.add(str(step.get("file") or ""))
            if step.get("kind") == "archive_duplicate":
                # The kept copy of an archive is settled by that archive.
                covered.add(Path(str(step.get("duplicate_of") or "")).name)
    for finding in findings:
        if finding["file"] in covered:
            continue
        number = finding_step_number(finding)
        steps.append({"step": number, "file": finding["file"],
                      "text": finding_step(finding)})
    # An action that came after an earlier opening of the agent has a
    # number after the findings of that opening. The list goes by number,
    # so the person reads the steps in order.
    return sorted(steps, key=lambda item: item["step"])


def context_args(findings: list[dict[str, Any]]) -> list[str]:
    """The --context arguments of the agent command. At most
    CONTEXT_FINDINGS findings go, and one more item counts the rest."""
    given = [item for item in findings
             if item.get("file") and item.get("finding")]
    shown = given[:CONTEXT_FINDINGS]
    args = [f"--context={json.dumps(item)}" for item in shown]
    if len(given) > len(shown):
        more = {"more": len(given) - len(shown)}
        args.append(f"--context={json.dumps(more)}")
    return args


def _history(out_dir: Path | str | None) -> Any:
    """What earlier runs did, or None. Never fatal: a screen that cannot
    read the log still has everything it needs to judge the survey."""
    if not out_dir:
        return None
    try:
        return runlog_module().History(out_dir, "doc")
    except Exception:
        return None


YEAR_MISMATCH_CODE = "document_year_mismatch"
# The why of the log entry of a waiver whose file changed (added
# 2026-10-27, check audit). The waiver still counts.
WAIVER_CHANGED_WHY = ("the file changed after the waiver, and the waiver "
                      "still counts")
DEFAULT_YEAR_REASON = "the person accepted the year difference"


def year_mismatch_rows(rows: list[dict[str, Any]],
                       waivers: dict[str, str],
                       doc_dir: Path | str) -> list[dict[str, Any]]:
    """The rows the year conversation still owes a question.

    Only un-waived rows whose file is the file that the intake takes in
    (doc_check.intake_file): a waived finding is settled, and a row whose
    file moved is not asked.

    CHANGED (2026-10-27, check audit): only a row whose file sits at the
    top of Doc was asked. A file that the intake took from
    Doc/Questionnaires or Doc/Technical had no question and no way to be
    waived on the screen. The owner: "Override that! I'm already telling
    you what to do."
    """
    out = []
    for row in rows:
        if row.get("recommended_action") != "needs_human":
            continue
        if YEAR_MISMATCH_CODE not in (row.get("blocking_conditions") or []):
            continue
        name = str(row.get("original_filename") or "")
        if not name or name in waivers:
            continue
        found = doc_check.intake_file(doc_dir, name)
        if found is None:
            continue
        here = Path(str(row.get("original_path") or "")).resolve()
        if found.resolve() != here:
            continue
        out.append(row)
    return out


def record_screen_waiver(waivers_path: Path | str, doc_dir: Path | str,
                         name: str, reason: str, log: Any = None) -> str:
    """Append one waiver from the doc-check screen. "" or the problem.

    The entry has the exact shape the chat's waive tool writes, so every
    reader (the screen, the chat, the readiness board) accepts it. The
    file is read fresh at write time: the agent may have recorded a
    waiver minutes ago, and rewriting from an older read would silently
    drop that decision. A corrupt waivers.json refuses the write rather
    than reading as empty.

    CHANGED (2026-10-27, check audit): the file had to sit at the top of
    Doc. It is now the file of that name that the intake takes in, also in
    Doc/Questionnaires or Doc/Technical (doc_check.intake_file), and the
    target names its real place.
    """
    from vendored import sha256_file  # noqa: PLC0415

    target = doc_check.intake_file(doc_dir, name)
    if target is None:
        return f"{name} is not in Doc any more"
    shown = (f"{Path(doc_dir).name}/"
             f"{target.relative_to(Path(doc_dir)).as_posix()}")
    reason = " ".join(str(reason).split())
    reason = "".join(ch for ch in reason if ch.isprintable())[:500] \
        or DEFAULT_YEAR_REASON
    path = Path(waivers_path)
    entries: list[Any] = []
    if path.is_file():
        try:
            blob = json.loads(path.read_text(encoding="utf-8"))
            entries = blob.get("waivers")
            if not isinstance(entries, list):
                raise ValueError("waivers is not a list")
        except (ValueError, OSError):
            return ("waivers.json could not be read; fix or remove it "
                    "before recording a new waiver")
    try:
        digest = sha256_file(target)
    except OSError as exc:
        return str(exc)
    entries.append({
        "target": shown,
        "sha256": digest,
        "reason": reason,
        "recorded_via": "doc-check screen",
        "recorded_on": datetime.now(timezone.utc).strftime(
            "%Y-%m-%d %H:%M UTC"),
    })
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(path, {"waivers": entries})
    if log is not None:
        log.record("waived", actor="person", file=shown, why=reason,
                   sha256=digest)
    return ""


def ask_year_questions(rows_of: Any, doc_dir: Path | str,
                       waivers_path: Path | str, confirm: Any,
                       log: Any, spawn_agent: Any) -> bool:
    """The year conversation: one mismatched file, one question.

    A document that states a different year than the survey folder has
    no mechanical fix, so the person decides, file by file: waive it
    (with a reason, recorded), open the agent to investigate, or leave
    it. After an agent detour the closing question offers waive,
    archive, or leave; the archive is confirmed through its own
    sentence and y/n, like every disk action. Every decline is logged.
    Silence and a closed keyboard mean leave. Returns True when
    anything changed on disk or in the waivers.

    CHANGED (2026-10-09, agent finding context): ``spawn_agent`` gets a
    list with the one finding of the file: its name, "document year
    mismatch" and the evidence, the same words as the line on the screen.
    """
    doc_dir = Path(doc_dir)

    def answer_of(prompt: str) -> str:
        try:
            return str(confirm(prompt)).strip().lower()
        except EOFError:
            return ""

    def decline(name: str) -> None:
        if log is not None:
            log.record("consent", actor="person", outcome="declined",
                       answer="no",
                       question=f"year mismatch on {name}"[:120])
        doc_check.say_skipped("skipped.")

    def waive(name: str) -> bool | None:
        """True: recorded. False: declined or failed. None: go back."""
        try:
            reason = str(confirm("  Why is it acceptable? (Enter keeps "
                                 f"'{DEFAULT_YEAR_REASON}'; back returns "
                                 "to the question): ")).strip()
        except EOFError:
            # The keyboard closed mid-question. Silence is never a
            # reason, so nothing is recorded.
            decline(name)
            return False
        if reason.lower() in ("back", "b"):
            # A slip of the key costs nothing: no record, no decline,
            # the question is asked again.
            return None
        problem = record_screen_waiver(waivers_path, doc_dir, name,
                                       reason or DEFAULT_YEAR_REASON, log)
        if problem:
            # The person answered yes and gave a reason; only the write
            # failed. The log must keep the attempt, or the decision
            # vanishes together with the error message.
            if log is not None:
                log.record("not_waived", outcome="failed", actor="person",
                           file=f"{doc_dir.name}/{name}",
                           reason=reason or DEFAULT_YEAR_REASON,
                           why=problem)
            doc_check.say_failed(problem)
            return False
        doc_check.say_done(f"waiver recorded for {name}. If the file "
                           "changes later, the waiver still counts, and a "
                           "flag says that the file changed.")
        return True

    def archive(name: str, finding: dict[str, str]) -> bool:
        # A file at the top of Doc has no known folder, so it goes to the
        # default archive, Doc/Technical/Archive (the owner chose
        # "Doc/Technical/Archive", 2026-10-04). CHANGED (2026-10-27, check
        # audit): a file that the intake took from Doc/Questionnaires or
        # Doc/Technical goes to the Archive of its own folder, and the step
        # names its place. CHANGED (2026-10-30, next steps): the short
        # question of the vertical screen has the step number that the
        # agent showed for the file. Before, it asked "Archive 1?", and 1
        # was the number of another action.
        found = doc_check.intake_file(doc_dir, name)
        step: dict[str, Any] = {"kind": "archive_file", "file": name}
        home = doc_check.DEFAULT_ARCHIVE_HOME
        shown = name
        if found is not None and found.parent != doc_dir:
            home = found.parent.name
            step["location"] = next(
                rel for rel in (doc_check.QUESTIONNAIRES, doc_check.TECHNICAL)
                if Path(rel).name == home)
            shown = f"{home}/{name}"
        step.update({
            "archive_folder": home,
            "why": ("the document's year does not match the survey; "
                    "a person chose to archive it"),
            "sentence": (f"{shown} moves to "
                         f"{doc_check.archive_shown(home)}: the "
                         "document's year does not match the survey.")})
        if not doc_check.ask_action(step, 1, 1, confirm,
                                    number=finding_step_number(finding)):
            decline(name)
            return False
        outcome = doc_check.execute_plan([step], doc_dir, log)
        if outcome.get("failed"):
            doc_check.say_failed(outcome["failed"][0][1])
            return False
        doc_check.say_done(name)
        return True

    def converse(name: str, finding: dict[str, str]) -> bool:
        """One file's whole conversation. True when anything changed.

        A waive that comes back with "back" re-asks the question it
        followed: a slip of the key must cost nothing.
        """
        while True:
            answer = answer_of("  Waive it, open the agent, or leave it? "
                               "(w / a / Enter): ")
            if answer in ("w", "waive"):
                outcome = waive(name)
                if outcome is None:
                    continue
                return bool(outcome)
            if answer in ("a", "agent"):
                spawn_agent([finding])
                fresh = doc_check.load_waivers(waivers_path, doc_dir)
                still = {str(r.get("original_filename"))
                         for r in year_mismatch_rows(rows_of(), fresh,
                                                     doc_dir)}
                if (name not in still
                        or doc_check.intake_file(doc_dir, name) is None):
                    doc_check.say_skipped(f"{name} is settled; no "
                                          "closing question.")
                    return False
                while True:
                    closing = answer_of(f"  Now for {name}: waive it, "
                                        "archive it, or leave it? "
                                        "(w / a / Enter): ")
                    if closing in ("w", "waive"):
                        outcome = waive(name)
                        if outcome is None:
                            continue
                        return bool(outcome)
                    if closing in ("a", "archive"):
                        return archive(name, finding)
                    decline(name)
                    return False
            decline(name)
            return False

    changed = False
    asked: set[str] = set()
    while True:
        waivers = doc_check.load_waivers(waivers_path, doc_dir)
        pending = [row for row in year_mismatch_rows(rows_of(), waivers,
                                                     doc_dir)
                   if str(row.get("original_filename")) not in asked]
        if not pending:
            return changed
        row = pending[0]
        name = str(row.get("original_filename") or "")
        asked.add(name)
        if doc_check.intake_file(doc_dir, name) is None:
            doc_check.say_skipped(f"{name} is not in Doc any more; not "
                                  "asked.")
            continue
        note = str(row.get("evidence_summary") or "").strip()
        line = f"{name}: document year mismatch."
        if note:
            line = f"{line} {note}"
        print()
        print(line)
        changed = converse(name, finding_of(name, "document year mismatch",
                                            note)) or changed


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
        resolvable_codes = {"duplicate_proposed_filename",
                            "target_filename_exists"}
        conditions = set(summary.get("batch_conditions") or [])
        covered = {step["file"] for step in plan
                   if step["kind"] == "archive_duplicate"}
        # A stranded-original offer's keep is the conversion product,
        # which STAYS at the top of Doc after the archive, so it can
        # never cover a collision of its own. Only true duplicate
        # keeps join the covered set.
        # A keep in a Doc subfolder is named "Technical/<name>", and the
        # rows are named by the file name alone.
        covered |= {Path(str(step["duplicate_of"])).name for step in plan
                    if step["kind"] == "archive_duplicate"
                    and not step.get("already_converted")}
        colliding = {row["original_filename"] for row in result.rows
                     if resolvable_codes
                     & set(row.get("blocking_conditions") or [])}
        # A halt is resolvable when archiving settles every file behind
        # it: unfiled twins of each other, and unfiled copies of a file
        # already filed under the very name they want. Same name with
        # DIFFERENT bytes gets no archive step, stays uncovered, and
        # the halt stands.
        resolvable = (conditions <= resolvable_codes
                      and colliding and colliding <= covered)
        if not resolvable:
            plan = [step for step in plan if step["kind"] != "rename"]
    return plan


def save_plan_json(out_dir: Path | str | None, result: Any, state: str,
                   plan: list[dict[str, Any]],
                   steps: list[dict[str, Any]] | None = None) -> None:
    """proposed_actions.json: the numbered offers, for the agent.

    Rewritten by the final screen too, so a settled action leaves the
    list instead of standing as last week's stale offer.

    CHANGED (2026-10-29, next steps): n is the number of the action in
    this run (doc_check.action_number), the number that the person saw. It
    was the place in this list, so a list without a settled action gave
    the next action the number of another one. ``steps`` are the next
    steps of the doc agent, written only just before the agent opens.
    """
    if not out_dir:
        return
    blob: dict[str, Any] = {
        "what": "the actions this run proposes, numbered as the person "
                "sees them; 'do proposed action N' means the action "
                "with n=N in THIS file",
        "survey": result.manifest.survey_id,
        "state": state,
        "actions": [{"n": number, **step}
                    for number, step in numbered_plan(plan)],
    }
    if steps is not None:
        blob["what"] += ("; next_steps is the list that the doc agent "
                         "showed when it opened: a step with an action is "
                         "the action with n equal to the step number, and "
                         "a step with a file is a finding with no proposed "
                         "action")
        blob["next_steps"] = steps
    atomic_json(Path(out_dir) / "proposed_actions.json", blob)


def screen_and_ask(result: Any, contracts: Any, doc_dir: Path | str,
                   ask: bool, default: bool = False,
                   out_dir: Path | str | None = None,
                   metadata_dir: Path | str | None = None,
                   gld_dir: Path | str | None = None) -> bool:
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
    # The year conversation can make the run interactive on its own: a
    # survey whose only finding is a year mismatch has an empty plan and
    # still gets its questions.
    mismatches = year_mismatch_rows(
        result.rows, doc_check.load_waivers(waivers_path, doc_dir),
        doc_dir)
    # The third interactive trigger: a settled survey whose Doc is not
    # yet copied into the harmonized folder. Without it the promotion
    # offer could never return on a survey that opens already settled,
    # because a settled survey has an empty plan and no year questions.
    # Checked only on PROCEED with nothing else open, and read-only.
    promotion_open = False
    if ask and state == "PROCEED" and not plan and not mismatches:
        promotion_open = doc_check.promotion_outstanding(
            doc_dir, doc_check.load_waivers(waivers_path, doc_dir),
            chosen=gld_dir)
    if not ask or not (plan or mismatches or promotion_open):
        return default, state, False, []
    # Nothing is asked yet. run_full asks the agent question first and
    # then each action on its own, so the person can convert the .doc,
    # decline the rename beside it, and have both answers land in the log.
    return default, state, True, plan


def _print_summary(bundle: dict[str, Any], paths: dict[str, Path], live: bool) -> None:
    """The close: what moved, and where the reports are.

    Everything else this block used to print (the classifier banner, the
    intake counts, the halted flag) restates the screen a few lines up,
    and a summary that repeats the report teaches people to skim. The
    per-file lines print only for a NON-interactive run: an interactive
    one already said "done: filed X as Y (verified)" at the moment it
    happened.
    """
    filing_report: filing_mod.FilingReport = bundle["filing"]
    mode = "LIVE" if live else "DRY RUN"
    print(f"=== GLD document-review ({mode}) ===")
    print(f"Survey: {bundle['result'].manifest.survey_id}  "
          f"context: {bundle['result'].manifest.folder_context}")
    interactive = bool(bundle.get("asked"))
    if filing_report.halted:
        print("Filing: NOTHING moved (batch halted).")
    elif live:
        print(f"Filing (live): {len(filing_report.filed_files)} file(s) "
              "renamed and moved.")
        if not interactive:
            for rec in filing_report.records:
                print(f"  filed  {rec['from_name']}  ->  {rec['to']}  (verified)")
        if filing_report.failed:
            print(f"  FAILED {filing_report.failed['from_name']}: "
                  f"{filing_report.failed['error']}")
            if filing_report.not_attempted:
                print("  not attempted (left in place): "
                      + ", ".join(filing_report.not_attempted))
    elif filing_report.records:
        print(f"Filing (dry run): {len(filing_report.records)} intended "
              "move(s), nothing moved.")
        if not interactive:
            for rec in filing_report.records:
                print(f"  would file  {rec['from_name']}  ->  {rec['to']}")
    else:
        print("Filing (dry run): nothing to move.")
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
    parser.add_argument("--gld-dir", default=None,
                        help="The harmonized _A_GLD folder the closing promotion offer "
                             "copies the settled Doc into. Needed only when more than "
                             "one sibling matches; the single match is found on its own.")
    parser.add_argument("--max-model-calls", type=int, default=None,
                        help="Ceiling on billable model calls for this run, enforced at "
                             "the provider's call budget. 0 is legal and means cached "
                             "answers only: a cache miss refuses the run (exit 2) instead "
                             "of calling.")
    args = parser.parse_args(argv)
    if _auto() is not None:
        # A run with --auto has no keyboard: a read gets the end of input.
        _auto().close_keyboard()
    if doc_check.blocks_mode():
        # The vertical screen of harmonization-readiness prints its own
        # lines. Any line of the ui layer prints plainly.
        ui = _ui_or_none()
        if ui is not None:
            ui.force_plain()

    contracts = load_contracts(args.contracts_dir)
    try:
        config = classifier_config_mod.load_classifier_config(args.model_config)
    except classifier_config_mod.ConfigError as exc:
        print(f"ERROR: classifier config: {exc}", file=sys.stderr)
        return 2
    run_read_path.warn_if_responses_ignored(args.responses, config)

    # Conversions are asked inside the session now, as phase 1 of the
    # interactive flow, so every conversion is offered in ONE place and
    # every converted file meets the same classify gate. The pre-read
    # batch offer this block used to make is gone.

    # The screen prints on every path. What changes is whether it then asks:
    # --live is consent given up front, --no-ask refuses to ask at all, and
    # the everyday run shows the screen and waits for a typed yes.
    def decide(result: Any) -> bool:
        # ask carries the promotion offer's whole exclusion list: a
        # --live run consented to filing only, and a --no-ask run has
        # no keyboard, so neither becomes interactive and neither ever
        # reaches the closing promotion offer.
        return screen_and_ask(result, contracts, args.doc_dir,
                              ask=not args.live and not args.no_ask,
                              default=args.live, out_dir=args.out,
                              metadata_dir=args.metadata_dir,
                              gld_dir=args.gld_dir)

    # (the closure above returns the 4-tuple run_full unpacks)

    try:
        bundle = run_full(
            args.doc_dir, args.responses, contracts, args.run_id, args.timestamp,
            live=args.live, config=config, decide_live=decide,
            out_dir=args.out, metadata_dir=args.metadata_dir,
            max_model_calls=args.max_model_calls,
            gld_dir=args.gld_dir,
            offer_readme=not args.live and not args.no_ask,
        )
    except _back_error() as back:
        # CHANGED (2026-10-02, screens build): the person typed back at
        # the first question of doc-review. Nothing moved and nothing is
        # recorded; harmonization-readiness asks its question before
        # again. The answers of the classifier stay in its cache.
        del back
        return doc_check.BACK_EXIT
    except run_read_path.CostGuardExceeded as exc:
        # Before any model call and before any file moved.
        print(f"REFUSED: {exc}", file=sys.stderr)
        _local_screen(args.doc_dir, contracts, f"the cost guard refused the run ({exc})")
        return 2
    except _budget_errors() as exc:
        # The call budget refused a send, before it went out. With
        # --max-model-calls 0 this is the cached-only promise held at
        # the adapter: the survey has a file the cache does not cover.
        # This clause must come before classifier_errors, because the
        # budget error is a ModelCallError too.
        print(f"REFUSED: {exc}", file=sys.stderr)
        _local_screen(args.doc_dir, contracts,
                      f"the call budget refused the run ({exc})")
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
               metadata_dir=args.metadata_dir,
               filed_rows=bundle.get("filed_rows"))
    # The filing report is the truth about what moved, not the flag that was
    # typed: an answer of no turns a --live-less run into a dry run, and the
    # summary has to say what actually happened.
    if not doc_check.blocks_mode():
        # CHANGED (2026-10-02, screens build): the vertical screen of
        # harmonization-readiness has no footer. Its details line names
        # the report folder.
        _print_summary(bundle, paths, live=bundle["filing"].mode == "live")
    # A live per-file failure is a nonzero exit, but only AFTER outputs (audit
    # log + review table) are written, so the failure is never silent.
    if bundle["filing"].failed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
