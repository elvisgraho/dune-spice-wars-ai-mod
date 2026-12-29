"""Reader checks of the match report's text: where a number is read from (the tax times, the launch scenario, the council keys) and what
an empty reading says. They test the tool, never an AI choice."""
import unittest

import aireport
import benchmetrics
import logdata
import ownership_report
import scorecard
import strategyreview as sr
from test_strategyreview import prep, race_rows, win


class Readings(unittest.TestCase):
    def test_refused_orders_are_attempts_only_and_missing_oid_stays_legacy(self):
        tgt = dict(id=19, k='Village', o='Fremen', x=40, y=50)
        siege = dict(e='order', f='Harkonnen', g=1., type='Military', act='ArmySiege', sa='Annex', tgt=tgt)
        defense = dict(e='order', f='Fremen', g=2., type='Defense', tgt=tgt, oid=None)
        events = [dict(siege, oid=None), siege, defense]
        self.assertIn('Military orders (1;', aireport.summarize(events, all_orders=True))
        self.assertEqual(scorecard.siege_outcomes(events)[0]['Harkonnen']['Annex', 'launch'], 1)
        self.assertEqual(benchmetrics.responsiveness(events, 1000)['Fremen']['thr_answered'], 0)
        self.assertFalse(benchmetrics.responsiveness([events[0]], 1000))
        self.assertFalse(ownership_report.build(logdata.prepare(events))[0])

    def test_nested_callbacks_are_joined_even_before_add_order_returns(self):
        base = dict(f='Harkonnen', oid=7, type='Military', act='ArmySiege', sa='Annex',
                    tgt={'id': 42, 'k': 'Village'}, n=1., g=30., _session=1)
        events = [dict(base, e='phase', to=1., ph=1.), dict(base, e='end', why='Cancel'),
                  dict(base, e='stop', why='Cancel', src='AIOrders.onEvent', ph=1.),
                  dict(base, e='order', arm='3/90/-')]
        text = aireport.summarize(events)
        self.assertIn('W | - | Cancel+0s[AIOrders.onEvent]', text)
        self.assertNotIn('## Order loops', text)
        self.assertEqual(scorecard.siege_outcomes(events)[0]['Harkonnen']['Annex', 'fast'], 1)
        self.assertFalse(ownership_report.build(events)[0][1, 7].live(31, 3))
        self.assertEqual([e['e'] for e in events], ['phase', 'end', 'stop', 'order'])

    def test_hunt_reports_selected_power_and_keeps_refusals_separate(self):
        events = aireport.parse_lines([
            'AIMOD {e : order, oid : 7598, f : Harkonnen, type : Military, act : ArmyFight, n : 1, g : 600}',
            'AIMOD {e : hunt, f : Harkonnen, act : start, ok : true, H : 8552, M : 59879, Ms : 27379, '
            'n : 1, gate : 9868, goal : 16447, g : 600}',
            'AIMOD {e : hunt, f : Harkonnen, act : start, ok : false, n : 2, g : 600.1}',
        ])
        text = aireport.summarize(events)
        self.assertIn('Military orders (1;', text)
        self.assertIn('est3.20(27k/9k)', text)
        self.assertIn('gate 9868', text)
        self.assertNotIn('req1.50', text)
        self.assertIn('start x1', text)
        self.assertIn('refused x1', text)

    def test_legacy_hunt_power_pool_is_not_a_dispatch_estimate(self):
        order = dict(e='order', f='Fremen', type='Military', act='ArmyFight', g=1.)
        start = dict(e='hunt', act='start', f='Fremen', g=1., n=3, M=90000, H=20000)
        self.assertIn('pool 90k est-(-/20k)', aireport.summarize([order, dict(start, ok=True)]))
        self.assertIn('Military orders (0;', aireport.summarize([order, dict(start, ok=False)]))
        self.assertIn('est0.00(0k/20k)', aireport.summarize([order, dict(start, ok=True, Ms=0)]))

    def test_callback_reordering_is_local_to_the_order_and_tick(self):
        base = dict(g=5, f='Fremen', oid=9, _session=1)
        rows = [dict(base, e='end'), dict(base, e='stop', oid=10), dict(base, e='stop'),
                dict(base, e='order', oid=None), dict(base, e='order', f='Harkonnen'),
                dict(base, e='order', _session=2), dict(base, e='order', g=6)]
        self.assertEqual(list(logdata.order_timeline(rows)), [rows[2], rows[1], rows[0], *rows[3:]])

    def test_end_then_stop_preserves_first_cancellation_source(self):
        base = dict(f='Harkonnen', type='Military', oid=9335, g=902., why='Cancel')
        events = [dict(base, e='order', g=840.), dict(base, e='end'),
                  dict(base, e='stop', src='AIUnits.unitMicroManagement'),
                  dict(base, e='end'), dict(base, e='stop', src='AIOrder.removeUnit')]
        text = aireport.summarize(events)
        self.assertIn('Cancel+62s[AIUnits.unitMicroManagement]', text)
        self.assertNotIn('AIOrder.removeUnit Cancel', text)
        self.assertEqual(len(events), 5)

    def test_tax_times_come_from_the_rows_never_a_constant(self):
        ev = {'hadd': [{'src': 'ImperialTaxPaid', 'g': 1500.2}, {'src': 'ImperialTaxPaid', 'g': 1500.9}, {'src': 'ImperialTaxPaid', 'g': 2250.0},
                       {'src': 'DefeatEnemyArmy', 'g': 10.0}],
              'tpay': [{'g': 3000.0}], 'afocus': []}
        self.assertEqual(scorecard._tax_times(ev), ([1500.2, 2250.0], 'hadd ImperialTaxPaid'))
        self.assertEqual(scorecard._tax_times({'hadd': [], 'tpay': [{'g': 750.0}], 'afocus': []}), ([750.0], 'tpay'))
        self.assertEqual(scorecard._tax_times({'hadd': [], 'tpay': [], 'afocus': [{'tx': 1500}]}), ([1500.0], 'afocus tx'))
        self.assertEqual(scorecard._tax_times({'hadd': [], 'tpay': [], 'afocus': []}), ([], None))

    def test_council_lines_read_the_logged_keys_and_name_no_governor(self):
        ev = {k: [] for k in scorecard.LIVE_KINDS}
        ev['cnr'] = [{'e': 'cnr', 'g': 5.0, 'n': 1, 'r': 'X', 'wk': 'A', 'v0': 1, 'v1': 0, 'gov': None, 'grem': -100}]
        ev['cnest'] = [{'e': 'cnest', 'f': 'Fremen', 'g': 5.0, 'lim': 'charter', 'd': 4972}, {'e': 'cnest', 'f': 'Atreides', 'g': 5.0, 'lim': 'inel', 'd': 0}]
        text = '\n'.join(scorecard._live_council(ev))
        self.assertIn('governor none elected', text)
        self.assertIn('Fremen charter Governor win in 49.72 days', text)
        self.assertIn('Atreides inel no Governor win forecast', text)
        self.assertNotIn('None', text)

    def test_short_review_names_the_launch_scenario(self):
        rows = race_rows(10.0) + [win(100.0)]
        known = sr.short(sr.review(prep(*rows), launch={'scenario_name': 'choamcouncil'}))['result']
        self.assertIn('scenario choamcouncil.', known)
        self.assertIn('scenario unknown.', sr.short(sr.review(prep(*rows)))['result'])

    def test_empty_stall_window_says_whether_the_log_has_campaign_rows_at_all(self):
        class Race:
            camp = {}
        ep = {'effect': {'samples': 0}, 'objective': 'disrupt', 'orders': []}
        self.assertIn('cannot be told from "not logged"', sr._stall_stage(ep, Race)['basis'])
        Race.camp = {('Fremen', 1): {}}
        self.assertIn('no campaign was observed', sr._stall_stage(ep, Race)['basis'])


if __name__ == '__main__':
    unittest.main()
