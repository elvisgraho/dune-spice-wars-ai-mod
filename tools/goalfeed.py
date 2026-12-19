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

from goalspec import (ACTION, COMMAND_KINDS, KINDS, MAX_FILE_BYTES, MAX_QUEUE, MAX_RULES, PRIORITIES, REQUEST_KINDS,
                      REQUEST_MAX_S, RULE_KINDS, SLOT_OF_OP, VERSION, VERSION_OF_OP, canonical, check_action,
                      check_command_action)

WORK = Path(__file__).resolve().parents[1] / 'work'
EXPIRES = 86400  # game s: a set without --expires outlasts any match
STALE_S = 120  # game s: rules/thresholds.py GOAL_STALE_MAX, the oldest observation the game acts on
REPLACE_TRIES = 40  # os.replace attempts 50 ms apart: Windows refuses while the game has the file open
_INTERNAL_META = ('_policy_rev', '_conv_rev')


class StaleSessionError(ValueError):
    """Raised under publish_lock when a writer attempts to publish for a non-active match session."""


class CapacityError(ValueError):
    """Raised when rendering goals.json across all factions would exceed goalspec.MAX_FILE_BYTES."""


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
    state.setdefault('cmds', {})
    state.setdefault('sessions', {})
    state.setdefault('slot_acc', {})
    return state


def _req(state, faction):
    """The publisher's one-shot v3 record of `faction`: last_rid, match, acc, flight or None, queue [update]."""
    r = state['reqs'].setdefault(faction, {'last_rid': 0, 'match': None, 'acc': 0, 'flight': None, 'queue': []})
    r.setdefault('acc', 0)
    return r


def _cmd(state, faction):
    """The publisher's v4 command record of `faction`: last_did, match, acc, flight or None, queue [update], history."""
    c = state['cmds'].setdefault(faction, {'last_did': 0, 'match': None, 'acc': 0, 'flight': None, 'queue': [],
                                           'history': {}})
    c.setdefault('acc', 0)
    c.setdefault('history', {})
    return c


def _slot_acc(state, faction):
    return state['slot_acc'].setdefault(faction, {'goal': 0, 'rules': 0, 'request': 0, 'command': 0})


def _active_session(state, faction):
    tok = state['sessions'].get(faction)
    if tok is None:
        tok = state['reqs'].get(faction, {}).get('match')
    if tok is None:
        tok = state['cmds'].get(faction, {}).get('match')
    return tok


def _strip_meta(update):
    return {k: v for k, v in update.items() if k not in _INTERNAL_META}


def _render_payload(updates_map):
    payload = json.dumps({'updates': list(updates_map.values())}, sort_keys=True, allow_nan=False)
    nbytes = len(payload.encode('utf-8'))
    if nbytes > MAX_FILE_BYTES:
        raise CapacityError(f'goals.json would be {nbytes} bytes, over the {MAX_FILE_BYTES} byte limit')
    return payload


def _check_budget_with(state, slot, preview_update):
    trial = dict(state['updates'])
    trial[slot] = _strip_meta(preview_update)
    _render_payload(trial)


def _commit(state, work):
    """Render goals.json from `state`, then replace both files. Nothing is written when the render fails or the payload
    is over MAX_FILE_BYTES (the hook skips a bigger file: an update that never lands must not advance the counter). A
    failed replacement of goals.json puts the previous state file back, so the prior accepted state stays intact."""
    goals, state_path = work / 'goals.json', work / 'goals.state.json'
    # One NaN or Infinity would make every faction's update unreadable on every later publish.
    # Render both documents before advancing the persistent revision counter.
    payload = _render_payload(state['updates'])
    text = json.dumps(state, indent=1, allow_nan=False)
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
    clean = _strip_meta(update)
    clean = {'v': VERSION_OF_OP.get(clean.get('op'), VERSION), **clean}
    clean.setdefault('revision', old + 1)
    if isinstance(clean['revision'], int) and not isinstance(clean['revision'], bool):
        revisions[faction] = max(old, clean['revision'])
    return clean


def _verify_publish_session(state, faction, update):
    """Reject stale-session writers under publish_lock before mutating queues, counters or files.
    Explicit adopt_session() is the only way to switch from one active match token to another."""
    op = update.get('op')
    match = update.get('match')
    active = _active_session(state, faction)
    if op in ('request', 'command'):
        if not isinstance(match, str) or not match:
            raise ValueError(f'op {op!r} requires a non-empty session token (match)')
    if match is not None:
        if not isinstance(match, str) or not match:
            raise ValueError(f'match must be a non-empty string, got {match!r}')
        if active is not None and match != active:
            raise StaleSessionError(f'stale session {match!r} for {faction}; active session is {active!r}')
        if active is None:
            state['sessions'][faction] = match
            _req(state, faction)['match'] = match
            _cmd(state, faction)['match'] = match


def _publish_locked(update, faction, work):
    state = _load_state(work)
    _verify_publish_session(state, faction, update)
    op = update.get('op')
    if op == 'request':
        return _publish_request(state, faction, update, work)
    if op == 'command':
        return _publish_command(state, faction, update, work)
    stamped = _stamp_update(state, faction, update)
    slot = f'{faction}/{SLOT_OF_OP.get(op, "goal")}'
    latest = state['updates']
    latest.pop(slot, None)  # newest last
    latest[slot] = stamped
    _commit(state, work)
    return stamped


# ---- v3: one-shot requests. Desired state (goal, rules) is the latest update per slot; a request is kept apart: one is in
# flight per faction (its update stays in the file until the game reports it over, whatever else is written), later ones
# wait in the publisher's queue, which survives the process (goals.state.json) and is cut on game time.
def _publish_request(state, faction, update, work):
    r = _req(state, faction)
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
        preview = {'v': VERSION_OF_OP['request'], **_strip_meta(update),
                   'revision': state['revisions'].get(faction, 0) + 1}
        _check_budget_with(state, f'{faction}/request', preview)
        r['queue'].append(update)
        r['last_rid'] = rid
        _commit(state, work)
        return {'queued': len(r['queue']), 'faction': faction, 'requestId': rid}
    r['last_rid'] = rid
    return _send_request(state, faction, update, work)


def _send_request(state, faction, update, work):
    stamped = _stamp_update(state, faction, update)
    r = _req(state, faction)
    r['flight'] = {'rid': stamped['requestId'], 'revision': stamped['revision'], 'admitted': False,
                   'exp': stamped.get('expiresGameS'), 'match': stamped.get('match')}
    state['updates'][f'{faction}/request'] = stamped
    _commit(state, work)
    return stamped


def _drop_requests(state, faction):
    r = _req(state, faction)
    r['flight'], r['queue'] = None, []
    state['updates'].pop(f'{faction}/request', None)


def _drop_commands(state, faction):
    c = _cmd(state, faction)
    c['flight'], c['queue'], c['history'] = None, [], {}
    state['updates'].pop(f'{faction}/command', None)


def _promote(state, faction, now, work, *, policy_rev=None, conv_rev=None, can_promote=None):
    """After a request ended: send the first queued one that still fits time, session, policy, conversation, validator,
    and transport budget. Any queued request that fails is dropped (never silently rebased over changed policy/thread).
    now None = unknown game time: nothing is sent. Returns (sent update | None, dropped rids)."""
    r, dropped = _req(state, faction), []
    active = _active_session(state, faction)
    while r['queue'] and now is not None:
        nxt = r['queue'].pop(0)
        obs, exp = nxt.get('observedGameS'), nxt.get('expiresGameS')
        if (nxt.get('match') != active or exp is None or exp <= now or obs is None or now - obs > STALE_S):
            dropped.append(nxt['requestId'])
            continue
        if policy_rev is not None and nxt.get('_policy_rev') is not None and nxt['_policy_rev'] != policy_rev:
            dropped.append(nxt['requestId'])
            continue
        if conv_rev is not None and nxt.get('_conv_rev') is not None and nxt['_conv_rev'] != conv_rev:
            dropped.append(nxt['requestId'])
            continue
        if can_promote is not None and not can_promote(nxt):
            dropped.append(nxt['requestId'])
            continue
        candidate = {**nxt, 'baseRevision': r.get('acc', 0)}
        preview = {'v': VERSION_OF_OP['request'], **_strip_meta(candidate),
                   'revision': state['revisions'].get(faction, 0) + 1}
        try:
            _check_budget_with(state, f'{faction}/request', preview)
        except CapacityError:
            dropped.append(nxt['requestId'])
            continue
        return _send_request(state, faction, candidate, work), dropped
    return None, dropped


def ack_request(faction, revision, status, work=WORK, now=None, *, match=None, policy_rev=None, conv_rev=None,
                can_promote=None):
    """The game's `gack` for request revision `revision` (status accepted | rejected; a duplicate changes nothing).
    If `match` is given and does not match the active session, the ack is ignored without mutating state."""
    with publish_lock(work):
        state = _load_state(work)
        active = _active_session(state, faction)
        if match is not None and active is not None and match != active:
            return None, []
        r = _req(state, faction)
        fl = r['flight']
        if fl is None or fl['revision'] != revision:
            return None, []  # a late or repeated ack of a request already over
        if status == 'accepted':
            fl['admitted'] = True
            r['acc'] = revision
            _slot_acc(state, faction)['request'] = max(_slot_acc(state, faction)['request'], revision)
            _commit(state, work)
            return None, []
        if status != 'rejected':
            return None, []  # `duplicate` is the game reading the same file again: nothing changed
        return _end_request(state, faction, work, now, policy_rev=policy_rev, conv_rev=conv_rev,
                            can_promote=can_promote)


def finish_request(faction, rid, work=WORK, now=None, *, match=None, policy_rev=None, conv_rev=None,
                   can_promote=None):
    """The game reported request `rid` over (a terminal `greq` stage, or the sidecar gave up on it): free the faction's
    slot, remove the update from the file and send the next queued one. A repeat, unknown rid, or wrong session changes
    nothing."""
    with publish_lock(work):
        state = _load_state(work)
        active = _active_session(state, faction)
        if match is not None and active is not None and match != active:
            return None, []
        fl = _req(state, faction)['flight']
        if fl is None or fl['rid'] != rid:
            return None, []
        return _end_request(state, faction, work, now, policy_rev=policy_rev, conv_rev=conv_rev,
                            can_promote=can_promote)


def _end_request(state, faction, work, now, *, policy_rev=None, conv_rev=None, can_promote=None):
    r = _req(state, faction)
    r['flight'] = None
    state['updates'].pop(f'{faction}/request', None)
    sent, dropped = _promote(state, faction, now, work, policy_rev=policy_rev, conv_rev=conv_rev,
                             can_promote=can_promote)
    if sent is None:
        _commit(state, work)
    return sent, dropped


# ---- v4: typed command slot (one per actor alongside goal / rules / request)
def _publish_command(state, faction, update, work):
    c = _cmd(state, faction)
    action = update.get('action')
    check_command_action(action)
    canon = canonical(action)
    did = update.get('decisionId')
    if did is None:
        did = c['last_did'] + 1
    if isinstance(did, bool) or not isinstance(did, int) or did <= 0:
        raise ValueError(f'decisionId must be a positive integer, got {did!r}')
    fl = c['flight']
    if fl is not None and fl['did'] == did:
        if fl.get('canon') == canon:
            return {'duplicate': True, 'faction': faction, 'decisionId': did, 'revision': fl['revision'],
                    'status': 'admitted' if fl.get('admitted') else 'written'}
        raise ValueError(f'decisionId {did} reused with different terms')
    prior = c['history'].get(str(did))
    if prior is not None:
        if prior.get('canon') == canon:
            return {'duplicate': True, 'faction': faction, 'decisionId': did, 'status': prior.get('status', 'ended')}
        raise ValueError(f'decisionId {did} reused with different terms')
    for q in c['queue']:
        if q.get('decisionId') == did:
            if canonical(q.get('action')) == canon:
                return {'duplicate': True, 'faction': faction, 'decisionId': did, 'status': 'queued'}
            raise ValueError(f'decisionId {did} reused with different terms')
    if did <= c['last_did']:
        raise ValueError(f'decisionId {did} is not above the last one used for {faction} ({c["last_did"]})')
    update = {**update, 'decisionId': did}
    if fl is not None:
        if len(c['queue']) >= MAX_QUEUE:
            raise ValueError(f'{faction} has a command in flight and {MAX_QUEUE} queued: decision {did} refused')
        preview = {'v': VERSION_OF_OP['command'], **_strip_meta(update),
                   'revision': state['revisions'].get(faction, 0) + 1}
        _check_budget_with(state, f'{faction}/command', preview)
        c['queue'].append(update)
        c['last_did'] = did
        _commit(state, work)
        return {'queued': len(c['queue']), 'faction': faction, 'decisionId': did}
    c['last_did'] = did
    return _send_command(state, faction, update, work)


def _send_command(state, faction, update, work):
    stamped = _stamp_update(state, faction, update)
    c = _cmd(state, faction)
    c['flight'] = {'did': stamped['decisionId'], 'revision': stamped['revision'], 'admitted': False,
                   'exp': stamped.get('expiresGameS'), 'match': stamped.get('match'),
                   'canon': canonical(stamped['action'])}
    state['updates'][f'{faction}/command'] = stamped
    _commit(state, work)
    return stamped


def _promote_command(state, faction, now, work, *, policy_rev=None, conv_rev=None, can_promote=None):
    c, dropped = _cmd(state, faction), []
    active = _active_session(state, faction)
    while c['queue'] and now is not None:
        nxt = c['queue'].pop(0)
        obs, exp = nxt.get('observedGameS'), nxt.get('expiresGameS')
        if (nxt.get('match') != active or exp is None or exp <= now or obs is None or now - obs > STALE_S):
            dropped.append(nxt['decisionId'])
            continue
        if policy_rev is not None and nxt.get('policyRev') is not None and nxt['policyRev'] != policy_rev:
            dropped.append(nxt['decisionId'])
            continue
        if conv_rev is not None and nxt.get('_conv_rev') is not None and nxt['_conv_rev'] != conv_rev:
            dropped.append(nxt['decisionId'])
            continue
        if can_promote is not None and not can_promote(nxt):
            dropped.append(nxt['decisionId'])
            continue
        candidate = {**nxt, 'baseRevision': c.get('acc', 0)}
        preview = {'v': VERSION_OF_OP['command'], **_strip_meta(candidate),
                   'revision': state['revisions'].get(faction, 0) + 1}
        try:
            _check_budget_with(state, f'{faction}/command', preview)
        except CapacityError:
            dropped.append(nxt['decisionId'])
            continue
        return _send_command(state, faction, candidate, work), dropped
    return None, dropped


def ack_command(faction, revision, status, work=WORK, now=None, *, match=None, release_on_admit=True,
                policy_rev=None, conv_rev=None, can_promote=None):
    """The game's `gack` for v4 command revision `revision`. When `release_on_admit` is True (LLM-STEERING.md §1),
    admission releases the command slot immediately once the game takes responsibility for the decision."""
    with publish_lock(work):
        state = _load_state(work)
        active = _active_session(state, faction)
        if match is not None and active is not None and match != active:
            return None, []
        c = _cmd(state, faction)
        fl = c['flight']
        if fl is None or fl['revision'] != revision:
            return None, []
        if status == 'accepted':
            fl['admitted'] = True
            c['acc'] = revision
            _slot_acc(state, faction)['command'] = max(_slot_acc(state, faction)['command'], revision)
            if release_on_admit:
                c['history'][str(fl['did'])] = {'canon': fl.get('canon', ''), 'status': 'admitted'}
                return _end_command(state, faction, work, now, policy_rev=policy_rev, conv_rev=conv_rev,
                                    can_promote=can_promote)
            _commit(state, work)
            return None, []
        if status != 'rejected':
            return None, []
        c['history'][str(fl['did'])] = {'canon': fl.get('canon', ''), 'status': 'rejected'}
        return _end_command(state, faction, work, now, policy_rev=policy_rev, conv_rev=conv_rev,
                            can_promote=can_promote)


def finish_command(faction, did, work=WORK, now=None, *, match=None, status='ended', policy_rev=None,
                   conv_rev=None, can_promote=None):
    """Mark v4 command `did` finished and free the slot if still in flight."""
    with publish_lock(work):
        state = _load_state(work)
        active = _active_session(state, faction)
        if match is not None and active is not None and match != active:
            return None, []
        c = _cmd(state, faction)
        fl = c['flight']
        if str(did) in c['history']:
            c['history'][str(did)]['status'] = status
        if fl is None or fl['did'] != did:
            return None, []
        c['history'][str(did)] = {'canon': fl.get('canon', ''), 'status': status}
        return _end_command(state, faction, work, now, policy_rev=policy_rev, conv_rev=conv_rev,
                            can_promote=can_promote)


def _end_command(state, faction, work, now, *, policy_rev=None, conv_rev=None, can_promote=None):
    c = _cmd(state, faction)
    c['flight'] = None
    state['updates'].pop(f'{faction}/command', None)
    sent, dropped = _promote_command(state, faction, now, work, policy_rev=policy_rev, conv_rev=conv_rev,
                                     can_promote=can_promote)
    if sent is None:
        _commit(state, work)
    return sent, dropped


def adopt_session(faction, match, work=WORK):
    """Explicitly adopt match session `match` for `faction` (the ONLY way to switch matches).
    - Same token again (sidecar restart mid-match): preserves in-flight/queued work and accepted revisions; returns False.
    - New token: drops prior-session updates, flights and queues, resets per-slot accepted baseRevisions to 0, and
      preserves monotonic requestId / decisionId counters; returns True."""
    if not isinstance(faction, str) or not faction:
        raise ValueError(f'faction must be a non-empty string, got {faction!r}')
    if not isinstance(match, str) or not match:
        raise ValueError(f'match must be a non-empty string, got {match!r}')
    with publish_lock(work):
        state = _load_state(work)
        r = _req(state, faction)
        c = _cmd(state, faction)
        cur = _active_session(state, faction)
        if cur == match:
            state['sessions'][faction] = match
            r['match'] = match
            c['match'] = match
            return False
        had_updates = any(f'{faction}/{slot}' in state['updates'] for slot in ('goal', 'rules', 'request', 'command'))
        for slot in ('goal', 'rules', 'request', 'command'):
            state['updates'].pop(f'{faction}/{slot}', None)
        _drop_requests(state, faction)
        _drop_commands(state, faction)
        r['acc'] = 0
        c['acc'] = 0
        r['match'] = match
        c['match'] = match
        state['slot_acc'][faction] = {'goal': 0, 'rules': 0, 'request': 0, 'command': 0}
        state['sessions'][faction] = match
        if had_updates:
            _commit(state, work)
        else:
            write_atomic(work / 'goals.state.json', json.dumps(state, indent=1, allow_nan=False))
        return True


def new_session(faction, match, work=WORK):
    """Alias for `adopt_session(faction, match, work)` (backward-compatible name)."""
    return adopt_session(faction, match, work)


def active_session(faction, work=WORK):
    """Read-only view of the active session token for `faction`, or None."""
    return _active_session(_load_state(work), faction)


def request_state(faction, work=WORK):
    """Read-only view for tools and tests: {last_rid, match, acc, flight, queue} (no lock: plain read)."""
    return _req(_load_state(work), faction)


def command_state(faction, work=WORK):
    """Read-only view of the v4 command slot: {last_did, match, acc, flight, queue, history}."""
    return _cmd(_load_state(work), faction)


def slot_revisions(faction, work=WORK):
    """Read-only view of per-slot accepted revisions for `faction`."""
    return dict(_slot_acc(_load_state(work), faction))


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
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0 or v != v or v in (float('inf'), float('-inf')):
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


def command_update(faction, action, base_revision, observed, expires, match, decision_id=None,
                   policy_rev=0, expected_rev=0):
    """An op `command` update (v 4): one typed delegated command in the faction's `command` slot.
    Carries session token (`match`), `baseRevision`, `decisionId` (or None for publisher numbering), `policyRev`,
    `expectedRev`, `observedGameS`, `expiresGameS`, and validated `action` (kind in goalspec.COMMAND_KINDS)."""
    if not isinstance(faction, str) or not faction:
        raise ValueError(f'faction must be a non-empty string, got {faction!r}')
    if not isinstance(action, dict) or action.get('kind') not in COMMAND_KINDS:
        raise ValueError(f'action must be {{"kind": one of {COMMAND_KINDS}, ...}}, got {action!r}')
    check_command_action(action)
    for name, v in (('base_revision', base_revision), ('policy_rev', policy_rev), ('expected_rev', expected_rev)):
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise ValueError(f'{name} must be an integer >= 0, got {v!r}')
    if decision_id is not None and (isinstance(decision_id, bool) or not isinstance(decision_id, int) or decision_id < 1):
        raise ValueError(f'decision_id must be an integer >= 1, got {decision_id!r}')
    for name, v in (('observed', observed), ('expires', expires)):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0 or v != v or v in (float('inf'), float('-inf')):
            raise ValueError(f'{name} must be a game time > 0, got {v!r}')
    if not expires > observed or expires - observed > REQUEST_MAX_S:
        raise ValueError(f'expires must lie in ({observed}, {observed + REQUEST_MAX_S}], got {expires!r}')
    if not isinstance(match, str) or not match:
        raise ValueError('a command needs the session token (match)')
    update = {'faction': faction, 'op': 'command', 'match': match, 'baseRevision': base_revision,
              'policyRev': policy_rev, 'expectedRev': expected_rev,
              'observedGameS': observed, 'expiresGameS': expires, 'action': action}
    if decision_id is not None:
        update['decisionId'] = decision_id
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
