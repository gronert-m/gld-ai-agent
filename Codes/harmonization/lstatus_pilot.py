"""Build the trusted payload and run the first ``lstatus`` specialist.

This is the proposal-only milestone.  The survey must already have a current
``Work/harmonization/plan.json`` created by the yes on the harmonization plan
page.  That confirmation is the consent for this model call; this command does
not ask for a second yes.

The successful stopping point is a schema-valid saved proposal.  Nothing in
this command executes the proposal, checks its result, or approves it.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import payload_builder  # noqa: E402
import section_session  # noqa: E402


INTERRUPTED = 130
SAVED_MESSAGE = section_session.SAVED_MESSAGE
STOPPED_MESSAGE = (
    "The lstatus proposal run stopped; no proposal was saved by this attempt."
)
STOPPED_AFTER_SAVE_MESSAGE = (
    "The lstatus proposal was saved before the run was interrupted; it has "
    "not been executed, checked, or approved."
)
FAILED_AFTER_SAVE_MESSAGE = (
    "The proposal was saved before the later run failure; it has not been "
    "executed, checked, or approved."
)


def _durable(text: object) -> str:
    """Render a local path through the repository's durable-path helper."""
    readiness = HERE.parent / "readiness"
    if str(readiness) not in sys.path:
        sys.path.insert(0, str(readiness))
    try:
        import short_paths  # noqa: PLC0415
    except ImportError:
        return str(text)
    return short_paths.durable_text(str(text))


def _safe_error(error: BaseException) -> str:
    """A bounded failure line that cannot echo model or questionnaire text."""
    if isinstance(error, (payload_builder.PayloadBuildError,
                          section_session.SectionSessionError)):
        message = " ".join(str(error).split())
        if len(message) <= 500:
            return _durable(message)
    name = type(error).__name__
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name):
        name = "RunFailure"
    return f"The lstatus proposal run failed safely ({name})."


def run(
    survey_dir: Path | str,
    *,
    say: Callable[[str], None] = print,
    build_payload: Callable = payload_builder.build_and_persist_lstatus_payload,
    run_session: Callable = section_session.run_lstatus_pilot,
    runner_factory: Callable | None = None,
) -> int:
    """Build one payload, run one specialist session, and report its boundary."""
    try:
        payload = build_payload(Path(survey_dir))
        options = ({"runner_factory": runner_factory}
                   if runner_factory is not None else {})
        result = run_session(Path(survey_dir), payload, **options)
    except KeyboardInterrupt as error:
        proposal_path = getattr(error, "proposal_path", None)
        if proposal_path is not None:
            say(f"Proposal: {_durable(proposal_path)}")
            say(STOPPED_AFTER_SAVE_MESSAGE)
        else:
            say(STOPPED_MESSAGE)
        return INTERRUPTED
    except Exception as error:  # the CLI must never claim success on failure
        say(_safe_error(error))
        proposal_path = getattr(error, "proposal_path", None)
        if proposal_path is not None:
            say(f"Proposal: {_durable(proposal_path)}")
            say(FAILED_AFTER_SAVE_MESSAGE)
        else:
            say("No proposal was executed, checked, or approved.")
        return 1

    say(f"Proposal: {_durable(result.proposal_path)}")
    say(SAVED_MESSAGE)
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("survey_dir", type=Path,
                        help="survey folder with a confirmed assembled dataset")
    args = parser.parse_args(argv)
    raise SystemExit(run(args.survey_dir))


if __name__ == "__main__":
    main()
