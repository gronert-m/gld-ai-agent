"""Where harmonization-prep keeps its outputs: one folder in Work.

    <Work>/harmonization-prep/
        dataset-classification.json and .md, classification_answers.json
        assembly-plan.json and .md (the key records are in the .json)
        assembly.do
        label-summary.md, variable_completeness* and the label proposals
        prep_log.jsonl and prep_log.md (the prep run log)
        assembly/assembled.dta      Stata saves it here
        labels/variable_labels.do   apply_label_proposals writes it
        stata_scratch/              the Stata logs and the Stata scratch

<Work> is the survey's durable Work folder, found as
run_readiness.find_work_folder finds it: the Work folder of the newest
*_A_GLD folder, or <survey>/Work when there is none. The readiness
outputs stay in <Work>/harmonization-readiness. Prep reads them there,
for its gate, and only its courtesy check writes run records there.

Until 2026-09-19 prep wrote into the readiness folder,
<Work>/harmonization-readiness/metadata. old_place_sentence says so when
a survey holds prep outputs only in that old place. Nothing here moves or
deletes a file there.

This module creates nothing. It imports only the standard library and
stata_exec, so a script can import it alone.
"""
from __future__ import annotations

from pathlib import Path

PREP_DIRNAME = "harmonization-prep"
READINESS_DIRNAME = "harmonization-readiness"
ASSEMBLY_FOLDER = "assembly"
LABELS_FOLDER = "labels"
SCRATCH_FOLDER = "stata_scratch"

# The files that show prep ran on a survey. Any one of them in the old
# place, with none in the new place, is an old-place survey.
PREP_MARKERS = ("dataset-classification.json", "assembly-plan.json",
                "assembly.do", "label-summary.md")


def work_folder(survey: Path | str) -> Path:
    """The survey's durable Work folder. Nothing is created here."""
    import stata_exec  # noqa: PLC0415 - the one Work folder rule in code

    return stata_exec._work_path(Path(survey).resolve())


def prep_folder(survey: Path | str) -> Path:
    """<Work>/harmonization-prep of the survey. Nothing is created here."""
    return work_folder(survey) / PREP_DIRNAME


def readiness_metadata(survey: Path | str) -> Path:
    """<Work>/harmonization-readiness/metadata, which prep only reads."""
    return work_folder(survey) / READINESS_DIRNAME / "metadata"


def has_prep_outputs(folder: Path | str | None) -> bool:
    """Whether a folder holds any file that only prep writes."""
    if not folder:
        return False
    folder = Path(folder)
    return any((folder / name).is_file() for name in PREP_MARKERS)


def same_folder(one, two) -> bool:
    """Whether two paths name one folder, a drive alias or a link included."""
    import os  # noqa: PLC0415

    if not one or not two:
        return False
    try:
        return os.path.samefile(str(one), str(two))
    except OSError:
        return False


def old_place_sentence(durable_prep: Path | str,
                       prep_dir: Path | str | None = None) -> str:
    """The plain sentence for a survey whose prep outputs are in the old place.

    ``durable_prep`` is the survey's durable Work/harmonization-prep. The
    old place is the folder beside it, Work/harmonization-readiness/
    metadata. ``prep_dir`` is the folder the caller reads the prep outputs
    through, which may be a drive alias of ``durable_prep``. The sentence
    is "" when the prep folder holds prep outputs, or when the old place
    holds none.
    """
    durable = Path(durable_prep)
    if has_prep_outputs(prep_dir or durable):
        return ""
    old = durable.parent / READINESS_DIRNAME / "metadata"
    if not has_prep_outputs(old):
        return ""
    return (f"The prep outputs of this survey are in the old place, {old}. "
            f"Prep now keeps its outputs in {durable}. Run harmonization-prep "
            "on this survey again to write them there. The old files stay "
            "where they are, and nothing moves or deletes them.")
