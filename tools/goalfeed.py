"""Write AI goals to work/goals.json for the read-only goal hook (rules/goals.py; docs/TESTBED.md "Goal transport").

Usage (from ai-mod; or .venv\\Scripts\\python.exe tools\\goalfeed.py ...):
  mod.cmd goal set FACTION TARGET_ID [--kind capture] [--priority normal|high] [--expires GAME_S] [--match TOKEN]
    --expires is the game time (State.time) the goal lapses at, not a duration: 300 mid-match is already past
  mod.cmd goal clear FACTION [--match TOKEN]
  mod.cmd goal rules FACTION [--ban VICTIM[:UNTIL_GAME_S]]... [--base REV] [--observed GAME_S] [--match TOKEN]
    replaces FACTION's whole adviser list (op rules): each --ban is a forbidDeclaration on VICTIM, no --ban = no adviser
    bans. --base is the last rules revision you saw accepted (default 0), --observed the game time you read
  mod.cmd goal play SCRIPT.json   a list of {"at_real_s": s, "update": {...}}, each written s real seconds after start

The file is {"updates": [...]}: the latest update of each faction and slot written so far (goalspec.SLOT_OF_OP: set and
clear share the `goal` slot, op rules has the `rules` slot, so publishing one never drops the other), so a poll that
misses a write still sees each slot's newest revision. The revision counter is one per faction, shared by the slots. It is rendered from work/goals.state.json (revisions and each faction's latest
update, replaced atomically) and never read back, so a damaged goals.json cannot stop or change a write. Revisions count up per faction in work/goals.state.json and survive matches (any
positive revision is new to a new match: pass --match with the match's `gsess` token to pin an update to it). A play
update keeps a `revision` it carries (to replay a duplicate or a stale one) and is otherwise written as given, so a
script can send what the hook must reject. Every write is atomic: a temp file in work/, then os.replace, with an mtime
a whole second past the previous file's (the game compares whole-second mtimes)."""
import argparse
import contextlib
import json
import msvcrt
import os
import sys
import time
from pathlib import Path

from goalspec import KINDS, MAX_RULES, PRIORITIES, RULE_KINDS, SLOT_OF_OP, VERSION

WORK = Path(__file__).resolve().parents[1] / 'work'
EXPIRES = 86400  # game s: a set without --expires outlasts any match
REPLACE_TRIES = 40  # os.replace attempts 50 ms apart: Windows refuses while the game has the file open


def write_atomic(path, text, after=None):
    """Replace `path` by `text` in one step (readers see the old or the new file, never a part). after: the new mtime
    is a whole second later than this one (s)."""
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    try:
        tmp.write_text(text, encoding='utf-8')
        if after is not None:
            stamp = max(int(time.time()), int(after) + 1)
            os.utime(tmp, (stamp, stamp))
        for attempt in range(REPLACE_TRIES):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if attempt == REPLACE_TRIES - 1:
                    raise
                time.sleep(0.05)
    finally:
        tmp.unlink(missing_ok=True)


def _load(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding='utf-8'))


@contextlib.contextmanager
def publish_lock(work=WORK, wait_s=10.0):
    """An OS byte lock on work/goals.lock (msvcrt, as tools/heavy.py; released if the process dies). It serializes the
    read-modify-write of goals.json and goals.state.json across processes, one sidecar per faction included."""
    work.mkdir(parents=True, exist_ok=True)
    fd = os.open(work / 'goals.lock', os.O_RDWR | os.O_CREAT | os.O_BINARY)
    try:
        deadline = time.monotonic() + wait_s
        while True:
            os.lseek(fd, 0, os.SEEK_SET)
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise TimeoutError(f'goals.lock held for more than {wait_s}s')
                time.sleep(0.05)
        try:
            yield
        finally:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    finally:
        os.close(fd)


def publish(update, work=WORK):
    """Write `update` (a contract update without `v` / `revision`: both are filled in) as its faction's entry of
    goals.json, under work/goals.lock; other factions' entries are kept. Returns the update as written."""
    faction = update.get('faction')
    if not isinstance(faction, str) or not faction:
        raise ValueError(f'an update needs a faction name, got {faction!r}')
    with publish_lock(work):
        return _publish_locked(update, faction, work)


def _publish_locked(update, faction, work):
    goals, state_path = work / 'goals.json', work / 'goals.state.json'
    state = _load(state_path, {'revisions': {}})  # the only thing read: goals.json is output, rendered from it
    revisions = state['revisions']
    latest = {(k if '/' in k else f'{k}/goal'): v for k, v in state.get('updates', {}).items()}  # keys: faction/slot
    state['updates'] = latest
    old = revisions.get(faction, 0)
    update = {'v': VERSION, **update}
    update.setdefault('revision', old + 1)
    if isinstance(update['revision'], int):
        revisions[faction] = max(old, update['revision'])
    slot = f'{faction}/{SLOT_OF_OP.get(update.get("op"), "goal")}'
    latest.pop(slot, None)  # newest last
    latest[slot] = update
    # One NaN or Infinity would make every faction's update unreadable on every later publish.
    # Render both documents before advancing the persistent revision counter.
    payload = json.dumps({'updates': list(latest.values())}, sort_keys=True, allow_nan=False)
    write_atomic(state_path, json.dumps(state, indent=1, allow_nan=False))
    write_atomic(goals, payload, after=goals.stat().st_mtime if goals.exists() else 0)
    return update


def set_update(faction, target_id, priority='normal', expires=EXPIRES, match=None, kind='capture'):
    """A goal of a kind in goalspec.KINDS (the kinds the hook has an executor for) on village id `target_id`."""
    if priority not in PRIORITIES:
        raise ValueError(f'priority must be one of {PRIORITIES}, got {priority!r}')
    if kind not in KINDS:
        raise ValueError(f'kind must be one of {KINDS}, got {kind!r}')
    if expires <= 0 or target_id is None or target_id <= 0:
        raise ValueError(f'expiry must be positive; {kind} needs a positive target id')
    goal = {'kind': kind, 'priority': priority, 'targetId': target_id}
    update = {'faction': faction, 'op': 'set', 'expiresGameS': expires, 'goal': goal}
    return {**update, 'match': match} if match else update


def rules_update(faction, rules, base_revision, observed, match=None, expires=EXPIRES):
    """An op `rules` update: `rules` is the faction's COMPLETE adviser list, [{"kind": "forbidDeclaration", "faction":
    victim, "untilGameS": number > 0 | None}, ...] (None / absent untilGameS = the whole match); base_revision the last
    rules revision seen accepted (int >= 0, 0 = none yet); observed the game time (s) the list was decided at."""
    if not isinstance(rules, (list, tuple)) or len(rules) > MAX_RULES:
        raise ValueError(f'rules must be a list of at most {MAX_RULES} rules, got {rules!r}')
    if isinstance(base_revision, bool) or not isinstance(base_revision, int) or base_revision < 0:
        raise ValueError(f'base_revision must be an integer >= 0, got {base_revision!r}')
    out = []
    for r in rules:
        until = r.get('untilGameS') if isinstance(r, dict) else None
        if (not isinstance(r, dict) or r.get('kind') not in RULE_KINDS or not isinstance(r.get('faction'), str)
                or set(r) - {'kind', 'faction', 'untilGameS'}
                or (until is not None and (isinstance(until, bool) or not isinstance(until, (int, float)) or until <= 0))):
            raise ValueError(f'a rule must be {{"kind": one of {RULE_KINDS}, "faction": victim, "untilGameS": number > 0 or null}}, got {r!r}')
        out.append({'kind': r['kind'], 'faction': r['faction'], 'untilGameS': until})
    update = {'faction': faction, 'op': 'rules', 'rules': out, 'baseRevision': base_revision, 'expiresGameS': expires}
    if observed is not None:
        update['observedGameS'] = observed
    return {**update, 'match': match} if match else update


def clear_update(faction, match=None):
    update = {'faction': faction, 'op': 'clear'}
    return {**update, 'match': match} if match else update


def play(script, work=WORK, clock=time.monotonic, sleep=time.sleep, out=print):
    """Publish each {at_real_s, update} of `script` at its offset from now, in time order."""
    steps = []
    for i, step in enumerate(script):
        at, update = (step.get('at_real_s'), step.get('update')) if isinstance(step, dict) else (None, None)
        if not isinstance(at, (int, float)) or isinstance(at, bool) or at < 0 or not isinstance(update, dict):
            raise ValueError(f'step {i} must be {{"at_real_s": s >= 0, "update": {{...}}}}, got {step!r}')
        steps.append((at, i, update))
    start = clock()
    for at, _, update in sorted(steps, key=lambda s: s[:2]):
        wait = start + at - clock()
        if wait > 0:
            sleep(wait)
        out(json.dumps(publish(dict(update), work), sort_keys=True))


def main(argv=None, work=WORK):
    p = argparse.ArgumentParser(prog='mod.cmd goal', description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('set', help='capture TARGET_ID (an entity id from the log) for FACTION')
    s.add_argument('faction')
    s.add_argument('target_id', type=int)
    s.add_argument('--kind', choices=KINDS, default='capture')
    s.add_argument('--priority', choices=PRIORITIES, default='normal')
    s.add_argument('--expires', type=int, default=EXPIRES,
                   help=f'absolute game time in s, not a duration (default {EXPIRES}: never within a match)')
    s.add_argument('--match', help='the gsess token of the running match')
    c = sub.add_parser('clear', help="drop FACTION's goal")
    c.add_argument('faction')
    c.add_argument('--match')
    r = sub.add_parser('rules', help="replace FACTION's whole adviser ban list")
    r.add_argument('faction')
    r.add_argument('--ban', action='append', default=[], metavar='VICTIM[:UNTIL]',
                   help='a forbidDeclaration on VICTIM, until game second UNTIL (absolute; default the whole match)')
    r.add_argument('--base', type=int, default=0, help='the last rules revision seen accepted (default 0: none)')
    r.add_argument('--observed', type=float, help='the game time (s) the list was decided at')
    r.add_argument('--match')
    pl = sub.add_parser('play', help='write a script of updates at real-time offsets')
    pl.add_argument('script', type=Path)
    a = p.parse_args(argv)
    if a.cmd == 'play':
        return play(json.loads(a.script.read_text(encoding='utf-8')), work)
    if a.cmd == 'rules':
        bans = [(v, float(u) if u else None) for v, _, u in (x.partition(':') for x in a.ban)]
        rules = [{'kind': 'forbidDeclaration', 'faction': v, 'untilGameS': u} for v, u in bans]
        print(json.dumps(publish(rules_update(a.faction, rules, a.base, a.observed, a.match), work), sort_keys=True))
        return
    update = (set_update(a.faction, a.target_id, a.priority, a.expires, a.match, a.kind) if a.cmd == 'set'
              else clear_update(a.faction, a.match))
    print(json.dumps(publish(update, work), sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError) as e:
        sys.exit(f'ERROR: {e}')
