#!/usr/bin/env python3
"""Fetch live GLD Country Survey Details markdown from GitHub main."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

API_ROOT = "https://api.github.com/repos/worldbank/gld/contents"
BASE_PATH = "Support/B - Country Survey Details"


def api_json(path: str) -> Any:
    encoded = urllib.parse.quote(path, safe="/")
    request = urllib.request.Request(
        f"{API_ROOT}/{encoded}?ref=main",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "gld-step4"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "gld-step4"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def normalized_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def select_survey_folder(country: str, survey: str) -> dict[str, Any] | None:
    entries = api_json(f"{BASE_PATH}/{country}")
    directories = [entry for entry in entries if entry.get("type") == "dir"]
    exact = [entry for entry in directories if entry["name"].casefold() == survey.casefold()]
    if len(exact) == 1:
        return exact[0]
    normalized = [
        entry for entry in directories
        if normalized_name(entry["name"]) == normalized_name(survey)
    ]
    return normalized[0] if len(normalized) == 1 else None


def collect_markdown(path: str) -> list[dict[str, Any]]:
    entries = api_json(path)
    files: list[dict[str, Any]] = []
    for entry in entries:
        if entry.get("type") == "dir":
            files.extend(collect_markdown(entry["path"]))
        elif entry.get("type") == "file" and entry["name"].lower().endswith(".md"):
            files.append(entry)
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch GLD Country Survey Details context")
    parser.add_argument("--country", required=True)
    parser.add_argument("--survey", required=True)
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        folder = select_survey_folder(args.country.upper(), args.survey)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        manifest: dict[str, Any] = {
            "schema_version": "gld-country-context-draft-1",
            "branch": "main",
            "country": args.country.upper(),
            "survey": args.survey,
            "matched_folder": folder["path"] if folder else None,
            "files": [],
        }
        if folder:
            for item in collect_markdown(folder["path"]):
                content = download(item["download_url"])
                relative = Path(item["path"]).relative_to(folder["path"])
                destination = args.out_dir / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(content)
                manifest["files"].append({
                    "path": str(relative).replace("\\", "/"),
                    "source_url": item["html_url"],
                    "sha256": hashlib.sha256(content).hexdigest(),
                })
        manifest_path = args.out_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    except (OSError, ValueError, urllib.error.URLError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote {manifest_path}")
    print(f"Context markdown files: {len(manifest['files'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
