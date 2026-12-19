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


if __name__ == '__main__':
    unittest.main()
