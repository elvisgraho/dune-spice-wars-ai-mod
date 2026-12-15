"""Write AI goals to work/goals.json for the read-only goal hook (rules/goals.py; docs/TESTBED.md "Goal transport").

Usage (from ai-mod; or .venv\\Scripts\\python.exe tools\\goalfeed.py ...):
  mod.cmd goal set FACTION TARGET_ID [--priority normal|high] [--expires GAME_S] [--match TOKEN]
    --expires is the game time (State.time) the goal lapses at, not a duration: 300 mid-match is already past
  mod.cmd goal clear FACTION [--match TOKEN]
  mod.cmd goal play SCRIPT.json   a list of {"at_real_s": s, "update": {...}}, each written s real seconds after start

The file is {"updates": [...]}: the latest update of each faction written so far, so a poll that misses a write still
sees each faction's newest revision. Revisions count up per faction in work/goals.state.json and survive matches (any
positive revision is new to a new match: pass --match with the match's `gsess` token to pin an update to it). A play
update keeps a `revision` it carries (to replay a duplicate or a stale one) and is otherwise written as given, so a
script can send what the hook must reject. Every write is atomic: a temp file in work/, then os.replace, with an mtime
a whole second past the previous file's (the game compares whole-second mtimes)."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

from goalspec import PRIORITIES, VERSION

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


def publish(update, work=WORK):
    """Write `update` (a contract update without `v` / `revision`: both are filled in) as its faction's entry of
    goals.json. Returns the update as written."""
    goals, state_path = work / 'goals.json', work / 'goals.state.json'
    faction = update.get('faction')
    if not isinstance(faction, str) or not faction:
        raise ValueError(f'an update needs a faction name, got {faction!r}')
    try:
        current = _load(goals, {}).get('updates', [])
    except ValueError:
        current = []  # replaced below; the revision counter lives in the state file
    state = _load(state_path, {'revisions': {}})
    revisions = state['revisions']
    mine = [u for u in current if isinstance(u, dict) and u.get('faction') == faction]
    old = max([revisions.get(faction, 0)] + [u['revision'] for u in mine if isinstance(u.get('revision'), int)])
    update = {'v': VERSION, **update}
    update.setdefault('revision', old + 1)
    if isinstance(update['revision'], int):
        revisions[faction] = max(old, update['revision'])
    write_atomic(state_path, json.dumps(state, indent=1, sort_keys=True))
    updates = [u for u in current if not any(u is m for m in mine)] + [update]
    write_atomic(goals, json.dumps({'updates': updates}, sort_keys=True),
                 after=goals.stat().st_mtime if goals.exists() else 0)
    return update


def set_update(faction, target_id, priority='normal', expires=EXPIRES, match=None):
    if priority not in PRIORITIES:
        raise ValueError(f'priority must be one of {PRIORITIES}, got {priority!r}')
    if target_id <= 0 or expires <= 0:
        raise ValueError('target id and expiry must be positive')
    update = {'faction': faction, 'op': 'set', 'expiresGameS': expires,
              'goal': {'kind': 'capture', 'targetId': target_id, 'priority': priority}}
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
    s.add_argument('--priority', choices=PRIORITIES, default='normal')
    s.add_argument('--expires', type=int, default=EXPIRES,
                   help=f'absolute game time in s, not a duration (default {EXPIRES}: never within a match)')
    s.add_argument('--match', help='the gsess token of the running match')
    c = sub.add_parser('clear', help="drop FACTION's goal")
    c.add_argument('faction')
    c.add_argument('--match')
    pl = sub.add_parser('play', help='write a script of updates at real-time offsets')
    pl.add_argument('script', type=Path)
    a = p.parse_args(argv)
    if a.cmd == 'play':
        return play(json.loads(a.script.read_text(encoding='utf-8')), work)
    update = (set_update(a.faction, a.target_id, a.priority, a.expires, a.match) if a.cmd == 'set'
              else clear_update(a.faction, a.match))
    print(json.dumps(publish(update, work), sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError) as e:
        sys.exit(f'ERROR: {e}')
