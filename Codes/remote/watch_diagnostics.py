#!/usr/bin/env python3
"""Answer one read-only diagnostic through GitHub, independently of prep.

Run once a minute as the separate GLD diagnostics scheduled task. This worker
does not pull, checkout, rebase, or run pipeline commands.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
from pathlib import Path

from diagnostic_mailbox import (
    GitHubMailbox, MailboxError, InvalidDocumentError, REQUESTS, RESULTS, cleanup, document_bytes,
    parse_time, stamp, utcnow, valid_id, validate_request,
)


def validate_response(document):
    if not isinstance(document, dict) or document.get("version") != 1:
        raise ValueError("invalid diagnostic response")
    request = validate_request(document.get("request"))
    if document.get("id") != request["id"] or not isinstance(document.get("request_sha"), str):
        raise ValueError("response does not identify its request")
    parse_time(document.get("finished_at"))
    if not isinstance(document.get("snapshot"), dict):
        raise ValueError("missing diagnostic snapshot")
    snapshot = document["snapshot"]
    if not isinstance(snapshot.get("console"), str) or type(snapshot.get("exit_code")) is not int:
        raise ValueError("invalid diagnostic snapshot")
    return request


def acquire_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise MailboxError("diagnostic lock must not be a symbolic link")
    stream = path.open("a+b")
    try:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return stream
    except OSError:
        stream.close()
        return None


def tick(client, repo, machine, *, collector=None, now=utcnow):
    if collector is None:
        from diagnostic_snapshot import collect_snapshot
        collector = collect_snapshot
    spool = repo / "runs" / ".diagnostics"
    if spool.is_symlink():
        raise MailboxError("diagnostic cache must not be a symbolic link")
    spool.mkdir(parents=True, exist_ok=True)
    failed = False
    invalid_paths = set()

    def read(path):
        nonlocal failed
        try:
            return client.get(path)
        except InvalidDocumentError:
            invalid_paths.add(path)
            failed = True
            print(f"Invalid diagnostic file retained for cleanup: {path}")
            return None
    for temporary in spool.glob("*.tmp"):
        if valid_id(temporary.stem) and not temporary.is_symlink():
            # A prior tick may have stopped before completing its atomic save.
            temporary.unlink(missing_ok=True)
    # A disconnected reader can leave an answer behind. Expiry and orphan
    # cleanup inspect answers too, rather than depending on a request file.
    for path in client.list_files(RESULTS):
        found = read(path)
        if not found:
            continue
        response, sha = found
        try:
            request = validate_response(response)
            if Path(path).stem != request["id"]:
                raise ValueError("filename does not match response")
        except ValueError:
            print("Retained an invalid diagnostic response for inspection.")
            failed = True
            continue
        if request["machine"].casefold() != machine.casefold():
            continue
        request_path = f"{REQUESTS}/{request['id']}.json"
        if parse_time(request["expires_at"]) <= now():
            cleanup(client, request["id"])
        elif read(request_path) is None and request_path not in invalid_paths:
            client.delete(path, sha)

    candidates = []
    for path in client.list_files(REQUESTS):
        found = read(path)
        if not found:
            continue
        request, sha = found
        try:
            validate_request(request, now=now())
            if Path(path).stem != request["id"]:
                raise ValueError("filename does not match request")
        except ValueError:
            print("Refused an invalid diagnostic request; no command ran.")
            failed = True
            continue
        if request["machine"].casefold() != machine.casefold():
            continue
        if parse_time(request["expires_at"]) <= now():
            cleanup(client, request["id"])
            continue
        result_path = f"{RESULTS}/{request['id']}.json"
        result = read(result_path)
        if result_path in invalid_paths:
            continue
        if result:
            try:
                validate_response(result[0])
                if result[0]["request_sha"] != sha or result[0]["request"] != request:
                    raise ValueError("response belongs to a different request revision")
            except ValueError:
                print("Retained a mismatched diagnostic response; no new sample ran.")
                failed = True
            continue
        candidates.append((path, request, sha))

    for path in spool.glob("*.json"):
        if path.is_symlink() or not valid_id(path.stem):
            continue
        try:
            if path.stat().st_size > 160_000:
                raise ValueError("oversized cached diagnostic")
            response = json.loads(path.read_text(encoding="utf-8"))
            request = validate_response(response)
            if parse_time(request["expires_at"]) <= now() or read(f"{REQUESTS}/{path.stem}.json") is None:
                path.unlink()
        except (ValueError, OSError):
            # This directory holds only this worker's disposable cache.
            path.unlink(missing_ok=True)

    if not candidates:
        return 1 if failed else 0
    path, request, sha = min(candidates, key=lambda item: item[1]["created_at"])
    cache = spool / f"{request['id']}.json"
    if cache.is_symlink():
        raise MailboxError("cached diagnostic must not be a symbolic link")
    response = None
    if cache.exists():
        try:
            response = json.loads(cache.read_text(encoding="utf-8"))
            validate_response(response)
            if response["request_sha"] != sha or response["request"] != request:
                response = None
        except ValueError:
            response = None
    if response is None:
        print(f"Sampling {request['id']} on {machine}.", flush=True)
        try:
            snapshot = collector(repo, run_id=request["run_id"], sample_seconds=request["sample_seconds"])
        except Exception as exc:
            snapshot = {"exit_code": 1, "console": f"Diagnostic collection failed ({type(exc).__name__})."}
        response = dict(version=1, id=request["id"], request=request, request_sha=sha,
                        finished_at=stamp(now()), snapshot=snapshot)
        validate_response(response)
        raw = document_bytes(response)
        temporary = cache.with_suffix(".tmp")
        if temporary.is_symlink():
            raise MailboxError("cached diagnostic must not be a symbolic link")
        temporary.write_bytes(raw)
        temporary.replace(cache)
    current = read(path)
    if not current or current[1] != sha or parse_time(request["expires_at"]) <= now():
        cache.unlink(missing_ok=True)
        print("Request was withdrawn, changed, or expired; no response published.")
        return 1 if failed else 0
    client.put_new(f"{RESULTS}/{request['id']}.json", response)
    cache.unlink(missing_ok=True)
    print(f"Returned {request['id']} (diagnostic exit {response['snapshot']['exit_code']}).")
    return 1 if failed or response["snapshot"]["exit_code"] != 0 else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args(argv)
    repo = args.repo.resolve()
    lock = None
    try:
        lock = acquire_lock(repo / "runs" / ".diagnostics.lock")
        if lock is None:
            print("Another diagnostic tick is running.")
            return 0
        client = GitHubMailbox.from_repo(repo)
        client.check_access()
        return tick(client, repo, platform.node())
    except (MailboxError, OSError, ValueError) as exc:
        print(f"Diagnostics failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if lock is not None:
            lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
