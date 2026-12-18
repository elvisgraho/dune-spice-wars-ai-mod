"""Base alarm (rules/heal/homehold.py `build_base_alarm`, docs/AI-POLICY.md "Own-base fight hold"): the wrapper of
checkStructures' `SiegeComponent.isUnderAttack` runs to its Ret without a trap and never turns vanilla's true into false. Which
structures count and when the Defense goes is judged in a live match."""
import unittest

from campaign_probe import Obj, Probe

VANILLA = 'ent.comp.SiegeComponent.isUnderAttack'


class BaseAlarmRuns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def answer(self, vanilla, main_base, entity=True):
        p = self.p.setup('build_base_alarm')
        p.logs = []
        st = Obj()
        p.regs[0] = Obj(entity=st if entity else None)
        by_name = {VANILLA: lambda s: vanilla, 'ent.Structure.get_isActiveMainBase': lambda s: main_base}
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        ret = next(i for i, o in enumerate(p.fb.ops) if o.op == 'Ret')
        p.run(0, {ret}, limit=2000)
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        return p.regs[p.frame['r']]

    def test_a_main_base_counts_as_under_attack_and_vanillas_true_stays(self):
        for vanilla, main_base, entity in ((False, True, True), (True, False, True), (True, True, True), (False, False, True),
                                           (False, True, False)):
            with self.subTest(vanilla=vanilla, main_base=main_base, entity=entity):
                r = self.answer(vanilla, main_base, entity)
                if vanilla:
                    self.assertTrue(r)


if __name__ == '__main__':
    unittest.main()
