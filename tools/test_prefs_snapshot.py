"""The prefs snapshot rule: `state.json` `prefs` holds the user's own macros, never the testbed's (mod.clean_macros).
Pure Python: no build, no game file is read or written."""
import unittest

import mod

POLLUTED = [['allFactionsNewGame 1'], ['ai true', 'speed 8'], ['fog'],
            ['resAll Hegemony 8000', 'res Hegemony 14000', 'relationship Atreides Harkonnen War',
             'relationship Atreides Smugglers War', 'speed 8'], ['speed 2'], ['speed 8']]


class CleanMacros(unittest.TestCase):
    def test_polluted_snapshot_drops_every_testbed_slot(self):
        out, dropped = mod.clean_macros(POLLUTED)
        self.assertEqual(out, [[] for _ in mod.MACRO_KEYS])
        self.assertEqual(dropped, 6)

    def test_every_scenario_expansion_is_recognised(self):
        for path in (mod.MOD / 'testbed' / 'scenarios').glob('*.json'):
            sc = mod.load_scenario(path.stem)
            out, _ = mod.clean_macros(mod.expand_macros(sc))
            self.assertEqual(out, [[] for _ in mod.MACRO_KEYS], path.name)

    def test_users_own_macros_survive(self):
        mine = [['say hello'], [], ['give 100 solari'], [], [], []]
        out, dropped = mod.clean_macros(mine)
        self.assertEqual((out, dropped), (mine, 0))

    def test_mixed_slots_and_short_list_are_padded(self):
        out, dropped = mod.clean_macros([['say hi'], ['ai true']])
        self.assertEqual(out[:2], [['say hi'], []])
        self.assertEqual((len(out), dropped), (len(mod.MACRO_KEYS), 1))

    def test_clean_is_idempotent(self):
        once, _ = mod.clean_macros(POLLUTED)
        self.assertEqual(mod.clean_macros(once), (once, 0))


if __name__ == '__main__':
    unittest.main()
