"""Offline contract and Probe tests for the 4 data-driven Corrino / base-kill siege fixes.

Covers:
1. `rules/doctrine.py` (`parse_armory`): `/` alternatives prefer `(else)` or the fallback branch instead of
   matching `SmallFormation` via substring on `ARMORY-OPS.md`.
2. `rules/opsbrain/loadouts.py` (`WANTS`): Corrino, Ecaz, and Vernius include `MGearSabotage`.
3. `rules/opsbrain/designate.py` (`kit_preparer`): skips `VANILLA_FACTIONS` via `vanilla_gate` after `areAtWar`.
4. `rules/focus.py` (`struct_amp_units`, `build_focus`): data-derives structure-amplifying units (`{'C_Special'}`)
   and keeps them locked on the Main Base (`mocc` + `fgm`) during base-kill attacks (`order is None`).
"""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

_ROOT = Path(__file__).resolve().parents[1]
_RULES = _ROOT / 'tools' / 'rules'
_HAS_DATA = (_ROOT / 'work' / 'data.original.cdb').is_file()
_HAS_PROBE = _HAS_DATA and (_ROOT / 'backup' / 'hlboot.dat').is_file()


def _parse(relpath):
    src = (_RULES / relpath).read_text(encoding='utf-8')
    return src, ast.parse(src)


def _find_func(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f'function {name} not found')


def _call_lines(node, match_fn):
    return sorted(n.lineno for n in ast.walk(node) if isinstance(n, ast.Call) and match_fn(n))


class CorrinoSiegeContractTests(unittest.TestCase):
    """Pure-Python AST/contract checks (run anywhere without CDB or hlboot)."""

    def test_kit_preparer_skips_vanilla_factions_after_are_at_war(self):
        _src, tree = _parse('opsbrain/designate.py')
        kp = _find_func(tree, 'kit_preparer')
        war_lines = _call_lines(
            kp,
            lambda c: any(isinstance(a, ast.Constant) and a.value == 'logic.state.State.areAtWar' for a in c.args),
        )
        vg_lines = _call_lines(
            kp,
            lambda c: isinstance(c.func, ast.Name) and c.func.id == 'vanilla_gate',
        )
        self.assertGreaterEqual(len(war_lines), 2, 'kit_preparer must check areAtWar for fac and each candidate f')
        self.assertEqual(len(vg_lines), 1)
        self.assertGreater(vg_lines[0], war_lines[-1])

    def test_focus_locks_struct_amp_units_in_campaign_group(self):
        src, tree = _parse('focus.py')
        bf = _find_func(tree, 'build_focus')
        sa_lines = _call_lines(
            bf,
            lambda c: isinstance(c.func, ast.Name) and c.func.id == 'struct_amp_units',
        )
        self.assertGreaterEqual(len(sa_lines), 1)
        self.assertIn("Unit_FightTarget_OnDamage_ApplyTTrait", src)
        self.assertIn("Entity_DamageReceived_ARatio", src)

    def test_siege_window_capped_at_90s(self):
        from rules.siegeforecast import siege_window

        for kind in ('Annex', 'Liberate', 'Pillage'):
            with self.subTest(kind=kind):
                self.assertGreater(siege_window(kind), 0)
                self.assertLessEqual(siege_window(kind), 90)
        self.assertLessEqual(siege_window('Liberate', atreides=True), 90)


@unittest.skipUnless(_HAS_DATA, 'requires work/data.original.cdb')
class CorrinoSiegeDataTests(unittest.TestCase):
    """Data-derived checks against work/data.original.cdb."""

    def test_parse_armory_corrino_field_and_siege(self):
        from rules.doctrine import parse_armory

        arm = parse_armory()
        corrino = arm['Corrino']
        self.assertEqual(corrino['C_Trooper']['Field'], ['LiveReformation', 'SupportingTactics'])
        self.assertEqual(corrino['C_Soldier']['Field'], ['LiveReformation', 'SupportingTactics'])
        self.assertNotIn('SmallFormation', corrino['C_Trooper']['Field'])
        self.assertNotIn('SmallFormation', corrino['C_Soldier']['Field'])
        self.assertEqual(corrino['C_Special']['Siege'], ['ExoticCompounds', 'TerrifyingMask'])

    def test_wants_include_gear_sabotage_for_corrino_ecaz_vernius(self):
        from rules.opsbrain.loadouts import WANTS

        for fac in ('Corrino', 'Ecaz', 'Vernius'):
            with self.subTest(faction=fac):
                self.assertIn(('MGearSabotage', None), WANTS[fac])

    def test_wants_corrino_includes_orbital_strike_and_interdiction_zone(self):
        from rules.opsbrain.casting import OPS_ABILITY
        from rules.opsbrain.loadouts import WANTS

        for op in ('MOrbitalStrike', 'MInterdictionZone'):
            with self.subTest(op=op):
                self.assertIn((op, None), WANTS['Corrino'])
                self.assertIn(op, OPS_ABILITY)

    def test_struct_amp_units_resolves_to_incinerator(self):
        from rules.focus import struct_amp_units

        self.assertEqual(struct_amp_units(), {'C_Special'})


@unittest.skipUnless(_HAS_PROBE, 'requires work/data.original.cdb and backup/hlboot.dat')
class CorrinoFocusProbeTests(unittest.TestCase):
    """Emitted-bytecode contract tests via Probe.shared()."""

    @classmethod
    def setUpClass(cls):
        from campaign_probe import Probe
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _run_campaign_focus(self, my_units, enemies):
        from campaign_probe import Obj
        from rules import bkstate as bks

        p = self.p.setup('build_focus')
        frame = p.frame
        fid = {n: i for i, n in p.names.items()}
        fac = Obj(kind='Corrino', armies=Obj(array=list(my_units)))
        foe = Obj(kind='Atreides')
        cbase = Obj(_cls='ent.Structure', posx=0.0, posy=0.0, life=10000.0, armor=0.0, owner=foe, mainBase=True)
        foe['base'] = cbase
        foe['mainBase'] = cbase
        foe['mainBases'] = [cbase]
        for u in my_units:
            u['owner'] = fac
        for e in enemies:
            e['owner'] = foe

        now, go_t, strike_t = 100.0, 90.0, 95.0
        p.regs.update({0: Obj(controller=Obj(owner=fac, aiOrders=Obj(orders=[]))), 1: 2.0})
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[frame['cx'].global_of('$Game')] = Obj(inst=Obj(state=Obj(time=now, armies=list(my_units) + list(enemies))))
        p.wars = {frozenset((fac, foe))}
        p.maps[p.map_ids['bkv']][fac] = 2
        p.maps[p.map_ids[bks.V_TGT]][fac] = foe
        p.maps[p.map_ids[bks.CAMP_BASE]][fac] = cbase
        p.maps[p.map_ids[bks.PHASE]][cbase] = 2
        p.maps[p.map_ids[bks.GO]][cbase] = go_t
        p.maps[p.map_ids[bks.STRIKE]][cbase] = strike_t
        for u in my_units:
            p.maps[p.map_ids[bks.CLAIMED]][u] = now - 1.0
            p.maps[p.map_ids[bks.MARCH_GO]][u] = go_t
            p.maps[p.map_ids[bks.MARCH_BASE]][u] = cbase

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
        return p.maps[p.map_ids['fgt']], p.maps[p.map_ids['fgm']]

    def test_incinerator_stays_locked_on_main_base_while_non_amplifier_detaches(self):
        from campaign_probe import Obj

        incin = Obj(_cls='ent.Army', kind='C_Special', posx=30.0, posy=0.0, life=1000.0, stats=Obj(op=100.0))
        trooper = Obj(_cls='ent.Army', kind='C_Trooper', posx=35.0, posy=0.0, life=1000.0, stats=Obj(op=100.0))
        defender = Obj(_cls='ent.Army', kind='A_Trooper', posx=25.0, posy=0.0, life=400.0, attackRange=20.0, stats=Obj(op=80.0))

        fgt, fgm = self._run_campaign_focus([incin, trooper], [defender])
        self.assertNotIn(incin, fgt)
        self.assertIn(incin, fgm)
        self.assertIs(fgt.get(trooper), defender)

    def test_sole_incinerator_stays_held_on_main_base(self):
        from campaign_probe import Obj

        incin = Obj(_cls='ent.Army', kind='C_Special', posx=30.0, posy=0.0, life=1000.0, stats=Obj(op=100.0))
        defender = Obj(_cls='ent.Army', kind='A_Trooper', posx=25.0, posy=0.0, life=400.0, attackRange=20.0, stats=Obj(op=80.0))

        fgt, fgm = self._run_campaign_focus([incin], [defender])
        self.assertNotIn(incin, fgt)
        self.assertIn(incin, fgm)


@unittest.skipUnless(_HAS_PROBE, 'requires work/data.original.cdb and backup/hlboot.dat')
class AgentAssassinationSurvivalProbeTests(unittest.TestCase):
    """Emitted-bytecode contract tests for `build_agent_kick` and `build_agent_steer` survival fixes."""

    @classmethod
    def setUpClass(cls):
        from campaign_probe import Probe
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _run_kick(self, *, counts, detected=False, level=2, slots=2, kind='Corrino',
                  lead=None, extra_factions=(), asn_target=None):
        from campaign_probe import Obj
        from rules import bkstate as bks

        p = self.p.setup('build_agent_kick')
        cx = p.frame['cx']
        lead = lead if lead is not None else Obj(kind='Atreides')
        us = Obj(
            kind=kind,
            spyManager=Obj(),
            stateData=Obj(assassinationDetected=Obj(array=[lead] if detected else [])),
        )
        state = Obj(time=1200.0, factions=Obj(array=[us, lead, *extra_factions]))
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        p.wars = {frozenset((us, lead))}
        p.maps[p.map_ids[bks.PLAN_LEVEL]][us] = level
        p.maps[p.map_ids[bks.V_TGT]][us] = lead
        if asn_target is not None:
            p.maps[p.map_ids[bks.ASN_TARGET]][us] = asn_target
        p.logs = []
        p.calls = []

        counts = dict(counts)
        agents = {}

        def slot_key(cat, faction):
            return (cat, faction) if cat == 'IFaction' else cat

        def donor(spying, cat, faction):
            k = slot_key(cat, faction)
            if counts.get(k, 0) <= 0:
                return None
            agents[k] = agents.get(k) or Obj(cat=k)
            return agents[k]

        def assign(agent, goal, *flags):
            counts[agent['cat']] -= 1
            counts[goal] = counts.get(goal, 0) + 1
            agent['cat'] = goal

        by_name = {
            'ent.Faction.get_spyManager': lambda f: f.get('spyManager'),
            '$HSpying.getAssignmentFromInfiltration': slot_key,
            'logic.faction.SpyManager.getNbSlots': lambda s, a: slots,
            'logic.faction.SpyManager.getNbAgentsAssignedOnSlot': lambda s, a: counts.get(a, 0),
            'logic.ai.Spying.getRandomAgentInAssignment': donor,
            'logic.faction.Agent.assign': assign,
        }
        p.handlers = {cx.fn(name).findex.value: fn for name, fn in by_name.items()}
        p.regs.update({0: Obj(f=us)})
        stop = p.run(0, {'end'})
        self.assertEqual(stop, 'end')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        return p, counts

    def _run_steer(self, *, offered, counts, levels=None, detected=False, level=2, asn_target=False, kind='Corrino'):
        from campaign_probe import Obj
        from rules import bkstate as bks

        p = self.p.setup('build_agent_steer')
        cx = p.frame['cx']
        lead = Obj(kind='Atreides')
        us = Obj(
            kind=kind,
            spyManager=Obj(),
            stateData=Obj(assassinationDetected=Obj(array=[lead] if detected else [])),
        )
        state = Obj(time=1200.0, factions=Obj(array=[us, lead]))
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=state))
        p.wars = {frozenset((us, lead))}
        p.maps[p.map_ids[bks.PLAN_LEVEL]][us] = level
        p.maps[p.map_ids[bks.V_TGT]][us] = lead
        if asn_target:
            p.maps[p.map_ids[bks.ASN_TARGET]][us] = lead
        p.logs = []
        p.calls = []

        scores = {cat: 1.0 for cat in offered}
        counts = dict(counts)
        levels = dict(levels or {})
        by_name = {
            'logic.ai.$HScoring.agentAssignments': lambda ids, f: scores,
            'haxe.ds.StringMap.exists': lambda m, k: k in m,
            'ent.Faction.get_spyManager': lambda f: f.get('spyManager'),
            '$HSpying.getAssignmentFromInfiltration': lambda c, f: c,
            'logic.faction.SpyManager.getNbAgentsAssignedOnSlot': lambda s, a: counts.get(a, 0),
            'logic.faction.SpyManager.getCurrentLevel': lambda s, a, r: levels.get(a, 0),
            'logic.faction.SpyManager.getCurrentAgentsNb': lambda s: sum(counts.values()),
        }
        p.handlers = {cx.fn(name).findex.value: fn for name, fn in by_name.items()}
        p.regs.update({0: list(offered), 1: us})
        stop = p.run(0, {'end'})
        self.assertEqual(stop, 'end')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        return p, scores

    def test_agent_kick_never_evicts_counter_intel_when_assassination_detected(self):
        # lchk: only ICounterIntel has spare agents -> must not be evicted
        p1, c1 = self._run_kick(
            counts={'ICounterIntel': 2, 'IField': 2, 'IChoam': 2, 'ISpaceGuild': 2, 'ILandsraad': 0},
            detected=True,
        )
        self.assertEqual(c1['ICounterIntel'], 2)
        self.assertEqual(c1['ILandsraad'], 0)
        self.assertEqual([e for e in p1.logs if e.get('e') == 'agmove'], [])

        # lchk: when IField has excess above its floor, evict IField and keep ICounterIntel untouched
        p2, c2 = self._run_kick(
            counts={'ICounterIntel': 2, 'IField': 3, 'IChoam': 2, 'ISpaceGuild': 2, 'ILandsraad': 0},
            detected=True,
        )
        self.assertEqual(c2['ICounterIntel'], 2)
        self.assertEqual(c2['IField'], 2)
        self.assertEqual(c2['ILandsraad'], 1)
        moves2 = [e for e in p2.logs if e.get('e') == 'agmove']
        self.assertEqual(len(moves2), 1)
        self.assertEqual(moves2[0]['src'], 'IField')

        # gchk: Landsraad already satisfied, ISpaceGuild=0 -> must not evict ICounterIntel, may evict IChoam
        p3, c3 = self._run_kick(
            counts={'ICounterIntel': 2, 'IField': 2, 'IChoam': 2, 'ILandsraad': 2, 'ISpaceGuild': 0},
            detected=True,
        )
        self.assertEqual(c3['ICounterIntel'], 2)
        self.assertEqual(c3['IChoam'], 1)
        self.assertEqual(c3['ISpaceGuild'], 1)
        moves3 = [e for e in p3.logs if e.get('e') == 'agmove']
        self.assertEqual(len(moves3), 1)
        self.assertEqual(moves3[0]['src'], 'IChoam')

    def test_agent_kick_evicts_counter_intel_when_no_assassination_detected(self):
        # lchk: empty assassinationDetected -> ICounterIntel remains an eligible donor
        p1, c1 = self._run_kick(
            counts={'ICounterIntel': 2, 'IField': 2, 'IChoam': 2, 'ISpaceGuild': 2, 'ILandsraad': 0},
            detected=False,
        )
        self.assertEqual(c1['ICounterIntel'], 1)
        self.assertEqual(c1['ILandsraad'], 1)
        moves1 = [e for e in p1.logs if e.get('e') == 'agmove']
        self.assertEqual(len(moves1), 1)
        self.assertEqual(moves1[0]['src'], 'ICounterIntel')

        # gchk: empty assassinationDetected -> ICounterIntel remains an eligible guild donor
        p2, c2 = self._run_kick(
            counts={'ICounterIntel': 2, 'IField': 2, 'IChoam': 1, 'ILandsraad': 2, 'ISpaceGuild': 0},
            detected=False,
        )
        self.assertEqual(c2['ICounterIntel'], 1)
        self.assertEqual(c2['ISpaceGuild'], 1)
        moves2 = [e for e in p2.logs if e.get('e') == 'agmove']
        self.assertEqual(len(moves2), 1)
        self.assertEqual(moves2[0]['src'], 'ICounterIntel')

    def test_agent_steer_boosts_landsraad_despite_lagging_level_on_reroll(self):
        offered = ('ILandsraad', 'ISpaceGuild', 'IField', 'ICounterIntel')
        # During rerollAgentAssignments, assigned count drops to 0 while getCurrentLevel still lags at 2
        p1, s1 = self._run_steer(
            offered=offered,
            counts={'ILandsraad': 0, 'ISpaceGuild': 0, 'IField': 0, 'ICounterIntel': 0},
            levels={'ILandsraad': 2},
            detected=False,
        )
        self.assertGreater(s1['ILandsraad'], max(v for k, v in s1.items() if k != 'ILandsraad'))
        self.assertTrue(any(e.get('e') == 'bkland' for e in p1.logs))
        self.assertFalse(any(e.get('e') == 'bklandx' and e.get('why') == 'have' for e in p1.logs))

        # Once AG_LAND_N agents are assigned, ILandsraad is no longer boosted as kit priority
        p2, s2 = self._run_steer(
            offered=offered,
            counts={'ILandsraad': 2, 'ISpaceGuild': 0, 'IField': 2, 'ICounterIntel': 0},
            levels={'ILandsraad': 2},
            detected=False,
        )
        self.assertLess(s2['ILandsraad'], s2['ISpaceGuild'])
        self.assertTrue(any(e.get('e') == 'bklandx' and e.get('why') == 'have' for e in p2.logs))

    def test_agent_steer_boosts_faction_asn_despite_lagging_level_on_reroll(self):
        offered = ('IFaction', 'ISpaceGuild', 'IField', 'ICounterIntel')
        _, s1 = self._run_steer(
            offered=offered,
            counts={'IFaction': 0, 'ISpaceGuild': 1, 'IField': 2, 'ICounterIntel': 0},
            levels={'IFaction': 3},
            detected=False,
            level=0,
            asn_target=True,
        )
        self.assertGreater(s1['IFaction'], max(v for k, v in s1.items() if k != 'IFaction'))

        _, s2 = self._run_steer(
            offered=offered,
            counts={'IFaction': 3, 'ISpaceGuild': 1, 'IField': 2, 'ICounterIntel': 0},
            levels={'IFaction': 3},
            detected=False,
            level=0,
            asn_target=True,
        )
        self.assertLess(s2['IFaction'], s2['ISpaceGuild'])

    def test_agent_steer_boosts_counter_intel_highest_during_assassination(self):
        # Even for a kit preparer needing ILandsraad, active assassination puts ICounterIntel first
        p1, s1 = self._run_steer(
            offered=('ILandsraad', 'ISpaceGuild', 'IField', 'ICounterIntel'),
            counts={'ILandsraad': 0, 'ISpaceGuild': 0, 'IField': 0, 'ICounterIntel': 0},
            detected=True,
        )
        self.assertGreater(s1['ICounterIntel'], max(v for k, v in s1.items() if k != 'ICounterIntel'))
        opags = [e for e in p1.logs if e.get('e') == 'opag']
        self.assertEqual(len(opags), 1)
        self.assertEqual(opags[0]['top'], 'ICounterIntel+def')

        # Once ICounterIntel slots are full (no longer offered in res), ILandsraad+bk resumes top priority
        _, s2 = self._run_steer(
            offered=('ILandsraad', 'ISpaceGuild', 'IField'),
            counts={'ILandsraad': 0, 'ISpaceGuild': 0, 'IField': 0, 'ICounterIntel': 3},
            detected=True,
        )
        self.assertGreater(s2['ILandsraad'], max(v for k, v in s2.items() if k != 'ILandsraad'))

    def test_agent_steer_ranks_guild_above_opening_field_for_base_kill_member(self):
        # Level >= 2 base-kill member with IField < AG_AUTH_N and ISpaceGuild == 0 must rank ISpaceGuild+bk above
        # IField+open and must not overwrite opag `top` with IField+open
        p, scores = self._run_steer(
            offered=('ILandsraad', 'ISpaceGuild', 'IField', 'IChoam', 'ICounterIntel'),
            counts={'ILandsraad': 2, 'ISpaceGuild': 0, 'IField': 0, 'IChoam': 0, 'ICounterIntel': 0},
            detected=False,
            level=2,
        )
        self.assertGreater(scores['ISpaceGuild'], scores['IField'])
        opags = [e for e in p.logs if e.get('e') == 'opag']
        self.assertEqual(len(opags), 1)
        self.assertEqual(opags[0]['top'], 'ISpaceGuild+bk')

    def test_agent_kick_pulls_non_asn_faction_agent_and_protects_asn_target(self):
        from campaign_probe import Obj

        lead = Obj(kind='Atreides')
        other = Obj(kind='Harkonnen')

        # gchk: non-ASN_TARGET IFaction slot donates to ISpaceGuild before draining IField/IChoam,
        # while ASN_TARGET (`lead`) keeps its infiltration agents untouched
        p1, c1 = self._run_kick(
            counts={('IFaction', lead): 3, ('IFaction', other): 1,
                    'IField': 2, 'IChoam': 2, 'ILandsraad': 2, 'ISpaceGuild': 0},
            lead=lead,
            extra_factions=(other,),
            asn_target=lead,
        )
        self.assertEqual(c1[('IFaction', lead)], 3)
        self.assertEqual(c1[('IFaction', other)], 0)
        self.assertEqual(c1['ISpaceGuild'], 1)
        self.assertEqual(c1['IField'], 2)
        self.assertEqual(c1['IChoam'], 2)
        moves1 = [e for e in p1.logs if e.get('e') == 'agmove']
        self.assertEqual(len(moves1), 1)
        self.assertEqual(moves1[0]['src'], 'IFaction')

        # gchk: when ONLY ASN_TARGET has IFaction agents and IField/IChoam are at floor 1, nothing is stolen
        p2, c2 = self._run_kick(
            counts={('IFaction', lead): 3, 'IField': 1, 'IChoam': 1, 'ILandsraad': 2, 'ISpaceGuild': 0},
            lead=lead,
            extra_factions=(other,),
            asn_target=lead,
        )
        self.assertEqual(c2[('IFaction', lead)], 3)
        self.assertEqual(c2['ISpaceGuild'], 0)
        self.assertEqual([e for e in p2.logs if e.get('e') == 'agmove'], [])

        # gchk: when IField=2 and IChoam=1 (no CI or non-ASN IFaction), lowers IField to floor 1 for ISpaceGuild 1
        p3, c3 = self._run_kick(
            counts={'IField': 2, 'IChoam': 1, 'ILandsraad': 2, 'ISpaceGuild': 0},
            lead=lead,
            extra_factions=(other,),
            asn_target=lead,
        )
        self.assertEqual(c3['IField'], 1)
        self.assertEqual(c3['ISpaceGuild'], 1)
        moves3 = [e for e in p3.logs if e.get('e') == 'agmove']
        self.assertEqual(len(moves3), 1)
        self.assertEqual(moves3[0]['src'], 'IField')

        # lchk: ILandsraad also pulls from non-ASN_TARGET IFaction while protecting ASN_TARGET
        p4, c4 = self._run_kick(
            counts={('IFaction', lead): 3, ('IFaction', other): 1, 'IField': 2, 'ILandsraad': 0},
            lead=lead,
            extra_factions=(other,),
            asn_target=lead,
        )
        self.assertEqual(c4[('IFaction', lead)], 3)
        self.assertEqual(c4[('IFaction', other)], 0)
        self.assertEqual(c4['ILandsraad'], 1)
        moves4 = [e for e in p4.logs if e.get('e') == 'agmove']
        self.assertEqual(len(moves4), 1)
        self.assertEqual(moves4[0]['src'], 'IFaction')


@unittest.skipUnless(_HAS_PROBE, 'requires work/data.original.cdb and backup/hlboot.dat')
class UnitPickRenormalizationProbeTests(unittest.TestCase):
    """Emitted-bytecode contract tests for `build_unit_pick` weight renormalization and Manpower/Solari wait-hold."""

    @classmethod
    def setUpClass(cls):
        from campaign_probe import Probe
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _run_unit_pick(self, *, kind, style_idx, col, offered, recruitable, army_kinds,
                       missing=None, res_prod=None):
        from campaign_probe import Obj
        from rules.thresholds import DEN_RES_MP, RES_SOLARI

        p = self.p.setup('build_agent_steer')
        cx = p.frame['cx']
        dpick_fid, (_, dpick_labels, _) = next(
            (fid, info) for fid, info in p.built.items() if info[0].endswith('build_unit_pick')
        )
        dmode_fid = next(fid for fid, info in p.built.items() if info[0].endswith('build_dmode'))
        fn = next(f for f in p.code.functions if f.findex.value == dpick_fid)
        p.fb = SimpleNamespace(ops=fn.ops, regs=[r.value for r in fn.regs], labels=dpick_labels)
        p.traps = []
        p.logs = []
        p.calls = []
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=1200.0)))

        cr = cx.fn('ent.Structure.checkRecruit')
        er_def = p.code.types[p.code.types[cr.type.value].definition.ret.value].definition
        er_names = [c.name.resolve(p.code) for c in er_def.constructs]
        ok_idx = er_names.index('Success')
        mr_idx = er_names.index('MissingResources')

        mb = Obj(recruitments=Obj(array=[]))
        fac = Obj(kind=kind, base=mb, units=Obj(array=[Obj(kind=k) for k in army_kinds]))
        p.maps[p.map_ids['dsty']][fac] = style_idx
        arr = list(offered)
        res_map = {}
        missing_map = missing or {}
        prod_map = {DEN_RES_MP: 20.0, RES_SOLARI: 100.0} if res_prod is None else res_prod

        def buyable(items, f, extra):
            res_map.clear()
            for k in items:
                res_map[k] = 10.0
            return res_map

        def splice(items, idx, n):
            out = items[idx:idx + n]
            del items[idx:idx + n]
            return out

        def check_recruit(s, k, *rest):
            if k in recruitable:
                return (ok_idx,)
            if k in missing_map:
                return (mr_idx, [Obj(**m) if isinstance(m, dict) else m for m in missing_map[k]])
            return (0,)

        by_name = {
            'ent.Structure.checkRecruit': check_recruit,
            'ent.Faction.getResourceProduction': lambda f, rid, *rest: prod_map.get(rid, 0.0),
            'hl.types.ArrayObj.splice': splice,
            'logic.ai.$HScoring.buyableUnits': buyable,
        }
        p.handlers = {cx.fn(name).findex.value: fn_ for name, fn_ in by_name.items()}
        p.handlers[dmode_fid] = lambda f: col
        p.regs = {0: arr, 1: fac, 2: None}
        stop = p.run(0, {'end'}, limit=80000)
        self.assertEqual(stop, 'end')
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        return p, res_map

    def test_unit_pick_renormalizes_when_only_half_weight_kinds_recruitable(self):
        from rules.doctrine import parse_doctrine

        styles = parse_doctrine()['Corrino']
        style_idx, (_, _, tab) = next((i, s) for i, s in enumerate(styles) if s[0] == 'Bombardment')
        siege_pos = {k: cells[2] for k, cells in tab.items() if cells[2] > 0}
        # Only the 3 infantry kinds (weights < 50% of Siege) are recruitable; heavy/air kinds fail checkRecruit
        infantry = ('C_Trooper', 'C_Soldier', 'C_Special')
        for k in infantry:
            self.assertIn(k, siege_pos)
        self.assertLess(sum(siege_pos[k] for k in infantry), 50)

        # Army consists 100% of the 3 infantry kinds in their exact relative ratio (15/5/15 -> 43/14/43):
        # without renormalization all 3 fail w - sh >= -OVER and res becomes empty (recruitment freeze)
        army = ['C_Trooper'] * 4 + ['C_Soldier'] * 1 + ['C_Special'] * 5
        p, res = self._run_unit_pick(
            kind='Corrino',
            style_idx=style_idx,
            col=2,
            offered=list(siege_pos.keys()),
            recruitable=set(infantry),
            army_kinds=army,
        )
        self.assertTrue(res, 'renormalization must keep recruitable kinds in res instead of freezing recruitment')
        for k in infantry:
            self.assertIn(k, res)
            self.assertGreater(res[k], 0.0)
        for k in siege_pos:
            if k not in infantry:
                self.assertNotIn(k, res)
        dpicks = [e for e in p.logs if e.get('e') == 'dpick']
        self.assertEqual(len(dpicks), 1)
        self.assertIsNotNone(dpicks[0]['top'])
        self.assertGreaterEqual(dpicks[0]['sc'], 1)

    def test_unit_pick_holds_manpower_for_incinerator_instead_of_spamming_conscripts(self):
        from rules.doctrine import parse_doctrine
        from rules.thresholds import DEN_RES_MP, RES_SOLARI

        styles = parse_doctrine()['Corrino']
        style_idx, (_, _, tab) = next((i, s) for i, s in enumerate(styles) if s[0] == 'Legion')
        siege_pos = {k: cells[2] for k, cells in tab.items() if cells[2] > 0}
        for k in ('C_Trooper', 'C_Soldier', 'C_Special'):
            self.assertIn(k, siege_pos)

        # 7 Conscript Swordsmen + 5 Conscript Riflemen (0 Incinerators): both Conscripts are > OVER above their
        # Legion Siege share (20/50 = 40% vs 58%, 10/50 = 20% vs 42%) while C_Special is unlocked and only short on MP.
        # C_Special's weight must stay in wsum and block fb_k fallback so res is emptied to save for C_Special.
        army = ['C_Trooper'] * 7 + ['C_Soldier'] * 5
        p, res = self._run_unit_pick(
            kind='Corrino',
            style_idx=style_idx,
            col=2,
            offered=list(siege_pos.keys()),
            recruitable={'C_Trooper', 'C_Soldier'},
            missing={'C_Special': [{'res': 'Manpower', 'qty': 20.0}]},
            res_prod={DEN_RES_MP: 15.0, RES_SOLARI: 100.0},
            army_kinds=army,
        )
        self.assertEqual(res, {}, 'res must stay empty so Corrino saves Manpower for C_Special instead of buying Conscripts')
        dpicks = [e for e in p.logs if e.get('e') == 'dpick']
        self.assertEqual(len(dpicks), 1)
        self.assertIsNone(dpicks[0]['top'])

    def test_unit_pick_does_not_wait_on_non_waitable_resource_or_non_positive_production(self):
        from rules.doctrine import parse_doctrine
        from rules.thresholds import DEN_RES_MP, RES_SOLARI

        styles = parse_doctrine()['Corrino']
        style_idx, (_, _, tab) = next((i, s) for i, s in enumerate(styles) if s[0] == 'Legion')
        siege_pos = {k: cells[2] for k, cells in tab.items() if cells[2] > 0}
        army = ['C_Trooper'] * 6 + ['C_Soldier'] * 6

        cases = (
            (
                'command_point_shortfall',
                {'C_Special': [{'res': 'CommandPoint', 'qty': 2.0}]},
                {DEN_RES_MP: 15.0, RES_SOLARI: 100.0},
            ),
            (
                'non_positive_manpower_production',
                {'C_Special': [{'res': 'Manpower', 'qty': 20.0}]},
                {DEN_RES_MP: 0.0, RES_SOLARI: 100.0},
            ),
            (
                'mixed_manpower_and_fuelcell_shortfall',
                {'C_Special': [{'res': 'Manpower', 'qty': 20.0}, {'res': 'FuelCell', 'qty': 1.0}]},
                {DEN_RES_MP: 15.0, RES_SOLARI: 100.0},
            ),
        )
        for label, missing, res_prod in cases:
            with self.subTest(case=label):
                p, res = self._run_unit_pick(
                    kind='Corrino',
                    style_idx=style_idx,
                    col=2,
                    offered=list(siege_pos.keys()),
                    recruitable={'C_Trooper', 'C_Soldier'},
                    missing=missing,
                    res_prod=res_prod,
                    army_kinds=army,
                )
                self.assertTrue(res, f'{label}: C_Special must not be waited on; Conscripts must recruit via renormalization')
                self.assertIn('C_Trooper', res)
                self.assertNotIn('C_Special', res)
                dpicks = [e for e in p.logs if e.get('e') == 'dpick']
                self.assertEqual(len(dpicks), 1)
                self.assertIsNotNone(dpicks[0]['top'])


@unittest.skipUnless(_HAS_PROBE, 'requires work/data.original.cdb and backup/hlboot.dat')
class SoloBkcampWave3ProbeTests(unittest.TestCase):
    """Emitted-bytecode contract tests for solo-capable bkcamp (preserving coalition bars) and flat Da floor."""

    @classmethod
    def setUpClass(cls):
        from campaign_probe import Probe
        cls.p = Probe.shared()

    @classmethod
    def tearDownClass(cls):
        cls.p = None

    def _run_phase_from_bars(self, *, ph, dd, dg, po, pp, pm, pmo, mm_, mc, kit=False, el=10.0, life=1.0):
        from campaign_probe import Obj

        p = self.p.setup('_emit_phase')
        cx = p.frame['cx']
        fac = Obj(kind='Corrino')
        ld = Obj(kind='Atreides')
        be = Obj(life=life)
        p.maps = {i: {} for i in p.map_ids.values()}
        p.maps[cx.global_of('$Game')] = Obj(inst=Obj(state=Obj(time=100.0)))
        p.logs = []
        p.calls = []
        p.handlers = {cx.fn('ent.Faction.getResource').findex.value: lambda f, r: 0.0}
        p.setup(
            '_emit_phase',
            fac=fac, ld=ld, be=be, ph=ph, nph=ph, dd=dd, dg=dg, po=po, pp=pp, pm=pm, pmo=pmo,
            mm_=mm_, mc=mc, mn=0.0, gone=False, el=el, since=100.0 - el, t=100.0, zero=0.0,
            kit=kit, ksab=False, keta=1e9, gmc=0, relo=False, relq=0.0,
        )
        stop = p.run('bar_init', {'p_cond', 'p_none', 'p_set'})
        self.assertEqual([e for e in p.logs if e.get('e') == 'trap'], [])
        return stop, p

    def test_emit_da_uses_flat_150k_garrison_floor_instead_of_gun_share(self):
        # D=800k, Dg=600k -> D - Dg = 200k (NOT 0.4 * 800k = 320k)
        p1 = self.p.setup('_emit_go', dd=800_000.0, dg=600_000.0)
        self.assertEqual(p1.run('dp_e', {'ks_da'}), 'ks_da')
        self.assertAlmostEqual(p1.regs[p1.frame['kda']], 200_000.0)

        # D=700k, Dg=600k -> D - Dg = 100k < 150k -> floored at flat 150k (NOT 0.4 * 700k = 280k)
        p2 = self.p.setup('_emit_go', dd=700_000.0, dg=600_000.0)
        self.assertEqual(p2.run('dp_e', {'ks_da'}), 'ks_da')
        self.assertAlmostEqual(p2.regs[p2.frame['kda']], 150_000.0)

    def test_solo_phase_0_1_2_clears_at_1_05_da_while_coalition_keeps_coalition_bars(self):
        from rules.bkcamp.phase import (
            BC_EVEN_SOLO, BC_KILL, BC_KILL_SOLO, BC_MUSTER_MAX, BC_POT, BC_POT_SOLO,
            BC_SOLO_MIN_KILL, BC_SOLO_MIN_P,
        )

        # (a) Weak solo stack (Pm = 300k at 100% HP, Da = 200k, non-urgent) is BLOCKED by solo mass floor
        weak = 300_000.0
        stop_w, pw = self._run_phase_from_bars(
            ph=0, dd=800_000.0, dg=600_000.0,
            po=weak, pp=weak, pm=weak, pmo=weak, mm_=weak, mc=weak, life=1.0,
        )
        self.assertEqual(stop_w, 'p_none')
        self.assertTrue(pw.regs[pw.frame['solo']])
        self.assertTrue(pw.regs[pw.frame['solo_flr']])
        self.assertAlmostEqual(pw.regs[pw.frame['pot_bar']], BC_SOLO_MIN_P)
        self.assertAlmostEqual(pw.regs[pw.frame['kill_bar']], BC_SOLO_MIN_KILL)

        # (b) Full solo stack strictly between BC_POT_SOLO and BC_POT * Da:
        # clears solo Phase 0 -> 1 -> 2, while coalition (BC_POT / BC_KILL) stays blocked
        da_b = 520_000.0
        force = max(da_b * (0.5 * (BC_POT_SOLO + BC_POT)), BC_SOLO_MIN_P + 20_000.0)
        stop0, p0 = self._run_phase_from_bars(
            ph=0, dd=600_000.0 + da_b, dg=600_000.0,
            po=force, pp=force, pm=force, pmo=force, mm_=force, mc=force, life=1.0,
        )
        self.assertEqual(stop0, 'p_cond')
        self.assertEqual(p0.regs[p0.frame['nph']], 1)
        self.assertTrue(p0.regs[p0.frame['solo']])

        stop1, p1 = self._run_phase_from_bars(
            ph=1, dd=600_000.0 + da_b, dg=600_000.0,
            po=force, pp=force, pm=force, pmo=force, mm_=force, mc=force, kit=False, life=1.0,
        )
        self.assertEqual(stop1, 'p_cond')
        self.assertEqual(p1.regs[p1.frame['nph']], 2)

        # Coalition (pp > po * 1.05) at same force vs Da = 520k: keeps exact coalition bars and stays blocked
        stop_c, pc = self._run_phase_from_bars(
            ph=0, dd=600_000.0 + da_b, dg=600_000.0,
            po=0.5 * force, pp=force, pm=force, pmo=0.5 * force, mm_=force, mc=force, life=1.0,
        )
        self.assertEqual(stop_c, 'p_none')
        self.assertFalse(pc.regs[pc.frame['solo']])
        self.assertAlmostEqual(pc.regs[pc.frame['kpot']], BC_POT)
        self.assertAlmostEqual(pc.regs[pc.frame['kkill']], BC_KILL)

        # Solo BC_MUSTER_MAX fallback (p1b): strictly between BC_EVEN_SOLO and BC_KILL_SOLO * Da
        da_hi = 650_000.0
        low = max(da_hi * (0.5 * (BC_EVEN_SOLO + BC_KILL_SOLO)), BC_SOLO_MIN_KILL + 20_000.0)
        stop1b, p1b = self._run_phase_from_bars(
            ph=1, dd=600_000.0 + da_hi, dg=600_000.0,
            po=low, pp=low, pm=low, pmo=low, mm_=low, mc=low,
            kit=False, el=float(BC_MUSTER_MAX + 5), life=1.0,
        )
        self.assertEqual(stop1b, 'p_set')
        self.assertEqual(p1b.regs[p1b.frame['nph']], 2)

        # (c) Wounded base (hp = 0.25 -> sqrt(hp) = 0.5 -> solo floor drops by half): Pm = 300k clears solo 0 -> 1 -> 2
        stop_w0, pw0 = self._run_phase_from_bars(
            ph=0, dd=800_000.0, dg=600_000.0,
            po=weak, pp=weak, pm=weak, pmo=weak, mm_=weak, mc=weak, life=0.25,
        )
        self.assertEqual(stop_w0, 'p_cond')
        self.assertEqual(pw0.regs[pw0.frame['nph']], 1)
        self.assertAlmostEqual(pw0.regs[pw0.frame['pot_bar']], 0.5 * BC_SOLO_MIN_P)

        stop_w1, pw1 = self._run_phase_from_bars(
            ph=1, dd=800_000.0, dg=600_000.0,
            po=weak, pp=weak, pm=weak, pmo=weak, mm_=weak, mc=weak, kit=False, life=0.25,
        )
        self.assertEqual(stop_w1, 'p_cond')
        self.assertEqual(pw1.regs[pw1.frame['nph']], 2)
        self.assertAlmostEqual(pw1.regs[pw1.frame['kill_bar']], 0.5 * BC_SOLO_MIN_KILL)


if __name__ == '__main__':
    unittest.main()
