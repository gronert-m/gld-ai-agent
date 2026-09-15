"""Small GitHub transport for temporary, read-only diagnostic requests.

The API changes mailbox files without pulling or changing the checkout used by
a running pipeline. Deletion removes current files, not their Git history.
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = "runs/diagnostics"
REQUESTS = f"{ROOT}/requests"
RESULTS = f"{ROOT}/results"
TTL_SECONDS = 900
MAX_DOCUMENT_BYTES = 160_000
ID_PATTERN = re.compile(r"[0-9a-f]{32}")
RUN_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
MACHINE_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


class MailboxError(RuntimeError):
    pass


class InvalidDocumentError(MailboxError):
    """A bad individual file must not prevent other requests being answered."""


def utcnow():
    return datetime.now(timezone.utc)


def stamp(value):
    return value.astimezone(timezone.utc).isoformat()


def parse_time(value):
    if not isinstance(value, str):
        raise ValueError("missing timestamp")
    when = datetime.fromisoformat(value)
    if when.tzinfo is None:
        raise ValueError("timestamps must include their UTC offset")
    return when.astimezone(timezone.utc)


def valid_id(value):
    return isinstance(value, str) and ID_PATTERN.fullmatch(value) is not None


def validate_request(request, *, now=None):
    now = now or utcnow()
    if not isinstance(request, dict) or set(request) != {
        "version", "id", "operation", "machine", "run_id", "sample_seconds",
        "created_at", "expires_at",
    }:
        raise ValueError("unexpected diagnostic request fields")
    if request["version"] != 1 or request["operation"] != "snapshot":
        raise ValueError("only version 1 snapshot requests are supported")
    if not valid_id(request["id"]):
        raise ValueError("invalid diagnostic id")
    if not isinstance(request["machine"], str) or not MACHINE_PATTERN.fullmatch(request["machine"]):
        raise ValueError("invalid target machine")
    run_id = request["run_id"]
    if run_id is not None and (not isinstance(run_id, str) or not RUN_PATTERN.fullmatch(run_id)):
        raise ValueError("invalid pipeline run id")
    seconds = request["sample_seconds"]
    if type(seconds) is not int or not 0 <= seconds <= 30:
        raise ValueError("sample_seconds must be an integer from 0 to 30")
    created, expires = parse_time(request["created_at"]), parse_time(request["expires_at"])
    if not 0 < (expires - created).total_seconds() <= TTL_SECONDS:
        raise ValueError("diagnostic lifetime must be at most 15 minutes")
    if created > now + timedelta(seconds=60):
        raise ValueError("request creation time is in the future; check the clocks")
    return request


def new_request(machine, run_id=None, sample_seconds=20, *, now=None):
    now = now or utcnow()
    request = dict(version=1, id=uuid.uuid4().hex, operation="snapshot",
                   machine=machine, run_id=run_id, sample_seconds=sample_seconds,
                   created_at=stamp(now), expires_at=stamp(now + timedelta(seconds=TTL_SECONDS)))
    return validate_request(request, now=now)


def document_bytes(document):
    raw = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise MailboxError("diagnostic document exceeds the size limit")
    return raw


def git_read(repo, args):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never",
               GIT_OPTIONAL_LOCKS="0")
    try:
        done = subprocess.run(["git", *args], cwd=repo, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=10, stdin=subprocess.DEVNULL, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MailboxError("could not read local Git configuration") from exc
    if done.returncode:
        raise MailboxError("could not read local Git configuration")
    return done.stdout.strip()


def repository_settings(repo):
    remote = git_read(repo, ["remote", "get-url", "origin"])
    match = re.fullmatch(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?", remote)
    if not match:
        raise MailboxError("diagnostics require a github.com origin without embedded credentials")
    branch = git_read(repo, ["symbolic-ref", "--quiet", "--short", "HEAD"])
    if not branch or branch.startswith("-"):
        raise MailboxError("diagnostics require a checked-out branch")
    return match.group(1), branch


def github_token(repo, repository):
    """Reuse local Git credentials; never print or persist their contents."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    try:
        done = subprocess.run(
            ["git", "credential", "fill"], cwd=repo,
            input=f"protocol=https\nhost=github.com\npath={repository}.git\n\n",
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=15, env=env,
        )
        fields = dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)
        if done.returncode == 0 and fields.get("password"):
            return fields["password"]
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        done = subprocess.run(["gh", "auth", "token", "--hostname", "github.com"],
                              cwd=repo, capture_output=True, text=True,
                              timeout=10, stdin=subprocess.DEVNULL, env=env)
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    raise MailboxError("GitHub credentials are unavailable to this account; sign in locally with Git or gh")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Authentication must never follow a redirect to a different host.
        return None


class GitHubMailbox:
    def __init__(self, repository, branch, token):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise MailboxError("invalid GitHub repository")
        self.repository, self.branch = repository, branch
        self._token = token
        self._open = urllib.request.build_opener(NoRedirect()).open

    @classmethod
    def from_repo(cls, repo, branch=None):
        repository, current_branch = repository_settings(repo)
        if branch is not None:
            git_read(repo, ["check-ref-format", "--branch", branch])
        return cls(repository, branch or current_branch, github_token(repo, repository))

    def check_access(self):
        """Distinguish an empty queue from a missing branch or inaccessible repo."""
        for suffix in ("", "/branches/" + urllib.parse.quote(self.branch, safe="")):
            request = urllib.request.Request(
                f"https://api.github.com/repos/{self.repository}{suffix}",
                headers={"Authorization": f"Bearer {self._token}",
                         "Accept": "application/vnd.github+json", "User-Agent": "gld-diagnostics"})
            try:
                with self._open(request, timeout=15) as response:
                    raw = response.read(500_001)
                    if len(raw) > 500_000:
                        raise ValueError()
                    data = json.loads(raw)
            except (OSError, ValueError):
                raise MailboxError("GitHub repository or mailbox branch is inaccessible") from None
            if not isinstance(data, dict):
                raise MailboxError("invalid GitHub repository response")
            if not suffix and (data.get("private") is not True or
                               data.get("permissions", {}).get("push") is not True):
                raise MailboxError("diagnostics require write access to a private repository")

    def _api(self, method, path, body=None):
        if path not in (REQUESTS, RESULTS) and not re.fullmatch(
            rf"{ROOT}/(?:requests|results)/[0-9a-f]{{32}}\.json", path
        ):
            raise MailboxError("path is outside the diagnostic mailbox")
        url = f"https://api.github.com/repos/{self.repository}/contents/{path}"
        if method == "GET":
            url += "?" + urllib.parse.urlencode({"ref": self.branch})
        headers = {"Authorization": f"Bearer {self._token}",
                   "Accept": "application/vnd.github+json",
                   "User-Agent": "gld-diagnostics", "Content-Type": "application/json"}
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self._open(request, timeout=15) as response:
                raw = response.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise MailboxError("GitHub response exceeds the size limit")
                return json.loads(raw)
        except urllib.error.HTTPError as exc:
            if method == "GET" and exc.code == 404:
                return None
            raise MailboxError(f"GitHub {method} failed (HTTP {exc.code})") from None
        except (OSError, ValueError) as exc:
            raise MailboxError(f"GitHub {method} could not complete") from None

    def list_files(self, folder):
        data = self._api("GET", folder)
        if data is None:
            return []
        if not isinstance(data, list):
            raise MailboxError("GitHub mailbox path is not a directory")
        return sorted((item["path"] for item in data
                       if item.get("type") == "file" and
                       re.fullmatch(r"[0-9a-f]{32}\.json", item.get("name", "")) and
                       item.get("path") == f"{folder}/{item['name']}"))

    def get(self, path):
        data = self._api("GET", path)
        if data is None:
            return None
        try:
            if data["type"] != "file" or data["encoding"] != "base64" or data["size"] > MAX_DOCUMENT_BYTES:
                raise ValueError()
            raw = base64.b64decode(data["content"])
            if len(raw) > MAX_DOCUMENT_BYTES:
                raise ValueError()
            document = json.loads(raw)
            if not isinstance(document, dict):
                raise ValueError()
            return document, data["sha"]
        except (KeyError, TypeError, ValueError):
            raise InvalidDocumentError("invalid or oversized diagnostic document") from None

    def get_sha(self, path):
        # Cleanup must also work for malformed JSON: deleting an explicitly
        # identified diagnostic file does not require parsing its payload.
        data = self._api("GET", path)
        if data is None:
            return None
        if not isinstance(data, dict) or data.get("type") != "file" or not isinstance(data.get("sha"), str):
            raise InvalidDocumentError("diagnostic path is not a file")
        return data["sha"]

    def put_new(self, path, document):
        raw = document_bytes(document)
        body = dict(message="Queue diagnostic" if path.startswith(REQUESTS + "/") else "Return diagnostic",
                    branch=self.branch, content=base64.b64encode(raw).decode("ascii"))
        for attempt in range(3):
            try:
                self._api("PUT", path, body)
                return
            except MailboxError:
                # A lost response may mean GitHub accepted the write. Read back
                # before retrying; never replace another writer's document.
                found = self.get(path)
                if found:
                    if found[0] == document:
                        return
                    raise MailboxError("diagnostic id already has different content") from None
                if attempt == 2:
                    raise

    def delete(self, path, sha):
        for attempt in range(3):
            try:
                self._api("DELETE", path, dict(message="Remove temporary diagnostic", branch=self.branch, sha=sha))
                return
            except MailboxError:
                current_sha = self.get_sha(path)
                if current_sha is None:
                    return
                if current_sha != sha:
                    raise MailboxError("diagnostic changed during cleanup; retained for inspection") from None
                if attempt == 2:
                    raise


def cleanup(client, diagnostic_id):
    if not valid_id(diagnostic_id):
        raise ValueError("invalid diagnostic id")
    # Withdraw the request before removing its answer so later ticks cannot
    # interpret a deleted answer as a request to sample the machine again.
    for folder in (REQUESTS, RESULTS):
        path = f"{folder}/{diagnostic_id}.json"
        sha = client.get_sha(path)
        if sha is not None:
            client.delete(path, sha)
