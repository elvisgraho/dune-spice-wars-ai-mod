"""Offline synthetic tests for tools/bench.py §1 validation, binding, quarantine, attempt retention, and replay of
the Normal/Insane mismatch from the 2026-12-18 reference archive."""
import copy
import datetime
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bench  # noqa: E402
import logarchive  # noqa: E402

REAL_SCEN = bench.SCEN
REF_META = Path(r'c:\Program Files (x86)\Steam\steamapps\common\D4X\ai-mod\work\logs\20261218-182515-73d9e4d5-7a2480f67d.meta.json')


def _make_log_bytes(winner='Atreides', g_end=3600, extra_rows=()):
    lines = []
    for f in bench.BASE_FACTIONS:
        lines.append(f'AIMOD {{e : call, fn : Faction.set_isAI, src : Player.__constructor__, f : {f}, a1 : true, r : true, t : 1, g : 0}}')
    for g in range(0, g_end + 1, 300):
        for f in bench.BASE_FACTIONS:
            lines.append(f'AIMOD {{e : snap, f : {f}, armies : 2, structs : 2, sol : 1000, soln : 50, pc : 500, mp : 100, au : 60, inf : 50, t : {g / 5 + 1}, g : {g}}}')
    lines.extend(extra_rows)
    if winner is not None:
        lines.append(f'AIMOD {{e : win, v : Hegemony, f : {winner}, blk : 0, t : {g_end / 5 + 2}, g : {g_end}}}')
    return ('\n'.join(lines) + '\n').encode('utf-8')


def _write_archive(directory, name, raw, scenario, *, revision='aaa111', dirty=False, game_build='26892463',
                   pack_sha='pack1', boot_h1='h1', boot_h2='h2', goals_launch=None, goals_end=None,
                   stop='win', time_cap_real_s=1176, status='bound', omit_meta=False, installed_h1=None,
                   installed_switches=None):
    path = directory / name
    path.write_bytes(raw)
    if omit_meta:
        return path
    now = datetime.datetime(2026, 12, 19, 10, 0, tzinfo=datetime.timezone.utc)
    boots = {'hlboot.dat': boot_h1, 'hlbootdx.dat': boot_h2}
    pack = {'name': 'res.compressed1.pak', 'sha256': pack_sha, 'kind': 'testbed', 'base': []}
    launch = logarchive.launch_record('bench_run', scenario, {'revision': revision, 'dirty': dirty, 'dirty_files': 0, 'dirty_sha256': None},
                                      pack, boots, goals_launch, now, game_build=game_build)
    launch['status'] = status
    launch['match'] = {'minutes': round(time_cap_real_s / 60, 1), 'time_cap_real_s': time_cap_real_s,
                       'stop': stop, 'goals_sha256_at_end': goals_end} if status == 'bound' else None
    inst_h1 = boot_h1 if installed_h1 is None else installed_h1
    inst_sw = (scenario.get('switches') or {}) if installed_switches is None else installed_switches
    meta = {
        'format': 3,
        'content_sha256': logarchive.digest(raw),
        'content_bytes': len(raw),
        'crumbs': None,
        'crumbs_sha256': None,
        'source_map_matches_build': True,
        'game_build': game_build,
        'installed_boots': {
            'hlboot.dat': {'patched': inst_h1, 'patches': ['ai-log'], 'switches': inst_sw},
            'hlbootdx.dat': {'patched': boot_h2, 'patches': ['ai-log'], 'switches': inst_sw},
        },
        'launch': launch,
        'health': 'HEALTH OK: no game exceptions in game.log',
    }
    meta['metadata_sha256'] = logarchive._metadata_digest(meta)
    path.with_suffix('.meta.json').write_text(json.dumps(meta, indent=1), encoding='utf-8')
    return path


def _make_matrix(name='mtest', seed=5705907, rot=0, arm='base', game_min=90):
    arms = {'base': {}, 'focal': {'vanilla_idx': [0, 2, 3]}}
    runs = [{'id': f'enabled-s{seed}-r{rot}-{arm}-0', 'scenario': 'enabled', 'seed': seed,
             'rotation': rot, 'arm': arm, 'rep': 0, 'status': 'pending', 'game_min': game_min, 'attempts': []}]
    return {'name': name, 'created': '2026-12-19T00:00:00', 'speed': 8, 'arms': arms, 'runs': runs}


class BenchValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bench_dir = self.root / 'bench'
        self.scen_out = self.root / 'scen'
        self.logs_dir = self.root / 'logs'
        self.bench_dir.mkdir()
        self.scen_out.mkdir()
        self.logs_dir.mkdir()
        for name in ('bench-enabled.json', 'bench-normal.json'):
            shutil.copy2(REAL_SCEN / name, self.scen_out / name)
        self.p1 = mock.patch.object(bench, 'BENCH', self.bench_dir)
        self.p2 = mock.patch.object(bench, 'SCEN', self.scen_out)
        self.p3 = mock.patch.object(bench, 'LOGS', self.logs_dir)
        self.p1.start()
        self.p2.start()
        self.p3.start()

    def tearDown(self):
        self.p1.stop()
        self.p2.stop()
        self.p3.stop()
        self.tmp.cleanup()

    def _finish_with(self, m, run, raw, scenario, name='a.log', **kw):
        sc_use = copy.deepcopy(scenario)
        cap_s = round(bench.match_minutes(m, run) * 60)
        kw.setdefault('time_cap_real_s', cap_s)
        arch = _write_archive(self.logs_dir, name, raw, sc_use, **kw)
        bench.finish(m, run, arch)
        return arch

    def test_replay_normal_vs_insane_mismatch(self):
        if REF_META.exists():
            launch = json.loads(REF_META.read_text(encoding='utf-8'))['launch']
        else:
            sc_norm, _ = bench.resolve(_make_matrix(), _make_matrix()['runs'][0])
            sc_norm['aiDifficulty'] = 'Normal'
            launch = logarchive.launch_record('normal', sc_norm, {'revision': 'r1', 'dirty': False}, {'sha256': 'p'}, {'hlboot.dat': 'a', 'hlbootdx.dat': 'b'}, None,
                                              datetime.datetime(2026, 12, 18, 19, 0, tzinfo=datetime.timezone.utc))
        m = _make_matrix()
        sc, info = bench.resolve(m, m['runs'][0])  # bench-enabled omits aiDifficulty -> Insane default
        diffs = bench.launch_diff(launch, sc, info)
        self.assertTrue(diffs)
        self.assertTrue(any('difficulty' in d and 'Normal' in d and 'Insane' in d for d in diffs), diffs)

    def test_descriptive_text_ignored_in_launch_diff(self):
        m = _make_matrix()
        run = m['runs'][0]
        sc, info = bench.resolve(m, run)
        sc_copy = copy.deepcopy(sc)
        sc_copy['_doc'] = 'completely different comment'
        sc_copy['name'] = 'renamed_scenario'
        launch = logarchive.launch_record('renamed', sc_copy, {'revision': 'r1', 'dirty': False},
                                          {'sha256': 'p'}, {'hlboot.dat': 'a', 'hlbootdx.dat': 'b'}, None,
                                          datetime.datetime(2026, 12, 19, 0, 0, tzinfo=datetime.timezone.utc))
        self.assertEqual(bench.launch_diff(launch, sc, info), [])

    def test_duplicate_renamed_swapped_grant_unbound_cannot_enter_pair_or_shorten_horizon(self):
        m = _make_matrix()
        base_run = m['runs'][0]
        m['runs'] = [
            copy.deepcopy(base_run) | {'id': 'good', 'seed': 100},
            copy.deepcopy(base_run) | {'id': 'dup_short', 'seed': 101},
            copy.deepcopy(base_run) | {'id': 'swapped_short', 'seed': 102},
            copy.deepcopy(base_run) | {'id': 'grant_short', 'seed': 103},
            copy.deepcopy(base_run) | {'id': 'unbound_short', 'seed': 104},
            copy.deepcopy(base_run) | {'id': 'steering_short', 'seed': 105},
        ]
        # Good run finishes at 60 min (3600 s).
        good_raw = _make_log_bytes(g_end=3600)
        good_sc, good_info = bench.resolve(m, m['runs'][0])
        bench.prep(m, m['runs'][0], good_sc, good_info)
        self._finish_with(m, m['runs'][0], good_raw, good_sc, name='good.log')

        # Duplicate renamed log (exact same content bytes as good.log).
        r1 = m['runs'][1]
        sc1, info1 = bench.resolve(m, r1)
        bench.prep(m, r1, sc1, info1)
        self._finish_with(m, r1, good_raw, sc1, name='renamed_copy.log')

        # Swapped seats, shorter (10 min = 600 s).
        r2 = m['runs'][2]
        sc2, info2 = bench.resolve(m, r2)
        bench.prep(m, r2, sc2, info2)
        sc2_bad = copy.deepcopy(sc2)
        sc2_bad['factions'] = list(reversed(sc2['factions']))
        self._finish_with(m, r2, _make_log_bytes(g_end=600, extra_rows=('AIMOD {e : order, f : Atreides, g : 10, t : 2}',)), sc2_bad, name='swapped.log')

        # Unexpected grant, shorter (10 min).
        r3 = m['runs'][3]
        sc3, info3 = bench.resolve(m, r3)
        bench.prep(m, r3, sc3, info3)
        sc3_bad = copy.deepcopy(sc3)
        sc3_bad['grantDevelopments'] = {'Atreides': ['SecretTech']}
        self._finish_with(m, r3, _make_log_bytes(g_end=600, extra_rows=('AIMOD {e : order, f : Atreides, g : 20, t : 4}',)), sc3_bad, name='grant.log')

        # Unbound log (no meta.json), shorter (10 min).
        r4 = m['runs'][4]
        sc4, info4 = bench.resolve(m, r4)
        bench.prep(m, r4, sc4, info4)
        self._finish_with(m, r4, _make_log_bytes(g_end=600, extra_rows=('AIMOD {e : order, f : Atreides, g : 30, t : 6}',)), sc4, name='unbound.log', omit_meta=True)

        # Unexpected steering, shorter (10 min).
        r5 = m['runs'][5]
        sc5, info5 = bench.resolve(m, r5)
        bench.prep(m, r5, sc5, info5)
        self._finish_with(m, r5, _make_log_bytes(g_end=600, extra_rows=('AIMOD {e : order, f : Atreides, g : 40, t : 8}',)), sc5, name='steering.log', goals_launch='deadbeef')

        recs, horizon, comparable, quarantined = bench.collect_checked(m, 'enabled', None)
        self.assertEqual([r['id'] for r in comparable], ['good'])
        # Horizon MUST come from good (60 min), NOT from any quarantined 10-min run!
        self.assertEqual(horizon, 60)
        q_by_id = {r['id']: set(v['categories']) for r, v in quarantined}
        self.assertEqual(q_by_id['dup_short'], {'duplicate'})
        self.assertEqual(q_by_id['swapped_short'], {'launch_mismatch'})
        self.assertEqual(q_by_id['grant_short'], {'launch_mismatch'})
        self.assertEqual(q_by_id['unbound_short'], {'missing_binding'})
        self.assertEqual(q_by_id['steering_short'], {'unexpected_steering'})
        self.assertTrue(all(x['run']['id'] == 'good' for x in recs))

    def test_clean_timeout_stays_in_attempt_count_with_null_reward(self):
        m = _make_matrix()
        run = m['runs'][0]
        sc, info = bench.resolve(m, run)
        bench.prep(m, run, sc, info)
        self._finish_with(m, run, _make_log_bytes(winner=None, g_end=3600), sc, name='timeout.log', stop='time')
        self.assertEqual(run['outcome']['category'], 'censored')
        self.assertEqual(run['outcome']['reason'], 'timeout')
        self.assertIsNone(run['outcome']['reward'])
        self.assertTrue(run['comparable'])
        summary = bench.attempt_summary(m['runs'])
        self.assertEqual(summary['aaa111']['attempts'], 1)
        self.assertEqual(summary['aaa111']['timeouts'], 1)
        self.assertEqual(summary['aaa111']['wins'], 0)
        recs, _, _, _ = bench.collect_checked(m, 'enabled', None)
        self.assertTrue(all(x['m']['win'] is None for x in recs))

    def test_retry_preserves_failed_attempt_and_binding_mismatch_quarantines(self):
        m = _make_matrix()
        run = m['runs'][0]
        sc, info = bench.resolve(m, run)
        intended = {'game_build': '26892463', 'revision': 'aaa111', 'dirty': False,
                    'pack_sha256': 'pack1', 'boot_sha256': {'hlboot.dat': 'h1', 'hlbootdx.dat': 'h2'}}
        bench.prep(m, run, sc, info, expected_binding=intended)
        bench._record_failed_attempt(run, 'match', rc=2, tail='crash')
        bench.save_matrix(m)
        # Retry: failed attempt must remain in run['attempts'].
        bench.prep(m, run, sc, info, expected_binding=intended)
        self._finish_with(m, run, _make_log_bytes(g_end=3600), sc, name='retry.log', boot_h1='WRONG_HASH')
        self.assertGreaterEqual(len(run['attempts']), 2)
        self.assertTrue(any(a.get('status') == 'failed' and a.get('failed_at') == 'match' for a in run['attempts']))
        self.assertFalse(run['comparable'])
        self.assertIn('binding_mismatch', run['validation']['categories'])
        summary = bench.attempt_summary(m['runs'])
        self.assertEqual(summary['aaa111']['failed'] + summary['unknown']['failed'], 1)
        self.assertEqual(summary['aaa111']['crashes'] + summary['unknown']['crashes'], 1)

    def test_missing_frozen_setup_is_never_reconstructed_from_template(self):
        m = _make_matrix()
        run = m['runs'][0]  # prep NOT called!
        sc, _ = bench.resolve(m, run)
        self._finish_with(m, run, _make_log_bytes(g_end=3600), sc, name='noprep.log')
        self.assertFalse(run['comparable'])
        self.assertIn('missing_setup', run['validation']['categories'])

    def test_cross_matrix_comparison_pairs_whole_matches_and_separates_horizon(self):
        # 4 seeds paired between matrix A and matrix B; one missing pair in B; one censored timeout pair.
        seeds = [5705907, 2718281, 3141592, 1618033]
        ma = _make_matrix(name='revA')
        mb = _make_matrix(name='revB')
        ma['runs'] = []
        mb['runs'] = []
        # Seed 0: A wins Atreides, B wins Fremen (changed_winner).
        # Seed 1: both win Atreides (unchanged_winner).
        # Seed 2: both clean timeout (censored, no winner).
        # Seed 3: A wins Harkonnen, B is missing (missing pair).
        specs = [
            (seeds[0], ('Atreides', 'win', 3600), ('Fremen', 'win', 3600)),
            (seeds[1], ('Atreides', 'win', 3600), ('Atreides', 'win', 3600)),
            (seeds[2], (None, 'time', 3600), (None, 'time', 3600)),
            (seeds[3], ('Harkonnen', 'win', 3600), None),
        ]
        for i, (seed, sa, sb) in enumerate(specs):
            ra = {'id': f'enabled-s{seed}-r0-base-0', 'scenario': 'enabled', 'seed': seed, 'rotation': 0,
                  'arm': 'base', 'rep': 0, 'status': 'pending', 'game_min': 90, 'attempts': []}
            ma['runs'].append(ra)
            sca, infoa = bench.resolve(ma, ra)
            bench.prep(ma, ra, sca, infoa)
            raw_a = _make_log_bytes(winner=sa[0], g_end=sa[2], extra_rows=(f'AIMOD {{e : order, f : Atreides, g : {10 + i}, t : 2}}',))
            self._finish_with(ma, ra, raw_a, sca, name=f'a_{seed}.log', revision='revA111', boot_h1='h1a', stop=sa[1])
            if sb is not None:
                rb = {'id': f'enabled-s{seed}-r0-base-0', 'scenario': 'enabled', 'seed': seed, 'rotation': 0,
                      'arm': 'base', 'rep': 0, 'status': 'pending', 'game_min': 90, 'attempts': []}
                mb['runs'].append(rb)
                scb, infob = bench.resolve(mb, rb)
                bench.prep(mb, rb, scb, infob)
                raw_b = _make_log_bytes(winner=sb[0], g_end=sb[2], extra_rows=(f'AIMOD {{e : order, f : Fremen, g : {20 + i}, t : 4}}',))
                self._finish_with(mb, rb, raw_b, scb, name=f'b_{seed}.log', revision='revB222', boot_h1='h1b', stop=sb[1])

        rep = bench.compare_matrices(ma, mb, scenario='enabled')
        self.assertEqual(rep['paired_matches'], 3)
        self.assertEqual(rep['n_maps'], 3)
        self.assertTrue(rep['exploratory'])
        self.assertEqual(len(rep['missing_pairs']), 1)
        by_f = rep['final']['by_faction']
        self.assertEqual(by_f['Fremen']['paired_wins'], 1)
        self.assertEqual(by_f['Atreides']['paired_losses'], 1)
        self.assertEqual(by_f['Atreides']['unchanged'], 1)
        self.assertEqual(by_f['Harkonnen']['missing'], 1)
        self.assertEqual(by_f['Atreides']['censored'], 1)
        # Short-horizon metrics exclude `win`/`won` and are aggregated by seed.
        sh_keys = {r['key'] for r in rep['short_horizon']['metrics']}
        self.assertNotIn('win', sh_keys)
        self.assertNotIn('won', sh_keys)
        # Attempts retain clean timeouts under each revision.
        self.assertEqual(rep['attempts_a']['revA111']['timeouts'], 1)
        self.assertEqual(rep['attempts_b']['revB222']['timeouts'], 1)
        text = bench.format_matrix_comparison(rep)
        self.assertIn('exploratory: <5 maps', text)
        self.assertIn('Short-horizon metrics', text)

    def test_cross_matrix_flags_identical_log_reused_across_matrices(self):
        ma = _make_matrix(name='revA', seed=5705907)
        mb = _make_matrix(name='revB', seed=5705907)
        raw = _make_log_bytes(winner='Atreides', g_end=3600)
        sca, infoa = bench.resolve(ma, ma['runs'][0])
        bench.prep(ma, ma['runs'][0], sca, infoa)
        self._finish_with(ma, ma['runs'][0], raw, sca, name='shared_a.log', revision='revA111', boot_h1='h1a')
        scb, infob = bench.resolve(mb, mb['runs'][0])
        bench.prep(mb, mb['runs'][0], scb, infob)
        self._finish_with(mb, mb['runs'][0], raw, scb, name='shared_b.log', revision='revB222', boot_h1='h1b')
        rep = bench.compare_matrices(ma, mb, scenario='enabled')
        self.assertEqual(rep['paired_matches'], 0)
        self.assertEqual(len(rep['cross_matrix_duplicates']), 1)

    def test_launch_record_game_build_default_and_binding(self):
        now = datetime.datetime(2026, 12, 19, 10, 0, tzinfo=datetime.timezone.utc)
        sc, _ = bench.resolve(_make_matrix(), _make_matrix()['runs'][0])
        pack = {'sha256': 'pack1'}
        boots = {'hlboot.dat': 'h1', 'hlbootdx.dat': 'h2'}
        # Default stays None for backwards compatibility, and binding flags missing_game_build.
        legacy = logarchive.launch_record('enabled', sc, {'revision': 'r1', 'dirty': False}, pack, boots, None, now)
        self.assertIsNone(legacy['game_build'])
        legacy['status'] = 'bound'
        bi_legacy = bench.binding_issues(bench.effective_binding(legacy, {'installed_boots': {'hlboot.dat': {'patched': 'h1'}, 'hlbootdx.dat': {'patched': 'h2'}}}))
        self.assertIn('missing_game_build', bi_legacy['missing'])
        # Explicit game_build satisfies bench.binding_issues().
        rec = logarchive.launch_record('enabled', sc, {'revision': 'r1', 'dirty': False}, pack, boots, None, now, game_build='26892463')
        self.assertEqual(rec['game_build'], '26892463')
        rec['status'] = 'bound'
        bi = bench.binding_issues(bench.effective_binding(rec, {'installed_boots': {'hlboot.dat': {'patched': 'h1'}, 'hlbootdx.dat': {'patched': 'h2'}}}),
                                  expected={'game_build': '26892463'})
        self.assertEqual(bi, {'missing': [], 'mismatch': [], 'steering': []})
        # Also verify mod.capture_launch passes BASELINE['steam_build_id'] without invoking mod.cmd.
        import mod
        with mock.patch.object(logarchive, 'git_state', return_value={'revision': 'r1', 'dirty': False}):
            cap = mod.capture_launch({'scenario': 'enabled', 'pack': pack, 'boot': {'hlboot.dat': {'patched': 'h1'}, 'hlbootdx.dat': {'patched': 'h2'}}}, sc)
        self.assertEqual(cap['game_build'], mod.BASELINE['steam_build_id'])


if __name__ == '__main__':
    unittest.main()
