"""Pilot check of one archived match (docs/STRATEGY-FEEDBACK.md 7): did the run start from the boots, controls, resources and
victory rules the launch record says? A pure reader of the archive's metadata and prepared rows; no game, no boot.

    python tools/pilotcheck.py work/logs/<archive>.log

Each check is `ok`, `mismatch` or `unknown` (never assumed): launch bound, boots (the launch's boot hashes against the installed
patched hashes in the metadata, the `ai-log` patch present), controls (the factions whose `set_isAI` the log shows against the
launch's mod seats), start resources (the first `snap` row of each faction against `start_resources` plus the Insane `startResourcesByDifficulty` bonus
on AI seats, clamped by the storage cap; only the resources a `snap` carries), victory handling (a `win` row's victory and `blk` against the launch's blocked / enabled lists). Starting positions,
army composition and human input are not in the rows and are listed `unknown`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
SNAP_KEYS = {'Solari': 'sol', 'Plascrete': 'pc', 'Manpower': 'mp', 'Authority': 'au', 'Influence': 'inf'}
# the game clamps a start stock to the resource's storage cap (docs/TESTBED.md: `startResources` above a cap never arrives); a scenario
# `resourceCaps` raises it
BASE_CAPS = {'Authority': 500, 'Influence': 200, 'Manpower': 300, 'Plascrete': 5000}
# `Player.finalize` adds the `faction.startResources` entries, then, for a player that is AI at that moment, ADDS the
# `startResourcesByDifficulty` entry of its aiDifficulty (decompiled; additive, never a replacement). Under allFactionsNewGame the AI seats
# are Insane (difficulty 3: data row Solari 1000, Plascrete 400); the human slot is not AI at finalize (it is switched by `ai true` later), so it
# gets no bonus. The sum is then clamped by the storage cap.
DIFFICULTY_BONUS = {'Hard': {'Solari': 500, 'Plascrete': 200}, 'Insane': {'Solari': 1000, 'Plascrete': 400}}  # data, per AI seat
CHARTER_BY_G = 700.0   # a macro-granted charter must show before the first council has closed (g 600 + margin)
FIRST_S = 30.0   # a snap row this early is the start stock


def _c(name, status, detail):
    return {'check': name, 'status': status, 'detail': detail}


def check(rows, launch, installed_boots=None, source_map_matches=None):
    """rows: one session's prepared rows. launch: the bound launch record (None when unbound). installed_boots: metadata
    `installed_boots` ({name: {'patched': sha, 'patches': [...]}}), None when the archive carries none."""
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
    # controls
    mods = {f for f, c in (setup.get('controls') or {}).items() if c == 'mod'}
    seen = {r['f'] for r in rows if r.get('e') == 'call' and str(r.get('fn', '')).endswith('set_isAI') and r.get('f')}
    out.append(_c('controls', 'unknown' if not setup.get('controls') else 'ok' if seen == mods else 'mismatch',
                  f'launch mod seats {sorted(mods)}, set_isAI seen for {sorted(seen)}'))
    # start resources
    res = setup.get('start_resources') or {}
    first = {}
    for r in rows:
        if r.get('e') == 'snap' and r.get('f') and r['f'] not in first and isinstance(r.get('g'), (int, float)) and r['g'] <= FIRST_S:
            first[r['f']] = r
    if not res or not first:
        out.append(_c('start resources', 'unknown', 'no start_resources in the launch record' if not res else f'no snap row within {FIRST_S:g} s'))
    else:
        caps = dict(BASE_CAPS, **((launch.get('scenario') or {}).get('resourceCaps') or {}))
        bonus = DIFFICULTY_BONUS.get(str(setup.get('difficulty') or '').split(' ')[0], {})
        slot = setup.get('slot_faction')

        fres = (launch.get('scenario') or {}).get('factionResources') or {}   # per-faction start stock replaces the shared one

        def expected(f, k, v):
            v = (fres.get(f) or {}).get(k, v)
            v = v + (bonus.get(k, 0) if f != slot else 0)
            return min(v, caps.get(k, v))
        diffs = [f'{f} {k}: expected {expected(f, k, v):g} (launch {v:g}, cap {caps.get(k, "none")}), snap {first[f].get(SNAP_KEYS[k])}' for f in first
                 for k, v in res.items() if k in SNAP_KEYS and isinstance(v, (int, float)) and first[f].get(SNAP_KEYS[k]) != expected(f, k, v)]
        skipped = sorted(k for k in res if k not in SNAP_KEYS)
        out.append(_c('start resources', 'mismatch' if diffs else 'ok', 'differs from the effective start stock (launch + Insane bonus on AI seats, then the storage cap): ' + '; '.join(diffs) if diffs else f'{len(first)} factions match (launch + Insane bonus on AI seats, then the storage cap) on {sorted(k for k in res if k in SNAP_KEYS)}; '
                      f'not in snap: {skipped}'))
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
        early = [r for r in rows if r.get('e') == 'cnest' and r.get('f') == fac and isinstance(r.get('g'), (int, float)) and r['g'] <= CHARTER_BY_G]
        held = [r for r in early if r.get('el') == 1 or r.get('hold') == 1]
        if not early:
            status, detail = 'unknown', f'no cnest row of {fac} up to g {CHARTER_BY_G:g}'
        elif held:
            status, detail = 'ok', f'{len(held)} of {len(early)} cnest rows of {fac} up to g {CHARTER_BY_G:g} read el 1 / hold 1'
        else:
            status, detail = 'mismatch', (f'{fac} reads el 0 in all {len(early)} cnest rows up to g {CHARTER_BY_G:g}: the macro `charter {charter} {fac}` '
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
