"""Step 2.8 - Read-path orchestrator (CLI).

Runs 2.1 -> 2.7 in order over one survey Doc folder and writes the review table
(Markdown + CSV) and the dry-run audit into an ``out/`` directory INSIDE this
module. It MOVES NOTHING: no survey file is written, moved, renamed, or deleted.

This is also where the classifier gets its answers. The provider seam decides
whether they come from the canned fixture file or from a real multimodal model
reading the document; everything downstream of the schema check is identical
either way. Three rules govern the model-bound half:

  * an UNREADABLE file never reaches the provider (classify short-circuits);
  * a file whose content could not be handed over is RECORDED and SKIPPED, not
    sent with empty content;
  * the cost guard counts the model-bound files and refuses the run before the
    first call when there are more than the config allows.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Allow running both as a module and as a script.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from contracts import load_contracts, Contracts, DEFAULT_CONTRACTS_DIR
import classifier_config as classifier_config_mod
import intake as intake_mod
import readability as readability_mod
import handover as handover_mod
import response_provider as provider_mod
import classify as classify_mod
import assemble as assemble_mod
import blocking as blocking_mod
import decide as decide_mod
import review as review_mod
from vendored import atomic_text, atomic_json


MODULE_DIR = Path(__file__).resolve().parent
_NO_NAME_TYPES = {None, "unknown", "unreadable"}


class CostGuardExceeded(RuntimeError):
    """More files would be sent to the model than the config allows.

    Raised BEFORE the first call, so a run that would have overspent costs
    nothing at all.
    """


@dataclass
class ReadPathResult:
    manifest: Any
    rows: list[dict[str, Any]]
    blocking: Any
    render: Any
    summary: dict[str, Any]


def _evidence_summary(result: Any) -> str:
    findings = [str(e.get("finding", "")).strip() for e in getattr(result, "evidence", [])]
    findings = [f for f in findings if f]
    parts: list[str] = []
    if findings:
        parts.append("; ".join(findings))
    if getattr(result, "review_reason", None):
        parts.append(str(result.review_reason))
    return " | ".join(parts)


def check_language(result: Any, contracts: Any) -> None:
    """Keep a language code only when it is on the language list.

    The model names an ISO 639-2 code, and code checks it here, before any
    name is built. A code on the list is kept in its lower-case form. A code
    that is not on the list counts as no language, and the evidence says so,
    so the review table shows why the file has no language suffix.
    """
    given = getattr(result, "language", None)
    if given is None:
        return
    known = contracts.language_code(given)
    if known is not None:
        result.language = known
        return
    result.language = None
    result.evidence = list(getattr(result, "evidence", []) or []) + [{
        "finding": (f"The model gave the language code {given!r}. The code is "
                    "not on the language list, so the file has no language."),
        "decision": "language",
    }]


def _dest_display(bare: str | None) -> str:
    if bare == "Questionnaires":
        return "Doc/Questionnaires"
    if bare == "Technical":
        return "Doc/Technical"
    return ""


def _cost_limit(config: Any) -> int | None:
    """The configured ceiling on model-bound files per run, or None."""
    limit = getattr(getattr(config, "cost", None), "max_files_per_run", None)
    try:
        return int(limit) if limit is not None else None
    except (TypeError, ValueError):
        return None


def check_cost_guard(model_bound: int, config: Any) -> None:
    """Refuse a run that would send more files to the model than allowed.

    Called after readability and BEFORE any packet is built or any call is
    made, so the refusal is free. ``model_bound`` counts files that would
    actually be sent: unreadable files short-circuit before the provider and do
    not count.
    """
    limit = _cost_limit(config)
    if limit is None or model_bound <= limit:
        return
    raise CostGuardExceeded(
        f"cost guard: {model_bound} files would be sent to the model, but "
        f"cost.max_files_per_run is {limit}. Nothing was sent. Raise the limit "
        "in the model config, or split the folder into smaller runs."
    )


def needs_the_model(file_name: str, status: str, contracts: Any) -> bool:
    """Whether this file has a question only the model can answer.

    ONE function, used both to build the packets and to count what the run
    will cost. They used to be two separate conditions, and they drifted:
    the count said four documents and the ReadMe among them was sent, paid
    for, and its answer thrown away unread.

    Two files never need the model. An unreadable file carries nothing to
    read. The provenance ReadMe is identified by its one fixed name, is
    never renamed, and always belongs in Doc/Technical, so classify.py
    answers it directly and would discard whatever the model said.
    """
    if contracts.is_unreadable_status(status):
        return False
    return file_name != contracts.readme_filename()


def build_packets(
    manifest: Any,
    readability_by_file: dict[str, str],
    contracts: Contracts,
    config: Any,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Build one content packet per model-bound file.

    Returns ``(packets, skipped)``. ``skipped`` maps a file name to the reason
    its content could not be handed over; those files are recorded and never
    sent. Unreadable files are absent from both: they short-circuit in classify
    before the provider is ever asked.
    """
    packets: dict[str, Any] = {}
    skipped: dict[str, str] = {}
    for rec in manifest.files:
        status = readability_by_file[rec.name]
        if not needs_the_model(rec.name, status, contracts):
            continue
        packet = handover_mod.build_packet(
            rec,
            status,
            survey_id=manifest.survey_id,
            folder_context=manifest.folder_context,
            config=config,
            survey_identifier_determined=manifest.survey_identifier_ok,
        )
        if not packet.get("buildable"):
            skipped[rec.name] = (
                packet.get("unbuildable_reason") or "no document content could be built"
            )
            continue
        packets[rec.name] = packet
    return packets, skipped


def run_read_path(
    doc_dir: Path | str,
    responses_path: Path | str | None,
    contracts: Contracts,
    run_id: str,
    timestamp: str,
    config: Any = None,
    provider: Any = None,
    cached_only: bool | None = None,
    max_model_calls: int | None = None,
) -> ReadPathResult:
    """Run 2.1 -> 2.7 over one Doc folder.

    ``responses_path`` is the fixture source and is used exactly as before.
    ``config`` is a ``classifier_config.ClassifierConfig``; when it is None the
    committed fixture-mode default is used, so an existing call site keeps its
    behaviour. ``provider`` overrides the provider factory (test injection, and
    the one-provider-per-session pattern: a session builds it once and threads
    the same object through every read).

    ``cached_only`` sets the provider's cached-only mode for this read: True
    serves memory and disk and never calls, False allows calls, and None (the
    default) leaves the provider's own mode alone. A cached-only read skips
    ``check_cost_guard`` because nothing is sent, and every cache miss becomes
    a first-class per-file skip (see ``classify.pending_result``), never a
    model call.

    ``max_model_calls`` overrides the cost-guard ceiling on the provider's
    shared CallBudget. 0 is legal and enforces cached-only at the adapter:
    a surprise send raises. It must reach the provider before its first call.
    """
    manifest = intake_mod.scan(doc_dir, contracts.readme_filename(), contracts)
    if config is None:
        config = classifier_config_mod.default_config()
    if provider is None:
        provider = provider_mod.coerce_provider(
            responses_path if responses_path is not None else getattr(config, "responses_path"),
            config,
            contracts,
        )
    if cached_only is not None and hasattr(provider, "cached_only"):
        provider.cached_only = bool(cached_only)
    if max_model_calls is not None and hasattr(provider, "max_model_calls"):
        provider.max_model_calls = int(max_model_calls)
    # The provider's resulting mode is the truth, whether it was set here or
    # by the caller that built the provider.
    effective_cached_only = bool(getattr(provider, "cached_only", False))
    survey_id = manifest.survey_id

    # 2.2 readability, for every intake file, before anything is sent anywhere.
    # explain gives the same status as rate, and the reason with it, in one
    # read of the file. An unreadable file carries the reason into its
    # evidence, so the review table and the screen say why it was not read.
    readability_by_file: dict[str, str] = {}
    readability_reason_by_file: dict[str, str] = {}
    for rec in manifest.files:
        status, reason = readability_mod.explain(rec.path)
        readability_by_file[rec.name] = status
        readability_reason_by_file[rec.name] = reason

    # 2.2c handover: only a model-backed provider needs document content, so a
    # fixture run builds no packets and reads no document bytes.
    packets: dict[str, Any] = {}
    skipped: dict[str, str] = {}
    pending_names: set[str] = set()
    if getattr(provider, "wants_packets", False):
        model_bound = sum(
            1 for rec in manifest.files
            if needs_the_model(rec.name, readability_by_file[rec.name], contracts)
        )
        # Before the first packet and the first call: a run that would overspend
        # is refused for free. A cached-only read sends nothing, so the guard
        # would refuse a run that costs nothing; it is skipped.
        if not effective_cached_only:
            check_cost_guard(model_bound, config)
        packets, skipped = build_packets(manifest, readability_by_file, contracts, config)
        # Resolve every answer up front, so every answer is in before the
        # blocking conditions are evaluated. CHANGED (2026-10-28, stale
        # texts): this said that a single schema failure halts the whole
        # batch. A schema failure sends only its own file to a person now.
        provider.prefetch(list(packets.values()))
        if effective_cached_only and hasattr(provider, "misses"):
            # The provider is the one counting authority: memory and disk are
            # both consulted. A miss becomes a first-class per-file skip and
            # is not counted as sent.
            pending_names = set(provider.misses(list(packets.values())))
            for name in sorted(pending_names):
                skipped[name] = classify_mod.NOT_YET_CLASSIFIED
                packets.pop(name, None)

    # 2.3 classify
    classify_results: dict[str, Any] = {}
    for rec in manifest.files:
        status = readability_by_file[rec.name]
        if rec.name in pending_names:
            classify_results[rec.name] = classify_mod.pending_result(rec.name, status)
            continue
        if rec.name in skipped:
            classify_results[rec.name] = classify_mod.skipped_result(
                rec.name, status, skipped[rec.name]
            )
            continue
        classify_results[rec.name] = classify_mod.classify(
            rec.name, status, provider, contracts, packet=packets.get(rec.name),
            readability_reason=readability_reason_by_file[rec.name],
        )
        check_language(classify_results[rec.name], contracts)

    # 2.4 build names for classifiable files
    proposed_entries: list[dict[str, Any]] = []
    destinations: dict[str, str | None] = {}
    readme_files: list[str] = []
    aligned_by_file: dict[str, bool] = {}
    for rec in manifest.files:
        result = classify_results[rec.name]
        # The taxonomy hands the `other` hatch its folder choice; deterministic
        # code applies the declared fallback when the model could not tell.
        destinations[rec.name] = assemble_mod.resolve_destination(
            result.type_code, result.destination, contracts
        )
        # The ReadMe is never renamed and always belongs in Doc/Technical.
        # It is settled here rather than named like every other document,
        # which would give it a prefix and a number.
        if rec.name == contracts.readme_filename():
            destinations[rec.name] = "Technical"
            readme_files.append(rec.name)
            continue
        buildable = (
            survey_id is not None
            and not result.unreadable
            and result.schema_valid
            and result.type_code not in _NO_NAME_TYPES
            and contracts.has_prefix(result.type_code)
        )
        if not buildable:
            continue
        parts = {
            "type_code": result.type_code,
            "descriptor": result.descriptor,
            "language": result.language,
            "classification_version": result.classification_version,
            "ext": rec.ext,
        }
        # A name that already follows the GFFS for its CLASSIFIED type is
        # kept, never rebuilt. A name that aligns in shape but for the wrong
        # type is built as before.
        aligned = assemble_mod.name_already_aligned(
            rec.name,
            survey_id,
            result.type_code,
            result.classification_version,
            rec.ext,
            contracts,
        )
        aligned_by_file[rec.name] = aligned
        if aligned:
            name = rec.name
        else:
            # The name is built with no language suffix. resolve_batch adds
            # the suffix only when two or more language versions of the
            # document exist. The hint is_language_suffix_required of the
            # model alone adds none, because a document with one language
            # version takes no suffix under the naming convention.
            name = assemble_mod.build_name(survey_id, parts, contracts, ext=rec.ext)
        proposed_entries.append({
            "file_name": rec.name,
            "type_code": result.type_code,
            "name": name,
            "survey_id": survey_id,
            "ext": rec.ext,
            "language": result.language,
            "parts": parts,
            "name_already_aligned": aligned,
            # For collision resolution: two files that want one name and
            # hold different bytes are different documents, and the batch
            # can tell them apart instead of sending them to a person as a
            # collision.
            "sha256": rec.sha256,
        })

    # subfolder_files carries what is already filed, so Other-## numbering
    # continues the sequence instead of restarting at 01 and colliding with it.
    batch_out = assemble_mod.resolve_batch(
        proposed_entries, contracts, existing_names=manifest.subfolder_files
    )
    final_names_built = batch_out["final_names"]
    # The ReadMe keeps its own name, so it never passes through build_name
    # or the collision numbering.
    for readme_name in readme_files:
        final_names_built[readme_name] = readme_name
    collisions = batch_out["collisions"]

    # full final_names + checks over every intake file
    final_names: dict[str, str | None] = {}
    checks: dict[str, Any] = {}
    for rec in manifest.files:
        final = final_names_built.get(rec.name)
        final_names[rec.name] = final
        if rec.name in readme_files:
            # The ReadMe is the one file the GFFS contract exempts from the
            # naming pattern: "never renamed and never prefixed". Running
            # the pattern check on it would fail it for being exactly what
            # the contract requires, and a failed check means needs_human,
            # so it would sit at the top of Doc forever.
            checks[rec.name] = assemble_mod.CheckResult(
                well_formed=True, ext_preserved=True, destination_allowed=True)
            continue
        if final is not None:
            checks[rec.name] = assemble_mod.check_name(
                final, destinations.get(rec.name), rec.ext, contracts
            )
        else:
            checks[rec.name] = None

    proposed = {
        "final_names": final_names,
        "destinations": destinations,
        "collisions": collisions,
        "checks": checks,
        "name_already_aligned": aligned_by_file,
    }

    # 2.5 blocking
    blocking_result = blocking_mod.evaluate(manifest, classify_results, proposed, contracts)

    # 2.6 decision gate + build rows
    rows: list[dict[str, Any]] = []
    by_hash = {rec.name: rec for rec in manifest.files}
    for rec in manifest.files:
        result = classify_results[rec.name]
        per_file_block = blocking_result.per_file.get(rec.name, [])
        # The gate needs the type as well as the certainty: the taxonomy prices
        # each type's risk, and that price sets the certainty bar for filing.
        action = decide_mod.decide(
            checks[rec.name],
            per_file_block,
            result.certainty,
            result.type_code,
            contracts,
        )
        rows.append({
            # review-table display columns
            "original_filename": rec.name,
            "proposed_filename": final_names.get(rec.name) or "",
            "type": result.type_code,
            # The RESOLVED destination, not the raw model field: for an `other`
            # file the taxonomy fallback has already been applied, and this is
            # the folder the filing step will actually write into.
            "destination": _dest_display(destinations.get(rec.name)),
            "certainty": result.certainty,
            "uncertain_fields": result.uncertain_fields,
            "readability_status": readability_by_file[rec.name],
            "blocking_conditions": per_file_block,
            "recommended_action": action,
            "evidence_summary": _evidence_summary(result),
            # audit-only fields
            "survey_id": survey_id,
            "folder_context": manifest.folder_context,
            "original_path": rec.path,
            "file_hash": rec.sha256,
            # Where intake found the file: "Doc", or the subfolder a
            # non-conforming file was taken from. The screen and the
            # action plan read it; the review table and the audit ignore
            # unknown keys, so existing outputs are untouched.
            "location": rec.location,
            # seam fields, never rendered into the review table or the audit:
            # the deterministic check result (decide.apply_waiver_coverage
            # re-runs the decision from it), the kept-name flag, and any
            # suppressed blocking codes with the reason.
            "check_result": checks[rec.name],
            "name_already_aligned": aligned_by_file.get(rec.name, False),
            "suppressed_blocking": blocking_result.suppressed_per_file.get(rec.name, []),
            # Added 2026-10-27 (check audit): the codes of this file whose
            # contract action is flag, and the year the document states.
            # They hold no file. The screen and the doc record show them.
            "flags": blocking_result.flags_per_file.get(rec.name, []),
            "document_year_stated": getattr(result, "document_year_stated",
                                            None),
        })

    # 2.7 render (+ optional batch-stop audit entry)
    batch_stop = None
    if blocking_result.halt:
        trigger_file = ""
        trigger_path = ""
        block_batch_codes = [
            c for c in blocking_result.batch
            if contracts.blocking_action(c) == "block_batch"
        ]
        for code in block_batch_codes:
            triggers = blocking_result.batch_triggers.get(code, [])
            for t in triggers:
                if t in by_hash:
                    trigger_file = t
                    trigger_path = by_hash[t].path
                    break
            if trigger_file:
                break
        batch_stop = {
            "codes": blocking_result.batch,
            "trigger_file": trigger_file,
            "trigger_path": trigger_path,
            "survey_id": survey_id,
            "folder_context": manifest.folder_context,
            "review_reason": "Batch halted: " + ", ".join(block_batch_codes),
        }

    render_result = review_mod.render(rows, contracts, run_id, timestamp, batch_stop=batch_stop)

    # A LIVE run stamps the classifier provenance onto every audit entry, beside
    # the contract versions: which model, which prompt, which pages. Without it
    # a run that cost money leaves no record of what produced its answers.
    # A fixture run stamps nothing, so its dry-run artifacts stay byte-identical
    # to what they were before the model seam existed - which is the regression
    # pin the whole build is checked against.
    attribution = config.attribution() if hasattr(config, "attribution") else {}
    if getattr(config, "mode", None) == "live":
        for entry in render_result.audit_entries:
            entry["classifier"] = dict(attribution)

    auto = sum(1 for r in rows if r["recommended_action"] == "auto_file")
    needs = sum(1 for r in rows if r["recommended_action"] == "needs_human")
    summary = {
        "total_files": len(rows),
        "auto_file": auto,
        "needs_human": needs,
        "halted": blocking_result.halt,
        "batch_conditions": blocking_result.batch,
        # Added 2026-10-27 (check audit): the batch codes whose contract
        # action is flag, for example readme_missing.
        "batch_flags": blocking_result.flags,
        # Classifier provenance: what answered, and what never got asked.
        "classifier_mode": getattr(config, "mode", None),
        "attribution": attribution,
        "cached_only": effective_cached_only,
        "files_sent_to_model": len(packets),
        "skipped_before_classifier": dict(sorted(skipped.items())),
        "provider_telemetry": (
            provider.telemetry() if hasattr(provider, "telemetry") else {}
        ),
    }

    return ReadPathResult(
        manifest=manifest,
        rows=rows,
        blocking=blocking_result,
        render=render_result,
        summary=summary,
    )


def _write_outputs(result: ReadPathResult, out_dir: Path, run_id: str) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "review_table.md"
    csv_path = out_dir / "review_table.csv"
    log_path = out_dir / f"doc_actions_{run_id}.log"
    atomic_text(md_path, result.render.markdown)
    atomic_text(csv_path, result.render.csv)
    atomic_json(log_path, result.render.audit_entries)
    return {"markdown": md_path, "csv": csv_path, "audit": log_path}


def print_classifier_banner(summary: dict[str, Any]) -> None:
    """Say plainly which classifier answered and what it never saw."""
    attribution = summary.get("attribution") or {}
    mode = summary.get("classifier_mode") or attribution.get("mode") or "fixture"
    if mode == "live":
        print(
            f"Classifier: LIVE model {attribution.get('model_id')} "
            f"(prompt {attribution.get('prompt_version')}, "
            f"pages {attribution.get('page_policy')}, "
            f"effort {attribution.get('effort')})"
        )
        print(f"  files sent to the model: {summary.get('files_sent_to_model', 0)}")
    else:
        print("Classifier: fixture (canned answers, no model call)")
    skipped = summary.get("skipped_before_classifier") or {}
    if skipped:
        print(f"  skipped before the classifier ({len(skipped)}), routed to a human:")
        for name, reason in skipped.items():
            print(f"    {name}: {reason}")


def _print_summary(result: ReadPathResult, paths: dict[str, Path]) -> None:
    s = result.summary
    print("=== GLD document-review READ PATH (dry run) ===")
    print(f"Survey: {result.manifest.survey_id}  context: {result.manifest.folder_context}")
    print_classifier_banner(s)
    print(f"Intake files: {s['total_files']}")
    print(f"  auto_file   : {s['auto_file']}")
    print(f"  needs_human : {s['needs_human']}")
    print(f"Batch halted: {s['halted']}")
    if s["batch_conditions"]:
        print(f"  batch conditions: {', '.join(s['batch_conditions'])}")
    print(f"Review table (md) : {paths['markdown']}")
    print(f"Review table (csv): {paths['csv']}")
    print(f"Dry-run audit     : {paths['audit']}")


def warn_if_responses_ignored(responses: str | None, config: Any) -> None:
    """Say out loud that --responses does nothing in live mode.

    The provider factory ignores it deliberately (a live run must never be able
    to reach the canned answers), but an operator who passed both should not
    have to infer that from the absence of an effect.
    """
    if responses and getattr(config, "mode", None) == "live":
        print(
            f"NOTE: --responses {responses} is ignored in live mode; the model "
            "answers every readable file.",
            file=sys.stderr,
        )


def classifier_errors() -> tuple[type[BaseException], ...]:
    """The provider/model failures a CLI reports plainly instead of traceback.

    ``model_adapter`` is looked up in ``sys.modules`` rather than imported: a
    fixture run never loads it, and a live run always has by the time anything
    it raises can reach here.
    """
    errors: list[type[BaseException]] = [provider_mod.ProviderError]
    model_adapter = sys.modules.get("model_adapter")
    if model_adapter is not None:
        errors.append(model_adapter.ModelCallError)
    return tuple(errors)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GLD document-review read path (dry run).")
    parser.add_argument("--doc-dir", required=True, help="Path to a survey Doc folder.")
    parser.add_argument("--responses", default=None,
                        help="Path to responses.json (fixture mode). Ignored in live mode.")
    parser.add_argument("--model-config", default=None,
                        help="Path to a classifier config YAML. Omitted means the committed "
                             "fixture-mode default, which never calls a model.")
    parser.add_argument("--contracts-dir", default=str(DEFAULT_CONTRACTS_DIR),
                        help="Path to the frozen contracts (Environment Prepping).")
    parser.add_argument("--out", default=str(MODULE_DIR / "out"),
                        help="Output directory (inside the module; never the survey folder).")
    parser.add_argument("--run-id", default="RUN_LOCAL", help="Injected run id (deterministic).")
    parser.add_argument("--timestamp", default="1970-01-01T00:00:00Z",
                        help="Injected ISO timestamp (deterministic).")
    args = parser.parse_args(argv)

    contracts = load_contracts(args.contracts_dir)
    try:
        config = classifier_config_mod.load_classifier_config(args.model_config)
    except classifier_config_mod.ConfigError as exc:
        print(f"ERROR: classifier config: {exc}", file=sys.stderr)
        return 2
    warn_if_responses_ignored(args.responses, config)
    try:
        result = run_read_path(
            args.doc_dir, args.responses, contracts, args.run_id, args.timestamp,
            config=config,
        )
    except CostGuardExceeded as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    except classifier_errors() as exc:
        # No review table is written: a partial classification is not a result.
        print(f"ERROR: the classifier failed; nothing was written: {exc}", file=sys.stderr)
        return 3
    paths = _write_outputs(result, Path(args.out), args.run_id)
    _print_summary(result, paths)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
