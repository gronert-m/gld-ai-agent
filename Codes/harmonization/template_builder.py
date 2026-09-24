"""The writer for the GLD template do-file of design note step 7.

The writer assembles the approved card blocks into one do-file, in
the stable template order that review.template_places defines. A card
that is not approved contributes a withheld comment inside its
markers, so the file is honest about holes.

The boundary: the harmonization engine itself saves nothing, but this
do-file is the deliverable the person runs in Stata. The module
writes the file to disk; the run of the file is the person's act. The
module never runs Stata.

The text is deterministic. No clock and no random value enters it.
The generated-from line carries the newest approval stamp among the
cards, so two builds on the same cards give byte-identical text.

The persisted text stays free of raw data values by construction: it
carries the card blocks and metadata only, never a data value beyond
what a block's own code states. Every persisted path goes through the
durable-path helper, so no drive alias appears.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import execution_context  # noqa: E402
import revisions  # noqa: E402


def _review():
    """The review module under its unique name. The plain name
    "review" belongs to Codes/docreview in a shared test process, so
    the loop loads by its file path, as simulate.py does."""
    import importlib.util  # noqa: PLC0415

    name = "harmonization_review"
    module = sys.modules.get(name)
    if module is None:
        spec = importlib.util.spec_from_file_location(
            name, HERE / "review.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return module


def _state(card: dict) -> str:
    return str((card.get("review") or {}).get("state") or "pending")


def _durable(path: Path) -> str:
    return execution_context._durable_text(path)


def _is_generated_template(path: Path, survey_name: str) -> bool:
    """Whether an explicit output is recognizably owned by this writer.

    A failed validation may retire an earlier generated template, but an
    arbitrary ``--out`` path can already hold a person's code.  Only the
    writer's exact opening marker, survey-specific header and stage marker
    establish ownership of an explicit target.
    """
    if path.is_symlink() or not path.is_file():
        return False
    try:
        with path.open("r", encoding="utf-8") as stream:
            first = [stream.readline().rstrip("\r\n") for _ in range(4)]
    except (OSError, UnicodeError):
        return False
    return (first[0] == "*" + "-" * 68
            and first[1] == f"* GLD template do-file: {survey_name}"
            and first[2] == "* stage: harmonization")


def _note_lines(card: dict) -> list[str]:
    """The note comment texts: the agent flags and the checker flags.
    They are prose, value-free."""
    notes = [f"{f.get('about')}: {f.get('reason')}"
             for f in card.get("agent_flags") or []]
    for flag in (card.get("checker") or {}).get("flags") or []:
        kind = str(flag.get("kind") or "flag")
        notes.append(f"FLAG ({kind}): {flag.get('text')}")
    return notes


def _block_lines(card: dict) -> list[str]:
    """One variable's block inside the GLD markers."""
    variable = card["variable"]
    lines: list[str] = []
    notes = _note_lines(card)
    if notes:
        lines.append(f"/* <_{variable}_note> " + "; ".join(notes)
                     + f" </_{variable}_note> */")
    lines.append(f"*<_{variable}_>")
    if _state(card) == "approved":
        block = str((card.get("logic") or {}).get("stata_block") or "")
        lines += block.splitlines() or [""]
    else:
        lines.append(f"* {variable} is not approved yet "
                     f"(state: {_state(card)}); the block is withheld.")
    lines.append(f"*</_{variable}_>")
    return lines


def _validate_binding_cards(survey: Path, cards: list[dict]) -> None:
    """Recheck each approved card that was made under a binding contract.

    Cards made before contracts existed remain renderable.  Once either half
    of the binding receipt exists, however, the pair must be complete and the
    current GLD page must still compile to the recorded contract.
    """
    approved = [card for card in cards if _state(card) == "approved"]
    for card in approved:
        receipt = (card.get("provenance") or {}).get("input_revision")
        knowledge = (receipt.get("gld_knowledge")
                     if isinstance(receipt, dict) else None)
        validation = card.get("contract_validation")
        if knowledge is None and validation is None:
            continue
        execution_context.validate_receipt(
            receipt, survey, upstream=approved,
            contract_validation=validation)


def _render_do(survey: Path, cards_dir: Path, cards: list[dict]) -> str:
    """Render one already loaded and validated card set."""
    paths = execution_context.default_paths(survey)
    review = _review()
    places = review.template_places(cards)
    ordered = sorted(cards,
                     key=lambda c: places[c["variable"]]["card"])
    approved = [c for c in ordered if _state(c) == "approved"]
    withheld = [c for c in ordered if _state(c) != "approved"]
    work_harm = Path(cards_dir).parent
    prep = Path(paths["assembled"]).parent.parent
    stamps = [str((c.get("review") or {}).get("approved_at") or "")
              for c in approved]
    newest = max((s for s in stamps if s), default=None)
    lines = [
        "*" + "-" * 68,
        f"* GLD template do-file: {survey.name}",
        "* stage: harmonization",
        f"* cards: {len(approved)} approved, {len(withheld)} withheld",
    ]
    if newest:
        lines.append("* generated from the newest approval stamp: "
                     + newest)
    lines += [
        "*" + "-" * 68,
        "",
        f'local path_prep "{_durable(prep)}"',
        f'local path_work "{_durable(work_harm)}"',
        "",
        'use "`path_prep\'/assembly/assembled.dta", clear',
        "",
    ]
    for card in ordered:
        lines += _block_lines(card)
        lines.append("")
    lines.append("* Keep the GLD variables in template order. A "
                 "withheld variable is absent")
    lines.append("* from the data, so the keep line lists only the "
                 "approved variables.")
    if approved:
        lines.append("keep "
                     + " ".join(c["variable"] for c in approved))
    else:
        lines.append("* no variable is approved yet, so there is "
                     "nothing to keep.")
    lines += [
        "",
        f'save "`path_work\'/{survey.name}_ALL.dta", replace',
        "",
    ]
    return "\n".join(lines)


def build_do(survey_dir: Path | str, *,
             cards_dir: Path | str | None = None) -> str:
    """The whole GLD template do-file as one deterministic text."""
    survey = Path(survey_dir)
    paths = execution_context.default_paths(survey)
    if cards_dir is None:
        cards_dir = paths["cards_dir"]
    cards_dir = Path(cards_dir)
    cards = revisions.load_current(cards_dir)
    _validate_binding_cards(survey, cards)
    return _render_do(survey, cards_dir, cards)


def write_do(survey_dir: Path | str, out_path: Path | str | None = None,
             *, cards_dir: Path | str | None = None) -> Path:
    """Write the do-file atomically. The default place is the durable
    Work/harmonization/<SURVEY>_ALL.do of the survey."""
    survey = Path(survey_dir)
    if cards_dir is None:
        cards_dir = execution_context.default_paths(survey)["cards_dir"]
    cards_dir = Path(cards_dir)
    managed_output = cards_dir.parent / f"{survey.name}_ALL.do"
    is_managed = out_path is None
    if is_managed:
        out_path = managed_output
    out_path = Path(out_path)
    try:
        text = build_do(survey, cards_dir=cards_dir)
    except (OSError, ValueError):
        # A previously generated file would otherwise look current in the
        # harmonization discovery screen after its binding inputs went stale.
        # An explicit path may contain hand-written code, so retire it only
        # when its header proves this writer created it for this survey.
        if is_managed or _is_generated_template(out_path, survey.name):
            out_path.unlink(missing_ok=True)
        raise
    out_path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=out_path.parent,
                prefix=".template-", delete=False) as stream:
            temp = Path(stream.name)
            stream.write(text)
    except BaseException:
        if temp is not None:
            temp.unlink(missing_ok=True)
        raise
    os.replace(temp, out_path)
    return out_path


def counts(survey_dir: Path | str, *,
           cards_dir: Path | str | None = None) -> tuple[int, int]:
    """The (approved, total) card counts the callers print."""
    survey = Path(survey_dir)
    if cards_dir is None:
        cards_dir = execution_context.default_paths(survey)["cards_dir"]
    cards = revisions.load_current(cards_dir)
    approved = sum(1 for c in cards if _state(c) == "approved")
    return approved, len(cards)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="write the GLD template do-file from the "
                    "approved cards")
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder whose cards feed the "
                             "template do-file")
    parser.add_argument("--out", type=Path, default=None,
                        help="write the do-file here instead of the "
                             "durable Work/harmonization folder")
    args = parser.parse_args()
    path = write_do(args.survey_dir, args.out)
    approved, total = counts(args.survey_dir)
    print(f"saved {_durable(path)}")
    print(f"{approved} approved, {total - approved} withheld")


if __name__ == "__main__":
    main()
