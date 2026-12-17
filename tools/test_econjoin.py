"""tools/econjoin.py on fixture rows: what each join reads from a row and how it pairs rows. Rows only (no boot, no log files).
Nothing here pins an AI choice or a tuned number."""
import unittest

import econjoin as ej


def row(e, g, **kw):
    return dict(kw, e=e, g=float(g), t=float(g), _session=1, _line=0)


class Research(unittest.TestCase):
    def test_start_done_forecast_and_resolution_window(self):
        rows = [row('cnr', 100, r='ScientificCongress', wi=1, wk='yes'),
                row('rdev', 50, f='A', dev='X', act='start', q=0, pk='X', req=2, cost=80, dur=1000),
                row('rdev', 200, f='A', dev='X', act='done', q=0, pk='X', req=2, st=3)]
        r = ej.research(rows)
        self.assertEqual(len(r), 1)
        self.assertAlmostEqual(r[0]['forecast_days'], 10.0)
        self.assertAlmostEqual(r[0]['actual_days'], 5.0)
        self.assertEqual([c['r'] for c in r[0]['resolution_changes']], ['ScientificCongress'])

    def test_rejected_resolution_is_not_a_window(self):
        rows = [row('cnr', 100, r='ScientificCongress', wi=1, wk='no'), row('rdev', 50, f='A', dev='X', act='start', dur=100),
                row('rdev', 200, f='A', dev='X', act='done')]
        self.assertEqual(ej.research(rows)[0]['resolution_changes'], [])

    def test_cut_and_open(self):
        rows = [row('rdev', 10, f='A', dev='X', act='start', dur=500), row('rdev', 40, f='A', dev='X', act='cut', by='B', hit=1, prog=4000),
                row('rdev', 60, f='A', dev='Y', act='start', dur=500)]
        r = ej.research(rows)
        self.assertEqual([(x['dev'], x['end']) for x in r], [('X', 'cut'), ('Y', None)])
        self.assertAlmostEqual(r[0]['prog'], 40.0)

    def test_first_use_route_and_unused(self):
        rows = [row('rsteer', 5, f='A', pick='X', dl=3000), row('rdev', 20, f='A', dev='X', act='done', req=2),
                row('order', 90, f='A', sa='Annex'), row('rdev', 30, f='B', dev='Y', act='done', req=1)]
        rows.sort(key=lambda r: r['g'])
        u = {x['f']: x for x in ej.first_use(rows)}
        self.assertAlmostEqual(u['A']['lag_days'], (90 - 20) / 30)
        self.assertTrue(u['A']['before_deadline'])
        self.assertTrue(u['B']['unused'])


class Build(unittest.TestCase):
    def test_start_done_and_net_delta(self):
        s = {'id': 7}
        rows = [row('snap', 0, f='A', soln=10, sol=500, watn=1), row('esteer', 5, f='A', s=s, k='K', why='value', sc=1, new=9),
                row('bres', 8, f='A', s=s, k='K', r=41), row('bstart', 10, f='A', s=s, k='K', d=0),
                row('bdone', 70, f='A', s=s, k='K'), row('snap', 120, f='A', soln=25, sol=900, watn=1)]
        out = ej.build(rows)['builds']
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['status'], 'done')
        self.assertAlmostEqual(out[0]['build_days'], 2.0)
        self.assertEqual(out[0]['net_delta']['soln'], 15)
        self.assertEqual(out[0]['refusals'], {41: 1})

    def test_open_start(self):
        out = ej.build([row('bstart', 10, f='A', s={'id': 1}, k='K', d=0)])['builds']
        self.assertEqual(out[0]['status'], 'open')


class Economy(unittest.TestCase):
    def test_one_off_and_unaffordable(self):
        e = lambda g, sol, **kw: row('econ', g, f='A', sol=sol, soln=0, dsol=99, sres=0, sfr=sol, vo=0, ve=0, **kw)
        rows = [e(0, 1000), row('bstart', 10, f='A', s=1, k='K', d=0), e(30, 400),
                row('bres', 40, f='A', s=1, k='J', r=41)]
        r = ej.economy(rows)['A']
        self.assertEqual(len(r['one_off']), 1)
        self.assertEqual(r['one_off'][0]['rows'], {'bstart': 1})
        self.assertEqual(r['unaffordable_picks'][0]['stock'], 400)


class Heg(unittest.TestCase):
    def test_tax_crossing(self):
        rows = [row('vheg', 0, f='A', h=100, p=100, tx=0, td=100), row('snap', 0, f='A', spi=500),
                row('vheg', 60, f='A', h=1102, p=100, tx=0, td=1000), row('snap', 70, f='A', spi=0),
                row('vheg', 120, f='A', h=1000, p=100, tx=0, td=2000)]
        iv = ej.heg(rows)['A']['intervals']
        self.assertEqual([i['kind'] for i in iv], ['tax', 'loss'])
        self.assertEqual(iv[0]['spice'], {'before': 500, 'after': 0})
        self.assertIn('days_after_payment', iv[1])


class HegPayments(unittest.TestCase):
    def test_payments_split_the_residual(self):
        rows = [row('vheg', 0, f='A', h=1000, p=0, tx=0, td=100), row('hadd', 30, f='A', src='ImperialTaxPaid', v=120000),
                row('hadd', 40, f='A', src='QuestsCompleted', v=30000),
                row('vheg', 60, f='A', h=2230, p=0, tx=0, td=2000), row('vheg', 120, f='A', h=2230, p=0, tx=0, td=1000)]
        iv = ej.heg(rows)['A']['intervals']
        self.assertEqual(iv[0]['kind'], 'tax')
        self.assertEqual(iv[0]['payments'], {'ImperialTaxPaid': 1200.0, 'QuestsCompleted': 300.0})
        self.assertAlmostEqual(iv[0]['level_change'], -270.0)
        self.assertEqual(iv[1]['kind'], 'passive')

    def test_capture_interval_has_no_unexplained_without_village_value(self):
        rows = [row('vheg', 0, f='A', h=1000, p=0, td=5000), row('hadd', 1, f='B', src='X', v=100),
                row('gfx', 20, f='A', st='done'), row('vheg', 60, f='A', h=1600, p=0, td=3000)]
        i = ej.heg(rows)['A']['intervals'][0]
        self.assertAlmostEqual(i['level_change'], 600.0)
        self.assertIsNone(i['unexplained'])
        self.assertAlmostEqual(ej.heg(rows, village=600)['A']['intervals'][0]['unexplained'], 0.0)


class Gear(unittest.TestCase):
    def test_gear_pairs_next_fight(self):
        rows = [row('snap', 0, f='A', sol=1000), row('gear', 5, f='A', u='U', gr='G', r=1), row('snap', 30, f='A', sol=500),
                row('fight', 65, f='A')]
        g = ej.gear(rows)[0]
        self.assertTrue(g['ok'])
        self.assertEqual(g['sol_change'], -500)
        self.assertAlmostEqual(g['next_fight_days'], 2.0)


if __name__ == '__main__':
    unittest.main()
