from __future__ import annotations
import sys, unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from core.parser_core import git_blob_sha
import scripts.sync_gld_corpus as sync

def source_bytes(variable: str) -> bytes:
    return ("* 1.3 Merge Household and People files\n" f"*<_{variable}_>\n" f"gen byte {variable} = .\n" f"*</_{variable}_>\n").encode()

class SyncTests(unittest.TestCase):
    def test_change_classification(self):
        previous=[{"path":"GLD/a.do","git_blob_sha":"one"},{"path":"GLD/old.do","git_blob_sha":"same"},{"path":"GLD/deleted.do","git_blob_sha":"gone"}]
        current=[{"path":"GLD/a.do","git_blob_sha":"two"},{"path":"GLD/renamed.do","git_blob_sha":"same"},{"path":"GLD/new.do","git_blob_sha":"new"}]
        result={item["path"]:item["change_type"] for item in sync.classify(current,previous)}
        self.assertEqual("modified",result["GLD/a.do"]); self.assertEqual("renamed",result["GLD/renamed.do"]); self.assertEqual("new",result["GLD/new.do"]); self.assertEqual("deleted",result["GLD/deleted.do"])

    def test_full_sync_incrementally_adds_replaces_and_deletes(self):
        a,b,c="AAA_2020_TEST_V01_M_V01_A_GLD_ALL.do","BBB_2020_TEST_V01_M_V01_A_GLD_ALL.do","CCC_2020_TEST_V01_M_V01_A_GLD_ALL.do"
        a_bytes,b_v1_bytes,b_v2_bytes,c_bytes=source_bytes("var_a"),source_bytes("var_b_v1"),source_bytes("var_b_v2"),source_bytes("var_c")
        def row(filename, payload):
            return {"path":f"GLD/test/{filename}","filename":filename,"repository":"test/gld","repository_commit":"test","git_blob_sha":git_blob_sha(payload),"file_size":len(payload),"source_permalink":f"memory://permalink/{filename}","raw_url":f"memory://raw/{git_blob_sha(payload)}/{filename}","parse_eligible":True}
        first=[row(a,a_bytes),row(b,b_v1_bytes)]
        second=[row(a,a_bytes),row(b,b_v2_bytes),row(c,c_bytes)]
        third=[row(a,a_bytes),row(c,c_bytes)]
        payloads={item["raw_url"]: payload for item,payload in [(first[0],a_bytes),(first[1],b_v1_bytes),(second[1],b_v2_bytes),(second[2],c_bytes)]}
        catalog_runs=iter([("commit-1",first),("commit-2",second),("commit-3",third)])
        downloads=[]; stored={}; root=Path("memory-workspace"); data=root/"data"; corpus=data/"corpus"/"gld_blocks_current.jsonl"; state=data/"state"/"processed_files.jsonl"; catalog=data/"catalogs"/"gld_do_catalog_current.jsonl"
        def fake_read(path): return stored.get(str(path),[])
        def fake_write(path, rows): stored[str(path)]=[dict(item) for item in rows]
        def fake_bytes(url):
            filename=url.rsplit("/",1)[-1]; downloads.append(filename); return payloads[url]
        with patch.object(sync,"DATA",data),patch.object(sync,"CORPUS",corpus),patch.object(sync,"PROCESSED_STATE",state),patch.object(sync,"CATALOG_CURRENT",catalog),patch.object(sync,"PROJECT_ROOT",root),patch.object(sync,"read_jsonl",side_effect=fake_read),patch.object(sync,"write_jsonl",side_effect=fake_write),patch.object(sync,"write_json",return_value=None),patch.object(sync,"evaluate_run",return_value={"status":"passed"}),patch.object(sync,"validate_records",return_value=({"status":"passed","failures":0},[])),patch.object(sync,"github_catalog",side_effect=lambda:next(catalog_runs)),patch.object(sync,"get_bytes",side_effect=fake_bytes),patch.object(sync,"write_run_log",return_value=root/"logs"/"test.json"),patch.object(sys,"argv",["sync_gld_corpus.py","--mode","full"]):
            self.assertEqual(0,sync.main()); self.assertEqual([a,b],downloads); self.assertEqual({f"GLD/test/{a}",f"GLD/test/{b}"},{r["source_path"] for r in stored[str(corpus)]})
            downloads.clear(); self.assertEqual(0,sync.main()); self.assertEqual([b,c],downloads)
            self.assertEqual({f"GLD/test/{a}",f"GLD/test/{b}",f"GLD/test/{c}"},{r["source_path"] for r in stored[str(corpus)]})
            self.assertTrue(any("var_b_v2" in r["raw_text"] for r in stored[str(corpus)] if r["source_path"].endswith(b)))
            change_sets=[rows for path,rows in stored.items() if path.endswith("changes.jsonl")]; self.assertEqual({"unchanged","modified","new"},{r["change_type"] for r in change_sets[1]})
            downloads.clear(); self.assertEqual(0,sync.main()); self.assertEqual([],downloads)
            self.assertEqual({f"GLD/test/{a}",f"GLD/test/{c}"},{r["source_path"] for r in stored[str(corpus)]})
            change_sets=[rows for path,rows in stored.items() if path.endswith("changes.jsonl")]; self.assertIn("deleted",{r["change_type"] for r in change_sets[2]})

    def test_sample_sync_adds_only_new_sample_files(self):
        a,b,c="AAA_2020_TEST_V01_M_V01_A_GLD_ALL.do","BBB_2020_TEST_V01_M_V01_A_GLD_ALL.do","CCC_2020_TEST_V01_M_V01_A_GLD_ALL.do"
        payloads={a:source_bytes("var_a"),b:source_bytes("var_b"),c:source_bytes("var_c")}
        def row(filename):
            payload=payloads[filename]
            return {"path":f"GLD/test/{filename}","filename":filename,"repository":"test/gld","repository_commit":"test","git_blob_sha":git_blob_sha(payload),"file_size":len(payload),"source_permalink":f"memory://permalink/{filename}","raw_url":f"memory://raw/{filename}","parse_eligible":True}
        catalog=[row(a),row(b),row(c)]; catalog_runs=iter([("commit-1",catalog),("commit-2",catalog)])
        downloads=[]; stored={}; root=Path("memory-sample"); data=root/"data"; corpus=data/"corpus"/"gld_blocks_sample.jsonl"; state=data/"state"/"processed_sample_files.jsonl"
        def fake_read(path): return stored.get(str(path),[])
        def fake_write(path, rows): stored[str(path)]=[dict(item) for item in rows]
        def fake_bytes(url):
            filename=url.rsplit("/",1)[-1]; downloads.append(filename); return payloads[filename]
        class FixedRandom:
            def __init__(self, seed): pass
            def sample(self, population, size): return list(population)[:size]
        with patch.object(sync,"DATA",data),patch.object(sync,"SAMPLE_STATE",state),patch.object(sync,"PROJECT_ROOT",root),patch.object(sync,"read_jsonl",side_effect=fake_read),patch.object(sync,"write_jsonl",side_effect=fake_write),patch.object(sync,"write_json",return_value=None),patch.object(sync,"evaluate_run",return_value={"status":"passed"}),patch.object(sync,"validate_records",return_value=({"status":"passed","failures":0},[])),patch.object(sync,"github_catalog",side_effect=lambda:next(catalog_runs)),patch.object(sync,"get_bytes",side_effect=fake_bytes),patch.object(sync,"write_run_log",return_value=root/"logs"/"test.json"),patch.object(sync.random,"Random",FixedRandom),patch.object(sys,"argv",["sync_gld_corpus.py","--mode","sample","--sample-size","2"]):
            self.assertEqual(0,sync.main()); self.assertEqual([a,b],downloads)
            downloads.clear(); self.assertEqual(0,sync.main()); self.assertEqual([c],downloads)
            self.assertEqual({f"GLD/test/{a}",f"GLD/test/{b}",f"GLD/test/{c}"},{r["source_path"] for r in stored[str(corpus)]})
            change_sets=[rows for path,rows in stored.items() if path.endswith("changes.jsonl")]
            self.assertEqual({"new","unchanged"},{r["change_type"] for r in change_sets[1]})
if __name__=="__main__": unittest.main()