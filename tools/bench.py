"""Competitive benchmark runner (docs/TESTBED.md "Benchmark"): a matrix of (scenario, seed, seating rotation, arm) runs, the
exact `mod.cmd` commands for each, and the paired comparison of two arms from the archived logs.

    bench.py new NAME [--tier pilot|standard|late|enabled] [--vanilla] [--focal]  write work/bench/NAME.json
    bench.py plan NAME [--only ID ...] [--limit N] [--run]                        print the commands (--run: execute, one at a time)
    bench.py prep NAME ID                                                         freeze scenario + expected run identity
    bench.py finish NAME ID [--archive LOG]                                       attach an archive, validate, write metrics
    bench.py status NAME                                                          runs done / comparable / quarantined / attempts
    bench.py report NAME [--a base --b exp | --ctrl] [--horizon MIN] [--scenario S]  paired comparison (aggregated within seed)
    bench.py compare MAT_A MAT_B [--scenario S] [--horizon MIN] [--json]          cross-matrix comparison (whole matches)

A run is one match: seed (`seed N` in the O macro: the map), rotation (the four factions' order and so the slot indexes,
rotated left by r; humanSlot stays 1), arm (`base`: every faction runs the mod; `mixed`: VANILLA_FACTIONS on the faction at list index
`vanilla_idx`; `focal`: one mod seat, the human slot, against three vanilla seats). One matrix is one build: to compare two builds,
run the same matrix at two git revisions and compare both matrices. Nothing here runs in parallel and nothing runs without --run.
Metrics: tools/benchmetrics.py."""
import argparse
import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import benchmetrics  # noqa: E402
import logarchive  # noqa: E402
import matchoutcome  # noqa: E402

MOD = TOOLS.parent
BENCH = MOD / 'work' / 'bench'
SCEN = MOD / 'testbed' / 'scenarios'
LOGS = MOD / 'work' / 'logs'
RUN_SCENARIO = 'bench_run'  # the generated overlay `testbed on --scenario` reads
BASE_FACTIONS = ['Atreides', 'Harkonnen', 'Smugglers', 'Fremen']
HUMAN_SLOT = 1
SEEDS = [5705907, 2718281, 3141592, 1618033]  # 5705907 is the map every archive since 2026-10-27 was played on
SCENARIOS = {'normal': ('bench-normal', 90), 'late': ('bench-late', 150), 'adv': ('bench-late-adv', 90),
             'enabled': ('bench-enabled', 90)}  # file, game min (a cap: an enabled victory ends the match earlier)
RATE = 4.6        # game s per real s at speed 8 (fast archive 20261216-141526 measured 4.56; 131648 measured 5.5)
OVERHEAD_MIN = 4  # per run, outside `match N`: testbed on (re-patch), Steam launch + menu + load, close, log, metrics
EARLY_RATE = 3.75  # mod.py EARLY_RATE: a `lateMinutes` of m means m * 60 * 3.75 game s
TIERS = {  # scenarios, seeds, rotations, reps
    'pilot': (['normal'], SEEDS[:1], [0, 1, 2, 3], 1),
    'standard': (['normal'], SEEDS[:3], [0, 1, 2, 3], 1),
    'late': (['late'], SEEDS[:2], [0, 1, 2, 3], 1),
    'enabled': (['enabled'], SEEDS[:1], [0, 1, 2, 3], 1),  # bench-enabled: Hegemony, Political, Economy victories unblocked
}
LATE_BOOST_MACRO = ['resAll Hegemony 8000', 'res Hegemony 14000', 'speed 4']  # late.json's L macro
AI_DIFFICULTIES = ('Easy', 'Normal', 'Hard', 'Insane')
REQUIRED_BOOTS = ('hlboot.dat', 'hlbootdx.dat')
DESCRIPTIVE_KEYS = frozenset({'_doc', 'name'})
SETTINGS_KEYS = (
    'seed', 'factions', 'slot', 'slot_faction', 'controls', 'difficulty', 'fog', 'map_cells',
    'start_resources', 'armies', 'faction_resources', 'resource_caps', 'constants', 'grant_developments',
    'macros', 'speed', 'late_minutes', 'blocking', 'allow_victories', 'blocked_victories',
    'enabled_victories', 'switches', 'forced', 'roleplay', 'time_cap_real_s',
)
DAMAGE_REASONS = frozenset({'truncated', 'unknown_winner', 'missing_hook', 'no_session'})


def die(msg):
    print('ERROR: ' + msg, file=sys.stderr)
    raise SystemExit(2)


def mpath(name):
    return BENCH / f'{name}.json'


def load_matrix(name):
    if not mpath(name).exists():
        die(f'no matrix {mpath(name)} (bench.py new {name})')
    return json.loads(mpath(name).read_text(encoding='utf-8'))


def save_matrix(m):
    BENCH.mkdir(parents=True, exist_ok=True)
    mpath(m['name']).write_text(json.dumps(m, indent=1) + '\n', encoding='utf-8')


def run_by_id(m, rid):
    for r in m['runs']:
        if r['id'] == rid:
            return r
    die(f'no run {rid} in {m["name"]}')


def factions_for(run):
    k = run['rotation'] % len(BASE_FACTIONS)
    return BASE_FACTIONS[k:] + BASE_FACTIONS[:k]


def normalize_difficulty(value):
    """Canonical difficulty level ('Easy'|'Normal'|'Hard'|'Insane'); omitted/empty defaults to 'Insane' (mod.py default)."""
    if value is None or str(value).strip() == '':
        return 'Insane'
    tok = str(value).strip().split()[0]
    for d in AI_DIFFICULTIES:
        if tok.lower() == d.lower():
            return d
    return tok


def _clean_scenario(sc):
    """Scenario dict without descriptive metadata (`_doc`, `name`)."""
    return {k: v for k, v in (sc or {}).items() if k not in DESCRIPTIVE_KEYS}


def scenario_digest(sc):
    """SHA-256 of canonical effective scenario (ignoring `_doc` and `name`)."""
    return logarchive.digest(json.dumps(_clean_scenario(sc), sort_keys=True, separators=(',', ':')).encode('utf-8'))


def _norm_macros(macros):
    if macros is None:
        return None
    return {str(k): [str(line).strip() for line in lines] for k, lines in sorted((macros or {}).items()) if isinstance(lines, list)}


def _norm_switches(switches):
    return {k: v for k, v in (switches or {}).items() if v not in (False, [], None)}


def effective_settings(sc=None, setup=None, time_cap_real_s=None):
    """Canonical effective settings dict combining `logarchive.derive_setup(sc)` and scenario-level keys."""
    has_sc = isinstance(sc, dict)
    clean_sc = _clean_scenario(sc) if has_sc else {}
    if setup is None:
        setup = logarchive.derive_setup(clean_sc) if has_sc else {}
    raw_diff = clean_sc.get('aiDifficulty') if 'aiDifficulty' in clean_sc else setup.get('difficulty')
    blocking = bool(setup.get('blocking'))
    allow = sorted(setup.get('allow_victories') or [])
    blocked = sorted(setup['blocked_victories']) if setup.get('blocked_victories') is not None else None
    enabled = sorted(setup['enabled_victories']) if setup.get('enabled_victories') is not None else None
    return {
        'seed': setup.get('seed'),
        'factions': list(setup.get('factions') or []),
        'slot': setup.get('slot'),
        'slot_faction': setup.get('slot_faction'),
        'controls': dict(setup.get('controls') or {}),
        'difficulty': normalize_difficulty(raw_diff),
        'fog': setup.get('fog') if 'fog' in setup else (not bool(clean_sc.get('noFog')) if has_sc else None),
        'map_cells': clean_sc.get('mapCells') if has_sc else None,
        'start_resources': dict(setup.get('start_resources') or {}) if ('start_resources' in setup or has_sc) else None,
        'armies': dict(setup.get('armies') or {}) if ('armies' in setup or has_sc) else None,
        'faction_resources': dict(setup.get('faction_resources') or {}) if ('faction_resources' in setup or has_sc) else None,
        'resource_caps': dict(clean_sc.get('resourceCaps') or {}) if has_sc else None,
        'constants': dict(setup.get('constants') or {}) if ('constants' in setup or has_sc) else None,
        'grant_developments': dict(setup.get('grant_developments') or {}) if ('grant_developments' in setup or has_sc) else None,
        'macros': _norm_macros(clean_sc.get('macros') or {}) if has_sc else None,
        'speed': setup.get('speed') if 'speed' in setup else clean_sc.get('speed'),
        'late_minutes': (setup.get('late_minutes') if setup.get('late_minutes') is not None else clean_sc.get('lateMinutes')) or 0,
        'blocking': blocking,
        'allow_victories': allow,
        'blocked_victories': blocked,
        'enabled_victories': enabled,
        'switches': _norm_switches(setup.get('switches') or {}),
        'forced': dict(setup.get('forced') or {}),
        'roleplay': setup.get('roleplay') or None,
        'time_cap_real_s': time_cap_real_s,
    }


def resolve(m, run):
    """The scenario of one run: its template overlaid with the seed, the rotated faction list, the arm's
    VANILLA_FACTIONS, an optional L boost; plus the facts the report needs (slot faction, vanilla factions)."""
    arm = m['arms'][run['arm']]
    facs = factions_for(run)
    sc = json.loads((SCEN / f"{SCENARIOS[run['scenario']][0]}.json").read_text(encoding='utf-8'))
    sc['factions'] = facs
    sc['humanSlot'] = HUMAN_SLOT
    sc['macros']['O'] = [f"seed {run['seed']}", 'allFactionsNewGame {humanSlot}']
    sw = {}
    van = [facs[i] for i in arm.get('vanilla_idx', [])]
    if HUMAN_SLOT in arm.get('vanilla_idx', []):  # the slot seat is the one `ai true` turns on: it stays on the mod (focal arm)
        die(f'arm {run["arm"]}: vanilla_idx {HUMAN_SLOT} is the human slot, whose AI reads Medium after `ai true`')
    if van:
        sw['VANILLA_FACTIONS'] = van
    sc['switches'] = sw
    sc['speed'] = run.get('speed', m['speed'])
    if run.get('late_boost_min'):
        sc['macros']['L'] = LATE_BOOST_MACRO
        sc['lateMinutes'] = round(run['late_boost_min'] / EARLY_RATE, 3)
    sc['_doc'] = f"GENERATED by tools/bench.py for run {run['id']} of matrix {m['name']}. Do not edit; `bench.py prep` rewrites it."
    return sc, {'slot': facs[HUMAN_SLOT], 'vanilla': van, 'factions': facs}


def match_minutes(m, run):
    """Real minutes for `mod match`: the game minutes the scenario asks for at the run's measured rate (the 20 min run of
    20261216-141526 logged 5520 game s: 4.56 x 1200 s plus about 45 s of game before the match clock starts)."""
    game_min = run.get('game_min') or SCENARIOS[run['scenario']][1]
    rate = RATE * run.get('speed', m['speed']) / 8
    return round(game_min / rate, 1)


def commands(m, run):
    mod = r'ai-mod\mod.cmd'
    py = r'ai-mod\.venv\Scripts\python.exe'
    return [f'{py} ai-mod\\tools\\bench.py prep {m["name"]} {run["id"]}',
            f'{mod} testbed on --scenario {RUN_SCENARIO}',
            f'{mod} match {match_minutes(m, run)}',
            f'{mod} log --score',
            f'{py} ai-mod\\tools\\bench.py finish {m["name"]} {run["id"]}']


def mod_cmd(*args):
    return subprocess.run([str(MOD / 'mod.cmd'), *args], capture_output=True, text=True, encoding='utf-8', errors='replace')


def game_running():
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq D4X.exe', '/NH'], capture_output=True, text=True).stdout
    return 'D4X.exe' in out


# ---- matrix ---------------------------------------------------------------------------------------------------------

def cmd_new(a):
    if mpath(a.name).exists() and not a.force:
        die(f'{mpath(a.name)} exists (--force replaces it, losing run status)')
    scs, seeds, rots, reps = TIERS[a.tier]
    scs = a.scenarios.split(',') if a.scenarios else scs
    seeds = [int(s) for s in a.seeds.split(',')] if a.seeds else seeds
    rots = [int(r) for r in a.rotations.split(',')] if a.rotations else rots
    reps = a.reps or reps
    for s in scs:
        if s not in SCENARIOS:
            die(f'unknown scenario {s} ({", ".join(SCENARIOS)})')
    arms = {'base': {}}
    if a.vanilla:
        arms['mixed'] = {'vanilla_idx': [0]}
    if a.focal:  # one focal mod seat (the human slot) against three vanilla seats
        arms['focal'] = {'vanilla_idx': [i for i in range(len(BASE_FACTIONS)) if i != HUMAN_SLOT]}
    runs = []
    for sc in scs:
        for arm in arms:
            for seed in seeds:
                for rot in rots:
                    for rep in range(reps):
                        run = {'id': f'{sc}-s{seed}-r{rot}-{arm}-{rep}', 'scenario': sc, 'seed': seed, 'rotation': rot,
                               'arm': arm, 'rep': rep, 'status': 'pending', 'attempts': []}
                        if a.game_min:
                            run['game_min'] = a.game_min
                        runs.append(run)
    if a.interleave:  # the arm alternates every run: every run re-patches the boots
        runs.sort(key=lambda r: (r['scenario'], r['seed'], r['rotation'], r['rep'], r['arm']))
    m = {'name': a.name, 'created': datetime.datetime.now().isoformat(timespec='seconds'), 'speed': 8, 'arms': arms,
         'notes': 'order: blocked by scenario then arm, so the boots are re-patched once per block' if not a.interleave
         else 'order: interleaved, boots re-patched every run', 'runs': runs}
    save_matrix(m)
    print(f'{mpath(a.name)}: {len(runs)} runs; wall time {estimate(m, runs):.1f} h')


def estimate(m, runs):
    return sum(match_minutes(m, r) + OVERHEAD_MIN for r in runs) / 60


def pending(m, only=None, limit=None):
    runs = [r for r in m['runs'] if r['status'] != 'done' and (not only or r['id'] in only)]
    return runs[:limit] if limit else runs


def cmd_plan(a):
    m = load_matrix(a.name)
    runs = pending(m, a.only, a.limit)
    if a.run:
        if game_running():
            die('D4X.exe is running (a match is on?): not starting')
        for r in runs:
            if not run_one(m, r):
                die(f'run {r["id"]} failed; stopping (status in {mpath(a.name)})')
        return
    print(f'# {len(runs)} runs, about {estimate(m, runs):.1f} h; one at a time, game closed before each `testbed on`')
    for r in runs:
        print(f'\n# {r["id"]}  seed {r["seed"]}  seating {factions_for(r)}  arm {r["arm"]}  {match_minutes(m, r)} real min')
        print('\n'.join(commands(m, r)))


def _attempt_snapshot(run):
    """Snapshot the current attempt fields so retries never silently replace a failed/prior attempt."""
    keys = ('status', 'started', 'finished', 'failed_at', 'rc', 'tail', 'archive', 'sha256',
            'health', 'outcome', 'binding', 'validation', 'comparable', 'switches_ok', 'g_end', 'dropped')
    return {k: run[k] for k in keys if k in run}


def _archive_prior_attempt(run):
    """Preserve the prior attempt on `run['attempts']` when retrying or re-finishing."""
    if run.get('status') in ('failed', 'done', 'quarantined') or run.get('archive'):
        snap = _attempt_snapshot(run)
        if snap:
            attempts = run.setdefault('attempts', [])
            if not attempts or attempts[-1] != snap:
                attempts.append(snap)


def _record_failed_attempt(run, label, rc=None, tail=''):
    now = datetime.datetime.now().isoformat(timespec='seconds')
    val = {'comparable': False, 'categories': ['failed_start'], 'issues': [f'status:failed@{label}'], 'sha256': None}
    run.update(status='failed', failed_at=label, rc=rc, tail=tail, comparable=False, validation=val, finished=now)
    run.setdefault('attempts', []).append(_attempt_snapshot(run))


def run_one(m, run):
    print(f'== {run["id"]}', flush=True)
    sc, info = resolve(m, run)
    prep(m, run, sc, info)
    for label, args in (('testbed on', ['testbed', 'on', '--scenario', RUN_SCENARIO]),
                        ('match', ['match', str(match_minutes(m, run))])):
        print('  ' + label, flush=True)
        p = mod_cmd(*args)
        if p.returncode:
            _record_failed_attempt(run, label, rc=p.returncode, tail=(p.stdout + p.stderr)[-400:])
            save_matrix(m)
            return False
    p = mod_cmd('log', '--score')
    (BENCH / m['name']).mkdir(parents=True, exist_ok=True)
    (BENCH / m['name'] / f'{run["id"]}.score.txt').write_text(p.stdout, encoding='utf-8')
    mt = re.search(r'^Archive: (.+)$', p.stdout, re.M)
    health = next((ln for ln in p.stdout.splitlines() if ln.startswith('HEALTH')), '')
    if not mt:
        _record_failed_attempt(run, 'archive', rc=p.returncode, tail=p.stdout[-400:])
        save_matrix(m)
        return False
    return finish(m, run, Path(mt.group(1).strip()), health)


def prep(m, run, sc=None, info=None, expected_binding=None):
    """Freeze the resolved scenario and expected run identity on `run`; preserve any prior attempt on retry."""
    _archive_prior_attempt(run)
    if sc is None:
        sc, info = resolve(m, run)
    BENCH.joinpath(m['name']).mkdir(parents=True, exist_ok=True)
    text = json.dumps(sc, indent=2) + '\n'
    scen_file = BENCH / m['name'] / f'{run["id"]}.scenario.json'
    (SCEN / f'{RUN_SCENARIO}.json').write_text(text, encoding='utf-8')
    scen_file.write_text(text, encoding='utf-8')
    cap_s = round(match_minutes(m, run) * 60)
    expected = {
        'scenario': _clean_scenario(sc),
        'scenario_sha256': scenario_digest(sc),
        'settings': effective_settings(sc, time_cap_real_s=cap_s),
        'info': dict(info),
        'time_cap_real_s': cap_s,
    }
    bind = expected_binding if expected_binding is not None else (run.get('intended_binding') or m.get('intended_binding'))
    if bind:
        expected['binding'] = dict(bind)
    for k in ('failed_at', 'rc', 'tail', 'archive', 'sha256', 'outcome', 'binding', 'validation', 'comparable', 'finished'):
        run.pop(k, None)
    run.update(info, status='running', started=datetime.datetime.now().isoformat(timespec='seconds'),
               minutes=match_minutes(m, run), scenario_file=str(scen_file), expected=expected)
    save_matrix(m)


def expected_for_run(m, run):
    """Frozen (scenario, info, settings, expected_binding) from `prep` (or saved scenario_file).
    Never reconstructs expectations from today's template."""
    exp = run.get('expected')
    if isinstance(exp, dict) and isinstance(exp.get('scenario'), dict):
        settings = exp.get('settings') or effective_settings(exp['scenario'], time_cap_real_s=exp.get('time_cap_real_s'))
        info = exp.get('info') or {k: run.get(k) for k in ('slot', 'vanilla', 'factions') if k in run}
        return exp['scenario'], info, settings, exp.get('binding') or run.get('intended_binding') or m.get('intended_binding')
    sf = run.get('scenario_file')
    if sf and Path(sf).exists():
        sc = _clean_scenario(json.loads(Path(sf).read_text(encoding='utf-8')))
        setup = logarchive.derive_setup(sc)
        vanilla = list((setup.get('switches') or {}).get('VANILLA_FACTIONS') or [])
        info = {'slot': setup.get('slot_faction'), 'vanilla': vanilla, 'factions': list(setup.get('factions') or [])}
        return sc, info, effective_settings(sc, setup=setup), run.get('intended_binding') or m.get('intended_binding')
    return None, None, None, run.get('intended_binding') or m.get('intended_binding')


def expected_switches(sc):
    return _norm_switches((sc or {}).get('switches', {}))


def effective_binding(launch, meta=None):
    """Extract actual runtime binding (game build, revision, dirty state, pack, both boot hashes, steering hashes)."""
    git = (launch or {}).get('git') or {}
    pack = (launch or {}).get('pack')
    boot_sha = dict((launch or {}).get('boot_sha256') or {})
    installed = (meta or {}).get('installed_boots') or {}
    installed_sha = {n: (rec or {}).get('patched') for n, rec in installed.items()} if isinstance(installed, dict) else {}
    game_build = ((launch or {}).get('game_build')
                  or (pack.get('game_build') if isinstance(pack, dict) else None)
                  or (meta or {}).get('game_build'))
    return {
        'status': (launch or {}).get('status', 'unknown'),
        'game_build': game_build,
        'revision': git.get('revision'),
        'dirty': git.get('dirty'),
        'dirty_sha256': git.get('dirty_sha256'),
        'pack': dict(pack) if isinstance(pack, dict) else pack,
        'boot_sha256': boot_sha,
        'installed_boot_sha256': installed_sha,
        'goals_sha256_at_launch': (launch or {}).get('goals_sha256_at_launch'),
        'goals_sha256_at_end': ((launch or {}).get('match') or {}).get('goals_sha256_at_end'),
    }


def binding_issues(binding, expected=None):
    """Validate actual binding completeness, launch-vs-installed boot hashes, steering, and intended build match.
    Returns {'missing': [str], 'mismatch': [str], 'steering': [str]}."""
    missing, mismatch, steering = [], [], []
    if not isinstance(binding, dict):
        return {'missing': ['missing_launch'], 'mismatch': [], 'steering': []}
    st = binding.get('status')
    if st != 'bound':
        missing.append(f'launch_status:{st or "unknown"}')
    if not binding.get('game_build'):
        missing.append('missing_game_build')
    if not binding.get('revision'):
        missing.append('missing_revision')
    if binding.get('dirty') is None:
        missing.append('missing_dirty_state')
    pack = binding.get('pack')
    if not isinstance(pack, dict) or not pack.get('sha256'):
        missing.append('missing_pack')
    boots = binding.get('boot_sha256') or {}
    for bn in REQUIRED_BOOTS:
        if not boots.get(bn):
            missing.append(f'missing_boot:{bn}')
    inst = binding.get('installed_boot_sha256') or {}
    if not inst:
        missing.append('missing_installed_boots')
    else:
        for bn, h in sorted(boots.items()):
            if bn not in inst:
                missing.append(f'missing_installed_boot:{bn}')
            elif inst[bn] != h:
                mismatch.append(f'installed_boot:{bn} launch {str(h)[:10]} != installed {str(inst[bn])[:10]}')
        for bn in sorted(inst):
            if bn not in boots:
                mismatch.append(f'installed_boot_unlisted:{bn}')
    # Compare against intended build binding (candidate and baseline boots may differ per run).
    if isinstance(expected, dict):
        if expected.get('game_build') is not None and binding.get('game_build') != expected.get('game_build'):
            mismatch.append(f'game_build: got {binding.get("game_build")!r} != intended {expected.get("game_build")!r}')
        if expected.get('revision') is not None and binding.get('revision') != expected.get('revision'):
            mismatch.append(f'revision: got {binding.get("revision")!r} != intended {expected.get("revision")!r}')
        if expected.get('dirty') is not None and binding.get('dirty') != expected.get('dirty'):
            mismatch.append(f'dirty: got {binding.get("dirty")!r} != intended {expected.get("dirty")!r}')
        exp_pack = expected.get('pack_sha256') or ((expected.get('pack') or {}).get('sha256') if isinstance(expected.get('pack'), dict) else None)
        got_pack = pack.get('sha256') if isinstance(pack, dict) else None
        if exp_pack is not None and got_pack != exp_pack:
            mismatch.append(f'pack_sha256: got {got_pack!r} != intended {exp_pack!r}')
        exp_boots = expected.get('boot_sha256')
        if isinstance(exp_boots, dict):
            for bn, eh in sorted(exp_boots.items()):
                if boots.get(bn) != eh:
                    mismatch.append(f'boot:{bn} got {str(boots.get(bn))[:10]} != intended {str(eh)[:10]}')
            for bn in sorted(set(boots) - set(exp_boots)):
                mismatch.append(f'unexpected_boot:{bn}')
    # Steering: unexpected goals file at launch or end, or mid-run change.
    gl = binding.get('goals_sha256_at_launch')
    ge = binding.get('goals_sha256_at_end')
    exp_goals = expected.get('goals_sha256') if isinstance(expected, dict) else None
    allow_steering = bool(expected.get('allow_steering')) if isinstance(expected, dict) else False
    if not allow_steering:
        if gl is not None and gl != exp_goals:
            steering.append(f'goals_at_launch:{str(gl)[:10]}')
        if ge is not None and ge != exp_goals:
            steering.append(f'goals_at_end:{str(ge)[:10]}')
    if gl != ge:
        steering.append(f'goals_changed:{str(gl)[:10]}->{str(ge)[:10]}')
    return {'missing': missing, 'mismatch': mismatch, 'steering': steering}


def launch_diff(launch, sc, info=None, expected_settings=None, time_cap_real_s=None):
    """Compare archive's bound launch record against effective expected settings.
    Returns [] when it agrees, list of difference strings when it differs, or None when launch (or expected scenario) is absent."""
    if not launch:
        return None
    if expected_settings is None and not isinstance(sc, dict):
        return None
    want = dict(expected_settings) if expected_settings is not None else effective_settings(sc, time_cap_real_s=time_cap_real_s)
    if info and expected_settings is None:
        want['factions'] = list(info.get('factions', want['factions']))
        want['slot_faction'] = info.get('slot', want['slot_faction'])
        want['controls'] = {f: ('vanilla' if f in info.get('vanilla', []) else 'mod') for f in want['factions']}
    got_sc = launch.get('scenario') if isinstance(launch.get('scenario'), dict) else None
    got_cap = (launch.get('match') or {}).get('time_cap_real_s')
    got = effective_settings(got_sc, setup=launch.get('setup') or {}, time_cap_real_s=got_cap)
    diffs = []
    for k in SETTINGS_KEYS:
        if k == 'time_cap_real_s' and want.get(k) is None:
            continue
        if got.get(k) != want.get(k):
            diffs.append(f'{k}: launched {got.get(k)!r}, asked {want.get(k)!r}')
    return diffs


def read_outcome(archive, events, sc, info, expected_settings=None, meta=None, inspection=None):
    """The outcome record of the run's match: the session `benchmetrics.load` read, classified from its `win` row
    (tools/matchoutcome.py). Keeps category, reason, winner, reward, flags, cohort, binding, and launch check."""
    rec = matchoutcome.analyze_archive(archive)
    sid = events[0]['_session'] if events else None
    s = next((x for x in rec['sessions'] if x['session'] == sid), None)
    if inspection is None:
        inspection = logarchive.inspect_archive(Path(archive))
    if meta is None:
        meta = inspection.get('metadata') or {}
    launch = logarchive.launch_facts(inspection)
    binding = effective_binding(launch, meta)
    ldiff = launch_diff(launch, sc, info, expected_settings=expected_settings) if launch else None
    if s is None:
        return {'category': 'censored', 'reason': 'no_session', 'winner': None, 'victory': None, 'reward': None,
                'flags': ['no_rows'], 'clean': False, 'sha256': rec['sha256'], 'launch': rec['launch'],
                'build': rec['build'], 'dirty': rec.get('dirty'), 'sessions': len(rec['sessions']),
                'launch_diff': ldiff, 'binding': binding}
    return {'category': s['category'], 'reason': s['reason'], 'winner': s['winner'], 'victory': s['victory'], 'blk': s['blk'],
            'g': s['g'], 'ref': s['ref'], 'cut_ref': s['cut_ref'], 'reward': s['reward'], 'flags': s['flags'], 'clean': s['clean'],
            'cohort': s['cohort'], 'issues': s['issues'], 'sessions': len(rec['sessions']), 'sha256': rec['sha256'],
            'launch': rec['launch'], 'build': rec['build'], 'dirty': rec.get('dirty'), 'launch_diff': ldiff,
            'binding': binding, 'engine_routes': s['engine_routes'], 'planner_routes': s['planner_routes']}


def outcome_line(o):
    why = f' ({o["reason"]})' if o.get('reason') else ''
    who = f' {o["victory"]} {o["winner"]}' if o.get('winner') else ''
    diff = o.get('launch_diff')
    return (f'{o["category"]}{why}{who}; flags {",".join(o["flags"]) or "-"}; launch {o["launch"]}'
            + ('' if not diff else f'; LAUNCH DIFFERS: {"; ".join(diff)}'))


def validate_run(run, seen_hashes=None, intended_binding=None):
    """Separate a finished run from a comparable one.
    Returns {'comparable': bool, 'categories': [str], 'issues': [str], 'sha256': str|None}."""
    cats, issues = [], []
    if run.get('status') != 'done':
        cats.append('failed_start')
        issues.append(f'status:{run.get("status")}' + (f'@{run.get("failed_at")}' if run.get('failed_at') else ''))
    if not isinstance(run.get('expected'), dict) and not run.get('scenario_file'):
        cats.append('missing_setup')
        issues.append('missing frozen expected setup (`bench.py prep` not run)')
    o = run.get('outcome') or {}
    sha = run.get('sha256') or o.get('sha256')
    if sha and seen_hashes is not None and sha in seen_hashes:
        cats.append('duplicate')
        issues.append(f'duplicate content sha256 {sha[:12]} (matches {seen_hashes[sha]})')
    binding = run.get('binding') or o.get('binding')
    exp_bind = intended_binding
    if exp_bind is None and isinstance(run.get('expected'), dict):
        exp_bind = run['expected'].get('binding')
    if not binding:
        cats.append('missing_binding')
        issues.append('missing binding record')
    else:
        bi = binding_issues(binding, expected=exp_bind)
        if bi['missing']:
            cats.append('missing_binding')
            issues.extend(bi['missing'])
        if bi['mismatch']:
            cats.append('binding_mismatch')
            issues.extend(bi['mismatch'])
        if bi['steering']:
            cats.append('unexpected_steering')
            issues.extend(bi['steering'])
    ldiff = o.get('launch_diff')
    if ldiff is None and o.get('launch') in ('bound', 'bound_launch_only'):
        cats.append('missing_setup')
        issues.append('launch_diff unavailable (missing expected scenario)')
    elif ldiff:
        cats.append('launch_mismatch')
        issues.extend(ldiff)
    if run.get('switches_ok') is False:
        if 'launch_mismatch' not in cats:
            cats.append('launch_mismatch')
        issues.append('installed switches differ from expected')
    flags = o.get('flags') or []
    reason = o.get('reason')
    sessions = o.get('sessions')
    # Note: clean timeout (`censored` / `timeout` with no damage flags) is NOT a damaged session; it keeps reward=None.
    if flags or reason in DAMAGE_REASONS or (isinstance(sessions, int) and sessions > 1):
        cats.append('damaged_session')
        if flags:
            issues.append(f'flags:{",".join(flags)}')
        if reason in DAMAGE_REASONS:
            issues.append(f'reason:{reason}')
        if isinstance(sessions, int) and sessions > 1:
            issues.append(f'multiple_sessions:{sessions}')
    cats = list(dict.fromkeys(cats))
    return {'comparable': not cats, 'categories': cats, 'issues': issues, 'sha256': sha}


def finish(m, run, archive, health=''):
    """Attach an archive: metrics at full length, frozen-setup check, binding check, duplicate check.
    Never silently replaces a prior attempt; never reconstructs expectations from today's template."""
    archive = Path(archive)
    _archive_prior_attempt(run)
    exp_sc, exp_info, exp_settings, exp_bind = expected_for_run(m, run)
    inspection = logarchive.inspect_archive(archive)
    meta = inspection.get('metadata') or {}
    installed = meta.get('installed_boots') or {}
    got_switches = None
    if 'hlboot.dat' in installed and isinstance(installed['hlboot.dat'], dict):
        got_switches = _norm_switches(installed['hlboot.dat'].get('switches', {}))
    switches_ok = (got_switches == expected_switches(exp_sc)) if (got_switches is not None and exp_sc is not None) else None
    events, dropped = benchmetrics.load(archive)
    outcome = read_outcome(archive, events, exp_sc, exp_info, expected_settings=exp_settings, meta=meta, inspection=inspection)
    res = benchmetrics.metrics(events, outcome=outcome)
    (BENCH / m['name']).mkdir(parents=True, exist_ok=True)
    (BENCH / m['name'] / f'{run["id"]}.metrics.json').write_text(json.dumps(res, indent=1, default=str), encoding='utf-8')
    seat = {f: v['seat'] for f, v in res['factions'].items() if v.get('seat')}
    seen = {}
    for other in m['runs']:
        if other['id'] == run['id']:
            continue
        osh = other.get('sha256') or (other.get('outcome') or {}).get('sha256')
        if osh:
            seen[osh] = other['id']
    info_update = exp_info or {}
    run.update(info_update, status='done', archive=str(archive), sha256=outcome.get('sha256'), health=health,
               dropped=dropped, outcome=outcome, binding=outcome.get('binding'), switches_ok=switches_ok,
               g_end=res['match'].get('g_end'), winner_inferred=res['match'].get('winner_inferred'),
               rate=res['match'].get('rate'), seat=seat,
               finished=datetime.datetime.now().isoformat(timespec='seconds'))
    val = validate_run(run, seen_hashes=seen, intended_binding=exp_bind)
    run['validation'] = val
    run['comparable'] = val['comparable']
    run.setdefault('attempts', []).append(_attempt_snapshot(run))
    save_matrix(m)
    print(f'  outcome: {outcome_line(outcome)}')
    print(f'  comparable: {val["comparable"]}' + ('' if val['comparable'] else f' ({", ".join(val["categories"])}: {"; ".join(val["issues"])})'))
    print(f'  done: {(res["match"].get("g_end") or 0) / 60:.1f} game min, {health or "health not read"}'
          + ('' if switches_ok is not False else f' | SWITCHES DIFFER: archive {got_switches} vs expected {expected_switches(exp_sc)}'))
    return True


def cmd_prep(a):
    m = load_matrix(a.name)
    run = run_by_id(m, a.id)
    prep(m, run)
    print(f'wrote {SCEN / (RUN_SCENARIO + ".json")}: seed {run["seed"]}, factions {run["factions"]}, slot {run["slot"]}, '
          f'vanilla {run["vanilla"]}, diff {run["expected"]["settings"]["difficulty"]}, {match_minutes(m, run)} real min')


def cmd_finish(a):
    m = load_matrix(a.name)
    run = run_by_id(m, a.id)
    if a.archive:
        archive = Path(a.archive)
    else:
        used = {r.get('archive') for r in m['runs']}
        logs = sorted((p for p in LOGS.glob('*.log') if str(p) not in used), key=lambda p: p.stat().st_mtime)
        if not logs:
            die('no unattached archive in work/logs (run `mod.cmd log` first, or pass --archive)')
        archive = logs[-1]
        print(f'newest unattached archive: {archive.name}')
    finish(m, run, archive)


def partition_runs(m, scenario=None):
    """Validate every run for `scenario` (or all scenarios) in order, quarantining duplicates, unbound runs,
    mismatches, missing setup, unexpected steering, damaged sessions, and failed starts.
    Returns (comparable, quarantined)."""
    seen = {}
    comparable, quarantined = [], []
    intended = m.get('intended_binding')
    for r in m['runs']:
        if scenario is not None and r['scenario'] != scenario:
            continue
        val = validate_run(r, seen_hashes=seen, intended_binding=intended)
        sha = val.get('sha256')
        if sha and sha not in seen:
            seen[sha] = r['id']
        if val['comparable']:
            comparable.append(r)
        else:
            quarantined.append((r, val))
    return comparable, quarantined


def attempt_summary(runs):
    """Count every attempt (including retries, crashes, failed starts, timeouts, quarantined runs) per revision."""
    per = {}
    for r in runs:
        attempts = r.get('attempts') or [_attempt_snapshot(r)]
        for att in attempts:
            o = att.get('outcome') or {}
            b = att.get('binding') or o.get('binding') or {}
            rev = b.get('revision') or o.get('build') or 'unknown'
            t = per.setdefault(rev, {'attempts': 0, 'done': 0, 'comparable': 0, 'failed': 0, 'crashes': 0,
                                     'timeouts': 0, 'wins': 0, 'milestones': 0, 'censored': 0, 'dirty': 0,
                                     'quarantine': {}})
            t['attempts'] += 1
            st = att.get('status')
            if st == 'done':
                t['done'] += 1
            elif st == 'failed':
                t['failed'] += 1
            if att.get('comparable'):
                t['comparable'] += 1
            if b.get('dirty') or o.get('dirty'):
                t['dirty'] += 1
            cat, reason = o.get('category'), o.get('reason')
            if cat == 'win':
                t['wins'] += 1
            elif cat == 'milestone':
                t['milestones'] += 1
            elif cat == 'censored':
                t['censored'] += 1
                if reason == 'timeout':
                    t['timeouts'] += 1
                if reason == 'truncated':
                    t['crashes'] += 1
            if 'bad_build' in (o.get('flags') or []) or att.get('failed_at') == 'match':
                t['crashes'] += 1
            val = att.get('validation') or {}
            for c in val.get('categories') or []:
                t['quarantine'][c] = t['quarantine'].get(c, 0) + 1
    return per


def format_attempt_summary(summary):
    lines = ['attempts per revision (includes excluded/quarantined, failed starts, crashes and timeouts):']
    for rev, t in sorted(summary.items()):
        q = ', '.join(f'{k} {v}' for k, v in sorted(t['quarantine'].items())) or '-'
        lines.append(
            f"  {rev[:12]}: attempts {t['attempts']}, done {t['done']}, comparable {t['comparable']}, "
            f"failed {t['failed']}, crashes {t['crashes']}, timeouts {t['timeouts']}, "
            f"wins {t['wins']}, milestones {t['milestones']}, censored {t['censored']}, dirty {t['dirty']}; quarantine {q}"
        )
    return '\n'.join(lines)


def cmd_status(a):
    m = load_matrix(a.name)
    comparable, quarantined = partition_runs(m)
    left = [r for r in m['runs'] if r['status'] != 'done']
    for st in ('done', 'running', 'failed', 'pending'):
        print(f'{st:12} {sum(r["status"] == st for r in m["runs"])}')
    print(f'comparable   {len(comparable)}')
    print(f'quarantined  {len(quarantined)}')
    print(f'about {estimate(m, left):.1f} h left')
    print(format_attempt_summary(attempt_summary(m['runs'])))
    print(outcome_table([r for r in m['runs'] if r['status'] == 'done']))
    for r, val in quarantined:
        if r['status'] in ('done', 'failed'):
            print(f'QUARANTINED {r["id"]} [{",".join(val["categories"])}]: {"; ".join(val["issues"])}')


# ---- report ---------------------------------------------------------------------------------------------------------

def collect_checked(m, scenario, horizon=None):
    """Quarantine incompatible runs BEFORE choosing the horizon, then load per-faction records for comparable runs only.
    Returns (recs, horizon, comparable, quarantined)."""
    comparable, quarantined = partition_runs(m, scenario)
    if horizon is None and comparable:
        ends = [r['g_end'] for r in comparable if r.get('g_end')]
        horizon = int(min(ends) // 300) * 5 if ends else None
    recs = []
    for r in comparable:
        events, _ = benchmetrics.load(r['archive'])
        res = benchmetrics.metrics(events, horizon, outcome=r.get('outcome'))
        for f, mm in res['factions'].items():
            recs.append({'run': r, 'faction': f, 'slot': f == r['slot'], 'ctrl': 'vanilla' if f in r['vanilla'] else 'mod',
                         'm': mm, 'winner_inferred': res['match'].get('winner_inferred')})
    return recs, horizon, comparable, quarantined


def collect(m, scenario, horizon):
    """Per-faction records of comparable runs of a scenario, read at one horizon (game min; default the shortest
    comparable run's, rounded down to 5). Incompatible runs are quarantined before choosing the horizon."""
    recs, horizon, comparable, _ = collect_checked(m, scenario, horizon)
    return recs, horizon, comparable


def outcome_table(runs):
    """Per arm: finished runs by outcome category, censor reasons, damage flags and launch checks. Censored runs have no
    reward; a clean pair needs both runs finished and comparable."""
    per = {}
    for r in runs:
        o = r.get('outcome') or {'category': 'unclassified', 'reason': None, 'flags': [], 'launch': 'unknown'}
        t = per.setdefault(r['arm'], {'runs': 0, 'cat': {}, 'flags': {}, 'differs': 0, 'unbound': 0})
        t['runs'] += 1
        key = o['category'] + (f':{o["reason"]}' if o.get('reason') else '')
        t['cat'][key] = t['cat'].get(key, 0) + 1
        for f in o.get('flags') or []:
            t['flags'][f] = t['flags'].get(f, 0) + 1
        t['differs'] += bool(o.get('launch_diff'))
        t['unbound'] += o.get('launch') not in ('bound', 'bound_launch_only')
    lines = ['outcomes per arm (win = verified `win` row blk 0; milestone = blocked condition, review cut there; censored = no reward):']
    for k, t in sorted(per.items()):
        lines.append(f"  {k}: {t['runs']} runs; " + ', '.join(f'{c} {n}' for c, n in sorted(t['cat'].items()))
                     + f"; flags {', '.join(f'{c} {n}' for c, n in sorted(t['flags'].items())) or '-'}; launch differs {t['differs']}, unbound {t['unbound']}")
    return '\n'.join(lines)


def cmd_report(a):
    m = load_matrix(a.name)
    scenarios = [a.scenario] if a.scenario else sorted({r['scenario'] for r in m['runs']})
    for sc in scenarios:
        recs, horizon, runs, quarantined = collect_checked(m, sc, a.horizon)
        all_sc = [r for r in m['runs'] if r['scenario'] == sc]
        if not runs:
            print(f'\n## {sc}: no comparable runs ({len(quarantined)} quarantined)')
            print(format_attempt_summary(attempt_summary(all_sc)))
            continue
        print(f'\n## {sc}: {len(runs)} comparable runs ({len(quarantined)} quarantined) read to game minute {horizon}; slot faction '
              + ('included' if a.include_slot else 'excluded (its AI reads Medium after `ai true`)'))
        recs = [x for x in recs if a.include_slot or not x['slot'] or x['run']['arm'] == 'focal']
        if a.ctrl:
            units = [{'unit': (sc, x['run']['seed'], x['faction']), 'seed': x['run']['seed'], 'arm': x['ctrl'], 'm': x['m']}
                     for x in recs if x['run']['vanilla']]
            arm_a, arm_b = 'mod', 'vanilla'
        else:
            units = [{'unit': (sc, x['run']['seed'], x['run']['rotation'], x['faction']), 'seed': x['run']['seed'],
                      'arm': x['run']['arm'], 'm': x['m']} for x in recs]
            arm_a, arm_b = a.a, a.b
        rows = benchmetrics.compare_by_seed(units, arm_a, arm_b)
        print(f'paired by {"(seed, faction)" if a.ctrl else "(seed, rotation, faction)"}, aggregated within seed before across-map uncertainty; '
              f'A = {arm_a}, B = {arm_b}')
        print(benchmetrics.format_compare_by_seed(rows, arm_a, arm_b))
        spread = benchmetrics.repeat_spread(units)
        got = {k: v for k, v in spread.items() if v is not None}
        if got:
            print('repeat spread (sd of matches with identical seed, seating, arm): '
                  + ', '.join(f'{k} {v:.2f}' for k, v in got.items()))
        print(outcome_table(runs))
        print(format_attempt_summary(attempt_summary(all_sc)))
        if any(r['arm'] == 'focal' for r in runs):
            print('focal arm: the focal seat is the human slot (AI reads Medium after `ai true`) against three vanilla Insane seats; '
                  'report that limitation with every focal result and do not read it as a head-to-head against an old build')


def match_pair_key(run):
    """Whole-match pairing key: (scenario, seed, rotation, arm, focal_faction, rep)."""
    focal = run.get('slot') if run.get('arm') == 'focal' else None
    if focal is None and run.get('arm') == 'focal':
        focal = factions_for(run)[HUMAN_SLOT]
    return (run['scenario'], run['seed'], run['rotation'], run['arm'], focal, run.get('rep', 0))


def _match_final_transition(ra, rb):
    oa, ob = ra.get('outcome') or {}, rb.get('outcome') or {}
    ca, cb = oa.get('category'), ob.get('category')
    wa = oa.get('winner') if ca == 'win' else None
    wb = ob.get('winner') if cb == 'win' else None
    if ca == 'win' and cb == 'win':
        kind = 'unchanged_winner' if wa == wb else 'changed_winner'
    elif ca == 'win' and cb != 'win':
        kind = 'win_a_only'
    elif ca != 'win' and cb == 'win':
        kind = 'win_b_only'
    elif ca == 'milestone' and cb == 'milestone':
        kind = 'both_milestone'
    elif ca == 'censored' and cb == 'censored':
        kind = 'both_censored'
    elif ca == 'censored':
        kind = 'censored_a'
    else:
        kind = 'censored_b'
    return {
        'pair_key': match_pair_key(ra), 'id_a': ra['id'], 'id_b': rb['id'],
        'seed': ra['seed'], 'rotation': ra['rotation'], 'arm': ra['arm'],
        'focal': ra.get('slot') if ra.get('arm') == 'focal' else None, 'rep': ra.get('rep', 0),
        'cat_a': ca, 'reason_a': oa.get('reason'), 'winner_a': wa, 'victory_a': oa.get('victory'), 'g_end_a': ra.get('g_end'),
        'cat_b': cb, 'reason_b': ob.get('reason'), 'winner_b': wb, 'victory_b': ob.get('victory'), 'g_end_b': rb.get('g_end'),
        'transition': kind,
    }


def _empty_tally():
    return {'paired_wins': 0, 'paired_losses': 0, 'unchanged': 0, 'censored': 0, 'missing': 0}


def compare_matrices(ma, mb, scenario=None, horizon=None):
    """Compare two saved matrices across whole matches paired by (scenario, seed, rotation, arm, focal faction, rep).
    Quarantines incompatible runs in both matrices and cross-matrix duplicate logs BEFORE selecting the short horizon.
    Reports final outcomes (wins/losses/unchanged/missing/censoring by faction and seed) separately from short-horizon
    metrics (aggregated within seed before across-map uncertainty)."""
    comp_a, q_a = partition_runs(ma, scenario)
    comp_b, q_b = partition_runs(mb, scenario)
    qa_map = {match_pair_key(r): (r, v) for r, v in q_a}
    qb_map = {match_pair_key(r): (r, v) for r, v in q_b}
    # Flag exact same archive content reused across matrices.
    sha_a = {}
    for r in comp_a:
        s = r.get('sha256') or (r.get('outcome') or {}).get('sha256')
        if s:
            sha_a[s] = r
    cross_dups = []
    filtered_b = []
    for r in comp_b:
        s = r.get('sha256') or (r.get('outcome') or {}).get('sha256')
        if s and s in sha_a:
            cross_dups.append({'id_a': sha_a[s]['id'], 'id_b': r['id'], 'sha256': s})
            qb_map[match_pair_key(r)] = (r, {'comparable': False, 'categories': ['cross_matrix_duplicate'],
                                             'issues': [f'same content sha256 {s[:12]} as {ma["name"]}:{sha_a[s]["id"]}'], 'sha256': s})
        else:
            filtered_b.append(r)
    comp_b = filtered_b
    by_a = {match_pair_key(r): r for r in comp_a}
    by_b = {match_pair_key(r): r for r in comp_b}
    all_keys = sorted(set(by_a) | set(by_b) | set(qa_map) | set(qb_map), key=str)
    paired_keys = [k for k in all_keys if k in by_a and k in by_b]

    # Missing pairs (absent or quarantined in one or both matrices).
    missing_pairs = []
    for k in all_keys:
        if k in paired_keys:
            continue
        sa = 'comparable' if k in by_a else (f'quarantined:{",".join(qa_map[k][1]["categories"])}' if k in qa_map else 'absent')
        sb = 'comparable' if k in by_b else (f'quarantined:{",".join(qb_map[k][1]["categories"])}' if k in qb_map else 'absent')
        missing_pairs.append({'pair_key': k, 'status_a': sa, 'status_b': sb})

    # Final outcomes: whole-match transitions + per-faction and per-seed tallies.
    matches = []
    by_faction = {}
    by_seed = {}
    for k in paired_keys:
        ra, rb = by_a[k], by_b[k]
        mt = _match_final_transition(ra, rb)
        matches.append(mt)
        sd = by_seed.setdefault(mt['seed'], {'pairs': 0, 'missing': 0, 'censored': 0, 'unchanged_winner': 0,
                                             'changed_winner': 0, 'by_faction': {}})
        sd['pairs'] += 1
        if mt['transition'] == 'unchanged_winner':
            sd['unchanged_winner'] += 1
        elif mt['transition'] == 'changed_winner':
            sd['changed_winner'] += 1
        elif mt['cat_a'] != 'win' or mt['cat_b'] != 'win':
            sd['censored'] += 1
        facs = sorted(set(ra.get('factions') or factions_for(ra)) | set(rb.get('factions') or factions_for(rb)))
        rew_a = (ra.get('outcome') or {}).get('reward')
        rew_b = (rb.get('outcome') or {}).get('reward')
        both_win = (mt['cat_a'] == 'win' and mt['cat_b'] == 'win' and isinstance(rew_a, dict) and isinstance(rew_b, dict))
        for f in facs:
            tf = by_faction.setdefault(f, _empty_tally())
            sf = sd['by_faction'].setdefault(f, _empty_tally())
            if not both_win or f not in rew_a or f not in rew_b:
                tf['censored'] += 1
                sf['censored'] += 1
            elif rew_b[f] > rew_a[f]:
                tf['paired_wins'] += 1
                sf['paired_wins'] += 1
            elif rew_b[f] < rew_a[f]:
                tf['paired_losses'] += 1
                sf['paired_losses'] += 1
            else:
                tf['unchanged'] += 1
                sf['unchanged'] += 1
    for mp in missing_pairs:
        seed = mp['pair_key'][1]
        sd = by_seed.setdefault(seed, {'pairs': 0, 'missing': 0, 'censored': 0, 'unchanged_winner': 0,
                                       'changed_winner': 0, 'by_faction': {}})
        sd['missing'] += 1
        run_ref = by_a.get(mp['pair_key']) or by_b.get(mp['pair_key'])
        if run_ref is None:
            pair_q = qa_map.get(mp['pair_key']) or qb_map.get(mp['pair_key'])
            run_ref = pair_q[0] if pair_q else None
        facs = (run_ref.get('factions') if run_ref else None) or BASE_FACTIONS
        for f in facs:
            by_faction.setdefault(f, _empty_tally())['missing'] += 1
            sd['by_faction'].setdefault(f, _empty_tally())['missing'] += 1

    # Short-horizon metrics (strictly separate from final outcomes; horizon chosen ONLY from paired comparable matches).
    if horizon is None and paired_keys:
        ends = [min(by_a[k]['g_end'], by_b[k]['g_end']) for k in paired_keys if by_a[k].get('g_end') and by_b[k].get('g_end')]
        horizon = int(min(ends) // 300) * 5 if ends else None
    short_units = []
    short_keys = [k for k, _, _ in benchmetrics.HEADLINE if k not in ('win', 'won')]
    if horizon is not None:
        for k in paired_keys:
            for arm_label, r in ((ma['name'], by_a[k]), (mb['name'], by_b[k])):
                events, _ = benchmetrics.load(r['archive'])
                res = benchmetrics.metrics(events, horizon, outcome=None)
                for f, mm in res['factions'].items():
                    short_units.append({'unit': (k, f), 'seed': r['seed'], 'arm': arm_label, 'm': mm})
    short_rows = benchmetrics.compare_by_seed(short_units, ma['name'], mb['name'], keys=short_keys) if short_units else []
    n_maps = len({k[1] for k in paired_keys})

    runs_a = [r for r in ma['runs'] if scenario is None or r['scenario'] == scenario]
    runs_b = [r for r in mb['runs'] if scenario is None or r['scenario'] == scenario]
    return {
        'matrix_a': ma['name'], 'matrix_b': mb['name'], 'scenario': scenario,
        'paired_matches': len(paired_keys), 'n_maps': n_maps, 'exploratory': n_maps < 5,
        'missing_pairs': missing_pairs, 'cross_matrix_duplicates': cross_dups,
        'final': {
            'matches': matches,
            'by_faction': by_faction,
            'by_seed': by_seed,
        },
        'short_horizon': {
            'horizon_min': horizon,
            'metrics': short_rows,
        },
        'attempts_a': attempt_summary(runs_a),
        'attempts_b': attempt_summary(runs_b),
        'quarantined_a': [{'id': r['id'], 'categories': v['categories'], 'issues': v['issues']} for r, v in q_a],
        'quarantined_b': [{'id': r['id'], 'categories': v['categories'], 'issues': v['issues']} for r, v in q_b],
    }


def format_matrix_comparison(rep):
    lines = [
        f"## Cross-matrix comparison: A={rep['matrix_a']} vs B={rep['matrix_b']}"
        + (f" (scenario {rep['scenario']})" if rep.get('scenario') else ''),
        f"paired whole matches: {rep['paired_matches']} across {rep['n_maps']} map(s)"
        + (' [exploratory: <5 maps]' if rep['exploratory'] else '')
        + f"; missing/unpaired: {len(rep['missing_pairs'])}; cross-matrix duplicates: {len(rep['cross_matrix_duplicates'])}",
        '',
        '### Final outcomes (whole matches; unresolved/censored/milestone have no winner)',
        f"  {'faction':12} {'B win':>6} {'B loss':>6} {'same':>6} {'cens':>6} {'miss':>6}",
    ]
    for f, t in sorted(rep['final']['by_faction'].items()):
        lines.append(f"  {f:12} {t['paired_wins']:>6} {t['paired_losses']:>6} {t['unchanged']:>6} {t['censored']:>6} {t['missing']:>6}")
    lines.append('  by seed:')
    for s, sd in sorted(rep['final']['by_seed'].items(), key=lambda kv: str(kv[0])):
        lines.append(f"    s{s}: pairs {sd['pairs']}, unchanged {sd['unchanged_winner']}, changed {sd['changed_winner']}, "
                     f"censored {sd['censored']}, missing {sd['missing']}")
    if rep['missing_pairs']:
        lines.append('  missing/quarantined pairs:')
        for mp in rep['missing_pairs']:
            lines.append(f"    {mp['pair_key']}: A={mp['status_a']}, B={mp['status_b']}")
    if rep['cross_matrix_duplicates']:
        lines.append(f"  cross-matrix duplicates: {rep['cross_matrix_duplicates']}")
    lines.append('')
    sh = rep['short_horizon']
    lines.append(f"### Short-horizon metrics at game minute {sh['horizon_min']} (aggregated within seed; separate from final outcomes)")
    if sh['metrics']:
        lines.append(benchmetrics.format_compare_by_seed(sh['metrics'], rep['matrix_a'], rep['matrix_b']))
    else:
        lines.append('  (no paired short-horizon data)')
    lines.append('')
    lines.append(f"A ({rep['matrix_a']}) " + format_attempt_summary(rep['attempts_a']))
    lines.append(f"B ({rep['matrix_b']}) " + format_attempt_summary(rep['attempts_b']))
    return '\n'.join(lines)


def cmd_compare(a):
    ma, mb = load_matrix(a.matrix_a), load_matrix(a.matrix_b)
    rep = compare_matrices(ma, mb, scenario=a.scenario, horizon=a.horizon)
    if a.json:
        print(json.dumps(rep, indent=1, default=str))
    else:
        print(format_matrix_comparison(rep))


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('new')
    p.add_argument('name')
    p.add_argument('--tier', choices=sorted(TIERS), default='pilot')
    p.add_argument('--scenarios')
    p.add_argument('--seeds')
    p.add_argument('--rotations')
    p.add_argument('--reps', type=int)
    p.add_argument('--vanilla', action='store_true', help='add arm `mixed`: VANILLA_FACTIONS on list index 0')
    p.add_argument('--focal', action='store_true', help='add arm `focal`: the human slot on the mod, the three other seats on VANILLA_FACTIONS')
    p.add_argument('--game-min', type=int, help='game minutes of the time cap per run (default: the scenario\'s)')
    p.add_argument('--interleave', action='store_true')
    p.add_argument('--force', action='store_true')
    p = sub.add_parser('plan')
    p.add_argument('name')
    p.add_argument('--only', nargs='*')
    p.add_argument('--limit', type=int)
    p.add_argument('--run', action='store_true', help='execute: testbed on, match, log, finish, one run after the other')
    for c in ('prep', 'finish'):
        p = sub.add_parser(c)
        p.add_argument('name')
        p.add_argument('id')
        if c == 'finish':
            p.add_argument('--archive')
    p = sub.add_parser('status')
    p.add_argument('name')
    p = sub.add_parser('report')
    p.add_argument('name')
    p.add_argument('--a', default='base')
    p.add_argument('--b', default='mixed')
    p.add_argument('--ctrl', action='store_true', help='in-match A/B: vanilla vs mod factions of the runs that have VANILLA_FACTIONS')
    p.add_argument('--scenario')
    p.add_argument('--horizon', type=int, help='game minutes to read every run to')
    p.add_argument('--include-slot', action='store_true')
    p = sub.add_parser('compare', help='compare two saved matrices across paired whole matches')
    p.add_argument('matrix_a')
    p.add_argument('matrix_b')
    p.add_argument('--scenario')
    p.add_argument('--horizon', type=int, help='short-horizon game minutes (separate from final outcomes)')
    p.add_argument('--json', action='store_true')
    a = ap.parse_args(argv[1:])
    {'new': cmd_new, 'plan': cmd_plan, 'prep': cmd_prep, 'finish': cmd_finish,
     'status': cmd_status, 'report': cmd_report, 'compare': cmd_compare}[a.cmd](a)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
