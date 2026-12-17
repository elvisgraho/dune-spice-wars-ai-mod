"""Reader checks of the match report's text: where a number is read from (the tax times, the launch scenario, the council keys) and what
an empty reading says. They test the tool, never an AI choice."""
import unittest

import scorecard
import strategyreview as sr
from test_strategyreview import prep, race_rows, win


class Readings(unittest.TestCase):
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
