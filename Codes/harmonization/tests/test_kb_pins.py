"""Every active VAR page has a pin, and every pin holds.

Added (2026-10-09, kb-k0). Owner, 2026-10-09: "I want to create a way for
the agents, all of them, to refine the knowledge base, the VARs, make a pull
request, update contracts, and show it to me". To "Pin every active page
once", the owner answered "Yes, as recommended". So schema-sources.json now
has an override for each active variable. A later change to the page of one
variable then changes only the pin line of that variable.

A pin is the override of one variable in schema-sources.json: the commit
whose page the contract reads. The checks of this file:

- each active variable has a pin, and each pin names an active or a
  deferred variable;
- each pin names a commit of the repository;
- a pin on the branch "harmonization-2" is an ancestor of HEAD. A squash or
  a rebase of a pull request gives the page commit a new hash, and the pin
  then names a commit outside the history;
- the page at each pin is the page in the tree;
- each contract names its pin and the SHA-256 of the page at the pin.

Each check runs in both directions: the repository passes, and temporary
git repositories with INVENTED pages make each check fail. No model call
and no network call happen.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import schema_catalog as catalog  # noqa: E402

BRANCH = "harmonization-2"


def git(repo, *args, env=None):
    return subprocess.run(["git", *args], cwd=str(repo), capture_output=True,
                          env=env, stdin=subprocess.DEVNULL)


def pin_problems(repo: Path, schema: Path, env=None) -> list[str]:
    """Each problem of the pins of the schema folder ``schema`` in ``repo``."""
    sources = json.loads((schema / "schema-sources.json").read_text(encoding="utf-8"))
    files = sources["files"]
    overrides = sources.get("source_overrides", {})
    known = set(files) | set(sources.get("deferred_variables", []))
    found = [f"{variable}: no pin" for variable in files if variable not in overrides]
    for variable, pin in overrides.items():
        commit = pin.get("commit", "")
        if variable not in known:
            found.append(f"{variable}: a pin of no active or deferred variable")
        if git(repo, "cat-file", "-e", commit + "^{commit}", env=env).returncode:
            found.append(f"{variable}: the pin {commit} is no commit of the repository")
            continue
        if pin.get("branch") == BRANCH and git(
                repo, "merge-base", "--is-ancestor", commit, "HEAD", env=env).returncode:
            found.append(f"{variable}: the pin {commit} is not in the history of HEAD")
        if variable not in files:
            continue
        shown = git(repo, "show", f"{commit}:{files[variable]}", env=env)
        if shown.returncode:
            found.append(f"{variable}: the pin {commit} has no {files[variable]}")
            continue
        if shown.stdout != (repo / files[variable]).read_bytes():
            found.append(f"{variable}: the page at the pin differs from the page in the tree")
        path = schema / "contract schema" / f"contract_{variable}.json"
        source = json.loads(path.read_text(encoding="utf-8"))["x-gld"]["source"]
        if source["commit"] != commit:
            found.append(f"{variable}: the contract names {source['commit']}, not the pin")
        if source["sha256"] != hashlib.sha256(shown.stdout).hexdigest():
            found.append(f"{variable}: the contract names another hash of the page")
    return found


class TheRepositoryTests(unittest.TestCase):

    def test_every_active_page_has_a_pin_that_holds(self):
        self.assertEqual([], pin_problems(catalog.REPO, catalog.ROOT))

    def test_the_audit_names_the_same_pins(self):
        sources = json.loads((catalog.ROOT / "schema-sources.json").read_text())
        audit = json.loads((catalog.ROOT / "contract-output-audit.json").read_text())
        self.assertEqual(sources["source_overrides"],
                         audit["catalog_guidance_baseline"]["variable_overrides"])
        self.assertEqual(sorted(sources["source_overrides"]),
                         list(sources["source_overrides"]))


class TheTemporaryRepositoryTests(unittest.TestCase):
    """A repository with two INVENTED pages, alpha and beta."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name) / "repo"
        self.schema = self.repo / "S"
        config = Path(folder.name) / "gitconfig"
        config.write_text("[user]\n\tname = Test\n\temail = test@example.invalid\n"
                          "[commit]\n\tgpgsign = false\n", encoding="utf-8")
        self.env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(config))
        self.repo.mkdir()
        self.run_git("init", "--quiet", "-b", BRANCH)
        self.write("S/A/VAR-alpha.md", "# alpha\n\nAn invented rule.\n")
        self.write("S/A/VAR-beta.md", "# beta\n\nAnother invented rule.\n")
        page_commit = self.commit("pages", "S/A")
        self.sources = {"files": {"alpha": "S/A/VAR-alpha.md", "beta": "S/A/VAR-beta.md"},
                        "deferred_variables": ["gamma"], "source_overrides": {}}
        for variable in ("alpha", "beta"):
            self.pin(variable, page_commit)
        self.commit("pins", "S")

    def run_git(self, *args):
        done = git(self.repo, *args, env=self.env)
        self.assertEqual(0, done.returncode, done.stderr.decode())
        return done.stdout.decode().strip()

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message, *paths):
        self.run_git("add", "--", *paths)
        self.run_git("commit", "--quiet", "-m", message)
        return self.run_git("rev-parse", "HEAD")

    def pin(self, variable, commit):
        """Pin ``variable`` to ``commit`` and write its contract."""
        self.sources["source_overrides"][variable] = {"commit": commit, "branch": BRANCH}
        self.write("S/schema-sources.json", json.dumps(self.sources, indent=2) + "\n")
        page = (self.repo / self.sources["files"][variable]).read_bytes()
        source = {"commit": commit, "sha256": hashlib.sha256(page).hexdigest()}
        self.write(f"S/contract schema/contract_{variable}.json",
                   json.dumps({"x-gld": {"source": source}}, indent=2) + "\n")

    def problems(self):
        return pin_problems(self.repo, self.schema, env=self.env)

    def change_alpha_on_a_branch(self):
        """A KB change of alpha on the branch kb/alpha: a page commit, then a
        pin commit. HEAD goes back to harmonization-2."""
        self.run_git("checkout", "--quiet", "-b", "kb/alpha")
        self.write("S/A/VAR-alpha.md", "# alpha\n\nAn invented rule.\n\nAn added rule.\n")
        page_commit = self.commit("page", "S/A")
        self.pin("alpha", page_commit)
        self.commit("pin", "S")
        self.run_git("checkout", "--quiet", BRANCH)
        return page_commit

    def test_the_repository_passes(self):
        self.assertEqual([], self.problems())

    def test_a_merge_commit_keeps_the_pin_in_the_history(self):
        self.change_alpha_on_a_branch()
        self.run_git("merge", "--quiet", "--no-ff", "-m", "Merge kb/alpha", "kb/alpha")
        self.assertEqual([], self.problems())

    def test_a_squash_puts_the_pin_outside_the_history(self):
        page_commit = self.change_alpha_on_a_branch()
        self.run_git("merge", "--quiet", "--squash", "kb/alpha")
        self.run_git("commit", "--quiet", "-m", "Squash kb/alpha")
        self.assertEqual([f"alpha: the pin {page_commit} is not in the history of HEAD"],
                         self.problems())

    def test_a_missing_pin_fails(self):
        del self.sources["source_overrides"]["beta"]
        self.write("S/schema-sources.json", json.dumps(self.sources, indent=2) + "\n")
        self.assertEqual(["beta: no pin"], self.problems())

    def test_an_extra_pin_fails(self):
        head = self.run_git("rev-parse", "HEAD")
        self.sources["source_overrides"]["delta"] = {"commit": head, "branch": BRANCH}
        self.write("S/schema-sources.json", json.dumps(self.sources, indent=2) + "\n")
        self.assertEqual(["delta: a pin of no active or deferred variable"],
                         self.problems())

    def test_a_pin_of_a_deferred_variable_passes(self):
        head = self.run_git("rev-parse", "HEAD")
        self.sources["source_overrides"]["gamma"] = {"commit": head, "branch": BRANCH}
        self.write("S/schema-sources.json", json.dumps(self.sources, indent=2) + "\n")
        self.assertEqual([], self.problems())

    def test_a_pin_that_is_no_commit_fails(self):
        self.sources["source_overrides"]["beta"]["commit"] = "1" * 40
        self.write("S/schema-sources.json", json.dumps(self.sources, indent=2) + "\n")
        self.assertEqual([f"beta: the pin {'1' * 40} is no commit of the repository"],
                         self.problems())

    def test_a_page_that_differs_from_its_pin_fails(self):
        self.write("S/A/VAR-alpha.md", "# alpha\n\nAn invented rule, changed by hand.\n")
        self.assertEqual(["alpha: the page at the pin differs from the page in the tree"],
                         self.problems())

    def test_a_contract_that_names_another_commit_fails(self):
        path = self.schema / "contract schema" / "contract_beta.json"
        contract = json.loads(path.read_text(encoding="utf-8"))
        other = self.run_git("rev-parse", "HEAD")
        contract["x-gld"]["source"]["commit"] = other
        path.write_text(json.dumps(contract), encoding="utf-8")
        self.assertEqual([f"beta: the contract names {other}, not the pin"], self.problems())

    def test_a_contract_with_another_page_hash_fails(self):
        path = self.schema / "contract schema" / "contract_alpha.json"
        contract = json.loads(path.read_text(encoding="utf-8"))
        contract["x-gld"]["source"]["sha256"] = "0" * 64
        path.write_text(json.dumps(contract), encoding="utf-8")
        self.assertEqual(["alpha: the contract names another hash of the page"],
                         self.problems())


if __name__ == "__main__":
    unittest.main()
