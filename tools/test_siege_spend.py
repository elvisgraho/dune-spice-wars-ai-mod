"""Base siege spending (docs/AI-POLICY.md "Base siege spending"): what a besieged faction's discretionary spends do. Behavior only:
whether vanilla's CHOAM purchase runs, which buildings stay in the pick, which developments the request resolves to. Whether the
split is right is judged in a live match."""
import unittest

from campaign_probe import Obj, Probe
from rules.research import COMMAND_POST, Key, candidates, factions

CALLED = 'logic.ai.AIController.checkCHOAMShares'


class BesiegedChoam(unittest.TestCase):
    """The `checkCHOAMShares` call in AIController.regularUpdate (rules/siegespend.py siege-choam)."""

    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def run_wrapper(self, base, threat=0.0, now=1000.0):
        """(vanilla's purchase ran, rows) for a faction whose main base is `base`; `threat` = what the threat query reads at it
        (hostile power at its door)."""
        called = []
        fac = Obj(kind='Atreides')
        fac['base'] = base
        p = self.p.setup('build_siege_choam')
        frame = p.frame
        p.logs = []
        p.regs.update({0: Obj(owner=fac)})
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now)))
        by_name = {'ent.Faction.get_mainBase': lambda f: f.get('base')}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[frame['fid']] = lambda *a: called.append(a)
        p.handlers[frame['helpers']['threat']] = lambda *a: threat
        self.assertEqual(p.run(0, {'r'}), 'r')
        return bool(called), [r for r in p.logs if r.get('e') == 'sphold']

    def test_a_base_in_a_fight_and_below_full_life_holds_vanillas_purchase(self):
        ran, rows = self.run_wrapper(Obj(isFighting=True, life=0.6, lifeLostInCombat=200.0))
        self.assertFalse(ran)
        self.assertEqual([r['f'] for r in rows], ['Atreides'])

    def test_a_skirmish_at_full_life_and_old_damage_in_peace_log_no_hold_row(self):
        """The call is skipped for every AI of ours (our stake is the one CHOAM buyer); only a siege writes `sphold`."""
        for why, base in (('full life', Obj(isFighting=True, life=1.0, lifeLostInCombat=0.0)),
                          ('stale damage', Obj(isFighting=True, life=0.98, lifeLostInCombat=0.0)),
                          ('no fight', Obj(isFighting=False, life=0.6, lifeLostInCombat=0.0))):
            with self.subTest(why=why):
                ran, rows = self.run_wrapper(base)
                self.assertFalse(ran)
                self.assertEqual(rows, [])

    def test_the_near_leg_runs_to_its_end_with_and_without_hostile_armies_near(self):
        """Smoke: the threat reading (fresh and, the second pass, from its per-faction record) ends the section either way."""
        base = Obj(isFighting=False, life=1.0)
        for threat in (0.0, 5000.0):
            with self.subTest(threat=threat):
                self.run_wrapper(base, threat=threat)


class SiegeData(unittest.TestCase):
    """Data facts the rule stands on (no boot)."""

    def test_every_faction_has_a_source_of_the_command_post_and_it_raises_the_cp_cap(self):
        from rules.game_data import game_rows
        rows = {r['id']: r for r in game_rows('development', False)}

        def cp(row):
            return sum(a.get('val', 0) for a in row.get('attributes', [])
                       if (a.get('target') or {}).get('resource') == 'CommandPoint' and a.get('ref') == 'TRes_Prod_Flat')
        for fac in factions():
            with self.subTest(fac=fac):
                cands = candidates(fac, Key('unlock', COMMAND_POST))
                self.assertTrue(cands)
                for _, chain in cands:
                    self.assertGreater(sum(cp(rows[i]) for i, _ in chain), 0)

    def test_the_siege_building_set_names_real_buildings(self):
        """Breakage only: the set the besieged econ score keeps is read from the data (which buildings are worth it under
        siege is judged live, README "What offline tests may check")."""
        from rules.econ import game_rows, siege_keep
        ids = {r['id'] for r in game_rows('building', False)}
        keep = siege_keep()
        self.assertTrue(keep)
        self.assertEqual([k for k in keep if k not in ids], [])


if __name__ == '__main__':
    unittest.main()
