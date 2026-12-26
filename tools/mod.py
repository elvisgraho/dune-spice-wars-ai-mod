#!/usr/bin/env python3
"""Dune: Spice Wars AI mod tool. Run via `ai-mod\\mod.cmd <command>` (uses the .venv).

Game files are only modified by `install`, `testbed on` and `uninstall`; originals are
hash-checked and backed up to ai-mod/backup/ first. Close the game before those commands.
"""
import argparse
import ast
import copy
import datetime
import hashlib
import importlib.metadata
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import hxser
import pak

MOD = Path(__file__).resolve().parents[1]
GAME = MOD.parent
WORK, DIST, BACKUP = MOD / 'work', MOD / 'dist', MOD / 'backup'
STATE = WORK / 'state.json'
_REAL_GAME, _REAL_STATE = GAME, STATE
BASELINE = json.loads((MOD / 'baseline.json').read_text())
BOOTS = ('hlboot.dat', 'hlbootdx.dat')
TESTBED_BOOT_PATCHES = ['admin-always-on', 'ai-log']
MACRO_KEYS = {'O': 0, 'P': 1, 'K': 2, 'L': 3, 'F9': 4, 'F10': 5}  # Menu/Game.adminKeys slot order


class UserError(Exception):
    """An expected failure (bad argument, missing input): main prints one line. Anything else shows a traceback."""


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def atomic_write(path, data):
    """Write to a sibling temp file, flush it to disk, then os.replace: a kill leaves the old file or the new one."""
    tmp = path.with_name(path.name + '.aimod.tmp')
    try:
        with open(tmp, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def load_state():
    if not STATE.exists():
        return {}
    try:
        return json.loads(STATE.read_text())
    except ValueError as e:
        raise UserError(f'{STATE} is not valid JSON ({e}). Restore it from a copy, or if the game files are '
                        'untouched delete it; `testbed off` needs it to undo a boot patch.')


def save_state(state):
    if GAME != _REAL_GAME and STATE == _REAL_STATE:  # a test that moved the game but not the state would record fake boots
        raise RuntimeError('save_state: GAME is patched but STATE is the real state.json; patch mod.STATE too')
    STATE.parent.mkdir(exist_ok=True)
    atomic_write(STATE, json.dumps(state, indent=2).encode('utf-8'))


def require_game_closed():
    # tasklist can fail with "Access denied" and empty stdout even when process enumeration works.
    # Require a positive answer before touching the installed boots, pack or preferences.
    try:
        check = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command',
                                "$ErrorActionPreference = 'Stop'; [System.Diagnostics.Process]::GetProcessesByName('D4X').Length"],
                               capture_output=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(f'ERROR: cannot check whether D4X is running: {exc}') from exc
    count = check.stdout.strip()
    if check.returncode or not count.isdigit():
        raise SystemExit('ERROR: cannot verify whether D4X is running. Check Windows PowerShell process access.')
    if int(count):
        raise SystemExit('ERROR: close the game first (it rewrites prefs.sav and locks boot files)')


# ---------------------------------------------------------------- baseline / data

def verify():
    bad = [n for n, h in BASELINE['files'].items() if sha256(GAME / n) != h and not patched_by_us(n)]
    if bad:
        raise SystemExit(f'ERROR: files differ from baseline build {BASELINE["steam_build_id"]}: {bad}. '
                         'Game updated? Re-verify all function lookups, then update baseline.json.')
    print(f'OK: build {BASELINE["steam_build_id"]} (patched by us: {[n for n in BOOTS if patched_by_us(n)] or "none"})')
    state = load_state()
    if state.get('pending'):
        print(f'WARNING: an interrupted boot patch ({state["pending"]}) is recorded in state.json. Each boot is either '
              'the original or our patched version; run `testbed on` to finish it or `testbed off` to undo it (game closed).')
    pack_check(state)


def patched_by_us(name):
    rec = load_state().get('boot', {}).get(name)
    return bool(rec) and (GAME / name).exists() and sha256(GAME / name) == rec['patched']


def original_db():
    cached = WORK / 'data.original.cdb'
    if cached.exists() and hashlib.sha256(cached.read_bytes()).hexdigest() == BASELINE['database_sha256']:
        return cached.read_bytes()
    raw = pak.read_file(GAME / 'res.compressed.pak', 'data.cdb')
    if hashlib.sha256(raw).hexdigest() != BASELINE['database_sha256']:
        raise SystemExit('ERROR: data.cdb differs from baseline')
    WORK.mkdir(exist_ok=True)
    cached.write_bytes(raw)
    return raw


class Db:
    def __init__(self, raw):
        self.doc = json.loads(raw)
        self.sheets = {s['name']: s for s in self.doc['sheets']}

    def rows(self, sheet):
        return self.sheets[sheet]['lines']

    def row(self, sheet, rid):
        hits = [r for r in self.rows(sheet) if r.get('id') == rid]
        if len(hits) != 1:
            raise SystemExit(f'ERROR: {sheet}.{rid}: expected 1 row, found {len(hits)}')
        return hits[0]

    def ids(self, sheet):
        return {r.get('id') for r in self.rows(sheet)}

    def dump(self):
        return json.dumps(self.doc, ensure_ascii=False, indent='\t', allow_nan=False).encode('utf-8')


def apply_data_patches(db, strict=True):
    """strict (vanilla base): any mismatch is an error (game update). On another mod's data.cdb a row it removed or a
    value it changed is left as that mod has it (its change wins), with a warning."""
    changes = json.loads((MOD / 'patches' / 'data.json').read_text())['changes']
    n = 0
    for c in changes:
        where = f"{c['sheet']}.{c['id']}{c['path']}"
        try:
            target = db.row(c['sheet'], c['id'])
            for key in c['path'][:-1]:
                target = target[key]
            key = c['path'][-1]
            current = target[key] if key in target or not c.get('add') else None   # 'add': a key vanilla does not have
        except (SystemExit, KeyError, IndexError, TypeError):
            if strict:
                raise
            print(f'WARNING: {where}: not in the other mod\'s data; skipped')
            continue
        if current == c['value']:
            n += 1
            continue
        if current != c['expected']:
            if strict:
                raise SystemExit(f"ERROR: {where}: expected {c['expected']!r}, found {current!r}")
            print(f"WARNING: {where}: the other mod set {current!r} (ours {c['value']!r}); kept theirs")
            continue
        target[key] = c['value']
        n += 1
    return n


def load_scenario(name=None):
    """testbed/scenario.json, with testbed/scenarios/<name>.json laid over it (top-level keys replace; `_doc` kept)."""
    sc = json.loads((MOD / 'testbed' / 'scenario.json').read_text())
    if name:
        path = MOD / 'testbed' / 'scenarios' / f'{name}.json'
        if not path.exists():
            raise SystemExit(f'ERROR: no scenario {path.relative_to(MOD)}')
        sc.update({k: v for k, v in json.loads(path.read_text()).items() if k != '_doc'})
        sc['name'] = name
    return sc


def clone_row(db, sheet, src_id, new_id, changes=None):
    """Append a deep copy of sheet.src_id as new_id (appended: row order and ids of every existing row stay). `changes`
    maps a dotted path inside the row (list indexes are numbers) to a new value."""
    if new_id in db.ids(sheet):
        raise SystemExit(f'ERROR: dataMods: {sheet}.{new_id} already exists')
    row = copy.deepcopy(db.row(sheet, src_id))
    row['id'] = new_id
    for dotted, value in (changes or {}).items():
        *path, last = dotted.split('.')
        target = row
        for key in path:
            target = target[int(key) if isinstance(target, list) else key]
        target[int(last) if isinstance(target, list) else last] = value
    db.rows(sheet).append(row)
    return row


def clone_faction(db, src, new):
    """A playable copy of faction `src` as `new`: the faction row, its main-base region and structure, and the units
    that structure starts with (ids `<new>_<unit>`, faction `new`). Everything else (traits, buildings, research, the
    rest of the roster) stays the original's, as a content mod that reuses existing rows would leave it."""
    faction = clone_row(db, 'faction', src, new)
    region = faction['landmarks']['region']
    clone_row(db, 'region', region, f'{new}Base', {'props.faction': new})
    base = next((s for s in db.rows('structure') if s['id'] == faction['landmarks']['city']), None)
    if base is None:
        raise SystemExit(f'ERROR: dataMods: {src} main base {faction["landmarks"]["city"]} not found')
    start = []
    for entry in base.get('startUnits') or []:
        uid = f'{new}_{entry["unit"]}'
        clone_row(db, 'unit', entry['unit'], uid, {'faction': new})
        start.append(entry | {'unit': uid})
    city = f'{new}Base'
    clone_row(db, 'structure', base['id'], city, {'startUnits': start})
    faction['landmarks'] |= {'region': city, 'city': city, 'conquestCity': city, 'conquestRegion': city}


def apply_data_mods(db, mods):
    """Scenario `dataMods`: a stand-in for another mod's rows, to run the AI on content it has never seen.
    {"op": "clone", "sheet", "from", "id", "set": {dotted path: value}} adds one row copied from an existing one;
    {"op": "cloneFaction", "from", "id"} adds a whole playable faction. Rows are only appended."""
    for mod in mods:
        op = mod.get('op')
        if op == 'clone':
            clone_row(db, mod['sheet'], mod['from'], mod['id'], mod.get('set'))
        elif op == 'cloneFaction':
            clone_faction(db, mod['from'], mod['id'])
        else:
            raise SystemExit(f'ERROR: dataMods: unknown op {op!r} (clone | cloneFaction)')


def apply_scenario(db, sc):
    apply_data_mods(db, sc.get('dataMods', []))
    factions = sc['factions']
    unknown = set(factions) - db.ids('faction')
    if unknown or not 2 <= len(factions) <= 7 or not 0 <= sc['humanSlot'] < len(factions):
        raise SystemExit(f'ERROR: scenario factions/humanSlot invalid ({unknown or factions})')
    db.row('gameMode', 'Default')['props']['playableFactions'] = [{'ref': f, 'availableForAI': True} for f in factions]
    db.row('mapType', 'AllFactions')['props']['numCells'] = sc['mapCells']

    units = {u['id']: u for u in db.rows('unit')}
    resources = db.ids('resource')
    for faction, army in sc['armies'].items():
        if faction not in db.ids('faction'):
            raise SystemExit(f'ERROR: armies: unknown faction {faction}')
        bad = [u for u in army if units.get(u, {}).get('faction') != faction]
        if bad:
            raise SystemExit(f'ERROR: armies.{faction}: not units of that faction: {bad}')
        bases = [s for s in db.rows('structure') if not s['id'].startswith('TEST')
                 and any(units.get(e['unit'], {}).get('faction') == faction for e in s.get('startUnits') or [])]
        if len(bases) != 1:
            raise SystemExit(f'ERROR: {faction}: expected one main base with startUnits, found {[b["id"] for b in bases]}')
        bases[0]['startUnits'] += [{'unit': u} for u in army]
        start = db.row('faction', faction)['startResources']
        for res, qty in sc['startResources'].items():
            if res not in resources:
                raise SystemExit(f'ERROR: startResources: unknown resource {res}')
            entry = next((e for e in start if e['res'] == res and not e.get('gameMode')), None)
            if entry:
                entry['qty'] = qty
            else:
                start.append({'qty': qty, 'res': res})

    # per-faction start resources over the shared ones (a mid / late game start: hegemony, Authority, ...)
    for faction, res_ in sc.get('factionResources', {}).items():
        if faction not in db.ids('faction'):
            raise SystemExit(f'ERROR: factionResources: unknown faction {faction}')
        start = db.row('faction', faction)['startResources']
        for res, qty in res_.items():
            if res not in resources:
                raise SystemExit(f'ERROR: factionResources.{faction}: unknown resource {res}')
            entry = next((e for e in start if e['res'] == res and not e.get('gameMode')), None)
            if entry:
                entry['qty'] = qty
            else:
                start.append({'qty': qty, 'res': res})

    # the game clamps a start stock to the resource's storage cap (`stats[0].baseStock`: Authority 500, Influence 200,
    # Manpower 300, Plascrete 5000), so `startResources` above those never arrives (lardah, snap g 0: Authority 500)
    for res, cap in sc.get('resourceCaps', {}).items():
        if res not in resources:
            raise SystemExit(f'ERROR: resourceCaps: unknown resource {res}')
        stats = db.row('resource', res).get('stats')
        if not stats:
            raise SystemExit(f'ERROR: resourceCaps: {res} has no stats entry to cap')
        stats[0]['baseStock'] = cap

    # a development's attributes laid on the faction's own trait (the faction row's first starting trait, id = faction):
    # the bonus works from the first second, so a raze match can test a kit piece (Siege Incentives) without research.
    # The development itself stays unresearched (the AI may still research it: the bonus then stacks).
    devs = {r['id']: r for r in db.rows('development')}
    for faction, grants in sc.get('grantDevelopments', {}).items():
        if faction not in db.ids('faction'):
            raise SystemExit(f'ERROR: grantDevelopments: unknown faction {faction}')
        bad = [g for g in grants if g not in devs]
        if bad:
            raise SystemExit(f'ERROR: grantDevelopments.{faction}: unknown development {bad}')
        trait = db.row('trait', faction)
        for g in grants:
            trait['attributes'] += [{k: a[k] for k in ('target', 'target2', 'ref', 'val', 'desc') if k in a} | {'displayed': False}
                                    for a in devs[g].get('attributes', []) if a.get('faction') in (None, faction)]

    for cid, value in sc.get('constants', {}).items():
        row = db.row('constant', cid)
        if isinstance(value, list):
            if len(value) != len(row.get('values', [])):
                raise SystemExit(f'ERROR: constant {cid}: expected {len(row.get("values", []))} per-difficulty values')
            for slot, v in zip(row['values'], value):
                slot['val'] = v
        else:
            row['value'] = value


# ---------------------------------------------------------------- other mods' packs

PACK_INFO = 'aimod.json'  # marker file inside our pack (the game loads only res.compressedN.pak: the name can't say it)


def pack_path(i):
    return GAME / ('res.compressed.pak' if i == 0 else f'res.compressed{i}.pak')


def mod_packs():
    """[(slot, path)] the game loads after the vanilla pack: res.compressed1..N up to the first gap (Main.loadPak)."""
    out, i = [], 1
    while pack_path(i).exists():
        out.append((i, pack_path(i)))
        i += 1
    return out


def is_ours(path, state=None):
    rec = (state or {}).get('pack')
    if rec and path.name == rec['name'] and sha256(path) == rec['sha256']:
        return True
    try:
        return PACK_INFO in pak.read_index(path)
    except (ValueError, OSError, IndexError):
        return False


def constant_count(raw):
    return [r['id'] for r in next(s for s in json.loads(raw)['sheets'] if s['name'] == 'constant')['lines']].index('Count')


def base_db(state):
    """(raw data.cdb, source) to build on: the data.cdb the game would use without our pack = the last other mod
    pack that has one (a later pack replaces the whole file), else vanilla. Building on it keeps that mod's changes
    (and its factions, units, ...) in the game while ours sits in the last slot."""
    vanilla = original_db()
    for _, path in reversed(mod_packs()):
        if is_ours(path, state):
            continue
        try:
            if 'data.cdb' not in pak.read_index(path):
                continue
            raw = pak.read_file(path, 'data.cdb')
        except (ValueError, OSError) as e:
            raise SystemExit(f'ERROR: {path.name} (another mod) is not a readable pack: {e}')
        if constant_count(raw) != constant_count(vanilla):
            raise SystemExit(f'ERROR: {path.name} (another mod) has a data.cdb from another game version (constants '
                             f'{constant_count(raw)} vs {constant_count(vanilla)}): the game rejects it '
                             '("Constants mismatch"). Update or remove that mod first.')
        return raw, path.name
    return vanilla, 'vanilla'


def base_fingerprint(state):
    return [[p.name, sha256(p)] for _, p in mod_packs() if not is_ours(p, state)]


def build(testbed, state=None):
    raw, source = base_db(state or load_state())
    db = Db(raw)
    if source != 'vanilla':
        print(f'Building on {source}\'s data.cdb (another mod): its changes are kept')
    n = apply_data_patches(db, strict=source == 'vanilla')
    if testbed:
        apply_scenario(db, load_scenario((state or {}).get('scenario')))
    elif not n:
        return None
    DIST.mkdir(exist_ok=True)
    raw = db.dump()
    (WORK / 'data.effective.cdb').write_bytes(raw)  # what the rules read for content lists (rules.common.game_rows)
    info = {'name': 'Dune Spice Wars AI mod (ai-mod)', 'kind': 'testbed' if testbed else 'aimod',
            'game_build': BASELINE['steam_build_id'], 'data_base': source,
            'base_data_sha256': BASELINE['database_sha256']}
    pack = pak.write({'data.cdb': raw, PACK_INFO: json.dumps(info, indent=1).encode()})
    out = DIST / ('testbed.pak' if testbed else 'aimod.pak')
    out.write_bytes(pack)
    print(f'Built {out.relative_to(MOD)}: {n} AI data change(s){" + testbed scenario" if testbed else ""}')
    return out


# ---------------------------------------------------------------- install / restore

def close_gap(slot):
    """Shift the packs after an emptied slot down by one: the game stops loading at the first gap."""
    i = slot
    while pack_path(i + 1).exists():
        pack_path(i + 1).rename(pack_path(i))
        print(f'{pack_path(i + 1).name} -> {pack_path(i).name} (another mod, load order kept)')
        i += 1


def install_pack(state, built):
    """Our pack goes in the last slot: its data.cdb (built on the other mods' one) must be the one the game uses."""
    remove_pack(state)
    base = base_fingerprint(state)
    dest = pack_path(len(mod_packs()) + 1)
    shutil.copyfile(built, dest)
    state['pack'] = {'name': dest.name, 'sha256': sha256(dest), 'kind': built.stem, 'base': base}
    others = [n for n, _ in base]
    print(f'Installed {dest.name}' + (f' (after other mods: {", ".join(others)})' if others else ''))


def remove_pack(state):
    """Our pack wherever it is (state record, else the marker inside), then close the gap behind it."""
    rec = state.pop('pack', None)
    for slot, path in mod_packs():
        if is_ours(path, {'pack': rec} if rec else None):
            path.unlink()
            print(f'Removed {path.name}')
            close_gap(slot)
            return


def pack_check(state):
    """The one check of our installed pack, used by verify, launch and match. Prints a loud warning per problem, naming
    the cause and the fix command. Returns True only when the base game data changed under our pack: our full data.cdb
    copy would then silently replace the new game data in the last slot (the caller refuses to start the game)."""
    rec = state.get('pack')
    if not rec:
        return False
    fix = 'Run `mod.cmd install` (or `mod.cmd testbed on`) again with the game closed.'
    packs = mod_packs()
    ours = next((p for _, p in packs if is_ours(p, state)), None)
    if ours is None:
        print(f'WARNING: our pack {rec["name"]} is gone from the game folder. {fix}')
    elif ours != packs[-1][1]:
        print(f'WARNING: our pack is not the last one loaded ({[p.name for _, p in packs]}): another mod\'s '
              f'data.cdb replaces ours. {fix}')
    elif rec.get('base') is not None and rec['base'] != base_fingerprint(state):
        print(f'WARNING: the packs of other mods changed since our pack was built (an update or a new mod). {fix}')
    if ours is not None:
        try:
            info = json.loads(pak.read_file(ours, PACK_INFO))
        except (ValueError, OSError, KeyError):
            info = {}
        if info.get('game_build') not in (None, BASELINE['steam_build_id']):
            print(f'WARNING: our pack was built for game build {info["game_build"]}, baseline is '
                  f'{BASELINE["steam_build_id"]}. {fix}')
        if info.get('base_data_sha256') not in (None, BASELINE['database_sha256']):
            print(f'WARNING: our pack was built on a different vanilla data.cdb than baseline.json. {fix}')
    try:
        base_sha = hashlib.sha256(pak.read_file(pack_path(0), 'data.cdb')).hexdigest()
    except (ValueError, OSError, KeyError) as e:
        print(f'WARNING: cannot read data.cdb of res.compressed.pak ({e}); the base data was not checked.')
        return False
    if base_sha != BASELINE['database_sha256']:
        print('ERROR: the base game data.cdb changed (game update?). Our pack holds a full copy of the OLD data and, '
              'as the last pack, would silently replace the new game data. Run `mod.cmd uninstall` (game closed), '
              're-verify the patches on the new build, update baseline.json, then `mod.cmd install`.')
        return True
    return False


def launch_check():
    """Before `launch` / `match`: warn loudly on any pack problem, refuse when the base game data changed."""
    if pack_check(load_state()):
        raise SystemExit('Refusing to start the game: stale data pack (see above).')


BUILD_ROOTS = ('boot.py', 'inject.py', 'microtrace.py', 'aware.py', 'behave.py')  # tools/ files the boot patch starts from
BUILD_DATA = (  # repo files compiled into the patched boots (boot.py, rules/doctrine.py)
    ('testbed', 'ailog.json'),
    ('docs', 'strategy', 'DOCTRINE.md'),
    ('docs', 'strategy', 'ARMORY-OPS.md'),
)
BUILD_WORK_DATA = (  # CastleDB inputs read by rules/game_data.py (original is read even when effective exists)
    'data.original.cdb',
    'data.effective.cdb',
)


def build_sources():
    """Every tools/ file the boot patch can import: BUILD_ROOTS, all of tools/rules/, and whatever they import,
    followed through the import statements (parsed, not executed: needs neither crashlink nor the game data)."""
    tools = MOD / 'tools'
    todo = [tools / r for r in BUILD_ROOTS] + sorted((tools / 'rules').rglob('*.py'))
    seen = set()
    while todo:
        path = todo.pop()
        if path in seen:
            continue
        seen.add(path)
        for node in ast.walk(ast.parse(path.read_bytes(), str(path))):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                parts = name.split('.')
                for i in range(1, len(parts) + 1):  # a.b.c: a/__init__.py, a/b.py or a/b/__init__.py, ...
                    base = tools.joinpath(*parts[:i])
                    todo += [c for c in (base.with_suffix('.py'), base / '__init__.py') if c.is_file()]
    return sorted(seen)


def build_inputs():
    """(hash label, path) pairs for every source and data file compiled into the patched boots."""
    entries = [(f.relative_to(MOD).as_posix(), f) for f in build_sources()]
    for parts in BUILD_DATA:
        entries.append(('/'.join(parts), MOD.joinpath(*parts)))
    for name in BUILD_WORK_DATA:
        path = WORK / name
        if path.exists():
            entries.append((f'work/{name}', path))
    return entries


def tool_hash():
    """Changes whenever patch code or compiled build data changes, forcing a re-patch."""
    h = hashlib.sha256()
    for label, path in build_inputs():
        data = path.read_bytes()
        h.update(label.encode('utf-8') + b'\0' + f'{len(data)}\0'.encode('ascii') + data)
    try:
        version = importlib.metadata.version('crashlink').encode('utf-8')  # the bytecode library the build rewrites with
        h.update(b'pkg:crashlink\0' + f'{len(version)}\0'.encode('ascii') + version)
    except importlib.metadata.PackageNotFoundError:
        pass
    return h.hexdigest()[:16]


def testbed_patch_ids(sc):
    """The testbed's boot patches: the fixed set, plus one `allow-victory-<name>` per `allowVictories` entry and
    `ai-difficulty-<level>` for an `aiDifficulty` below Insane (never in a plain install)."""
    level = sc.get('aiDifficulty', 'Insane')
    return (TESTBED_BOOT_PATCHES
            + [f'allow-victory-{n}' for n in sc.get('allowVictories', [])]
            + ([f'ai-difficulty-{level}'] if level != 'Insane' else []))


def build_boots(todo, patch_ids, wormtest=None, campaign_target=None, optest=None, roleplay=None):
    import boot  # needs crashlink (.venv)
    if len(todo) > 1:
        from concurrent.futures import ProcessPoolExecutor
        try:
            pool = ProcessPoolExecutor(max_workers=len(todo))
        except PermissionError:
            # Restricted Windows tokens may deny creation of the worker pipes.
            print('Worker pool unavailable (access denied). Building boots sequentially.')
        else:
            with pool:
                futs = {name: pool.submit(boot.apply, BACKUP / name, patch_ids, wormtest, campaign_target, optest,
                                    roleplay)
                        for name in todo}
                return {name: f.result() for name, f in futs.items()}
    return {name: boot.apply(BACKUP / name, patch_ids, wormtest, campaign_target, optest, roleplay) for name in todo}


def set_switches(switches):
    """A scenario's `switches` ({rules/thresholds.py config name: list of faction kinds}, VANILLA_FACTIONS) reach the build
    through AIMOD_SWITCHES, which thresholds.py applies at import, before any rule module copies its values (build workers
    inherit it). Validated here, before any build: an unknown name or kind stops `testbed on`."""
    if 'rules.thresholds' in sys.modules:
        raise SystemExit('ERROR: switches must be set before the rules are imported')
    os.environ['AIMOD_SWITCHES'] = json.dumps(switches or {})
    try:
        import rules.thresholds  # noqa: F401
    except ValueError as e:
        raise SystemExit(f'ERROR: scenario switches: {e}')


def patch_boots(state, patch_ids, wormtest=None, campaign_target=None, switches=None, optest=None, roleplay=None):
    """wormtest / campaign_target / switches / optest: the scenario's `wormTest` (rules/wormtest.py) / `campaignTarget`
    (rules/bkcamp/muster.py) / `switches` (set_switches, applied by the caller) / `opTest` (rules/optest.py) / `roleplay` (rules/roleplay.py); a different value than the installed
    boots' re-patches, and the boot record (archived with each log) names them.

    Crash-safe: the new boots are staged as temp files, state.json then records every new boot (`boot`) and the names
    being swapped (`pending`), and only then does each temp file replace its boot (os.replace, atomic). A kill leaves each
    boot either original or patched, and state.json knows what the patched hash is: `testbed on` converges,
    `testbed off` restores."""
    BACKUP.mkdir(exist_ok=True)
    for name in BOOTS:
        (GAME / (name + '.aimod.tmp')).unlink(missing_ok=True)  # staged by a killed run
    recs = state.setdefault('boot', {})
    tool = tool_hash()
    todo = []
    for name in BOOTS:
        path = GAME / name
        current = sha256(path)
        ours = name in recs and current == recs[name]['patched']
        if (ours and recs[name]['patches'] == patch_ids and recs[name].get('wormTest') == wormtest
                and recs[name].get('campaignTarget') == campaign_target
                and recs[name].get('opTest') == optest
                and recs[name].get('roleplay') == roleplay
                and (recs[name].get('switches') or {}) == (switches or {})
                and recs[name].get('tool') == tool):
            print(f'{name}: already patched')
            continue
        if ours:  # patch set or injector changed: start again from the verified original
            if sha256(BACKUP / name) != BASELINE['files'][name]:
                raise SystemExit(f'ERROR: backup of {name} is invalid; use Steam > Verify files')
        elif current == BASELINE['files'][name]:
            atomic_write(BACKUP / name, path.read_bytes())
        else:
            raise SystemExit(f'ERROR: {name} is not the baseline original; restore it (Steam > Verify files) first')
        todo.append(name)
    # Finish every requested build before replacing either installed boot.
    results = build_boots(todo, patch_ids, wormtest, campaign_target, optest, roleplay)
    staged, reports = {}, {}
    try:
        for name in todo:
            out, report = results[name]
            tmp = GAME / (name + '.aimod.tmp')
            with open(tmp, 'wb') as f:
                f.write(out)
                f.flush()
                os.fsync(f.fileno())
            staged[name] = tmp
            ai_report = report.get('ai-log')
            schema = ai_report.pop('log_schema', None) if isinstance(ai_report, dict) else None  # docs/LOG-CONTRACT.md: archived with each log
            crumbs = ai_report.pop('crumbs', None) if isinstance(ai_report, dict) else None  # rules/crumbs.py: archived with each log
            reports[name] = report
            recs[name] = {'patches': patch_ids, 'patched': hashlib.sha256(out).hexdigest(), 'tool': tool,
                          'wormTest': wormtest, 'campaignTarget': campaign_target, 'opTest': optest,
                          'roleplay': roleplay,
                          'switches': switches or {},
                          'log_schema': schema,
                          'crumbs': crumbs}
        if staged:
            require_game_closed()  # `testbed on` builds for minutes; a Steam launch could have started meanwhile
            state['pending'] = list(staged)
            save_state(state)  # before the first replace: the record `testbed off` / `verify` / the next `on` work from
            for name in list(staged):
                os.replace(staged.pop(name), GAME / name)
                print(f'{name}: patched {reports[name]}')
            state.pop('pending')
            save_state(state)
    finally:
        for tmp in staged.values():
            tmp.unlink(missing_ok=True)


def restore_boots(state):
    """Put each recorded boot back, saving state.json after each one so a failure part-way keeps what is left to do."""
    for name, rec in list(state.get('boot', {}).items()):
        path, backup = GAME / name, BACKUP / name
        current = sha256(path)
        if current == rec['patched']:
            if sha256(backup) != BASELINE['files'][name]:
                raise SystemExit(f'ERROR: backup of {name} is invalid; use Steam > Verify files')
            atomic_write(path, backup.read_bytes())
            print(f'{name}: restored')
        elif current == BASELINE['files'][name]:
            print(f'{name}: already the original (an interrupted patch never replaced it)')
        else:
            print(f'{name}: not our patched version (game updated?); left untouched')
        del state['boot'][name]
        save_state(state)
    state.pop('pending', None)


FAST_SPEED = 4  # the speed every shipped macro sets (`speed 4`); a scenario's `speed` replaces exactly that command


def scenario_speed(sc):
    """The scenario's `speed` key (docs/TESTBED.md), validated: a number in [1, 20] (20 = the game's own
    Game_GigaFastForward_Speed), default FAST_SPEED. Raises SystemExit on anything else."""
    v = sc.get('speed', FAST_SPEED)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= 20:
        raise SystemExit(f'ERROR: scenario speed must be a number from 1 to 20, got {v!r}')
    return int(v) if v == int(v) else v


def check_fast_keys(sc):
    """Validate the fast-testing keys (`speed`, `allowVictories`, `aiDifficulty`) before any build."""
    scenario_speed(sc)
    import boot  # needs crashlink (.venv)
    allow = sc.get('allowVictories', [])
    if not isinstance(allow, list) or len(set(allow)) != len(allow) or any(n not in boot.ALLOWABLE_VICTORIES for n in allow):
        raise SystemExit(f'ERROR: scenario allowVictories must be a list of distinct names from {list(boot.ALLOWABLE_VICTORIES)}, got {allow!r}')
    if sc.get('aiDifficulty', 'Insane') not in boot.AI_DIFFICULTIES:
        raise SystemExit(f'ERROR: scenario aiDifficulty must be one of {list(boot.AI_DIFFICULTIES)}, got {sc.get("aiDifficulty")!r}')


def check_roleplay(sc):
    """Admission of the scenario's `roleplay` policy (rules/roleplay.py): refused as one unit before any build."""
    from rules import roleplay, thresholds
    factions = sc['factions']
    human = factions[sc['humanSlot']] if 0 <= sc['humanSlot'] < len(factions) else None
    macros = [c for cmds in sc['macros'].values() for c in cmds]
    try:
        roleplay.parse_roleplay(sc.get('roleplay'), factions, thresholds.VANILLA_FACTIONS, human, macros)
    except ValueError as e:
        raise SystemExit(f'ERROR: scenario roleplay: {e}')


def x4_scale(sc):
    """Factor from x4 real time to this scenario's speed (real minutes shrink by it): 4 / speed."""
    return FAST_SPEED / scenario_speed(sc)


def expand_macros(sc):
    wars = [f'relationship {a} {b} War' for a, b in itertools.combinations(sc['factions'], 2)]
    slots = [[] for _ in MACRO_KEYS]
    speed = scenario_speed(sc)
    for key, cmds in sc['macros'].items():
        out = []
        for c in cmds:
            if c == f'speed {FAST_SPEED}':
                c = f'speed {speed}'
            out += wars if c == '{WAR_ALL}' else [c.replace('{humanSlot}', str(sc['humanSlot']))]
        slots[MACRO_KEYS[key]] = out
    return slots


TESTBED_CMD = re.compile(r'(?:allFactionsNewGame\b.*|ai true|fog|speed [\d.]+|seed \d+|resAll \w+ \d+|res \w+ \d+'
                         r'|relationship \w+ \w+ \w+)')


def is_testbed_slot(slot):
    """True when a prefs macro slot is one the testbed wrote: non-empty and every command is one a scenario macro
    emits (the fixed shapes above, or a line some testbed/scenarios/*.json or scenario.json macro lists verbatim)."""
    if not slot:
        return False
    known = set()
    for path in (MOD / 'testbed').glob('**/*.json'):
        try:
            macros = json.loads(path.read_text()).get('macros') or {}
        except (ValueError, AttributeError):
            continue
        known.update(c for cmds in macros.values() if isinstance(cmds, list) for c in cmds if isinstance(c, str))
    return all(TESTBED_CMD.fullmatch(c) or c in known for c in slot)


def clean_macros(slots):
    """(slots with every testbed-written slot emptied and padded to all MACRO_KEYS, number of slots dropped). The one
    rule for what a `prefs` snapshot may hold: the user's own macros, never ours."""
    out = [list(s) for s in slots][:len(MACRO_KEYS)]
    out += [[] for _ in range(len(MACRO_KEYS) - len(out))]
    dropped = 0
    for i, slot in enumerate(out):
        if is_testbed_slot(slot):
            out[i], dropped = [], dropped + 1
    return out, dropped


def set_prefs(state, sc):
    path = GAME / 'prefs.sav'
    prefs = hxser.load_save(path.read_text(encoding='utf-8'))
    # a scenario's `seed N` macro line stores N in prefs.sav for good (PREFS.seed > 0 fixes every later map), so the seed is restored too
    if 'prefs' not in state:  # never re-taken: prefs.sav may already hold our macros (an earlier `on` whose record was lost)
        macros, dropped = clean_macros(prefs['shortcutCommands'])
        if dropped:
            print(f'WARNING: prefs.sav already held {dropped} testbed macro slot(s) and no snapshot existed; the snapshot '
                  'keeps those slots empty (the game default), not the testbed macros')
        state['prefs'] = {'shortcutCommands': macros, 'noFog': prefs['admin']['noFog'], 'seed': prefs.get('seed', 0)}
    save_state(state)  # the snapshot is on disk before prefs.sav changes: a crash between the two must not lose it
    prefs['shortcutCommands'] = expand_macros(sc)
    prefs['admin']['noFog'] = bool(sc['noFog'])
    path.write_text(hxser.dump_save(prefs), encoding='utf-8')
    print('prefs.sav: macros ' + ', '.join(f'{k}={len(v)}' for k, v in zip(MACRO_KEYS, prefs['shortcutCommands'])))


def restore_prefs(state):
    old = state.pop('prefs', None)
    if not old:
        return
    path = GAME / 'prefs.sav'
    prefs = hxser.load_save(path.read_text(encoding='utf-8'))
    macros, dropped = clean_macros(old['shortcutCommands'])  # also cleans a snapshot polluted before this rule existed
    if dropped:
        print(f'WARNING: the prefs snapshot held {dropped} testbed macro slot(s) (no clean original was ever saved); '
              'those slots are restored empty (the game default). Re-enter your own macros in the game if you had any')
    prefs['shortcutCommands'], prefs['admin']['noFog'] = macros, old['noFog']
    if 'seed' in old:  # records written before 2026-12-16 have no seed
        prefs['seed'] = old['seed']
    path.write_text(hxser.dump_save(prefs), encoding='utf-8')
    print('prefs.sav: restored macros/fog/seed')


# ---------------------------------------------------------------- commands

def capture_launch(state, sc):
    """The scenario resolved by `testbed on` and the facts around it (tools/logarchive.py `launch_record`); `mod log` binds it
    to the archive of the match that follows. Replaced by the next `testbed on`, dropped by `testbed off`."""
    import logarchive
    from goalspec import GAME_PATH
    goals = GAME / GAME_PATH
    return logarchive.launch_record(
        state.get('scenario'), sc, logarchive.git_state(MOD), state.get('pack'),
        {name: rec.get('patched') for name, rec in state.get('boot', {}).items()},
        sha256(goals) if goals.exists() else None, datetime.datetime.now().astimezone(),
        game_build=BASELINE['steam_build_id'])


def cmd_testbed(args):
    state = load_state()
    if args.action == 'status':
        print(json.dumps(state, indent=2) if state else 'Nothing installed')
        if state.get('prefs') and clean_macros(state['prefs']['shortcutCommands'])[1]:
            print('WARNING: prefs snapshot holds testbed macros (not your own); `testbed off` restores those slots empty')
        return
    require_game_closed()
    if args.action == 'on':
        verify()
        state['scenario'] = args.scenario
        sc = load_scenario(args.scenario)
        check_fast_keys(sc)
        set_switches(sc.get('switches'))
        check_roleplay(sc)
        built = build(testbed=True, state=state)
        patch_boots(state, testbed_patch_ids(sc), sc.get('wormTest'), sc.get('campaignTarget'), sc.get('switches'),
                    sc.get('opTest'), sc.get('roleplay'))
        save_state(state)
        set_prefs(state, sc)
        save_state(state)
        install_pack(state, built)
        state['launch'] = capture_launch(state, sc)
        save_state(state)
        print(f"Testbed ON{' (scenario ' + args.scenario + ')' if args.scenario else ''}. Menu: press O. In game: press P. "
              'See docs/TESTBED.md')
    else:
        cmd_uninstall(args)


def cmd_install(args):
    require_game_closed()
    state = load_state()
    if state.get('boot') or state.get('prefs'):
        raise SystemExit('ERROR: testbed is on; run `testbed off` first')
    built = build(testbed=False, state=state)
    if not built:
        raise SystemExit('Nothing to install: patches/data.json is empty')
    install_pack(state, built)
    save_state(state)


def cmd_uninstall(args):
    require_game_closed()
    state = load_state()
    remove_pack(state)
    save_state(state)  # after each step: a failure later keeps the steps already undone out of the record
    restore_prefs(state)
    save_state(state)
    restore_boots(state)
    state.pop('scenario', None)  # a later plain match must not run the old scenario's L macro (review)
    state.pop('launch', None)  # nothing installed: a later log must not bind this scenario
    save_state(state)
    print('Game restored to vanilla (our files only)')


def cmd_launch(args):
    launch_check()
    launch = load_state().get('launch')
    if isinstance(launch, dict) and launch.get('match') is not None:  # a hand-played game is no longer the recorded match
        state = load_state()
        state['launch']['match'] = None
        save_state(state)
    os.startfile('steam://rungameid/1605220')


def funcs_index():
    idx = WORK / 'funcs.tsv'
    if not idx.exists():
        cmd_index(None)
    return [line.split('\t', 1) for line in idx.read_text(encoding='utf-8').splitlines()]


GAME_LINE = re.compile(r'^\s*[\d.]+\s+\[\w+\] ')  # `<seconds>  [Tag] message`: starts a game.log entry
GAME_FAULT = re.compile(r'Access violation|Null access|Uncaught exception|\w*Exception\b'
                        r'|Invalid (?:memory|field|array|object|enum|cast|access)')


def health(path, text=None):
    """Game exceptions in game.log; injected functions have debug info 'hxd/App.hx line 0'. An exception is a `[Game]`
    line matching GAME_FAULT plus the lines after it up to the next log entry, blank line or AIMOD row."""
    errors, ours, kinds = 0, 0, {}
    block = []
    if text is None:
        text = path.read_text(encoding='utf-8', errors='replace')

    def close():
        nonlocal errors, ours
        if block and '[Game] ' in block[0] and GAME_FAULT.search(block[0].split('] ', 1)[-1]):
            errors += 1
            msg = block[0].split('] ', 1)[-1][:60]
            kinds[msg] = kinds.get(msg, 0) + 1
            ours += any('hxd/App.hx line 0' in b for b in block)
        block.clear()

    for line in text.splitlines():
        if GAME_LINE.match(line):
            close()
            block.append(line)
        elif not line.strip() or 'AIMOD {' in line:
            close()
        elif block:
            block.append(line)
    close()
    # exceptions our rules caught themselves (rules.crumbs.make_trap_hook: `trap` rows, 1 per rule per 30 s)
    traps = {}
    for m in re.finditer(r'AIMOD \{e : trap, src : ([\w.]+), err : (.{0,80})', text):
        k = f'{m.group(1)} ({m.group(2).split(", t : ")[0]})'
        traps[k] = traps.get(k, 0) + 1
    trap_s = ''
    if traps:
        trap_s = ' | RULE TRAPS (rule failing silently, x = rows at most 1 / 30 s): ' + '; '.join(
            f'{k} x{v}' for k, v in sorted(traps.items(), key=lambda kv: -kv[1])[:5])
    probes = len(re.findall(r'AIMOD \{e : rfail(?:,|})', text))
    if probes:
        trap_s += f' | RULE FAILURES: {probes} step-probe reports (silent rule exceptions)'
    if not errors:
        if traps or probes:
            return 'HEALTH ERROR: caught rule failures despite no uncaught game exceptions' + trap_s
        return 'HEALTH OK: no game exceptions in game.log' + trap_s
    top = ', '.join(f'{k} x{v}' for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])[:3])
    verdict = 'INJECTED CODE IS FAILING - run `testbed off` and report' if ours else 'not from injected code'
    return f'HEALTH: {errors} game exceptions ({ours} through injected code: {verdict}). {top}' + trap_s


def _installed_crumbs(installed):
    """Source-location map agreed on by every installed boot record; None when missing, invalid, or conflicting."""
    if set(installed) != set(BOOTS):
        return None
    maps, configs = [], []
    for name in BOOTS:
        rec = installed.get(name)
        if not isinstance(rec, dict):
            return None
        cmap = rec.get('crumbs')
        if not isinstance(cmap, list) or not all(isinstance(line, str) for line in cmap):
            return None
        maps.append(cmap)
        configs.append((
            rec.get('tool'),
            tuple(rec.get('patches') or ()),
            json.dumps(rec.get('wormTest'), sort_keys=True),
            rec.get('campaignTarget'),
            json.dumps(rec.get('opTest'), sort_keys=True),
            json.dumps(rec.get('roleplay'), sort_keys=True),
            json.dumps(rec.get('switches') or {}, sort_keys=True),
        ))
    if any(cfg != configs[0] for cfg in configs[1:]) or any(m != maps[0] for m in maps[1:]):
        return None
    return list(maps[0])


def cmd_log(args):
    import aireport
    import logarchive
    import logfeedback
    import logdata
    for name in ('entity', 'order', 'session'):
        if getattr(args, name) is not None and getattr(args, name) <= 0:
            raise UserError(f'--{name} must be a positive integer')
    src = Path(args.file) if args.file else GAME / 'game.log'
    raw = src.read_bytes()
    decode_errors = False
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        decode_errors = True
        text = raw.decode('utf-8', errors='replace')
    lines = text.splitlines()
    provenance = logarchive.inspect_archive(src, raw)
    crumbs = logarchive.source_map(src, provenance) if args.file else None
    archived = None
    if not args.file and 'AIMOD {' in text:
        state = load_state()
        installed = state.get('boot', {})
        log_time = src.stat().st_mtime_ns
        # A source edit during a match invalidates current line numbers. The launch still
        # describes that match if the recorded boot hashes agree with the files on disk.
        boots_match = (set(installed) == set(BOOTS)
                       and all(isinstance(installed[name], dict) and (GAME / name).is_file()
                               and (GAME / name).stat().st_mtime_ns <= log_time
                               and sha256(GAME / name) == installed[name].get('patched') for name in BOOTS))
        try:
            tools_match = boots_match and {record.get('tool') for record in installed.values()} == {tool_hash()}
        except (OSError, SyntaxError) as exc:
            print(f'WARNING: cannot check current sources, archiving without line numbers ({exc})', file=sys.stderr)
            tools_match = False
        crumbs = _installed_crumbs(installed) if tools_match else None
        memory = GAME / 'game.memory.json'  # match.ps1's D4X.exe memory samples; only the match that wrote this log counts
        samples = None
        try:
            if memory.exists() and memory.stat().st_mtime_ns >= log_time - 120 * 10**9:
                samples = json.loads(memory.read_text(encoding='utf-8-sig'))  # PowerShell 5.1 writes a BOM
        except (OSError, ValueError) as exc:
            print(f'WARNING: skipping unreadable memory samples ({exc})', file=sys.stderr)
        recorded = state.get('launch')
        same_launch = (boots_match and isinstance(recorded, dict)
                       and recorded.get('boot_sha256') == {name: installed[name]['patched'] for name in BOOTS}
                       and recorded.get('pack') == state.get('pack'))
        launch = logarchive.bind_launch(recorded, log_time, same_launch)
        archived = logarchive.archive(raw, WORK / 'logs', {'installed_boots': installed, 'crumbs': crumbs,
                                      'source_map_matches_build': tools_match, 'launch': launch,
                                      'health': health(src, text) if '[Game]' in text else None,
                                      'memory': logarchive.memory_record(samples)})
        provenance = logarchive.inspect_archive(archived, raw)
        crumbs = logarchive.source_map(archived, provenance)
    health_text = health(src, text) if '[Game]' in text else 'HEALTH unavailable: AIMOD-only log; original game exceptions were not archived'
    events = aireport.parse_lines(lines)
    # the log contract of the build that wrote it (docs/LOG-CONTRACT.md); None for logs archived before it
    schema = logarchive.log_schema(archived or src, provenance) if archived or args.file else None
    prepared = logdata.prepare(events, schema)
    sessions = logdata.sessions(prepared)
    if args.session is not None and args.session not in sessions:
        raise UserError(f'session {args.session} is not present; available sessions: {sessions}')
    if len(sessions) > 1:
        crumbs = None  # one sidecar cannot establish the build map for every concatenated run
        if args.session is None and (args.details or args.all or args.score or args.around):
            raise UserError('multiple sessions detected; choose --session N for a detailed report or timeline')
    selected = [e for e in prepared if logdata.matches(e, args.faction, args.event, args.entity, args.order, args.session)]
    report = logfeedback.analyze(events, args.faction, args.event, crumbs, args.entity, args.order, args.session,
                                 schema, prepared=prepared, source_sha256=logarchive.digest(raw),
                                 launch=logarchive.launch_facts(provenance))
    report.update(health=health_text, archive=str(archived) if archived else None, source_map_available=crumbs is not None,
                  source={'path': str(src.resolve()), 'sha256': logarchive.digest(raw), 'bytes': len(raw),
                          'decode_errors': decode_errors},
                  provenance={k: v for k, v in provenance.items() if k != 'metadata'})

    def finish():
        if args.strict and (not selected or decode_errors or provenance['status'] in ('invalid', 'mismatch')
                            or health_text.startswith(('HEALTH ERROR', 'HEALTH:'))
                            or logfeedback.failed_validation(report)):
            print('STRICT: damaged/incomplete telemetry, integrity failure, or logged errors', file=sys.stderr)
            raise SystemExit(2)

    if args.events_jsonl:
        for e in selected:
            print(json.dumps(logdata.export_record(e, report['source']['sha256']), allow_nan=False))
        finish()
        return
    if args.raw:
        print('\n'.join(lines[e['_line'] - 1][lines[e['_line'] - 1].find('AIMOD'):]
                        for e in selected))
        finish()
        return
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
        finish()
        return
    if args.worm_episodes:
        worm_verdict(selected, finish)
        return
    print(health_text)
    print(f'Source: {report["source"]["sha256"][:16]} | archive={provenance["status"]} | source map={crumbs is not None}')
    memory_line = logarchive.memory_line(provenance['metadata'])
    if memory_line:
        print(memory_line)
    if provenance['issues'] or decode_errors:
        print('DATA WARNING: ' + '; '.join(provenance['issues'] + (['invalid UTF-8; original bytes preserved'] if decode_errors else [])))
    if args.score:
        import scorecard
        session_rows = prepared if args.session is None else [e for e in prepared if e['_session'] == args.session]
        print(scorecard.scorecard([e for e in selected if logdata.usable(e)], logarchive.launch_facts(provenance), session_rows))
    elif args.around:
        print(aireport.around(selected, aireport.parse_clock(args.around), args.window, args.faction,
                              include_noisy=bool(args.event)))
    elif args.details or args.all:
        print(aireport.summarize([e for e in selected if not e['_validation_errors'] and e.get('_parse', 'full') == 'full'],
                                args.faction, args.all, crumbs=crumbs))
        if args.session is not None or 'strategy' in report:   # the full push-to-victory lines and bad-action ledger
            print('\n'.join(logfeedback.format_strategy_details(report.get('strategy'))))
    else:
        print(logfeedback.format_feedback(report))
    if archived:
        print(f'Archive: {archived}')
    finish()
    return selected, report


EARLY_RATE = 3.75  # game s per real s at x4 over the first minutes (measured on nine archives)
STALE_LOG_SLACK_NS = 2_000_000_000  # 2 s filesystem mtime granularity slack for fresh-log check
_REVIEWED_MATCH_ARCHIVES = set()


def review_fresh_match(log_path, prev_sha, started_ns, *, reviewed=None):
    """Reuse the cached `cmd_log` review once per fresh archive after an unattended match, rejecting stale logs."""
    import logarchive
    log_path = Path(log_path)
    if not log_path.exists():
        print('Post-match review skipped: missing game.log.')
        return {'status': 'rejected', 'reason': 'missing'}
    raw = log_path.read_bytes()
    cur_sha = logarchive.digest(raw)
    cur_mtime = log_path.stat().st_mtime_ns
    if prev_sha is not None and cur_sha == prev_sha:
        print('Post-match review skipped: stale game.log (unchanged since match start).')
        return {'status': 'rejected', 'reason': 'unchanged', 'sha256': cur_sha}
    if started_ns is not None and cur_mtime < started_ns - STALE_LOG_SLACK_NS:
        print('Post-match review skipped: stale game.log (older than match start).')
        return {'status': 'rejected', 'reason': 'stale_mtime', 'sha256': cur_sha}
    if b'AIMOD {' not in raw:
        print('Post-match review skipped: game.log contains no AIMOD telemetry.')
        return {'status': 'rejected', 'reason': 'no_aimod', 'sha256': cur_sha}
    seen = reviewed if reviewed is not None else _REVIEWED_MATCH_ARCHIVES
    persisted = load_state().get('last_reviewed_match_archive') if reviewed is None else None
    if cur_sha in seen or persisted == cur_sha:
        return {'status': 'already_reviewed', 'sha256': cur_sha, 'reused': True}
    is_game_log = log_path.resolve() == (GAME / 'game.log').resolve()
    log_args = argparse.Namespace(
        file=None if is_game_log else str(log_path), faction=None, all=False, raw=False, details=False,
        json=False, events_jsonl=False, event=None, entity=None, order=None, session=None,
        strict=False, score=False, around=None, worm_episodes=False, window=60,
    )
    _, report = cmd_log(log_args)
    seen.add(cur_sha)
    if reviewed is None:
        state = load_state()
        state['last_reviewed_match_archive'] = cur_sha
        save_state(state)
    return {'status': 'reviewed', 'sha256': cur_sha, 'archive': report.get('archive'), 'strategy': report.get('strategy')}


def match_args(sc, minutes, fg=False):
    """match.ps1 arguments. The scenario's L macro boosts the leader after lateMinutes (real minutes at x4): at another
    `speed` that is a game time (lateMinutes * 60 * EARLY_RATE game s), which the script waits for in the live log, with
    the real time scaled by 4 / speed as the fallback. `minutes` stays real minutes: at speed 8 give half for the same game time."""
    late = sc.get('lateMinutes', 0)
    args = ['-Minutes', str(minutes), '-LateMin', str(late * x4_scale(sc))]
    if late and scenario_speed(sc) != FAST_SPEED:
        args += ['-LateGame', str(late * 60 * EARLY_RATE)]
    return args + (['-InputMode', 'fg'] if fg else [])


def match_scenario(state):
    """Use the installed macro schedule, even if a generated scenario was edited or removed since installation."""
    if not state.get('prefs'):
        return {}
    launch = state.get('launch')
    if isinstance(launch, dict) and isinstance(launch.get('scenario'), dict):
        if launch.get('scenario_name') != state.get('scenario'):
            raise SystemExit('Inconsistent testbed scenario. Run testbed on again before starting a match.')
        return launch['scenario']
    return load_scenario(state['scenario']) if state.get('scenario') else {}  # pre-launch-record installations


def run_match(minutes, fg=False):
    launch_check()
    state = load_state()
    sc = match_scenario(state)
    if scenario_speed(sc) != FAST_SPEED:
        print(f'speed x{scenario_speed(sc)}: {minutes} real min = about {minutes * scenario_speed(sc) * 60 * EARLY_RATE / FAST_SPEED / 60:.0f} game min '
              'if the rate keeps up (measure it)')
    import logarchive
    from goalspec import GAME_PATH
    log_path = GAME / 'game.log'
    prev_sha = sha256(log_path) if log_path.exists() else None
    started = datetime.datetime.now().astimezone()
    started_ns = int(started.timestamp() * 10 ** 9)
    proc = subprocess.Popen(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                             str(Path(__file__).with_name('match.ps1'))] + match_args(sc, minutes, fg),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace')
    out = []
    for line in proc.stdout:  # shown as it comes; the `end:` line is the stop reason the archive records
        print(line, end='', flush=True)
        out.append(line)
    rc = proc.wait()
    ended = datetime.datetime.now().astimezone()
    stop, end_line = logarchive.stop_reason(rc, ''.join(out))
    state = load_state()
    if isinstance(state.get('launch'), dict):
        goals = GAME / GAME_PATH
        state['launch']['match'] = {'minutes': minutes, 'time_cap_real_s': round(minutes * 60), 'started': started.isoformat(timespec='seconds'),
                                    'started_ns': started_ns, 'ended_ns': int(ended.timestamp() * 10 ** 9),
                                    'rc': rc, 'stop': stop, 'end': end_line, 'foreground_input': bool(fg),
                                    'goals_sha256_at_end': sha256(goals) if goals.exists() else None,
                                    # the driver's own lines (key presses, P / L confirmations, late boost): the only record of
                                    # what was pressed when (2026-12-17 pivot4: "L never applied" could not be told from "never pressed")
                                    'driver_log': [ln.rstrip() for ln in out][-400:]}
        save_state(state)
    try:
        review_fresh_match(log_path, prev_sha, started_ns)
    except Exception as exc:
        print(f'Post-match review failed (match exit status preserved): {type(exc).__name__}: {exc}', file=sys.stderr)
    if rc:
        raise SystemExit(rc)


def fresh_match(parser, scenario):
    """Install the scenario, run a 10-minute Steam match and return the strict-checked rows of its one new log. The
    match starts without goals: an earlier session's goal file moves to goals.previous.json (every revision in it is
    new to a new match, so its first poll applied the last match's goals: wormtest 2026-12-15 20:18)."""
    from goalspec import GAME_PATH
    cmd_testbed(parser.parse_args(['testbed', 'on', '--scenario', scenario]))
    goals = GAME / GAME_PATH
    if goals.exists():
        goals.replace(goals.with_name('goals.previous.json'))
        print(f'Moved {GAME_PATH} to goals.previous.json: a check match starts without goals.')
    log = GAME / 'game.log'
    previous = sha256(log) if log.exists() else None
    run_match(10)
    if not log.exists() or sha256(log) == previous:
        raise SystemExit('No new game.log. Refusing to report an earlier match.')
    rows, report = cmd_log(parser.parse_args(['log', '--strict']))
    if report.get('multiple_sessions') or not report['health'].startswith('HEALTH OK'):
        raise SystemExit('Expected one match with game health available.')
    return rows


def worm_verdict(rows, finish=None):
    """Print the worm-test episodes; after `finish` (strict checks), exit 3 unless every kind is covered."""
    import logfeedback
    report = logfeedback.worm_episodes(rows)
    print(logfeedback.format_worm_episodes(report))
    if finish:
        finish()
    if not report['covered']:
        raise SystemExit(3)


def check_worm(parser):
    worm_verdict(fresh_match(parser, 'wormtest'))


OPZ_WINDOW_S = 30  # game s after a forced cast in which the army's `opz` row must appear (rules/opzone.py ticks every 2 s)


def opzone_report(rows):
    """Print each forced cast (`optest`, rules/optest.py) with the first `opz` row of the same army in OPZ_WINDOW_S after it, and
    the go / stay counts of every `opz` row. Returns True when every cast was applied (ok 1) and got such a row."""
    import logfeedback as lf
    ok_rows = [r for r in rows if not r.get('_validation_errors') and lf.time_of(r) is not None]
    army = lambda r: r['a'].get('id') if isinstance(r.get('a'), dict) else None  # noqa: E731
    casts = [r for r in ok_rows if r.get('e') == 'optest']
    opz = [r for r in ok_rows if r.get('e') == 'opz']
    print(f'# Op-zone test: {len(casts)} forced casts, {len(opz)} opz rows (decision window {OPZ_WINDOW_S} s)')
    print('  time   faction    army                 applied  first opz  left  hp%  gain%  ex s')
    covered = bool(casts)
    for c in casts:
        at = lf.time_of(c)
        hit = next((r for r in opz if army(r) == army(c) and 0 <= lf.time_of(r) - at <= OPZ_WINDOW_S), None)
        covered &= c.get('ok') == 1 and hit is not None
        name = f'#{army(c)} {c["a"].get("k", "")}' if isinstance(c.get('a'), dict) else '?'
        rest = f'{hit.get("ch")!s:9}  {hit.get("left")!s:4}  {hit.get("hp")!s:3}  {hit.get("gain")!s:5}  {hit.get("ex")}' \
            if hit else 'none'
        print(f'  {lf.clock(at)}  {c.get("f")!s:10} {name:20} {"yes" if c.get("ok") == 1 else "NO":7}  {rest}')
    counts = {}
    for r in opz:
        counts[r.get('ch')] = counts.get(r.get('ch'), 0) + 1
    print('opz decisions: ' + (', '.join(f'{k} {v}' for k, v in sorted(counts.items(), key=str)) or 'none')
          + f' (go {counts.get("go", 0)}, stay {counts.get("stay", 0)})')
    print('COVERED: every cast was applied and decided on' if covered else
          'INCONCLUSIVE: a cast was refused by the engine or its army got no opz row (a mechanical-only army takes no vapors)')
    return covered


def check_opzone(parser):
    if not opzone_report(fresh_match(parser, 'opzone')):
        raise SystemExit(3)


def check_lardah(parser):
    import logfeedback
    orders = logfeedback.lardah_exposure(fresh_match(parser, 'lardah'))
    if not orders:
        print('INCONCLUSIVE: no confirmed Harkonnen worm escape during Engage at Lardah.')
        raise SystemExit(3)
    print(f'Lardah Engage escape orders and army IDs: {orders}')
    print('Coverage confirmed. Review capture completion, losses and competing orders in the archive.')


def cmd_index(args):
    import boot
    code = boot.load(GAME / 'hlboot.dat')
    WORK.mkdir(exist_ok=True)
    (WORK / 'funcs.tsv').write_text('\n'.join(f'{f.findex.value}\t{boot._name(code, f)}' for f in code.functions),
                                    encoding='utf-8')
    (WORK / 'strings.txt').write_text('\n'.join(s.replace('\n', '\\n') for s in code.strings.value), encoding='utf-8')
    print(f'Indexed {len(code.functions)} functions, {len(code.strings.value)} strings -> work/')


def cmd_find(args):
    rx = re.compile('|'.join(f'(?:{x})' for x in args.pattern), re.I)
    if args.strings:
        for i, s in enumerate((WORK / 'strings.txt').read_text(encoding='utf-8').splitlines()):
            if rx.search(s):
                print(i, s[:200])
    else:
        for fid, name in funcs_index():
            if rx.search(name):
                print(fid, name)


def cmd_dec(args):
    import boot
    names = {name: int(fid) for fid, name in funcs_index()}
    code = boot.load(GAME / 'hlboot.dat')
    for target in args.targets:
        fid = int(target) if target.isdigit() else names.get(target)
        if fid is None:
            print(f'// not found: {target} (use `find`; names look like logic.ai.AIUnits.pickUnits)')
            continue
        print(f'// f@{fid}')
        try:
            print(boot.disasm(code, fid) if args.asm else boot.decompile(code, fid))
        except Exception as e:  # decompiler is incomplete on some functions
            print(f'// decompile failed ({e}); falling back to disassembly')
            print(boot.disasm(code, fid))


CALL_OPS = ('Call0', 'Call1', 'Call2', 'Call3', 'Call4', 'CallN')
CLOSURE_OPS = ('StaticClosure', 'InstanceClosure')


def find_uses(code, rx, kinds=('call',), prefixes=()):
    """[(findex, caller name, kind, target)] for every op use whose target text matches `rx`, one pass over the ops, no
    decompiling. kind `call`: Call*, CallMethod/CallThis (named by the static type's vtable slot; a subclass override is
    not listed), CallClosure (only when the register holds one StaticClosure/InstanceClosure; a call that cannot be
    resolved is `?.method (virtual)`). `read`/`write`: Field/GetThis and SetField/SetThis, target `Type.field` with
    Type the object register's static type (inherited fields resolved through the superclass chain), and DynGet/DynSet,
    target `?.name`. `string`: the String op's text. `global`: GetGlobal/SetGlobal, target the global's type name.
    A closure created in a function is named `owner [closure fNNN]`."""
    import boot
    from crashlink.core import Obj, Virtual
    from crashlink.disasm import type_name
    names = {}
    owner = {}  # unnamed closure findex -> findex of the function that creates it
    fields = {}  # type index -> resolved field list

    def base(idx):
        if idx not in names:
            try:
                names[idx] = boot._name(code, code.fn(idx))
            except ValueError:
                names[idx] = '<none>'
        return names[idx]

    def label(idx):
        root = idx
        for _ in range(64):  # closures nest; the chain ends at a named function
            if base(root) != '<none>' or root not in owner:
                break
            root = owner[root]
        return base(idx) if root == idx else f'{base(root)} [closure f{idx}]'

    def method(f, reg, field):
        defn = code.types[f.regs[reg].value].definition
        if isinstance(defn, Obj):
            proto = code.proto_by_pindex(defn, field)
            if proto is not None:
                return label(proto.findex.value)
            return f'{defn.name.resolve(code)}.field{field} (virtual)'
        if isinstance(defn, Virtual) and field < len(defn.fields):
            return f'?.{defn.fields[field].name.resolve(code)} (virtual)'
        return f'?.field{field} (virtual)'

    def field_of(f, reg, field):
        tid = f.regs[reg].value
        defn = code.types[tid].definition
        if not isinstance(defn, (Obj, Virtual)):
            return f'?.field{field}'
        if tid not in fields:
            fields[tid] = defn.resolve_fields(code)
        tname = defn.name.resolve(code) if isinstance(defn, Obj) else '?'
        return f'{tname}.{fields[tid][field].name.resolve(code)}' if field < len(fields[tid]) else f'{tname}.field{field}'

    def closure_target(f, reg):
        writes = [op for op in f.ops if 'dst' in op.df and op.df['dst'].value == reg]
        if reg < f.resolve_nargs(code) or len(writes) != 1 or writes[0].op not in CLOSURE_OPS:
            return None
        return writes[0].df['fun'].value

    want = set(kinds)
    raw = []  # (caller findex, kind, target: findex | text); closures are named once every creator is known
    for f in code.functions:
        fid = f.findex.value
        for op in f.ops:
            o = op.op
            if o in CLOSURE_OPS:
                target = op.df['fun'].value
                if base(target) == '<none>' and target != fid:
                    owner.setdefault(target, fid)
            elif 'call' in want and o in CALL_OPS:
                raw.append((fid, 'call', op.df['fun'].value))
            elif 'call' in want and o == 'CallMethod' and op.df['args'].value:
                raw.append((fid, 'call', method(f, op.df['args'].value[0].value, op.df['field'].value)))
            elif 'call' in want and o == 'CallThis':
                raw.append((fid, 'call', method(f, 0, op.df['field'].value)))
            elif 'call' in want and o == 'CallClosure':
                target = closure_target(f, op.df['fun'].value)
                if target is not None:
                    raw.append((fid, 'call', target))
            elif o in ('Field', 'SetField', 'GetThis', 'SetThis') and want & {'read', 'write'}:
                kind = 'read' if o in ('Field', 'GetThis') else 'write'
                if kind in want:
                    reg = 0 if o.endswith('This') else op.df['obj'].value
                    raw.append((fid, kind, field_of(f, reg, op.df['field'].value)))
            elif o in ('DynGet', 'DynSet'):
                kind = 'read' if o == 'DynGet' else 'write'
                if kind in want:
                    raw.append((fid, kind, '?.' + op.df['field'].resolve(code)))
            elif 'string' in want and o == 'String':
                raw.append((fid, 'string', op.df['ptr'].resolve(code)))
            elif 'global' in want and o in ('GetGlobal', 'SetGlobal'):
                raw.append((fid, 'global', type_name(code, op.df['global'].resolve(code))))
    out = set()
    for fid, kind, target in raw:
        target = label(target) if isinstance(target, int) else target
        if rx.search(target):
            caller = label(fid)
            if not prefixes or caller.startswith(tuple(prefixes)):
                out.add((fid, caller, kind, target))
    return sorted(out)


def find_callers(code, rx, prefixes=()):
    """[(caller findex, caller name, callee name)]: the `call` rows of find_uses."""
    return [(fid, caller, callee) for fid, caller, _, callee in find_uses(code, rx, ('call',), prefixes)]


def cmd_callers(args):
    import boot
    rx = re.compile(args.pattern, re.I)
    name = 'hlbootdx.dat' if args.boot == 'dx' else 'hlboot.dat'
    path = BACKUP / name if (BACKUP / name).exists() else GAME / name
    for fid, caller, callee in find_callers(boot.load(path), rx, args.prefix):
        print(f'{fid}\t{caller}\t{callee}')


def cmd_uses(args):
    import boot
    kinds = args.kind.split(',')
    bad = set(kinds) - {'call', 'read', 'write', 'string', 'global'}
    if bad:
        sys.exit(f'unknown --kind {sorted(bad)}')
    rx = re.compile(args.pattern, re.I)
    name = 'hlbootdx.dat' if args.boot == 'dx' else 'hlboot.dat'
    path = BACKUP / name if (BACKUP / name).exists() else GAME / name
    for row in find_uses(boot.load(path), rx, kinds, args.prefix):
        print('\t'.join(map(str, row)))


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('verify', help='check game files match baseline.json')
    sub.add_parser('build', help='build dist/aimod.pak from patches/data.json (no install)')
    sub.add_parser('install', help='install the AI mod data pack')
    sub.add_parser('uninstall', help='remove everything we installed (pack, boot patch, prefs macros)')
    t = sub.add_parser('testbed', help='combat test harness: on | off | status')
    t.add_argument('action', choices=['on', 'off', 'status'])
    t.add_argument('name', nargs='?', help='scenario name, the same as --scenario (testbed on fast)')
    t.add_argument('--scenario', help='overlay testbed/scenarios/<name>.json on testbed/scenario.json (e.g. late)')
    sub.add_parser('index', help='write work/funcs.tsv + work/strings.txt from hlboot.dat')
    f = sub.add_parser('find', help='regex search function names (or --strings); several patterns = OR')
    f.add_argument('pattern', nargs='+')
    f.add_argument('--strings', action='store_true')
    d = sub.add_parser('dec', help='decompile functions by findex or full name')
    d.add_argument('targets', nargs='+')
    d.add_argument('--asm', action='store_true', help='raw disassembly instead of pseudo-Haxe')
    c = sub.add_parser('callers', help='who calls the functions matching a name regex, read from the bytecode ops (no decompiling)')
    c.add_argument('pattern', help='regex on the callee full name, e.g. "isAlly|areAtPeace"')
    c.add_argument('--in', dest='prefix', nargs='+', default=[], metavar='PREFIX', help='only callers whose name starts with one of these')
    c.add_argument('--boot', choices=['hl', 'dx'], default='hl', help='hlboot.dat (default) or hlbootdx.dat, from backup/')
    u = sub.add_parser('uses', help='where field reads/writes, string constants, globals or calls matching a regex occur, read from the bytecode ops (no decompiling)')
    u.add_argument('pattern', help='regex on the target: callee name, Type.field, string text or global type name, e.g. "garrison|siegeTarget"')
    u.add_argument('--kind', default='call,read,write,string,global', help='comma list of call,read,write,string,global (default all)')
    u.add_argument('--in', dest='prefix', nargs='+', default=[], metavar='PREFIX', help='only callers whose name starts with one of these')
    u.add_argument('--boot', choices=['hl', 'dx'], default='hl', help='hlboot.dat (default) or hlbootdx.dat, from backup/')
    lg = sub.add_parser('log', help='summarize AI decisions from game.log (testbed ai-log); archives to work/logs/')
    lg.add_argument('file', nargs='?', help='a work/logs/*.log file instead of game.log')
    lg.add_argument('--faction')
    lg.add_argument('--all', action='store_true', help='include non-military orders')
    view = lg.add_mutually_exclusive_group()
    view.add_argument('--raw', action='store_true', help='print raw AIMOD lines')
    view.add_argument('--details', action='store_true', help='full legacy report instead of concise feedback')
    view.add_argument('--json', action='store_true', help='machine-readable feedback, coverage and all findings')
    view.add_argument('--events-jsonl', action='store_true', help='normalized event records with source hash, session, line and validation errors')
    lg.add_argument('--event', action='append', metavar='KIND', help='only this event kind; repeat to combine kinds')
    lg.add_argument('--entity', type=int, help='events referencing this entity ID (including targets and awareness arrays)')
    lg.add_argument('--order', type=int, help='events carrying this exact order ID')
    lg.add_argument('--session', type=int, help='one detected match session; required for multi-session detailed views')
    lg.add_argument('--strict', action='store_true', help='exit 2 on malformed/incomplete data, integrity failures, or logged errors')
    view.add_argument('--score', action='store_true', help='per-faction scorecard: outcomes per task kind, economy')
    view.add_argument('--around', metavar='MM:SS', help='timeline of all decisions near a game time (e.g. a mark)')
    view.add_argument('--worm-episodes', action='store_true',
                      help='worm-test episodes (scenario wormtest); exit 3 unless each order kind is covered')
    lg.add_argument('--window', type=int, default=60, help='seconds either side for --around (default 60)')
    sub.add_parser('launch', help='start the game through Steam')
    sub.add_parser('check-lardah', help='install Lardah, run 10 minutes through Steam and check worm coverage')
    sub.add_parser('check-worm', help='install wormtest, run 10 minutes through Steam and report worm-test episodes')
    sub.add_parser('check-opzone', help='install opzone, run 10 minutes through Steam and report forced Toxic Vapors casts '
                                        'and the op-zone decisions; exit 3 unless each cast got an opz row')
    m = sub.add_parser('match', help='unattended testbed match: launch, O P Tab F10, run up to N minutes (ends at the first win row), close')
    m.add_argument('minutes', nargs='?', type=float, default=17)
    m.add_argument('--fg', action='store_true', help='old input path: force the game window to the foreground and use keybd_event')
    sub.add_parser('goal', help='write an AI goal to work/goals.json: set | clear | play (tools/goalfeed.py)')
    if sys.argv[1:2] == ['goal']:  # goalfeed parses its own arguments
        import goalfeed
        return goalfeed.main(sys.argv[2:])
    sub.add_parser('steer', help='LLM steering sidecar for one faction: --replay LOG (dry run) | --live (tools/steer)')
    if sys.argv[1:2] == ['steer']:  # the sidecar parses its own arguments
        from steer.__main__ import main as steer_main
        return steer_main(sys.argv[2:])
    a = p.parse_args()
    if a.cmd == 'testbed':
        if a.name and a.scenario and a.name != a.scenario:
            p.error(f'testbed: scenario given twice ({a.name} and --scenario {a.scenario})')
        a.scenario = a.scenario or a.name
    if a.cmd == 'check-lardah':
        return check_lardah(p)
    if a.cmd == 'check-worm':
        return check_worm(p)
    if a.cmd == 'check-opzone':
        return check_opzone(p)
    if a.cmd == 'match':
        return run_match(a.minutes, a.fg)
    {'verify': lambda _: verify(), 'build': lambda _: build(False) or print('No AI data changes'),
     'install': cmd_install, 'uninstall': cmd_uninstall, 'testbed': cmd_testbed, 'index': cmd_index,
     'find': cmd_find, 'dec': cmd_dec, 'callers': cmd_callers, 'uses': cmd_uses, 'log': cmd_log, 'launch': cmd_launch}[a.cmd](a)


if __name__ == '__main__':
    try:
        main()
    except UserError as e:
        raise SystemExit(f'ERROR: {e}')
    except OSError as e:  # a missing or locked file: environment, not a bug; its type and path stay in the line
        raise SystemExit(f'ERROR: {type(e).__name__}: {e}')
    # anything else (ValueError, KeyError, ...) is a bug: let the traceback show where
