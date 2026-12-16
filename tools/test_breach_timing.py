"""Defense Breaches timing (rules/opsbrain/casting.py, base-kill block): cast only once a wave army of the member's
current go stands within BC_BREACH_R of the leader's base, never twice inside the effect. Runs the emitted bytecode
from label `bk_ph` through the probe. AIMOD_TEST_BOOT picks the boot file."""
import unittest

from campaign_probe import Obj, Probe
from rules.thresholds import BC_BREACH_R

T, GO = 400.0, 300.0


class OpsProbe(Probe):
    def __init__(self):
        super().__init__(wanted={'build_ops'})


class BreachTimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = OpsProbe()

    @classmethod
    def tearDownClass(cls):
        cls.base = None

    def case(self, armies, wave=True, go=GO, last_cast=None, mission='MDefenseSabotage', level=1, war=True):
        """armies: [(distance to the base, left-with-wave time or None)]. Returns (reached MakeEnum, logs)."""
        import copy
        p = copy.copy(self.base)
        p.maps = {i: {} for i in p.map_ids.values()}
        p.calls, p.handlers, p.logs = [], {}, []
        fac, leader, blbe = Obj(kind='Fremen'), Obj(kind='Harkonnen'), Obj(posx=0, posy=0)
        p.wars = {frozenset({fac, leader})} if war else set()
        ents = [Obj(owner=fac, posx=d, posy=0, isMilitia=False) for d, _ in armies]
        m = lambda n: p.maps[p.map_ids[n]]
        m('bcp')[blbe] = 2
        m('bcseen')[blbe] = T - 5
        m('bkv')[fac] = level
        if go is not None:
            m('bcgt')[fac] = go
        for a, (_, left) in zip(ents, armies):
            if left is not None:
                m('bcdpa')[a] = left
        if last_cast is not None:
            m('bcds')[blbe] = last_cast
        lst = [Obj(id=mission, hasBeenUsed=False)]
        p.setup('build_ops', lst=lst, t=T, fac=fac, bkl=leader, blbe=blbe, blb=blbe, bct=0.0,
                state=Obj(time=T, armies=ents))
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=T)))
        where = p.run('bk_ph', {'bk_end'}, before_op='MakeEnum')
        return where == 'MakeEnum', p

    def test_no_cast_while_no_wave_army_is_in_range(self):
        self.assertFalse(self.case([(BC_BREACH_R + 50, GO + 5)])[0])

    def test_no_cast_for_an_army_that_is_in_range_but_not_of_this_go(self):
        self.assertFalse(self.case([(100, None)])[0])
        self.assertFalse(self.case([(100, GO - 20)])[0])

    def test_cast_once_a_wave_army_of_the_go_is_in_range(self):
        self.assertTrue(self.case([(BC_BREACH_R + 50, GO + 5), (BC_BREACH_R - 10, GO + 5)])[0])

    def test_no_second_cast_inside_the_effect(self):
        self.assertFalse(self.case([(100, GO + 5)], last_cast=T - 30)[0])
        self.assertTrue(self.case([(100, GO + 5)], last_cast=T - 100)[0])

    def test_other_gates_still_hold(self):
        self.assertFalse(self.case([(100, GO + 5)], war=False)[0])
        self.assertFalse(self.case([(100, GO + 5)], level=0)[0])
        self.assertFalse(self.case([(100, GO + 5)], mission='MCeaseFire')[0])


if __name__ == '__main__':
    unittest.main()
