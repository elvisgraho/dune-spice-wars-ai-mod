"""Write AI goals to work/goals.json for the read-only goal hook (rules/goals.py; docs/TESTBED.md "Goal transport").

Usage (from ai-mod; or .venv\\Scripts\\python.exe tools\\goalfeed.py ...):
  mod.cmd goal set FACTION TARGET_ID [--kind capture] [--priority normal|high] [--expires GAME_S] [--match TOKEN]
    --expires is the game time (State.time) the goal lapses at, not a duration: 300 mid-match is already past
  mod.cmd goal clear FACTION [--match TOKEN]
  mod.cmd goal rules FACTION [--ban VICTIM[:UNTIL_GAME_S]]... [--base REV] [--observed GAME_S] [--match TOKEN]
    replaces FACTION's whole adviser list (op rules): each --ban is a forbidDeclaration on VICTIM, no --ban = no adviser
    bans. --base is the last rules revision you saw accepted (default 0), --observed the game time you read
  mod.cmd goal request FACTION --match TOKEN --observed G --expires G [--kind probe] [--base REV] [--rid N] [--action JSON]
    a one-shot v3 request (docs/TESTBED.md "Requests (v3)"): one per faction is in flight, later ones queue here
  mod.cmd goal play SCRIPT.json   a list of {"at_real_s": s, "update": {...}}, each written s real seconds after start

The file is {"updates": [...]}: the latest update of each faction and slot written so far (goalspec.SLOT_OF_OP: set and
clear share the `goal` slot, op rules has the `rules` slot, op request the `request` slot, so publishing one never drops
another), so a poll that misses a write still sees each slot's newest revision. A v3 request is one-shot: one per
faction is in flight (its update stays in the file until ack_request / finish_request say the game is done with it),
later ones queue in goals.state.json and are cut on game time. Nothing is written when the file would exceed
goalspec.MAX_FILE_BYTES; a failed replacement of goals.json puts the previous goals.state.json back. The revision counter is one per faction, shared by the slots. It is rendered from work/goals.state.json (revisions and each faction's latest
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

from goalspec import (ACTION, check_action, KINDS, MAX_FILE_BYTES, MAX_QUEUE, MAX_RULES, PRIORITIES, REQUEST_KINDS, REQUEST_MAX_S,
                      RULE_KINDS, SLOT_OF_OP, VERSION, VERSION_OF_OP)

WORK = Path(__file__).resolve().parents[1] / 'work'
EXPIRES = 86400  # game s: a set without --expires outlasts any match
STALE_S = 120  # game s: rules/thresholds.py GOAL_STALE_MAX, the oldest observation the game acts on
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
    goals.json, under work/goals.lock; other factions' entries are kept. Returns the update as written. An op `request`
    behind an unacknowledged one is queued instead and returns {'queued': n, ...} (see `publish_request`)."""
    faction = update.get('faction')
    if not isinstance(faction, str) or not faction:
        raise ValueError(f'an update needs a faction name, got {faction!r}')
    with publish_lock(work):
        return _publish_locked(update, faction, work)


def _load_state(work):
    state = _load(work / 'goals.state.json', {'revisions': {}})  # the only thing read: goals.json is output, rendered from it
    state.setdefault('revisions', {})
    state['updates'] = {(k if '/' in k else f'{k}/goal'): v for k, v in state.get('updates', {}).items()}  # keys: faction/slot
    state.setdefault('reqs', {})
    return state


def _req(state, faction):
    """The publisher's one-shot record of `faction`: last_rid, match, flight {rid, revision, acc} or None, queue [update]."""
    return state['reqs'].setdefault(faction, {'last_rid': 0, 'match': None, 'flight': None, 'queue': []})


def _commit(state, work):
    """Render goals.json from `state`, then replace both files. Nothing is written when the render fails or the payload
    is over MAX_FILE_BYTES (the hook skips a bigger file: an update that never lands must not advance the counter). A
    failed replacement of goals.json puts the previous state file back, so the prior accepted state stays intact."""
    goals, state_path = work / 'goals.json', work / 'goals.state.json'
    # One NaN or Infinity would make every faction's update unreadable on every later publish.
    # Render both documents before advancing the persistent revision counter.
    payload = json.dumps({'updates': list(state['updates'].values())}, sort_keys=True, allow_nan=False)
    text = json.dumps(state, indent=1, allow_nan=False)
    if len(payload.encode('utf-8')) > MAX_FILE_BYTES:
        raise ValueError(f'goals.json would be {len(payload.encode("utf-8"))} bytes, over the {MAX_FILE_BYTES} the game reads')
    before = state_path.read_text(encoding='utf-8') if state_path.exists() else None
    write_atomic(state_path, text)
    try:
        write_atomic(goals, payload, after=goals.stat().st_mtime if goals.exists() else 0)
    except BaseException:
        try:
            if before is None:
                state_path.unlink(missing_ok=True)
            else:
                write_atomic(state_path, before)
        except OSError:
            pass  # the original failure is the one to report
        raise


def _stamp_update(state, faction, update):
    """`update` with v and the next revision of `faction` (the counter is shared by every slot). Advances state."""
    revisions = state['revisions']
    old = revisions.get(faction, 0)
    update = {'v': VERSION_OF_OP.get(update.get('op'), VERSION), **update}
    update.setdefault('revision', old + 1)
    if isinstance(update['revision'], int):
        revisions[faction] = max(old, update['revision'])
    return update


def _publish_locked(update, faction, work):
    state = _load_state(work)
    if update.get('op') == 'request':
        return _publish_request(state, faction, update, work)
    update = _stamp_update(state, faction, update)
    slot = f'{faction}/{SLOT_OF_OP.get(update.get("op"), "goal")}'
    latest = state['updates']
    latest.pop(slot, None)  # newest last
    latest[slot] = update
    _commit(state, work)
    return update


# ---- v3: one-shot requests. Desired state (goal, rules) is the latest update per slot; a request is kept apart: one is in
# flight per faction (its update stays in the file until the game reports it over, whatever else is written), later ones
# wait in the publisher's queue, which survives the process (goals.state.json) and is cut on game time.
def _publish_request(state, faction, update, work):
    r = _req(state, faction)
    match = update.get('match')
    if r['match'] != match and (r['flight'] or r['queue']):
        _drop_requests(state, faction)  # another session: nothing of the old one may run
    r['match'] = match
    rid = update.get('requestId')
    if rid is None:
        rid = r['last_rid'] + 1
    if isinstance(rid, bool) or not isinstance(rid, int) or rid <= 0:
        raise ValueError(f'requestId must be a positive integer, got {rid!r}')
    if rid <= r['last_rid']:
        raise ValueError(f'requestId {rid} is not above the last one used for {faction} ({r["last_rid"]})')
    update = {**update, 'requestId': rid}
    if r['flight'] is not None:
        if len(r['queue']) >= MAX_QUEUE:
            raise ValueError(f'{faction} has a request in flight and {MAX_QUEUE} queued: request {rid} refused')
        r['queue'].append(update)
        r['last_rid'] = rid
        _commit(state, work)
        return {'queued': len(r['queue']), 'faction': faction, 'requestId': rid}
    r['last_rid'] = rid
    return _send_request(state, faction, update, work)


def _send_request(state, faction, update, work):
    update = _stamp_update(state, faction, update)
    r = _req(state, faction)
    r['flight'] = {'rid': update['requestId'], 'revision': update['revision'], 'admitted': False,
                   'exp': update.get('expiresGameS')}
    state['updates'][f'{faction}/request'] = update
    _commit(state, work)
    return update


def _drop_requests(state, faction):
    r = _req(state, faction)
    r['flight'], r['queue'] = None, []
    state['updates'].pop(f'{faction}/request', None)


def _promote(state, faction, now, work):
    """After a request ended: send the first queued one that still has time (expiry above `now`, observation within
    GOAL_STALE_MAX of `now`). A queued request that lost either is dropped (late replies lose to local play). now None
    = unknown game time: nothing is sent (the caller's next call with a time does it). Returns (sent update | None, dropped)."""
    r, dropped = _req(state, faction), []
    while r['queue'] and now is not None:
        nxt = r['queue'].pop(0)
        obs, exp = nxt.get('observedGameS'), nxt.get('expiresGameS')
        if exp <= now or obs is None or now - obs > STALE_S:
            dropped.append(nxt['requestId'])
            continue
        nxt = {**nxt, 'baseRevision': r.get('acc', 0)}
        return _send_request(state, faction, nxt, work), dropped
    return None, dropped


def ack_request(faction, revision, status, work=WORK, now=None):
    """The game's `gack` for request revision `revision` (status accepted | rejected; a duplicate changes nothing). A rejection ends the
    request (the game holds nothing): the next queued one is sent. An acceptance keeps it in flight until `finish_request`.
    Returns (update sent | None, rids dropped from the queue)."""
    with publish_lock(work):
        state = _load_state(work)
        r = _req(state, faction)
        fl = r['flight']
        if fl is None or fl['revision'] != revision:
            return None, []  # a late or repeated ack of a request already over
        if status == 'accepted':
            fl['admitted'] = True
            r['acc'] = revision
            _commit(state, work)
            return None, []
        if status != 'rejected':
            return None, []  # `duplicate` is the game reading the same file again: nothing changed
        return _end_request(state, faction, work, now)


def finish_request(faction, rid, work=WORK, now=None):
    """The game reported request `rid` over (a terminal `greq` stage, or the sidecar gave up on it): free the faction's
    slot, remove the update from the file and send the next queued one. A repeat or an unknown rid changes nothing."""
    with publish_lock(work):
        state = _load_state(work)
        fl = _req(state, faction)['flight']
        if fl is None or fl['rid'] != rid:
            return None, []
        return _end_request(state, faction, work, now)


def _end_request(state, faction, work, now):
    r = _req(state, faction)
    r['flight'] = None
    state['updates'].pop(f'{faction}/request', None)
    sent, dropped = _promote(state, faction, now, work)
    if sent is None:
        _commit(state, work)
    return sent, dropped


def new_session(faction, match, work=WORK):
    """`faction` is in match `match` (a gsess token). The first sight of a token that is not the recorded one is a new
    session: the faction's prior requests, in flight and queued, are void (their game state is gone). The same token again
    (a sidecar restart) changes nothing, so a request still in flight is kept and adopted."""
    with publish_lock(work):
        state = _load_state(work)
        r = _req(state, faction)
        if r['match'] == match:
            return
        held = bool(r['flight'] or r['queue'] or f'{faction}/request' in state['updates'])
        _drop_requests(state, faction)
        r['match'] = match
        if held:
            _commit(state, work)
        else:  # nothing in the file changes: only the record of the session
            write_atomic(work / 'goals.state.json', json.dumps(state, indent=1, allow_nan=False))


def request_state(faction, work=WORK):
    """Read-only view for tools and tests: {last_rid, match, flight, queue} (no lock: it is a plain read)."""
    return _req(_load_state(work), faction)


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


def request_update(faction, action, base_revision, observed, expires, match, request_id=None):
    """An op `request` update (v 3): one exact action the faction's owner executes once or explains. `action` is
    {"kind": one of REQUEST_KINDS, ...} with keys from goalspec.ACTION; base_revision the last accepted revision of the
    faction's request slot (int >= 0, 0 = none yet); observed the game time the action was decided at; expires the game
    time it lapses at (above observed, at most REQUEST_MAX_S past it); match the session token (a request without one is
    never admitted). request_id None: the publisher numbers it. Raises ValueError rather than write what the hook
    would refuse as malformed."""
    if not isinstance(action, dict) or action.get('kind') not in REQUEST_KINDS or set(action) - set(ACTION):
        raise ValueError(f'action must be {{"kind": one of {REQUEST_KINDS}, ...}} with keys from {ACTION}, got {action!r}')
    check_action(action)
    if isinstance(base_revision, bool) or not isinstance(base_revision, int) or base_revision < 0:
        raise ValueError(f'base_revision must be an integer >= 0, got {base_revision!r}')
    for name, v in (('observed', observed), ('expires', expires)):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0 or v != v or v in (float('inf'),):
            raise ValueError(f'{name} must be a game time > 0, got {v!r}')
    if not expires > observed or expires - observed > REQUEST_MAX_S:
        raise ValueError(f'expires must lie in ({observed}, {observed + REQUEST_MAX_S}], got {expires!r}')
    if not isinstance(match, str) or not match:
        raise ValueError('a request needs the session token (match)')
    update = {'faction': faction, 'op': 'request', 'match': match, 'baseRevision': base_revision,
              'observedGameS': observed, 'expiresGameS': expires, 'action': action}
    if request_id is not None:
        update['requestId'] = request_id
    return update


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
    q = sub.add_parser('request', help='a one-shot v3 request (the live check uses --kind probe: it settles at once)')
    q.add_argument('faction')
    q.add_argument('--kind', choices=REQUEST_KINDS, default='probe')
    q.add_argument('--action', help='the rest of the action as a JSON object (keys from goalspec.ACTION)')
    q.add_argument('--match', required=True, help='the gsess token of the running match')
    q.add_argument('--observed', type=float, required=True, help='the game time (s) you read')
    q.add_argument('--expires', type=float, required=True, help='absolute game time (s) the request lapses at')
    q.add_argument('--base', type=int, default=0, help='the last request revision seen accepted (default 0: none)')
    q.add_argument('--rid', type=int, help='the request id (default: the next one)')
    pl = sub.add_parser('play', help='write a script of updates at real-time offsets')
    pl.add_argument('script', type=Path)
    a = p.parse_args(argv)
    if a.cmd == 'play':
        return play(json.loads(a.script.read_text(encoding='utf-8')), work)
    if a.cmd == 'request':
        action = {**json.loads(a.action or '{}'), 'kind': a.kind}
        update = request_update(a.faction, action, a.base, a.observed, a.expires, a.match, a.rid)
        print(json.dumps(publish(update, work), sort_keys=True))
        return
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
