"""Capture method and target eligibility data contract test (rules/annex/eligibility.py, §3a).

Covers:
- CastleDB contract (`TARGET_BLOCK_TRAITS` and `PEACE_BLOCK_TRAITS` against `work/data.original.cdb` when present).
"""
import json
import unittest
from pathlib import Path

from rules.annex.eligibility import PEACE_BLOCK_TRAITS, TARGET_BLOCK_TRAITS

WORK = Path(__file__).resolve().parent.parent / 'work'


class CaptureEligibilityDataContract(unittest.TestCase):
    def test_trait_tables_match_castle_db(self):
        cdb = WORK / 'data.original.cdb'
        if not cdb.is_file():
            self.skipTest('work/data.original.cdb not present')
        data = json.loads(cdb.read_text(encoding='utf-8'))
        rows = {r['id']: r for s in data['sheets'] if s['name'] == 'trait' for r in s['lines']}
        for tid, _chg in TARGET_BLOCK_TRAITS:
            attrs = rows[tid].get('attributes') or []
            refs = {a.get('ref') for a in attrs}
            pa_blocked = any(a.get('ref') == 'TAbility_Block' and (a.get('target') or {}).get('ability') == 'PeacefullyAnnex'
                             for a in attrs)
            self.assertIn('Untargetable', refs, tid)
            self.assertTrue(pa_blocked or 'NoCapture' in refs, tid)
        for tid, _chg in PEACE_BLOCK_TRAITS:
            attrs = rows[tid].get('attributes') or []
            refs = {a.get('ref') for a in attrs}
            pa_blocked = any(a.get('ref') == 'TAbility_Block' and (a.get('target') or {}).get('ability') == 'PeacefullyAnnex'
                             for a in attrs)
            self.assertTrue(pa_blocked, tid)
            self.assertNotIn('Untargetable', refs, tid)


if __name__ == '__main__':
    unittest.main()
