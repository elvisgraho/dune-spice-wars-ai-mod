"""Contract and Probe tests for Early Pressure & Independent Strategy isolation and VANILLA_FACTIONS guards:

1. Stage 1 `rules/stratlevers.py` (`press-target` wrapper): diplomacy orientation reads the scanner's own
   private `_bk_target`, never the rival's, and isolates independent planners `P1` and `P2`.
2. Stage 1 `rules/strat.py` & `rules/raidlaunch.py`: per-faction `_fac_map` isolation for `sfail` and `rlaunch`
   so `P1`'s cooldown stamp blocks `P1` while `P2` skips the block and evaluates normally.
3. `VANILLA_FACTIONS` leak guard contract: `offercap.build_offer_cap` returns `{'offer-cap': 0}` when
   `VANILLA_FACTIONS` is non-empty, and `ops.build_ops_keep` / `council.build_council_vote` bypass modded
   behavior for `VANILLA_FACTIONS`.
"""
import ast
import copy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock
import weakref

_ROOT = Path(__file__).resolve().parents[1]
_RULES = _ROOT / 'tools' / 'rules'
_HAS_DATA = (_ROOT / 'work' / 'data.original.cdb').is_file()
_HAS_PROBE = _HAS_DATA and (_ROOT / 'backup' / 'hlboot.dat').is_file()


class Arr(list):
    """ArrayObj stand-in: Reflect.field(it, 'array') returns itself."""

    def get(self, name):
        return self if name == 'array' else None


def _parse(relpath):
    src = (_RULES / relpath).read_text(encoding='utf-8')
    return src, ast.parse(src)


def _find_func(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f'function {name} not found')


def _calls_matching(node, fn_name, map_name=None):
    hits = []
    for n in ast.walk(node):
        if not isinstance(n, ast.Call):
            continue
        if not (isinstance(n.func, ast.Name) and n.func.id == fn_name):
            continue
        if map_name is None or any(isinstance(a, ast.Constant) and a.value == map_name for a in n.args):
            hits.append(n)
    return hits


def _fresh_probe(base):
    p = copy.copy(base)
    p.maps = {i: {} for i in p.map_ids.values()}
    p.logs = []
    p.calls = []
    p.wars = set()
    p.handlers = {}
    return p


class EarlyPressureContractTests(unittest.TestCase):
    """Pure-Python contract checks (run anywhere without CDB or hlboot)."""

    def test_sfail_and_rlaunch_use_fac_map(self):
        _, strat_tree = _parse('strat.py')
        bs = _find_func(strat_tree, 'build_strat')
        self.assertTrue(_calls_matching(bs, '_fac_map', 'sfail'), 'build_strat must bind sfail via _fac_map')
        self.assertEqual(_calls_matching(bs, '_global_map', 'sfail'), [], 'build_strat must not use shared global sfail')

        _, rl_tree = _parse('raidlaunch.py')
        rl = _find_func(rl_tree, 'raid_launch')
        self.assertTrue(_calls_matching(rl, '_fac_map', 'rlaunch'), 'raid_launch must bind rlaunch via _fac_map')
        self.assertEqual(_calls_matching(rl, '_global_map', 'rlaunch'), [], 'raid_launch must not use shared global rlaunch')

    def test_offercap_returns_zero_when_vanilla_factions_non_empty(self):
        from rules import offercap

        def _forbid(*_a, **_kw):
            raise AssertionError('build_offer_cap must not inspect or mutate doTrade when VANILLA_FACTIONS is set')

        cx = SimpleNamespace(fn=_forbid)
        with mock.patch.object(offercap, 'VANILLA_FACTIONS', ('Atreides',)):
            self.assertEqual(offercap.build_offer_cap(cx), {'offer-cap': 0})

    def test_ops_keep_and_council_vote_guard_vanilla_factions_in_ast(self):
        _, ops_tree = _parse('ops.py')
        bok = _find_func(ops_tree, 'build_ops_keep')
        vgp = _calls_matching(bok, 'vanilla_gate_path')
        self.assertEqual(len(vgp), 1, 'build_ops_keep must emit vanilla_gate_path')
        self.assertTrue(any(isinstance(a, ast.Constant) and a.value == 'ret' for a in vgp[0].args))
        ops_kept_lines = [n.lineno for n in ast.walk(bok) if isinstance(n, ast.Name) and n.id == 'OPS_KEPT']
        self.assertTrue(ops_kept_lines)
        self.assertLess(vgp[0].lineno, min(ops_kept_lines), 'vanilla_gate_path must precede OPS_KEPT check')

        _, cn_tree = _parse('council.py')
        bcv = _find_func(cn_tree, 'build_council_vote')
        vg_calls = sorted(_calls_matching(bcv, 'vanilla_gate'), key=lambda n: n.lineno)
        self.assertGreaterEqual(len(vg_calls), 2, 'build_council_vote must guard both CN_VOTED repeat-skip and ballot steering')
        labels = [next((a.value for a in c.args if isinstance(a, ast.Constant) and isinstance(a.value, str)), None) for c in vg_calls]
        self.assertIn('cv_ae', labels)
        self.assertIn('cv_end', labels)


@unittest.skipUnless(_HAS_PROBE, 'requires work/data.original.cdb and backup/hlboot.dat')
class EarlyPressureProbeTests(unittest.TestCase):
    """Emitted-bytecode contract tests via Probe.shared()."""

    @classmethod
    def setUpClass(cls):
        from campaign_probe import Probe
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    # ---- Test 1: Stage 1 stratlevers.py diplomacy orientation

    def test_stratlevers_diplomacy_orientation(self):
        from campaign_probe import Obj
        from rules import bkstate as bks

        p1 = Obj(kind='Atreides')
        p2 = Obj(kind='Harkonnen')
        rival = Obj(kind='Fremen')

        def eval_press_target(planner, bkt_map):
            p = _fresh_probe(self.p)
            p.setup('press-target')
            cx = p.frame['cx']
            p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
            p.wars = {frozenset((p1, rival)), frozenset((p2, rival))}
            for fac, tgt in bkt_map.items():
                if tgt is not None:
                    p.maps[p.map_ids[bks.PLAN_LEVEL]][fac] = 2
                    p.maps[p.map_ids[bks.V_TGT]][fac] = tgt
            # Hook both the (possibly cost.split-proxied) Call2 op[0] and orig.findex.value to return vanilla 0.
            vanilla_zero = lambda *a: 0  # noqa: E731
            p.handlers = {
                p.fb.ops[0].df['fun'].value: vanilla_zero,
                p.frame['orig'].findex.value: vanilla_zero,
                cx.fn('logic.ai.AIModule.get_aiOwner').findex.value: lambda dip: dip['owner'],
            }
            p.regs.update({0: Obj(owner=planner), 1: rival})
            self.assertEqual(p.run(0, {'end'}), 'end')
            self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
            return p.regs[p.frame['res']]

        # Mutating R's private target (R -> P1 vs R -> None) leaves P1's status at vanilla 0.
        self.assertEqual(eval_press_target(p1, {rival: p1}), 0)
        self.assertEqual(eval_press_target(p1, {rival: None}), 0)
        # Setting P1's own bkt = R lifts P1 to 1 while leaving independent planner P2 at 0.
        self.assertEqual(eval_press_target(p1, {p1: rival}), 1)
        self.assertEqual(eval_press_target(p2, {p1: rival}), 0)

    # ---- Test 2: Stage 1 per-faction sfail & rlaunch isolation

    def test_strat_sfail_isolation(self):
        from campaign_probe import Obj
        from rules.thresholds import START

        p1 = Obj(kind='Atreides')
        p2 = Obj(kind='Harkonnen')
        rival = Obj(kind='Fremen')
        vil = Obj(owner=rival, mainBase=False, siege=Obj(besiegingFaction=None))
        now = 100.0
        shared_sfail = {p1: Obj({vil: now - 10.0})}

        def run_strat(planner):
            p = _fresh_probe(self.p)
            p.setup('build_strat')
            cx = p.frame['cx']
            army = Obj(owner=planner, isMilitia=False, isDead=False, isTransported=False,
                       harvestComponent=None, life=1.0, power=100000.0)
            planner['armies'] = Obj(array=Arr([army]))
            planner['structures'] = None
            state = Obj(time=now, villages=Arr([vil]))
            p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
            p.maps[p.map_ids['sfail']] = shared_sfail
            p.wars = {frozenset((p1, rival)), frozenset((p2, rival))}
            p.handlers = {
                p.frame['pw']: lambda a: a.get('power', 100000.0),
                p.frame['short']: lambda f, a: False,
                p.frame['raidable']: lambda a, o: True,
                p.frame['home']: lambda f, r: 0.0,
                p.frame['defend']: lambda f: None,
                cx.fn('ent.Entity.canBeAttacked').findex.value: lambda e, f: True,
            }
            p.regs.update({0: Obj(controller=Obj(owner=planner, aiOrders=Obj(orders=Arr([])))), 1: float(START)})
            stop = p.run(0, {'fresh', 'vdone', 'end'})
            self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
            return stop

        self.assertEqual(run_strat(p1), 'vdone')
        self.assertEqual(run_strat(p2), 'fresh')

    def test_raidlaunch_rlaunch_isolation(self):
        from campaign_probe import Obj
        from rules.thresholds import START

        p1 = Obj(kind='Atreides', structures=Obj(array=Arr([])))
        p2 = Obj(kind='Harkonnen', structures=Obj(array=Arr([])))
        rival = Obj(kind='Fremen')
        vil = Obj(owner=rival, mainBase=False, siege=Obj(besiegingFaction=None))
        now = 100.0
        shared_rlaunch = {p1: Obj({vil: now - 10.0})}

        def run_raid(planner):
            p = _fresh_probe(self.p)
            p.setup('build_raid')
            cx = p.frame['cx']
            planner['armies'] = Obj(array=Arr([]))
            state = Obj(time=now)
            p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
            p.maps[p.map_ids['rlaunch']] = shared_rlaunch
            p.wars = {frozenset((p1, rival)), frozenset((p2, rival))}
            def stub_siegeable(out, k, f, a):
                if k == 'Pillage':
                    out.append(vil)
                return out

            wind_fids = [fid for fid, info in p.built.items() if info[0] == 'siege.build_wind_fallback']
            p.handlers = {
                p.frame['defend']: lambda f: None,
                cx.fn('$HAI.getDefaultStructureArgs').findex.value: lambda k: Obj(),
                cx.fn('logic.ai.$AIMilitary.getSiegeableVillages').findex.value: stub_siegeable,
                **{fid: stub_siegeable for fid in wind_fids},
                cx.fn('logic.ai.AIMilitary.get_aggressiveness').findex.value: lambda m: 50.0,
                cx.fn('logic.ai.AIMilitary.getActionRequiredAggressivenessByKind').findex.value: lambda m, k: 50.0,
            }
            p.regs.update({0: Obj(controller=Obj(owner=planner, aiOrders=Obj(orders=Arr([]))), gauges=None), 1: float(START)})
            stop = p.run(0, {'notrecent', 'vdone', 'end'})
            self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
            return stop

        self.assertEqual(run_raid(p1), 'vdone')
        self.assertEqual(run_raid(p2), 'notrecent')

    # ---- Test 6: VANILLA_FACTIONS live bytecode bypass for ops_keep & council_vote

    def _emit_in_memory(self, fn):
        """Run a rule builder with FB.build patched to resolve jumps in memory without mutating Probe.shared().code."""
        from inject import FB
        from rules import common

        cx = self.p.frames['build_ops_keep']['cx']
        saved_globals = dict(common.GLOBALS)
        saved_gtypes = len(cx.code.global_types)
        saved_fns = len(cx.code.functions)
        captured = {}

        def _fake_build(fb_self):
            for idx, field, name in fb_self.fix:
                fb_self.ops[idx].df[field].value = fb_self.labels[name] - (idx + 1)
            captured['fb'] = fb_self
            return -1

        try:
            common.GLOBALS.clear()
            for name, gid in self.p.map_ids.items():
                common.GLOBALS[name] = (weakref.ref(cx.code), gid)
            with mock.patch.object(FB, 'build', _fake_build):
                res = fn(cx)
            self.assertEqual(len(cx.code.global_types), saved_gtypes)
            self.assertEqual(len(cx.code.functions), saved_fns)
            return captured['fb'], res
        finally:
            common.GLOBALS.clear()
            common.GLOBALS.update(saved_globals)

    def test_ops_keep_bypasses_vanilla_factions(self):
        from campaign_probe import Obj
        from rules import ops, vgate

        frame = self.p.frames['build_ops_keep']
        site = frame['site']
        orig_fid = frame['orig'].findex.value
        saved_fun = site.df['fun'].value

        try:
            site.df['fun'].value = orig_fid
            with mock.patch.object(vgate, 'VANILLA_FACTIONS', ('Atreides',)):
                fb, _ = self._emit_in_memory(lambda cx: ops.build_ops_keep(cx, set()))
        finally:
            site.df['fun'].value = saved_fun

        ret_reg = fb.ops[-1].df['ret'].value
        keep_id = ops.OPS_KEPT[0]

        def run_keep(fac_kind):
            p = _fresh_probe(self.p)
            p.frame = {'fb': fb, 'cx': frame['cx']}
            p.fb = fb
            p.traps = []
            p.regs = {0: Obj(owner=Obj(kind=fac_kind), id=keep_id)}
            p.handlers = {orig_fid: lambda m: True}
            self.assertEqual(p.run(0, {'ret'}), 'ret')
            return p.regs[ret_reg]

        # Vanilla faction keeps vanilla's True (sweep cancels as usual); modded faction gets False (kept).
        self.assertTrue(run_keep('Atreides'))
        self.assertFalse(run_keep('Harkonnen'))

    def test_council_vote_bypasses_vanilla_factions(self):
        from campaign_probe import Obj
        from rules import council, vgate

        frame = self.p.frames['build_council_vote']
        helpers = frame['helpers']
        n_args = len(frame['args'])

        with mock.patch.object(vgate, 'VANILLA_FACTIONS', ('Atreides',)):
            fb, (tid, _) = self._emit_in_memory(lambda cx: council.build_council_vote(cx, helpers, set()))

        cx = frame['cx']
        vanilla = Obj(kind='Atreides')
        modded = Obj(kind='Harkonnen')
        state = Obj(time=100.0, landsraad=Obj())

        # Vanilla faction with CN_VOTED already set and CN_OBJ='deny': still runs vanilla placeVotes
        # and bypasses all modded council voting straight to cv_end -> ret.
        called = []
        p = _fresh_probe(self.p)
        p.frame = {'fb': fb, 'cx': cx}
        p.fb = fb
        p.traps = []
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        p.maps[p.map_ids['cnvt']][vanilla] = 2.0
        p.maps[p.map_ids['cnobj']][vanilla] = 'deny'
        p.handlers = {
            tid: lambda *a: called.append('placeVotes'),
            cx.fn('logic.ai.AIModule.get_aiOwner').findex.value: lambda pol: vanilla,
            cx.fn('logic.ai.Politics.setVotes').findex.value: lambda *a: self.fail('vanilla faction must not call setVotes'),
        }
        p.regs = {i: None for i in range(n_args)}
        p.regs[0] = Obj()
        self.assertEqual(p.run(0, {'ret'}), 'ret')
        self.assertEqual(called, ['placeVotes'])
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])

        # Contrast: modded faction with CN_VOTED == currentCouncilNumber skips repeat vanilla placeVotes.
        called_mod = []
        p2 = _fresh_probe(self.p)
        p2.frame = {'fb': fb, 'cx': cx}
        p2.fb = fb
        p2.traps = []
        p2.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        p2.maps[p2.map_ids['cnvt']][modded] = 2.0
        p2.handlers = {
            tid: lambda *a: called_mod.append('placeVotes'),
            cx.fn('logic.ai.AIModule.get_aiOwner').findex.value: lambda pol: modded,
            cx.fn('logic.state.LandsraadManager.get_currentCouncilNumber').findex.value: lambda lm: 2,
        }
        p2.regs = {i: None for i in range(n_args)}
        p2.regs[0] = Obj()
        self.assertEqual(p2.run(0, {'cv_re', 'ret'}), 'cv_re')
        self.assertEqual(called_mod, [])


if __name__ == '__main__':
    unittest.main()
