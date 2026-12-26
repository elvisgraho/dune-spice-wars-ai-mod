"""Pilot check of one archived match (docs/STRATEGY-FEEDBACK.md 7): did the run start from the boots, controls, resources and
victory rules the launch record says? A pure reader of the archive's metadata and prepared rows; no game, no boot.

    python tools/pilotcheck.py work/logs/<archive>.log

Each check is `ok`, `mismatch` or `unknown` (never assumed):
- launch record: bound vs unbound / missing.
- boots: launch boot hashes against installed patched hashes, `ai-log` patch present, source map match.
- controls: mod vs vanilla derived from installed boot `switches.VANILLA_FACTIONS` (matching tools/rules/vgate.py: empty list
  means every seat runs mod; listed factions are gated to vanilla), verified against the launch's `setup.controls`, with
  `set_isAI` activation transitions checked for AI control (presence alone proves nothing: `set_isAI` runs during
  Player.__constructor__ and on vanilla seats too), and conflicting mod-only execution rows flagged on vanilla seats.
- start resources: empty overrides mean the engine supplies the start (not unknown); non-empty overrides are checked against
  effective start stock (override + difficulty bonus on non-slot seats, clamped by storage cap).
- first observed stocks: earliest `snap` stocks per faction, reported separately from start resource overrides.
- victory handling: a `win` row's victory and `blk` against the launch's blocked / enabled lists.
- scenario charter grants and L macro console lines.
"""
import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
SNAP_KEYS = {'Solari': 'sol', 'Plascrete': 'pc', 'Manpower': 'mp', 'Authority': 'au', 'Influence': 'inf'}
# the game clamps a start stock to the resource's storage cap (docs/TESTBED.md: `startResources` above a cap never arrives); a scenario
# `resourceCaps` raises it
BASE_CAPS = {'Authority': 500, 'Influence': 200, 'Manpower': 300, 'Plascrete': 5000}
# `Player.finalize` adds the `faction.startResources` entries, then, for a player that is AI at that moment, ADDS the
# `startResourcesByDifficulty` entry of its aiDifficulty (decompiled; additive, never a replacement). The human slot is not AI at
# finalize (it is switched by `ai true` later), so it gets no bonus. The sum is then clamped by the storage cap.
DIFFICULTY_BONUS = {'Hard': {'Solari': 500, 'Plascrete': 200}, 'Insane': {'Solari': 1000, 'Plascrete': 400}}  # data, per AI seat
AI_DIFFICULTIES = ('Easy', 'Normal', 'Hard', 'Insane')
CHARTER_BY_G = 700.0   # a macro-granted charter must show before the first council has closed (g 600 + margin)
FIRST_S = 30.0   # a snap row this early is the start stock

# Rows emitted ONLY inside vgate-protected decision paths (tools/rules/vgate.py `gate_tick` chain in behave.py, or `gate_site`):
# a faction listed in VANILLA_FACTIONS must never emit these. Verified against behave.py:491-492, econ.py:930, research.py:742.
# `cnest` is excluded: council.py intentionally logs public Governor-forecast rows for all living factions while its decision
# path (`councilobj._objective`) is vanilla_gate-guarded.
MOD_ONLY_EVENTS = frozenset({'vplan', 'bkill', 'raid', 'afocus', 'bres', 'rsteer', 'bcamp'})


def _c(name, status, detail):
    return {'check': name, 'status': status, 'detail': detail}


def _normalize_difficulty(value):
    """Base difficulty label ('Easy'|'Normal'|'Hard'|'Insane'), defaulting to 'Insane' when omitted/empty."""
    if value is None or str(value).strip() == '':
        return 'Insane'
    tok = str(value).strip().split()[0]
    for d in AI_DIFFICULTIES:
        if tok.lower() == d.lower():
            return d
    return tok


def _is_ai_value(row):
    """Boolean value passed to or returned by a `set_isAI` call row, or None when absent/non-bool."""
    if isinstance(row.get('a1'), bool):
        return row['a1']
    if isinstance(row.get('r'), bool):
        return row['r']
    return None


def _is_ctor(row):
    src = str(row.get('src') or '')
    return '__constructor__' in src


def derive_controllers(factions, installed_boots):
    """Derive {faction: 'mod'|'vanilla'} from installed boots' `switches.VANILLA_FACTIONS` following tools/rules/vgate.py.

    Returns {'status': 'ok'|'mismatch'|'unknown', 'controls': dict|None, 'vanilla': list|None, 'detail': str}.
    """
    if not installed_boots:
        return {'status': 'unknown', 'controls': None, 'vanilla': None, 'detail': 'no installed_boots switches available'}
    per_boot = {}
    for name, rec in sorted(installed_boots.items()):
        switches = (rec or {}).get('switches')
        if not isinstance(switches, dict):
            return {'status': 'unknown', 'controls': None, 'vanilla': None,
                    'detail': f'{name} has no switches record'}
        vf = switches.get('VANILLA_FACTIONS') or []
        if not isinstance(vf, (list, tuple)):
            return {'status': 'mismatch', 'controls': None, 'vanilla': None,
                    'detail': f'{name} has invalid VANILLA_FACTIONS switch: {vf!r}'}
        per_boot[name] = tuple(sorted(set(str(x) for x in vf)))
    unique = set(per_boot.values())
    if len(unique) > 1:
        return {'status': 'mismatch', 'controls': None, 'vanilla': None,
                'detail': f'boots disagree on VANILLA_FACTIONS: { {k: list(v) for k, v in per_boot.items()} }'}
    vanilla = list(next(iter(unique))) if unique else []
    vanilla_set = set(vanilla)
    controls = {f: ('vanilla' if f in vanilla_set else 'mod') for f in factions}
    return {'status': 'ok', 'controls': controls, 'vanilla': vanilla,
            'detail': f'vgate VANILLA_FACTIONS={vanilla or []}'}


def ai_control_transitions(rows, factions, slot_faction=None):
    """Inspect `set_isAI` calls by activation transition rather than mere presence.

    Returns {'states': {f: {'ctor': bool|None, 'activated': bool, 'deactivated': bool, 'final': bool|None,
                            'transitions': [(g, prev, new)], 'missing_bool': int}},
             'has_any_bool': bool, 'issues': [str]}.
    """
    states = {f: {'ctor': None, 'activated': False, 'deactivated': False, 'final': None,
                  'transitions': [], 'missing_bool': 0} for f in factions}
    has_any_bool = False
    for r in rows:
        if r.get('e') != 'call' or not str(r.get('fn', '')).endswith('set_isAI'):
            continue
        f = r.get('f')
        if not f:
            continue
        st = states.setdefault(f, {'ctor': None, 'activated': False, 'deactivated': False, 'final': None,
                                   'transitions': [], 'missing_bool': 0})
        val = _is_ai_value(r)
        if val is None:
            st['missing_bool'] += 1
            continue
        has_any_bool = True
        g = r.get('g')
        if _is_ctor(r) and st['ctor'] is None:
            st['ctor'] = val
        prev = st['final']
        if prev is not None and prev != val:
            st['transitions'].append((g, prev, val))
        if val:
            st['activated'] = True
        elif st['activated'] and not _is_ctor(r):
            st['deactivated'] = True
        st['final'] = val
    issues = []
    for f in factions:
        st = states[f]
        if st['final'] is None:
            issues.append(f'{f}: no boolean set_isAI state recorded')
        elif st['final'] is False:
            issues.append(f'{f}: final set_isAI is false')
        elif st['deactivated']:
            issues.append(f'{f}: set_isAI deactivated after activation ({st["transitions"]})')
        elif f == slot_faction and st['ctor'] is False and not st['transitions']:
            issues.append(f'{f}: slot started false in constructor with no activation transition')
    return {'states': states, 'has_any_bool': has_any_bool, 'issues': issues}


def mod_execution_conflicts(rows, controls):
    """Detect mod-only decision events emitted by seats derived as vanilla.

    Returns {'conflicts': {f: {event: count}}, 'mod_events': {f: {event: count}}}.
    """
    counts = collections.defaultdict(collections.Counter)
    for r in rows:
        ev = r.get('e')
        f = r.get('f')
        if ev in MOD_ONLY_EVENTS and f:
            counts[f][ev] += 1
    conflicts = {f: dict(counts[f]) for f, ctrl in sorted(controls.items()) if ctrl == 'vanilla' and counts.get(f)}
    mod_events = {f: dict(counts[f]) for f, ctrl in sorted(controls.items()) if ctrl == 'mod' and counts.get(f)}
    return {'conflicts': conflicts, 'mod_events': mod_events}


def first_observed_stocks(rows, within_s=FIRST_S):
    """Earliest `snap` stock snapshot per faction (prefers rows within `within_s`, else earliest observed with its `g`)."""
    early, any_first = {}, {}
    for r in rows:
        if r.get('e') != 'snap' or not r.get('f'):
            continue
        f = r['f']
        g = r.get('g')
        if f not in any_first:
            any_first[f] = r
        if f not in early and isinstance(g, (int, float)) and g <= within_s:
            early[f] = r
    return early, any_first


def _format_stocks(snaps):
    parts = []
    for f in sorted(snaps):
        r = snaps[f]
        vals = ', '.join(f'{k}={r.get(sk)}' for k, sk in SNAP_KEYS.items() if r.get(sk) is not None)
        g = r.get('g')
        gs = f'g{g:g}' if isinstance(g, (int, float)) else 'g?'
        parts.append(f'{f}@{gs}({vals})')
    return '; '.join(parts)


def check(rows, launch, installed_boots=None, source_map_matches=None):
    """rows: one session's prepared rows. launch: the bound launch record (None when unbound). installed_boots: metadata
    `installed_boots` ({name: {'patched': sha, 'patches': [...], 'switches': {...}}}), None when the archive carries none."""
    out = []
    if not launch:
        return [_c('launch record', 'unknown', 'no bound launch record: nothing below can be compared')]
    setup = launch.get('setup') or {}
    out.append(_c('launch record', 'ok' if launch.get('status') == 'bound' else 'unknown', f'status {launch.get("status")}, '
                  f'scenario {launch.get("scenario_name")}, build {((launch.get("git") or {}).get("revision") or "?")[:10]}'
                  f'{" dirty" if (launch.get("git") or {}).get("dirty") else ""}'))
    # boots
    want = launch.get('boot_sha256') or {}
    if not installed_boots:
        out.append(_c('boots', 'unknown', 'the archive carries no installed_boots'))
    else:
        bad = [f'{n}: launch {str(h)[:10]} vs installed {str((installed_boots.get(n) or {}).get("patched"))[:10]}'
               for n, h in want.items() if (installed_boots.get(n) or {}).get('patched') != h]
        noai = [n for n, b in installed_boots.items() if 'ai-log' not in (b.get('patches') or [])]
        miss = [n for n in installed_boots if n not in want]
        out.append(_c('boots', 'mismatch' if bad or noai or miss else 'ok',
                      '; '.join(bad + [f'{n} lacks the ai-log patch' for n in noai] + [f'{n} not in the launch record' for n in miss])
                      or f'{len(want)} boots match the installed patched hashes, ai-log present'
                      + ('' if source_map_matches else '; source map does not match the build' if source_map_matches is False else '')))
    # controls: derived from installed switches (vgate.py contract), verified by set_isAI activation transitions & execution evidence
    launch_controls = setup.get('controls') or {}
    factions = sorted(launch_controls) or list(setup.get('factions') or [])
    slot = setup.get('slot_faction')
    if not launch_controls:
        out.append(_c('controls', 'unknown', 'no controls in launch record'))
    else:
        derived = derive_controllers(factions, installed_boots)
        ctrl_for_exec = derived['controls'] if derived['controls'] is not None else launch_controls
        trans = ai_control_transitions(rows, factions, slot_faction=slot)
        ev = mod_execution_conflicts(rows, ctrl_for_exec)
        issues = []
        status = 'ok'
        if derived['status'] == 'mismatch':
            status = 'mismatch'
            issues.append(derived['detail'])
        elif derived['status'] == 'ok' and derived['controls'] != launch_controls:
            status = 'mismatch'
            issues.append(f'installed switches imply {derived["controls"]} vs launch {launch_controls}')
        if ev['conflicts']:
            status = 'mismatch'
            issues.append(f'mod-only events seen on vanilla seat(s): {ev["conflicts"]}')
        if trans['issues']:
            if not trans['has_any_bool'] and all(st['missing_bool'] > 0 or st['final'] is None for st in trans['states'].values()):
                if status != 'mismatch':
                    status = 'unknown'
            else:
                status = 'mismatch'
            issues.extend(trans['issues'])
        elif derived['status'] == 'unknown' and status == 'ok':
            status = 'unknown'
            issues.append(derived['detail'])
        trans_note = []
        for f in factions:
            st = trans['states'][f]
            if st['transitions']:
                ts = ','.join(f'{p}->{n}@g{g:g}' if isinstance(g, (int, float)) else f'{p}->{n}' for g, p, n in st['transitions'])
                trans_note.append(f'{f}:{ctrl_for_exec.get(f, "?")}({ts})')
            else:
                trans_note.append(f'{f}:{ctrl_for_exec.get(f, "?")}(final={st["final"]})')
        detail = f'launch {launch_controls}; {derived["detail"]}; ai [{", ".join(trans_note)}]'
        if ev['mod_events']:
            detail += f'; mod events {ev["mod_events"]}'
        if issues:
            detail += '; ISSUES: ' + '; '.join(issues)
        out.append(_c('controls', status, detail))
    # start resources vs first observed stocks (reported separately)
    raw_res = setup.get('start_resources')
    fres = (launch.get('scenario') or {}).get('factionResources') or {}
    early, any_first = first_observed_stocks(rows, FIRST_S)
    if early:
        out.append(_c('first observed stocks', 'ok', _format_stocks(early)))
    elif any_first:
        out.append(_c('first observed stocks', 'unknown', f'no snap within {FIRST_S:g} s; earliest: {_format_stocks(any_first)}'))
    else:
        out.append(_c('first observed stocks', 'unknown', 'no snap rows in session'))
    if raw_res is None and not fres:
        out.append(_c('start resources', 'unknown', 'no start_resources in the launch record'))
    elif (isinstance(raw_res, dict) and not raw_res) and not fres:
        out.append(_c('start resources', 'ok', 'engine-supplied start (empty resource overrides)'))
    elif not early:
        out.append(_c('start resources', 'unknown', f'no snap row within {FIRST_S:g} s to verify overrides'))
    else:
        res = raw_res or {}
        caps = dict(BASE_CAPS, **((launch.get('scenario') or {}).get('resourceCaps') or {}))
        diff_level = _normalize_difficulty(
            (launch.get('scenario') or {}).get('aiDifficulty')
            if isinstance(launch.get('scenario'), dict) and 'aiDifficulty' in launch.get('scenario', {})
            else setup.get('difficulty')
        )
        bonus = DIFFICULTY_BONUS.get(diff_level, {})

        def expected(f, k, v):
            v = (fres.get(f) or {}).get(k, v)
            v = v + (bonus.get(k, 0) if f != slot else 0)
            return min(v, caps.get(k, v))

        keys = sorted(set(res) | {k for fv in fres.values() if isinstance(fv, dict) for k in fv})
        diffs = []
        for f in sorted(early):
            f_over = fres.get(f) or {}
            for k in keys:
                if k not in SNAP_KEYS:
                    continue
                if k not in f_over and k not in res:
                    continue
                base_v = f_over.get(k, res.get(k))
                if not isinstance(base_v, (int, float)):
                    continue
                exp_v = expected(f, k, res.get(k, base_v))
                got_v = early[f].get(SNAP_KEYS[k])
                if got_v != exp_v:
                    diffs.append(f'{f} {k}: expected {exp_v:g} (launch {base_v:g}, diff {diff_level}, cap {caps.get(k, "none")}), snap {got_v}')
        skipped = sorted(k for k in keys if k not in SNAP_KEYS)
        out.append(_c('start resources', 'mismatch' if diffs else 'ok',
                      f'differs from effective start stock (override + {diff_level} bonus on AI seats, capped): ' + '; '.join(diffs)
                      if diffs else f'{len(early)} factions match (override + {diff_level} bonus on AI seats, capped) on '
                                    f'{sorted(k for k in keys if k in SNAP_KEYS)}; not in snap: {skipped}'))
    # victory handling
    wins = [r for r in rows if r.get('e') == 'win']
    blocked, enabled = setup.get('blocked_victories'), setup.get('enabled_victories')
    if blocked is None or enabled is None:
        out.append(_c('victory handling', 'unknown', 'the launch record has no victory rules'))
    elif not wins:
        out.append(_c('victory handling', 'unknown', f'no win row (blocked {blocked}, enabled {enabled}); no victory was exercised'))
    else:
        w = wins[0]
        v, blk = w.get('v'), w.get('blk')
        ok = (v in blocked) if blk == 1 else (v in enabled)
        out.append(_c('victory handling', 'ok' if ok else 'mismatch', f'win row {w.get("f")} {v} blk {blk}; launch blocked {blocked}, enabled {enabled}'))
    # scenario macro charter grants (`charter <Charter> <Faction>`): the faction must read eligible (`cnest` el 1) or holding (hold 1)
    # in a row before CHARTER_BY_G (the first council g 600 closes before it); no Governor rows (victory off) = unknown, never assumed
    grants = []
    for cmds in ((launch.get('scenario') or {}).get('macros') or {}).values():
        for c in cmds:
            parts = str(c).split()
            if len(parts) == 3 and parts[0] == 'charter' and (parts[1], parts[2]) not in grants:
                grants.append((parts[1], parts[2]))
    for charter, fac in grants:
        early_c = [r for r in rows if r.get('e') == 'cnest' and r.get('f') == fac and isinstance(r.get('g'), (int, float)) and r['g'] <= CHARTER_BY_G]
        held = [r for r in early_c if r.get('el') == 1 or r.get('hold') == 1]
        if not early_c:
            status, detail = 'unknown', f'no cnest row of {fac} up to g {CHARTER_BY_G:g}'
        elif held:
            status, detail = 'ok', f'{len(held)} of {len(early_c)} cnest rows of {fac} up to g {CHARTER_BY_G:g} read el 1 / hold 1'
        else:
            status, detail = 'mismatch', (f'{fac} reads el 0 in all {len(early_c)} cnest rows up to g {CHARTER_BY_G:g}: the macro `charter {charter} {fac}` '
                                          'did not take (no charter owned, or Standing below 450); read cnest el / hold / lim and cnf sd')
        out.append(_c(f'scenario charter grant {charter} {fac}', status, detail))
    out.append(_late_macro_check(rows, launch))
    out.append(_c('starting positions, army composition, human input', 'unknown', 'not in the rows (read the first-army `seat` rows)'))
    return out


def _late_macro_check(rows, launch):
    """The scenario's L macro (pressed `lateMinutes` after the start): every line but `speed N` must have a
    `call` row fn `Console.runCommand` a1 = the line (testbed/ailog.json traces it; match.ps1 presses L again when none
    ran). A row proves the line ran without throwing, not that it changed anything: the effect has its own check
    (`scenario charter grant`, the hegemony judgement). No such rows at all = the trace is not in this boot = unknown."""
    sc = launch.get('scenario') or {}
    if not sc.get('lateMinutes'):
        return _c('scenario L macro lines', 'unknown', 'the scenario has no lateMinutes: L was not pressed')
    factions = sc.get('factions') or []
    want = []
    for c in (sc.get('macros') or {}).get('L') or []:
        want += ([f'relationship {a} {b} War' for i, a in enumerate(factions) for b in factions[i + 1:]] if c == '{WAR_ALL}'
                 else [str(c).replace('{humanSlot}', str(sc.get('humanSlot')))])
    want = [c.strip() for c in want if not c.strip().startswith('speed ')]
    ran = [str(r.get('a1')).strip() for r in rows if r.get('e') == 'call' and r.get('fn') == 'Console.runCommand']
    if not want:
        return _c('scenario L macro lines', 'unknown', 'the L macro holds only `speed` lines (the F10 press repeats those: no row says L ran)')
    if not ran:
        return _c('scenario L macro lines', 'unknown', 'no Console.runCommand row: the console trace is not in this boot (testbed/ailog.json)')
    pool, miss = list(ran), []
    for c in want:
        if c in pool:
            pool.remove(c)
        else:
            miss.append(c)
    if miss:
        return _c('scenario L macro lines', 'mismatch', f'no Console.runCommand row for {len(miss)} of {len(want)} L lines: {"; ".join(miss)} '
                  '(L not pressed / lost, or the line threw; the driver_log of launch.match says which)')
    return _c('scenario L macro lines', 'ok', f'all {len(want)} L lines have a Console.runCommand row')


def format_check(checks):
    return [f'  {c["status"].upper():8} {c["check"]}: {c["detail"]}' for c in checks]


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 2
    import aireport
    import logarchive
    import logdata
    src = Path(argv[0])
    raw = src.read_bytes()
    prov = logarchive.inspect_archive(src, raw)
    schema = logarchive.log_schema(src, prov)
    prepared = logdata.prepare(aireport.parse_lines(raw.decode('utf-8', errors='replace').splitlines()), schema)
    meta = prov.get('metadata') or {}
    launch = logarchive.launch_facts(prov)
    print(f'{src.name}: archive {prov["status"]}')
    for sid in logdata.sessions(prepared):
        print(f'session {sid}')
        print('\n'.join(format_check(check([r for r in prepared if r['_session'] == sid], launch, meta.get('installed_boots'),
                                           meta.get('source_map_matches_build')))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
