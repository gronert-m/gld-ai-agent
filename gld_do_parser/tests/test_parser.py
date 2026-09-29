from __future__ import annotations
import hashlib, sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT))
from core.parser_core import git_blob_sha, parse_content
def parse(filename):
    content=(ROOT/'tests'/'fixtures'/'recoverable'/filename).read_bytes()
    p={"path":f"GLD/{filename}","repository":"worldbank/gld","repository_commit":"test","git_blob_sha":git_blob_sha(content),"source_permalink":"x","raw_url":"x","sha256":hashlib.sha256(content).hexdigest()}
    return parse_content(filename,content,p)
class ParserTests(unittest.TestCase):
    def test_embeds_note_in_variable(self):
        records,issues,_,_=parse('PAK_2007_LFS_V01_M_V04_A_GLD_ALL.do')
        block=next(r for r in records if r['name']=='migrated_years')
        self.assertEqual([],issues); self.assertTrue(block['documentation_notes'])
    def test_implicit_note_close(self):
        records,issues,_,_=parse('COL_2024_GEIH_V01_M_V02_A_GLD_ALL.do')
        note=next(r for r in records if r['name']=='firmsize_l')['documentation_notes'][0]
        self.assertEqual([],issues); self.assertEqual('documentation_note_implicit_close_before_parent',note['recovery_type'])
    def test_redundant_note_marker_is_ignored(self):
        records,issues,_,_=parse('NPL_1998_LFS_V01_M_V01_A_GLD_ALL.do')
        block=next(r for r in records if r['name']=='educat7')
        self.assertEqual([],issues); self.assertNotIn('documentation_notes',block)
    def test_component_family_note_attaches(self):
        records,issues,_,_=parse('ETH_2005_LFS_V01_M_V01_A_GLD_ALL.do')
        self.assertEqual([],issues)
        for name in ('eye_dsablty','hear_dsablty'):
            self.assertEqual('dsablty_note',next(r for r in records if r['name']==name)['documentation_notes'][0]['name'])
    def test_generic_note(self):
        records,issues,_,_=parse('ZWE_2021_QLFS_V01_M_V01_A_GLD_ALL.do')
        self.assertEqual([],issues); self.assertTrue(next(r for r in records if r['name']=='migrated_ref_time')['documentation_notes'])
    def test_malformed_opening(self):
        records,issues,_,_=parse('NAM_2016_LFS_V01_M_V01_A_GLD_ALL.do')
        self.assertEqual([],issues); self.assertEqual('malformed_opening_with_mismatched_close',next(r for r in records if r['name']=='whours_2')['recovery_type'])
    def test_missing_opening(self):
        records,issues,_,_=parse('THA_1996_LFS-Q1_v01_M_v03_A_GLD_ALL.do')
        self.assertEqual([],issues); self.assertEqual('missing_opening_marker',next(r for r in records if r['name']=='subnatid2_prev')['recovery_type'])
if __name__=='__main__': unittest.main()
