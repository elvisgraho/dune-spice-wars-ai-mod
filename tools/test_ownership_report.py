"""tools/ownership_report.py reads a synthetic log without crashing and counts its one conflict and one whole-order
cancel."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ownership_report as R  # noqa: E402


def row(e, g, **kw):
    return dict(e=e, g=g, t=g, _session=1, _validation_errors=[], **kw)


class OwnershipReportSmoke(unittest.TestCase):
    def test_reads_rows_and_counts(self):
        a = {'id': 7}
        ev = [row('order', 1.0, oid=1, f='Fremen', type='Resupply(1,1)', n=2),
              row('dact', 10.0, a=a, k='Move', f='Fremen', src='gather.build_gather'),
              row('dact', 10.4, a=a, k='ArmyFight', f='Fremen'),
              row('dstop', 20.0, k='stop', src='rally.build_rally', oid=1, ph=3, ot=4, n=2, f='Fremen')]
        cnt, pairs, ex, press = R.analyse(ev)
        total = sum((c for c in cnt.values()), R.Counter())
        self.assertEqual(total['conflict.ours/vanilla'], 1)
        self.assertEqual(total['whole'], 1)
        self.assertEqual(press, [])


if __name__ == '__main__':
    unittest.main()
