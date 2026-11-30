"""Run the published Survey Scribe on one questionnaire through mAI Factory.

Usage: change the settings below (QUESTIONNAIRE, OUTPUT_FOLDER), save the
file, and run it:
    .venv\\Scripts\\python.exe Codes\\survey_scribe\\run_survey_scribe.py

Survey Scribe 0.1.3 is used as published. This file adds only the mAI Factory
connection. It signs in through the GLD AI Agent's own code (wb_auth), so it
uses the same settings, sign-in method, team name, gateway address and model
as GLD. With GLD_CODE empty, it uses the GLD code of this repository. To use
another GLD folder, set GLD_CODE or GLD_CODE_DIR to the folder that holds
Codes\\readiness\\wb_auth.py.

The run is paid. It asks you to type yes before it sends anything.
"""
import argparse
import importlib
import os
import sys
import time
from pathlib import Path

from survey_scribe import ResultStatus, SurveyScribe
from survey_scribe.providers import (
    CapabilityEvidence,
    InstructorOpenAIProvider,
    ModelCapabilities,
)
from survey_scribe.serialization.artifacts import write_result

# ---------------------------------------------------------------------------
# YOUR SETTINGS. Change the two paths, save the file, and run it.
# Keep the r before each path.
# ---------------------------------------------------------------------------
QUESTIONNAIRE = r"C:\surveys\GEO_2024_LFS\Doc\Questionnaires\LFS--Main-Questionnaire.pdf"
OUTPUT_FOLDER = r"C:\surveys\survey-scribe-output\GEO_2024"
GLD_CODE = r""  # empty: use the GLD code of this repository
# ---------------------------------------------------------------------------

REPO_ROOT = str(Path(__file__).resolve().parents[2])  # the folder that holds Codes
TOKEN_AGE_SECONDS = 20 * 60  # get a new token after 20 minutes


def load_wb_auth(gld_code: Path):
    """Import wb_auth from <gld_code>/Codes/readiness, and write nothing there."""
    readiness = (gld_code / "Codes" / "readiness").resolve()
    if not (readiness / "wb_auth.py").is_file():
        raise SystemExit(f"{readiness} holds no wb_auth.py. Check GLD_CODE_DIR. Nothing was sent.")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(readiness))
    return importlib.import_module("wb_auth")


class BankToken:
    """The bank token from GLD's sign-in. A new token comes after 20 minutes."""

    def __init__(self, wb_auth) -> None:
        self._wb_auth = wb_auth
        self._token = ""
        self._time = 0.0

    def get(self) -> str:
        if not self._token or time.monotonic() - self._time > TOKEN_AGE_SECONDS:
            # company_client() signs in again and holds a fresh token.
            self._token = self._wb_auth.company_client().api_key
            self._time = time.monotonic()
        return self._token


class MaiFactoryProvider(InstructorOpenAIProvider):
    """The OpenAI-compatible provider of Survey Scribe, with the mAI Factory headers.

    The plain provider accepts only the headers http-referer and x-title, and
    its request drops extra headers. mAI Factory also needs x-source-type and
    x-team-name. So the two headers go into the client headers after the
    check, and the client gets the current bank token before each request.
    """

    def __init__(self, *, token: BankToken, team: str, **kwargs) -> None:
        super().__init__(api_key=token.get(), **kwargs)
        self._bank_token = token
        self._default_headers = {"x-source-type": "interactive", "x-team-name": team}

    def _request_extra_headers(self):
        # The package calls this before each request. The openai client reads
        # api_key for each request, so a new token takes effect at once.
        if self._client is not None:
            self._client.api_key = self._bank_token.get()
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("questionnaire", type=Path, nargs="?", default=Path(QUESTIONNAIRE))
    parser.add_argument("--out", type=Path, default=Path(OUTPUT_FOLDER))
    parser.add_argument("--gld-code", type=Path,
                        default=os.environ.get("GLD_CODE_DIR") or GLD_CODE or REPO_ROOT)
    parser.add_argument("--max-input-tokens", type=int, default=32_000)
    parser.add_argument("--max-output-tokens", type=int, default=4_096)
    args = parser.parse_args()

    if not args.gld_code:
        print("Set GLD_CODE_DIR or give --gld-code. Nothing was sent.")
        return 2
    if not args.questionnaire.is_file():
        print(f"{args.questionnaire} is not a file. Nothing was sent.")
        return 2

    wb_auth = load_wb_auth(Path(args.gld_code))
    try:
        # GLD's own checks: the team name and an https address on worldbank.org.
        team = wb_auth.require_team()
        base_url = wb_auth.gateway_base_url()
        model = wb_auth.company_model()
    except Exception as error:  # noqa: BLE001 - GLD's message is the answer
        print(f"{error} Nothing was sent.")
        return 2

    print(f"Questionnaire: {args.questionnaire}")
    print(f"Gateway: {base_url}")
    print(f"Model: {model}")
    print("The questionnaire text goes to mAI Factory, and the run costs money.")
    if input("Type yes to start: ").strip().lower() != "yes":
        print("Nothing was sent.")
        return 1

    capabilities = ModelCapabilities(
        provider="custom",
        model=model,
        structured_output=True,
        strict_schema=True,
        max_input_tokens=args.max_input_tokens,
        max_output_tokens=args.max_output_tokens,
        supported_generation_settings=frozenset({"temperature", "max_output_tokens", "seed"}),
        evidence=CapabilityEvidence.configuration_only,
        tested_sdk_version="application-managed",
    )
    provider = MaiFactoryProvider(
        token=BankToken(wb_auth),
        team=team,
        model=model,
        base_url=base_url,
        capabilities=capabilities,
    )

    with SurveyScribe(provider) as client:
        result = client.convert(args.questionnaire)

    print(f"Status: {result.status.value}")
    for item in result.diagnostics:
        print(f"  {item.code}: {item.message}")
    if result.status is ResultStatus.failed:
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    write_result(result, args.out, overwrite=True)
    print(f"The SVIS is in {args.out}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
