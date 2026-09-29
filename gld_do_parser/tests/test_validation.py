from __future__ import annotations
import sys, unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
import core.validation_core as validation
class ValidationTests(unittest.TestCase):
    def test_detects_missing_required_field_and_wrong_blob(self):
        corpus=[{"segment_id":"x","source_path":"GLD/a.do","git_blob_sha":"wrong"}]
        catalog=[{"path":"GLD/a.do","git_blob_sha":"right"}]
        with patch.object(validation,"read_jsonl",side_effect=[(corpus,[]),(catalog,[])]):
            summary,failures=validation.validate_corpus(Path("memory-corpus.jsonl"),Path("memory-catalog.jsonl"))
        self.assertEqual("failed",summary["status"]); self.assertEqual("required_fields",failures[0]["check"])
if __name__=="__main__": unittest.main()