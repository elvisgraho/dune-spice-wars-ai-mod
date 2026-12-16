"""BC_M_NEAR: the base campaign's go ends on the near M (armies within BC_M_R of the base), muster keeps the far M.
Both builds (switch off = the default, on) run the emitted numbers / phase / member sections through the probe."""
import contextlib
import copy
import unittest
from unittest.mock import patch

from campaign_probe import Obj, Probe

BC_KEEP, BC_M_R, BC_M_GRACE = 0.7, 450, 120


@contextlib.contextmanager
def near_on():
    with patch('rules.bkcamp.numbers.BC_M_NEAR', True), patch('rules.bkcamp.phase.BC_M_NEAR', True):
        yield


class Arr(list):
    """An ArrayObj: Reflect.field(it, 'array') is the backing array."""

    def get(self, name):
        return self if name == 'array' else None


def army(x, power, owner):
    return Obj(posx=x, posy=0, power=power, owner=owner)


_ON = {}


def probe(on):
    """The default build (switch off), or one build with BC_M_NEAR on shared by the module's classes."""
    if not on:
        return Probe.shared()
    if 'p' not in _ON:
        _ON['p'] = Probe(build=near_on)
    return copy.copy(_ON['p'])


def tearDownModule():
    _ON.clear()


class NearBase(unittest.TestCase):
    ON = False

    @classmethod
    def setUpClass(cls):
        cls.p = probe(cls.ON)

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def setUp(self):
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.handlers = {}
        self.p.wars = set()

    def numbers(self, armies, fac, ld, stage_x=700, others=None, t=100):
        """Run the emitted M loop over `armies` for member `fac` (staging structure at stage_x, base at 0,0)."""
        p, base = self.p, Obj(posx=0, posy=0)
        ai = next(i for i, n in p.names.items() if n.endswith('get_isAIPlayer'))
        p.handlers[ai] = lambda e: e.get('ai', True)
        st = Obj(armies=armies, factions=Arr([fac] + list(others or ())), time=t)
        stg = {m: Obj(posx=stage_x, posy=0) for m in [fac] + list(others or ())}
        p.setup('_emit_numbers', fac=fac, ld=ld, be=base, st=st, sarr=armies, t=t, k=0, mm_=0.0, mn=0.0, pp=0.0, q=0.0, zero=0.0,
                bcsg=stg, bcpm={})
        return p, base

    @staticmethod
    def loop(p):
        """From the armies' length read (just before the loop's `ma` head) to the end of the M / gm sections."""
        start = p.fb.labels['ma'] - 2
        assert p.fb.ops[start].op == 'Field', p.fb.ops[start].op
        return p.run(start, {'gm_d'})

    def run_numbers(self, *a, **kw):
        p, base = self.numbers(*a, **kw)
        self.loop(p)
        return p, base


class NumbersTests:
    def armies(self, fac, human):
        return [army(300, 100, fac),      # inside the ring: near
                army(650, 200, fac),      # staging side of B, outside the ring: M only
                army(2000, 400, fac),     # nowhere near: neither
                army(400, 50, human)]     # a human at truce with us, at war with the leader: near

    def fixture(self):
        fac, ld, human = Obj(kind='F'), Obj(kind='L'), Obj(kind='H', ai=False)
        self.p.wars = {frozenset({human, ld})}
        p, base = self.run_numbers(self.armies(fac, human), fac, ld)
        return p, fac, base

    def test_m_counts_the_staging_side_and_mn_only_the_ring(self):
        p, fac, base = self.fixture()
        self.assertEqual(p.regs[p.frame['mm_']], 350.0)
        self.assertEqual(p.regs[p.frame['mn']], 150.0)

    def test_the_posted_m_is_the_far_m_unless_it_is_the_go_bar(self):
        p, fac, base = self.fixture()
        self.assertEqual(p.maps[p.map_ids['bcmm']][fac], 350.0)

    def test_p_counts_every_own_army(self):
        p, fac, base = self.fixture()
        self.assertEqual(p.regs[p.frame['pp']], 700.0)


class SwitchOffNumbers(NearBase, NumbersTests):
    def test_nothing_new_is_posted_and_gm_stays_the_far_value(self):
        p, fac, base = self.fixture()
        self.assertNotIn('bcmn', p.map_ids)
        self.assertEqual(p.regs[p.frame['gm']], 350.0)

    def test_the_phase_never_reads_the_near_value(self):
        p = self.p
        gmn = p.frames['_emit_phase']['gmn']
        fb = p.frames['_emit_phase']['fb']
        used = [o.op for o in fb.ops for k in ('a', 'b', 'src') if k in o.df and o.df[k].value == gmn]
        self.assertEqual(used, [])

    def test_go_below_keep_of_the_far_m_stands_with_far_armies(self):
        p = self.phase(el=200, gm=1500.0, gmn=300.0)
        self.assertEqual(p.run('p2k', {'p_none', 'p_cond'}), 'p_none')

    def phase(self, el, gm, gmn, dd=1000.0):
        fac, base = Obj(), Obj()
        p = self.p.setup('_emit_phase', fac=fac, be=base, ph=2, nph=2, el=el, dd=dd, gm=gm, gmn=gmn, thr=0.0)
        return p


class SwitchOnNumbers(NearBase, NumbersTests):
    ON = True

    def test_the_near_m_is_posted_and_the_strongest_members_near_m_wins(self):
        fac, ld, human, ally = Obj(kind='F'), Obj(kind='L'), Obj(kind='H', ai=False), Obj(kind='A')
        self.p.wars = {frozenset({human, ld})}
        p, base = self.numbers(self.armies(fac, human), fac, ld, others=[ally])
        m = p.map_ids
        for name, v in (('bcmm', 5000.0), ('bcmn', 400.0), ('bcmmt', 95), ('bcmmb', base)):
            p.maps[m[name]][ally] = v
        self.loop(p)
        self.assertEqual(p.maps[m['bcmn']][fac], 150.0)
        self.assertEqual(p.regs[p.frame['gm']], 5000.0)
        self.assertEqual(p.regs[p.frame['gmn']], 400.0)

    def test_a_stale_or_other_base_reading_does_not_count_in_the_near_m(self):
        fac, ld, human, ally = Obj(kind='F'), Obj(kind='L'), Obj(kind='H', ai=False), Obj(kind='A')
        self.p.wars = {frozenset({human, ld})}
        p, base = self.numbers(self.armies(fac, human), fac, ld, others=[ally])
        m = p.map_ids
        for name, v in (('bcmm', 5000.0), ('bcmn', 4000.0), ('bcmmt', 10), ('bcmmb', base)):
            p.maps[m[name]][ally] = v
        self.loop(p)
        self.assertEqual(p.regs[p.frame['gmn']], 150.0)

    def phase(self, el, gm, gmn, dd=1000.0):
        fac, base = Obj(), Obj()
        return self.p.setup('_emit_phase', fac=fac, be=base, ph=2, nph=2, el=el, dd=dd, gm=gm, gmn=gmn, thr=0.0)

    def test_a_go_whose_near_m_is_below_keep_ends_after_the_grace(self):
        p = self.phase(el=BC_M_GRACE + 10, gm=1500.0, gmn=0.5 * 1000.0 * BC_KEEP)
        self.assertEqual(p.run('p2k', {'p_none', 'p_cond'}), 'p_cond')
        self.assertEqual(p.regs[p.frame['nph']], 3)

    def test_far_armies_do_not_hold_the_go_after_the_grace(self):
        p = self.phase(el=BC_M_GRACE + 10, gm=9e9, gmn=0.0)
        self.assertEqual(p.run('p2k', {'p_none', 'p_cond'}), 'p_cond')

    def test_a_near_m_above_keep_holds_the_go(self):
        p = self.phase(el=BC_M_GRACE + 10, gm=1500.0, gmn=1.1 * 1000.0 * BC_KEEP)
        self.assertEqual(p.run('p2k', {'p_none', 'p_cond'}), 'p_none')

    def test_before_the_grace_the_far_m_still_holds_the_go(self):
        p = self.phase(el=BC_M_GRACE - 10, gm=1500.0, gmn=0.0)
        self.assertEqual(p.run('p2k', {'p_none', 'p_cond'}), 'p_none')

    def test_muster_to_go_still_reads_the_far_m(self):
        fac, base = Obj(), Obj()
        p = self.p.setup('_emit_phase', fac=fac, be=base, ph=1, nph=1, dd=1000.0, mm_=1300.0, mn=0.0, gm=1300.0,
                         gmn=0.0, thr=0.0, kkill=1.25)
        p.run('p1', {'p_none', 'p_cond'})
        self.assertEqual(p.regs[p.frame['nph']], 2)


class LogTests:
    def state_row(self):
        p = self.p
        fac, base = Obj(kind='Fremen'), Obj(life=1.0)
        p.setup('_emit_member', fac=fac, be=base, dd=1000.0, mm_=1500.0, mn=600.0, pp=1600.0, ph=2, t=100.0)
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.run('act', {'act2'})
        return [r for r in p.logs if r.get('e') == 'bcamp' and r.get('act') == 'state']

    def test_the_state_row_carries_both_m_and_mn(self):
        rows = self.state_row()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['M'], rows[0]['Mn']), (1500, 600))


class SwitchOffLog(NearBase, LogTests):
    pass


class SwitchOnLog(NearBase, LogTests):
    ON = True


if __name__ == '__main__':
    unittest.main()
