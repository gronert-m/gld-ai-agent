"""A small world for the code-change tests: git, a fake GitHub, no network.

The world has four parts, all in one temporary folder:

  * origin.git: a local bare repository. It plays github.com for git.
  * checkout: a clone of it on harmonization-prep-2. It plays the running
    checkout on the laptop. Its credential helper answers with a FAKE
    token, so the real "git credential fill" route runs and no real
    sign-in is ever read.
  * FakeGitHub: an opener that answers the GitHub REST calls the tool
    makes. It reads and writes origin.git, so a pull request it opens and
    a merge it makes are real git objects. It refuses a request without
    the fake token in the Authorization header.
  * survey: an empty survey folder with a metadata folder, for the rule
    that the working copy lies outside the survey.

The git configuration is isolated: GIT_CONFIG_NOSYSTEM and GIT_CONFIG_GLOBAL
point away from the developer's own settings, so no real keychain or real
token is ever consulted.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
READINESS = HERE.parent
if str(READINESS) not in sys.path:
    sys.path.insert(0, str(READINESS))

import code_change  # noqa: E402

REAL_GIT = shutil.which("git")
REPOSITORY = "gronert-m/gld-ai-agent"
BASE = "harmonization-prep-2"
# Built at run time, so this file holds no text shaped like a token and the
# read-only pipeline tools can still read it.
FAKE_TOKEN = "ghp_" + "Q7xR2" * 8
USER_NAME = "Laptop Person"
USER_EMAIL = "laptop.person@example.org"

GREETING = 'def greet(name):\n    return "Hello, " + name\n'
GREETING_TEST = (
    "import sys\n"
    "from pathlib import Path\n\n"
    "sys.path.insert(0, str(Path(__file__).resolve().parents[1]))\n\n"
    "import greeting  # noqa: E402\n\n\n"
    "def test_greet():\n"
    '    assert greeting.greet("Ana").startswith("Hello")\n')
SEED_FILES = {
    "README.md": "# Test pipeline\n",
    "CHANGELOG.md": "# Change log\n",
    "Codes/readiness/greeting.py": GREETING,
    "Codes/readiness/tests/test_greeting.py": GREETING_TEST,
    "wba/README.md": "# wba\n",
    "runs/watcher/LAPTOP.log": "tick 1\n",
    ".gitignore": "__pycache__/\n*.pyc\nscratch_*.py\n",
}


def git_environment(tmp: Path) -> dict:
    """The environment values that isolate git from the developer's own."""
    config = tmp / "gitconfig"
    config.write_text(
        "[user]\n"
        f"\tname = {USER_NAME}\n"
        f"\temail = {USER_EMAIL}\n"
        "[init]\n\tdefaultBranch = main\n"
        "[advice]\n\tdetachedHead = false\n", encoding="utf-8")
    return {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(config),
            "PYTHONDONTWRITEBYTECODE": "1"}


def git(cwd, *args, check=True, env=None) -> str:
    done = subprocess.run([REAL_GIT, *args], cwd=str(cwd), capture_output=True,
                          text=True, env=env, stdin=subprocess.DEVNULL)
    if check and done.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {done.stderr}")
    return done.stdout.strip()


def write_files(root: Path, files: dict) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def tree_hash(root: Path) -> str:
    """Every file under a checkout except .git, by name and content, plus
    the checked-out branch, HEAD and the status."""
    digest = hashlib.sha256()
    for path in sorted(Path(root).rglob("*")):
        rel = path.relative_to(root)
        if rel.parts and rel.parts[0] == ".git":
            continue
        if path.is_file():
            digest.update(str(rel.as_posix()).encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    for args in (("rev-parse", "HEAD"), ("symbolic-ref", "HEAD"),
                 ("status", "--porcelain", "--untracked-files=all")):
        digest.update(git(root, *args).encode() + b"\0")
    return digest.hexdigest()


def python_without_pytest(root: Path) -> str | None:
    """A Python with no pytest: a fresh venv with no pip and no packages.

    It stands for a laptop whose chat Python never had pytest installed.
    None when this machine cannot make a venv, or when the venv can see
    pytest after all.
    """
    target = Path(root) / "venv-no-pytest"
    done = subprocess.run([sys.executable, "-m", "venv", "--without-pip",
                           str(target)], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    if done.returncode != 0:
        return None
    for rel in (("bin", "python"), ("Scripts", "python.exe")):
        python = target.joinpath(*rel)
        if python.exists():
            probe = subprocess.run(
                [str(python), "-c", "import importlib.util, sys; "
                 "sys.exit(0 if importlib.util.find_spec('pytest') else 3)"],
                capture_output=True, env=code_change.test_env(),
                stdin=subprocess.DEVNULL)
            return str(python) if probe.returncode == 3 else None
    return None


class Keyboard:
    """A fake person at the keyboard. Keeps every prompt it was shown."""

    def __init__(self, *answers: str):
        self.answers = list(answers) or ["yes"]
        self.prompts: list[str] = []

    def __call__(self, prompt: str = "") -> str:
        self.prompts.append(str(prompt))
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class FakeGitHub:
    """The GitHub REST calls the tool makes, answered from origin.git."""

    def __init__(self, bare: Path, scratch: Path, token: str = FAKE_TOKEN,
                 default_branch: str = "main"):
        self.bare = Path(bare)
        self.scratch = Path(scratch)
        self.token = token
        self.default_branch = default_branch
        self.pulls: dict[int, dict] = {}
        self.requests: list[dict] = []
        self._next = 1
        # Error codes to answer before the next merge or the next new pull
        # request, one per call, for the retry tests.
        self.merge_answers: list[int] = []
        self.pull_answers: list[int] = []

    # -- git on the bare repository ---------------------------------------

    def sha(self, branch: str) -> str | None:
        found = git(self.bare, "rev-parse", "--verify", "--quiet",
                    f"refs/heads/{branch}", check=False)
        return found or None

    def _merge(self, pull: dict, title: str) -> str | None:
        work = Path(tempfile.mkdtemp(dir=self.scratch))
        env = dict(os.environ, GIT_AUTHOR_NAME="GitHub",
                   GIT_AUTHOR_EMAIL="noreply@github.com",
                   GIT_COMMITTER_NAME="GitHub",
                   GIT_COMMITTER_EMAIL="noreply@github.com")
        git(work, "clone", "--quiet", str(self.bare), "clone", env=env)
        clone = work / "clone"
        git(clone, "checkout", "--quiet", pull["base"]["ref"], env=env)
        done = subprocess.run(
            [REAL_GIT, "merge", "--no-ff", "-m", title,
             f"origin/{pull['head']['ref']}"], cwd=clone, capture_output=True,
            text=True, env=env)
        if done.returncode != 0:
            return None
        git(clone, "push", "--quiet", "origin", pull["base"]["ref"], env=env)
        return git(clone, "rev-parse", "HEAD")

    # -- the opener -------------------------------------------------------

    def __call__(self, request, timeout=None):
        method = request.get_method()
        parsed = urllib.parse.urlparse(request.full_url)
        headers = {k.lower(): v for k, v in request.header_items()}
        body = json.loads(request.data.decode("utf-8")) if request.data else None
        self.requests.append({"method": method, "url": request.full_url,
                              "body": body,
                              "authorization": headers.get("authorization")})
        if parsed.netloc != "api.github.com":
            return self._error(request, 404, "Not Found")
        if headers.get("authorization") != f"Bearer {self.token}":
            return self._error(request, 401, "Bad credentials")
        prefix = f"/repos/{REPOSITORY}"
        path = urllib.parse.unquote(parsed.path)
        if not path.startswith(prefix):
            return self._error(request, 404, "Not Found")
        tail = path[len(prefix):]
        status, answer = self._route(method, tail, body or {})
        if status >= 400:
            return self._error(request, status, answer)
        return _Response(json.dumps(answer).encode("utf-8"))

    @staticmethod
    def _error(request, code: int, message: str):
        raise urllib.error.HTTPError(
            request.full_url, code, message, hdrs=None,
            fp=io.BytesIO(json.dumps({"message": message}).encode("utf-8")))

    def _pull_view(self, pull: dict) -> dict:
        view = json.loads(json.dumps(pull))
        if pull["state"] == "open":
            view["head"]["sha"] = self.sha(pull["head"]["ref"])
        return view

    def open_pull(self, title: str, head: str, base: str, body: str = "",
                  head_repo: str = REPOSITORY) -> dict:
        number = self._next
        self._next += 1
        pull = {"number": number, "title": title, "body": body,
                "state": "open", "merged": False,
                "html_url": f"https://github.com/{REPOSITORY}/pull/{number}",
                "head": {"ref": head, "sha": self.sha(head),
                         "repo": {"full_name": head_repo}},
                "base": {"ref": base}}
        self.pulls[number] = pull
        return pull

    def _route(self, method: str, tail: str, body: dict):
        if method == "GET" and tail == "":
            return 200, {"full_name": REPOSITORY, "private": True,
                         "default_branch": self.default_branch,
                         "permissions": {"push": True}}
        if method == "GET" and tail.startswith("/branches/"):
            name = tail[len("/branches/"):]
            sha = self.sha(name)
            if sha is None:
                return 404, "Branch not found"
            return 200, {"name": name, "commit": {"sha": sha}}
        if method == "POST" and tail == "/pulls":
            if self.pull_answers:
                return self.pull_answers.pop(0), "Server Error"
            if self.sha(body.get("head", "")) is None or \
                    self.sha(body.get("base", "")) is None:
                return 422, "Validation Failed"
            pull = self.open_pull(body["title"], body["head"], body["base"],
                                  body.get("body", ""))
            return 201, self._pull_view(pull)
        if tail.startswith("/pulls/"):
            rest = tail[len("/pulls/"):].split("/")
            number = int(rest[0])
            pull = self.pulls.get(number)
            if pull is None:
                return 404, "Not Found"
            if method == "GET" and len(rest) == 1:
                return 200, self._pull_view(pull)
            if method == "PATCH" and len(rest) == 1:
                if self.sha(body.get("base", "")) is None:
                    return 422, "Validation Failed"
                pull["base"]["ref"] = body["base"]
                return 200, self._pull_view(pull)
            if method == "PUT" and rest[1:] == ["merge"]:
                if self.merge_answers:
                    return self.merge_answers.pop(0), "Base branch was modified"
                if pull["state"] != "open":
                    return 405, "Pull Request is not mergeable"
                if body.get("sha") and body["sha"] != self.sha(
                        pull["head"]["ref"]):
                    return 409, "Head branch was modified"
                sha = self._merge(pull, body.get("commit_title") or "Merge")
                if sha is None:
                    return 405, "Pull Request is not mergeable"
                pull.update(state="closed", merged=True,
                            merge_commit_sha=sha)
                return 200, {"merged": True, "sha": sha,
                             "message": "Pull Request successfully merged"}
        return 404, "Not Found"


class World:
    """One bare origin, one running checkout, one survey, one fake GitHub."""

    def __init__(self, tmp: Path):
        self.tmp = Path(tmp).resolve()
        self.env = git_environment(self.tmp)
        self.origin = self.tmp / "origin.git"
        self.seed = self.tmp / "seed"
        self.checkout = self.tmp / "laptop" / "gld-ai-agent"
        self.survey = self.tmp / "surveys" / "THA_2003_LFS_V01_M"
        self.metadata = self.survey / "Work" / "harmonization-readiness" / "metadata"
        self.work = self.tmp / "localappdata" / "gld-code-changes"
        self.ledger = self.tmp / "settings" / code_change.LEDGER_NAME
        self.github: FakeGitHub | None = None

    def build(self) -> "World":
        env = dict(os.environ, **self.env)
        git(self.tmp, "init", "--quiet", "--bare", str(self.origin), env=env)
        self.seed.mkdir()
        git(self.seed, "init", "--quiet", env=env)
        write_files(self.seed, SEED_FILES)
        git(self.seed, "add", "-A", env=env)
        git(self.seed, "commit", "--quiet", "-m", "Seed", env=env)
        git(self.seed, "remote", "add", "origin", str(self.origin), env=env)
        git(self.seed, "push", "--quiet", "origin", "main", env=env)
        git(self.seed, "checkout", "--quiet", "-b", BASE, env=env)
        write_files(self.seed, {"Codes/readiness/notes.md": "# Notes\n"})
        git(self.seed, "add", "-A", env=env)
        git(self.seed, "commit", "--quiet", "-m", "Work on prep", env=env)
        git(self.seed, "push", "--quiet", "origin", BASE, env=env)
        git(self.seed, "push", "--quiet", "origin", f"{BASE}:label-work",
            env=env)
        self.checkout.parent.mkdir(parents=True)
        git(self.tmp, "clone", "--quiet", "--branch", BASE, str(self.origin),
            str(self.checkout), env=env)
        helper = ("!f() { test \"$1\" = get && echo username=x-access-token "
                  f"&& echo password={FAKE_TOKEN}; }}; f")
        git(self.checkout, "config", "credential.helper", helper, env=env)
        self.metadata.mkdir(parents=True)
        self.github = FakeGitHub(self.origin, self.tmp)
        return self

    def tools(self, confirm=None, **kwargs):
        options = dict(avoid=(self.survey,), metadata_dir=self.metadata,
                       survey_id="THA_2003_LFS", work_dir=self.work,
                       ledger_path=self.ledger, git_exe=REAL_GIT,
                       repository=REPOSITORY, opener=self.github,
                       confirm=confirm or Keyboard("yes"), test_seconds=120)
        options.update(kwargs)
        tools = code_change.CodeChangeTools(self.checkout, **options)
        tools._sleep = lambda seconds: None
        return tools

    def push_commit(self, branch: str, files: dict, message: str,
                    new_branch_from: str | None = None) -> str:
        """A commit on origin, made from a scratch clone, as another writer."""
        env = dict(os.environ, **self.env)
        work = Path(tempfile.mkdtemp(dir=self.tmp))
        git(work, "clone", "--quiet", str(self.origin), "c", env=env)
        clone = work / "c"
        if new_branch_from:
            git(clone, "checkout", "--quiet", "-b", branch,
                f"origin/{new_branch_from}", env=env)
        else:
            git(clone, "checkout", "--quiet", branch, env=env)
        write_files(clone, files)
        git(clone, "add", "-A", env=env)
        git(clone, "commit", "--quiet", "-m", message, env=env)
        git(clone, "push", "--quiet", "origin", branch, env=env)
        return git(clone, "rev-parse", "HEAD", env=env)

    def push_link(self, branch: str, rel: str, points_to: Path,
                  message: str) -> str | None:
        """A commit on origin that adds a symbolic link, as another writer.

        None when this machine cannot make a link (Windows without the
        right to make one).
        """
        env = dict(os.environ, **self.env)
        work = Path(tempfile.mkdtemp(dir=self.tmp))
        git(work, "clone", "--quiet", "--branch", branch, str(self.origin),
            "c", env=env)
        clone = work / "c"
        link = clone / rel
        link.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(str(points_to), str(link))
        except (OSError, NotImplementedError):
            return None
        git(clone, "add", "--", rel, env=env)
        git(clone, "commit", "--quiet", "-m", message, env=env)
        git(clone, "push", "--quiet", "origin", branch, env=env)
        return git(clone, "rev-parse", "HEAD", env=env)

    def origin_sha(self, branch: str) -> str | None:
        return self.github.sha(branch)

    def origin_file(self, branch: str, rel: str) -> str | None:
        done = subprocess.run([REAL_GIT, "show", f"refs/heads/{branch}:{rel}"],
                              cwd=self.origin, capture_output=True, text=True)
        return done.stdout if done.returncode == 0 else None

    def origin_diff_names(self, left: str, right: str) -> list[str]:
        return [line for line in git(self.origin, "diff", "--name-only",
                                     left, right).splitlines() if line]
