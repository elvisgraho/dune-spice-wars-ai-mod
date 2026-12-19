"""Format-contract and reader-boundary checks of strategypush / strategyagg / strategyexp on small fixtures. The fixtures supply the
inputs (a trade, a refused ForcePeace, a leader h drop); the checks read what the reader reports about them. No assertion on a
chosen partner, attack, timing, threshold ranking of strength or scoring formula."""
import json
import tempfile
import unittest
from pathlib import Path

import strategyagg
import pilotcheck
import strategyexp
import strategypush as sp
import strategyreview as sr
from test_strategyreview import FACS, camp, prep, race_rows, win


def match(extra=(), lead_h=21000.0):
    rows = race_rows(10.0, h=lead_h) + list(extra) + race_rows(70.0, h=lead_h + 500) + [win(100.0)]
    return sr.review(prep(*rows))


class Push(unittest.TestCase):
    def test_every_faction_has_a_push_record_and_a_ledger_list(self):
        rev = match()
        self.assertEqual(sorted(rev['push']['faction']), sorted(FACS))
        self.assertEqual(sorted(rev['push']['ledger']), sorted(FACS))
        self.assertEqual(rev['push']['leader'], 'Atreides')

    def test_refused_force_peace_is_never_a_purchase(self):
        fp = {'e': 'dsend', 'f': 'Atreides', 'to': 'Harkonnen', 'stl': 'ForcePeace', 'ot': 0.0, 'g': 50.0, 'r': 16,
              'cost': [{'qty': 100, 'res': 'Influence'}]}
        rev = match([fp])
        self.assertEqual(rev['push']['faction']['Atreides']['defence']['forced_peace_bought'], [])
        self.assertEqual(len(rev['push']['faction']['Atreides']['defence']['forced_peace_refused']), 1)
        self.assertNotIn('Influence', rev['factions']['Atreides']['cost'])
        self.assertTrue(any(e['kind'] == 'force_peace_refused' for e in rev['push']['ledger']['Atreides']))
        self.assertTrue(all(c['kind'] != 'forced_peace' for c in rev['chains']))

    def test_trade_with_the_leader_is_an_entry_with_its_line_and_cost(self):
        tr = {'e': 'dans', 'f': 'Atreides', 'from': 'Fremen', 'act': 'confirm', 'why': 'orig', 'r': 1, 'ot': 40.0, 'g': 45.0,
              'sres': [{'qty': 200, 'res': 'Spice'}], 'rres': [{'qty': 50, 'res': 'Solari'}]}
        led = match([tr])['push']['ledger']['Fremen']
        e = next(x for x in led if x['kind'] == 'fed_leader_trade')
        self.assertEqual(e['cost'], {'Spice': 200})
        self.assertTrue(e['lines'] and e['reason'] and e['rule'])

    def test_entries_without_rows_do_not_exist(self):
        self.assertEqual(match()['push']['ledger']['Fremen'], [])

    def test_old_archive_without_decision_rows_still_reviews(self):
        rev = match()
        for f in FACS:
            self.assertEqual(rev['push']['faction'][f]['decisions'], [])

    def test_vdec_is_reported_and_absent_estimates_are_named_absent(self):
        vd = {'e': 'vdec', 'f': 'Fremen', 'g': 20.0, 'did': 20.0, 'trg': 'resp', 'prev': '-', 'why': 'intervene', 'tgt': 'Atreides', 'iv': 'never',
              'est': 'none', 'alt': '-', 'bind': '-'}
        tr = {'e': 'dans', 'f': 'Atreides', 'from': 'Fremen', 'act': 'confirm', 'why': 'orig', 'r': 1, 'ot': 40.0, 'g': 45.0,
              'sres': [{'qty': 200, 'res': 'Spice'}], 'rres': []}
        rev = match([vd, tr])
        d = rev['push']['faction']['Fremen']['decisions'][0]
        self.assertEqual((d['iv'], d['est'], d['alt']), ('never', 'absent', 'absent'))
        e = rev['push']['ledger']['Fremen'][0]
        self.assertEqual(e['decision']['did'], 20.0)

    def test_leader_h_drop_is_attributed_only_to_a_co_timed_capture(self):
        tgt = {'id': 5, 'k': 'Village', 'o': 'Atreides', 'p': 'V'}
        rows = race_rows(10.0, h=22000.0) + [
            {'e': 'order', 'oid': 1, 'f': 'Fremen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'tgt': tgt, 'g': 20.0},
            {'e': 'end', 'oid': 1, 'f': 'Fremen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Liberate', 'why': 'Success', 'ph': 5, 'tgt': tgt, 'g': 40.0}
        ] + race_rows(70.0, h=21000.0) + [win(100.0)]
        v = sr.review(prep(*rows))['push']['faction']['Fremen']['vs_leader']
        self.assertEqual(len(v['villages_taken']), 1)
        self.assertEqual(v['leader_h_removed'], 1000.0)
        v2 = sr.review(prep(*(race_rows(10.0, h=22000.0) + race_rows(70.0, h=21000.0) + [win(100.0)])))['push']['faction']['Harkonnen']['vs_leader']
        self.assertEqual(v2['leader_h_removed'], 0)

    def test_cancelled_siege_names_the_reason_row_it_has(self):
        tgt = {'id': 5, 'k': 'Village', 'o': None, 'p': 'V'}
        o = {'e': 'order', 'oid': 1, 'f': 'Fremen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'tgt': tgt, 'g': 20.0}
        end = {'e': 'end', 'oid': 1, 'f': 'Fremen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Cancel', 'ph': 3,
               'tgt': tgt, 'g': 30.0}
        oc = {'e': 'ocan', 'f': 'Fremen', 'oid': 1, 'sa': 'Annex', 'ph': 3, 'n': 4, 'tgt': tgt, 'by': 2, 'bt': 2, 'bp': 10, 'bn': 7,
              'sh': 1, 'g': 30.0}
        for rows, word in (([o, oc, end], 'ocan'), ([o, end], 'no reason row')):
            led = match(rows)['push']['ledger']['Fremen']
            e = next(x for x in led if x['kind'] == 'siege_cancelled_early')
            self.assertIn(word, json.dumps(e))

    def test_ledger_judges_a_row_against_the_leader_at_its_time_not_the_winner(self):
        lead = {'e': 'bkill', 'f': 'Harkonnen', 'act': 'leader', 'tgt': 'Harkonnen', 'g': 12.0}
        tr = {'e': 'dans', 'f': 'Atreides', 'from': 'Fremen', 'act': 'confirm', 'why': 'orig', 'r': 1, 'ot': 40.0, 'g': 45.0,
              'sres': [{'qty': 200, 'res': 'Spice'}], 'rres': []}
        rev = match([lead, tr])   # the winner is Atreides; the consensus leader named by the rows is Harkonnen
        self.assertEqual((rev['push']['leader'], rev['push']['leader_basis']), ('Harkonnen', 'consensus'))
        self.assertEqual(rev['push']['winner'], 'Atreides')
        self.assertEqual(rev['push']['ledger']['Fremen'], [])
        self.assertIn('vs leader Harkonnen, the consensus leader', sr.short(rev)['push'][1] + sr.short(rev)['push'][3])
        led = match([dict(lead, tgt='Atreides', f='Atreides'), tr])['push']['ledger']['Fremen']   # Atreides led at 45 and was past 20k
        self.assertTrue(any(x['kind'] == 'fed_leader_trade' for x in led))
        self.assertEqual(match([tr])['push']['leader_basis'], 'hindsight')

    def test_force_peace_bought_by_the_leader_is_not_the_targets_pact(self):
        fp = {'e': 'dans', 'f': 'Fremen', 'from': 'Atreides', 'act': 'confirm', 'why': 'orig', 'r': 1, 'ot': 40.0, 'g': 45.0, 'stl': 'ForcePeace',
              'sres': [{'qty': 100, 'res': 'Influence'}], 'rres': []}
        led = match([dict(fp)])['push']['ledger']
        self.assertEqual(led['Fremen'], [])
        self.assertFalse(any(x['kind'] == 'truce_with_leader' for x in led['Atreides']))
        mine = dict(fp, f='Atreides', **{'from': 'Fremen'})   # Fremen buys it on the leader: Fremen's own choice
        self.assertTrue(any(x['kind'] == 'truce_with_leader' for x in match([mine])['push']['ledger']['Fremen']))

    def test_siege_cancel_by_the_world_or_a_deliberate_redeploy_is_not_a_bad_action(self):
        tgt = {'id': 5, 'k': 'Village', 'o': None, 'p': 'V'}
        o = {'e': 'order', 'oid': 1, 'f': 'Fremen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'tgt': tgt, 'g': 20.0}
        end = {'e': 'end', 'oid': 1, 'f': 'Fremen', 'type': 'Military', 'act': 'ArmySiege', 'sa': 'Annex', 'why': 'Cancel', 'ph': 3,
               'tgt': tgt, 'g': 30.0}
        tcan = {'e': 'tcan', 'f': 'Fremen', 'oid': 1, 'sa': 'Annex', 'ph': 3, 'tgt': tgt, 'w': 7, 'g': 30.0}
        raid = {'e': 'dstop', 'k': 'removeUnit', 'src': 'raid.build_raid', 'oid': 1, 'ph': 3, 'f': 'Fremen', 'g': 30.0}
        weak = dict(raid, src='strat.build_strat')
        for rows, kept in (([o, tcan, end], False), ([o, raid, end], False), ([o, weak, end], True)):
            led = match(rows)['push']['ledger']['Fremen']
            self.assertEqual(any(x['kind'] == 'siege_cancelled_early' for x in led), kept)
        e = next(x for x in match([o, weak, end])['push']['ledger']['Fremen'] if x['kind'] == 'siege_cancelled_early')
        self.assertIn('dstop', e['reason'])

    def test_short_review_carries_the_new_lines(self):
        s = sr.short(match())
        self.assertEqual(len(s['push']), 4)
        self.assertEqual(len(s['ledger']), 4)
        self.assertIn('Push Atreides (leader', '\n'.join(s['push']))
        self.assertTrue(sr.format_short(match()))

    def test_window_list_has_one_line_per_distinct_window(self):
        rev = match([camp('Fremen', 30.0, 0)])
        self.assertEqual(len(sr.short(rev)['window_list']), rev['counts']['distinct_windows'])

    def test_detail_lines_hold_every_entry(self):
        rev = match()
        self.assertTrue(sp.detail_lines(rev['push'])[0].startswith('Push to victory'))


class Agg(unittest.TestCase):
    def test_groups_count_matches_and_do_not_rank(self):
        a, b = match(), match()
        a['source_sha256'], b['source_sha256'] = 'a' * 64, 'b' * 64
        groups = strategyagg.aggregate([a, b], ('faction',))
        self.assertEqual([g['key']['faction'] for g in groups], sorted(FACS))
        self.assertTrue(all(g['eligible_matches'] == 2 for g in groups))
        with self.assertRaises(ValueError):
            strategyagg.aggregate([a], ('strength',))
        w = groups[0]['windows']
        self.assertEqual(w['feasible'] + w['blocked'] + w['unknown'], w['distinct'])
        self.assertIn('counterexamples', groups[0])
        self.assertTrue(strategyagg.format_aggregate(groups))

    def test_cache_summary_has_groups(self):
        rev = match()
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'x.json').write_text('{}', encoding='utf-8')
            rev['source_sha256'] = 'c' * 64
            Path(sr.cache_file(d, rev['source_sha256'], 1)).write_text(json.dumps(rev, default=str), encoding='utf-8')
            out = sr.summarize_cache(d)
        self.assertEqual(out['sessions'], 1)
        self.assertTrue(out['groups'])


class Exp(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.p = Path(self.d.name, 'e.jsonl')

    def tearDown(self):
        self.d.cleanup()

    def add(self, id, owner='rules/a.py', **kw):
        return strategyexp.add(self.p, id, owner, 't', ['seen|abc|1-2'], 'maybe', 'x falls', **kw)

    def test_facts_need_a_cite_and_an_unresolved_owner_is_not_repeated(self):
        with self.assertRaises(strategyexp.ExperimentError):
            strategyexp.add(self.p, 'H0', 'o', 't', ['no cite'], 'e', 'p')
        self.add('H1')
        with self.assertRaises(strategyexp.ExperimentError):
            self.add('H2')
        self.add('H3', supersedes='H1')
        self.assertTrue(strategyexp.state(strategyexp.load(self.p))['H1']['status'].startswith('superseded'))

    def test_result_closes_and_keeps_fact_and_tested_apart(self):
        self.add('H1')
        with self.assertRaises(strategyexp.ExperimentError):
            strategyexp.result(self.p, 'H1', 'r1', [], 'e', 'keep')
        strategyexp.result(self.p, 'H1', 'r1', ['abc:1'], 'fell', 'inconclusive')
        h = strategyexp.state(strategyexp.load(self.p))['H1']
        self.assertEqual(h['status'], 'inconclusive')
        self.assertEqual((len(h['facts']), len(h['results'])), (1, 1))
        self.add('H4')   # owner resolved: a new hypothesis is allowed
        self.assertIn('TESTED', strategyexp.format_one(h))

    def test_malformed_history_is_an_error_not_a_truncation(self):
        self.p.write_text('{"type":"note"}\n', encoding='utf-8')
        with self.assertRaises(strategyexp.ExperimentError):
            strategyexp.load(self.p)


class Scorecard(unittest.TestCase):
    def test_treatycases_sorts_plan_rows_with_and_without_a_leader(self):
        import collections
        import scorecard
        ev = collections.defaultdict(list)
        ev['vplan'] = [{'e': 'vplan', 'f': 'Fremen', 'g': 5.0, 'lead': None}, {'e': 'vplan', 'f': 'Fremen', 'g': 5.0, 'lead': 'Atreides'}]
        ev['dtrt'] = [{'e': 'dtrt', 'f': 'Fremen', 'to': 'Atreides', 'g': 6.0, 'k': 'ImproveRelations', 'st0': 'War', 'st1': 'Peace'}]
        scorecard._live_treatycases(ev)   # raised TypeError ('<' on str and None) before the sort key


class Pilot(unittest.TestCase):
    LAUNCH = {'status': 'bound', 'scenario_name': 's', 'boot_sha256': {'a.dat': 'h1'},
              'setup': {'controls': {'Atreides': 'mod'}, 'start_resources': {'Solari': 100, 'Authority': 1500}, 'slot_faction': 'Atreides',
                        'blocked_victories': ['Hegemony'], 'enabled_victories': ['Supremacy']}}

    def rows(self, sol=100.0, au=500.0):
        return prep({'e': 'call', 'f': 'Atreides', 'fn': 'Faction.set_isAI', 'src': 'Player.__constructor__', 'a1': True, 'r': True, 'g': 0.0},
                    {'e': 'snap', 'f': 'Atreides', 'g': 0.0, 'sol': sol, 'au': au},
                    {'e': 'win', 'f': 'Atreides', 'v': 'Hegemony', 'blk': 1, 'g': 9.0})

    def status(self, checks):
        return {c['check']: c['status'] for c in checks}

    def test_agreeing_launch_is_ok_and_the_storage_cap_explains_a_clamped_stock(self):
        st = self.status(pilotcheck.check(self.rows(), self.LAUNCH, {'a.dat': {'patched': 'h1', 'patches': ['ai-log'], 'switches': {}}}))
        self.assertEqual((st['boots'], st['start resources'], st['victory handling'], st['controls']), ('ok',) * 4)

    def test_ai_seats_get_the_difficulty_bonus_and_the_slot_does_not(self):
        launch = json.loads(json.dumps(self.LAUNCH))
        launch['setup'].update(difficulty='Insane (x)', slot_faction='Fremen')
        rows = prep({'e': 'snap', 'f': 'Atreides', 'g': 0.0, 'sol': 1100.0, 'au': 500.0}, {'e': 'snap', 'f': 'Fremen', 'g': 0.0, 'sol': 100.0, 'au': 500.0})
        st = {c['check']: c['status'] for c in pilotcheck.check(rows, launch)}
        self.assertEqual(st['start resources'], 'ok')

    def test_a_macro_charter_grant_must_show_as_eligibility_before_the_first_council_closes(self):
        launch = json.loads(json.dumps(self.LAUNCH))
        launch['scenario'] = {'macros': {'P': ['ai true', 'charter CouncilSpeaker Atreides', 'speed 4']}}
        name = 'scenario charter grant CouncilSpeaker Atreides'
        none = self.status(pilotcheck.check(self.rows(), launch))
        self.assertEqual(none[name], 'unknown')
        no = self.status(pilotcheck.check(self.rows() + prep({'e': 'cnest', 'f': 'Atreides', 'g': 300.0, 'el': 0, 'hold': 0}), launch))
        self.assertEqual(no[name], 'mismatch')
        yes = self.status(pilotcheck.check(self.rows() + prep({'e': 'cnest', 'f': 'Atreides', 'g': 300.0, 'el': 1, 'hold': 0}), launch))
        self.assertEqual(yes[name], 'ok')

    def test_every_l_macro_line_needs_a_console_row(self):
        launch = json.loads(json.dumps(self.LAUNCH))
        launch['scenario'] = {'lateMinutes': 1, 'factions': ['Atreides', 'Fremen'], 'humanSlot': 0,
                              'macros': {'L': ['{WAR_ALL}', 'charter CouncilSpeaker Atreides', 'speed 4']}}
        name = 'scenario L macro lines'
        con = lambda line: {'e': 'call', 'fn': 'Console.runCommand', 'a1': line, 'g': 300.0}
        self.assertEqual(self.status(pilotcheck.check(self.rows(), launch))[name], 'unknown')   # no trace rows at all
        part = self.rows() + prep(con('relationship Atreides Fremen War'))
        self.assertEqual(self.status(pilotcheck.check(part, launch))[name], 'mismatch')
        full = part + prep(con('charter CouncilSpeaker Atreides'))
        self.assertEqual(self.status(pilotcheck.check(full, launch))[name], 'ok')

    def test_mismatches_and_missing_records_are_named_never_assumed(self):
        st = self.status(pilotcheck.check(self.rows(sol=200.0), self.LAUNCH, {'a.dat': {'patched': 'other', 'patches': ['ai-log']}}))
        self.assertEqual((st['boots'], st['start resources']), ('mismatch', 'mismatch'))
        self.assertEqual(self.status(pilotcheck.check(self.rows(), None))['launch record'], 'unknown')
        self.assertEqual(self.status(pilotcheck.check(self.rows(), self.LAUNCH, None))['boots'], 'unknown')


class OrderAttribution(unittest.TestCase):
    def _row(self, e, g, line=None, session=1, **kw):
        d = {'e': e, 'g': g, '_session': session, **kw}
        if line is not None:
            d['_line'] = line
        return d

    def test_ocan_followed_by_tkeep_is_not_classified_as_killed_by_overlap(self):
        tgt = {'id': 1109, 'k': 'Village', 'o': None, 'p': 'Odnun'}
        rows = [
            self._row('order', 100.0, 1, oid=10, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt,
                      n=6, arm='1/100/-|2/100/-|3/100/-|4/100/-|5/100/-|6/100/-'),
            self._row('phase', 102.0, 2, oid=10, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=6, ph=3),
            self._row('ocan', 110.0, 3, oid=10, f='Harkonnen', sa='Annex', ph=3, n=6, tgt=tgt, by=20, bt=2, bp=5, bn=2, sh=1),
            self._row('tkeep', 110.2, 4, f='Harkonnen', a={'id': 1}, n=5, ph=3),
            self._row('end', 150.0, 5, oid=10, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt,
                      n=5, ph=3, why='Success'),
        ]
        res = sp.attribute_orders(rows)
        self.assertEqual(len(res), 1)
        a = res[0]
        self.assertEqual(a['status'], 'survived')
        self.assertIsNone(a['observed_cause'])
        self.assertFalse(a['killed_by_overlap'])
        oc = next(x for x in a['possible_interference'] if x['kind'] == 'order_overlap')
        self.assertTrue(oc['kept_after'])
        self.assertTrue(any(x['kind'] == 'survived_trim' and x['army_id'] == 1 for x in a['possible_interference']))
        # Even if a later Cancel arrives with no other row, ocan + tkeep must stay possible_interference (never an observed kill)
        rows[-1] = self._row('end', 150.0, 5, oid=10, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt,
                             n=5, ph=3, why='Cancel')
        a2 = sp.attribute_orders(rows, only_cancelled=True)[0]
        self.assertEqual(a2['status'], 'possible_interference')
        self.assertIsNone(a2['observed_cause'])
        self.assertFalse(a2['killed_by_overlap'])
        self.assertTrue(next(x for x in a2['possible_interference'] if x['kind'] == 'order_overlap')['kept_after'])

    def test_ocan_plus_cancel_with_shared_units_is_possible_interference(self):
        tgt = {'id': 1109, 'k': 'Village', 'o': None, 'p': 'Odnun'}
        rows = [
            self._row('order', 3890.0, 10, oid=41342, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt,
                      n=6, arm='14319/332/-|6316/340/-|29102/345/-|8370/348/-|14243/363/-|13468/339/-'),
            self._row('phase', 3892.0, 11, oid=41342, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=6, ph=3),
            self._row('order', 3961.8, 12, oid=43087, f='Harkonnen', type='Defense(ent.Structure)', prio=5, n=5),
            self._row('ocan', 3961.85, 13, oid=41342, f='Harkonnen', sa='Annex', ph=3, n=5, tgt=tgt, by=43087, bt=2, bp=5, bn=5, sh=4),
            self._row('end', 3961.85, 14, oid=41342, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=5, ph=3, why='Cancel'),
            self._row('stop', 3961.85, 15, oid=41342, f='Harkonnen', src='<none>', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=5, ph=3, why='Cancel'),
        ]
        a = sp.attribute_orders(rows, only_cancelled=True)[0]
        self.assertEqual(a['status'], 'possible_interference')
        self.assertIsNone(a['observed_cause'])
        self.assertFalse(a['killed_by_overlap'])
        self.assertIsNone(a['stop_src'])
        self.assertEqual(a['elapsed_s'], 71.8)
        self.assertIn('sunk cost', a['elapsed_note'])
        self.assertEqual(len(a['possible_interference']), 1)
        ov = a['possible_interference'][0]
        self.assertEqual((ov['kind'], ov['by'], ov['by_type'], ov['bp'], ov['sh'], ov['n']),
                         ('order_overlap', 43087, 'Defense', 5, 4, 5))
        self.assertFalse(ov['kept_after'])

    def test_uleave_is_separated_from_concurrent_ocan_and_defense_orders(self):
        tgt = {'id': 1109, 'k': 'Village', 'o': None, 'p': 'Odnun'}
        rows = [
            self._row('order', 4419.5, 1, oid=55306, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt,
                      n=8, arm='29325/296/-|14319/300/-|45631/301/-|22096/302/-|23130/304/-|28440/305/-|8127/309/-|29102/313/-'),
            self._row('phase', 4422.0, 2, oid=55306, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=8, ph=3),
            self._row('tkeep', 4470.53, 3, f='Harkonnen', a={'id': 29325}, n=7, ph=3),
            self._row('order', 4470.53, 4, oid=56530, f='Harkonnen', type='Defense(ent.Structure)', prio=10, n=11),
            self._row('order', 4470.53, 5, oid=56555, f='Harkonnen', type='Defense(ent.Structure)', prio=5, n=2),
            self._row('ocan', 4470.95, 6, oid=55306, f='Harkonnen', sa='Annex', ph=3, n=7, tgt=tgt, by=56555, bt=2, bp=5, bn=2, sh=1),
            self._row('phase', 4471.00, 7, oid=56555, f='Harkonnen', type='Defense(ent.Structure)', n=2, ph=2),
            # tkeep for unit 23130 in ph=2 n=1 belongs to 56555, not 55306 (ph=3)
            self._row('tkeep', 4471.00, 8, f='Harkonnen', a={'id': 23130}, n=1, ph=2),
            self._row('order', 4471.00, 9, oid=56579, f='Harkonnen', type='Defense(ent.Structure)', prio=10, n=13),
            self._row('end', 4471.00, 10, oid=55306, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt,
                      n=5, ph=3, why='Cancel', arm='45631/326/-|22096/313/-|28440/318/-|8127/296/-|29102/307/-'),
            self._row('stop', 4471.00, 11, oid=55306, f='Harkonnen', src='AIOrder.removeUnit', type='Military', act='ArmySiege',
                      sa='Annex', tgt=tgt, n=5, ph=3, why='Cancel'),
            self._row('uleave', 4471.00, 12, oid=55306, f='Harkonnen', via='removeUnit', ph=3, n=6, tgt=tgt, arm='14319/324/-'),
        ]
        a = sp.attribute_orders(rows, only_cancelled=True)[0]
        self.assertEqual(a['status'], 'observed')
        self.assertEqual(a['observed_cause']['kind'], 'unit_removal')
        self.assertEqual(a['observed_cause']['armies'], [14319])
        pi_kinds = {(x['kind'], x.get('by') or x.get('army_id')) for x in a['possible_interference']}
        self.assertIn(('order_overlap', 56555), pi_kinds)
        self.assertIn(('survived_trim', 29325), pi_kinds)
        self.assertNotIn(('survived_trim', 23130), pi_kinds)
        self.assertIn(('concurrent_order', 56530), pi_kinds)
        self.assertIn(('concurrent_order', 56579), pi_kinds)
        self.assertTrue(next(x for x in a['possible_interference'] if x['kind'] == 'order_overlap')['kept_after'])

    def test_council_war_to_peace_truce_is_observed_diplomatic_cause_and_not_bad_action(self):
        tgt = {'id': 1109, 'k': 'Village', 'o': 'Fremen', 'p': 'Odnun'}
        rows = [
            self._row('order', 5373.0, 1, oid=68572, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=6),
            self._row('dstat', 5403.14, 2, f='Harkonnen', to='Atreides', st0='War', st1='Peace'),
            self._row('dtrt', 5403.14, 3, f='Harkonnen', to='Atreides', k='ImproveRelations', st0='War', st1='Peace'),
            self._row('dstat', 5403.14, 4, f='Harkonnen', to='Fremen', st0='War', st1='Peace'),
            self._row('end', 5403.14, 5, oid=68572, f='Harkonnen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, tf='Fremen', n=6, ph=3, why='Cancel'),
            self._row('stop', 5403.14, 6, oid=68572, f='Harkonnen', src='AIOrders.onEvent', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, tf='Fremen', n=6, ph=3, why='Cancel'),
            self._row('dtrt', 5403.14, 7, f='Harkonnen', to='Fremen', k='ImproveRelations', st0='War', st1='Peace'),
            self._row('cnr', 5403.14, 8, n=9, r='DiplomaticCongresses', v0=295, v1=32, wi=0, wk='Harkonnen'),
            self._row('cnv', 5403.14, 9, n=9, r='DiplomaticCongresses', f='Fremen', v=260, w=True),
        ]
        a = sp.attribute_orders(rows, only_cancelled=True)[0]
        self.assertEqual(a['status'], 'observed')
        self.assertEqual(a['elapsed_s'], 30.1)
        oc = a['observed_cause']
        self.assertEqual(oc['kind'], 'diplomatic_truce')
        self.assertEqual(oc['parties'], ['Fremen', 'Harkonnen'])
        self.assertEqual(oc['council']['resolution'], 'DiplomaticCongresses')
        self.assertEqual(oc['council']['n'], 9)
        self.assertTrue(all({t['f'], t['to']} == {'Harkonnen', 'Fremen'} for t in oc['transitions']))
        # In full push review: present in order_cancels, NOT flagged as actor's bad action in ledger
        raw = [{k: v for k, v in r.items() if k not in ('_line', '_session')} for r in rows]
        rev = sr.review(prep(*(race_rows(10.0, h=21000.0) + raw + race_rows(5500.0, h=21500.0) + [win(5600.0)])))
        self.assertFalse(any(e['kind'] in ('siege_cancelled_early', 'siege_abandoned') for e in rev['push']['ledger']['Harkonnen']))
        self.assertTrue(any(c['oid'] == 68572 and c['observed_cause']['kind'] == 'diplomatic_truce' for c in rev['push']['order_cancels']))

    def test_unknown_missing_evidence_and_session_isolation(self):
        tgt = {'id': 5, 'k': 'Village', 'o': None, 'p': 'V'}
        rows = [
            self._row('order', 10.0, 1, session=1, oid=1, f='Fremen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=4),
            self._row('end', 25.0, 2, session=1, oid=1, f='Fremen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=4, ph=3, why='Cancel'),
            # Same oid=1 in session 2 has an ocan; it must not leak into session 1
            self._row('order', 10.0, 3, session=2, oid=1, f='Fremen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=4),
            self._row('ocan', 25.0, 4, session=2, oid=1, f='Fremen', sa='Annex', ph=3, n=4, tgt=tgt, by=99, bt=2, bp=5, bn=3, sh=2),
            self._row('end', 25.0, 5, session=2, oid=1, f='Fremen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=4, ph=3, why='Cancel'),
        ]
        res = {(a['session'], a['oid']): a for a in sp.attribute_orders(rows, only_cancelled=True)}
        self.assertEqual(res[(1, 1)]['status'], 'unknown')
        self.assertIsNone(res[(1, 1)]['observed_cause'])
        self.assertEqual(res[(1, 1)]['possible_interference'], [])
        self.assertEqual(res[(2, 1)]['status'], 'possible_interference')

    def test_sinc_stop_rc_is_observed_and_excluded_from_siege_abandoned(self):
        tgt = {'id': 77, 'k': 'Village', 'o': None, 'p': 'Eynun'}
        rows = [
            self._row('order', 20.0, 1, oid=901, f='Fremen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=5),
            self._row('ocan', 30.0, 2, oid=901, f='Fremen', sa='Annex', ph=3, n=5, tgt=tgt, by=902, bt=2, bp=5, bn=2, sh=1),
            self._row('end', 55.0, 3, oid=901, f='Fremen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=5, ph=5, why='Cancel'),
            self._row('stop', 55.0, 4, oid=901, f='Fremen', src='AIUnits.unitMicroManagement', rc='sinc',
                      type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=5, ph=5, why='Cancel'),
        ]
        a = sp.attribute_orders(rows, only_cancelled=True)[0]
        self.assertEqual(a['status'], 'observed')
        self.assertEqual(a['stop_rc'], 'sinc')
        self.assertEqual(a['observed_cause']['kind'], 'retreat_cancel')
        self.assertEqual(a['observed_cause']['rc'], 'sinc')
        self.assertIn('rc sinc', sp.format_attribution(a))
        raw = [{k: v for k, v in r.items() if k not in ('_line', '_session')} for r in rows]
        rev = match(raw)
        self.assertFalse(any(e['kind'] in ('siege_abandoned', 'siege_cancelled_early') for e in rev['push']['ledger']['Fremen']))
        self.assertTrue(any(c['oid'] == 901 and c['observed_cause']['kind'] == 'retreat_cancel'
                            and c['observed_cause']['rc'] == 'sinc' for c in rev['push']['order_cancels']))

    def test_non_sinc_stop_rc_is_attributed_not_silently_excluded(self):
        tgt = {'id': 78, 'k': 'Village', 'o': 'Atreides', 'p': 'Lardah'}
        rows = [
            self._row('order', 20.0, 1, oid=905, f='Fremen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=5),
            self._row('end', 50.0, 2, oid=905, f='Fremen', type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=5, ph=5, why='Cancel'),
            self._row('stop', 50.0, 3, oid=905, f='Fremen', src='AIUnits.unitMicroManagement', rc='disengage',
                      type='Military', act='ArmySiege', sa='Annex', tgt=tgt, n=5, ph=5, why='Cancel'),
        ]
        a = sp.attribute_orders(rows, only_cancelled=True)[0]
        self.assertEqual(a['status'], 'observed')
        self.assertEqual(a['stop_rc'], 'disengage')
        self.assertEqual(a['observed_cause']['kind'], 'retreat_cancel')
        raw = [{k: v for k, v in r.items() if k not in ('_line', '_session')} for r in rows]
        led = match(raw)['push']['ledger']['Fremen']
        e = next(x for x in led if x['kind'] == 'siege_abandoned')
        self.assertIn('rc disengage', e['reason'])


if __name__ == '__main__':
    unittest.main()
