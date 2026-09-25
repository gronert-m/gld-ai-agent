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

The command prints two lines in the words of the run screens (the mock
of 2026-09-25): the file, from the folder that holds Work, with the
approved share of the run's GLD variables, and one sentence on what
the do-file holds. A terminal gets the glyph and the colors; a pipe,
GLD_PLAIN and --plain get the mark word and no color.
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


def build_do(survey_dir: Path | str, *,
             cards_dir: Path | str | None = None) -> str:
    """The whole GLD template do-file as one deterministic text."""
    survey = Path(survey_dir)
    paths = execution_context.default_paths(survey)
    if cards_dir is None:
        cards_dir = paths["cards_dir"]
    cards = revisions.load_current(cards_dir)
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


def write_do(survey_dir: Path | str, out_path: Path | str | None = None,
             *, cards_dir: Path | str | None = None) -> Path:
    """Write the do-file atomically. The default place is the durable
    Work/harmonization/<SURVEY>_ALL.do of the survey."""
    survey = Path(survey_dir)
    text = build_do(survey, cards_dir=cards_dir)
    if out_path is None:
        if cards_dir is None:
            cards_dir = execution_context \
                .default_paths(survey)["cards_dir"]
        out_path = Path(cards_dir).parent / f"{survey.name}_ALL.do"
    out_path = Path(out_path)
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


def shown_path(path: Path | str) -> str:
    """A path from the folder that holds Work, as the run screens print
    it (the mock of 2026-09-25). A path outside a Work folder prints in
    its durable form."""
    parts = Path(path).parts
    if "Work" in parts:
        at = len(parts) - 1 - list(reversed(parts)).index("Work")
        return str(Path(*parts[at:]))
    return _durable(Path(path))


def summary_lines(survey_dir: Path | str, path: Path | str, *,
                  cards_dir: Path | str | None = None,
                  styled: bool = False,
                  marks: dict[str, str] | None = None) -> list[str]:
    """The lines that the command prints after it wrote the do-file.

    The first line names the file and the approved share of the run's
    GLD variables, in the words of the pilot's template line. The
    second line says what the do-file holds. The run's variables are
    the ones that review.run_variables counts, with the GLD Schema
    folder of GLD_SCHEMA_DIR when it is set. No number is invented.
    """
    import theme  # noqa: PLC0415

    survey = Path(survey_dir)
    if cards_dir is None:
        cards_dir = execution_context.default_paths(survey)["cards_dir"]
    cards = revisions.load_current(cards_dir)
    approved = sum(1 for c in cards if _state(c) == "approved")
    others = len(cards) - approved
    named = os.environ.get("GLD_SCHEMA_DIR", "").strip()
    variables = _review().run_variables(cards, Path(cards_dir).parent,
                                        Path(named) if named else None)
    total = sum(len(held) for held in variables.values())
    marks = marks or theme.GLYPH_SETS["plain"]
    word = "variable" if total == 1 else "variables"
    head = f"template: {shown_path(path)}"
    tail = f"({approved:,} of {total:,} {word})"
    if not approved:
        said = "No card is approved yet, so the do-file holds no code."
    else:
        said = (f"The do-file holds the code of {approved:,} approved "
                f"card{'s' if approved != 1 else ''}.")
        if others:
            said += (f" It leaves out the code of {others:,} "
                     f"card{'s' if others != 1 else ''} that "
                     f"{'are' if others != 1 else 'is'} not approved yet.")
    kind = "done" if approved else "flag"
    color = "g" if approved else "y"
    if styled:
        return ["  " + theme.paint(color, marks[kind]) + " " + head + " "
                + theme.paint("dim", tail),
                "  " + theme.paint("dim", said)]
    return [f"{marks[kind]:<6}{head} {tail}", said]


def main() -> None:
    import theme  # noqa: PLC0415

    parser = argparse.ArgumentParser(
        description="write the GLD template do-file from the "
                    "approved cards")
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder whose cards feed the "
                             "template do-file")
    parser.add_argument("--out", type=Path, default=None,
                        help="write the do-file here instead of the "
                             "durable Work/harmonization folder")
    parser.add_argument("--plain", action="store_true",
                        help="print the plain lines: no color and no "
                             "glyph")
    args = parser.parse_args()
    path = write_do(args.survey_dir, args.out)
    styled = (not args.plain and theme.stream_wants(sys.stdout)
              and theme.enable_vt())
    marks = theme.GLYPH_SETS[theme.glyph_set(sys.stdout) if styled
                             else "plain"]
    for line in summary_lines(args.survey_dir, path, styled=styled,
                              marks=marks):
        print(line)


if __name__ == "__main__":
    main()
