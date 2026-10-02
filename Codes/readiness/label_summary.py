"""Compact label-check output, with the full file and variable key on disk."""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
import shutil
import sys
import textwrap
from pathlib import Path
from urllib.parse import quote

import ui
from short_paths import durable_text


# The screen shows this much of an error. The summary file keeps all of it.
SCREEN_ERROR_LIMIT = 200

# The two kinds of a variable stored as text, as completeness.text_kind
# names them. This module imports nothing from varprofile, so the words
# and the number rule are copied here. Change the two together. The owner,
# 2026-10-02, asked why the label check said some variables were "text"
# when they are numeric: "Maybe it just means there is no label?". It is a
# note about the storage, not a missing label.
TEXT_KIND_NUMBERS = "numbers_as_text"
TEXT_KIND_CODES = "text_codes"
TEXT_LINE = "Text = variables stored as text. It is a note, not a missing label."
TEXT_KINDS_LINE = ("Text that looks like numbers: destring it. Text codes "
                   "such as M/F: encode them.")
_NUMBER_TEXT = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)")


def text_kind(record: dict) -> str:
    """The kind of one text-stored variable: numbers_as_text or text_codes.

    The record's own text_kind decides. A record without one (a summary
    from before 2026-10-02) is judged by its observed values, as
    completeness.text_kind judges them.
    """
    kind = record.get("text_kind")
    if kind in (TEXT_KIND_NUMBERS, TEXT_KIND_CODES):
        return kind
    texts = [str(value).strip() for value in record.get("observed_values") or []
             if str(value).strip() != ""]
    if texts and all(_NUMBER_TEXT.fullmatch(text) for text in texts):
        return TEXT_KIND_NUMBERS
    return TEXT_KIND_CODES


def _text(value: object) -> str:
    return " ".join(str(value).split())


def _console_safe(text: str) -> str:
    """Text that the current stdout can encode.

    A redirected Windows console encodes cp1252 and raises on a Thai
    character. This view prints outside the prep runner's try, so an
    unprintable character would stop the whole run.
    """
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    return text.encode(encoding, "backslashreplace").decode(encoding)


def _md(value: object) -> str:
    text = _text(value)
    for character in ("\\", "`", "*", "_", "[", "]", "<", ">", "|"):
        text = text.replace(character, "\\" + character)
    return text


def _short(value: str, limit: int = 24) -> str:
    value = _text(value)
    if value.lower().endswith("-records"):
        value = value[:-8]
    if ui._cell_width(value) <= limit:
        return value
    while ui._cell_width(value) > limit - 3:
        value = value[:-1]
    return value + "..."


def _width() -> int:
    console = ui._rich()
    return console.width if console else shutil.get_terminal_size((80, 24)).columns


def _say(text: str) -> None:
    print(textwrap.fill(_console_safe(text), width=max(20, min(80, _width()))),
          flush=True)


def _table(columns: list[str], rows: list[list[str]]) -> None:
    if not rows:
        return
    widths = [max(ui._cell_width(name), *(ui._cell_width(row[i]) for row in rows))
              for i, name in enumerate(columns)]
    if sum(widths) + 2 * len(columns) > min(80, _width()):
        # IDs remain stable when the descriptive name cannot fit beside counts.
        columns = [columns[0], *columns[2:]]
        rows = [[row[0], *row[2:]] for row in rows]
    ui.flat_table(columns, rows,
                  justify={name: "right" for name in columns
                           if name in {"Var", "Cat", "Text", "Sure", "Unsure", "Cache"}})


class LabelSummary:
    """Render existing results only; never reread raw data or call a model."""

    def __init__(self, datasets: list[Path], report_path: Path, survey: str):
        self.report_path = Path(report_path)
        self.survey = survey
        self.checked_at_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.entries = {
            Path(dataset): {"id": f"D{index:02d}", "dataset": Path(dataset)}
            for index, dataset in enumerate(datasets, 1)
        }

    def checked(self, dataset: Path, summary: dict, report_dir: Path,
                recovery_file: Path | None) -> None:
        entry = self.entries[Path(dataset)]
        records = summary.get("variables", [])
        text_codes = lambda r: bool(r.get("needs_encoding") or
                                    r.get("status") == "string_coded")
        entry.update(summary=summary, report_dir=Path(report_dir),
                     recovery_file=recovery_file,
                     variable_gaps=[r for r in records if r.get("needs_variable_label")],
                     category_gaps=[r for r in records if r.get("needs_value_labels")
                                    and not text_codes(r)],
                     text_codes=[r for r in records if text_codes(r)])

    def failed_check(self, dataset: Path, error: str) -> None:
        self.entries[Path(dataset)]["check_error"] = error

    def _check_row(self, entry: dict) -> list[str]:
        identity = [entry["id"], _short(entry["dataset"].stem)]
        if "check_error" in entry:
            return [*identity, "-", "-", "-", "FAIL"]
        if "summary" not in entry:
            return [*identity, "-", "-", "-", "not run"]
        counts = [len(entry[name]) for name in ("variable_gaps", "category_gaps", "text_codes")]
        review = any(counts) or entry["summary"].get("counts", {}).get("unresolved", 0)
        return [*identity, *(str(value) for value in counts), "review" if review else "ok"]

    def show_checks(self) -> None:
        failed = sum("check_error" in entry for entry in self.entries.values())
        checked = sum("summary" in entry and "check_error" not in entry
                      for entry in self.entries.values())
        _say(f"Label check: {len(self.entries)} datasets; {checked} checked; {failed} failed.")
        _table(["ID", "Dataset", "Var", "Cat", "Text", "State"],
               [self._check_row(entry) for entry in self.entries.values()])
        _say("Var = missing variable labels; Cat = variables missing numeric category labels.")
        _say(TEXT_LINE)
        _say(TEXT_KINDS_LINE)
        _say("Counts are variables; columns can overlap. '-' means not checked.")
        _say("This check precedes proposals and label writes; it is not a final gap count.")
        self._save()

    def proposing(self, dataset: Path, index: int, total: int) -> None:
        entry = self.entries[Path(dataset)]
        _say(f"Labels [{index}/{total}] {entry['id']} {_short(Path(dataset).stem)}: checking documents...")

    def proposed(self, dataset: Path, outcome: dict) -> None:
        entry = self.entries[Path(dataset)]
        entry.pop("proposal_error", None)
        entry["proposal"] = outcome
        status = outcome.get("status")
        if status in {"model_call_failed", "model_output_invalid"}:
            errors = outcome.get("errors") or outcome.get("error") or []
            if isinstance(errors, str):
                errors = [errors]
            what = ("The model call failed" if status == "model_call_failed"
                    else "The model answer was invalid")
            # The last error is the newest one: the repair round's message.
            self._say_failure(entry, what, errors[-1] if errors else "no error text")
        self._save(announce=False)

    def failed_proposal(self, dataset: Path, error: str) -> None:
        entry = self.entries[Path(dataset)]
        entry["proposal_error"] = error
        self._say_failure(entry, "The step stopped", error)
        self._save(announce=False)

    def _say_failure(self, entry: dict, what: str, error: object) -> None:
        """One line with the reason, so nobody must open the summary file."""
        reason = _text(error)
        if len(reason) > SCREEN_ERROR_LIMIT:
            reason = (reason[:SCREEN_ERROR_LIMIT].rstrip() +
                      f"... (full text in {self._location()})")
        _say(f"{entry['id']}: label proposals FAILED. {what}: {reason}")

    def _proposal_row(self, entry: dict) -> list[str]:
        identity = [entry["id"], _short(entry["dataset"].stem)]
        if "proposal_error" in entry:
            return [*identity, "FAILED", "-", "-", "-"]
        outcome = entry.get("proposal")
        if outcome is None:
            return [*identity, "not run", "-", "-", "-"]
        status = outcome.get("status")
        result = {"proposals_written": "proposals", "proposals_ready": "proposals",
                  "nothing_found": "none found", "nothing_to_propose": "no eligible gaps",
                  "no_readable_documents": "no readable docs", "model_call_failed": "FAILED",
                  "model_output_invalid": "invalid output"}.get(status, "review status")
        if status not in {"proposals_written", "proposals_ready", "nothing_found", "nothing_to_propose"}:
            return [*identity, result, "-", "-", "-"]
        return [*identity, result, str(len(outcome.get("proposals_sure") or [])),
                str(len(outcome.get("proposals_unsure") or [])), str(outcome.get("cache_hits") or 0)]

    def show_proposals(self) -> None:
        _say("Label proposals by dataset")
        _table(["ID", "Dataset", "Result", "Sure", "Unsure", "Cache"],
               [self._proposal_row(entry) for entry in self.entries.values()])
        _say("Sure/Unsure count variable proposals, not labels written; you accept them next.")
        _say("Cache counts reused answers. 'None found' means no proposal, not no missing labels.")
        _say("Proposals need review; 'sure' is model confidence, not human approval.")
        self._save()

    def _link(self, path: Path) -> str:
        try:
            relative = os.path.relpath(path, self.report_path.parent).replace(os.sep, "/")
        except ValueError:
            # Different Windows drives cannot be expressed as a relative link.
            return _md(path)
        return f"[{_md(Path(path).name)}]({quote(relative, safe='/')})"

    def _report(self) -> str:
        lines = ["# Label summary", "", f"Survey: {_md(self.survey)}", "",
                 f"Checked at (UTC): {self.checked_at_utc}", "",
                 "Summary updated at (UTC): " + datetime.now(timezone.utc).isoformat(timespec="seconds"), "",
                 "The label check runs before the proposals and the label writes. Its counts "
                 "describe that check, not the gaps left after labels are applied. Accepted "
                 "labels go into blank cells of the profile workbook and into "
                 "labels/variable_labels.do, after one typed yes. The agent's "
                 "apply_label_proposals writes accepted labels into the same do-file.", "",
                 "Var and Cat count variables with missing variable and numeric category labels. "
                 "Text counts variables stored as text. It is a note, not a missing label. "
                 "Text that looks like numbers needs destring; text codes such as M/F need "
                 "encode, after a review of their mapping. Columns can overlap. Original "
                 "values are retained.", "",
                 "| ID | Dataset | Var | Cat | Text | State |", "|---|---|---:|---:|---:|---|"]
        for entry in self.entries.values():
            row = self._check_row(entry)
            row[1] = entry["dataset"].name
            lines.append("| " + " | ".join(_md(value) for value in row) + " |")
        lines += ["", "## Proposals", "",
                  "Sure/Unsure count variable proposal entries, not individual label cells. "
                  "Cache counts reused model answers. Model confidence is not human approval. "
                  "'None found' does not mean every label is present. A dash means unmeasured or not run.", "",
                  "| ID | Dataset | Result | Sure | Unsure | Cache |",
                  "|---|---|---|---:|---:|---:|"]
        for entry in self.entries.values():
            row = self._proposal_row(entry)
            row[1] = entry["dataset"].name
            lines.append("| " + " | ".join(_md(value) for value in row) + " |")
        lines += ["", "## File key and details", ""]
        for entry in self.entries.values():
            lines += [f"### {entry['id']}: {_md(entry['dataset'].name)}", ""]
            if "check_error" in entry:
                lines += [f"Check failed: {_md(entry['check_error'])}", ""]
            if "report_dir" in entry:
                lines += ["Detailed check: " + self._link(entry["report_dir"] / "variable_completeness.md"), ""]
            if entry.get("recovery_file"):
                lines += ["Proposed recovery script (not run by this check): " +
                          self._link(Path(entry["recovery_file"])), ""]
            for label, key in (("Missing variable labels", "variable_gaps"),
                               ("Missing numeric category labels", "category_gaps")):
                records = entry.get(key, [])
                if records:
                    lines += [f"{label}: " + ", ".join(_md(r.get("variable", "")) for r in records), ""]
            # The text-stored variables, by kind (a note, not a missing label).
            for label, kind in (("Stored as text, the values look like numbers "
                                 "(destring; a note, not a missing label)",
                                 TEXT_KIND_NUMBERS),
                                ("Stored as text codes such as M/F (encode; a note, "
                                 "not a missing label)", TEXT_KIND_CODES)):
                records = [r for r in entry.get("text_codes", []) if text_kind(r) == kind]
                if records:
                    lines += [f"{label}: " + ", ".join(_md(r.get("variable", "")) for r in records), ""]
            if "proposal_error" in entry:
                lines += [f"Proposal failed: {_md(entry['proposal_error'])}", ""]
            outcome = entry.get("proposal")
            if outcome is not None:
                lines += [f"Proposal status: {_md(outcome.get('status', 'unknown'))}", ""]
                errors = outcome.get("errors") or outcome.get("error") or []
                if isinstance(errors, str):
                    errors = [errors]
                lines += [f"Error: {_md(error)}" for error in errors]
                if errors:
                    lines.append("")
                if "report_dir" in entry and outcome.get("status") != "nothing_to_propose":
                    lines += ["Proposal details: " + self._link(entry["report_dir"] / "document_label_proposals.md"), ""]
        return "\n".join(lines) + "\n"

    def _save(self, *, announce: bool = True) -> None:
        try:
            self.report_path.parent.mkdir(parents=True, exist_ok=True)
            # The summary outlives a drive alias of the prep folder, so it
            # names the durable folder in every path and error it holds.
            self.report_path.write_text(durable_text(self._report()),
                                        encoding="utf-8")
        except OSError as exc:
            _say(f"Warning: could not save label summary: {exc}")
            for entry in self.entries.values():
                _say(f"{entry['id']}: {entry['dataset'].name}")
                for field in ("check_error", "proposal_error"):
                    if field in entry:
                        _say(f"  {entry[field]}")
                outcome = entry.get("proposal") or {}
                errors = outcome.get("errors") or outcome.get("error") or []
                if isinstance(errors, str):
                    errors = [errors]
                for error in errors:
                    _say(f"  {error}")
            return
        if announce:
            _say(f"Full filenames, variable names and details: {self._location()}")

    def _location(self) -> str:
        shown = Path(durable_text(self.report_path))
        return (f"{shown.parent.name}/{shown.name}"
                if shown.parent.name in ("metadata", "harmonization-prep")
                else shown.name)
