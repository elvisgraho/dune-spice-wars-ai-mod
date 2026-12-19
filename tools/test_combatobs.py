"""Combat outcome observer (rules/combatobs.py, inject._dact_after, bkcamp/muster.py footalt):
offline contract & smoke tests. Verifies zero behavior/command mutation, transfer/completion snapshotting,
source-filtered bounded damage aggregation, early building snapshot before upgrade removal, occupation transition
deduplication + heartbeat, footalt action/refusal emission, vanilla dact return-value logging, cost slots and
logschema compliance."""
from types import SimpleNamespace
import unittest

import aireport
import logdata
import logschema
from campaign_probe import Obj, Probe
from rules import combatobs


def _ent(eid, kind='Village', owner=None, place='Altar', x=10.0, y=20.0):
    return {'id': eid, 'k': kind, 'o': owner, 'p': place, 'x': x, 'y': y}


class CombatObsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = Probe.shared()
        cls.cx = next(f['cx'] for f in cls.p.frames.values() if 'cx' in f)
        cls.helpers = cls.p.frames['_micro_site']['helpers']
        cls.by_name = {n: fid for fid, n in cls.p.names.items()}
        cls.slots = cls.cx.__dict__.get('_cost_slots', {})

    @classmethod
    def tearDownClass(cls):
        cls.p = cls.cx = cls.helpers = cls.by_name = cls.slots = None

    def setUp(self):
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        p.handlers = {self.by_name['$String.__add__']: lambda a, b: a + b}
        p.logs = []
        p.calls = []
        self.state = Obj(time=100.0)
        p.maps[self.cx.global_of('$Game')] = Obj(inst=Obj(state=self.state))
        # Wire internal helpers so wrappers execute real emitted helper bytecode
        self.emit_edmg = self._fid('combatobs.build_edmg_emit')
        self.id_list = self._fid('combatobs.build_id_list')
        p.handlers[self.emit_edmg] = lambda v, rec, why: self._exec(self.emit_edmg, {0: v, 1: rec, 2: why})
        p.handlers[self.id_list] = lambda arr: self._exec(self.id_list, {0: arr})

    def _fid(self, emitter, label=None):
        matches = [fid for fid, (src, labels, _) in self.p.built.items()
                   if src == emitter and (label is None or label in labels)]
        self.assertEqual(len(matches), 1, f'expected 1 {emitter} (label={label}), got {matches}')
        return matches[0]

    def _exec(self, fid, regs):
        """Execute emitted function `fid` from op 0 to its final Ret, preserving outer Probe state for nested calls."""
        p = self.p
        f = p.code.fn(fid)
        labels = p.built[fid][1]
        saved = (getattr(p, 'frame', None), getattr(p, 'fb', None), getattr(p, 'regs', None), getattr(p, 'traps', None))
        try:
            p.frame = {'cx': self.cx, 'helpers': self.helpers}
            p.fb = SimpleNamespace(ops=f.ops, labels=labels, regs=[r.value for r in f.regs])
            p.regs = dict(regs)
            p.traps = []
            end = len(f.ops) - 1
            p.run(0, {end})
            self.assertEqual(p.traps, [])
            ret_op = f.ops[end]
            return p.regs.get(ret_op.df['ret'].value) if ret_op.op == 'Ret' else None
        finally:
            p.frame, p.fb, p.regs, p.traps = saved

    def _enum_idx(self, enum_name, construct_name):
        ed = self.p.code.types[self.cx.t(enum_name)].definition
        return [c.name.resolve(self.p.code) for c in ed.constructs].index(construct_name)

    def test_zero_commands_emitted_in_combatobs(self):
        do_act = self.by_name['ent.Entity.doAction']
        cobs_fids = [fid for fid, (src, _, _) in self.p.built.items() if src.startswith('combatobs.')]
        self.assertTrue(cobs_fids)
        for fid in cobs_fids:
            f = self.p.code.fn(fid)
            for op in f.ops:
                fn = op.df.get('fun')
                self.assertFalse(op.op.startswith('Call') and fn is not None and fn.value == do_act,
                                 f'combatobs emitted doAction in f@{fid}')

    def test_cost_slots_registered(self):
        for slot in ('obs.sown', 'obs.sdone', 'obs.edmg', 'obs.edead', 'obs.bdie', 'obs.bdead', 'obs.occ'):
            self.assertIn(slot, self.slots)
        self.assertTrue(any('build_cobs_flush' in s for s in self.slots))

    def test_sown_tracks_transfers_and_skips_noops(self):
        body = self._fid('combatobs.build_sown', 's1_end')
        called = []
        f_atr, f_har = Obj(kind='Atreides'), Obj(kind='Harkonnen')
        st = Obj(owner=None, __uid=10, kind='Village', placeName='Altar')

        def orig_change(s, f, is_init, is_ab):
            called.append((s, f, is_init, is_ab))
            s['owner'] = f

        self.p.handlers[self.by_name[combatobs.FN_CHANGE_OWNER]] = orig_change
        # 1) Neutral -> neutral no-op: original called once, no sown row
        self._exec(body, {0: st, 1: None, 2: True, 3: False, 4: 'init'})
        self.assertEqual(len(called), 1)
        self.assertEqual(self.p.logs, [])
        # 2) Initial placement: null -> Atreides (init=True)
        self._exec(body, {0: st, 1: f_atr, 2: True, 3: None, 4: 'init'})
        self.assertEqual(len(self.p.logs), 1)
        row = self.p.logs[-1]
        self.assertEqual((row['e'], row['o0'], row['o1'], row['src'], row['init'], row['ab']),
                         ('sown', None, 'Atreides', 'init', True, False))
        # 3) Takeover: Atreides -> Harkonnen (siege)
        self._exec(body, {0: st, 1: f_har, 2: None, 3: None, 4: 'siege'})
        row = self.p.logs[-1]
        self.assertEqual((row['o0'], row['o1'], row['src'], row['init'], row['ab']),
                         ('Atreides', 'Harkonnen', 'siege', False, False))
        # 4) Abandonment: Harkonnen -> null (ab=True)
        self._exec(body, {0: st, 1: None, 2: False, 3: True, 4: 'neutral'})
        row = self.p.logs[-1]
        self.assertEqual((row['o0'], row['o1'], row['src'], row['ab']),
                         ('Harkonnen', None, 'neutral', True))

    def test_sdone_snapshots_before_effects_clear_state(self):
        fid = self._fid('combatobs.build_sdone')
        f_atr, f_har = Obj(kind='Atreides'), Obj(kind='Harkonnen')
        st = Obj(owner=f_har, __uid=11, kind='Village', placeName='Gur-nun')
        ef_idx = self._enum_idx('ent.comp.OccupierKind', 'EFaction')
        sc = Obj(entity=st, occKind='Liberate', occupier=(ef_idx, f_atr))
        called = []

        def orig_effects(comp):
            called.append(comp)
            comp['occKind'] = None
            comp['occupier'] = None
            st['owner'] = None

        self.p.handlers[self.by_name[combatobs.FN_OCC_EFFECTS]] = orig_effects
        self._exec(fid, {0: sc})
        self.assertEqual(called, [sc])
        (row,) = self.p.logs
        self.assertEqual((row['e'], row['f'], row['rk'], row['sa'], row['o0'], row['o1']),
                         ('sdone', 'Atreides', None, 'Liberate', 'Harkonnen', None))

    def test_edmg_filters_aggregates_and_flushes_on_edead(self):
        dmg_fid = self._fid('combatobs.build_edmg')
        dead_fid = self._fid('combatobs.build_edead')
        orig_dmg, orig_dead = [], []
        self.p.handlers[self.by_name[combatobs.FN_RECV_DMG]] = lambda *a: orig_dmg.append(a)
        self.p.handlers[self.by_name[combatobs.FN_ENTITY_DEATH]] = lambda *a: orig_dead.append(a)

        vic = Obj(__uid=50, life=100.0)
        a1, a2 = Obj(__uid=61), Obj(__uid=62)
        melee = self._enum_idx('ent.AttackKind', 'Melee')
        ranged = self._enum_idx('ent.AttackKind', 'Ranged')

        # Zero-delta hit: filtered at source, original still called
        self._exec(dmg_fid, {0: vic, 1: a1, 2: 100.0, 3: melee, 4: 0})
        self.assertEqual(len(orig_dmg), 1)
        self.assertEqual(self.p.logs, [])

        # Two hits from a1 and one hit from a2: aggregated, zero raw hit logs
        vic['life'] = 80.0
        self.state['time'] = 101.0
        self._exec(dmg_fid, {0: vic, 1: a1, 2: 100.0, 3: melee, 4: 0})
        vic['life'] = 55.0
        self.state['time'] = 103.0
        self._exec(dmg_fid, {0: vic, 1: a1, 2: 80.0, 3: melee, 4: 0})
        vic['life'] = 0.0
        self.state['time'] = 104.0
        self._exec(dmg_fid, {0: vic, 1: a2, 2: 55.0, 3: ranged, 4: 1})
        self.assertEqual(self.p.logs, [])

        # Death flushes both aggregated edmg rows then emits single edead row
        kb = self._enum_idx('ent.DeathReason', 'KilledBy')
        self._exec(dead_fid, {0: vic, 1: (kb, a2)})
        self.assertEqual(len(orig_dead), 1)
        edmgs = [r for r in self.p.logs if r['e'] == 'edmg']
        edeads = [r for r in self.p.logs if r['e'] == 'edead']
        self.assertEqual(len(edmgs), 2)
        self.assertEqual(len(edeads), 1)
        by_src = {r['src']: r for r in edmgs}
        self.assertEqual((by_src[a1]['n'], by_src[a1]['d'], by_src[a1]['l0'], by_src[a1]['l1'],
                          by_src[a1]['t0'], by_src[a1]['t1'], by_src[a1]['why']),
                         (2, 45, 100, 55, 101, 103, 'death'))
        self.assertEqual((by_src[a2]['n'], by_src[a2]['d'], by_src[a2]['why']), (1, 55, 'death'))
        drow = edeads[0]
        self.assertEqual((drow['cause'], drow['kl'], drow['asst'], drow['tdmg'], drow['lasts']),
                         ('KilledBy', a2, 2, 100, a2))

    def test_edmg_periodic_flush_emits_idle_records(self):
        dmg_fid = self._fid('combatobs.build_edmg')
        flush_fid = self._fid('combatobs.build_cobs_flush')
        self.p.handlers[self.by_name[combatobs.FN_RECV_DMG]] = lambda *a: None
        vic, atk = Obj(__uid=70, life=60.0, isDead=False), Obj(__uid=71)
        self.state['time'] = 100.0
        self._exec(dmg_fid, {0: vic, 1: atk, 2: 100.0, 3: 0, 4: 0})
        self.assertEqual(self.p.logs, [])
        # Advance across DMG_FLUSH_T boundary past DMG_IDLE_T
        self.state['time'] = 110.0
        self._exec(flush_fid, {0: Obj(), 1: 1.0})
        (row,) = self.p.logs
        self.assertEqual((row['e'], row['d'], row['n'], row['why']), ('edmg', 40, 1, 'idle'))

    def test_edmg_caps_sources_per_victim(self):
        dmg_fid = self._fid('combatobs.build_edmg')
        self.p.handlers[self.by_name[combatobs.FN_RECV_DMG]] = lambda *a: None
        vic = Obj(__uid=75, life=90.0)
        for k in range(combatobs.DMG_MAX_SRC + 4):
            self._exec(dmg_fid, {0: vic, 1: Obj(__uid=1000 + k), 2: 100.0, 3: 0, 4: 0})
        tracked = self.p.maps[self.p.map_ids[combatobs.MAP_DMG]][vic]
        self.assertEqual(len(tracked), combatobs.DMG_MAX_SRC)

    def test_bdead_snapshots_before_die_removes_upgrade(self):
        die_fid = self._fid('combatobs.build_bdead', 'bd1_end')
        death_fid = self._fid('combatobs.build_bdead', 'bd2_end')
        f_har = Obj(kind='Harkonnen')
        st = Obj(__uid=900, kind='Village', placeName='Pelesek', owner=f_har)
        bldg = Obj(__uid=55085, kind='MissileBattery', upgradeID=42, structure=st, owner=f_har)
        atk = Obj(__uid=888)

        def orig_die(b, imm):
            # Simulates BaseBuilding.die removing upgradeID and detaching structure
            b['upgradeID'] = -1
            b['structure'] = None
            b['owner'] = None

        self.p.handlers[self.by_name[combatobs.FN_BLDG_DIE]] = orig_die
        self.p.handlers[self.by_name[combatobs.FN_BLDG_DEATH]] = lambda b, r: None

        self._exec(die_fid, {0: bldg, 1: None})
        kb = self._enum_idx('ent.DeathReason', 'KilledBy')
        self._exec(death_fid, {0: bldg, 1: (kb, atk)})
        self.assertEqual(len(self.p.logs), 2)
        r_die, r_dest = self.p.logs
        self.assertEqual((r_die['e'], r_die['act'], r_die['bk'], r_die['uid'], r_die['psid'], r_die['pp'], r_die['o']),
                         ('bdead', 'die', 'MissileBattery', 42, 900, 'Pelesek', 'Harkonnen'))
        self.assertEqual((r_dest['e'], r_dest['act'], r_dest['bk'], r_dest['uid'], r_dest['psid'], r_dest['pp'],
                          r_dest['o'], r_dest['cause'], r_dest['kl']),
                         ('bdead', 'destroy', 'MissileBattery', 42, 900, 'Pelesek', 'Harkonnen', 'KilledBy', atk))

    def test_occ_deduplicates_steady_ticks_and_logs_transitions_and_heartbeat(self):
        occ_fid = self._fid('combatobs.build_occ')
        f_atr = Obj(kind='Atreides')
        st = Obj(__uid=12, kind='Village', placeName='Altar', owner=None, attributes=())
        ef_idx = self._enum_idx('ent.comp.OccupierKind', 'EFaction')
        a1, a2 = Obj(__uid=101), Obj(__uid=202)
        oa = Obj(action='Annex', progress=0.25)
        sc = Obj(entity=st, occupier=None, occupationStartTime=0.0, occupationAction=None,
                 occupiersInRange=False, contested=False, occupyingArmies=Obj(array=[]), occupationContenders=[])

        orig_calls = []
        self.p.handlers[self.by_name[combatobs.FN_OCC_UPDATE]] = lambda *a: orig_calls.append(a)
        self.p.handlers[self.by_name['ent.comp.SiegeComponent.getOccupationAction']] = lambda c: c.get('occupationAction')
        self.p.handlers[self.by_name['ent.comp.SiegeComponent.getOccupationActionTime']] = lambda c, a, k: 180.0

        # 1) Unoccupied untracked fast path: zero logs
        self._exec(occ_fid, {0: sc, 1: 0.5})
        self.assertEqual(len(orig_calls), 1)
        self.assertEqual(self.p.logs, [])

        # 2) Enter advancing state -> logs once
        sc.update(occupier=(ef_idx, f_atr), occupationStartTime=100.0, occupationAction=oa,
                  occupiersInRange=True, contested=False, occupyingArmies=Obj(array=[a1]), occupationContenders=[])
        self.state['time'] = 101.0
        self._exec(occ_fid, {0: sc, 1: 0.5})
        self.assertEqual(len(self.p.logs), 1)
        r = self.p.logs[-1]
        self.assertEqual((r['e'], r['st'], r['pwhy'], r['sa'], r['pr'], r['dur'], r['occ'], r['con'], r['hb']),
                         ('occ', 'advancing', None, 'Annex', 25, 180, '[101]', '[]', False))

        # 3) Steady advancing tick 1 s later -> ZERO duplicate logs!
        oa['progress'] = 0.26
        self.state['time'] = 102.0
        self._exec(occ_fid, {0: sc, 1: 0.5})
        self.assertEqual(len(self.p.logs), 1)

        # 4) Heartbeat after OCC_HB_T -> logs with hb=True
        oa['progress'] = 0.35
        self.state['time'] = 101.0 + combatobs.OCC_HB_T
        self._exec(occ_fid, {0: sc, 1: 0.5})
        self.assertEqual(len(self.p.logs), 2)
        self.assertTrue(self.p.logs[-1]['hb'])

        # 5) Transition to paused (contested)
        sc.update(contested=True, occupationContenders=[a2])
        self.state['time'] = 113.0
        self._exec(occ_fid, {0: sc, 1: 0.5})
        self.assertEqual((self.p.logs[-1]['st'], self.p.logs[-1]['pwhy'], self.p.logs[-1]['con'], self.p.logs[-1]['hb']),
                         ('paused', 'contested', '[202]', False))

        # 6) Transition to paused (NoFight attribute 626)
        sc.update(contested=False, occupationContenders=[])
        st['attributes'] = (combatobs.ATB_NO_FIGHT,)
        self.state['time'] = 114.0
        self._exec(occ_fid, {0: sc, 1: 0.5})
        self.assertEqual((self.p.logs[-1]['st'], self.p.logs[-1]['pwhy']), ('paused', 'nofight'))

        # 7) Transition to decaying (no occupiers in range)
        st['attributes'] = ()
        sc.update(occupiersInRange=False, occupyingArmies=Obj(array=[]))
        self.state['time'] = 115.0
        self._exec(occ_fid, {0: sc, 1: 0.5})
        self.assertEqual(self.p.logs[-1]['st'], 'decaying')

        # 8) Restart (new occupationStartTime)
        sc.update(occupiersInRange=True, occupationStartTime=120.0, occupyingArmies=Obj(array=[a1]))
        oa['progress'] = 0.0
        self.state['time'] = 120.0
        self._exec(occ_fid, {0: sc, 1: 0.5})
        self.assertEqual(self.p.logs[-1]['st'], 'restarted')

        # 9) Occupation ends (occupier -> null)
        sc['occupier'] = None
        self.state['time'] = 125.0
        self._exec(occ_fid, {0: sc, 1: 0.5})
        self.assertEqual((self.p.logs[-1]['st'], self.p.logs[-1]['pwhy']), ('empty', 'ended'))

    def test_dact_wrapper_logs_return_value_without_mutation(self):
        dact_fid = self.helpers['dact_w']
        ok = (self._enum_idx('EReason', 'Success'),)
        army, tgt, fac = Obj(__uid=301), Obj(__uid=401), Obj(kind='Fremen')
        et_idx = self._enum_idx('ent.EActionTarget', 'EEntity')
        opts = Obj(actionTarget=(et_idx, tgt))
        called = []
        self.p.handlers[self.by_name['ent.Entity.doAction']] = lambda *a: (called.append(a), ok)[1]
        got = self._exec(dact_fid, {0: army, 1: 'ArmyFight', 2: opts, 3: fac})
        self.assertEqual(got, ok)
        self.assertEqual(len(called), 1)
        (row,) = self.p.logs
        self.assertEqual((row['e'], row['k'], row['result']), ('dact', 'ArmyFight', ok))

    def test_footalt_emits_action_and_refusals(self):
        schema = self.p.log_schema
        footalt_vars = [v for v in schema.get('bcamp', []) if {'sa', 'ok', 'r'} <= set(v['fields'])]
        self.assertTrue(footalt_vars, 'expected footalt bcamp variant with sa, ok, r')
        fac = Obj(kind='Atreides')
        sg = Obj(occupier=fac, occupationAction=None)
        ffv = Obj(__uid=55, siege=sg)
        p = self.p.setup('_emit_muster', vsm=False, vs2=False, ffh=100.0, t=100.0, ffbv={}, ffbt={},
                         fac=fac, be=Obj(owner=Obj(kind='Fremen')), ffv=ffv)
        tried = []
        ok = self._enum_idx('EReason', 'Success')
        no_res = self._enum_idx('EReason', 'MissingResources')

        def start_occ(comp, act, f, ref):
            tried.append(act)
            if act == 'Pillage':
                comp['occupationAction'] = Obj(action=act)
                return ok
            return no_res

        p.handlers[self.by_name['ent.comp.SiegeComponent.startOccupationAction']] = start_occ
        p.handlers[self.by_name['ent.comp.SiegeComponent.getOccupierFaction']] = lambda c: c['occupier']
        p.maps[self.cx.global_of('$Game')] = Obj(inst=Obj(state=self.state))
        p.logs = []
        p.run('ff_ok', {'ff_log'})
        self.assertEqual(tried, ['Annex', 'Liberate', 'Pillage'])
        alts = [r for r in p.logs if r.get('act') == 'footalt']
        self.assertEqual([(r['sa'], r['ok'], r['r']) for r in alts],
                         [('Liberate', False, no_res), ('Pillage', True, ok)])

    def test_all_new_and_updated_rows_pass_logschema(self):
        schema = self.p.log_schema
        samples = [
            {'e': 'sown', 's': _ent(10, owner='Atreides'), 'o0': None, 'o1': 'Atreides', 'src': 'siege', 'init': False, 'ab': False, 't': 1.0, 'g': 2.0},
            {'e': 'sdone', 's': _ent(10), 'f': 'Atreides', 'rk': None, 'sa': 'Liberate', 'o0': 'Harkonnen', 'o1': None, 't': 1.0, 'g': 2.0},
            {'e': 'edmg', 'v': _ent(50, 'A_Trooper', 'Harkonnen'), 'src': _ent(61, 'A_Trooper', 'Atreides'), 'ak': 'Melee',
             'n': 3, 'd': 45, 'hl': 0, 'l0': 100, 'l1': 55, 't0': 10, 't1': 12, 'why': 'death', 't': 1.0, 'g': 12.0},
            {'e': 'edead', 'v': _ent(50, 'A_Trooper', 'Harkonnen'), 'cause': 'KilledBy', 'kl': _ent(61, 'A_Trooper', 'Atreides'),
             'asst': 2, 'tdmg': 100, 'lasts': _ent(61, 'A_Trooper', 'Atreides'), 't': 1.0, 'g': 12.0},
            {'e': 'bdead', 'act': 'destroy', 'b': _ent(55085, 'MissileBattery', 'Harkonnen'), 'bk': 'MissileBattery', 'uid': 42,
             'psid': 900, 'pk': 'Village', 'pp': 'Pelesek', 'o': 'Harkonnen', 'cause': 'KilledBy', 'kl': _ent(61, 'A_Trooper', 'Atreides'),
             't': 1.0, 'g': 12.0},
            {'e': 'occ', 's': _ent(10), 'f': 'Atreides', 'rk': None, 'sa': 'Annex', 'st': 'advancing', 'pwhy': None,
             'pr': 25, 'dur': 180, 'occ': [101], 'con': [], 'hb': False, 't': 1.0, 'g': 12.0},
            {'e': 'dact', 'a': _ent(61, 'A_Trooper', 'Atreides'), 'k': 'ArmyFight', 'f': 'Atreides',
             'tgt': _ent(50, 'A_Trooper', 'Harkonnen'), 'result': 'Success', 't': 1.0, 'g': 12.0},
            {'e': 'bcamp', 'f': 'Atreides', 'vd': 100, 'act': 'footalt', 'tf': 'Fremen', 'tgt': _ent(10),
             'sa': 'Liberate', 'ok': True, 'r': 'Success', 't': 1.0, 'g': 12.0},
        ]
        for row in samples:
            with self.subTest(kind=row['e']):
                self.assertEqual(logschema.check(row, schema), [])
        # Also verify text round-trip through aireport + logdata for occ list fields
        line = ('AIMOD {e : occ, s : {id : 10, k : Village, o : null, p : Altar, x : 10, y : 20}, '
                'f : Atreides, rk : null, sa : Annex, st : advancing, pwhy : null, pr : 25, dur : 180, '
                'occ : [101,102], con : [], hb : false, t : 1.5, g : 12.0}')
        parsed = logdata.prepare(aireport.parse_lines([line]), schema)[0]
        self.assertEqual((parsed['_parse'], parsed['_validation_errors']), ('full', []))


if __name__ == '__main__':
    unittest.main()
