from __future__ import annotations
import sys, unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
import core.quality_gates as gates
class QualityGateTests(unittest.TestCase):
    def test_fails_when_issue_threshold_exceeded(self):
        with patch.object(gates,"read_json",return_value={"run_id":"x","download_failures":0,"issues":1,"parsed_files":1,"segments":2}),patch.object(gates,"read_jsonl",side_effect=[[{"source_file":"a.do","source_sha256_verified":True,"git_blob_sha_verified":True,"complete_segments":2}],[],[]]):
            self.assertEqual("failed",gates.evaluate_run(Path("memory-run"),max_issues=0)["status"])
if __name__=="__main__": unittest.main()