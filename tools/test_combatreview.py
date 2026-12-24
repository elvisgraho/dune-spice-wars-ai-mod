"""Offline reader-boundary tests for CF-1 (`tools/combatreview.py`, `strategyreview`, `logfeedback`, `strategyagg`, `mod`).

Tests protect evidence only: identity, duplicates, direct vs ordered captures, retries, disappearing targets,
unrelated deaths, ownership changes, cutoff, missing data, Altar/Gur-nun/Pelesek/Hay-ur/Arrakeen patterns,
CF-2 event graceful handling, strategyagg recurrence grouping, and mod.py post-match review reuse/stale rejection.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

import combatreview as cr
import logdata
import logfeedback
import mod
import strategyagg
import strategyreview as sr

FACS = ('Atreides', 'Harkonnen', 'Fremen', 'Smugglers')


def prep(*events):
    out = []
    for n, e in enumerate(events, 1):
        row = dict(e)
        row.setdefault('t', row.get('g', 0.0))
        row['_line'] = n
        out.append(row)
    return logdata.prepare(out)


def race_rows(g, lead='Atreides'):
    rows = []
    for f in FACS:
        rows.append({'e': 'vheg', 'f': f, 'g': g, 'h': 10000.0 if f == lead else 5000.0,
                     'p': 0, 'tx': 0, 'td': 1000000, 'tn': 0, 'cn': 0, 'cm': 0, 'fin': 50.0, 'fin0': 50.0, 'sv': 0})
        rows.append({'e': 'bthreat', 'f': f, 'g': g, 'h': 10000.0, 'r': 1, 'c': 1, 'gov': -1,
                     'eta': 50.0, 'd': 50.0, 'rt': 'heg'})
        rows.append({'e': 'vplan', 'f': f, 'g': g, 'plan': 'lead' if f == lead else 'intervene', 'lead': lead,
                     'rl': 'heg', 'rs': 'heg', 'el': 9.0, 'es': 9.0, 'kd': 2.0, 'hp': 100, 'mode': '-',
                     'rej': '-', 'why': 'intervene', 'lvl': 0, 'elr': 8.0, 'en': 7, 'need': '-', 'gap': '-',
                     'fb': '-', 'imm': 0, 'rev': g + 60, 'soon': lead, 'sd': 8.0, 'sr': 'heg', 'lim': '-', 'kr': 0})
    return rows


def vil(vid, name, owner, x=500.0, y=500.0):
    return {'id': vid, 'k': 'Village', 'o': owner, 'p': name, 'x': x, 'y': y}


def army(aid, kind, owner, x=500.0, y=500.0):
    return {'id': aid, 'k': kind, 'o': owner, 'p': None, 'x': x, 'y': y}


def win(g, faction='Atreides', blk=0):
    return {'e': 'win', 'f': faction, 'v': 'Hegemony', 'blk': blk, 'g': g}


class IdentityAndDuplicatesTests(unittest.TestCase):
    def test_identity_splits_target_history_on_owner_change_and_links_prev(self):
        v_f = vil(1122, 'Altar', 'Fremen')
        v_n = vil(1122, 'Altar', None)
        rows = prep(
            {'e': 'order', 'oid': 10, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'n': 10, 'ph': 2, 'tgt': v_f, 'g': 100.0},
            {'e': 'end', 'oid': 10, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Success', 'n': 10, 'ph': 5, 'tgt': v_n, 'g': 200.0},
            {'e': 'order', 'oid': 11, 'f': 'Fremen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'n': 6, 'ph': 2, 'tgt': v_n, 'g': 400.0},
            {'e': 'end', 'oid': 11, 'f': 'Fremen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Success', 'n': 6, 'ph': 5, 'tgt': v_f, 'g': 500.0},
            {'e': 'order', 'oid': 12, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'n': 10, 'ph': 2, 'tgt': v_f, 'g': 800.0},
            {'e': 'end', 'oid': 12, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Success', 'n': 10, 'ph': 5, 'tgt': v_n, 'g': 900.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='aa' * 32)
        atr_ops = [o for o in res['openings'] if o['actor'] == 'Atreides' and o['target_id'] == 1122]
        self.assertEqual(len(atr_ops), 2)
        self.assertEqual([o['opening_seq'] for o in atr_ops], [1, 2])
        self.assertNotEqual(atr_ops[0]['history_id'], atr_ops[1]['history_id'])
        self.assertIsNotNone(atr_ops[1]['prev_history_id'])
        self.assertTrue(all(o['measures']['neutral_observed'] for o in atr_ops))

    def test_duplicate_order_phase_end_stop_count_once_and_keep_source_lines(self):
        v = vil(900, 'V1', 'Fremen')
        rows = prep(
            {'e': 'order', 'oid': 50, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'n': 4, 'ph': 2, 'tgt': v, 'g': 10.0},
            {'e': 'order', 'oid': 50, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'n': 4, 'ph': 2, 'tgt': v, 'g': 10.0},
            {'e': 'phase', 'oid': 50, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'n': 4, 'ph': 5, 'to': 5, 'tgt': v, 'g': 20.0},
            {'e': 'phase', 'oid': 50, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'n': 4, 'ph': 2, 'to': 5, 'tgt': v, 'g': 20.0},
            {'e': 'end', 'oid': 50, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Cancel', 'n': 4, 'ph': 5, 'tgt': v, 'g': 30.0},
            {'e': 'stop', 'oid': 50, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Cancel', 'n': 4, 'ph': 5, 'src': 'x', 'tgt': v, 'g': 30.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='bb' * 32)
        self.assertEqual(len(res['openings']), 1)
        op = res['openings'][0]
        self.assertEqual(len(op['attempts']), 1)
        self.assertEqual(op['measures']['aborted_attempts'], 1)
        self.assertIn(1, op['source_lines'])
        self.assertIn(5, op['source_lines'])
        self.assertIn(6, op['source_lines'])


class DirectVsOrderedAndRetriesTests(unittest.TestCase):
    def test_direct_campaign_capture_without_order_and_deadline_cut_short(self):
        q_smug = vil(1226, 'Qafdud', 'Smugglers')
        q_hark = vil(1226, 'Qafdud', 'Harkonnen')
        s_atr = vil(1300, 'Sablat', 'Atreides')
        rows = prep(
            # Qafdud: Harkonnen direct footgo + footann Success, then ownrel shows Harkonnen ownership
            {'e': 'bcamp', 'f': 'Harkonnen', 'vd': 10, 'act': 'footgo', 'tf': 'Smugglers', 'tgt': q_smug, 'g': 2710.0},
            {'e': 'bcamp', 'f': 'Harkonnen', 'vd': 10, 'act': 'footann', 'tf': 'Smugglers', 'tgt': q_smug, 'r': 'Success', 'g': 2775.0},
            {'e': 'ownrel', 'f': 'Harkonnen', 'a': army(22558, 'H_Trooper', 'Harkonnen'), 'mission': q_hark, 'why': 'claim', 'g': 2956.0},
            # Sablat: Fremen direct footann Success at g6610, still Atreides at g6720, cut at g6751
            {'e': 'bcamp', 'f': 'Fremen', 'vd': 20, 'act': 'footann', 'tf': 'Atreides', 'tgt': s_atr, 'r': 'Success', 'g': 6610.0},
            {'e': 'ownrel', 'f': 'Fremen', 'a': army(30001, 'F_Trooper', 'Fremen'), 'mission': s_atr, 'why': 'claim', 'g': 6720.0},
            win(6751.0, 'Atreides', blk=0),
        )
        res = cr.analyze_session(rows, session=1, source_sha256='cc' * 32)
        q_op = next(o for o in res['openings'] if o['target_id'] == 1226 and o['actor'] == 'Harkonnen')
        self.assertEqual(q_op['attempts'][0]['path'], 'campaign')
        self.assertIsNone(q_op['attempts'][0].get('oid'))
        self.assertTrue(q_op['measures']['owner_became_actor'])
        self.assertFalse(q_op['measures']['transfer_interval']['exact'])

        s_op = next(o for o in res['openings'] if o['target_id'] == 1300 and o['actor'] == 'Fremen')
        self.assertFalse(s_op['measures']['owner_became_actor'])
        self.assertTrue(s_op['measures']['cut_short_before_transfer'])
        self.assertEqual(res['lead_incidents']['Fremen']['incident_kind'], 'capture_cut_short_by_deadline')

    def test_footalt_fallback_omitting_action_stays_coverage_gap_not_confirmed_liberate(self):
        g_f = vil(953, 'Gur-nun', 'Fremen')
        g_n = vil(953, 'Gur-nun', None)
        rows = prep(
            {'e': 'bcamp', 'f': 'Atreides', 'vd': 4940, 'act': 'footann', 'tf': 'Fremen', 'tgt': g_f,
             'r': 'MissingResources([{qty : 113, res : Authority}])', 'g': 5900.0},
            {'e': 'bcamp', 'f': 'Atreides', 'vd': 4940, 'act': 'footalt', 'tf': 'Fremen', 'tgt': g_f, 'r': 'Success', 'g': 5900.1},
            {'e': 'ownrel', 'f': 'Atreides', 'a': army(100, 'A_Trooper', 'Atreides'), 'mission': g_n, 'why': 'claim', 'g': 6100.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='dd' * 32)
        op = res['openings'][0]
        self.assertTrue(op['measures']['fallback_action_omitted'])
        self.assertEqual(op['measures']['former_owner_lost_control'], 'unknown')
        self.assertEqual(res['coverage_gaps']['fallback_action_omitted'], 1)
        self.assertEqual(res['confirmed_effects'], [])

    def test_retries_and_rejected_sfc_stay_in_one_opening(self):
        v = vil(700, 'V2', 'Fremen')
        rows = prep(
            {'e': 'sfc', 'f': 'Harkonnen', 'aid': 7, 'k': 'Liberate', 'tgt': v, 'pass': False, 'fc': 20, 'bar': 80, 'n': 3, 'g': 100.0},
            {'e': 'order', 'oid': 71, 'aid': 8, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'n': 5, 'ph': 2, 'tgt': v, 'g': 160.0},
            {'e': 'end', 'oid': 71, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 5, 'ph': 3, 'tgt': v, 'g': 200.0},
            {'e': 'order', 'oid': 72, 'aid': 9, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'n': 8, 'ph': 2, 'tgt': v, 'g': 260.0},
            {'e': 'end', 'oid': 72, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Success', 'n': 8, 'ph': 5, 'tgt': vil(700, 'V2', None), 'g': 380.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='ee' * 32)
        ops = [o for o in res['openings'] if o['actor'] == 'Harkonnen' and o['target_id'] == 700]
        self.assertEqual(len(ops), 1)
        self.assertEqual(len(ops[0]['attempts']), 3)
        self.assertEqual(ops[0]['attempts'][0]['outcome'], 'rejected')
        self.assertFalse(ops[0]['attempts'][1]['reached_action'])
        self.assertTrue(ops[0]['measures']['neutral_observed'])


class OwnershipChangesMissingDataAndCutoffTests(unittest.TestCase):
    def test_neutral_annex_whose_owner_changes_mid_order_keeps_original_decision(self):
        v_n = vil(801, 'Lardah', None)
        v_a = vil(801, 'Lardah', 'Atreides')
        rows = prep(
            {'e': 'order', 'oid': 80, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'n': 4, 'ph': 2, 'tgt': v_n, 'g': 100.0},
            {'e': 'end', 'oid': 80, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Cancel', 'n': 4, 'ph': 2, 'tgt': v_a, 'g': 140.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='ff' * 32)
        op = res['openings'][0]
        self.assertIsNone(op['starting_owner'])
        self.assertEqual(op['ending_owner'], 'Atreides')
        self.assertTrue(op['owner_changed_during_opening'])
        self.assertEqual(op['measures']['annex_subtype'], 'changed_owner')
        self.assertEqual(res['summary']['annex']['by_subtype']['changed_owner']['openings'], 1)

    def test_missing_observations_stay_unknown_and_sdmg_never_proves_hit(self):
        v_n = vil(802, 'SietchOut', None)
        v_h = vil(802, 'SietchOut', 'Harkonnen')
        rows = prep(
            {'e': 'order', 'oid': 90, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'n': 2, 'ph': 2, 'tgt': v_n, 'g': 10.0},
            {'e': 'sdmg', 'oid': 90, 'f': 'Harkonnen', 'tgt': v_n, 'sa': 'Annex', 'dt': 3.0, 'tl': 0, 'tl0': 0, 'ah': 565, 'ah0': 600, 'why': 'atk', 'g': 20.0},
            {'e': 'end', 'oid': 90, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Success', 'n': 2, 'ph': 5, 'tgt': v_h, 'g': 100.0},
            # Cut at g500 without any further observation of village 802 -> held_at_1d and held_at_6d must stay unknown!
            {'e': 'snap', 'f': 'Harkonnen', 'armies': 2, 'structs': 2, 'g': 500.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='11' * 32, day_s=30)
        op = res['openings'][0]
        self.assertTrue(op['measures']['stage_unknown_no_sfire'])
        self.assertEqual(op['measures']['held_at_1d'], 'unknown')
        self.assertEqual(op['measures']['held_at_6d'], 'unknown')
        self.assertFalse(op['attempts'][0]['sdmg']['proves_unit_hit'])
        self.assertEqual(op['attempts'][0]['sdmg']['self_hp_delta_min'], -35)

    def test_cutoff_excludes_post_win_events_and_cleanup(self):
        v_f = vil(803, 'PostWin', 'Fremen')
        v_n = vil(803, 'PostWin', None)
        rows = prep(
            {'e': 'order', 'oid': 95, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'n': 5, 'ph': 2, 'tgt': v_f, 'g': 100.0},
            win(150.0, 'Atreides', blk=0),
            # Everything after g150 must be excluded
            {'e': 'end', 'oid': 95, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Success', 'n': 5, 'ph': 5, 'tgt': v_n, 'g': 200.0},
            {'e': 'elim', 'f': 'Fremen', 'v': 'Dominated', 'g': 201.0},
        )
        res = cr.analyze_session(rows, session=1, source_sha256='22' * 32)
        self.assertEqual(res['confirmed_effects'], [])
        self.assertFalse(res['openings'][0]['measures']['neutral_observed'])


class CanonicalArchivePatternsTests(unittest.TestCase):
    def test_altar_release_then_sinc_with_nearby_released_units_and_comparable_success(self):
        altar_f = vil(1122, 'Altar', 'Fremen', x=928.0, y=689.0)
        owaz_f = vil(668, 'O-waz', 'Fremen', x=833.0, y=876.0)
        owaz_n = vil(668, 'O-waz', None, x=833.0, y=876.0)
        u1 = army(10171, 'A_Soldier', 'Atreides', x=916.0, y=715.0)
        u2 = army(3851, 'A_Demo', 'Atreides', x=923.0, y=703.0)
        rows = prep(
            # Comparable success on O-waz
            {'e': 'order', 'oid': 20001, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'n': 10, 'ph': 2, 'tgt': owaz_f, 'g': 1800.0},
            {'e': 'sfire', 'f': 'Atreides', 'tgt': owaz_f, 'mb': False, 'cv': 0, 'n': 10, 'dn': 0, 'pr': 98, 'oc': 10, 'od': True, 'ct': False, 'g': 1930.0},
            {'e': 'end', 'oid': 20001, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Success', 'n': 10, 'ph': 5, 'tgt': owaz_n, 'g': 1940.0},
            # Altar release-then-sinc incident
            {'e': 'order', 'oid': 23237, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'n': 16, 'ph': 2, 'tgt': altar_f, 'g': 2575.0},
            {'e': 'release', 'f': 'Atreides', 'tgt': altar_f, 'sa': 'Liberate', 'n': 13, 'of': 16, 'pr': 36, 'g': 2760.0},
            {'e': 'dstop', 'k': 'removeUnit', 'src': 'release.build_relunits', 'oid': 23237, 'ph': 5, 'ot': 1, 'n': 16, 'a': u1, 'f': 'Atreides', 'g': 2760.0},
            {'e': 'dstop', 'k': 'removeUnit', 'src': 'release.build_relunits', 'oid': 23237, 'ph': 5, 'ot': 1, 'n': 15, 'a': u2, 'f': 'Atreides', 'g': 2760.0},
            {'e': 'sfire', 'f': 'Atreides', 'tgt': altar_f, 'mb': False, 'cv': 0, 'n': 10, 'dn': 3, 'pr': 94, 'oc': 8, 'od': True, 'ct': True, 'g': 2865.0},
            {'e': 'sinc', 'f': 'Atreides', 'tgt': altar_f, 'raw': 22, 'fc': 22, 'n': 3, 'g': 2866.0},
            {'e': 'end', 'oid': 23237, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 3, 'ph': 5, 'tgt': altar_f, 'g': 2866.0},
            {'e': 'stop', 'src': 'AIUnits.unitMicroManagement', 'rc': 'sinc', 'oid': 23237, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 3, 'ph': 5, 'tgt': altar_f, 'g': 2866.0},
            {'e': 'micro', 'f': 'Atreides', 'army': u1, 'to': 'Flee({800,700},[])', 'n': 1, 'g': 2866.1},
            {'e': 'micro', 'f': 'Atreides', 'army': u2, 'to': 'Flee({800,700},[])', 'n': 1, 'g': 2866.1},
        )
        res = cr.analyze(rows, session=1, source_sha256='33' * 32)
        lead = res['lead_incidents']['Atreides']
        self.assertEqual(lead['incident_kind'], 'release_then_sinc_retreat')
        self.assertEqual(lead['ids']['oid'], 23237)
        self.assertEqual(sorted(lead['ids']['nearby_released_ids']), [3851, 10171])
        self.assertIsNotNone(lead['comparable_success'])
        self.assertEqual(lead['comparable_success']['target_name'], 'O-waz')
        self.assertTrue(any('release:' in d for d in lead['what_first_differed']))

    def test_gurnun_diplomatic_truce_cancel(self):
        gn = vil(953, 'Gur-nun', 'Fremen')
        rows = prep(
            {'e': 'order', 'oid': 17749, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'n': 12, 'ph': 2, 'tgt': gn, 'g': 2100.0},
            {'e': 'sfire', 'f': 'Atreides', 'tgt': gn, 'mb': False, 'cv': 0, 'n': 12, 'dn': 0, 'pr': 89, 'oc': 12, 'od': True, 'ct': False, 'g': 2400.0},
            {'e': 'dstat', 'f': 'Atreides', 'to': 'Fremen', 'st0': 'War', 'st1': 'Peace', 'g': 2400.1},
            {'e': 'end', 'oid': 17749, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 12, 'ph': 5, 'tgt': gn, 'g': 2400.1},
            {'e': 'stop', 'src': 'AIOrders.onEvent', 'oid': 17749, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 12, 'ph': 5, 'tgt': gn, 'g': 2400.1},
            {'e': 'cnr', 'n': 4, 'r': 'DiplomaticCongresses', 'v0': 57, 'v1': 45, 'wk': 'Atreides', 'g': 2400.1},
        )
        res = cr.analyze(rows, session=1, source_sha256='44' * 32)
        lead = res['lead_incidents']['Atreides']
        self.assertEqual(lead['incident_kind'], 'diplomatic_truce_cancel')
        self.assertIn('DiplomaticCongresses', lead['first_supported_break'])
        self.assertIn('89%', lead['first_supported_break'])

    def test_pelesek_battery_unknown_and_no_proximity_kind_merge_on_8768(self):
        pel = vil(732, 'Pelesek', 'Fremen', x=1561.0, y=570.0)
        bat = {'id': 55085, 'k': 'MissileBattery', 'o': 'Fremen', 'p': None, 'x': 1560.0, 'y': 572.0}
        h_demo = army(8768, 'H_Demo', 'Harkonnen', x=1550.0, y=580.0)
        f_trp = army(3859, 'F_Trooper', 'Fremen', x=1545.0, y=582.0)
        rows = prep(
            {'e': 'order', 'oid': 59669, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'n': 10, 'ph': 2, 'tgt': pel, 'arm': '8768/20/-|3951/20/-', 'g': 4677.0},
            {'e': 'dact', 'f': 'Harkonnen', 'a': army(3951, 'H_Trooper', 'Harkonnen'), 'k': 'ArmyFight', 'tgt': bat, 'g': 4813.0},
            {'e': 'dact', 'f': 'Harkonnen', 'a': h_demo, 'k': 'ArmyFight', 'tgt': bat, 'g': 4820.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': pel, 'mb': False, 'cv': 0, 'n': 10, 'dn': 9, 'pr': 43, 'oc': 10, 'od': True, 'ct': True, 'g': 4965.0},
            {'e': 'sinc', 'f': 'Harkonnen', 'tgt': pel, 'raw': 34, 'fc': 65, 'n': 7, 'g': 4967.0},
            {'e': 'end', 'oid': 59669, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Cancel', 'n': 7, 'ph': 5, 'tgt': pel, 'g': 4967.0},
            {'e': 'stop', 'src': 'AIUnits.unitMicroManagement', 'rc': 'sinc', 'oid': 59669, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Cancel', 'n': 7, 'ph': 5, 'tgt': pel, 'g': 4967.0},
            # Fremen #3859 attacks Harkonnen #8768; an ID-less `aw` lists a 12% H_Demo nearby; #8768 moves alive later!
            {'e': 'dact', 'f': 'Fremen', 'a': f_trp, 'k': 'ArmyFight', 'tgt': h_demo, 'g': 4965.7},
            {'e': 'aw', 'f': 'Fremen', 'n': 2, 'a': [{'k': 'H_Demo', 'hp': 12, 'x': 1550, 'y': 580}, {'k': 'H_Demo', 'hp': 76, 'x': 1552, 'y': 581}], 'g': 4980.0},
            {'e': 'micro', 'f': 'Harkonnen', 'army': h_demo, 'to': 'Move', 'n': 1, 'g': 6489.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='55' * 32)
        h_lead = res['lead_incidents']['Harkonnen']
        self.assertEqual(h_lead['incident_kind'], 'sinc_retreat_with_unknown_building_outcome')
        self.assertEqual(h_lead['ids']['linked_building_ids'], [55085])

        b_op = next(o for o in res['openings'] if o['target_id'] == 55085)
        self.assertEqual(b_op['outcome_class'], 'building')
        self.assertEqual(b_op['measures']['outcome_state'], 'unknown')
        self.assertEqual(b_op['measures']['downstream_effect'], 'unknown')

        u_op = next(o for o in res['openings'] if o['target_id'] == 8768 and o['actor'] == 'Fremen')
        self.assertIs(u_op['measures']['confirmed_removal'], False)
        self.assertEqual(u_op['measures']['seen_alive_after']['g'], 6489.0)
        # Ensure ID-less `aw` did not fabricate any extra unit opening or claim 12% hp
        self.assertEqual(len([o for o in res['openings'] if o['target_id'] == 8768]), 1)

    def test_hayur_cross_order_victim_join_and_disappearing_vs_unrelated_deaths(self):
        hay_s = vil(1239, 'Hay-ur', 'Smugglers')
        hay_n = vil(1239, 'Hay-ur', None)
        v_s = army(29645, 'S_Trooper', 'Smugglers')
        unrelated = army(99999, 'S_Demo', 'Smugglers')
        gone_u = army(51376, 'Raider_Demo', None)
        rows = prep(
            {'e': 'order', 'oid': 34822, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'n': 13, 'ph': 2, 'tgt': hay_s, 'g': 3583.0},
            {'e': 'fgrp', 'f': 'Harkonnen', 'act': 'set', 'why': 'kill', 'tgt': v_s, 'M': hay_s, 'n': 13, 'na': 2, 'g': 3654.0},
            {'e': 'fhit', 'f': 'Harkonnen', 'tgt': v_s, 'M': hay_s, 'tf': 2, 'dl': 30, 'g': 3656.0},
            {'e': 'odead', 'f': 'Smugglers', 'a': v_s, 'tgt': vil(1291, 'Qalin', 'Smugglers'), 'oid': 36556, 'ci': 7, 'kl': army(8768, 'H_Demo', 'Harkonnen'), 'g': 3665.0},
            {'e': 'end', 'oid': 34822, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Success', 'n': 12, 'ph': 5, 'tgt': hay_n, 'g': 3868.0},
            {'e': 'end', 'oid': 57739, 'f': 'Smugglers', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Success', 'n': 5, 'ph': 5, 'tgt': hay_s, 'g': 4640.0},
            # Disappearing target (`fgrp end gone`) + unrelated death must stay unconfirmed!
            {'e': 'fgrp', 'f': 'Fremen', 'act': 'set', 'why': 'kill', 'tgt': gone_u, 'M': hay_n, 'n': 4, 'na': 2, 'g': 4000.0},
            {'e': 'fgrp', 'f': 'Fremen', 'act': 'end', 'why': 'gone', 'tgt': gone_u, 'M': hay_n, 'n': 4, 'g': 4020.0},
            {'e': 'odead', 'f': 'Smugglers', 'a': unrelated, 'tgt': vil(1291, 'Qalin', 'Smugglers'), 'oid': 99001, 'ci': 1, 'kl': army(1, 'F_Trooper', 'Fremen'), 'g': 4021.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='66' * 32)
        u_op = next(o for o in res['openings'] if o['target_id'] == 29645)
        self.assertIs(u_op['measures']['confirmed_removal'], True)
        self.assertEqual(u_op['measures']['killer_status'], 'unknown_multi_opponent')
        self.assertEqual(u_op['measures']['victim_order_id'], 36556)
        self.assertAlmostEqual(u_op['measures']['time_to_first_damage_s'], 2.0)

        h_op = next(o for o in res['openings'] if o['target_id'] == 1239 and o['actor'] == 'Harkonnen')
        self.assertTrue(h_op['measures']['neutral_observed'])
        self.assertTrue(h_op['measures']['returned_to_former_owner'])
        self.assertAlmostEqual(h_op['measures']['denial_duration_s'], 772.0)

        g_op = next(o for o in res['openings'] if o['target_id'] == 51376)
        self.assertEqual(g_op['measures']['confirmed_removal'], 'unknown')
        self.assertEqual(g_op['measures']['disappearance_kind'], 'fgrp_gone')

    def test_base_waves_count_departures_only(self):
        base = {'id': 1948, 'k': 'Carthag', 'o': 'Harkonnen'}
        def campaign(g, act, **fields):
            return dict(e='bcamp', f='Corrino', tgt=base, g=g, act=act, **fields)

        direct = dict(e='dact', f='Corrino', a=army(12, 'C_Elite', 'Corrino'),
                      k='ArmyFight', tgt=base, result='Success', g=50)
        staging = [campaign(10, 'state', ph=1, hp=100), campaign(20, 'phase', to=2),
                   campaign(21, 'bcp', life=39000, lifemax=40000)]
        for rows in (staging, [direct], [direct, dict(direct, g=51)]):
            op = cr.analyze(prep(*rows))['openings'][0]
            self.assertEqual(op['measures']['waves'], 0)
        rows = prep(*staging, campaign(40, 'wave'), direct, campaign(60, 'bcp', life=36000, lifemax=40000),
                    campaign(80, 'wave'))
        op = cr.analyze(rows)['openings'][0]
        self.assertEqual(op['measures']['waves'], 2)
        self.assertEqual(op['measures']['min_hp'], 90)
        self.assertEqual(op['measures']['wave_lines'], [4, 7])

    def test_base_kinds_preserve_campaign_health_and_direct_attacks(self):
        for faction, kind in [('Corrino', 'ImpBase'), ('Ecaz', 'Foliage'), ('Vernius', 'IxianCore'),
                              ('Fremen', 'ConquestBase_Fremen')]:
            with self.subTest(kind=kind):
                base = {'id': 1874, 'k': kind, 'o': faction}
                rows = prep(
                    {'e': 'bcamp', 'f': 'Harkonnen', 'act': 'bcp', 'tgt': base, 'life': 30000,
                     'lifemax': 40000, 'g': 100},
                    {'e': 'dact', 'f': 'Harkonnen', 'a': army(400, 'H_Elite', 'Harkonnen'),
                     'k': 'ArmyFight', 'tgt': base, 'result': 'Success', 'g': 110},
                )
                op, = cr.analyze(rows)['openings']
                self.assertEqual(op['target_type'], 'MainBase')
                self.assertEqual(op['outcome_class'], 'base_elim')
                self.assertEqual(op['measures']['min_hp'], 75)
                self.assertEqual(op['force_ids'], [400])

    def test_base_elimination_multi_contributor_dedup_and_ignore_kitend_hp(self):
        base = {'id': 1889, 'k': 'Arrakeen', 'o': 'Atreides', 'p': None, 'x': 520.0, 'y': 886.0}
        rows = prep(
            {'e': 'bcamp', 'f': 'Harkonnen', 'act': 'state', 'tgt': base, 'ph': 2, 'hp': 80, 'g': 2730.0},
            {'e': 'bcamp', 'f': 'Fremen', 'act': 'bcp', 'tgt': base, 'life': 20000, 'lifemax': 40000, 'g': 2800.0},
            {'e': 'bcamp', 'f': 'Fremen', 'act': 'kitend', 'tgt': base, 'hp': 2, 'g': 2810.0},  # army hp, NOT base life!
            {'e': 'dact', 'f': 'Smugglers', 'a': army(400, 'S_Demo', 'Smugglers'), 'k': 'ArmyFight', 'tgt': base, 'g': 2900.0},
            {'e': 'bcamp', 'f': 'Harkonnen', 'act': 'bcp', 'tgt': base, 'hp': 1, 'g': 2920.0},
            {'e': 'elim', 'f': 'Atreides', 'v': 'Destroyed', 'g': 2922.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='77' * 32)
        elims = [u for u in res['outcomes'] if u['transition_kind'] == 'elimination']
        self.assertEqual(len(elims), 1)
        self.assertEqual(elims[0]['contributors'], ['Fremen', 'Harkonnen', 'Smugglers'])
        self.assertIsNone(elims[0]['final_blow'])
        self.assertEqual(elims[0]['elimination_reason'], 'Destroyed')
        self.assertTrue(elims[0]['base_destroyed_confirmed'])

    def test_cf2_events_upgrade_intervals_and_confirm_building_and_death(self):
        v = vil(600, 'Cf2Vil', 'Fremen')
        b = {'id': 601, 'k': 'MissileBattery', 'o': 'Fremen', 'p': None, 'x': 10.0, 'y': 10.0}
        u = army(602, 'F_Trooper', 'Fremen')
        rows = prep(
            {'e': 'order', 'oid': 610, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'n': 5, 'ph': 5, 'tgt': v, 'g': 100.0},
            {'e': 'occ_state', 'oid': 610, 'f': 'Atreides', 'tgt': v, 'state': 'advancing', 'pr': 60, 'g': 140.0},
            {'e': 'owner_chg', 'tgt': v, 'prev': 'Fremen', 'cur': 'Atreides', 'g': 180.0},
            {'e': 'siege_done', 'oid': 610, 'f': 'Atreides', 'tgt': v, 'sa': 'Annex', 'g': 180.0},
            {'e': 'dact', 'f': 'Atreides', 'a': army(10, 'A_Demo', 'Atreides'), 'k': 'ArmyFight', 'tgt': b, 'r': 'Success', 'g': 110.0},
            {'e': 'dmg_agg', 'f': 'Atreides', 'src': army(10, 'A_Demo', 'Atreides'), 'tgt': b, 'dmg': 500, 'hp0': 100, 'hp1': 0, 'g': 120.0},
            {'e': 'bldg_dead', 'b': b, 'parent': v, 'o': 'Fremen', 'k': 'MissileBattery', 'src': army(10, 'A_Demo', 'Atreides'), 'g': 120.0},
            {'e': 'dact', 'f': 'Atreides', 'a': army(10, 'A_Demo', 'Atreides'), 'k': 'ArmyFight', 'tgt': u, 'r': 'Success', 'g': 125.0},
            {'e': 'death_cause', 'v': u, 'kl': army(10, 'A_Demo', 'Atreides'), 'cause': 'combat', 'g': 130.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='88' * 32)
        self.assertEqual(res['coverage_gaps']['cf2_outcome_events_absent'], [])
        an = next(o for o in res['openings'] if o['target_id'] == 600)
        self.assertTrue(an['measures']['transfer_interval']['exact'])
        bo = next(o for o in res['openings'] if o['target_id'] == 601)
        self.assertEqual(bo['measures']['outcome_state'], 'destroyed')
        self.assertEqual(bo['parent_structure']['id'], 600)
        uo = next(o for o in res['openings'] if o['target_id'] == 602)
        self.assertIs(uo['measures']['confirmed_removal'], True)
        self.assertEqual(uo['measures']['killer_status'], 'confirmed')

    def test_cf2_exact_live_rows_sown_sdone_edmg_edead_bdead_occ_dact_footalt(self):
        v = vil(700, 'LiveVil', 'Fremen')
        v_alt = vil(705, 'AltVil', 'Fremen')
        b_dest = {'id': 701, 'k': 'MissileBattery', 'o': 'Fremen', 'p': None, 'x': 10.0, 'y': 10.0}
        b_die_only = {'id': 702, 'k': 'Airfield', 'o': 'Fremen', 'p': None, 'x': 12.0, 'y': 10.0}
        u_killed = army(703, 'F_Trooper', 'Fremen')
        u_decay = army(704, 'F_Demo', 'Fremen')
        atk = army(20, 'A_Demo', 'Atreides')
        rows = prep(
            # Initial placement `sown` with init=True must NOT create a combat transfer
            {'e': 'sown', 's': v, 'o0': None, 'o1': 'Fremen', 'src': 'init', 'init': True, 'ab': False, 'g': 1.0},
            # Order + CF-2 `occ` (with pr%, occ/con IDs, dur, pwhy) + `sown` + `sdone`
            {'e': 'order', 'oid': 710, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'n': 4, 'ph': 5, 'tgt': v, 'g': 100.0},
            {'e': 'occ', 's': v, 'f': 'Atreides', 'rk': None, 'sa': 'Annex', 'st': 'paused', 'pwhy': 'contested',
             'pr%': 45, 'dur': 180, 'occ': [20, 21], 'con': [703], 'hb': False, 'g': 130.0},
            {'e': 'occ', 's': v, 'f': 'Atreides', 'rk': None, 'sa': 'Annex', 'st': 'advancing', 'pwhy': None,
             'pr%': 90, 'dur': 180, 'occ': [20, 21], 'con': [], 'hb': True, 'g': 160.0},
            {'e': 'sown', 's': v, 'o0': 'Fremen', 'o1': 'Atreides', 'src': 'siege', 'init': False, 'ab': False, 'g': 180.0},
            {'e': 'sdone', 's': v, 'f': 'Atreides', 'rk': None, 'sa': 'Annex', 'o0': 'Fremen', 'o1': 'Atreides', 'g': 180.0},
            # `dact` with `result` + `edmg` + `bdead` (`die` then `destroy` on 701; `die` ONLY on 702)
            {'e': 'dact', 'f': 'Atreides', 'a': atk, 'k': 'ArmyFight', 'tgt': b_dest, 'result': 'Success', 'g': 110.0},
            {'e': 'edmg', 'v': b_dest, 'src': atk, 'ak': 'Melee', 'n': 4, 'd': 500, 'hl': 0, 'l0': 500, 'l1': 0, 't0': 112, 't1': 119, 'why': 'death', 'g': 120.0},
            {'e': 'bdead', 'act': 'die', 'b': b_dest, 'bk': 'MissileBattery', 'uid': 9, 'psid': 700, 'pk': 'Village', 'pp': 'LiveVil', 'o': 'Fremen', 'cause': None, 'kl': None, 'g': 120.0},
            {'e': 'bdead', 'act': 'destroy', 'b': b_dest, 'bk': 'MissileBattery', 'uid': 9, 'psid': 700, 'pk': 'Village', 'pp': 'LiveVil', 'o': 'Fremen', 'cause': 'KilledBy', 'kl': atk, 'g': 120.0},
            {'e': 'dact', 'f': 'Atreides', 'a': atk, 'k': 'ArmyFight', 'tgt': b_die_only, 'result': 'Success', 'g': 121.0},
            {'e': 'bdead', 'act': 'die', 'b': b_die_only, 'bk': 'Airfield', 'uid': 11, 'psid': 700, 'pk': 'Village', 'pp': 'LiveVil', 'o': 'Fremen', 'cause': None, 'kl': None, 'g': 125.0},
            # `edmg` + `edead` (KilledBy with assists vs environmental Supply death)
            {'e': 'dact', 'f': 'Atreides', 'a': atk, 'k': 'ArmyFight', 'tgt': u_killed, 'result': 'Success', 'g': 125.0},
            {'e': 'edmg', 'v': u_killed, 'src': atk, 'ak': 'Melee', 'n': 3, 'd': 300, 'hl': 0, 'l0': 300, 'l1': 0, 't0': 127, 't1': 130, 'why': 'death', 'g': 130.0},
            {'e': 'edead', 'v': u_killed, 'cause': 'KilledBy', 'kl': atk, 'asst': 2, 'tdmg': 300, 'lasts': atk, 'g': 130.0},
            {'e': 'dact', 'f': 'Atreides', 'a': atk, 'k': 'ArmyFight', 'tgt': u_decay, 'result': 'Success', 'g': 131.0},
            {'e': 'edead', 'v': u_decay, 'cause': 'Supply', 'kl': None, 'asst': 0, 'tdmg': 0, 'lasts': None, 'g': 135.0},
            # `bcamp footalt` with explicit `sa` and `ok` (refused Pillage, then winning Liberate) + `sdone`
            {'e': 'bcamp', 'f': 'Atreides', 'vd': 50, 'act': 'footann', 'tf': 'Fremen', 'tgt': v_alt, 'r': 'MissingResources', 'g': 200.0},
            {'e': 'bcamp', 'f': 'Atreides', 'vd': 50, 'act': 'footalt', 'tf': 'Fremen', 'tgt': v_alt, 'sa': 'Pillage', 'ok': False, 'r': 'Invalid', 'g': 200.1},
            {'e': 'bcamp', 'f': 'Atreides', 'vd': 50, 'act': 'footalt', 'tf': 'Fremen', 'tgt': v_alt, 'sa': 'Liberate', 'ok': True, 'r': 'Success', 'g': 200.2},
            {'e': 'sdone', 's': v_alt, 'f': 'Atreides', 'rk': None, 'sa': 'Liberate', 'o0': 'Fremen', 'o1': None, 'g': 300.0},
        )
        res = cr.analyze(rows, session=1, source_sha256='99' * 32)
        self.assertEqual(res['coverage_gaps']['cf2_outcome_events_absent'], [])
        self.assertEqual(res['coverage_gaps']['dact_owned_without_result'], 0)
        self.assertEqual(res['coverage_gaps']['fallback_action_omitted'], 0)

        # Annex opening: `occ` populated max_pr=90, contested, force_ids=[20, 21], exact `sown` transfer
        an = next(o for o in res['openings'] if o['target_id'] == 700)
        self.assertTrue(an['measures']['owner_became_actor'])
        self.assertTrue(an['measures']['transfer_interval']['exact'])
        self.assertEqual(an['measures']['max_pr'], 90.0)
        self.assertTrue(an['measures']['contested_observed'])
        self.assertEqual(an['force_ids'], [20, 21])
        self.assertEqual(an['attempts'][0]['occ_states'][0]['pwhy'], 'contested')
        self.assertEqual(an['attempts'][0]['occ_states'][0]['dur'], 180)

        # Building 701 (`die` + `destroy`): confirmed destroyed with parent LiveVil (#700)
        b1 = next(o for o in res['openings'] if o['target_id'] == 701)
        self.assertEqual(b1['measures']['outcome_state'], 'destroyed')
        self.assertEqual(b1['parent_structure'], {'id': 700, 'name': 'LiveVil', 'kind': 'Village'})

        # Building 702 (`die` only): NOT claimed destroyed (could be demolition/deficit/cleanup)
        b2 = next(o for o in res['openings'] if o['target_id'] == 702)
        self.assertEqual(b2['measures']['outcome_state'], 'removed_unconfirmed')
        self.assertEqual(b2['parent_structure'], {'id': 700, 'name': 'LiveVil', 'kind': 'Village'})

        # Unit 703 (`edead` KilledBy) vs Unit 704 (`edead` Supply)
        u1 = next(o for o in res['openings'] if o['target_id'] == 703)
        self.assertIs(u1['measures']['confirmed_removal'], True)
        self.assertEqual(u1['measures']['killer_status'], 'confirmed')
        self.assertEqual(u1['measures']['death_assists'], 2)
        self.assertFalse(u1['measures']['odead_partial_coverage'])
        self.assertAlmostEqual(u1['measures']['time_to_first_damage_s'], 2.0)

        u2 = next(o for o in res['openings'] if o['target_id'] == 704)
        self.assertIs(u2['measures']['confirmed_removal'], True)
        self.assertEqual(u2['measures']['killer_status'], 'cause:Supply')
        self.assertEqual(u2['measures']['death_cause'], 'Supply')

        # `footalt` with explicit `sa='Liberate'`, `ok=True` + `sdone` confirms liberation
        alt_op = next(o for o in res['openings'] if o['target_id'] == 705)
        self.assertFalse(alt_op['measures']['fallback_action_omitted'])
        self.assertTrue(alt_op['measures']['neutral_observed'])
        self.assertEqual(alt_op['objective'], 'Liberate')


class WiringAndAggregationTests(unittest.TestCase):
    def test_strategyreview_and_logfeedback_attach_combat_and_keep_health_split(self):
        v = vil(953, 'Gur-nun', 'Fremen')
        v_s = vil(954, 'SideVil', 'Smugglers')
        v_h = vil(954, 'SideVil', 'Harkonnen')
        rows = race_rows(100.0) + [
            {'e': 'order', 'oid': 17749, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'n': 12, 'ph': 5, 'tgt': v, 'g': 110.0},
            # Non-leader opponent capture (Harkonnen takes Smugglers village) must appear in confirmed_effects!
            {'e': 'order', 'oid': 18000, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'n': 5, 'ph': 5, 'tgt': v_s, 'g': 120.0},
            {'e': 'sfire', 'f': 'Atreides', 'tgt': v, 'mb': False, 'cv': 0, 'n': 12, 'dn': 0, 'pr': 89, 'oc': 12, 'od': True, 'ct': False, 'g': 130.0},
            {'e': 'dstat', 'f': 'Atreides', 'to': 'Fremen', 'st0': 'War', 'st1': 'Peace', 'g': 131.0},
            {'e': 'end', 'oid': 17749, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 12, 'ph': 5, 'tgt': v, 'g': 131.0},
            {'e': 'stop', 'src': 'AIOrders.onEvent', 'oid': 17749, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 12, 'ph': 5, 'tgt': v, 'g': 131.0},
            {'e': 'end', 'oid': 18000, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Success', 'n': 5, 'ph': 5, 'tgt': v_h, 'g': 150.0},
            win(200.0, 'Atreides', blk=0),
        ]
        events = [dict(r, t=r['g'], _line=i) for i, r in enumerate(rows, 1)]
        report = logfeedback.analyze(events)
        self.assertIn(f'.c{cr.VERSION}', sr.ANALYZER_VERSION)
        self.assertTrue(report['strategy']['available'])
        self.assertIn('combat', report['strategy'])
        self.assertEqual(report['strategy']['combat']['lead_incidents']['Atreides']['incident_kind'], 'diplomatic_truce_cancel')
        # Confirmed effects include non-leader opponent Smugglers -> Harkonnen transfer
        self.assertTrue(any(u['from_owner'] == 'Smugglers' and u['to_owner'] == 'Harkonnen'
                            for u in report['strategy']['combat']['confirmed_effects']))
        # Strict JSON serialization + zero health findings added
        json.dumps(report, allow_nan=False)
        self.assertFalse(logfeedback.failed_validation(report))
        text = logfeedback.format_feedback(report)
        self.assertIn('Combat lead Atreides [diplomatic_truce_cancel]', text)
        self.assertIn('Combat coverage gaps', text)

    def test_strategyagg_groups_by_eligible_matches_independent_maps_and_opening_type(self):
        v = vil(953, 'Gur-nun', 'Fremen')
        def make_rev(sha, seed, extra_sfire=1):
            base = race_rows(10.0) + [
                {'e': 'order', 'oid': 10, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'n': 10, 'ph': 5, 'tgt': v, 'g': 20.0},
            ]
            # Repeat sfire many times in match 2 to prove repeated log lines NEVER inflate priority or counts
            for i in range(extra_sfire):
                base.append({'e': 'sfire', 'f': 'Atreides', 'tgt': v, 'mb': False, 'cv': 0, 'n': 10, 'dn': 1, 'pr': 50, 'oc': 8, 'od': True, 'ct': True, 'g': 25.0 + i})
            base += [
                {'e': 'sinc', 'f': 'Atreides', 'tgt': v, 'raw': 30, 'fc': 40, 'n': 4, 'g': 80.0},
                {'e': 'end', 'oid': 10, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 4, 'ph': 5, 'tgt': v, 'g': 80.0},
                {'e': 'stop', 'src': 'AIUnits.unitMicroManagement', 'rc': 'sinc', 'oid': 10, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 4, 'ph': 5, 'tgt': v, 'g': 80.0},
                win(100.0, 'Atreides', blk=0),
            ]
            launch = {'setup': {'seed': seed}} if seed is not None else None
            return sr.review(prep(*base), session=1, source_sha256=sha, launch=launch)

        r1 = make_rev('a' * 64, seed=101, extra_sfire=1)
        r2 = make_rev('b' * 64, seed=202, extra_sfire=40)
        r3 = make_rev('c' * 64, seed=202, extra_sfire=1)  # same map seed as r2!
        r4 = make_rev('d' * 64, seed=None, extra_sfire=1)  # unknown map seed

        groups = strategyagg.aggregate_combat([r1, r2, r2, r3, r4])  # duplicate r2 must be deduped!
        g = next(x for x in groups if x['key'] == {'faction': 'Atreides', 'opening_type': 'liberate_hostile'})
        self.assertEqual(g['eligible_matches'], 4)
        self.assertEqual(g['matches_with_opening'], 4)
        self.assertEqual(g['independent_maps'], 2)       # seeds 101 and 202 only
        self.assertEqual(g['unknown_map_matches'], 1)    # r4 kept separate
        self.assertEqual(g['openings'], 4)               # 1 opening per match, NOT inflated by 40 sfire lines
        inc = g['incidents'][0]
        self.assertEqual(inc['incident_kind'], 'sinc_retreat_hostile')
        self.assertEqual(inc['affected_matches'], 4)
        self.assertEqual(inc['independent_maps'], 2)
        self.assertEqual(inc['distinct_openings'], 4)
        self.assertTrue(strategyagg.format_combat_aggregate(groups))


class ModPostMatchReviewTests(unittest.TestCase):
    def test_review_fresh_match_rejects_stale_and_reviews_once_per_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log_path = root / 'game.log'
            seen = set()
            now_ns = time.time_ns()

            # 1. Missing log rejected
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                r = mod.review_fresh_match(log_path, None, now_ns, reviewed=seen)
            self.assertEqual((r['status'], r['reason']), ('rejected', 'missing'))

            # 2. Unchanged log rejected
            log_path.write_text('AIMOD {e : snap, f : Fremen, armies : 1, structs : 1, g : 10, t : 10}\n', encoding='utf-8')
            old_sha = mod.sha256(log_path)
            with contextlib.redirect_stdout(buf):
                r = mod.review_fresh_match(log_path, old_sha, now_ns, reviewed=seen)
            self.assertEqual((r['status'], r['reason']), ('rejected', 'unchanged'))

            # 3. Backdated stale mtime rejected even when prev_sha is None
            stale_s = time.time() - 300
            os.utime(log_path, (stale_s, stale_s))
            with contextlib.redirect_stdout(buf):
                r = mod.review_fresh_match(log_path, None, time.time_ns(), reviewed=seen)
            self.assertEqual((r['status'], r['reason']), ('rejected', 'stale_mtime'))

            # 4. Fresh log reviewed once, then reused/skipped on second call for same archive hash
            log_path.write_text('AIMOD {e : snap, f : Fremen, armies : 2, structs : 1, g : 20, t : 20}\n', encoding='utf-8')
            with patch.object(mod, 'GAME', root), \
                    patch.object(mod, 'cmd_log', return_value=([], {'archive': 'x.log', 'strategy': {'available': True}})) as cl:
                first = mod.review_fresh_match(log_path, old_sha, time.time_ns() - 1_000_000_000, reviewed=seen)
                second = mod.review_fresh_match(log_path, old_sha, time.time_ns() - 1_000_000_000, reviewed=seen)
            self.assertEqual(first['status'], 'reviewed')
            self.assertEqual(second['status'], 'already_reviewed')
            self.assertTrue(second['reused'])
            cl.assert_called_once()

    def test_run_match_preserves_exit_status_when_review_runs_or_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = MagicMock()
            proc.stdout = ['end: timeout\n']
            proc.wait.return_value = 4
            with patch.object(mod, 'GAME', root), \
                    patch.object(mod, 'launch_check'), \
                    patch.object(mod, 'load_state', return_value={}), \
                    patch.object(mod, 'save_state'), \
                    patch.object(mod.subprocess, 'Popen', return_value=proc), \
                    patch.object(mod, 'review_fresh_match', side_effect=RuntimeError('review boom')) as rfm, \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    mod.run_match(1)
            self.assertEqual(cm.exception.code, 4)
            rfm.assert_called_once()


class PreselectorOpeningsTests(unittest.TestCase):
    def test_skip_evidence_links_the_actual_army_on_another_order(self):
        opening = {'e': 'open', 'f': 'Smugglers', 'seq': 1, 'trg': 'init', 'n': 2, 'nr': 2, 'nc': 0,
                   'pw': 240000, 'hp': 95, 'sup': 95, 'ms': 90, 'a': '[11,12]', 'g': 100,
                   'tgts': [{'id': 911, 'cls': 'vil', 'o': 'Harkonnen', 'd': 130, 'war': True,
                             'cba': True, 'wrk': True, 'en': 0, 'mil': 40000, 'tur': 0}]}
        order = {'e': 'order', 'f': 'Smugglers', 'type': 'Military', 'sa': 'Pillage', 'g': 104,
                 'oid': 45, 'arm': '99/11/-|12/34/-', 'tgt': vil(999, 'N1', None)}
        def episode_for(row, nc=0):
            res = cr.analyze(prep(dict(opening, nc=nc), row, win(400)))
            return res['observed_openings'][0]

        episode = episode_for(order)
        self.assertEqual(episode['reason'], 'force_committed_elsewhere:order:Pillage')
        self.assertIn(2, episode['source_lines'])
        for other in (dict(order, arm='99/11/-'), dict(order, oid=None)):
            self.assertNotIn('force_committed_elsewhere', episode_for(other, nc=2)['reason'])

    def test_pre_cf4_log_marks_open_absent_without_false_misses(self):
        v = vil(1100, 'Plain', 'Harkonnen')
        rows = prep(
            {'e': 'order', 'oid': 1, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'n': 4, 'ph': 2, 'tgt': v, 'g': 50.0},
            win(200.0),
        )
        res = cr.analyze(rows, session=1, source_sha256='01' * 32)
        self.assertGreaterEqual(cr.VERSION, 3)
        self.assertIn(f'.c{cr.VERSION}', sr.ANALYZER_VERSION)
        self.assertTrue(res['coverage_gaps']['preselector_open_absent'])
        self.assertEqual(res['observed_openings'], [])
        self.assertEqual(res['probable_misses'], [])

    def test_selectors_ai_off_and_force_committed_elsewhere(self):
        rows = prep(
            # 1) Raid start acts on neutral village 910
            {'e': 'open', 'f': 'Smugglers', 'seq': 1, 'trg': 'init', 'n': 3, 'np': 0, 'nr': 3, 'nc': 0,
             'pw': 240000, 'hp': 95, 'sup': 95, 'ms': 90, 'x': 100, 'y': 100, 'a': [11, 12, 13],
             'nt': 1, 'sk': 0, 'tgts': [{'id': 910, 'cls': 'vil', 'k': 'Village', 'p': 'N1', 'ps': -1, 'o': None,
                                         'd': 130, 'war': False, 'tru': False, 'cba': True, 'occ': False,
                                         'fire': False, 'wrk': True, 'en': 0, 'mil': 40000, 'tur': 0, 'vh': 0, 'role': 'both'}],
             'g': 100.0},
            {'e': 'raid', 'f': 'Smugglers', 'act': 'start', 'tgt': vil(910, 'N1', None), 'g': 104.0},
            # 2) Same actors [11, 12, 13] committed elsewhere via dact on another target 999 -> justified_skip
            {'e': 'open', 'f': 'Smugglers', 'seq': 2, 'trg': 'chg', 'n': 3, 'np': 0, 'nr': 3, 'nc': 0,
             'pw': 240000, 'hp': 95, 'sup': 95, 'ms': 90, 'x': 100, 'y': 100, 'a': [11, 12, 13],
             'nt': 1, 'sk': 0, 'tgts': [{'id': 911, 'cls': 'vil', 'k': 'Village', 'p': 'V2', 'ps': -1, 'o': 'Harkonnen',
                                         'd': 130, 'war': True, 'tru': False, 'cba': True, 'occ': False,
                                         'fire': False, 'wrk': True, 'en': 0, 'mil': 40000, 'tur': 0, 'vh': 0, 'role': 'both'}],
             'g': 200.0},
            {'e': 'dact', 'f': 'Smugglers', 'k': 'ArmyFight', 'a': army(11, 'S_Trooper', 'Smugglers'),
             'tgt': army(999, 'H_Trooper', 'Harkonnen'), 'result': 'Success', 'g': 205.0},
            # 3) Opening during AI-off -> coverage_gap, NEVER probable_miss
            {'e': 'open', 'f': 'Smugglers', 'seq': 3, 'trg': 'chg', 'n': 3, 'np': 0, 'nr': 3, 'nc': 0,
             'pw': 240000, 'hp': 95, 'sup': 95, 'ms': 90, 'x': 100, 'y': 100, 'a': [11, 12, 13],
             'nt': 1, 'sk': 0, 'tgts': [{'id': 912, 'cls': 'vil', 'k': 'Village', 'p': 'V3', 'ps': -1, 'o': 'Harkonnen',
                                         'd': 130, 'war': True, 'tru': False, 'cba': True, 'occ': False,
                                         'fire': False, 'wrk': True, 'en': 0, 'mil': 40000, 'tur': 0, 'vh': 0, 'role': 'both'}],
             'g': 300.0},
            win(400.0),
        )
        res = cr.analyze(rows, session=1, source_sha256='02' * 32, ai_off=(('Smugglers', 295.0, 340.0),))
        by_tid = {ep['target_id']: ep for ep in res['observed_openings']}
        self.assertEqual(by_tid[910]['classification'], 'acted')
        self.assertEqual(by_tid[911]['classification'], 'justified_skip')
        self.assertIn('force_committed_elsewhere', by_tid[911]['reason'])
        self.assertEqual(by_tid[912]['classification'], 'coverage_gap')
        self.assertIn('ai_off', by_tid[912]['reason'])
        self.assertEqual(res['probable_misses'], [])

    def test_annex_gauge_busy_other_preferred_and_pannex_success(self):
        rows = prep(
            # 1) Neutral village 920 skipped because Annexation gauge is busy on another village (raid:annexwait)
            {'e': 'raid', 'f': 'Fremen', 'act': 'refuse', 'why': 'annexwait', 'st': 10.0, 'g': 95.0},
            {'e': 'open', 'f': 'Fremen', 'seq': 1, 'trg': 'init', 'n': 5, 'np': 0, 'nr': 5, 'nc': 0, 'au': 120,
             'pw': 200000, 'hp': 100, 'sup': 100, 'ms': 100, 'x': 100, 'y': 100, 'a': [1, 2, 3, 4, 5],
             'nt': 1, 'sk': 0, 'tgts': [{'id': 920, 'cls': 'vil', 'k': 'Village', 'p': 'Qadlon', 'ps': -1, 'o': None,
                                         'd': 180, 'war': False, 'tru': False, 'cba': True, 'occ': False,
                                         'fire': False, 'wrk': True, 'en': 0, 'mil': 48000, 'tur': 0, 'vh': 100, 'role': 'val'}],
             'g': 100.0},
            # 2) Neutral village 921 skipped because ascore preferred another village 999 while affordable
            {'e': 'ascore', 'f': 'Fremen', 'tgt': vil(999, 'BetterVil', None), 's': 110.0, 'c': 90.0, 'cmin': 90.0, 'g': 205.0},
            {'e': 'open', 'f': 'Fremen', 'seq': 2, 'trg': 'chg', 'n': 5, 'np': 0, 'nr': 5, 'nc': 0, 'au': 200,
             'pw': 200000, 'hp': 100, 'sup': 100, 'ms': 100, 'x': 100, 'y': 100, 'a': [1, 2, 3, 4, 5],
             'nt': 1, 'sk': 0, 'tgts': [{'id': 921, 'cls': 'vil', 'k': 'Village', 'p': 'AltVil', 'ps': -1, 'o': None,
                                         'd': 180, 'war': False, 'tru': False, 'cba': True, 'occ': False,
                                         'fire': False, 'wrk': True, 'en': 0, 'mil': 48000, 'tur': 0, 'vh': 0, 'role': 'val'}],
             'g': 200.0},
            # 3) Neutral village 922 acted via pannex r=Success
            {'e': 'open', 'f': 'Atreides', 'seq': 1, 'trg': 'init', 'n': 5, 'np': 0, 'nr': 5, 'nc': 0, 'au': 200,
             'pw': 200000, 'hp': 100, 'sup': 100, 'ms': 100, 'x': 100, 'y': 100, 'a': [21, 22, 23, 24, 25],
             'nt': 1, 'sk': 0, 'tgts': [{'id': 922, 'cls': 'vil', 'k': 'Village', 'p': 'Aynha', 'ps': -1, 'o': None,
                                         'd': 180, 'war': False, 'tru': False, 'cba': True, 'occ': False,
                                         'fire': False, 'wrk': True, 'en': 0, 'mil': 48000, 'tur': 0, 'vh': 0, 'role': 'val'}],
             'g': 300.0},
            {'e': 'pannex', 'f': 'Atreides', 'tgt': vil(922, 'Aynha', None), 'r': 'Success', 'g': 305.0},
            # 4) Exposed rival village 923 during raid:annexwait STILL reports probable_miss (neutral-only skips never mask rival openings!)
            {'e': 'raid', 'f': 'Fremen', 'act': 'refuse', 'why': 'annexwait', 'st': 10.0, 'g': 395.0},
            {'e': 'open', 'f': 'Fremen', 'seq': 3, 'trg': 'chg', 'n': 5, 'np': 0, 'nr': 5, 'nc': 0, 'au': 20,
             'pw': 300000, 'hp': 100, 'sup': 100, 'ms': 100, 'x': 100, 'y': 100, 'a': [1, 2, 3, 4, 5],
             'nt': 1, 'sk': 0, 'tgts': [{'id': 923, 'cls': 'vil', 'k': 'Village', 'p': 'EnemyOpen', 'ps': -1, 'o': 'Harkonnen',
                                         'd': 120, 'war': True, 'tru': False, 'cba': True, 'occ': False,
                                         'fire': False, 'wrk': True, 'en': 0, 'mil': 40000, 'tur': 0, 'vh': 100, 'role': 'both'}],
             'g': 400.0},
            win(550.0),
        )
        res = cr.analyze(rows, session=1, source_sha256='03' * 32)
        by_tid = {ep['target_id']: ep for ep in res['observed_openings']}
        self.assertEqual(by_tid[920]['classification'], 'justified_skip')
        self.assertIn('annex_gauge_busy', by_tid[920]['reason'])
        self.assertEqual((by_tid[921]['classification'], by_tid[921]['reason']), ('justified_skip', 'annex_other_preferred'))
        self.assertEqual((by_tid[922]['classification'], by_tid[922]['reason']), ('acted', 'pannex'))
        self.assertEqual(by_tid[923]['classification'], 'probable_miss')
        self.assertEqual([ep['target_id'] for ep in res['probable_misses']], [923])


class FreshVsCachedParityTests(unittest.TestCase):
    @staticmethod
    def _norm(obj):
        return json.loads(json.dumps(obj, allow_nan=False))

    @staticmethod
    def _two_match_rows():
        d_lib_f = vil(2001, 'DonorLib', 'Fremen')
        d_lib_n = vil(2001, 'DonorLib', None)
        d_ann_f = vil(2002, 'DonorAtrAnnex', 'Fremen')
        d_ann_a = vil(2002, 'DonorAtrAnnex', 'Atreides')
        donor_rows = prep(*(race_rows(100.0) + [
            {'e': 'order', 'oid': 2001, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'n': 10, 'ph': 2, 'tgt': d_lib_f, 'g': 110.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': d_lib_f, 'mb': False, 'cv': 0, 'n': 10, 'dn': 0, 'pr': 96,
             'oc': 10, 'od': True, 'ct': False, 'g': 140.0},
            {'e': 'end', 'oid': 2001, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'why': 'Success', 'n': 10, 'ph': 5, 'tgt': d_lib_n, 'g': 150.0},
            {'e': 'order', 'oid': 2002, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'n': 8, 'ph': 2, 'tgt': d_ann_f, 'g': 160.0},
            {'e': 'sfire', 'f': 'Atreides', 'tgt': d_ann_f, 'mb': False, 'cv': 0, 'n': 8, 'dn': 0, 'pr': 99,
             'oc': 8, 'od': True, 'ct': False, 'g': 190.0},
            {'e': 'end', 'oid': 2002, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'why': 'Success', 'n': 8, 'ph': 5, 'tgt': d_ann_a, 'g': 200.0},
            win(250.0, 'Atreides', blk=0),
        ]))

        same_f = vil(3001, 'SameMatchAnnex', 'Fremen')
        same_a = vil(3001, 'SameMatchAnnex', 'Atreides')
        atr_fail = vil(3002, 'AtrAnnexFail', 'Fremen')
        hark_lead = vil(3003, 'Run-riyah', 'Smugglers')
        hark_sub = vil(3004, 'LowerPrVil', 'Smugglers')
        target_rows = prep(*(race_rows(100.0) + [
            # Atreides: same-match Annex success + Annex incident -> same-match takes precedence over DonorAtrAnnex
            {'e': 'order', 'oid': 3001, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'n': 7, 'ph': 2, 'tgt': same_f, 'g': 110.0},
            {'e': 'sfire', 'f': 'Atreides', 'tgt': same_f, 'mb': False, 'cv': 0, 'n': 7, 'dn': 0, 'pr': 95,
             'oc': 7, 'od': True, 'ct': False, 'g': 140.0},
            {'e': 'end', 'oid': 3001, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'why': 'Success', 'n': 7, 'ph': 5, 'tgt': same_a, 'g': 150.0},
            {'e': 'order', 'oid': 3002, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'n': 6, 'ph': 2, 'tgt': atr_fail, 'g': 160.0},
            {'e': 'sfire', 'f': 'Atreides', 'tgt': atr_fail, 'mb': False, 'cv': 0, 'n': 6, 'dn': 2, 'pr': 62,
             'oc': 5, 'od': True, 'ct': True, 'g': 185.0},
            {'e': 'sinc', 'f': 'Atreides', 'tgt': atr_fail, 'raw': 20, 'fc': 25, 'n': 4, 'g': 190.0},
            {'e': 'end', 'oid': 3002, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'why': 'Cancel', 'n': 4, 'ph': 5, 'tgt': atr_fail, 'g': 190.0},
            {'e': 'stop', 'src': 'AIUnits.unitMicroManagement', 'rc': 'sinc', 'oid': 3002, 'f': 'Atreides',
             'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Cancel', 'n': 4, 'ph': 5,
             'tgt': atr_fail, 'g': 190.0},
            # Harkonnen: no same-match Liberate success -> lead falls back to cross-match DonorLib; second stays unattached
            {'e': 'order', 'oid': 3003, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'n': 9, 'ph': 2, 'tgt': hark_lead, 'g': 200.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': hark_lead, 'mb': False, 'cv': 0, 'n': 9, 'dn': 2, 'pr': 78,
             'oc': 8, 'od': True, 'ct': True, 'g': 230.0},
            {'e': 'sinc', 'f': 'Harkonnen', 'tgt': hark_lead, 'raw': 18, 'fc': 24, 'n': 5, 'g': 235.0},
            {'e': 'end', 'oid': 3003, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'why': 'Cancel', 'n': 5, 'ph': 5, 'tgt': hark_lead, 'g': 235.0},
            {'e': 'stop', 'src': 'AIUnits.unitMicroManagement', 'rc': 'sinc', 'oid': 3003, 'f': 'Harkonnen',
             'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 5, 'ph': 5,
             'tgt': hark_lead, 'g': 235.0},
            {'e': 'order', 'oid': 3004, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'n': 6, 'ph': 2, 'tgt': hark_sub, 'g': 240.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': hark_sub, 'mb': False, 'cv': 0, 'n': 6, 'dn': 1, 'pr': 25,
             'oc': 5, 'od': True, 'ct': True, 'g': 255.0},
            {'e': 'sinc', 'f': 'Harkonnen', 'tgt': hark_sub, 'raw': 15, 'fc': 20, 'n': 4, 'g': 260.0},
            {'e': 'end', 'oid': 3004, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'why': 'Cancel', 'n': 4, 'ph': 5, 'tgt': hark_sub, 'g': 260.0},
            {'e': 'stop', 'src': 'AIUnits.unitMicroManagement', 'rc': 'sinc', 'oid': 3004, 'f': 'Harkonnen',
             'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 4, 'ph': 5,
             'tgt': hark_sub, 'g': 260.0},
            # Fremen & Smugglers have no incidents (empty factions preserved in both views)
            win(320.0, 'Atreides', blk=0),
        ]))
        return donor_rows, target_rows

    def test_fresh_and_cached_combat_results_match_and_cache_omits_cross_match(self):
        self.assertGreaterEqual(cr.VERSION, 6)
        self.assertIn(f'.c{cr.VERSION}', sr.ANALYZER_VERSION)

        donor_rows, target_rows = self._two_match_rows()
        sha_donor = 'a1' * 32
        sha_target = 'b2' * 32

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            # The previous combat reader's cached conclusions must be excluded.
            old_ver = sr.ANALYZER_VERSION.replace(f'.c{cr.VERSION}', f'.c{cr.VERSION - 1}')
            old_path = cache_dir / f'{sha_target[:16]}-s1-v{old_ver}.json'
            old_path.write_text(json.dumps({
                'analyzer_version': old_ver,
                'source_sha256': sha_target,
                'session': 1,
                'combat': {'stale': True},
            }), encoding='utf-8')
            self.assertEqual(sr.load_cached(cache_dir), {})

            # Fix the available cross-match comparison donor in cache first
            sr.cached_review(donor_rows, sha_donor, 1, cache_dir)
            self.assertTrue(sr.cache_file(cache_dir, sha_donor, 1).is_file())

            # Fresh read: analyzes, writes cache payload without cross-match comparisons, then attaches comparisons
            fresh = sr.cached_review(target_rows, sha_target, 1, cache_dir)
            target_cache = sr.cache_file(cache_dir, sha_target, 1)
            self.assertTrue(target_cache.is_file())

            # Stored cache payload must NOT persist other-match comparisons
            stored = json.loads(target_cache.read_text(encoding='utf-8'))
            self.assertIsNone(stored['comparison'])
            stored_combat = stored['combat']
            self.assertEqual(stored_combat['incidents_by_faction']['Fremen'], [])
            self.assertIsNone(stored_combat['lead_incidents']['Fremen'])
            self.assertEqual(stored_combat['incidents_by_faction']['Smugglers'], [])
            self.assertIsNone(stored_combat['lead_incidents']['Smugglers'])
            self.assertIsNone(stored_combat['incidents_by_faction']['Harkonnen'][0]['comparable_success'])
            self.assertIsNone(stored_combat['lead_incidents']['Harkonnen']['comparable_success'])
            self.assertEqual(
                stored_combat['incidents_by_faction']['Atreides'][0]['comparable_success']['archive_hash'],
                sha_target,
            )
            for incs in stored_combat['incidents_by_faction'].values():
                for inc in incs:
                    comp = inc.get('comparable_success')
                    self.assertFalse(bool(comp and comp.get('cross_match')))
            for inc in stored_combat['lead_incidents'].values():
                comp = inc.get('comparable_success') if inc else None
                self.assertFalse(bool(comp and comp.get('cross_match')))

            # Cached read: force JSON reload path (fail if review() is called) with the same fixed donor in cache
            with patch.object(sr, 'review', side_effect=AssertionError('cached_review should reload cache')):
                cached = sr.cached_review(target_rows, sha_target, 1, cache_dir)

        # Entire normalized combat result must match between fresh and cached paths (by value, not identity)
        self.assertEqual(self._norm(fresh['combat']), self._norm(cached['combat']))

        for label, combat in (('fresh', fresh['combat']), ('cached', cached['combat'])):
            with self.subTest(path=label):
                # (a) No incident: empty factions preserved in both public views
                for fac in ('Fremen', 'Smugglers'):
                    self.assertEqual(combat['incidents_by_faction'][fac], [])
                    self.assertIsNone(combat['lead_incidents'][fac])

                # (b) Same-match success takes precedence over cross-match donor
                atr_ranked = combat['incidents_by_faction']['Atreides'][0]
                atr_lead = combat['lead_incidents']['Atreides']
                self.assertEqual(atr_lead, atr_ranked)
                self.assertEqual(atr_ranked['comparable_success']['archive_hash'], sha_target)
                self.assertEqual(atr_ranked['comparable_success']['target_name'], 'SameMatchAnnex')
                self.assertFalse(bool(atr_ranked['comparable_success'].get('cross_match')))

                # (c) Cross-match fallback updates both authoritative ranked list and lead view consistently
                hark_list = combat['incidents_by_faction']['Harkonnen']
                self.assertEqual(len(hark_list), 2)
                hark_ranked = hark_list[0]
                hark_lead = combat['lead_incidents']['Harkonnen']
                self.assertEqual(hark_lead, hark_ranked)
                self.assertEqual(hark_ranked['ids']['target_name'], 'Run-riyah')
                self.assertEqual(hark_ranked['comparable_success']['archive_hash'], sha_donor)
                self.assertEqual(hark_ranked['comparable_success']['target_name'], 'DonorLib')
                self.assertEqual(hark_ranked['comparable_success']['cross_match'], True)
                self.assertEqual(hark_ranked['what_first_differed'], hark_ranked['comparable_success']['what_first_differed'])
                self.assertNotIn('_metrics', hark_ranked)
                self.assertIn('opposition: incident contested vs success uncontested', hark_ranked['what_first_differed'])
                self.assertIn('end_members: incident 5 vs success 10', hark_ranked['what_first_differed'])
                self.assertIn('progress: incident max_pr 78% vs success max_pr 96%', hark_ranked['what_first_differed'])
                # Non-lead incident stays without a cross-match comparison
                self.assertEqual(hark_list[1]['ids']['target_name'], 'LowerPrVil')
                self.assertIsNone(hark_list[1]['comparable_success'])

    def test_attach_cross_match_rebuilds_leads_from_authoritative_ranked_list_after_json_roundtrip(self):
        donor_rows, target_rows = self._two_match_rows()
        sha_donor = 'a1' * 32
        sha_target = 'b2' * 32
        donor_rev = sr.review(donor_rows, 1, sha_donor)
        raw_combat = cr.analyze(target_rows, session=1, source_sha256=sha_target, factions=list(FACS))

        # Force JSON round trip (splits lead_incidents and incidents_by_faction into distinct dicts)
        reloaded = self._norm(raw_combat)
        reloaded['lead_incidents'] = {'Harkonnen': {'stale': True}}

        # Even with no other reviews, lead_incidents is derived from authoritative incidents_by_faction
        cr.attach_cross_match_comparisons(reloaded, [])
        self.assertEqual(list(reloaded['lead_incidents'].keys()), list(FACS))
        self.assertIsNone(reloaded['lead_incidents']['Fremen'])
        self.assertIsNone(reloaded['lead_incidents']['Smugglers'])
        self.assertEqual(reloaded['lead_incidents']['Atreides'], reloaded['incidents_by_faction']['Atreides'][0])
        self.assertEqual(reloaded['lead_incidents']['Harkonnen'], reloaded['incidents_by_faction']['Harkonnen'][0])
        self.assertIsNone(reloaded['incidents_by_faction']['Harkonnen'][0]['comparable_success'])

        # With fixed donor review, fresh vs JSON-reloaded produce identical normalized combat results
        fresh_attached = cr.attach_cross_match_comparisons(raw_combat, [donor_rev])
        cached_attached = cr.attach_cross_match_comparisons(reloaded, [donor_rev])
        self.assertEqual(self._norm(fresh_attached), self._norm(cached_attached))
        self.assertEqual(
            cached_attached['incidents_by_faction']['Harkonnen'][0]['comparable_success']['target_name'],
            'DonorLib',
        )
        self.assertEqual(
            cached_attached['lead_incidents']['Harkonnen'],
            cached_attached['incidents_by_faction']['Harkonnen'][0],
        )


class CrossMatchDiffEvidenceTests(unittest.TestCase):
    @staticmethod
    def _norm(obj):
        return json.loads(json.dumps(obj, allow_nan=False))

    @staticmethod
    def _equal_release_rows():
        d_f = vil(4001, 'DonorRelLib', 'Fremen')
        d_n = vil(4001, 'DonorRelLib', None)
        donor_rows = prep(*(race_rows(100.0) + [
            {'e': 'order', 'oid': 4001, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'n': 10, 'ph': 2, 'tgt': d_f, 'g': 110.0},
            {'e': 'release', 'f': 'Harkonnen', 'tgt': d_f, 'sa': 'Liberate', 'n': 2, 'of': 10, 'pr': 45, 'g': 125.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': d_f, 'mb': False, 'cv': 0, 'n': 8, 'dn': 0, 'pr': 96,
             'oc': 8, 'od': True, 'ct': False, 'g': 140.0},
            {'e': 'end', 'oid': 4001, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'why': 'Success', 'n': 8, 'ph': 5, 'tgt': d_n, 'g': 150.0},
            win(250.0, 'Atreides', blk=0),
        ]))

        t_s = vil(4002, 'TargetRelLib', 'Smugglers')
        target_rows = prep(*(race_rows(100.0) + [
            {'e': 'order', 'oid': 4002, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'n': 10, 'ph': 2, 'tgt': t_s, 'g': 200.0},
            {'e': 'release', 'f': 'Harkonnen', 'tgt': t_s, 'sa': 'Liberate', 'n': 2, 'of': 10, 'pr': 40, 'g': 215.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': t_s, 'mb': False, 'cv': 0, 'n': 8, 'dn': 2, 'pr': 74,
             'oc': 7, 'od': True, 'ct': True, 'g': 230.0},
            {'e': 'sinc', 'f': 'Harkonnen', 'tgt': t_s, 'raw': 18, 'fc': 24, 'n': 5, 'g': 235.0},
            {'e': 'end', 'oid': 4002, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'why': 'Cancel', 'n': 5, 'ph': 5, 'tgt': t_s, 'g': 235.0},
            {'e': 'stop', 'src': 'AIUnits.unitMicroManagement', 'rc': 'sinc', 'oid': 4002, 'f': 'Harkonnen',
             'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 5, 'ph': 5,
             'tgt': t_s, 'g': 235.0},
            win(320.0, 'Atreides', blk=0),
        ]))
        return donor_rows, target_rows

    def test_cross_match_equal_known_releases_recovers_opening_facts_without_false_release_diff(self):
        donor_rows, target_rows = self._equal_release_rows()
        sha_donor = 'c3' * 32
        sha_target = 'd4' * 32

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            sr.cached_review(donor_rows, sha_donor, 1, cache_dir)
            fresh = sr.cached_review(target_rows, sha_target, 1, cache_dir)
            stored = json.loads(sr.cache_file(cache_dir, sha_target, 1).read_text(encoding='utf-8'))
            self.assertNotIn('_metrics', stored['combat']['incidents_by_faction']['Harkonnen'][0])
            with patch.object(sr, 'review', side_effect=AssertionError('cached_review should reload cache')):
                cached = sr.cached_review(target_rows, sha_target, 1, cache_dir)

        self.assertEqual(self._norm(fresh['combat']), self._norm(cached['combat']))

        for label, combat in (('fresh', fresh['combat']), ('cached', cached['combat'])):
            with self.subTest(path=label):
                inc = combat['incidents_by_faction']['Harkonnen'][0]
                self.assertEqual(combat['lead_incidents']['Harkonnen'], inc)
                self.assertNotIn('_metrics', inc)
                self.assertEqual(inc['incident_kind'], 'release_then_sinc_retreat')
                self.assertEqual(inc['comparable_success']['target_name'], 'DonorRelLib')
                diffs = inc['what_first_differed']
                self.assertEqual(diffs, inc['comparable_success']['what_first_differed'])
                # Both orders released 2 armies: must NOT emit a false 0-vs-2 release diff
                self.assertFalse(any(d.startswith('release:') for d in diffs), diffs)
                # Real differences must be recovered from the incident's opening on both fresh and cached reads
                self.assertEqual(diffs, [
                    'opposition: incident contested vs success uncontested',
                    'end_members: incident 5 vs success 8',
                    'progress: incident max_pr 74% vs success max_pr 96%',
                    'timing: incident at g200 vs success at g110',
                ])

    def test_diff_omits_unsupported_metrics_and_never_infers_zero_from_missing_data(self):
        donor_rows, target_rows = self._equal_release_rows()
        sha_donor = 'c3' * 32
        sha_target = 'd4' * 32
        donor_rev = sr.review(donor_rows, 1, sha_donor)
        succ_op = donor_rev['combat']['openings'][0]

        # 1. Stripped incident with no _metrics and no opening lookup must omit unsupported diffs (never 0 vs 2)
        raw_combat = cr.analyze(target_rows, session=1, source_sha256=sha_target, factions=list(FACS))
        stripped_inc = self._norm(raw_combat['incidents_by_faction']['Harkonnen'][0])
        self.assertNotIn('_metrics', stripped_inc)
        diffs_no_opening = cr._diff_against_success(stripped_inc, succ_op)
        self.assertFalse(any(d.startswith('release:') for d in diffs_no_opening), diffs_no_opening)
        self.assertFalse(any(d.startswith('opposition:') for d in diffs_no_opening), diffs_no_opening)
        self.assertFalse(any(d.startswith('end_members:') for d in diffs_no_opening), diffs_no_opening)
        self.assertFalse(any(d.startswith('progress:') for d in diffs_no_opening), diffs_no_opening)
        self.assertEqual(diffs_no_opening, ['timing: incident at g200 vs success at g110'])

        # Missing timing too -> falls back to outcome only
        stripped_no_time = dict(stripped_inc, interval={'g0': None, 'g1': None})
        diffs_outcome_only = cr._diff_against_success(stripped_no_time, succ_op)
        self.assertEqual(diffs_outcome_only, ['outcome: incident cancelled_no_transfer vs success on DonorRelLib (liberate_hostile)'])

        # 2. Incident with known metrics vs comparable success with missing/None fields must omit unsupported diffs
        inc_known = dict(stripped_inc, _metrics={
            'max_pr': 74, 'n_end': 5, 'contested': True, 'released_n': 2, 'max_dn': 2,
        })
        succ_missing_key = self._norm(succ_op)
        del succ_missing_key['attempts'][0]['release']
        succ_missing_key['attempts'][0]['n_end'] = None
        succ_missing_key['attempts'][0]['sfire'] = {
            'samples': 0, 'missing': True, 'max_pr': None, 'occupied': False, 'contested': False,
        }
        succ_missing_key['attempts'][0]['occ_states'] = []
        succ_missing_key['measures']['max_pr'] = None
        diffs_succ_missing = cr._diff_against_success(inc_known, succ_missing_key)
        self.assertEqual(diffs_succ_missing, ['timing: incident at g200 vs success at g110'])

        # Explicit None released_n on success dict must also be treated as missing, not 0
        succ_none_rel = self._norm(succ_op)
        succ_none_rel['attempts'][0]['release'] = {'g': 125.0, 'released_n': None}
        diffs_none_rel = cr._diff_against_success(inc_known, succ_none_rel)
        self.assertFalse(any(d.startswith('release:') for d in diffs_none_rel), diffs_none_rel)

        # Non-order comparable success (e.g. direct campaign) has no order release tracking -> must omit release diff
        succ_non_order = self._norm(succ_op)
        succ_non_order['attempts'] = [{'attempt_id': 'camp:1', 'path': 'campaign', 'outcome': 'started'}]
        diffs_non_order = cr._diff_against_success(inc_known, succ_non_order)
        self.assertFalse(any(d.startswith('release:') for d in diffs_non_order), diffs_non_order)

        # 3. Cross-match attachment when the incident's own opening lacks release/sfire/n_end telemetry omits those diffs
        partial_combat = self._norm(raw_combat)
        inc_op = next(o for o in partial_combat['openings'] if o['opening_key'] == stripped_inc['opening_key'])
        del inc_op['attempts'][0]['release']
        inc_op['attempts'][0]['n_end'] = None
        inc_op['attempts'][0]['sfire'] = {
            'samples': 0, 'missing': True, 'max_pr': None, 'occupied': False, 'contested': False,
        }
        inc_op['attempts'][0]['occ_states'] = []
        cr.attach_cross_match_comparisons(partial_combat, [donor_rev])
        attached_diffs = partial_combat['incidents_by_faction']['Harkonnen'][0]['what_first_differed']
        self.assertEqual(attached_diffs, ['timing: incident at g200 vs success at g110'])

        # 4. Known 0 releases on a tracked order vs known 2 releases on donor IS still reported accurately
        zero_rel_combat = self._norm(raw_combat)
        zero_op = next(o for o in zero_rel_combat['openings'] if o['opening_key'] == stripped_inc['opening_key'])
        zero_op['attempts'][0]['release'] = None
        cr.attach_cross_match_comparisons(zero_rel_combat, [donor_rev])
        zero_diffs = zero_rel_combat['incidents_by_faction']['Harkonnen'][0]['what_first_differed']
        self.assertIn('release: incident released 0 vs success released 2', zero_diffs)


class ComparableSuccessParityTests(unittest.TestCase):
    @staticmethod
    def _norm(obj):
        return json.loads(json.dumps(obj, allow_nan=False))

    def test_same_match_and_cross_match_record_schema_caveats_flags_and_source_lines(self):
        donor_rows, target_rows = FreshVsCachedParityTests._two_match_rows()
        sha_donor = 'a1' * 32
        sha_target = 'b2' * 32
        donor_rev = sr.review(donor_rows, 1, sha_donor)
        raw_combat = cr.analyze(target_rows, session=1, source_sha256=sha_target, factions=list(FACS))
        reloaded_combat = self._norm(raw_combat)

        fresh_combat = cr.attach_cross_match_comparisons(raw_combat, [donor_rev])
        cached_combat = cr.attach_cross_match_comparisons(reloaded_combat, [donor_rev])
        self.assertEqual(self._norm(fresh_combat), self._norm(cached_combat))

        same_op = next(o for o in fresh_combat['openings'] if o['target_name'] == 'SameMatchAnnex')
        donor_op = next(o for o in donor_rev['combat']['openings'] if o['target_name'] == 'DonorLib')
        self.assertTrue(same_op['source_lines'])
        self.assertTrue(donor_op['source_lines'])

        same_keys = [
            'archive_hash', 'session', 'faction', 'opening_key', 'opening_type',
            'target_id', 'target_name', 'oid', 'interval', 'max_pr', 'n_end',
            'contested', 'same_faction', 'same_opening_type', 'caveat',
            'what_first_differed', 'source_lines',
        ]
        cross_keys = [
            'archive_hash', 'session', 'faction', 'opening_key', 'opening_type',
            'target_id', 'target_name', 'oid', 'interval', 'max_pr', 'n_end',
            'contested', 'cross_match', 'caveat', 'what_first_differed',
            'source_lines',
        ]

        for label, combat in (('fresh', fresh_combat), ('cached', cached_combat)):
            with self.subTest(path=label):
                atr_inc = combat['incidents_by_faction']['Atreides'][0]
                atr_comp = atr_inc['comparable_success']
                self.assertEqual(list(atr_comp.keys()), same_keys)
                self.assertNotIn('cross_match', atr_comp)
                self.assertEqual(atr_comp, {
                    'archive_hash': sha_target,
                    'session': 1,
                    'faction': 'Atreides',
                    'opening_key': same_op['opening_key'],
                    'opening_type': 'annex_hostile',
                    'target_id': 3001,
                    'target_name': 'SameMatchAnnex',
                    'oid': 3001,
                    'interval': {'g0': 110.0, 'g1': 150.0},
                    'max_pr': 95,
                    'n_end': 7,
                    'contested': False,
                    'same_faction': True,
                    'same_opening_type': True,
                    'caveat': 'different opposition and timing; descriptive comparison only',
                    'what_first_differed': atr_inc['what_first_differed'],
                    'source_lines': same_op['source_lines'],
                })

                hark_inc = combat['incidents_by_faction']['Harkonnen'][0]
                hark_comp = hark_inc['comparable_success']
                self.assertEqual(combat['lead_incidents']['Harkonnen'], hark_inc)
                self.assertEqual(list(hark_comp.keys()), cross_keys)
                self.assertNotIn('same_faction', hark_comp)
                self.assertNotIn('same_opening_type', hark_comp)
                self.assertEqual(hark_comp, {
                    'archive_hash': sha_donor,
                    'session': 1,
                    'faction': 'Harkonnen',
                    'opening_key': donor_op['opening_key'],
                    'opening_type': 'liberate_hostile',
                    'target_id': 2001,
                    'target_name': 'DonorLib',
                    'oid': 2001,
                    'interval': {'g0': 110.0, 'g1': 150.0},
                    'max_pr': 96,
                    'n_end': 10,
                    'contested': False,
                    'cross_match': True,
                    'caveat': 'cross-match comparison; scenario, opposition, and timing equivalence not verified',
                    'what_first_differed': hark_inc['what_first_differed'],
                    'source_lines': donor_op['source_lines'],
                })

        # Same-match flags accurately record False when best local success is another faction and opening_type
        v_neu = vil(5101, 'NeuAnnex', None)
        v_atr = vil(5101, 'NeuAnnex', 'Atreides')
        v_host = vil(5102, 'HostileFail', 'Fremen')
        mixed_rows = prep(*(race_rows(100.0) + [
            {'e': 'order', 'oid': 5101, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'n': 6, 'ph': 2, 'tgt': v_neu, 'g': 110.0},
            {'e': 'sfire', 'f': 'Atreides', 'tgt': v_neu, 'mb': False, 'cv': 0, 'n': 6, 'dn': 0, 'pr': 90,
             'oc': 6, 'od': True, 'ct': False, 'g': 140.0},
            {'e': 'end', 'oid': 5101, 'f': 'Atreides', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'why': 'Success', 'n': 6, 'ph': 5, 'tgt': v_atr, 'g': 150.0},
            {'e': 'order', 'oid': 5102, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'n': 7, 'ph': 2, 'tgt': v_host, 'g': 200.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': v_host, 'mb': False, 'cv': 0, 'n': 7, 'dn': 2, 'pr': 70,
             'oc': 6, 'od': True, 'ct': True, 'g': 230.0},
            {'e': 'sinc', 'f': 'Harkonnen', 'tgt': v_host, 'raw': 18, 'fc': 24, 'n': 4, 'g': 235.0},
            {'e': 'end', 'oid': 5102, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex',
             'why': 'Cancel', 'n': 4, 'ph': 5, 'tgt': v_host, 'g': 235.0},
            {'e': 'stop', 'src': 'AIUnits.unitMicroManagement', 'rc': 'sinc', 'oid': 5102, 'f': 'Harkonnen',
             'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Cancel', 'n': 4, 'ph': 5,
             'tgt': v_host, 'g': 235.0},
            win(300.0, 'Atreides', blk=0),
        ]))
        mixed_combat = cr.analyze(mixed_rows, session=1, source_sha256='e1' * 32, factions=list(FACS))
        mixed_comp = mixed_combat['incidents_by_faction']['Harkonnen'][0]['comparable_success']
        self.assertEqual(list(mixed_comp.keys()), same_keys)
        self.assertEqual(mixed_comp['target_name'], 'NeuAnnex')
        self.assertIs(mixed_comp['same_faction'], False)
        self.assertIs(mixed_comp['same_opening_type'], False)
        self.assertNotIn('cross_match', mixed_comp)
        self.assertEqual(mixed_comp['caveat'], 'different opposition and timing; descriptive comparison only')

    def test_ranking_rules_local_target_id_vs_cross_match_target_name(self):
        # 1. Local/same-match ranks by target_id (not target_name) and preserves hostile starting_owner tie-breaker
        v_same_f = vil(5201, 'RetakenVil', 'Fremen')
        v_same_n = vil(5201, 'RetakenVil', None)
        v_same_s = vil(5201, 'RetakenVil', 'Smugglers')
        v_other_f = vil(5202, 'OtherHigherPr', 'Fremen')
        v_other_n = vil(5202, 'OtherHigherPr', None)
        local_rows = prep(*(race_rows(100.0) + [
            {'e': 'order', 'oid': 5201, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'n': 8, 'ph': 2, 'tgt': v_same_f, 'g': 110.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': v_same_f, 'mb': False, 'cv': 0, 'n': 8, 'dn': 0, 'pr': 82,
             'oc': 8, 'od': True, 'ct': False, 'g': 130.0},
            {'e': 'end', 'oid': 5201, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'why': 'Success', 'n': 8, 'ph': 5, 'tgt': v_same_n, 'g': 140.0},
            {'e': 'order', 'oid': 5202, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'n': 10, 'ph': 2, 'tgt': v_other_f, 'g': 150.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': v_other_f, 'mb': False, 'cv': 0, 'n': 10, 'dn': 0, 'pr': 99,
             'oc': 10, 'od': True, 'ct': False, 'g': 170.0},
            {'e': 'end', 'oid': 5202, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'why': 'Success', 'n': 10, 'ph': 5, 'tgt': v_other_n, 'g': 180.0},
            {'e': 'order', 'oid': 5203, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'n': 9, 'ph': 2, 'tgt': v_same_s, 'g': 220.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': v_same_s, 'mb': False, 'cv': 0, 'n': 9, 'dn': 2, 'pr': 65,
             'oc': 8, 'od': True, 'ct': True, 'g': 245.0},
            {'e': 'sinc', 'f': 'Harkonnen', 'tgt': v_same_s, 'raw': 18, 'fc': 24, 'n': 5, 'g': 255.0},
            {'e': 'end', 'oid': 5203, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'why': 'Cancel', 'n': 5, 'ph': 5, 'tgt': v_same_s, 'g': 255.0},
            {'e': 'stop', 'src': 'AIUnits.unitMicroManagement', 'rc': 'sinc', 'oid': 5203, 'f': 'Harkonnen',
             'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 5, 'ph': 5,
             'tgt': v_same_s, 'g': 255.0},
            win(300.0, 'Atreides', blk=0),
        ]))
        local_combat = cr.analyze(local_rows, session=1, source_sha256='f1' * 32, factions=list(FACS))
        local_inc = local_combat['incidents_by_faction']['Harkonnen'][0]
        local_comp = local_inc['comparable_success']
        same_id_op = next(
            o for o in local_combat['openings']
            if o['target_id'] == 5201 and o['opening_key'] != local_inc['opening_key']
        )
        self.assertEqual(local_comp['target_id'], 5201)
        self.assertEqual(local_comp['oid'], 5201)
        self.assertEqual(local_comp['max_pr'], 82)
        self.assertEqual(local_comp['source_lines'], same_id_op['source_lines'])

        # Even if the other candidate matches target_name with higher max_pr, local ranking still picks target_id
        renamed_ops = self._norm(local_combat['openings'])
        for op in renamed_ops:
            if op['opening_key'] == same_id_op['opening_key']:
                op['target_name'] = 'DifferentName'
            elif op['target_id'] == 5202:
                op['target_name'] = 'RetakenVil'
        comp_by_id = cr._pick_comparable_success(local_inc, renamed_ops)
        self.assertEqual(comp_by_id['target_id'], 5201)
        self.assertEqual(comp_by_id['target_name'], 'DifferentName')
        self.assertEqual(comp_by_id['oid'], 5201)

        # When neither matches target_id, local ranking still prefers hostile starting_owner over higher max_pr
        inc_op = next(o for o in renamed_ops if o['opening_key'] == local_inc['opening_key'])
        base_cand = next(o for o in renamed_ops if o['target_id'] == 5202)
        hostile_cand = self._norm(base_cand)
        hostile_cand['opening_key'] = 'local:hostile'
        hostile_cand['target_id'] = 5298
        hostile_cand['starting_owner'] = 'Fremen'
        hostile_cand['measures']['max_pr'] = 75
        neutral_cand = self._norm(base_cand)
        neutral_cand['opening_key'] = 'local:neutral'
        neutral_cand['target_id'] = 5299
        neutral_cand['starting_owner'] = None
        neutral_cand['measures']['max_pr'] = 99
        comp_hostile = cr._pick_comparable_success(local_inc, [inc_op, neutral_cand, hostile_cand])
        self.assertEqual(comp_hostile['opening_key'], 'local:hostile')
        self.assertEqual(comp_hostile['target_id'], 5298)

        # 2. Cross-match ranks by target_name (NOT target_id or max_pr)
        sha_donor = 'e5' * 32
        sha_target = 'f6' * 32
        d_id_f = vil(6001, 'DifferentDonorName', 'Fremen')
        d_id_n = vil(6001, 'DifferentDonorName', None)
        d_name_f = vil(7777, 'Run-riyah', 'Fremen')
        d_name_n = vil(7777, 'Run-riyah', None)
        donor_rows = prep(*(race_rows(100.0) + [
            {'e': 'order', 'oid': 6101, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'n': 10, 'ph': 2, 'tgt': d_id_f, 'g': 110.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': d_id_f, 'mb': False, 'cv': 0, 'n': 10, 'dn': 0, 'pr': 99,
             'oc': 10, 'od': True, 'ct': False, 'g': 130.0},
            {'e': 'end', 'oid': 6101, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'why': 'Success', 'n': 10, 'ph': 5, 'tgt': d_id_n, 'g': 140.0},
            {'e': 'order', 'oid': 6102, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'n': 8, 'ph': 2, 'tgt': d_name_f, 'g': 160.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': d_name_f, 'mb': False, 'cv': 0, 'n': 8, 'dn': 0, 'pr': 84,
             'oc': 8, 'od': True, 'ct': False, 'g': 180.0},
            {'e': 'end', 'oid': 6102, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'why': 'Success', 'n': 8, 'ph': 5, 'tgt': d_name_n, 'g': 190.0},
            win(250.0, 'Atreides', blk=0),
        ]))
        t_vil = vil(6001, 'Run-riyah', 'Smugglers')
        target_rows = prep(*(race_rows(100.0) + [
            {'e': 'order', 'oid': 6201, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'n': 9, 'ph': 2, 'tgt': t_vil, 'g': 200.0},
            {'e': 'sfire', 'f': 'Harkonnen', 'tgt': t_vil, 'mb': False, 'cv': 0, 'n': 9, 'dn': 2, 'pr': 70,
             'oc': 8, 'od': True, 'ct': True, 'g': 225.0},
            {'e': 'sinc', 'f': 'Harkonnen', 'tgt': t_vil, 'raw': 18, 'fc': 24, 'n': 5, 'g': 235.0},
            {'e': 'end', 'oid': 6201, 'f': 'Harkonnen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate',
             'why': 'Cancel', 'n': 5, 'ph': 5, 'tgt': t_vil, 'g': 235.0},
            {'e': 'stop', 'src': 'AIUnits.unitMicroManagement', 'rc': 'sinc', 'oid': 6201, 'f': 'Harkonnen',
             'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Cancel', 'n': 5, 'ph': 5,
             'tgt': t_vil, 'g': 235.0},
            win(300.0, 'Atreides', blk=0),
        ]))
        donor_rev = sr.review(donor_rows, 2, sha_donor)
        donor_name_op = next(o for o in donor_rev['combat']['openings'] if o['target_name'] == 'Run-riyah')
        raw_target = cr.analyze(target_rows, session=1, source_sha256=sha_target, factions=list(FACS))
        reloaded_target = self._norm(raw_target)

        fresh_cross = cr.attach_cross_match_comparisons(raw_target, [donor_rev])
        cached_cross = cr.attach_cross_match_comparisons(reloaded_target, [donor_rev])
        self.assertEqual(self._norm(fresh_cross), self._norm(cached_cross))

        for label, combat in (('fresh', fresh_cross), ('cached', cached_cross)):
            with self.subTest(path=label):
                inc = combat['incidents_by_faction']['Harkonnen'][0]
                self.assertEqual(combat['lead_incidents']['Harkonnen'], inc)
                comp = inc['comparable_success']
                self.assertEqual(comp['archive_hash'], sha_donor)
                self.assertEqual(comp['session'], 2)
                self.assertEqual(comp['target_id'], 7777)
                self.assertEqual(comp['target_name'], 'Run-riyah')
                self.assertEqual(comp['oid'], 6102)
                self.assertEqual(comp['max_pr'], 84)
                self.assertIs(comp['cross_match'], True)
                self.assertNotIn('same_faction', comp)
                self.assertNotIn('same_opening_type', comp)
                self.assertEqual(
                    comp['caveat'],
                    'cross-match comparison; scenario, opposition, and timing equivalence not verified',
                )
                self.assertEqual(comp['source_lines'], donor_name_op['source_lines'])

    def test_strat_rej_and_raid_diag_refusal_parsing(self):
        v_en = vil(7101, 'Eshsud', 'Atreides')
        v_sup = vil(7102, 'Tabdad', 'Harkonnen')
        rows = prep(
            {'e': 'open', 'f': 'Fremen', 'seq': 1, 'trg': 'init', 'n': 4, 'np': 0, 'nr': 4, 'nc': 0,
             'pw': 220000, 'hp': 95, 'sup': 95, 'ms': 100, 'x': 100, 'y': 100, 'a': [41, 42, 43, 44],
             'nt': 1, 'sk': 0, 'tgts': [{'id': 7101, 'cls': 'vil', 'k': 'Village', 'p': 'Eshsud', 'ps': -1,
                                         'o': 'Atreides', 'd': 160, 'war': True, 'tru': False, 'cba': True,
                                         'occ': False, 'fire': False, 'wrk': True, 'en': 0, 'mil': 40000,
                                         'tur': 0, 'vh': 0, 'role': 'both'}],
             'g': 100.0},
            {'e': 'strat', 'f': 'Fremen', 'act': 'rej', 'tgt': v_en, 'sa': 'Liberate', 'why': 'liblist',
             'clr': 'reach', 'pm': 180000, 'pt': 140000, 'dc': 25000, 'th': 95000, 'g': 103.0},
            {'e': 'raid', 'f': 'Fremen', 'act': 'refuse', 'tgt': v_en, 'why': 'ready',
             'arw': 'busy', 'g': 110.0},
            {'e': 'raid', 'f': 'Fremen', 'act': 'skip', 'tgt': v_sup, 'why': 'ready',
             'sw': 'sup_path', 'g': 115.0},
            {'e': 'raid', 'f': 'Fremen', 'act': 'refuse', 'tgt': v_sup, 'why': 'home', 'g': 120.0},
            win(200.0),
        )
        eidx = cr._EntityIndex(rows)
        _atts, refusals, _cov = cr._reconstruct_other_paths(rows, 1, eidx)
        strat_refs = [r for r in refusals if r['path'] == 'strat_selector']
        self.assertEqual(len(strat_refs), 1)
        sref = strat_refs[0]
        self.assertEqual(sref['actor'], 'Fremen')
        self.assertEqual(sref['target_id'], 7101)
        self.assertEqual(sref['objective'], 'Liberate')
        self.assertEqual(sref['reason'], 'liblist')
        self.assertEqual(sref['clear'], 'reach')
        self.assertEqual(sref['committed_pw'], 180000)
        self.assertEqual(sref['timely_pw'], 140000)
        self.assertEqual(sref['defender_cover'], 25000)
        self.assertEqual(sref['their_pw'], 95000)

        raid_refs = [r for r in refusals if r['path'] == 'raid']
        self.assertEqual(len(raid_refs), 3)
        self.assertEqual(raid_refs[0]['army_why'], 'busy')
        self.assertNotIn('sup_why', raid_refs[0])
        self.assertEqual(raid_refs[1]['sup_why'], 'sup_path')
        self.assertNotIn('army_why', raid_refs[1])
        self.assertNotIn('army_why', raid_refs[2])
        self.assertNotIn('sup_why', raid_refs[2])

        res = cr.analyze(rows, session=1, source_sha256='07' * 32)
        by_tid = {ep['target_id']: ep for ep in res['observed_openings']}
        self.assertEqual(by_tid[7101]['classification'], 'rejected_by_selector')
        self.assertEqual(by_tid[7101]['matched_selectors'], ['raid:refuse', 'strat:rej:Liberate'])
        self.assertEqual(by_tid[7101]['reason'], 'strat:rej:Liberate:liblist:reach')


if __name__ == '__main__':
    unittest.main()
