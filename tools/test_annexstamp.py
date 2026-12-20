"""Annex reserve stamp (`stamp_reserve`) and freshness/stock gate (`auth_bound`) in rules/annexstamp.py:
ownership contracts and emitted-bytecode invariants for missing, stale, covered, newly cleared, and
two-faction same-tick samples."""
import ast
import copy
import unittest
from pathlib import Path

from campaign_probe import Obj, Probe
from rules.annexstamp import auth_bound, stamp_reserve
from rules.common import B, FB, RES_AUTHORITY, TR_AB_FRESH

_RULES = Path(__file__).resolve().parent / 'rules'
_CALLERS = ('authbuild.py', 'councilprop.py', 'research.py', 'trade.py', 'tradegoods.py')


class AnnexStampContractTests(unittest.TestCase):
    def test_stamp_reserve_and_auth_bound_live_in_annexstamp(self):
        self.assertEqual(stamp_reserve.__module__, 'rules.annexstamp')
        self.assertEqual(auth_bound.__module__, 'rules.annexstamp')

    def test_callers_import_auth_bound_from_annexstamp_not_trade(self):
        for rel in _CALLERS:
            tree = ast.parse((_RULES / rel).read_text(encoding='utf-8'))
            from_annexstamp = [
                n for n in tree.body
                if isinstance(n, ast.ImportFrom) and n.module == 'rules.annexstamp'
                and any(a.name == 'auth_bound' for a in n.names)
            ]
            self.assertEqual(len(from_annexstamp), 1, f'{rel} should import auth_bound at top level from rules.annexstamp')
            from_trade = [
                n for n in ast.walk(tree)
                if isinstance(n, ast.ImportFrom) and n.module == 'rules.trade'
                and any(a.name == 'auth_bound' for a in n.names)
            ]
            self.assertEqual(from_trade, [], f'{rel} must not import auth_bound from rules.trade')

    def test_valuation_delegates_reserve_write_to_stamp_reserve(self):
        tree = ast.parse((_RULES / 'annex' / 'valuation.py').read_text(encoding='utf-8'))
        calls = [
            n for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'stamp_reserve'
        ]
        self.assertEqual(len(calls), 1)
        direct_maps = [
            n.args[3].value for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == '_global_map'
            and len(n.args) > 3 and isinstance(n.args[3], ast.Constant)
            and n.args[3].value in ('acmin', 'acmt')
        ]
        self.assertEqual(direct_maps, [])


class AnnexStampBytecodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None  # one build is ~1.1 GB

    def setUp(self):
        self.p = copy.copy(self.__class__.p)
        self.p.maps = {i: {} for i in self.p.map_ids.values()}
        self.p.calls, self.p.handlers, self.p.logs, self.p.wars = [], {}, [], set()
        self.cx = next(f['cx'] for f in self.p.frames.values() if 'cx' in f)
        self.get_res_id = self.cx.fn('ent.Faction.getResource').findex.value

    @staticmethod
    def _resolve(fb):
        for idx, field, name in fb.fix:
            fb.ops[idx].df[field].value = fb.labels[name] - (idx + 1)

    def _stamp(self, fac, cnmin, now):
        cx = self.cx
        fb = FB(cx, [cx.t('ent.Faction'), cx.t('f64')], cx.t('void'))
        b = B(fb)
        big = b.const('f64', 1 << 30)
        stamp_reserve(fb, b, cx, 0, 1, big)
        fb.label('done')
        self._resolve(fb)
        self.p.frame = {'cx': cx}
        self.p.fb = fb
        self.p.regs = {0: fac, 1: float(cnmin)}
        self.p.traps = []
        self.p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=float(now))))
        self.assertEqual(self.p.run(0, {'done'}), 'done')

    def _is_bound(self, fac, auth_stock, now):
        cx = self.cx
        fb = FB(cx, [cx.t('ent.Faction')], cx.t('void'))
        b = B(fb)
        out = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=out, value=False)
        auth_bound(fb, b, cx, 0, 'free')
        fb.op('Bool', dst=out, value=True)
        fb.label('free')
        self._resolve(fb)
        self.p.frame = {'cx': cx}
        self.p.fb = fb
        self.p.regs = {0: fac}
        self.p.traps = []
        self.p.handlers = {self.get_res_id: lambda f, ri: float(auth_stock) if ri == RES_AUTHORITY else 0.0}
        self.p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=float(now))))
        self.assertEqual(self.p.run(0, {'free'}), 'free')
        return self.p.regs[out]

    def test_missing_sample_is_not_bound(self):
        fac = Obj(kind='Atreides')
        acmin = self.p.maps[self.p.map_ids['acmin']]
        acmt = self.p.maps[self.p.map_ids['acmt']]
        self.assertFalse(self._is_bound(fac, 0.0, 100.0))
        acmin[fac] = 200.0
        self.assertFalse(self._is_bound(fac, 0.0, 100.0))
        acmin.clear()
        acmt[fac] = 100.0
        self.assertFalse(self._is_bound(fac, 0.0, 100.0))

    def test_fresh_covered_and_stale_samples(self):
        fac = Obj(kind='Atreides')
        acmin = self.p.maps[self.p.map_ids['acmin']]
        acmt = self.p.maps[self.p.map_ids['acmt']]
        self._stamp(fac, 200.0, 100.0)
        self.assertEqual(acmin[fac], 200.0)
        self.assertEqual(acmt[fac], 100.0)
        self.assertTrue(self._is_bound(fac, 199.0, 100.0))
        self.assertTrue(self._is_bound(fac, 199.0, 100.0 + TR_AB_FRESH))
        self.assertFalse(self._is_bound(fac, 200.0, 100.0))
        self.assertFalse(self._is_bound(fac, 250.0, 100.0))
        self.assertFalse(self._is_bound(fac, 0.0, 100.0 + TR_AB_FRESH + 1.0))

    def test_newly_cleared_sample_removes_cost_and_old_timestamp_alone_cannot_bind(self):
        fac = Obj(kind='Smugglers')
        acmin = self.p.maps[self.p.map_ids['acmin']]
        acmt = self.p.maps[self.p.map_ids['acmt']]
        self._stamp(fac, 200.0, 100.0)
        self.assertTrue(self._is_bound(fac, 50.0, 100.0))
        self._stamp(fac, float(1 << 30), 120.0)
        self.assertNotIn(fac, acmin)
        self.assertEqual(acmt[fac], 100.0)
        self.assertFalse(self._is_bound(fac, 50.0, 120.0))
        self._stamp(fac, 150.0, 130.0)
        self.assertEqual(acmin[fac], 150.0)
        self.assertEqual(acmt[fac], 130.0)
        self.assertTrue(self._is_bound(fac, 50.0, 130.0))

    def test_two_factions_sharing_a_tick_stay_isolated(self):
        fac_a, fac_b = Obj(kind='Atreides'), Obj(kind='Harkonnen')
        acmin = self.p.maps[self.p.map_ids['acmin']]
        acmt = self.p.maps[self.p.map_ids['acmt']]
        self._stamp(fac_a, 240.0, 500.0)
        self._stamp(fac_b, 120.0, 500.0)
        self.assertEqual((acmin[fac_a], acmin[fac_b]), (240.0, 120.0))
        self.assertEqual((acmt[fac_a], acmt[fac_b]), (500.0, 500.0))
        self.assertTrue(self._is_bound(fac_a, 150.0, 500.0))
        self.assertFalse(self._is_bound(fac_b, 150.0, 500.0))
        self._stamp(fac_a, float(1 << 30), 500.0)
        self.assertNotIn(fac_a, acmin)
        self.assertEqual(acmin[fac_b], 120.0)
        self.assertEqual(acmt[fac_b], 500.0)
        self.assertFalse(self._is_bound(fac_a, 50.0, 500.0))
        self.assertTrue(self._is_bound(fac_b, 50.0, 500.0))


if __name__ == '__main__':
    unittest.main()
