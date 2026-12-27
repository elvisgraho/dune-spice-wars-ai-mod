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
    def test_reversals_count_overlapping_accepted_commands_by_return_time(self):
        def attack(g, kind, target, result='Success'):
            return row('dact', g, a={'id': 7}, k=kind, tgt={'id': target}, result=result,
                       f='Fremen', src='focus.build_focus')

        ev = [attack(53, 'ArmyFight', 2), attack(56, 'ArmySiege', 3),
              attack(59, 'ArmyFight', 4, 'Invalid'), attack(61, 'ArmyFight', 2),
              attack(63, 'ArmySiege', 3), attack(72, 'ArmyFight', 2)]
        counts, _, examples, _ = R.analyse(ev, lo=1, hi=2)
        self.assertEqual(counts['Fremen', 1]['reversal'], 2)
        self.assertEqual(examples['reversal'][0][-1], [(53, 2), (56, 3), (61, 2)])
        self.assertFalse(R.analyse(ev, hi=1)[2]['reversal'])

    def test_reversals_require_same_actor_and_distinct_destinations(self):
        def move(g, x):
            return row('dact', g, a={'id': 7}, k='Move', tx=x, ty=0, f='Fremen', result='Success')

        a, b, c = move(5, 0), move(6, 100), move(7, 10)
        self.assertEqual(list(R.reversals([a, b, c])), [(a, b, c)])
        for change in ({'a': {'id': 8}}, {'f': 'Ecaz'}, {'_session': 2},
                       {'tx': 13}, {'tx': None}, {'result': None}):
            self.assertFalse(list(R.reversals([a, b, {**c, **change}])))
        self.assertFalse(list(R.reversals([a, move(6, 16), c])))
        self.assertFalse(list(R.reversals([a, b, {**b, 'tx': None}, c])))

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

    def test_attribute_cancels_separates_observed_interference_unknown_and_survived(self):
        tgt = {'id': 11, 'k': 'Village', 'o': 'Fremen', 'p': 'Odnun'}
        ev = [
            # Survived ocan + tkeep
            row('order', 10.0, oid=1, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=4, arm='1/90/-|2/90/-|3/90/-|4/90/-'),
            row('phase', 11.0, oid=1, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=4, ph=3),
            row('ocan', 12.0, oid=1, f='Harkonnen', sa='Annex', ph=3, n=4, tgt=tgt, by=9, bt=2, bp=5, bn=2, sh=1),
            row('tkeep', 12.1, f='Harkonnen', a={'id': 1}, n=3, ph=3),
            row('end', 20.0, oid=1, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=3, ph=3, why='Success'),
            # Observed diplomatic truce cancel
            row('order', 30.0, oid=2, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=5),
            row('dtrt', 60.0, f='Harkonnen', to='Fremen', k='ImproveRelations', st0='War', st1='Peace'),
            row('cnr', 60.0, n=2, r='DiplomaticCongresses', v0=100, v1=10, wi=0, wk='Harkonnen'),
            row('end', 60.0, oid=2, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, tf='Fremen', n=5, ph=3, why='Cancel'),
            row('stop', 60.0, oid=2, f='Harkonnen', src='AIOrders.onEvent', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, tf='Fremen', n=5, ph=3, why='Cancel'),
            # Possible interference cancel (ocan only)
            row('order', 70.0, oid=3, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=5),
            row('ocan', 80.0, oid=3, f='Harkonnen', sa='Annex', ph=3, n=5, tgt=tgt, by=12, bt=2, bp=5, bn=4, sh=4),
            row('end', 80.0, oid=3, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=5, ph=3, why='Cancel'),
            # Unknown cancel
            row('order', 90.0, oid=4, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=3),
            row('end', 95.0, oid=4, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=3, ph=3, why='Cancel'),
        ]
        cancels, survived = R.attribute_cancels(ev)
        self.assertEqual([x['oid'] for x in survived], [1])
        by_oid = {x['oid']: x for x in cancels}
        self.assertEqual(by_oid[2]['status'], 'observed')
        self.assertEqual(by_oid[2]['observed_cause']['kind'], 'diplomatic_truce')
        self.assertEqual(by_oid[3]['status'], 'possible_interference')
        self.assertIsNone(by_oid[3]['observed_cause'])
        self.assertEqual(by_oid[4]['status'], 'unknown')
        self.assertIsNone(by_oid[4]['observed_cause'])
        self.assertEqual(by_oid[4]['possible_interference'], [])


if __name__ == '__main__':
    unittest.main()
