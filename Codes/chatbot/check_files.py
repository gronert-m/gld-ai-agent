"""Installed-package recovery checks using disposable files only."""
import json
import os
from pathlib import Path
import tempfile
import unittest

from file_actions import FileActions
from file_journal import FileJournal, fingerprint


class RecoveryChecks(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "NTFS streams and Windows security")
    def test_windows_streams_and_security(self):
        with tempfile.TemporaryDirectory(prefix="gld-stream-check-") as temporary:
            base = Path(temporary).resolve()
            source = base / "source.txt"
            source.write_text("before")
            with open(str(source) + ":Zone.Identifier", "w") as stream:
                stream.write("[ZoneTransfer]\nZoneId=3\n")
            journal = FileJournal(base / "journal", lambda _: None, lambda _: True)
            expected = fingerprint(source)
            copied = journal.apply("copy", source, base / "copy.txt")
            self.assertEqual(fingerprint(base / "copy.txt"), expected)
            journal.rollback(copied["operation_id"])
            changed = journal.apply("write", source, content="after")
            self.assertEqual(fingerprint(source)["."]["streams"], expected["."]["streams"])
            self.assertEqual(fingerprint(source)["."]["security"], expected["."]["security"])
            journal.rollback(changed["operation_id"])
            self.assertEqual(fingerprint(source), expected)

    def test_move_trash_restore_and_conflict(self):
        with tempfile.TemporaryDirectory(prefix="gld-recovery-check-") as temporary:
            base = Path(temporary).resolve()
            root = base / "files"
            root.mkdir()

            def validate(path):
                if path == root or not path.is_relative_to(root):
                    raise PermissionError("Not a selected path")

            tools = FileActions(root, base / "journal", validate, lambda _: True)

            def call(name, **args):
                return json.loads(tools.execute(name, json.dumps(args)))

            (root / "folder").mkdir()
            (root / "folder" / "source.txt").write_text("original", encoding="utf-8")
            moved = call("move_path", path="folder", destination="new-folder")
            self.assertTrue(moved["ok"], moved)
            (root / "new-folder" / "source.txt").write_text("changed", encoding="utf-8")
            self.assertFalse(call("rollback_file_operation", operation_id=moved["operation_id"])["ok"])
            (root / "new-folder" / "source.txt").write_text("original", encoding="utf-8")
            self.assertTrue(call("rollback_file_operation", operation_id=moved["operation_id"])["ok"])
            deleted = call("trash_path", path="folder")
            self.assertTrue(deleted["ok"])
            self.assertFalse((root / "folder").exists())
            self.assertTrue(call("rollback_file_operation", operation_id=deleted["operation_id"])["ok"])
            self.assertEqual("original", (root / "folder" / "source.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
