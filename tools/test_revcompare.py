"""revcompare.py on small synthetic AIMOD logs (no game)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import revcompare  # noqa: E402


def row(**kw):
    return 'AIMOD {' + ', '.join(f'{k} : {v}' for k, v in kw.items()) + '}'


def write(rows):
    fd, path = tempfile.mkstemp(suffix='.log')
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(rows) + '\n')
    return path


OLD = [
    row(e='snap', f='Atreides', structs=1, g=0),
    row(e='afocus', f='Atreides', st='set', why='score', tgt=5, g=100),
    row(e='afocus', f='Atreides', st='drop', why='gone', tgt=5, g=900),
    row(e='end', f='Atreides', type='Military', act='ArmySiege', sa='Annex', why='Success', g=1000),
    row(e='end', f='Atreides', type='Military', act='ArmySiege', sa='Annex', why='Success', g=1600),
    row(e='odead', f='Atreides', a='null', n=1, g=1200),
    row(e='snap', f='Atreides', structs=3, g=3600),
]
NEW = [
    row(e='snap', f='Atreides', structs=3, g=0),
    row(e='afocus', f='Atreides', st='set', why='score', tgt=5, g=100),
    row(e='afocus', f='Atreides', st='drop', why='late', tgt=5, g=200),
    row(e='afocus', f='Atreides', st='set', why='score', tgt=5, g=210),
    row(e='chbuy', f='Atreides', why='price', g=300),
    row(e='end', f='Atreides', type='Military', act='ArmySiege', sa='Annex', why='Cancel', g=1000),
    row(e='snap', f='Atreides', structs=1, g=7200),
]


class RevCompare(unittest.TestCase):
    def test_compare(self):
        po, pn = write(OLD), write(NEW)
        try:
            old, new = revcompare.load(po), revcompare.load(pn)
        finally:
            os.remove(po)
            os.remove(pn)
        self.assertAlmostEqual(revcompare.hours(old), 1.0)
        self.assertAlmostEqual(revcompare.hours(new), 2.0)
        mo = revcompare.faction_metrics(old, 'Atreides')
        mn = revcompare.faction_metrics(new, 'Atreides')
        self.assertEqual(mo['captures'], 2)
        self.assertEqual(mo['_gaps'], [600])
        self.assertEqual(mo['armies_lost'], 1)
        self.assertEqual(mo['focus_resolved'], 1)
        self.assertEqual(mn['focus_resolved'], 0)
        self.assertEqual(mn['focus_reset'], 1)
        self.assertEqual(mn['structs_lost'], 2)
        self.assertEqual(mn['miss_chbuy_price'], 1)
        ov, _ = revcompare.delta_report({'a': 1.0}, {'a': 1.0})
        self.assertEqual(ov, 1.0)
        text = revcompare.compare(old, new)
        self.assertIn('## Atreides', text)
        self.assertIn('TOTAL', text)


if __name__ == '__main__':
    unittest.main()
