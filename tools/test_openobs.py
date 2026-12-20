"""Pre-selector opening observer (`rules/openobs.py`, CF-4) & offline `combatreview.py` opening classification tests.

- `OpenObsBytecodeTests` (uses `Probe.shared()`): verifies zero command mutation (`doAction` = 0, `_cap_rem` and
  selectors/forecasts never called), cost slots (`obs.open`, `obs.open.skip`), paired exposed vs defended/truce
  village, paired firing vs silenced/demolished battery, visibility gating (unseen targets ignored), transition
  deduplication, bounded heartbeat, post-order-end survivor wake, bounded target cap (`OPEN_MAX_TGTS = 4`), and
  `logschema` / `aireport` round-trip.
- `OpenObsClassificationTests` (pure Python, no boot build): verifies `combatreview.py` (v3 / `.c3`) classification
  into `acted`, `rejected_by_selector`, `justified_skip`, `coverage_gap`, and `probable_miss`, conservative vs
  optimistic latest useful departure, episode deduplication, and short/detail formatting.
"""
from types import SimpleNamespace
import unittest

import aireport
import combatreview as cr
import logdata
import logschema
import strategyreview as sr


def _hx_str(v):
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if v is None:
        return 'null'
    if isinstance(v, dict):
        return '{' + ', '.join(f'{k} : {_hx_str(val)}' for k, val in v.items()) + '}'
    if isinstance(v, (list, tuple)):
        return '[' + ','.join(_hx_str(x) for x in v) + ']'
    return str(v)


def _prep(*events):
    out = []
    for n, e in enumerate(events, 1):
        row = dict(e)
        row.setdefault('t', row.get('g', 0.0))
        row['_line'] = n
        out.append(row)
    return logdata.prepare(out)


def _open_row(g, f='Atreides', seq=1, trg='init', n=4, np=0, nr=4, nc=0, au=150, pw=300000,
              hp=95, sup=90, ms=85, x=200, y=200, a=(101, 102, 103, 104), tgts=(), sk=0):
    row = {
        'e': 'open', 'f': f, 'seq': seq, 'trg': trg,
        'n': n, 'np': np, 'nr': nr, 'nc': nc,
        'pw': pw, 'hp': hp, 'sup': sup, 'ms': ms,
        'x': x, 'y': y, 'a': list(a),
        'nt': len(tgts), 'sk': sk, 'tgts': list(tgts), 'g': g,
    }
    if au is not None:
        row['au'] = au
    return row


def _tgt(tid, cls='vil', k='Village', p='Altar', ps=-1, o='Harkonnen', d=140,
         war=True, tru=False, cba=True, occ=False, fire=False, wrk=True,
         en=0, mil=50000, tur=0, vh=100, role='both'):
    return {
        'id': tid, 'cls': cls, 'k': k, 'p': p, 'ps': ps, 'o': o, 'd': d,
        'war': war, 'tru': tru, 'cba': cba, 'occ': occ, 'fire': fire, 'wrk': wrk,
        'en': en, 'mil': mil, 'tur': tur, 'vh': vh, 'role': role,
    }


class OpenObsBytecodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from campaign_probe import Probe
        cls.p = Probe.shared()
        cls.cx = next(f['cx'] for f in cls.p.frames.values() if 'cx' in f)
        cls.helpers = cls.p.frames['_micro_site']['helpers']
        cls.by_name = {n: fid for fid, n in cls.p.names.items()}
        cls.slots = cls.cx.__dict__.get('_cost_slots', {})

    @classmethod
    def tearDownClass(cls):
        cls.p = cls.cx = cls.helpers = cls.by_name = cls.slots = None

    def setUp(self):
        from campaign_probe import Obj
        self.Obj = Obj
        p = self.p
        p.maps = {i: {} for i in p.map_ids.values()}
        for gs, gn in self.slots.values():
            p.maps[gs] = 0.0
            p.maps[gn] = 0.0
        p.wars = set()
        self.truces = set()
        p.logs = []
        p.calls = []
        self.state = Obj(time=100.0, armies=[], villages=[], factions=Obj(array=[]))
        p.maps[self.cx.global_of('$Game')] = Obj(inst=Obj(state=self.state))

        self.obs_fid = self._fid('openobs.build_open_observer')
        self.visen_fid = self._fid('openobs.build_open_visen')
        self.stur_fid = self._fid('openobs.build_open_stur')
        self.ids_fid = self._fid('openobs.build_open_ids')
        self.tstr_fid = self._fid('openobs.build_open_tstr')
        self.sig_fid = self._fid('openobs.build_open_sig')
        self.mkv_fid = self._fid('openobs.build_open_mkv')
        self.mkb_fid = self._fid('openobs.build_open_mkb')
        self.pw_fid = self._fid('world.build_pw')
        self.mil_fid = self._fid('world.build_militia')

        p.handlers = {
            self.by_name['$String.__add__']: lambda a, b: a + b,
            self.by_name['$Std.string']: _hx_str,
            self.by_name['ent.Faction.isInVisibleCell']: lambda f, e: e.get('inVisibleCell', True),
            self.by_name['ent.Entity.canBeAttacked']: lambda e, f: e.get('canBeAttacked', True),
            self.by_name['ent.Entity.canFight']: lambda e: e.get('canFight', True),
            self.by_name['ent.Entity.get_power']: lambda e: float(e.get('bpower', 0.0)),
            self.by_name['ent.Entity.get_attackRange']: lambda e: float(e.get('attackRange', 0.0)),
            self.by_name['ent.Faction.getResource']: lambda f, rid: float(f.get('authority', 100.0)),
            self.by_name['logic.state.State.areAtPeace']: lambda st, f1, f2: frozenset((f1, f2)) in self.truces,
            self.by_name['$HCombatStats.buildingCombatStats']: lambda bd: bd.get('bstats', Obj(off=bd.get('bpower', 0.0))),
            self.by_name['$HPowerScore.offensivePotential']: lambda st, arm: float(st.get('off', 0.0)),
            self.pw_fid: lambda u: float(u.get('power', 100000.0)),
            self.mil_fid: lambda s: float(s.get('militia', 0.0)),
            self.helpers['vheg']: lambda s: float(s.get('vheg', 0.0)),
            # Execute real emitted openobs helper bytecode end-to-end
            self.visen_fid: lambda f, st, e: self._exec(self.visen_fid, {0: f, 1: st, 2: e}),
            self.stur_fid: lambda s: self._exec(self.stur_fid, {0: s}),
            self.ids_fid: lambda arr: self._exec(self.ids_fid, {0: arr}),
            self.tstr_fid: lambda arr: self._exec(self.tstr_fid, {0: arr}),
            self.sig_fid: lambda n, np, nr, sk, arr: self._exec(self.sig_fid, {0: n, 1: np, 2: nr, 3: sk, 4: arr}),
            self.mkv_fid: lambda f, st, v, d, role: self._exec(self.mkv_fid, {0: f, 1: st, 2: v, 3: d, 4: role}),
            self.mkb_fid: lambda f, st, bd, d, role: self._exec(self.mkb_fid, {0: f, 1: st, 2: bd, 3: d, 4: role}),
        }

    def _fid(self, emitter):
        matches = [fid for fid, (src, _, _) in self.p.built.items() if src == emitter]
        self.assertEqual(len(matches), 1, f'expected 1 {emitter}, got {matches}')
        return matches[0]

    def _exec(self, fid, regs):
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

    def _mk_fac(self, kind, armies=(), structs=(), orders=()):
        Obj = self.Obj
        ai_orders = Obj(orders=list(orders))
        ctrl = Obj(aiOrders=ai_orders)
        fac = Obj(kind=kind, armies=Obj(array=list(armies)), structures=Obj(array=list(structs)), aiController=ctrl)
        ctrl['owner'] = fac
        return fac, Obj(controller=ctrl)

    def _parse_open(self, row):
        line = 'AIMOD ' + _hx_str({**row, 't': 1.0, 'g': self.state['time']})
        parsed = logdata.prepare(aireport.parse_lines([line]), self.p.log_schema)[0]
        self.assertEqual((parsed['_parse'], parsed['_validation_errors']), ('full', []))
        return parsed

    def test_zero_commands_and_no_forbidden_calls(self):
        forbidden = {
            self.by_name['ent.Entity.doAction']: 'ent.Entity.doAction',
            self.by_name['logic.ai.AIOrders.addOrder']: 'AIOrders.addOrder',
            self.by_name['logic.ai.AIOrder.stop']: 'AIOrder.stop',
            self.by_name['logic.ai.AIOrder.removeUnit']: 'AIOrder.removeUnit',
            self.by_name['ent.comp.SiegeComponent.getOccupationActionTime']: '_cap_rem/getOccupationActionTime',
            self.by_name['logic.ai.$AIMilitary.getSiegeableVillages']: 'getSiegeableVillages',
            self.helpers['claim']: 'aimod_claim',
            self.helpers['forecast']: 'aimod_forecast',
            self.helpers['forecast_c']: 'aimod_forecast_c',
            self.helpers['field']: 'aimod_field',
        }
        obs_fids = [fid for fid, (src, _, _) in self.p.built.items() if src.startswith('openobs.')]
        self.assertTrue(obs_fids)
        for fid in obs_fids:
            f = self.p.code.fn(fid)
            for op in f.ops:
                fn = op.df.get('fun')
                if op.op.startswith('Call') and fn is not None:
                    self.assertNotIn(fn.value, forbidden,
                                     f'openobs emitted forbidden call {forbidden.get(fn.value)} in f@{fid}')

    def test_cost_slots_registered(self):
        self.assertIn('obs.open', self.slots)
        self.assertIn('obs.open.skip', self.slots)
        self.assertTrue(any('build_open_observer' in s for s in self.slots))

    def test_paired_exposed_vs_defended_and_truce_village(self):
        Obj = self.Obj
        a1 = Obj(__uid=101, posx=100.0, posy=100.0, power=150000.0, life=0.95, supply=95.0, maxSupply=100.0)
        a2 = Obj(__uid=102, posx=110.0, posy=100.0, power=150000.0, life=0.95, supply=95.0, maxSupply=100.0)
        f_atr, mil = self._mk_fac('Atreides', armies=[a1, a2])
        f_har, _ = self._mk_fac('Harkonnen')
        f_fre, _ = self._mk_fac('Fremen')
        self.p.wars.add(frozenset((f_atr, f_har)))
        self.truces.add(frozenset((f_atr, f_fre)))

        v_exp = Obj(__uid=201, kind='Village', placeName='Altar', owner=f_har, posx=200.0, posy=100.0,
                    militia=40000.0, vheg=1.0, inVisibleCell=True, canBeAttacked=True, buildings=Obj(array=[]))
        v_tru = Obj(__uid=202, kind='Village', placeName='Tabr-Out', owner=f_fre, posx=180.0, posy=100.0,
                    militia=40000.0, vheg=0.0, inVisibleCell=True, canBeAttacked=True, buildings=Obj(array=[]))

        # 1) Exposed village + truce village: fastest plausible picks exposed Altar; truce village is also captured with tru=True
        self.state['villages'] = [v_exp, v_tru]
        self.state['armies'] = [a1, a2]
        self.state['factions'] = Obj(array=[f_atr, f_har, f_fre])
        self._exec(self.obs_fid, {0: mil, 1: 1.0})
        self.assertEqual(len(self.p.logs), 1)
        row1 = self._parse_open(self.p.logs[-1])
        self.assertEqual((row1['f'], row1['seq'], row1['trg'], row1['n'], row1['nr'], row1['au']),
                         ('Atreides', 1, 'init', 2, 2, 100))
        self.assertEqual(cr._parse_int_list(row1['a']), [101, 102])
        by_id = {t['id']: t for t in row1['tgts']}
        self.assertEqual(by_id[201]['war'], True)
        self.assertEqual(by_id[201]['tru'], False)
        self.assertEqual(by_id[201]['en'], 0)
        self.assertEqual(by_id[201]['mil'], 40000)
        self.assertEqual(by_id[202]['tru'], True)

        # 2) Defended village: visible enemy army arrives next to Altar; `en` reflects visible enemy power
        e_def = Obj(__uid=301, owner=f_har, posx=210.0, posy=100.0, power=220000.0, visible=True)
        self.state['armies'] = [a1, a2, e_def]
        self.state['villages'] = [v_exp]
        self.state['time'] = 112.0
        self._exec(self.obs_fid, {0: mil, 1: 1.0})
        row2 = self._parse_open(self.p.logs[-1])
        self.assertEqual((row2['seq'], row2['trg']), (2, 'chg'))
        self.assertEqual(row2['tgts'][0]['id'], 201)
        self.assertEqual(row2['tgts'][0]['en'], 220000)

    def test_paired_firing_battery_vs_silenced_and_demolished_battery(self):
        Obj = self.Obj
        a1 = Obj(__uid=101, posx=100.0, posy=100.0, power=200000.0, life=1.0, supply=100.0, maxSupply=100.0)
        f_atr, mil = self._mk_fac('Atreides', armies=[a1])
        f_har, _ = self._mk_fac('Harkonnen')
        self.p.wars.add(frozenset((f_atr, f_har)))

        sg = Obj(occupier=None)
        zone = Obj(owner=f_har)
        bat = Obj(__uid=501, kind='MissileBattery', owner=f_har, posx=220.0, posy=100.0,
                  working=True, canFight=True, bpower=120.0, attackRange=80.0, inVisibleCell=True)
        vil = Obj(__uid=201, kind='Village', placeName='Pelesek', owner=f_har, posx=220.0, posy=100.0,
                  militia=40000.0, zone=zone, siege=sg, inVisibleCell=True, buildings=Obj(array=[bat]))
        bat['structure'] = vil
        f_har['structures'] = Obj(array=[vil])
        self.state['factions'] = Obj(array=[f_atr, f_har])
        self.state['villages'] = []

        # 1) Active firing battery inherits parent village militia and active turret power
        self._exec(self.obs_fid, {0: mil, 1: 1.0})
        row1 = self._parse_open(self.p.logs[-1])
        self.assertEqual(len(row1['tgts']), 1)
        t1 = row1['tgts'][0]
        self.assertEqual((t1['id'], t1['cls'], t1['ps'], t1['fire'], t1['wrk'], t1['mil']),
                         (501, 'bat', 201, True, True, 40000))
        self.assertGreater(t1['tur'], 0)

        # 2) Parent village occupied -> battery silenced (CF-3 rule) -> transition emits fire=False, tur=0
        sg['occupier'] = (0, f_atr)
        self.state['time'] = 112.0
        self._exec(self.obs_fid, {0: mil, 1: 1.0})
        row2 = self._parse_open(self.p.logs[-1])
        self.assertEqual(row2['trg'], 'chg')
        t2 = row2['tgts'][0]
        self.assertEqual((t2['id'], t2['occ'], t2['fire'], t2['tur']), (501, True, False, 0))

        # 3) Demolished / dead battery -> ignored
        bat['isDead'] = True
        self.state['time'] = 124.0
        self._exec(self.obs_fid, {0: mil, 1: 1.0})
        row3 = self._parse_open(self.p.logs[-1])
        self.assertEqual((row3['nt'], row3['tgts']), (0, []))

    def test_visibility_gating_unseen_targets_ignored(self):
        Obj = self.Obj
        a1 = Obj(__uid=101, posx=100.0, posy=100.0, power=200000.0, life=1.0, supply=100.0, maxSupply=100.0)
        f_atr, mil = self._mk_fac('Atreides', armies=[a1])
        f_har, _ = self._mk_fac('Harkonnen')
        self.p.wars.add(frozenset((f_atr, f_har)))

        v_hidden = Obj(__uid=210, kind='Village', placeName='FogVil', owner=f_har, posx=180.0, posy=100.0,
                       inVisibleCell=False, buildings=Obj(array=[]))
        v_vis = Obj(__uid=211, kind='Village', placeName='SeenVil', owner=f_har, posx=200.0, posy=100.0,
                    inVisibleCell=True, buildings=Obj(array=[]))
        b_hidden = Obj(__uid=510, kind='MissileBattery', owner=f_har, posx=200.0, posy=100.0,
                       structure=v_vis, working=True, canFight=True, bpower=100.0, attackRange=80.0, inVisibleCell=False)
        v_vis['buildings'] = Obj(array=[b_hidden])
        v_vis['zone'] = Obj(owner=f_har)
        f_har['structures'] = Obj(array=[v_hidden, v_vis])
        # Unseen enemy army standing right on SeenVil must NOT leak into `en`
        e_hidden = Obj(__uid=310, owner=f_har, posx=200.0, posy=100.0, power=500000.0, visible=False)
        self.state['villages'] = [v_hidden, v_vis]
        self.state['armies'] = [a1, e_hidden]
        self.state['factions'] = Obj(array=[f_atr, f_har])

        self._exec(self.obs_fid, {0: mil, 1: 1.0})
        row = self._parse_open(self.p.logs[-1])
        self.assertEqual([t['id'] for t in row['tgts']], [211])
        self.assertEqual(row['tgts'][0]['en'], 0)
        self.assertEqual(row['sk'], 0)

    def test_transition_dedup_heartbeat_post_order_end_and_bounded_cap(self):
        from rules.thresholds import MILITARY
        Obj = self.Obj
        a1 = Obj(__uid=101, posx=100.0, posy=100.0, power=150000.0, life=1.0, supply=100.0, maxSupply=100.0)
        a2 = Obj(__uid=102, posx=100.0, posy=100.0, power=150000.0, life=1.0, supply=100.0, maxSupply=100.0)
        ord_mil = Obj(type=(MILITARY,), priority=1, units=[a2])
        f_atr, mil = self._mk_fac('Atreides', armies=[a1, a2], orders=[ord_mil])
        f_har, _ = self._mk_fac('Harkonnen')
        self.p.wars.add(frozenset((f_atr, f_har)))

        # 4 visible villages + 2 visible buildings = 6 nearby targets -> capped at OPEN_MAX_TGTS=4, sk=2
        vils = []
        for idx in range(4):
            vils.append(Obj(__uid=220 + idx, kind='Village', placeName=f'V{idx}', owner=f_har,
                            posx=150.0 + idx * 30.0, posy=100.0, vheg=float(idx), inVisibleCell=True,
                            zone=Obj(owner=f_har), buildings=Obj(array=[])))
        b1 = Obj(__uid=520, kind='MissileBattery', owner=f_har, posx=155.0, posy=100.0, structure=vils[0],
                 working=True, canFight=True, bpower=100.0, attackRange=80.0, inVisibleCell=True)
        b2 = Obj(__uid=521, kind='Airfield', owner=f_har, posx=185.0, posy=100.0, structure=vils[1],
                 working=True, canFight=False, bpower=0.0, attackRange=0.0, inVisibleCell=True)
        vils[0]['buildings'] = Obj(array=[b1])
        vils[1]['buildings'] = Obj(array=[b2])
        f_har['structures'] = Obj(array=vils)
        self.state['villages'] = vils
        self.state['armies'] = [a1, a2]
        self.state['factions'] = Obj(array=[f_atr, f_har])

        # t=100: initial emit (n=1 because a2 is busy in Military order)
        from rules import openobs
        self._exec(self.obs_fid, {0: mil, 1: 1.0})
        self.assertEqual(len(self.p.logs), 1)
        r1 = self._parse_open(self.p.logs[-1])
        self.assertEqual((r1['seq'], r1['trg'], r1['n'], r1['nt'], r1['sk']), (1, 'init', 1, openobs.OPEN_MAX_TGTS, 2))

        # t=110: unchanged scan within OPEN_HB_T -> deduplicated, zero new row, obs.open.skip incremented
        skip_g = self.slots['obs.open.skip'][1]
        sk0 = self.p.maps[skip_g]
        self.state['time'] = 110.0
        self._exec(self.obs_fid, {0: mil, 1: 1.0})
        self.assertEqual(len(self.p.logs), 1)
        self.assertGreater(self.p.maps[skip_g], sk0)

        # t=162: unchanged past OPEN_HB_T (60s) -> bounded heartbeat
        self.state['time'] = 162.0
        self._exec(self.obs_fid, {0: mil, 1: 1.0})
        self.assertEqual(len(self.p.logs), 2)
        r2 = self._parse_open(self.p.logs[-1])
        self.assertEqual((r2['seq'], r2['trg']), (2, 'hb'))

        # t=164 (only 2s later, before next 10s cadence): a2's Military order ends -> post-order-end survivor wake!
        from rules.thresholds import PATROL
        f_atr['aiController']['aiOrders']['orders'] = [Obj(type=(PATROL,), priority=1, units=[a2])]
        self.state['time'] = 164.0
        self._exec(self.obs_fid, {0: mil, 1: 1.0})
        self.assertEqual(len(self.p.logs), 3)
        r3 = self._parse_open(self.p.logs[-1])
        self.assertEqual((r3['seq'], r3['trg'], r3['n'], r3['np']), (3, 'end', 2, 1))

    def test_open_row_logschema_and_aireport_roundtrip(self):
        schema = self.p.log_schema
        self.assertIn('open', schema)
        sample = _open_row(100.0, f='Atreides', seq=1, trg='init', tgts=[_tgt(201, p='Altar')])
        sample['t'] = 1.5
        self.assertEqual(logschema.check(sample, schema), [])
        line = 'AIMOD ' + _hx_str(sample)
        parsed = logdata.prepare(aireport.parse_lines([line]), schema)[0]
        self.assertEqual((parsed['_parse'], parsed['_validation_errors']), ('full', []))
        self.assertEqual(cr._parse_int_list(parsed['a']), [101, 102, 103, 104])
        self.assertEqual(parsed['tgts'][0]['id'], 201)


class OpenObsClassificationTests(unittest.TestCase):
    """Pure-Python offline classification tests (zero boot build)."""

    def test_acted_rejected_justified_gap_and_probable_miss(self):
        rows = _prep(
            # 1) Acted: exposed village 201 followed by order within 30s
            _open_row(100.0, f='Atreides', seq=1, tgts=[_tgt(201, p='V_Acted', d=120)]),
            {'e': 'order', 'oid': 1, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'n': 4, 'ph': 2, 'tgt': {'id': 201, 'k': 'Village', 'o': 'Harkonnen', 'p': 'V_Acted', 'x': 320, 'y': 200}, 'g': 106.0},

            # 2) Rejected by selector: village 202 evaluated and failed by sfc
            _open_row(200.0, f='Atreides', seq=2, tgts=[_tgt(202, p='V_Rej', d=130)]),
            {'e': 'sfc', 'f': 'Atreides', 'aid': 9, 'k': 'Annex', 'pass': False, 'fc': 65, 'bar': 110,
             'tgt': {'id': 202, 'k': 'Village', 'o': 'Harkonnen', 'p': 'V_Rej', 'x': 330, 'y': 200}, 'g': 208.0},

            # 3) Justified skip (truce) & justified skip (insufficient force) & justified skip (silenced battery)
            _open_row(300.0, f='Atreides', seq=3, tgts=[
                _tgt(203, p='V_Truce', o='Fremen', war=False, tru=True, d=120),
                _tgt(204, p='V_Defended', o='Harkonnen', en=250000, mil=60000, d=120),
                _tgt(501, cls='bat', k='MissileBattery', p='Pelesek', ps=205, o='Harkonnen', fire=False, wrk=False, d=120),
            ]),

            # 4) Probable miss: exposed village 206 with advantage (300k vs 50k), time to act (d=120), complete coverage
            _open_row(400.0, f='Atreides', seq=4, tgts=[_tgt(206, p='V_Miss', o='Harkonnen', en=0, mil=50000, d=120)]),
            # Consecutive heartbeat at g460 should deduplicate into the same probable_miss episode
            _open_row(460.0, f='Atreides', seq=5, trg='hb', tgts=[_tgt(206, p='V_Miss', o='Harkonnen', en=0, mil=50000, d=120)]),

            # 5) Coverage gap: seq jumps 5 -> 7 (dropped seq 6)
            _open_row(600.0, f='Atreides', seq=7, tgts=[_tgt(207, p='V_Gap', o='Harkonnen', en=0, mil=30000, d=120)]),

            # Keep match alive past the last join window
            {'e': 'win', 'f': 'Atreides', 'v': 'Hegemony', 'blk': 0, 'g': 700.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='ab' * 32)
        self.assertGreaterEqual(cr.VERSION, 3)
        self.assertIn(f'.c{cr.VERSION}', sr.ANALYZER_VERSION)

        by_tid = {ep['target_id']: ep for ep in res['observed_openings']}
        self.assertEqual(by_tid[201]['classification'], 'acted')
        self.assertEqual(by_tid[202]['classification'], 'rejected_by_selector')
        self.assertEqual((by_tid[203]['classification'], by_tid[203]['reason']), ('justified_skip', 'truce'))
        self.assertEqual((by_tid[204]['classification'], by_tid[204]['reason']), ('justified_skip', 'insufficient_force'))
        self.assertEqual((by_tid[501]['classification'], by_tid[501]['reason']), ('justified_skip', 'silenced_or_inactive'))
        self.assertEqual(by_tid[206]['classification'], 'probable_miss')
        self.assertEqual((by_tid[206]['seq_start'], by_tid[206]['seq_end']), (4, 5))
        self.assertGreater(by_tid[206]['timing']['slack_cons'], 0)
        self.assertGreater(by_tid[206]['timing']['slack_opt'], by_tid[206]['timing']['slack_cons'])
        self.assertEqual(by_tid[207]['classification'], 'coverage_gap')
        self.assertIn('seq_gap', by_tid[207]['reason'])
        self.assertEqual(len(res['probable_misses']), 1)

        short = '\n'.join(cr.format_short_lines(res))
        self.assertIn('Pre-selector openings:', short)
        self.assertIn('Combat probable miss Atreides [vil] V_Miss', short)
        detail = '\n'.join(cr.format_detail_lines(res))
        self.assertIn('Probable miss Atreides [vil] V_Miss', detail)

    def test_paired_firing_battery_probable_miss_vs_home_defense_and_distant_no_time(self):
        rows = _prep(
            # Active firing battery 502 within reach, strong force -> probable_miss
            _open_row(100.0, f='Fremen', seq=1, pw=350000, tgts=[
                _tgt(502, cls='bat', k='MissileBattery', p='Hay-ur', ps=210, o='Atreides',
                     fire=True, wrk=True, tur=80000, mil=0, en=0, d=150),
            ]),
            # Same kind of opening while home base is under defense (`sgnear`) -> justified_skip: home_defense
            {'e': 'sgnear', 'f': 'Fremen', 'th': 400000, 'g': 295.0},
            _open_row(300.0, f='Fremen', seq=2, pw=350000, tgts=[
                _tgt(503, cls='bat', k='MissileBattery', p='Gur-nun', ps=211, o='Atreides',
                     fire=True, wrk=True, tur=80000, mil=0, en=0, d=150),
            ]),
            # Very distant village (d=460 -> walk_cons=92s + 45s > relief_cons=96s -> slack_cons < 0) -> no_time_to_act
            _open_row(500.0, f='Fremen', seq=3, pw=350000, tgts=[
                _tgt(212, p='FarVil', o='Atreides', en=0, mil=30000, d=460),
            ]),
            {'e': 'win', 'f': 'Fremen', 'v': 'Hegemony', 'blk': 0, 'g': 600.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='cd' * 32)
        by_tid = {ep['target_id']: ep for ep in res['observed_openings']}
        self.assertEqual(by_tid[502]['classification'], 'probable_miss')
        self.assertEqual(by_tid[503]['classification'], 'justified_skip')
        self.assertIn('home_defense', by_tid[503]['reason'])
        self.assertEqual((by_tid[212]['classification'], by_tid[212]['reason']), ('justified_skip', 'no_time_to_act'))
        self.assertLessEqual(by_tid[212]['timing']['slack_cons'], 0)

    def test_wire_format_aireport_and_logschema_roundtrip(self):
        schema = {'open': [{'exact': True, 'src': 'openobs.py', 'fields': {
            'f': 'str', 'seq': 'int', 'trg': 'str',
            'n': 'int', 'np': 'int', 'nr': 'int', 'nc': 'int', 'au': 'int',
            'pw': 'int', 'hp': 'int', 'sup': 'int', 'ms': 'int',
            'x': 'int', 'y': 'int', 'a': 'list', 'nt': 'int', 'sk': 'int', 'tgts': 'list',
        }}]}
        row = _open_row(100.0, f='Atreides', seq=1, trg='init', au=120, tgts=[
            _tgt(201, p='Altar', o='Harkonnen', d=120),
            _tgt(202, p='Tabr-Out', o=None, war=False, tru=False, d=180),
        ])
        row['t'] = 1.5
        line = 'AIMOD ' + _hx_str(row)
        parsed = logdata.prepare(aireport.parse_lines([line]), schema)[0]
        self.assertEqual((parsed['_parse'], parsed['_validation_errors']), ('full', []))
        self.assertEqual(parsed['au'], 120)
        self.assertEqual(cr._parse_int_list(parsed['a']), [101, 102, 103, 104])
        self.assertEqual([t['id'] for t in parsed['tgts']], [201, 202])
        self.assertEqual(parsed['tgts'][1]['p'], 'Tabr-Out')
        self.assertIsNone(parsed['tgts'][1]['o'])
        self.assertEqual(logschema.check(parsed, schema), [])

    def test_neutral_authority_annex_busy_traits_pannex_and_eco_precision(self):
        rows = _prep(
            # 1) Neutral village 301: faction lacks Authority (open.au=40 < acand c=130) -> justified_skip: no_authority
            {'e': 'acand', 'f': 'Harkonnen', 'tgt': {'id': 301, 'k': 'Village', 'o': None, 'p': 'Lardah'},
             'c': 130.0, 'cmin': 80.0, 's': 50.0, 'g': 90.0},
            _open_row(100.0, f='Harkonnen', seq=1, au=40, pw=300000, tgts=[
                _tgt(301, p='Lardah', o=None, war=False, mil=46500, d=200),
            ]),

            # 2) Neutral village 302: active Annex order already running on another village 399 -> annex_already_active
            {'e': 'order', 'oid': 500, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'n': 4, 'tgt': {'id': 399, 'k': 'Village', 'o': None, 'p': 'OtherVil'}, 'g': 180.0},
            _open_row(200.0, f='Harkonnen', seq=2, au=250, pw=300000, tgts=[
                _tgt(302, p='Tuoin', o=None, war=False, mil=46500, d=200),
            ]),
            {'e': 'end', 'oid': 500, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'why': 'Success', 'tgt': {'id': 399, 'k': 'Village', 'o': None, 'p': 'OtherVil'}, 'g': 240.0},

            # 3) Neutral village 303: global RenegadeControl trait from another faction's pannex -> untargetable_trait
            _open_row(300.0, f='Harkonnen', seq=3, au=300, pw=300000, tgts=[
                _tgt(303, p='Eyno', o=None, war=False, mil=0, d=200),
            ]),
            {'e': 'pannex', 'f': 'Atreides', 'tgt': {'id': 303, 'k': 'Village', 'o': None, 'p': 'Eyno'},
             'r': 'RenegadeControl', 'g': 320.0},

            # 4) Neutral village 304: failed pannex (NoVillageSelected / MissingResources) is NOT 'acted';
            #    while nolaunch lookback 12s prior IS 'rejected_by_selector'
            {'e': 'nolaunch', 'f': 'Harkonnen', 'k': 'Annex', 'r': 'NotEnoughArmies',
             'tgt': {'id': 304, 'k': 'Village', 'o': None, 'p': 'Mar-dad'}, 'g': 388.0},
            _open_row(400.0, f='Harkonnen', seq=4, au=300, pw=300000, tgts=[
                _tgt(304, p='Mar-dad', o=None, war=False, mil=40500, d=200),
            ]),

            # 5) Atreides pannex failure (MissingResources) -> rejected_by_selector (NOT acted);
            #    pannex Success -> acted (and invalidates stale pre-spend snap.au!)
            {'e': 'snap', 'f': 'Atreides', 'armies': 8, 'structs': 6, 'au': 150.0, 'g': 470.0},
            {'e': 'pannex', 'f': 'Atreides', 'tgt': {'id': 398, 'k': 'Village', 'o': None, 'p': 'Aynha'},
             'r': 'Success', 'g': 471.0},
            {'e': 'acand', 'f': 'Atreides', 'tgt': {'id': 305, 'k': 'Village', 'o': None, 'p': 'Mimha'},
             'c': 131.0, 'cmin': 105.0, 's': 240.0, 'g': 475.0},
            _open_row(480.0, f='Atreides', seq=1, au=None, pw=267000, tgts=[
                _tgt(305, p='Mimha', o=None, war=False, mil=48000, d=200),
                _tgt(306, p='BadPannex', o=None, war=False, mil=48000, d=200),
            ]),
            {'e': 'pannex', 'f': 'Atreides', 'tgt': {'id': 306, 'k': 'Village', 'o': None, 'p': 'BadPannex'},
             'r': 'MissingResources([{qty : 50, res : Authority}])', 'g': 485.0},
            {'e': 'snap', 'f': 'Atreides', 'armies': 8, 'structs': 7, 'au': 25.0, 'g': 500.0},

            # 6) Child [eco] building on defended village inherits parent village militia -> insufficient_force;
            #    standalone [eco] building without parent in row -> non_combat_building;
            #    affordable uncontested neutral village 307 with no active Annex -> STILL probable_miss!
            _open_row(600.0, f='Harkonnen', seq=5, au=300, pw=332715, tgts=[
                _tgt(401, cls='vil', p='Tabdad', o='Smugglers', war=True, en=219500, mil=40500, d=200),
                _tgt(402, cls='eco', k='Marketplace', p='Tabdad', ps=401, o='Smugglers', war=True, en=219500, mil=0, d=180),
                _tgt(403, cls='eco', k='ResearchHub', p='Hadval', ps=499, o='Smugglers', war=True, en=166500, mil=0, d=220),
                _tgt(307, cls='vil', p='FreeNeut', o=None, war=False, en=0, mil=40000, d=150),
            ]),

            # 7) Ongoing Defense order started 30s earlier + still active -> home_defense
            {'e': 'order', 'oid': 600, 'f': 'Fremen', 'type': 'Defense(ent.Structure)', 'act': 'ArmyFight',
             'n': 4, 'tgt': {'id': 701, 'k': 'Village', 'o': 'Fremen', 'p': 'Home'}, 'g': 670.0},
            _open_row(700.0, f='Fremen', seq=1, au=300, pw=300000, tgts=[
                _tgt(308, p='OppVil', o='Atreides', war=True, en=0, mil=40000, d=140),
            ]),
            {'e': 'end', 'oid': 600, 'f': 'Fremen', 'type': 'Defense(ent.Structure)', 'why': 'Success', 'g': 705.0},

            {'e': 'win', 'f': 'Harkonnen', 'v': 'Hegemony', 'blk': 0, 'g': 850.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='ef' * 32)
        by_tid = {ep['target_id']: ep for ep in res['observed_openings']}
        self.assertEqual((by_tid[301]['classification'], by_tid[301]['reason']), ('justified_skip', 'no_authority'))
        self.assertEqual((by_tid[302]['classification'], by_tid[302]['reason']), ('justified_skip', 'annex_already_active'))
        self.assertEqual((by_tid[303]['classification'], by_tid[303]['reason']), ('justified_skip', 'untargetable_trait:RenegadeControl'))
        self.assertEqual(by_tid[304]['classification'], 'rejected_by_selector')
        self.assertIn('nolaunch', by_tid[304]['reason'])
        self.assertEqual((by_tid[305]['classification'], by_tid[305]['reason']), ('justified_skip', 'no_authority'))
        self.assertEqual(by_tid[306]['classification'], 'rejected_by_selector')
        self.assertIn('pannex:fail', by_tid[306]['reason'])
        self.assertEqual((by_tid[401]['classification'], by_tid[401]['reason']), ('justified_skip', 'insufficient_force'))
        self.assertEqual((by_tid[402]['classification'], by_tid[402]['reason']), ('justified_skip', 'insufficient_force'))
        self.assertEqual((by_tid[403]['classification'], by_tid[403]['reason']), ('justified_skip', 'non_combat_building'))
        self.assertEqual(by_tid[307]['classification'], 'probable_miss')
        self.assertEqual(by_tid[308]['classification'], 'justified_skip')
        self.assertIn('home_defense', by_tid[308]['reason'])
        self.assertEqual([ep['target_id'] for ep in res['probable_misses']], [307])


if __name__ == '__main__':
    unittest.main()
