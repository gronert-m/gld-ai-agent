"""Finish a reviewed survey: draft, logged Stata checks, repairs, publish."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

import export_do
import export_verify
import session_limits


def run(survey: Path, screen, *, stata_exe: str | None = None,
        runner_factory=None) -> int:
    """Retain every attempt and publish only exact verified candidate bytes."""
    root = None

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
        report = export_verify.verify_export(result, stata_exe=stata_exe,
                                             before_stata=before_stata)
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
        screen.dim("Local Stata checks are free. If code needs repair, the agent may "
                   f"use up to {session_limits.MAX_EXPORT_REQUESTS} billable requests and save up to "
                   f"{session_limits.MAX_EXPORT_REPAIRS} repair drafts.")
        report = verify(result)
        if report.get("status") == "failed":
            diagnostic = report.get("repair") or {}
            codes = ", ".join(f"r({code})" for code in diagnostic.get("r_codes", []))
            block = diagnostic.get("block")
            if codes or block:
                screen.line(f"Stata error: {codes or 'output comparison failed'}; "
                            f"last checked block: {block or 'see the log'}.")
        if (report.get("status") != "passed" and report.get("repairable")
                and result.status == "ready_for_verification"):
            import export_repair
            screen.line("Stata found a problem. The agent is checking where it stopped…")
            event("repair_started")
            session = export_repair.RepairSession(result, report, verify=verify,
                        say=screen.line, runner_factory=runner_factory)
            result, report = session.run()
            event("repair_finished", status=report.get("status"),
                  repairs=session.repairs, reason=session.stop_reason)
            if not session.audit_complete:
                screen.mark("flag", session.stop_reason, whole=True)
                screen.dim("The verified draft stays in Work because its repair request log is incomplete.")
                return 2
            if session.stop_reason and report.get("status") != "passed":
                screen.mark("flag", session.stop_reason, whole=True)
        screen.line(f"Report: {result.report_path}")
        if report.get("status") != "passed":
            screen.mark("flag", report.get("reason") or "The do-file is not verified.", whole=True)
            screen.dim("All drafts and logs are kept in Work. Nothing was copied to Programs.")
            event("needs_attention", candidate=str(result.path))
            return 2
        if result.status != "ready_for_verification":
            screen.mark("flag", "Stata checks passed, but variables still need review. "
                        "The draft stays in Work; see the report.", whole=True)
            event("pending_review", candidate=str(result.path))
            return 2
        screen.line("Stata checks passed. The assembly and approved variable values match.")
        screen.line("Saving in Programs folder…")
        published = export_verify.publish_export(result)
        event("published", path=str(published))
        screen.line(f"Do-file ready: {published}")
        return 0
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
