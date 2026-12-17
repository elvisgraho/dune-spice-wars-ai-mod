"""The ballot request's pieces that run without a game: the action shape (tools/goalspec.py check_action, the publisher's
refusal) and the menu source built from `cnest` rows (tools/steer/menus.py). Contract tests: an offered entry is the exact
action the game executor expects, withheld when its facts are missing or too close to the council's opening, and never
carries provider text. Which candidate to back is the provider's choice and is never asserted. The executor itself is
tools/test_emitted_sections_run.py (emitted bytecode). Nothing here builds a boot."""
import unittest

import goalfeed
import goalspec
from steer.menus import MIN_LEAD_S, BallotMenu

F = 'Atreides'


def row(f, g=1000.0, **kw):
    r = {'e': 'cnest', 'f': f, 'g': g, 'why': 'soon', 'lim': 'next', 'el': 1, 'hold': 0, 'ch': 'DuneGovernor', 'n': 3,
         'nx': 800, 'inf': 300.0, 'us': 350, 'rv': 40.0}  # nx 800 = 8 days = 240 s
    r.update(kw)
    return r


class ActionShapeTests(unittest.TestCase):
    ok = {'kind': 'allocateBallot', 'council': 4, 'resolution': 'DuneGovernor', 'choice': 'Fremen', 'votes': 120,
          'maxInfluence': 100}

    def test_an_exact_ballot_action_passes_and_every_malformed_one_is_refused_before_it_is_written(self):
        goalspec.check_action(self.ok)
        for key, bad in (('council', 0), ('council', '4'), ('votes', -1), ('votes', 1.5), ('votes', True), ('choice', ''),
                         ('resolution', None), ('maxInfluence', -5)):
            with self.subTest(key=key, bad=bad):
                with self.assertRaises(ValueError):
                    goalspec.check_action({**self.ok, key: bad})
        for extra in ({'to': 'Fremen'}, {'quoteId': 'q1'}):
            with self.assertRaises(ValueError):
                goalspec.check_action({**self.ok, **extra})
        with self.assertRaises(ValueError):
            goalspec.check_action({k: v for k, v in self.ok.items() if k != 'votes'})
        with self.assertRaises(ValueError):
            goalfeed.request_update(F, {**self.ok, 'votes': -1}, 0, 100, 300, 'tok')
        self.assertEqual(goalfeed.request_update(F, self.ok, 0, 100, 300, 'tok', 1)['action'], self.ok)

    def test_the_other_kinds_are_judged_by_their_owner(self):
        goalspec.check_action({'kind': 'probe', 'to': 'Fremen'})
        goalspec.check_action({'kind': 'proposeTrade', 'to': 'Fremen'})


class BallotMenuTests(unittest.TestCase):
    def menu(self, **mine):
        m = BallotMenu(F)
        for r in (row(F, **mine), row('Fremen'), row('Harkonnen', el=0), row('Corrino', el=0, hold=1)):
            m.observe(r)
        return m

    def test_every_entry_is_an_exact_action_the_publisher_accepts(self):
        items = self.menu().items(1000.0)
        self.assertTrue(items)
        self.assertEqual(len({i.id for i in items}), len(items))
        for it in items:
            goalspec.check_action(it.action)
            goalfeed.request_update(F, it.action, 0, 1000, 1100, 'tok', 1)
            self.assertEqual((it.kind, it.action['council'], it.action['resolution']), ('allocateBallot', 4, 'DuneGovernor'))
        # candidates are the factions that are eligible or hold the charter; each once
        self.assertEqual(sorted(i.action['choice'] for i in items), ['Atreides', 'Corrino', 'Fremen'])

    def test_the_numbers_come_from_the_rows_in_the_engines_step(self):
        it = self.menu().items(1000.0)[0]
        self.assertEqual((it.action['votes'], it.action['maxInfluence']), (310, 260))  # (350 - 40) in steps of 10; 300 - 40
        self.assertEqual(it.action['votes'] % 10, 0)

    def test_nothing_is_offered_without_its_facts_or_too_close_to_the_opening(self):
        self.assertEqual(BallotMenu(F).items(1000.0), [])
        self.assertEqual(self.menu(ch='CouncilSpeaker').items(1000.0), [])   # the Governor charter is not the next one
        self.assertEqual(self.menu(us=30, rv=40.0).items(1000.0), [])        # nothing above the reserve
        self.assertEqual(self.menu(nx=0).items(1000.0), [])                  # already in a council
        opens = 1000.0 + 8 * 30
        self.assertTrue(self.menu().items(opens - MIN_LEAD_S - 1))
        self.assertEqual(self.menu().items(opens - MIN_LEAD_S + 1), [])      # too late for an answer to be admitted
        for it in self.menu().items(1000.0):
            self.assertLessEqual(it.until, opens)

    def test_a_new_match_forgets_the_old_rows(self):
        m = self.menu()
        m.reset()
        self.assertEqual(m.items(1000.0), [])


if __name__ == '__main__':
    unittest.main()
