"""Offline contract / smoke tests for CF-3 combat fixes (docs/COMBAT-FEEDBACK.md §4.2, §4.3, §4.4).

Covers:
1. §4.4 (`world._build_cover1`): village turret cover stays active during the pre-occupation militia fight
   (`besiegingFaction != null`, `occupier == null`), is silenced once occupied (`occupier != null`), and skips
   non-working (`get_isWorking() == False`) or combat-blocked (`canFight() == False`) buildings.
2. §4.2 (`release.py` and `heal/siegekeep.py`):
   - `release.py` skips contested occupations and preserves an `owner_pw` reserve on hostile-owned villages while
     keeping `keep == 0` on neutral villages.
   - `siegekeep.py` (`_rt_sinc`) counts nearby uncommitted/free friendly armies (deduplicated against order units)
     before latching a `sinc` retreat on a progressing/contested occupation, while ignoring far, committed, fleeing,
     worm-held, emergency-held, dying, or low-supply armies.
3. §4.3 (`focus.py`):
   - Retains one eligible occupier (`occupiedStructure == M`, preferring permanent `hasSafeRegen`) in `mocc` while
     detaching the smallest effective surplus group to clear a low-DPS contest blocker (`contestingStructure == M`).
   - Never pulls a sole eligible occupier off its occupation.
   - Lets non-contesting fleeing runners beyond `CAPL_R` go on an occupied village.
"""
from types import SimpleNamespace
import unittest

from campaign_probe import Obj, Probe
from rules.thresholds import (
    ACTION, CAPL_R, DEFENSE, FLEE_R, MILITARY, PATROL, RESUPPLY, T_STRUCT,
)
from test_retreat_wave import NOW, Wrapper


def _run_compiled(p, fid, args, handlers=None, maps=None, wars=None):
    """Run an emitted function `fid` from `Probe.shared()` without modifying `campaign_probe.py`."""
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


class Cover1EngineContractTests(unittest.TestCase):
    """§4.4: `world._build_cover1` matches `AutoAttackComponent.isFightReady`."""

    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _run_cover1(self, siege, *, working=True, can_fight=True, power=100.0):
        p = self.p
        fid_by_name = {n: i for i, n in p.names.items()}
        cover1_fid = p.frames['build_retreat']['helpers']['cover1']
        target = Obj(posx=10.0, posy=0.0)
        battery = Obj(
            posx=0.0, posy=0.0, power=power, working=working, canFight=can_fight,
            attackRange=120.0, stats=Obj(op=50.0),
        )
        village = Obj(posx=0.0, posy=0.0, mainBase=False, siege=siege, buildings=Obj(array=[battery]))
        handlers = {
            fid_by_name['ent.Entity.get_power']: lambda e: e.get('power', 0.0),
            fid_by_name['ent.Entity.canFight']: lambda e: e.get('canFight', True),
            fid_by_name['ent.Entity.get_attackRange']: lambda e: e.get('attackRange', 0.0),
            fid_by_name['$HCombatStats.buildingCombatStats']: lambda bd: bd.get('stats'),
            fid_by_name['$HPowerScore.offensivePotential']: lambda st, arm: st.get('op', 0.0),
        }
        res, logs = _run_compiled(p, cover1_fid, [target, village, None], handlers=handlers)
        self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])
        return res

    def test_turret_cover_stays_active_during_pre_occupation_militia_fight(self):
        us = Obj(kind='Harkonnen')
        siege = Obj(besiegingFaction=us, occupier=None)
        self.assertGreater(self._run_cover1(siege), 0.0)

    def test_turret_cover_silenced_when_occupied(self):
        us = Obj(kind='Harkonnen')
        siege = Obj(besiegingFaction=us, occupier=(0, us))
        self.assertEqual(self._run_cover1(siege), 0.0)

    def test_turret_cover_skips_non_working_or_blocked_battery(self):
        siege = Obj(besiegingFaction=None, occupier=None)
        self.assertEqual(self._run_cover1(siege, working=False), 0.0)
        self.assertEqual(self._run_cover1(siege, can_fight=False), 0.0)
        self.assertGreater(self._run_cover1(siege, working=True, can_fight=True), 0.0)


class ReleaseAndSiegekeepTests(unittest.TestCase):
    """§4.2: `release.py` and `heal/siegekeep.py` reconciliation before `sinc` retreat."""

    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _run_sinc(self, extras, *, prog=0.5, contested=True, dup_wave=False, extra_orders=None,
                  short_fn=None, mission_fn=None, map_entries=None):
        p = self.p
        w = Wrapper(p, raw=2.0)
        enemy = next(f for f in w.state['armies'] if f is not w.wave).get('owner')
        village = Obj(posx=w.wave.get('posx') + 10, posy=0, owner=enemy, siege=Obj(progress=prog, contested=contested))
        units = [w.wave, w.wave] if dup_wave else [w.wave]
        order = Obj(
            _cls='logic.ai.AIOrder', type=(MILITARY,), targetType=(T_STRUCT,),
            priority=10, phase=ACTION, units=units, target=village,
        )
        w.fac['aiController']['aiOrders']['orders'].append(order)
        for eo in (extra_orders or ()):
            w.fac['aiController']['aiOrders']['orders'].append(eo)
        for a in extras:
            a['owner'] = w.fac
            w.fac['armies'].append(a)
            w.state['armies'].append(a)
        if map_entries:
            for mname, mapping in map_entries.items():
                p.maps[p.map_ids[mname]].update(mapping)
        seen_units = []

        def fc_stub(fac, s, t, atk, u):
            seen_units.append(list(u))
            return 0.2 * len(u)  # 1 unit -> 0.2 (< SIEGE_KEEP_BAR 0.75); 4 unique units -> 0.8 (>= 0.75)

        w.p.handlers[w.fid['logic.ai.AIOrder.getTarget']] = lambda o: o.get('target')
        w.p.handlers[w.p.frames['build_retreat']['helpers']['forecast']] = fc_stub
        w.p.handlers[w.p.frames['build_retreat']['land']] = lambda fac, e: 0.0
        if short_fn is not None:
            w.p.handlers[w.p.frames['build_retreat']['short']] = short_fn
        if mission_fn is not None:
            w.p.handlers[w.p.frames['build_retreat']['mission']] = mission_fn
        bal, logs = w.run()
        self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])
        return bal, logs, seen_units

    def test_sinc_counts_nearby_free_friendly_armies_and_deduplicates_ids(self):
        base_x = 110.0  # village x (wave is at 100, village at 110)
        free_near = [Obj(posx=base_x + 15 + 5 * i, posy=0, power=100) for i in range(3)]
        bal, logs, seen = self._run_sinc(free_near, prog=0.94, contested=True)
        self.assertGreater(bal, 0.0)
        self.assertEqual([e for e in logs if e.get('e') == 'sinc'], [])
        self.assertEqual(len(seen), 2)
        self.assertEqual(len(seen[-1]), 4)
        self.assertEqual(len({id(u) for u in seen[-1]}), 4)

        # Duplicate order member + same army in fac.armies must still deduplicate to unique IDs
        dup_bal, dup_logs, dup_seen = self._run_sinc(
            [Obj(posx=base_x + 15, posy=0, power=100)], prog=0.94, contested=True, dup_wave=True,
        )
        self.assertEqual(dup_bal, 0.0)
        self.assertEqual(len([e for e in dup_logs if e.get('e') == 'sinc']), 1)
        self.assertEqual(len(dup_seen[-1]), 2)
        self.assertEqual(len({id(u) for u in dup_seen[-1]}), 2)

    def test_sinc_counts_patrol_order_army_but_ignores_committed_and_far_armies(self):
        base_x = 110.0
        far_free = [Obj(posx=base_x + FLEE_R + 120, posy=0, power=100) for _ in range(3)]
        bal_far, logs_far, seen_far = self._run_sinc(far_free, prog=0.5, contested=True)
        self.assertEqual(bal_far, 0.0)
        self.assertEqual(len([e for e in logs_far if e.get('e') == 'sinc']), 1)
        self.assertEqual(len(seen_far), 1)  # no second forecast when sadd == 0

        # Nearby armies committed to Defense, Resupply, or another mission are ignored
        c_def = Obj(posx=base_x + 10, posy=0, power=100)
        c_rsp = Obj(posx=base_x + 15, posy=0, power=100)
        c_mis = Obj(posx=base_x + 20, posy=0, power=100, on_mission=True)
        extra_orders = [
            Obj(_cls='logic.ai.AIOrder', type=(DEFENSE, Obj()), priority=5, phase=ACTION, units=[c_def]),
            Obj(_cls='logic.ai.AIOrder', type=(RESUPPLY,), priority=5, phase=ACTION, units=[c_rsp]),
        ]
        bal_c, logs_c, seen_c = self._run_sinc(
            [c_def, c_rsp, c_mis], prog=0.5, contested=True,
            extra_orders=extra_orders, mission_fn=lambda fac, a: a.get('on_mission', False),
        )
        self.assertEqual(bal_c, 0.0)
        self.assertEqual(len([e for e in logs_c if e.get('e') == 'sinc']), 1)
        self.assertEqual(len(seen_c), 1)

        # Nearby free/Patrol armies ARE accepted
        p_armies = [Obj(posx=base_x + 10 + 5 * i, posy=0, power=100) for i in range(3)]
        patrol_ord = Obj(_cls='logic.ai.AIOrder', type=(PATROL,), priority=1, phase=ACTION, units=[p_armies[0]])
        bal_p, logs_p, seen_p = self._run_sinc(p_armies, prog=0.5, contested=True, extra_orders=[patrol_ord])
        self.assertGreater(bal_p, 0.0)
        self.assertEqual([e for e in logs_p if e.get('e') == 'sinc'], [])
        self.assertEqual(len(seen_p[-1]), 4)

    def test_sinc_ignores_fleeing_worm_held_emergency_dying_and_short_armies(self):
        base_x = 110.0
        a_flee = Obj(posx=base_x + 10, posy=0, power=100)
        a_fled = Obj(posx=base_x + 12, posy=0, power=100)
        a_worm = Obj(posx=base_x + 14, posy=0, power=100)
        a_emg = Obj(posx=base_x + 16, posy=0, power=100)
        a_dying = Obj(posx=base_x + 18, posy=0, power=100, life=0.2)
        a_short = Obj(posx=base_x + 20, posy=0, power=100, short=True)
        bal, logs, seen = self._run_sinc(
            [a_flee, a_fled, a_worm, a_emg, a_dying, a_short],
            prog=0.5, contested=True,
            short_fn=lambda fac, a: a.get('short', False),
            map_entries={
                'fmt': {a_flee: NOW - 1.0}, 'fmx': {a_flee: base_x + 300.0}, 'fmy': {a_flee: 0.0},
                'fled': {a_fled: NOW - 2.0},
                'wfled': {a_worm: NOW - 2.0},
                'emu': {a_emg: NOW + 10.0},
            },
        )
        self.assertEqual(bal, 0.0)
        self.assertEqual(len([e for e in logs if e.get('e') == 'sinc']), 1)
        self.assertEqual(len(seen), 1)

    def _run_release(self, *, owner, contested, owner_pw_val=250000.0):
        p = self.p
        fid_by_name = {n: i for i, n in p.names.items()}
        release_fid = next(fid for fid, (src, _, _) in p.built.items() if src.endswith('build_release'))
        relunits_fid = next(fid for fid, (src, _, _) in p.built.items() if src.endswith('build_relunits'))
        neutral_fids = [fid for fid, (src, _, _) in p.built.items() if src.endswith('build_neutral')]
        owner_pw_fid = p.frames['build_retreat']['helpers']['owner_pw']
        fac = Obj(kind='Atreides')
        sg = Obj(progress=0.4, contested=contested, occKind='Liberate')
        village = Obj(_cls='ent.Structure', posx=0.0, posy=0.0, owner=owner, siege=sg)
        a1 = Obj(posx=5.0, posy=0.0, occupiedStructure=village)
        a2 = Obj(posx=10.0, posy=0.0, occupiedStructure=village)
        order = Obj(
            _cls='logic.ai.AIOrder', type=(MILITARY,), targetType=(T_STRUCT,),
            phase=ACTION, units=[a1, a2], target=village, siegeAction='Liberate',
        )
        mil = Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=[order])))
        rel_calls = []
        handlers = {
            fid_by_name['ent.comp.SiegeComponent.hasActiveMilitia']: lambda s: False,
            relunits_fid: lambda o, anx, kp: (rel_calls.append(kp), 0)[1],
            owner_pw_fid: lambda f, s: owner_pw_val,
        }
        for nf in neutral_fids:
            handlers[nf] = lambda *a: 0.0
        cx = p.frames['build_retreat']['cx']
        maps = {cx.global_of('$Game'): Obj(inst=Obj(state=Obj(time=100.0)))}
        wars = {frozenset((fac, owner))} if owner is not None else set()
        _res, logs = _run_compiled(p, release_fid, [mil, 5.0], handlers=handlers, maps=maps, wars=wars)
        self.assertEqual([e for e in logs if e.get('e') == 'trap'], [])
        return rel_calls

    def test_release_skips_contested_and_keeps_owner_pw_floor_on_hostile_village(self):
        enemy = Obj(kind='Fremen')
        self.assertEqual(self._run_release(owner=enemy, contested=True), [])
        self.assertEqual(self._run_release(owner=enemy, contested=False, owner_pw_val=250000.0), [250000.0])
        self.assertEqual(self._run_release(owner=None, contested=False, owner_pw_val=250000.0), [0.0])


class FocusContestBlockerTests(unittest.TestCase):
    """§4.3: `focus.py` keeps an eligible occupier while detaching surplus to clear a contest blocker."""

    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _run_focus(self, my_units, enemies, *, contested=True):
        p = self.p.setup('build_focus')
        frame = p.frame
        fid_by_name = {n: i for i, n in p.names.items()}
        fac = Obj(kind='Atreides', armies=Obj(array=list(my_units)))
        enemy_fac = Obj(kind='Fremen')
        village = Obj(
            _cls='ent.Structure', posx=0.0, posy=0.0, life=0.0, armor=0.0, owner=enemy_fac,
            siege=Obj(occupier=fac, contested=contested),
        )
        for u in my_units:
            u['owner'] = fac
            if u.get('_occupies', True):
                u['occupiedStructure'] = village
        for e in enemies:
            e['owner'] = enemy_fac
            if e.get('_contests', False):
                e['contestingStructure'] = village
        order = Obj(
            _cls='logic.ai.AIOrder', type=(MILITARY,), targetType=(T_STRUCT,),
            phase=ACTION, units=list(my_units), target=village,
        )
        p.regs.update({0: Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=[order]))), 1: 2.0})
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0, armies=list(my_units) + list(enemies))))
        p.wars = {frozenset((fac, enemy_fac))}
        p.logs = []
        p.calls = []
        da = frame['cx'].fn('ent.Entity.doAction')
        da_ret = p.code.types[p.code.types[da.type.value].definition.ret.value].definition
        ok_idx = [c.name.resolve(p.code) for c in da_ret.constructs].index('Success')
        p.handlers = {
            frame['helpers']['wormonly']: lambda a: False,
            frame['helpers']['leave']: lambda a, e, d: 0,
            fid_by_name['ent.Entity.get_armor']: lambda e: e.get('armor', 0.0),
            fid_by_name['ent.Entity.get_attackRange']: lambda e: e.get('attackRange', 10.0),
            fid_by_name['ent.Entity.canBeAttacked']: lambda e, f: e.get('attackable', True),
            fid_by_name['ent.Entity.canFightWith']: lambda a, e, ref: True,
            fid_by_name['ent.Entity.getFightingTarget']: lambda a: a.get('fightingTarget'),
            fid_by_name['ent.Entity.doAction']: lambda *a: (ok_idx,),
            fid_by_name['ent.Unit.hasSafeRegen']: lambda a: a.get('safeRegen', True),
            fid_by_name['$HCombatStats.unitCombatStats']: lambda a: a.get('stats', Obj(op=50.0)),
            fid_by_name['$HCombatStats.structureCombatStats']: lambda s: [],
            fid_by_name['$HPowerScore.offensivePotential']: lambda st, arm: st.get('op', 50.0),
        }
        stop = p.run(0, {'end'}, limit=80000)
        self.assertEqual(stop, 'end')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        return p.maps[p.map_ids['fgt']], p.maps[p.map_ids['fgm']], p.logs

    def test_retains_keeper_and_detaches_smallest_group_to_clear_low_dps_blocker(self):
        keeper = Obj(_cls='ent.Army', posx=5.0, posy=0.0, life=1000.0, safeRegen=True, stats=Obj(op=20.0))
        d1 = Obj(_cls='ent.Army', posx=8.0, posy=0.0, life=600.0, safeRegen=True, stats=Obj(op=100.0))
        d2 = Obj(_cls='ent.Army', posx=10.0, posy=0.0, life=600.0, safeRegen=True, stats=Obj(op=100.0))
        blocker = Obj(
            _cls='ent.Army', posx=12.0, posy=0.0, life=400.0, attackRange=1.0,
            stats=Obj(op=0.0), _contests=True,
        )
        fgt, fgm, logs = self._run_focus([keeper, d1, d2], [blocker], contested=True)
        # Highest-life permanent occupier stays on the occupation (not assigned, stamped fgm)
        self.assertNotIn(keeper, fgt)
        self.assertIn(keeper, fgm)
        # Smallest effective detachment (1 of 2 surplus killers: ttk 4 s <= FGRP_QUICK_T) attacks the blocker
        assigned = [u for u in (d1, d2) if fgt.get(u) is blocker]
        self.assertEqual(len(assigned), 1)
        fgrp_rows = [e for e in logs if e.get('e') == 'fgrp']
        self.assertTrue(any(r.get('act') == 'set' and r.get('why') == 'contest' for r in fgrp_rows))

    def test_sole_occupier_is_never_pulled_off_occupation(self):
        sole = Obj(_cls='ent.Army', posx=5.0, posy=0.0, life=1000.0, safeRegen=True, stats=Obj(op=100.0))
        blocker = Obj(
            _cls='ent.Army', posx=12.0, posy=0.0, life=400.0, attackRange=1.0,
            stats=Obj(op=10.0), _contests=True,
        )
        fgt, _fgm, _logs = self._run_focus([sole], [blocker], contested=True)
        self.assertNotIn(sole, fgt)

    def test_fleeing_non_contesting_runner_past_capl_r_is_ignored(self):
        keeper = Obj(_cls='ent.Army', posx=5.0, posy=0.0, life=1000.0, safeRegen=True, stats=Obj(op=50.0))
        surplus = Obj(_cls='ent.Army', posx=8.0, posy=0.0, life=600.0, safeRegen=True, stats=Obj(op=100.0))
        runner = Obj(
            _cls='ent.Army', posx=CAPL_R + 50.0, posy=0.0, life=200.0, attackRange=10.0,
            stats=Obj(op=50.0), isMoving=True, _contests=False,
        )
        fgt, _fgm, _logs = self._run_focus([keeper, surplus], [runner], contested=False)
        self.assertEqual(fgt, {})


if __name__ == '__main__':
    unittest.main()
