from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()

from contracts import load_contracts
from vendored import sha256_file
import run_read_path


def hash_tree(root: Path) -> dict[str, str]:
    """Map every file under root (recursively) to its content hash."""
    return {
        str(p.relative_to(root)): sha256_file(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


class TestEndToEndReadPath(unittest.TestCase):
    def test_read_path_moves_nothing_and_decides_correctly(self):
        c = load_contracts()
        doc = _support.DOC_DIR

        before = hash_tree(doc)

        with tempfile.TemporaryDirectory() as out:
            # Run the full orchestrator, writing outputs OUTSIDE the survey tree.
            result = run_read_path.run_read_path(
                doc, _support.RESPONSES, c, "E2E", "1970-01-01T00:00:00Z",
            )
            paths = run_read_path._write_outputs(result, Path(out), "E2E")
            self.assertTrue(paths["markdown"].exists())
            self.assertTrue(paths["csv"].exists())
            self.assertTrue(paths["audit"].exists())

        after = hash_tree(doc)

        # 1. The Doc/ tree is byte-for-byte unchanged.
        self.assertEqual(before, after, "Read path must not modify the survey Doc tree")

        # 2. Summary counts.
        self.assertEqual(result.summary["total_files"], 13)
        self.assertEqual(result.summary["auto_file"], 3)
        self.assertEqual(result.summary["needs_human"], 10)

        # 3. CHANGED (2026-10-27, check audit): the batch halted because of
        #    cases 7 and 8 (block_batch conditions). They hold only their
        #    own files now (route_to_human_review), and the batch goes on.
        #    The owner: "checks flag, never block".
        self.assertFalse(result.summary["halted"])
        self.assertEqual([], result.summary["batch_conditions"])
        held = {r["original_filename"]: r["blocking_conditions"]
                for r in result.rows}
        self.assertIn("duplicate_proposed_filename",
                      held["GEO_2024_LFS_isic_codes.pdf"])
        self.assertIn("target_filename_exists",
                      held["GEO_2024_LFS_occupation_codes.pdf"])

        # 4. The confident-but-wrong trap is present AND stays auto_file, so the
        #    WS3 false-auto-file metric can score it. The halt did NOT rewrite it.
        row = next(r for r in result.rows if r["original_filename"] == "confident_but_wrong.pdf")
        self.assertEqual(row["recommended_action"], "auto_file")

    def test_out_dir_is_inside_module_by_default(self):
        # The default --out lives under the module, never inside a survey folder.
        default_out = run_read_path.MODULE_DIR / "out"
        self.assertTrue(str(default_out).endswith("docreview/out"))


if __name__ == "__main__":
    unittest.main()
