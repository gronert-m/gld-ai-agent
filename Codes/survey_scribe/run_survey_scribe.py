"""Run the published Survey Scribe on one questionnaire through mAI Factory.

Usage: change the settings below (QUESTIONNAIRE, OUTPUT_FOLDER), save the
file, and run it:
    .venv\\Scripts\\python.exe Codes\\survey_scribe\\run_survey_scribe.py

Survey Scribe 0.1.3 is used as published. This file adds only the mAI Factory
connection and the download of the PDF models. It signs in through the GLD AI
Agent's own code (wb_auth), so it uses the same settings, sign-in method, team
name, gateway address and model as GLD. With GLD_CODE empty, it uses the GLD
code of this repository. To use another GLD folder, set GLD_CODE or
GLD_CODE_DIR to the folder that holds Codes\\readiness\\wb_auth.py.

On the first run with a PDF, the script downloads the PDF models of Survey
Scribe into the folder OCR_MODELS, after you type yes. This download is free,
and later runs skip it.

The run is paid. It asks you to type yes before it sends anything.
"""
import argparse
import hashlib
import http.client
import importlib
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from survey_scribe import ResultStatus, SurveyScribe
from survey_scribe.providers import (
    CapabilityEvidence,
    InstructorOpenAIProvider,
    ModelCapabilities,
)
from survey_scribe.serialization.artifacts import write_result
from survey_scribe.sources.ocr import (
    APPROVED_OCR_ARTIFACTS,
    OcrArtifact,
    OcrCacheError,
    resolve_ocr_cache,
    validate_ocr_cache,
)

# ---------------------------------------------------------------------------
# YOUR SETTINGS. Change the two paths, save the file, and run it.
# Keep the r before each path.
# ---------------------------------------------------------------------------
QUESTIONNAIRE = r"C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\Questionnaire Master\Questionnaire_compilation\AFG\2013\ALCS_2013-14_questionnaire.pdf"
OUTPUT_FOLDER = r"C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\Questionnaire Master\Questionnaire_compilation\AFG\2013\survey-scribe"
GLD_CODE = r""  # empty: use the GLD code of this repository
OCR_MODELS = r""  # empty: DOCLING_ARTIFACTS_PATH, else survey-scribe-models in your home folder
# ---------------------------------------------------------------------------

REPO_ROOT = str(Path(__file__).resolve().parents[2])  # the folder that holds Codes
TOKEN_AGE_SECONDS = 20 * 60  # get a new token after 20 minutes

# The PDF models. Survey Scribe reads them from one folder: the two OCR zips,
# the .pth file of each zip, and the two Docling model folders.
OCR_ZIP_URLS = {
    "craft_mlt_25k.zip": "https://github.com/JaidedAI/EasyOCR/releases/download/pre-v1.1.6/craft_mlt_25k.zip",
    "english_g2.zip": "https://github.com/JaidedAI/EasyOCR/releases/download/v1.3/english_g2.zip",
}
DOCLING_FOLDERS = ("docling-project--docling-layout-heron", "docling-project--docling-models")
DOCLING_MB = 530  # the approximate size of the two Docling folders
DOWNLOAD_TIMEOUT_SECONDS = 60  # the longest wait for one answer from the server
PROGRESS_STEP_BYTES = 10_000_000  # show the progress of a zip after each 10 MB
ZIP_PROBLEMS = {
    "missing": "missing",
    "size_mismatch": "wrong size",
    "sha256_mismatch": "wrong checksum",
    "unsafe": "unsafe, because it is a link or it lies outside the folder",
}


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


class ModelSetupError(Exception):
    """A step of the model setup failed. The text of the error is the message for the user."""


def default_models_folder() -> Path:
    """The folder for the PDF models.

    The order is OCR_MODELS, then DOCLING_ARTIFACTS_PATH, then the folder
    survey-scribe-models in the home folder.
    """
    chosen = OCR_MODELS or os.environ.get("DOCLING_ARTIFACTS_PATH")
    return Path(chosen) if chosen else Path.home() / "survey-scribe-models"


def model_file_name(artifact: OcrArtifact) -> str:
    """The name of the .pth file in a zip. The package also reads this file from the folder."""
    return f"{Path(artifact.filename).stem}.pth"


def model_file_problem(folder: Path, artifact: OcrArtifact) -> str | None:
    """Return None if the package accepts the zip and its .pth file. Otherwise return the reason."""
    if not (folder / model_file_name(artifact)).exists():
        return "missing"
    try:
        resolve_ocr_cache(folder, manifest=(artifact,))
    except OcrCacheError as error:
        return str(error)
    return None


class ModelCheck:
    """What the models folder lacks. All three lists are empty when the folder is complete."""

    def __init__(self, folder: Path) -> None:
        self.zips: list[tuple[OcrArtifact, str]] = []  # a zip that is not valid, with the reason
        self.files: list[tuple[OcrArtifact, str]] = []  # a valid zip that has no valid .pth file
        self.docling: list[tuple[str, str]] = []  # a Docling folder that is missing or empty
        for result in validate_ocr_cache(folder):
            if result.status != "valid":
                self.zips.append((result.artifact, ZIP_PROBLEMS.get(result.status, result.status)))
                continue
            problem = model_file_problem(folder, result.artifact)
            if problem:
                self.files.append((result.artifact, problem))
        for name in DOCLING_FOLDERS:
            path = folder / name
            if not path.is_dir():
                self.docling.append((name, "missing"))
            elif all(item.name.startswith(".") for item in path.iterdir()):
                # The Hugging Face downloader keeps a hidden .cache folder here. It does not count.
                self.docling.append((name, "empty"))

    @property
    def complete(self) -> bool:
        return not (self.zips or self.files or self.docling)

    @property
    def needs_download(self) -> bool:
        # A missing .pth file needs no download. The script unpacks it from its zip.
        return bool(self.zips or self.docling)

    def lines(self) -> list[str]:
        lines = [f"  {artifact.filename}: {why}" for artifact, why in self.zips]
        lines += [f"  {model_file_name(artifact)}: {why}" for artifact, why in self.files]
        lines += [f"  {name}: {why}" for name, why in self.docling]
        return lines


def print_download_plan(folder: Path, check: ModelCheck) -> None:
    """Show what is missing, where the download comes from, and how big it is."""
    print("The PDF models are not complete in this folder:")
    print(f"  {folder}")
    print("The script can download what is missing. This download is free.")
    for artifact, why in check.zips:
        print(f"  {artifact.filename} ({round(artifact.size / 1_000_000)} MB): {why}")
        print(f"    from {OCR_ZIP_URLS[artifact.filename]}")
    if check.docling:
        print(f"  Docling layout and table models (about {DOCLING_MB} MB), from huggingface.co:")
        for name, why in check.docling:
            print(f"    {name}: {why}")
    if check.zips or check.files:
        print("The script also unpacks the OCR model files from the zips "
              "if the folder has no good copy.")


def download_zip(artifact: OcrArtifact, folder: Path) -> None:
    """Download one approved zip. Keep it only if its size and SHA-256 are the approved ones."""
    name = artifact.filename
    url = OCR_ZIP_URLS[name]
    temp = folder / f"{name}.part"
    digest = hashlib.sha256()
    received = 0
    reported = 0
    print(f"Downloading {name} from {url}")
    try:
        try:
            with (
                urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response,
                temp.open("wb") as out,
            ):
                while chunk := response.read(1024 * 1024):
                    received += len(chunk)
                    if received > artifact.size:
                        raise ModelSetupError(
                            f"The download of {name} is larger than the approved file "
                            f"({artifact.size:,} bytes). The script stopped it and deleted it."
                        )
                    out.write(chunk)
                    digest.update(chunk)
                    if received - reported >= PROGRESS_STEP_BYTES:
                        reported = received
                        print(f"  {received // 1_000_000} MB of {artifact.size // 1_000_000} MB")
        except (OSError, http.client.HTTPException) as error:
            raise ModelSetupError(f"The download of {name} failed: {error}.") from error
        if received != artifact.size:
            raise ModelSetupError(
                f"The download of {name} has {received:,} bytes, but the approved file has "
                f"{artifact.size:,} bytes. The script deleted the download."
            )
        if digest.hexdigest() != artifact.sha256:
            raise ModelSetupError(
                f"The download of {name} has the wrong checksum. The SHA-256 starts with "
                f"{digest.hexdigest()[:16]}, but the approved one starts with "
                f"{artifact.sha256[:16]}. The script deleted the download."
            )
        os.replace(temp, folder / name)
    finally:
        temp.unlink(missing_ok=True)
    print(f"  {name} is complete. Its size and SHA-256 are the approved ones.")


def unpack_model_file(folder: Path, artifact: OcrArtifact) -> None:
    """Unpack the .pth file of a zip into the folder. The zip is already checked."""
    name = model_file_name(artifact)
    temp = folder / f"{name}.part"
    try:
        with zipfile.ZipFile(folder / artifact.filename) as bundle:
            members = [
                item
                for item in bundle.infolist()
                if not item.is_dir() and Path(item.filename).name == name
            ]
            if len(members) != 1:
                raise ModelSetupError(f"{artifact.filename} does not hold exactly one file {name}.")
            with bundle.open(members[0]) as source, temp.open("wb") as out:
                shutil.copyfileobj(source, out, 1024 * 1024)
        os.replace(temp, folder / name)
    finally:
        temp.unlink(missing_ok=True)


def unpack_model_files(folder: Path) -> None:
    """Unpack the .pth file of each zip that has no valid .pth file in the folder."""
    for artifact in APPROVED_OCR_ARTIFACTS:
        if model_file_problem(folder, artifact):
            print(f"Unpacking {model_file_name(artifact)} from {artifact.filename}.")
            unpack_model_file(folder, artifact)


def download_docling_models(folder: Path) -> None:
    """Download the Docling layout and table models into the folder, with the Docling downloader."""
    # This is the command docling-tools runs. The current Python starts it, so the
    # script needs no path to a Scripts or bin folder.
    command = [
        sys.executable, "-m", "docling.cli.tools",
        "models", "download", "layout", "tableformer", "-o", str(folder),
    ]
    print("Downloading the Docling layout and table models. This takes several minutes.")
    sys.stdout.flush()
    result = subprocess.run(command)
    if result.returncode != 0:
        raise ModelSetupError(
            f"The Docling download stopped with exit code {result.returncode}. If a Docling "
            "folder holds only some of its files, delete that folder. Then run the script again."
        )


def prepare_models(folder: Path) -> bool:
    """Make sure the PDF models are in the folder, then set DOCLING_ARTIFACTS_PATH.

    Return False when the script must stop. A download needs a typed yes. The
    download is free, so this yes is not the paid yes.
    """
    print(f"Checking the PDF models in {folder}")
    check = ModelCheck(folder)
    if not check.complete:
        try:
            if check.needs_download:
                print_download_plan(folder, check)
                if input("Type yes to download the models: ").strip().lower() != "yes":
                    print("Nothing was downloaded.")
                    return False
                folder.mkdir(parents=True, exist_ok=True)
                for artifact, _why in check.zips:
                    download_zip(artifact, folder)
            unpack_model_files(folder)
            if check.docling:
                download_docling_models(folder)
        except (ModelSetupError, OSError, http.client.HTTPException, zipfile.BadZipFile) as error:
            if not isinstance(error, ModelSetupError):
                error = f"The model setup stopped: {error}."
            print(error)
            print("The PDF models are not complete. Nothing was sent.")
            return False
        check = ModelCheck(folder)
        if not check.complete:
            print("The PDF models folder is still not complete:")
            print("\n".join(check.lines()))
            print("Nothing was sent.")
            return False
    # Survey Scribe reads this variable when it converts a PDF.
    os.environ["DOCLING_ARTIFACTS_PATH"] = str(folder)
    print("The PDF models are complete.")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("questionnaire", type=Path, nargs="?", default=Path(QUESTIONNAIRE))
    parser.add_argument("--out", type=Path, default=Path(OUTPUT_FOLDER))
    parser.add_argument("--gld-code", type=Path,
                        default=os.environ.get("GLD_CODE_DIR") or GLD_CODE or REPO_ROOT)
    parser.add_argument("--ocr-models", type=Path, default=default_models_folder(),
                        help="folder for the PDF models (default: %(default)s)")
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

    # Only a PDF needs the models. This step has its own yes, before the paid yes.
    if args.questionnaire.suffix.lower() == ".pdf":
        if not prepare_models(Path(os.path.abspath(args.ocr_models.expanduser()))):
            return 1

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
