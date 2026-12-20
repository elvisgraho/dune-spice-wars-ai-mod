"""Contract and Probe tests for Early Pressure & Independent Strategy (Stages 1-4):

1. Stage 1 `rules/stratlevers.py` (`press-target` wrapper): diplomacy orientation reads the scanner's own
   private `_bk_target`, never the rival's, and isolates independent planners `P1` and `P2`.
2. Stage 1 `rules/strat.py` & `rules/raidlaunch.py`: per-faction `_fac_map` isolation for `sfail` and `rlaunch`
   so `P1`'s cooldown stamp blocks `P1` while `P2` skips the block and evaluates normally.
3. Stage 1 `rules/pressready.py` (`build_raid_why`) & `rules/raidlaunch.py` (`build_raid`): `aimod_raidwhy`
   returns the exact first failing gate (`'fight'`, `'ctrl'`, `'worm'`, `'life'`, `'zpw'`, `'claim'`, `'busy'`,
   `'rec'`, `'-'`), and `build_raid` skips harvesters cleanly without incrementing `nr`.
4. Stage 3A `rules/victory.py` & `rules/vproact.py`: `V_PROACT[fac] = 1` on voluntary pick, cleared on consensus
   leader; stall breaker ignores stale `P_POST_T` or mismatched `P_POST_B`, respects active village siege progress,
   and switches to an actionable 2nd opponent (even if farther) when stalled.
5. Stage 4 `rules/opsbrain/asnrace.py` (`build_asn_target`): rejects `< ASN_AGENTS` when not holding
   `Assassination`, ignores voluntary `V_TGT` (`V_PROACT == 1`), and protects a running assassination when
   `REAL_ETA` is absent or `>= ETA_MAX`.
6. `VANILLA_FACTIONS` leak guard contract: `offercap.build_offer_cap` returns `{'offer-cap': 0}` when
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


def _armies(n):
    from campaign_probe import Obj
    return Obj(array=Arr([Obj(isMilitia=False, isDead=False, harvestComponent=None) for _ in range(n)]))


def _structs(n):
    from campaign_probe import Obj
    return Obj(array=Arr([Obj() for _ in range(n)]))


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

    # ---- Test 3: Stage 1 harvester exclusion & aimod_raidwhy

    def test_raidwhy_returns_exact_first_failing_gate(self):
        from campaign_probe import Obj
        from rules.thresholds import FREE_P, MILITARY, PATROL, RAID_LIFE, RESUPPLY, WORM_HOLD

        now = 200.0

        def why(army, *, orders=None, rec=False, dy=50.0, ly=100.0, wfled=None, claimed=False):
            p = _fresh_probe(self.p)
            p.setup('build_raid_why')
            cx = p.frame['cx']
            p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now)))
            if wfled is not None:
                p.maps[p.map_ids['wfled']][army] = wfled
            if claimed:
                p.maps[p.map_ids['tkp']][army] = float(FREE_P) + 1.0
                p.maps[p.map_ids['tkt']][army] = now
            p.regs.update({0: army, 1: orders, 2: rec, 3: dy, 4: ly})
            self.assertEqual(p.run(0, {'end'}), 'end')
            self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
            return p.regs[p.frame['res']]

        # Priority order: fight > ctrl > worm > life > zpw > claim > busy > rec > -
        self.assertEqual(why(Obj(isFighting=True, hasControl=False, life=0.1, power=0.0)), 'fight')
        self.assertEqual(why(Obj(isFighting=False, hasControl=False, life=0.1, power=0.0)), 'ctrl')
        self.assertEqual(why(Obj(life=0.1, power=0.0), wfled=now - WORM_HOLD * 0.5), 'worm')
        self.assertEqual(why(Obj(life=RAID_LIFE - 0.1, power=0.0)), 'life')
        self.assertEqual(why(Obj(life=1.0, power=0.0)), 'zpw')

        a_claim = Obj(life=1.0, power=50000.0)
        self.assertEqual(why(a_claim, orders=[Obj(type=(MILITARY,), units=[a_claim])], claimed=True), 'claim')

        a_busy = Obj(life=1.0, power=50000.0)
        self.assertEqual(why(a_busy, orders=[Obj(type=(MILITARY,), units=[a_busy])], rec=True, dy=150.0, ly=100.0), 'busy')

        a_rec = Obj(life=1.0, power=50000.0)
        self.assertEqual(why(a_rec, orders=[Obj(type=(PATROL,), units=[a_rec])], rec=True, dy=150.0, ly=100.0), 'rec')

        # Ready army passes even with Patrol/Resupply orders, expired worm hold, and recovery closer than land.
        a_ok = Obj(life=1.0, power=50000.0)
        non_blocking = [Obj(type=(PATROL,), units=[a_ok]), Obj(type=(RESUPPLY,), units=[a_ok])]
        self.assertEqual(why(a_ok, orders=non_blocking, wfled=now - WORM_HOLD - 1.0, rec=True, dy=50.0, ly=100.0), '-')

    def test_build_raid_skips_harvesters_without_incrementing_nr(self):
        from campaign_probe import Obj
        from rules.thresholds import START

        now = 100.0
        fac = Obj(kind='Fremen', structures=Obj(array=Arr([])))
        rival = Obj(kind='Atreides')
        vil = Obj(owner=rival, mainBase=False, posx=10.0, posy=0.0, siege=Obj(besiegingFaction=None))

        def run_for_armies(units, *, follow_after_ydone=False):
            p = _fresh_probe(self.p)
            p.setup('build_raid')
            cx = p.frame['cx']
            hp = p.frame['helpers']
            fac['armies'] = Obj(array=Arr(list(units)))
            p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now)))
            p.maps[p.map_ids['spv']][fac] = vil
            p.maps[p.map_ids['spa']][fac] = False
            p.wars = {frozenset((fac, rival))}
            def stub_siegeable(out, k, f, a):
                if k == 'Pillage':
                    out.append(vil)
                return out

            wind_fids = [fid for fid, info in p.built.items() if info[0] == 'siege.build_wind_fallback']
            p.handlers = {
                p.frame['defend']: lambda f: None,
                p.frame['land']: lambda f, e: 100.0,
                p.frame['cover']: lambda *a: 0.0,
                p.frame['pw']: lambda a: a.get('power', 50000.0),
                p.frame['raidable']: lambda a, o: True,
                hp['dmzv']: lambda f, v: False,
                hp['land']: lambda f, e: 100.0,
                hp['trip']: lambda a, v: 50.0,
                hp['raidsup']: lambda *a: True,
                cx.fn('$HAI.getDefaultStructureArgs').findex.value: lambda k: Obj(),
                cx.fn('logic.ai.$AIMilitary.getSiegeableVillages').findex.value: stub_siegeable,
                **{fid: stub_siegeable for fid in wind_fids},
                cx.fn('logic.ai.AIMilitary.get_aggressiveness').findex.value: lambda m: 50.0,
                cx.fn('logic.ai.AIMilitary.getActionRequiredAggressivenessByKind').findex.value: lambda m, k: 50.0,
            }
            if 'raidwhy' in hp:
                p.handlers[hp['raidwhy']] = lambda *a: '-'
            p.regs.update({0: Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=Arr([]))), gauges=None), 1: float(START)})
            stop = p.run(0, {'ydone', 'vdone', 'end'})
            self.assertEqual(stop, 'ydone')
            nr_val = p.regs[p.frames['raid_launch']['nr']]
            post_stop = None
            if follow_after_ydone:
                post_stop = p.run('ydone', {'nrnear', 'vdone', 'end'})
            self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
            return nr_val, post_stop, p.maps[p.map_ids['prw']].get(fac)

        harv = Obj(owner=fac, isMilitia=False, isDead=False, isTransported=False,
                   harvestComponent=Obj(), posx=0.0, posy=0.0, life=1.0, power=50000.0)
        combat = Obj(owner=fac, isMilitia=False, isDead=False, isTransported=False,
                     harvestComponent=None, posx=0.0, posy=0.0, life=1.0, power=50000.0)

        nr_harv, post_stop, prw = run_for_armies([harv], follow_after_ydone=True)
        self.assertEqual(nr_harv, 0)
        self.assertEqual(post_stop, 'vdone')
        self.assertEqual(prw, 'far')

        nr_mixed, _, _ = run_for_armies([harv, combat])
        self.assertEqual(nr_mixed, 1)

    # ---- Test 4: Stage 3A V_PROACT voluntary flag & vproact stall breaker

    def _run_victory(self, *, us, others, bkenr, bkl=None, bke=None, bkd=None, bkrt=None,
                     prev_bkv=None, prev_vtgt=None, prev_vobj=None, prev_vdid=None,
                     p_post=None, pm_post=None, p_post_b=None, p_post_t=None,
                     camp_base=None, spv_entry=None, prev_vpro=None, now=100.0, wars=None):
        from campaign_probe import Obj
        from rules import bkstate as bks

        p = _fresh_probe(self.p)
        state = Obj(time=now, factions=Arr([us, *others]))
        p.setup('build_victory_tick')
        cx = p.frame['cx']
        ids = p.map_ids
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        if wars:
            p.wars = set(wars)
        if bkenr is not None:
            p.maps[ids[bks.ROUTES_RAW]][state] = bkenr
        if bkl is not None:
            p.maps[ids['bkl']][state] = bkl
        for f, v in (bke or {}).items():
            p.maps[ids[bks.PLAN_ETA]][f] = v
        for f, v in (bkd or {}).items():
            p.maps[ids[bks.REAL_ETA]][f] = v
        for f, v in (bkrt or {}).items():
            p.maps[ids[bks.ROUTE_NAME]][f] = v
        if prev_bkv is not None:
            p.maps[ids[bks.PLAN_LEVEL]][us] = prev_bkv
        if prev_vtgt is not None:
            p.maps[ids[bks.V_TGT]][us] = prev_vtgt
        if prev_vobj is not None:
            p.maps[ids[bks.V_RESP]][us] = prev_vobj
        if prev_vdid is not None:
            p.maps[ids[bks.V_DID]][us] = prev_vdid
        if prev_vpro is not None:
            p.maps[ids[bks.V_PROACT]][us] = prev_vpro
        if p_post is not None:
            p.maps[ids[bks.P_POST]][us] = p_post
        if pm_post is not None:
            p.maps[ids[bks.PM_POST]][us] = pm_post
        if p_post_b is not None:
            p.maps[ids[bks.P_POST_B]][us] = p_post_b
        if p_post_t is not None:
            p.maps[ids[bks.P_POST_T]][us] = p_post_t
        if camp_base is not None:
            p.maps[ids[bks.CAMP_BASE]][us] = camp_base
        if spv_entry is not None:
            p.maps[ids['spv']][us] = spv_entry

        by_name = {
            'ent.Faction.get_mainBase': lambda f: f.get('mainBase'),
            'ent.Faction.getResource': lambda f, i: f.get('h', 0.0),
        }
        p.handlers = {fid: by_name[n] for fid, n in p.names.items() if n in by_name}
        p.handlers[p.frame['helpers']['fpow']] = lambda f, obs: f.get('pw', 0.0)
        p.regs.update({0: Obj(controller=Obj(owner=us)), 1: 1.0})
        self.assertEqual(p.run(0, {'end'}), 'end')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        return (
            p.maps[ids[bks.V_RESP]].get(us),
            p.maps[ids[bks.PLAN_LEVEL]].get(us),
            p.maps[ids[bks.V_TGT]].get(us),
            p.maps[ids[bks.V_PROACT]].get(us),
            p.maps[ids[bks.V_STALL_SKIP]].get(us, {}),
        )

    def test_vproact_voluntary_flag_and_stall_breaker(self):
        from campaign_probe import Obj
        from rules import bkstate as bks
        from rules.thresholds import FRONT_R
        from rules.vproact import PROACTIVE_KEEP, PROACTIVE_MIN_STRUCTS, PROACTIVE_STALL_T, PROACTIVE_START

        mb_us = Obj(posx=0.0, posy=0.0, mainBase=True, life=1.0)
        us = Obj(kind='Corrino', mainBase=mb_us, mainBases=Arr([mb_us]), h=12000.0,
                 armies=_armies(PROACTIVE_START), structures=_structs(PROACTIVE_MIN_STRUCTS))
        mb_ot = Obj(posx=300.0, posy=0.0, mainBase=True, life=1.0)
        ot = Obj(kind='Harkonnen', mainBase=mb_ot, mainBases=Arr([mb_ot]), h=12000.0, pw=200.0)
        mb_mid = Obj(posx=500.0, posy=0.0, mainBase=True, life=1.0)
        mid_unact = Obj(kind='Smugglers', mainBase=mb_mid, mainBases=Arr([mb_mid]), h=12000.0, pw=100.0)
        mb_far = Obj(posx=900.0, posy=0.0, mainBase=True, life=1.0)
        far_act = Obj(kind='Fremen', mainBase=mb_far, mainBases=Arr([mb_far]), h=12000.0, pw=300.0)
        far_vil = Obj(owner=far_act, mainBase=False, isDead=False,
                      posx=float(FRONT_R) * 0.5, posy=0.0, zone=Obj(owner=far_act))
        far_act['structures'] = Obj(array=Arr([far_vil]))

        # 1. Voluntary pick writes V_PROACT[us] = 1 (both all-routes-with-no-leader and Domination-only).
        for bkenr in (7, 0):
            with self.subTest(voluntary_bkenr=bkenr):
                resp, lvl, tgt, vpro, _ = self._run_victory(us=us, others=[ot, far_act], bkenr=bkenr)
                self.assertEqual((resp, lvl, tgt, vpro), ('intervene', 2, far_act, 1))

        # 2. Real consensus leader clears V_PROACT[us] even if previously set.
        resp, lvl, tgt, vpro, _ = self._run_victory(
            us=us, others=[ot, far_act], bkenr=7, bkl=ot,
            bke={ot: 61.0, us: 120.0}, bkd={ot: 60.0}, bkrt={ot: 'heg', us: 'heg'},
            prev_vpro=1,
        )
        self.assertEqual((resp, lvl, tgt), ('intervene', 2, ot))
        self.assertIsNone(vpro)

        # 3. Stall breaker checks on sticky incumbent `ot` (at PROACTIVE_KEEP armies, age >= PROACTIVE_STALL_T).
        us_keep = Obj(kind='Corrino', mainBase=mb_us, mainBases=Arr([mb_us]), h=12000.0,
                      armies=_armies(PROACTIVE_KEEP))
        now = 100.0 + float(PROACTIVE_STALL_T) + 50.0
        base_kw = dict(
            us=us_keep, others=[ot, mid_unact, far_act], bkenr=0,
            prev_bkv=2, prev_vtgt=ot, prev_vobj='intervene', prev_vdid=100,
            now=now, p_post=800.0, pm_post=0.0, camp_base=mb_ot,
        )

        # 3a. Stale P_POST_T (> BC_D_FRESH) -> ignores stall, keeps `ot`.
        _, _, tgt, vpro, skips = self._run_victory(
            **base_kw, p_post_b=mb_ot, p_post_t=now - float(bks.BC_D_FRESH) - 5.0,
        )
        self.assertIs(tgt, ot)
        self.assertEqual(vpro, 1)
        self.assertNotIn(ot, skips)

        # 3b. Mismatched P_POST_B (!= ot's bound base) -> ignores stall, keeps `ot`.
        _, _, tgt, _, skips = self._run_victory(
            **base_kw, p_post_b=mb_far, p_post_t=now - 5.0,
        )
        self.assertIs(tgt, ot)
        self.assertNotIn(ot, skips)

        # 3c. Active village siege progress on `ot` -> respects progress, keeps `ot`.
        vil_ot = Obj(owner=ot, siege=Obj(besiegingFaction=us_keep))
        _, _, tgt, _, skips = self._run_victory(
            **base_kw, p_post_b=mb_ot, p_post_t=now - 5.0, spv_entry=vil_ot,
        )
        self.assertIs(tgt, ot)
        self.assertNotIn(ot, skips)

        # 3d. Valid stall -> stamps V_STALL_SKIP[us][ot] and switches to actionable `far_act` even though
        # `far_act` (900) is farther than both `ot` (300) and unactionable `mid_unact` (500).
        resp, lvl, tgt, vpro, skips = self._run_victory(
            **base_kw, p_post_b=mb_ot, p_post_t=now - 5.0,
        )
        self.assertEqual((resp, lvl, vpro), ('intervene', 2, 1))
        self.assertIs(tgt, far_act)
        self.assertEqual(skips.get(ot), now)

    # ---- Test 5: Stage 4 asnrace staffing & running-assassination protection

    def _run_asn_target(self, *, us, prev_target=None, agents=None, holding_asn=False,
                        is_assassinating=False, asn_pc=0.5, v_tgt=None, v_proact=None,
                        v_tgt2=None, real_eta=None, own_asn=None, routes_raw=7):
        from campaign_probe import Obj
        from rules import bkstate as bks

        p = _fresh_probe(self.p)
        p.setup('build_asn_target')
        cx = p.frame['cx']
        st = Obj(time=400.0)
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=st))
        p.maps[cx.global_of('$Const')] = Obj(fValuesCache=None)
        if routes_raw is not None:
            p.maps[p.map_ids[bks.ROUTES_RAW]][st] = routes_raw
        if v_tgt is not None:
            p.maps[p.map_ids[bks.V_TGT]][us] = v_tgt
        if v_proact is not None:
            p.maps[p.map_ids[bks.V_PROACT]][us] = v_proact
        if v_tgt2 is not None:
            p.maps[p.map_ids[bks.V_TGT2]][us] = v_tgt2
        if own_asn is not None:
            p.maps[p.map_ids[bks.ASN_TARGET]][us] = own_asn
        for f, eta in (real_eta or {}).items():
            p.maps[p.map_ids[bks.REAL_ETA]][f] = eta

        cancelled = []
        complete = [Obj(id='Assassination', hasBeenUsed=False)] if holding_asn else []
        by_name = {
            'ent.Faction.get_spyManager': lambda f: Obj(),
            'ent.Faction.get_missionManager': lambda f: Obj(),
            'ent.Faction.getResource': lambda f, r: 2000.0,
            'ent.Faction.getCachedResNetProd': lambda f, r: 100.0,
            'logic.faction.SpyManager.isAssassinating': lambda s: is_assassinating,
            'logic.faction.SpyManager.getCurrentAgentsNb': lambda s: agents,
            'logic.faction.SpyManager.getAssassinationInfiltrationCellCount': lambda s: 0,
            'logic.faction.SpyManager.getAssassinationFactor': lambda s: 0.5,
            'logic.faction.SpyManager.getAssassinationPercent': lambda s, t: asn_pc,
            'logic.faction.SpyManager.doCancelAssassination': lambda s, t: cancelled.append(t),
            'logic.faction.SpyManager.getNbSlots': lambda s, a: 3,
            'logic.faction.SpyManager.getCurrentLevel': lambda s, a, r: 1,
            'logic.faction.SpyManager.getNbCounterIntelAgents': lambda s: 0,
            '$HSpying.getAssignmentFromInfiltration': lambda c, f: 3,
            'logic.faction.MissionManager.getStartedMissions': lambda mm, t: [],
            'logic.faction.MissionManager.getCompleteMissions': lambda mm, t: complete,
            'hl.types.ArrayObj.copy': list,
            'logic.ai.Spying.rerollAgentAssignments': lambda s: None,
        }
        p.handlers = {cx.fn(n).findex.value: fn for n, fn in by_name.items()}
        p.handlers[p.frame['orig'].findex.value] = lambda *a: None
        sp = Obj(f=us, assassinationTarget=prev_target)
        p.regs.update({0: sp})
        self.assertEqual(p.run(0, {'end'}), 'end')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        return sp, p.maps[p.map_ids[bks.ASN_TARGET]].get(us), cancelled, p.logs

    def test_asnrace_staffing_voluntary_and_running_protection(self):
        from campaign_probe import Obj
        from rules import bkstate as bks
        from rules.opsbrain.asnrace import ASN_AGENTS

        us = Obj(kind='Atreides')
        racer = Obj(kind='Harkonnen')
        racer2 = Obj(kind='Fremen')

        # 1. Staffing < ASN_AGENTS rejected when not holding Assassination; allowed at >= ASN_AGENTS or while holding.
        sp, asn_t, _, logs = self._run_asn_target(
            us=us, agents=ASN_AGENTS - 1, holding_asn=False, v_tgt=racer, real_eta={racer: 200.0},
        )
        self.assertIsNone(sp['assassinationTarget'])
        self.assertIsNone(asn_t)
        skips = [e for e in logs if e.get('e') == 'asnskip']
        self.assertTrue(skips and skips[0]['why'] == 3)

        sp, asn_t, _, _ = self._run_asn_target(
            us=us, agents=ASN_AGENTS, holding_asn=False, v_tgt=racer, real_eta={racer: 200.0},
        )
        self.assertIs(sp['assassinationTarget'], racer)
        self.assertIs(asn_t, racer)

        sp, asn_t, _, _ = self._run_asn_target(
            us=us, agents=ASN_AGENTS - 1, holding_asn=True, v_tgt=racer, real_eta={racer: 200.0},
        )
        self.assertIs(sp['assassinationTarget'], racer)
        self.assertIs(asn_t, racer)

        # 2. Voluntary V_TGT (V_PROACT == 1) is ignored; real racer in V_TGT2 is still selected.
        sp, asn_t, _, _ = self._run_asn_target(
            us=us, agents=ASN_AGENTS, v_tgt=racer, v_proact=1, real_eta={racer: 200.0},
        )
        self.assertIsNone(sp['assassinationTarget'])
        self.assertIsNone(asn_t)

        sp, asn_t, _, _ = self._run_asn_target(
            us=us, agents=ASN_AGENTS, v_tgt=racer, v_proact=1, v_tgt2=racer2,
            real_eta={racer: 200.0, racer2: 200.0},
        )
        self.assertIs(sp['assassinationTarget'], racer2)
        self.assertIs(asn_t, racer2)

        # 3. Running assassination is protected when REAL_ETA is absent or >= ETA_MAX.
        for eta_map in ({}, {racer: float(bks.ETA_MAX)}):
            with self.subTest(running_eta=eta_map):
                sp, asn_t, cancelled, _ = self._run_asn_target(
                    us=us, prev_target=racer, own_asn=racer, agents=ASN_AGENTS,
                    is_assassinating=True, asn_pc=0.0, real_eta=eta_map,
                )
                self.assertEqual(cancelled, [])
                self.assertIs(asn_t, racer)
                self.assertIs(sp['assassinationTarget'], racer)

        # Control: finite unwinnable REAL_ETA cancels our running assassination.
        _, asn_t, cancelled, _ = self._run_asn_target(
            us=us, prev_target=racer, own_asn=racer, agents=ASN_AGENTS,
            is_assassinating=True, asn_pc=0.0, real_eta={racer: 1.0},
        )
        self.assertEqual(cancelled, [racer])
        self.assertIsNone(asn_t)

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
