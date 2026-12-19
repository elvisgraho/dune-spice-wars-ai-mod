"""Offline contract and Probe tests for pre-commit base-gun guards, focus cleanup, and march_member heal immunity.

Covers:
1. `rules/focus.py`:
   - Campaign group collection and `ArmySiege` release are gated on active `bks.STRIKE` (`STRIKE >= GO`).
   - Focus target radius around `M` is capped at `BK_ENGAGE_R` (70), preventing distant `fgrp keep` trails.
   - Emptied groups (`n <= 0` / `GL <= 0`) clear `fk['tg'][M]` and log `fgrp act=end why=gone`.
2. `rules/strike.py` + `rules/leave.py`:
   - Pre-commit (`bks.STRIKE` inactive): ring-waiting marchers (`<= BC_ARR_RING + BC_KS_AT` from `cbase`) are excluded
     from `camp`, and enemies inside `BC_ARR_RING` of the campaign base are refused by `strike.py` and `leave.py`.
3. `rules/heal/picks.py` (`no_regen_heal`) + `rules/heal/retreat.py` (`_rt_supply`):
   - `bks.march_member` immunity is checked independently of / before `_campaign_owned` (8 s `CLAIMED` TTL),
     while preserving `< LIFE_CRIT` withdrawal.
"""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

_ROOT = Path(__file__).resolve().parents[1]
_RULES = _ROOT / 'tools' / 'rules'
_HAS_PROBE = (_ROOT / 'work' / 'data.original.cdb').is_file() and (_ROOT / 'backup' / 'hlboot.dat').is_file()


def _parse(relpath):
    src = (_RULES / relpath).read_text(encoding='utf-8')
    return src, ast.parse(src)


def _find_func(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f'function {name} not found')


def _call_lines(node, match_fn):
    lines = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call) and match_fn(n):
            lines.append(n.lineno)
    return sorted(lines)


def _is_attr(node, attr):
    return isinstance(node, ast.Attribute) and node.attr == attr


def _is_name(node, name):
    return isinstance(node, ast.Name) and node.id == name


class FocusAndMarchContractTests(unittest.TestCase):
    """Pure-Python AST/contract checks (run anywhere, including isolated worktrees without data.original.cdb)."""

    def test_focus_gates_campaign_and_armysiege_on_strike_active(self):
        src, tree = _parse('focus.py')
        helper = _find_func(tree, '_strike_active')
        attrs = {n.attr for n in ast.walk(helper) if isinstance(n, ast.Attribute)}
        self.assertIn('STRIKE', attrs)
        self.assertIn('GO', attrs)

        bf = _find_func(tree, 'build_focus')
        sa_lines = _call_lines(bf, lambda c: _is_name(c.func, '_strike_active'))
        # Called at campaign collection, release cbase guard, and release march_member guard
        self.assertGreaterEqual(len(sa_lines), 3)
        siege_lines = _call_lines(
            bf,
            lambda c: _is_name(c.func, '_do_on')
            and any(isinstance(a, ast.Constant) and a.value == 'ArmySiege' for a in c.args),
        )
        self.assertEqual(len(siege_lines), 1)
        self.assertTrue(any(line < siege_lines[0] for line in sa_lines))
        self.assertIn("bks.STRIKE", src)

    def test_focus_caps_enemy_distance_at_bk_engage_r_and_clears_empty_group(self):
        src, tree = _parse('focus.py')
        grp = _find_func(tree, 'group')
        # Enemy distance cap uses BK_ENGAGE_R, never LOCAL
        local_uses = [n.lineno for n in ast.walk(grp) if _is_name(n, 'LOCAL')]
        engage_uses = [n.lineno for n in ast.walk(grp) if _is_name(n, 'BK_ENGAGE_R')]
        self.assertEqual(local_uses, [], 'focus.py group() must not use LOCAL (250) as enemy distance cap')
        self.assertGreaterEqual(len(engage_uses), 1)

        # Empty-group exits (n <= 0, GL <= 0) jump to E('nh2'), not E('e')
        self.assertNotIn("fb.op('JSLte', a=n, b=b.const('i32', 0), offset=E('e'))", src)
        self.assertNotIn("fb.op('JSLte', a=GL, b=zero, offset=E('e'))", src)
        self.assertIn("fb.op('JSLte', a=n, b=b.const('i32', 0), offset=E('nh2'))", src)
        self.assertIn("fb.op('JSLte', a=GL, b=zero, offset=E('nh2'))", src)

    def test_strike_guards_precommit_ring_marchers_and_base_gun_zone(self):
        src, tree = _parse('strike.py')
        bs = _find_func(tree, 'build_strike')
        attrs = {n.attr for n in ast.walk(bs) if isinstance(n, ast.Attribute)}
        self.assertIn('STRIKE', attrs)
        self.assertIn('GO', attrs)
        # Pre-commit ring exclusion in camp collection + pre-commit BC_ARR_RING target guards in Pass 1 & Pass 3
        self.assertIn('BC_ARR_RING + BC_KS_AT', src)
        self.assertGreaterEqual(src.count("b.const('f64', BC_ARR_RING)"), 2)

    def test_leave_guards_precommit_enemies_inside_ring(self):
        src, tree = _parse('leave.py')
        bl = _find_func(tree, 'build_leave')
        attrs = {n.attr for n in ast.walk(bl) if isinstance(n, ast.Attribute)}
        self.assertIn('STRIKE', attrs)
        self.assertIn('GO', attrs)
        self.assertIn("b.const('f64', BC_ARR_RING)", src)
        # The pre-commit guard must run BEFORE the dad <= BC_ARR_RING + BC_KS_AT bypass
        pc_pos = src.index("fb.label('lv_pc')")
        rn_pos = src.index("b.const('f64', BC_ARR_RING + BC_KS_AT)")
        self.assertLess(pc_pos, rn_pos)

    def test_heal_picks_and_retreat_check_march_member_before_campaign_owned(self):
        for relpath, fn_name in (('heal/picks.py', 'no_regen_heal'), ('heal/retreat.py', '_rt_supply')):
            with self.subTest(relpath=relpath, fn=fn_name):
                _src, tree = _parse(relpath)
                fn = _find_func(tree, fn_name)
                mm_lines = _call_lines(fn, lambda c: _is_attr(c.func, 'march_member'))
                co_lines = _call_lines(fn, lambda c: _is_name(c.func, '_campaign_owned'))
                self.assertGreaterEqual(len(mm_lines), 1)
                self.assertGreaterEqual(len(co_lines), 1)
                self.assertLess(
                    mm_lines[0],
                    co_lines[0],
                    f'{relpath}:{fn_name} must check bks.march_member before _campaign_owned',
                )


def _run_compiled(p, fid, args, handlers=None, maps=None, wars=None):
    fn = next(f for f in p.code.functions if f.findex.value == fid)
    _, labels, _ = p.built[fid]
    base = p.frames['build_retreat']
    p.frame = {'cx': base['cx'], 'helpers': base['helpers']}
    p.fb = SimpleNamespace(ops=fn.ops, regs=[r.value for r in fn.regs], labels=labels)
    p.regs = dict(enumerate(args))
    p.traps = []
    p.calls = []
    p.logs = []
    p.maps = {i: {} for i in p.map_ids.values()}
    if maps:
        p.maps.update(maps)
    p.handlers = handlers or {}
    p.wars = set(wars or ())
    ret_pc = next(i for i, op in enumerate(fn.ops) if op.op == 'Ret')
    stop = p.run(0, {ret_pc}, limit=40000)
    assert stop == ret_pc, f'did not reach Ret: {stop}'
    return p.regs.get(fn.ops[ret_pc].df['ret'].value), p.logs


@unittest.skipUnless(_HAS_PROBE, 'requires work/data.original.cdb and backup/hlboot.dat')
class FocusAndMarchProbeTests(unittest.TestCase):
    """Emitted-bytecode contract tests via Probe.shared()."""

    @classmethod
    def setUpClass(cls):
        from campaign_probe import Probe
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _focus_setup(self, *, my_units, enemies, cbase=None, order=None, strike_t=None, go_t=90.0,
                     now=100.0, extra_maps=None):
        from campaign_probe import Obj
        from rules import bkstate as bks

        p = self.p.setup('build_focus')
        frame = p.frame
        fid = {n: i for i, n in p.names.items()}
        fac = Obj(kind='Fremen', armies=Obj(array=list(my_units)))
        enemy_fac = Obj(kind='Atreides')
        for u in my_units:
            u['owner'] = fac
        for e in enemies:
            e['owner'] = enemy_fac
        orders = [order] if order is not None else []
        p.regs.update({0: Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=orders))), 1: 2.0})
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now, armies=list(my_units) + list(enemies))))
        p.wars = {frozenset((fac, enemy_fac))}
        if cbase is not None:
            cbase['owner'] = enemy_fac
            cbase['mainBase'] = True
            enemy_fac['base'] = cbase
            enemy_fac['mainBase'] = cbase
            enemy_fac['mainBases'] = [cbase]
            p.maps[p.map_ids['bkv']][fac] = 2
            p.maps[p.map_ids[bks.V_TGT]][fac] = enemy_fac
            p.maps[p.map_ids[bks.CAMP_BASE]][fac] = cbase
            p.maps[p.map_ids[bks.PHASE]][cbase] = 2
            p.maps[p.map_ids[bks.GO]][cbase] = go_t
            if strike_t is not None:
                p.maps[p.map_ids[bks.STRIKE]][cbase] = strike_t
            for u in my_units:
                p.maps[p.map_ids[bks.CLAIMED]][u] = now - 1.0
                p.maps[p.map_ids[bks.MARCH_GO]][u] = go_t
                p.maps[p.map_ids[bks.MARCH_BASE]][u] = cbase
        for mname, mapping in (extra_maps or {}).items():
            p.maps[p.map_ids[mname]].update(mapping)
        p.logs = []
        p.calls = []
        da = frame['cx'].fn('ent.Entity.doAction')
        da_ret = p.code.types[p.code.types[da.type.value].definition.ret.value].definition
        ok_idx = [c.name.resolve(p.code) for c in da_ret.constructs].index('Success')
        p.handlers = {
            frame['helpers']['wormonly']: lambda a: False,
            frame['helpers']['leave']: lambda a, e, d: 0,
            fid['ent.Entity.get_armor']: lambda e: e.get('armor', 0.0),
            fid['ent.Entity.get_attackRange']: lambda e: e.get('attackRange', 10.0),
            fid['ent.Entity.canBeAttacked']: lambda e, f: e.get('attackable', True),
            fid['ent.Entity.canFightWith']: lambda a, e, ref: True,
            fid['ent.Entity.getFightingTarget']: lambda a: a.get('fightingTarget'),
            fid['ent.Entity.doAction']: lambda *a: (ok_idx,),
            fid['ent.Structure.get_isActiveMainBase']: lambda s: bool(s.get('mainBase', False)),
            fid['ent.Unit.hasSafeRegen']: lambda a: a.get('safeRegen', True),
            fid['$HCombatStats.unitCombatStats']: lambda a: a.get('stats', Obj(op=50.0)),
            fid['$HCombatStats.structureCombatStats']: lambda s: [],
            fid['$HPowerScore.offensivePotential']: lambda st, arm: st.get('op', 50.0),
        }
        stop = p.run(0, {'end'}, limit=80000)
        self.assertEqual(stop, 'end')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        return p, fac, enemy_fac

    def test_focus_precommit_skips_camp_and_never_issues_armysiege(self):
        from campaign_probe import Obj

        cbase = Obj(_cls='ent.Structure', posx=0.0, posy=0.0, life=10000.0, armor=0.0)
        marcher = Obj(_cls='ent.Army', posx=130.0, posy=0.0, life=1000.0, stats=Obj(op=100.0))
        defender = Obj(_cls='ent.Army', posx=30.0, posy=0.0, life=400.0, attackRange=20.0, stats=Obj(op=80.0))

        # Pre-commit (STRIKE is null): marcher is neither focused nor sent ArmySiege(cbase) even if assigned last pass
        p, _fac, _ef = self._focus_setup(
            my_units=[marcher], enemies=[defender], cbase=cbase, strike_t=None,
            extra_maps={'fgt': {marcher: defender}, 'fgg': {marcher: cbase}, 'fgp': {marcher: 100.0}},
        )
        self.assertEqual(p.maps[p.map_ids['fgt']], {})
        self.assertEqual(sum(n == 'ent.Entity.doAction' for n, _ in p.calls), 0)

        # Committed (STRIKE >= GO): local defender inside BK_ENGAGE_R IS focused
        marcher2 = Obj(_cls='ent.Army', posx=50.0, posy=0.0, life=1000.0, stats=Obj(op=100.0))
        p2, _fac2, _ef2 = self._focus_setup(
            my_units=[marcher2], enemies=[defender], cbase=cbase, strike_t=95.0,
        )
        self.assertIs(p2.maps[p2.map_ids['fgt']].get(marcher2), defender)

    def test_focus_distance_cap_blocks_far_targets_on_base_and_unoccupied_village(self):
        from campaign_probe import Obj
        from rules.thresholds import ACTION, BK_ENGAGE_R, MILITARY, T_STRUCT

        cbase = Obj(_cls='ent.Structure', posx=0.0, posy=0.0, life=10000.0, armor=0.0)
        attacker = Obj(_cls='ent.Army', posx=50.0, posy=0.0, life=1000.0, stats=Obj(op=100.0))
        far_enemy = Obj(_cls='ent.Army', posx=BK_ENGAGE_R + 80.0, posy=0.0, life=400.0, attackRange=20.0, stats=Obj(op=80.0))

        # Committed base-kill: far enemy (> BK_ENGAGE_R) is ignored
        p, _, _ = self._focus_setup(my_units=[attacker], enemies=[far_enemy], cbase=cbase, strike_t=95.0)
        self.assertEqual(p.maps[p.map_ids['fgt']], {})

        # Un-occupied village in Action: far enemy (> BK_ENGAGE_R) is ignored
        vil = Obj(_cls='ent.Structure', posx=0.0, posy=0.0, life=5000.0, armor=0.0, siege=Obj(occupier=None, contested=False))
        order = Obj(_cls='logic.ai.AIOrder', type=(MILITARY,), targetType=(T_STRUCT,), phase=ACTION, units=[attacker], target=vil)
        p2, _, _ = self._focus_setup(my_units=[attacker], enemies=[far_enemy], order=order)
        self.assertEqual(p2.maps[p2.map_ids['fgt']], {})

    def test_focus_empty_group_clears_standing_target_and_logs_end_gone(self):
        from campaign_probe import Obj
        from rules.thresholds import ACTION, MILITARY, T_STRUCT

        vil = Obj(_cls='ent.Structure', posx=0.0, posy=0.0, life=5000.0, armor=0.0, siege=Obj(occupier=None, contested=False))
        old_tgt = Obj(_cls='ent.Army', posx=20.0, posy=0.0, life=400.0)
        order = Obj(_cls='logic.ai.AIOrder', type=(MILITARY,), targetType=(T_STRUCT,), phase=ACTION, units=[], target=vil)

        p, fac, _ = self._focus_setup(my_units=[], enemies=[old_tgt], order=order)
        # Re-run with pre-populated per-faction fktg[fac][vil] = old_tgt
        p.maps[p.map_ids['fktg']][fac] = {vil: old_tgt}
        p.logs.clear()
        p.regs[0] = Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=[order])))
        p.maps[p.frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=104.0, armies=[old_tgt])))
        stop = p.run(0, {'end'}, limit=80000)
        self.assertEqual(stop, 'end')
        self.assertNotIn(vil, p.maps[p.map_ids['fktg']].get(fac, {}))
        ends = [e for e in p.logs if e.get('e') == 'fgrp' and e.get('act') == 'end' and e.get('why') == 'gone']
        self.assertEqual(len(ends), 1)
        self.assertEqual(ends[0].get('n'), 0.0)

    def test_leave_refuses_precommit_enemy_inside_base_ring_and_allows_committed(self):
        from campaign_probe import Obj
        from rules import bkstate as bks
        from rules.leave import LV_OFFROUTE

        for strike_t, expect_refused in ((None, True), (95.0, False)):
            with self.subTest(strike_t=strike_t):
                p = self.p.setup('build_leave')
                cx = p.frame['cx']
                fid = {n: i for i, n in p.names.items()}
                fac, foe = Obj(kind='Fremen'), Obj(kind='Atreides')
                cbase = Obj(_cls='ent.Structure', posx=0.0, posy=0.0, owner=foe, mainBase=True)
                foe['base'] = cbase
                foe['mainBase'] = cbase
                foe['mainBases'] = [cbase]
                army = Obj(_cls='ent.Army', posx=130.0, posy=0.0, owner=fac)
                enemy = Obj(_cls='ent.Army', posx=28.0, posy=0.0, owner=foe)
                p.maps = {i: {} for i in p.map_ids.values()}
                p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
                p.maps[p.map_ids['bkv']][fac] = 2
                p.maps[p.map_ids[bks.V_TGT]][fac] = foe
                p.maps[p.map_ids[bks.CAMP_BASE]][fac] = cbase
                p.maps[p.map_ids[bks.CLAIMED]][army] = 99.0
                p.maps[p.map_ids[bks.GO]][cbase] = 90.0
                if strike_t is not None:
                    p.maps[p.map_ids[bks.STRIKE]][cbase] = strike_t
                p.handlers = {
                    fid['ent.Entity.getFightingTarget']: lambda a: None,
                    fid['ent.Structure.get_isActiveMainBase']: lambda s: True,
                }
                p.regs[0], p.regs[1], p.regs[2] = army, enemy, cbase
                stop = p.run(0, {'end'}, limit=20000)
                self.assertEqual(stop, 'end')
                verdict = p.regs[p.frame['res']]
                if expect_refused:
                    self.assertEqual(verdict, LV_OFFROUTE)
                else:
                    self.assertGreaterEqual(verdict, 0)

    def test_strike_precommit_excludes_ring_marchers_and_base_gun_enemies(self):
        from campaign_probe import Obj
        from rules import bkstate as bks
        from rules.thresholds import STRIKE_T

        for ax, ex, expect_action in ((130.0, 28.0, False), (190.0, 105.0, False), (300.0, 250.0, True)):
            with self.subTest(ax=ax, ex=ex):
                p = self.p.setup('build_strike')
                frame = p.frame
                fid = {n: i for i, n in p.names.items()}
                fac, foe = Obj(kind='Fremen'), Obj(kind='Atreides')
                cbase = Obj(_cls='ent.Structure', posx=0.0, posy=0.0, owner=foe, mainBase=True)
                foe['base'] = cbase
                foe['mainBase'] = cbase
                foe['mainBases'] = [cbase]
                marcher = Obj(_cls='ent.Army', posx=ax, posy=0.0, owner=fac)
                enemy = Obj(_cls='ent.Army', posx=ex, posy=0.0, owner=foe)
                fac['armies'] = Obj(array=[marcher])
                p.wars = {frozenset((fac, foe))}
                p.maps = {i: {} for i in p.map_ids.values()}
                p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, armies=[marcher, enemy])))
                p.maps[p.map_ids['bkv']][fac] = 2
                p.maps[p.map_ids[bks.V_TGT]][fac] = foe
                p.maps[p.map_ids[bks.CAMP_BASE]][fac] = cbase
                p.maps[p.map_ids[bks.PHASE]][cbase] = 2
                p.maps[p.map_ids[bks.GO]][cbase] = 90.0
                p.maps[p.map_ids[bks.CLAIMED]][marcher] = 99.0
                p.maps[p.map_ids[bks.MARCH_GO]][marcher] = 90.0
                p.maps[p.map_ids[bks.MARCH_BASE]][marcher] = cbase
                p.regs.update({0: Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=[]))), 1: STRIKE_T})
                p.logs = []
                p.calls = []
                da = frame['cx'].fn('ent.Entity.doAction')
                da_ret = p.code.types[p.code.types[da.type.value].definition.ret.value].definition
                ok_idx = [c.name.resolve(p.code) for c in da_ret.constructs].index('Success')
                p.handlers = {
                    frame['helpers']['wormonly']: lambda a: False,
                    frame['helpers']['leave']: lambda a, e, d: 2,
                    frame['threat']: lambda *a: 10.0,
                    frame['cover']: lambda *a: 0.0,
                    frame['pw']: lambda a: 100.0,
                    frame['striking']: lambda a: False,
                    fid['ent.Entity.getFightingTarget']: lambda a: None,
                    fid['ent.Structure.get_isActiveMainBase']: lambda s: True,
                    fid['ent.Entity.doAction']: lambda *a: (ok_idx,),
                }
                stop = p.run(0, {'end'}, limit=40000)
                self.assertEqual(stop, 'end')
                self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
                actions = sum(n == 'ent.Entity.doAction' for n, _ in p.calls)
                if expect_action:
                    self.assertGreaterEqual(actions, 1)
                else:
                    self.assertEqual(actions, 0)

    def test_heal_picks_and_retreat_protect_march_member_past_claimed_ttl(self):
        from campaign_probe import Obj
        from rules import bkstate as bks
        from rules.thresholds import CLAIM_TTL, LIFE_CRIT
        from test_retreat_wave import NOW, Wrapper

        p = self.p
        # 1. no_regen_heal: march_member with stale CLAIMED (> CLAIM_TTL) and 0 supply is removed from Resupply when >= LIFE_CRIT,
        #    but kept when dying (< LIFE_CRIT).
        fid_nrh = next(fid for fid, (src, _, _) in p.built.items() if src.endswith('no_regen_heal'))
        fn_nrh = next(f for f in p.code.functions if f.findex.value == fid_nrh)
        orig_gu = next(op.df['fun'].value for op in fn_nrh.ops if op.op == 'Call2')
        fid_by_name = {n: i for i, n in p.names.items()}
        cx = p.frames['build_retreat']['cx']
        h = p.frames['build_retreat']['helpers']
        fac = Obj(kind='Fremen')
        cbase = Obj(_cls='ent.Structure', posx=0.0, posy=0.0, mainBase=True)
        healthy_m = Obj(_cls='ent.Army', owner=fac, lifeRatio=max(0.8, LIFE_CRIT + 0.3), supply=0.0, maxSupply=100.0, safeRegen=True)
        dying_m = Obj(_cls='ent.Army', owner=fac, lifeRatio=LIFE_CRIT * 0.5, supply=0.0, maxSupply=100.0, safeRegen=True)
        res_in = [healthy_m, dying_m]
        maps = {
            cx.global_of('$Game'): Obj(inst=Obj(state=Obj(time=NOW))),
            cx.global_of('$Const'): Obj(valueCache=None),
            p.map_ids[bks.PHASE]: {cbase: 2},
            p.map_ids[bks.GO]: {cbase: NOW - 100.0},
            p.map_ids[bks.CLAIMED]: {healthy_m: NOW - CLAIM_TTL - 40.0, dying_m: NOW - CLAIM_TTL - 40.0},
            p.map_ids[bks.MARCH_GO]: {healthy_m: NOW - 100.0, dying_m: NOW - 100.0},
            p.map_ids[bks.MARCH_BASE]: {healthy_m: cbase, dying_m: cbase},
        }
        handlers = {
            orig_gu: lambda aiu, f: list(res_in),
            h['wormheld']: lambda a: False,
            h['occhold']: lambda a: False,
            fid_by_name['hl.types.ArrayObj.remove']: lambda arr, x: (arr.remove(x) or True) if x in arr else False,
            fid_by_name['ent.Entity.get_lifeRatio']: lambda a: a.get('lifeRatio', 1.0),
            fid_by_name['ent.Structure.get_isActiveMainBase']: lambda s: bool(s.get('mainBase', False)),
            fid_by_name['ent.Army.isInHostileZone']: lambda a: False,
            fid_by_name['ent.Army.isGainingSupply']: lambda a: False,
            fid_by_name['ent.Unit.hasSafeRegen']: lambda a: a.get('safeRegen', True),
        }
        res_out, logs = _run_compiled(p, fid_nrh, [Obj(), Obj()], handlers=handlers, maps=maps)
        self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])
        self.assertNotIn(healthy_m, res_out)
        self.assertIn(dying_m, res_out)

        # 2. _rt_supply (build_retreat): march_member with stale CLAIMED (> CLAIM_TTL) is NOT counted short (sf == 1.0, no SUP_PEN)
        w = Wrapper(p, raw=1.2)
        m = w.march(10.0)
        for a in (w.wave, m):
            a['lifeRatio'] = max(0.8, LIFE_CRIT + 0.3)
            p.maps[p.map_ids[bks.CLAIMED]][a] = NOW - CLAIM_TTL - 40.0
        w.p.handlers[w.p.frames['build_retreat']['short']] = lambda f, a: True
        w.p.handlers[w.p.frames['build_retreat']['mission']] = lambda f, a: True
        w.p.handlers[w.p.frames['build_retreat']['land']] = lambda f, e: 0.0
        w.p.handlers[w.fid['ent.Entity.get_lifeRatio']] = lambda a: a.get('lifeRatio', 1.0)
        w.p.handlers[w.fid['ent.Structure.get_isActiveMainBase']] = lambda s: bool(s.get('mainBase', False))
        _bal, logs2 = w.run()
        self.assertEqual([e for e in logs2 if e.get('e') == 'trap'], [])
        self.assertAlmostEqual(w.p.regs[w.p.frame['sf']], 1.0, places=3)


if __name__ == '__main__':
    unittest.main()
