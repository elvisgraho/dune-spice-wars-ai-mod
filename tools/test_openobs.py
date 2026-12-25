"""Offline `combatreview.py` opening classification tests (`OpenObsClassificationTests`, pure Python, no boot build):
verifies `combatreview.py` (v3 / `.c3`) classification into `acted`, `rejected_by_selector`, `justified_skip`,
`coverage_gap`, and `probable_miss`, conservative vs optimistic latest useful departure, episode deduplication,
and short/detail formatting."""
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
        self.assertEqual(logdata.id_list(parsed['a']), [101, 102, 103, 104])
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
