"""Byte-preserving archives with content-bound, integrity-checked source maps."""
import datetime
import hashlib
import json
import os
import uuid


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _map_digest(crumbs):
    return digest(json.dumps(crumbs, ensure_ascii=True, separators=(',', ':')).encode('utf-8'))


def _metadata_digest(data):
    bound = {k: v for k, v in data.items() if k != 'metadata_sha256'}
    return digest(json.dumps(bound, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8'))


def _reject_constant(value):
    raise ValueError(f'non-finite metadata constant: {value}')


def inspect_archive(path, raw=None):
    """Legacy sidecars remain readable but cannot prove source-map/content binding."""
    raw = path.read_bytes() if raw is None else raw
    result = {'status': 'missing', 'content_sha256': digest(raw), 'issues': [], 'metadata': None}
    try:
        data = json.loads(path.with_suffix('.meta.json').read_text(encoding='utf-8'), parse_constant=_reject_constant)
    except FileNotFoundError:
        return result
    except (OSError, ValueError, RecursionError):
        return dict(result, status='invalid', issues=['unreadable archive metadata'])
    if not isinstance(data, dict):
        return dict(result, status='invalid', issues=['metadata must be an object'])
    result['metadata'] = data
    if data.get('format') in (None, 1, 2):
        return dict(result, status='legacy_unbound', issues=['legacy metadata has no verified content binding'])
    if type(data.get('format')) is not int or data['format'] != 3:
        return dict(result, status='invalid', issues=['unsupported archive metadata format'])
    errors = result['issues']
    try:
        metadata_hash = _metadata_digest(data)
    except (ValueError, TypeError, RecursionError):
        return dict(result, status='invalid', issues=['unsupported metadata value'])
    if data.get('metadata_sha256') != metadata_hash:
        errors.append('archive metadata does not match its recorded digest')
    if (data.get('content_sha256') != result['content_sha256'] or type(data.get('content_bytes')) is not int
            or data.get('content_bytes') != len(raw)):
        errors.append('log content does not match its archive metadata')
    crumbs = data.get('crumbs')
    if crumbs is not None:
        if not isinstance(crumbs, list) or not all(isinstance(line, str) for line in crumbs):
            errors.append('source map must be a list of source locations')
        elif data.get('crumbs_sha256') != _map_digest(crumbs):
            errors.append('source map does not match its recorded digest')
    if not isinstance(data.get('source_map_matches_build'), bool):
        errors.append('source-map provenance flag missing or invalid')
    result['status'] = 'mismatch' if errors else 'verified'
    return result


def _atomic_write(path, data):
    temp = path.with_name(f'{path.name}.{uuid.uuid4().hex}.tmp')
    try:
        temp.write_bytes(data)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def archive(source, directory, metadata):
    raw = source.encode('utf-8') if isinstance(source, str) else source
    content_hash = digest(raw)
    directory.mkdir(parents=True, exist_ok=True)
    for existing in sorted(directory.glob(f'*-{content_hash[:10]}.log')):
        checked = inspect_archive(existing)
        if checked['status'] == 'verified' and checked['content_sha256'] == content_hash:
            return existing  # a later build must never replace a verified source map
    crumbs = metadata.get('crumbs')
    if crumbs is not None and (not isinstance(crumbs, list) or not all(isinstance(line, str) for line in crumbs)):
        raise ValueError('source map must be a list of source locations')
    if not isinstance(metadata.get('source_map_matches_build', False), bool):
        raise ValueError('source-map provenance flag must be true or false')
    record = {**metadata, 'format': 3, 'content_sha256': content_hash, 'content_bytes': len(raw),
              'crumbs_sha256': _map_digest(crumbs) if crumbs is not None else None,
              'source_map_matches_build': metadata.get('source_map_matches_build', False)}
    record['metadata_sha256'] = _metadata_digest(record)
    encoded = (json.dumps(record, indent=2, allow_nan=False) + '\n').encode('utf-8')
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S')
    path = directory / f'{stamp}-{uuid.uuid4().hex[:8]}-{content_hash[:10]}.log'
    _atomic_write(path, raw)
    _atomic_write(path.with_suffix('.meta.json'), encoded)
    return path


def memory_record(samples):
    """meta.json 'memory' from match.ps1's samples [real_min, game_s or None, ws_mb, priv_mb]: start/peak/last of both
    counters in MB plus the samples; None without samples."""
    if not samples:
        return None
    ws, priv = [s[2] for s in samples], [s[3] for s in samples]
    return {'ws_mb': {'start': ws[0], 'peak': max(ws), 'last': ws[-1]},
            'private_mb': {'start': priv[0], 'peak': max(priv), 'last': priv[-1]}, 'samples': samples}


def memory_line(metadata):
    """The `mod log` memory line from an archive's metadata; None for logs archived without memory samples."""
    mem = (metadata or {}).get('memory')
    if not mem:
        return None
    ws, priv = mem['ws_mb'], mem['private_mb']
    timed = [s for s in mem['samples'] if s[1] is not None]
    growth = ''
    if len(timed) >= 2 and timed[-1][1] > timed[0][1]:
        # Least-squares slope over every sample: the first sample is the load transient (it can sit 300 MB above or
        # below the settled level), so a last-minus-first rate swung +175..+550 MB/h on the same build.
        n = len(timed)
        mean_t, mean_w = sum(s[1] for s in timed) / n, sum(s[2] for s in timed) / n
        rate = (sum((s[1] - mean_t) * (s[2] - mean_w) for s in timed)
                / sum((s[1] - mean_t) ** 2 for s in timed) * 3600)
        growth = f', working set growth {rate:+.0f} MB per game hour'
    return (f"memory: ws start/peak/last {ws['start']:.0f}/{ws['peak']:.0f}/{ws['last']:.0f} MB, "
            f"private {priv['start']:.0f}/{priv['peak']:.0f}/{priv['last']:.0f} MB{growth}")


def log_schema(path, inspection=None):
    """The log contract of the build that wrote an archived log (docs/LOG-CONTRACT.md), under the source map's
    condition (verified archive, installed build matched the tools); None when the boots' schemas differ."""
    checked = inspect_archive(path) if inspection is None else inspection
    if checked['status'] != 'verified' or checked['metadata'].get('source_map_matches_build') is not True:
        return None
    schemas = [rec.get('log_schema') for rec in checked['metadata'].get('installed_boots', {}).values()]
    return schemas[0] if schemas and schemas[0] is not None and all(s == schemas[0] for s in schemas) else None


def source_map(path, inspection=None):
    checked = inspect_archive(path) if inspection is None else inspection
    if checked['status'] != 'verified':
        return None
    data = checked['metadata']
    return data.get('crumbs') if data.get('source_map_matches_build') is True else None


# ---- launch record: the scenario and run facts resolved when the game was started, bound to the archive it produced ----

SETUP_UNKNOWN = ('starting positions (read them from the first-army `seat` rows)', 'macro press times (read the log clocks)',
                 'human input during the match')
GENERATED_SCENARIOS = ('testbed/scenarios/bench_run.json',)  # rewritten by tools/bench.py for every run: not a source edit
BIND_SLACK_NS = 120 * 10 ** 9  # a game.log written later than the match's end by more than this is another game's


def git_state(root):
    """{'revision', 'dirty', 'dirty_files', 'dirty_sha256'} of the git work tree at `root` (generated scenario files left
    out); every value None when git or the repository is unavailable. Nothing is guessed: unknown stays None."""
    import subprocess

    def run(*args):
        try:
            p = subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True, encoding='utf-8', errors='replace')
        except OSError:
            return None
        return p.stdout if p.returncode == 0 else None
    head = run('rev-parse', 'HEAD')
    status = run('status', '--porcelain', '--untracked-files=normal')
    if head is None or status is None:
        return {'revision': head.strip() if head else None, 'dirty': None, 'dirty_files': None, 'dirty_sha256': None}
    lines = sorted(ln for ln in status.splitlines() if ln[3:].strip().replace('\\', '/') not in GENERATED_SCENARIOS)
    return {'revision': head.strip(), 'dirty': bool(lines), 'dirty_files': len(lines),
            'dirty_sha256': digest('\n'.join(lines).encode('utf-8')) if lines else None}


def _macro_lines(scenario):
    out = []
    for lines in (scenario.get('macros') or {}).values():
        if isinstance(lines, list):
            out.extend(str(ln) for ln in lines)
    return out


def derive_setup(scenario):
    """The run facts a resolved scenario fixes (docs/TESTBED.md), each derived from the scenario file's own keys; a fact
    the scenario does not settle is None. Starting positions, macro press times and human input are never derivable."""
    macros = _macro_lines(scenario)
    seeds = [m.split()[1] for m in macros if m.split()[:1] == ['seed'] and len(m.split()) == 2]
    new_game = any(m.split()[:1] == ['allFactionsNewGame'] for m in macros)
    factions = list(scenario.get('factions') or [])
    switches = scenario.get('switches') or {}
    vanilla = list(switches.get('VANILLA_FACTIONS') or [])
    slot = scenario.get('humanSlot')
    slot_faction = factions[slot] if isinstance(slot, int) and 0 <= slot < len(factions) else None
    allow = list(scenario.get('allowVictories') or [])
    blockable = ('Hegemony', 'Political', 'Economy')
    return {
        'factions': factions, 'slot': slot, 'slot_faction': slot_faction,
        'seed': int(seeds[-1]) if seeds and seeds[-1].isdigit() else None,
        'controls': {f: ('vanilla' if f in vanilla else 'mod') for f in factions},
        'difficulty': (f'{scenario.get("aiDifficulty") or "Insane"} (allFactionsNewGame); the slot faction reads Medium after `ai true`'
                       if new_game else None),
        'blocking': new_game, 'allow_victories': allow,
        'blocked_victories': [v for v in blockable if v not in allow] if new_game else None,
        'enabled_victories': (allow + ['Supremacy']) if new_game else None,
        'fog': not bool(scenario.get('noFog')), 'speed': scenario.get('speed'), 'late_minutes': scenario.get('lateMinutes'),
        'start_resources': scenario.get('startResources'), 'armies': scenario.get('armies'),
        'faction_resources': scenario.get('factionResources'), 'constants': scenario.get('constants'),
        'grant_developments': scenario.get('grantDevelopments'), 'switches': switches,
        'forced': {k: scenario.get(k) for k in ('wormTest', 'campaignTarget', 'opTest') if scenario.get(k)},
        'roleplay': scenario.get('roleplay') or None, 'unknown': list(SETUP_UNKNOWN)}


def launch_record(name, scenario, git, pack, boots, goals_sha256, now, game_build=None):
    """What `testbed on` resolved. scenario: the resolved dict (testbed/scenario.json overlaid by the scenario file, `_doc`
    dropped); git: git_state; pack: state['pack']; boots: {boot name: patched sha256}; now: a datetime; game_build: Steam build ID."""
    resolved = {k: v for k, v in scenario.items() if k != '_doc'}
    return {'at': now.isoformat(timespec='seconds'), 'at_ns': int(now.timestamp() * 10 ** 9), 'scenario_name': name,
            'scenario': resolved, 'scenario_sha256': digest(json.dumps(resolved, sort_keys=True, separators=(',', ':')).encode('utf-8')),
            'git': git, 'pack': pack, 'boot_sha256': boots, 'goals_sha256_at_launch': goals_sha256,
            'game_build': game_build, 'setup': derive_setup(resolved), 'match': None}


def stop_reason(rc, output):
    """('win'|'time'|'frozen'|'crash'|'unreached'|'error', the `end:` line or None) of one match.ps1 run (exit codes in its header)."""
    import re
    ends = re.findall(r'^(?:\[[\d:]+\] )?(end: (?:win .*|time))\s*$', output or '', re.M)
    end = ends[-1] if ends else None
    if rc == 0 and end:
        return end.split()[1], end
    return {4: 'frozen', 2: 'crash', 3: 'unreached', 1: 'unreached'}.get(rc, 'error'), end


def bind_launch(launch, log_mtime_ns, boots_match):
    """The `launch` field of an archive's metadata for a log with this modification time: the launch record with a
    `status`, or {'status': 'unknown', 'why': ...}. An unbound log is never stamped with the scenario installed today."""
    if not isinstance(launch, dict) or 'scenario' not in launch:
        return {'status': 'unknown', 'why': 'no launch record (`testbed on` has not run since launch capture existed)'}
    if not boots_match:
        return {'status': 'unknown', 'why': 'installed boots differ from the launch record or the log predates them'}
    if log_mtime_ns < launch.get('at_ns', 0):
        return {'status': 'unknown', 'why': 'the log is older than the launch record'}
    match = launch.get('match')
    if not isinstance(match, dict):
        return dict(launch, status='bound_launch_only', why='no `mod match` record: stop reason and time cap unknown')
    if not match.get('started_ns', 0) <= log_mtime_ns <= match.get('ended_ns', 0) + BIND_SLACK_NS:
        return dict(launch, match=None, status='bound_launch_only', why='the log was written outside the recorded match')
    return dict(launch, status='bound')


def launch_facts(inspection):
    """The launch record of a verified archive (it is covered by the metadata digest), else None: unknown, never inferred."""
    if inspection['status'] != 'verified':
        return None
    launch = inspection['metadata'].get('launch')
    return launch if isinstance(launch, dict) and launch.get('status') in ('bound', 'bound_launch_only') else None


def dedupe(paths):
    """[(kept path, [duplicate paths])] of `.log` files grouped by content SHA-256; the first in sorted order is kept. An
    archive name ends in the first ten hex digits of its content hash: a file whose suffix no other file shares cannot
    be a duplicate and is not read; a file without such a suffix is always hashed."""
    import re
    paths = sorted(paths)
    suffix = {p: (m.group(1) if (m := re.search(r'-([0-9a-f]{10})\.log$', p.name)) else None) for p in paths}
    loose = {p: digest(p.read_bytes()) for p in paths if suffix[p] is None}
    names = [s for s in suffix.values() if s] + [d[:10] for d in loose.values()]
    shared = {s for s in names if names.count(s) > 1}
    groups = {}
    for p in paths:
        key = loose[p] if p in loose else digest(p.read_bytes()) if suffix[p] in shared else ('unique', str(p))
        groups.setdefault(key, []).append(p)
    return [(g[0], g[1:]) for g in groups.values()]
