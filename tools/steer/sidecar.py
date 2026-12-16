"""The steering sidecar: rows in, at most one capture goal edit per call out (LLM-STEERING.md section 6, Step 1).

    Sidecar.on_row(row)   one parsed AIMOD row; may end in a provider call, a guarded edit and a goalfeed write
    follow(...)           feeds on_row from game.log as the game writes it (live)
    replay(...)           feeds on_row from an archived log, no waiting, nothing written (dry run)

One steered faction per run; every other faction is the control. Output goes through `publish`: tools/goalfeed.py in a
live run, a list in a dry run. The sidecar never decides alone: the provider proposes, Guards dispose."""
import contextlib
import json
import os
import time
from collections import Counter
from pathlib import Path

from steer import guards as G
from steer.digest import DigestBuilder, content_hash, size
from steer.events import EventDetector, EventQueue
from steer.model import OP_NOOP, OP_SET, P0, P1, Event, Limits

TOOLS = Path(__file__).resolve().parents[1]
GAME = TOOLS.parents[1]
GAME_LOG = GAME / 'game.log'
WORK = TOOLS.parent / 'work'


class Stats:
    def __init__(self):
        self.rows = self.faction_rows = 0
        self.events = Counter()
        self.calls = self.would_call = self.skipped_same = self.skipped_no_news = 0
        self.proposals = Counter()   # op of each provider answer
        self.accepted = 0
        self.digest_bytes = []
        self.reviews = Counter()
        self.ack_latency_g = []      # game s from a write to its gack
        self.g_first = self.g_last = None
        self.done_s = 0.0            # game s of earlier matches in this run

    def summary(self, sc):
        hours = max((self.done_s + (self.g_last or 0) - (self.g_first or 0)) / 3600.0, 1e-9)
        db = self.digest_bytes
        return {
            'game_hours': round(hours, 2), 'rows': self.rows, 'faction_rows': self.faction_rows,
            'events': dict(self.events), 'events_per_game_hour': round(sum(self.events.values()) / hours, 1),
            'queue_dropped': sc.queue.dropped, 'queue_replaced': sc.queue.replaced,
            'calls': self.calls, 'would_call_none': self.would_call,
            'skipped_same_digest': self.skipped_same, 'skipped_no_news': self.skipped_no_news,
            'proposals': dict(self.proposals), 'accepted_edits': self.accepted,
            'guard_rejections': dict(sc.guards.rejects),
            'digest_bytes': {'n': len(db), 'min': min(db, default=0), 'max': max(db, default=0),
                             'mean': round(sum(db) / len(db)) if db else 0},
            'reviews': dict(self.reviews), 'ack_latency_game_s': self.ack_latency_g,
            'locked': sc.guards.budget_view(self.g_last or 0)['locked'],
        }


class Sidecar:
    def __init__(self, faction, provider, limits=None, publish=None, ledger_path=None, digest_log=None,
                 sim_latency=30.0, drain=None):
        """publish(update dict) -> the update as written (with its revision), or None in a dry run.
        drain(): live only, feeds the rows the game wrote while the provider was thinking (so `now` is real)."""
        self.f, self.provider, self.lim = faction, provider, limits or Limits()
        self.ledger = G.Ledger(ledger_path)
        self._fresh_match_state()
        self.publish, self.drain, self.sim_latency = publish, drain, sim_latency
        self.digest_log = digest_log
        self.stats, self.match = Stats(), None
        self.in_call, self.session_n = False, 0
        self.written = []    # every update handed to publish (dry run: what would have been written)

    def _fresh_match_state(self):
        """Everything keyed to one match's game clock. A new match restarts that clock at 0, so keeping any of it
        (last_call_g above all: `ready` needs g - last_call_g >= gap) leaves the sidecar silent until the new clock
        passes the old one."""
        self.builder = DigestBuilder(self.f, self.lim)
        self.detector = EventDetector(self.f, self.lim, self._goal_target)
        self.queue = EventQueue(self.lim)
        rejects = getattr(getattr(self, 'guards', None), 'rejects', {})
        self.guards = G.Guards(self.lim)
        self.guards.rejects = rejects  # a cumulative metric, not game state
        self.last_call_g, self.last_hash = None, None
        self.pending = {}    # revision -> (LedgerEntry, game s of the write)

    def reset(self):
        """A new match began (new gsess token, or the log shrank): drop the old match's state. Goal edits still
        awaiting review there are closed unreviewed, since their review times belong to the old clock."""
        for entry in self.ledger.entries:
            if entry.status == 'active':
                entry.status, entry.reason = 'closed', 'new match'
                self.ledger._write(entry)
        self.session_n += 1
        self.match = None
        self._fresh_match_state()
        st = self.stats
        st.done_s += (st.g_last or 0) - (st.g_first or 0)
        st.g_first = st.g_last = None

    def _goal_target(self):
        return self.builder.goal.get('tgt') if self.builder.goal_active() else None

    # ---- one row
    def on_row(self, row):
        if row.get('e') == 'gsess' and self.match is not None and row.get('tok') != self.match:
            self.reset()
        st = self.stats
        st.rows += 1
        g = row.get('g')
        if isinstance(g, (int, float)):
            st.g_first = g if st.g_first is None else st.g_first
            st.g_last = max(st.g_last or 0, g)
        if row.get('e') == 'gsess':
            self.match = row.get('tok')
        if row.get('e') == 'gack' and row.get('f') == self.f:
            self._ack(row)
        if row.get('f') == self.f:
            st.faction_rows += 1
        self.builder.observe(row)
        goal_before = self.builder.goal_active()
        for ev in self.detector.observe(row):
            st.events[ev.kind] += 1
            self.queue.push(ev)
            if ev.kind == 'goal_done':
                self.builder.goal['done'] = True
        now = self.builder.g
        if (goal_before and not self.builder.goal_active() and self.builder.goal.get('tgt')
                and not self.builder.goal.get('done')):
            ev = Event('goal_expired', str(self.builder.goal.get('tgt')), P0, now)  # lapsed without the village
            st.events[ev.kind] += 1
            self.queue.push(ev)
        self._review(now)
        if not self.in_call and self.queue.ready(now, self.last_call_g):
            self._call(now)

    def _ack(self, row):
        hit = self.pending.pop(row.get('rev'), None)
        if hit is None:
            return
        entry, wrote_g = hit
        self.stats.ack_latency_g.append(round(row['g'] - wrote_g, 1))
        if row.get('status') == 'rejected':
            entry.status, entry.reason = 'rejected', f"game:{row.get('why')}"
            self.ledger._write(entry)

    def _review(self, now):
        for entry in self.ledger.due(now):
            outcome = G.review(entry, self.builder.metrics())
            self.ledger.close(entry, outcome)
            self.guards.note_outcome(entry.domain, outcome, now)
            self.stats.reviews[outcome] += 1

    # ---- one call
    def _call(self, now):
        events = self.queue.drain()
        digest = self.builder.build(self.guards.budget_view(now), self.ledger.tail(self.lim.ledger_tail))
        digest_hash = content_hash(digest)
        if not any(e.prio <= P1 for e in events) and digest_hash == self.last_hash:
            self.stats.skipped_same += 1  # a lone heartbeat over an unchanged situation: no call
            return
        self.last_call_g, self.last_hash = now, digest_hash
        nbytes = size(digest)
        self.stats.digest_bytes.append(nbytes)
        if self.digest_log is not None:
            with self.digest_log.open('a', encoding='utf-8') as fh:
                fh.write(json.dumps({'bytes': nbytes, 'events': [e.brief() for e in events], 'digest': digest},
                                    separators=(',', ':')) + '\n')
        if not self.provider.makes_calls:
            self.stats.would_call += 1
            return
        self.stats.calls += 1
        self.in_call = True
        session = self.session_n
        try:
            edit = self.provider.decide(digest, events)
            decided = self._clock_after(now)
        finally:
            self.in_call = False
        if session != self.session_n:
            return  # a new match began while the provider was thinking: its answer is about the old one
        self.stats.proposals[edit.op] += 1
        verdict = self.guards.check(edit, decided, digest, events)
        base = self.builder.metrics().get(edit.expect.metric) if edit.expect else None
        entry = self.ledger.record(edit, verdict, decided, base)
        if verdict.ok and edit.op != OP_NOOP:
            self.guards.commit(edit, decided, digest)
            self.stats.accepted += 1
            self._write(edit, entry, decided, digest)

    def _clock_after(self, call_g):
        """Game time when the provider's answer lands: live, the rows the game wrote meanwhile are fed first (the
        staleness bound is then measured, not assumed); a replay adds sim_latency."""
        if self.drain is not None:
            self.drain()
            return max(self.builder.g, call_g)
        return call_g + self.sim_latency

    def _write(self, edit, entry, now, digest):
        update = {'faction': self.f, 'op': edit.op, 'observedGameS': digest['g']}
        if self.match:
            update['match'] = self.match
        if edit.op == OP_SET:
            update['expiresGameS'] = int(edit.expect.review_g + self.lim.expiry_slack)
            update['goal'] = {'kind': 'capture', 'targetId': edit.target_id, 'priority': edit.priority}
        written = self.publish(update) if self.publish else None
        self.written.append(update)
        if written is not None:
            self.pending[written['revision']] = (entry, now)
        elif self.publish is None:
            self._fake_ack(update, now)

    def _fake_ack(self, update, now):
        """Dry run: the ack the game would log for an accepted edit, so the digest shows the goal."""
        goal = update.get('goal', {})
        self.builder.observe({'e': 'gack', 'f': self.f, 'rev': len(self.written), 'status': 'accepted',
                              'kind': goal.get('kind'), 'tgt': goal.get('targetId'),
                              'exp': update.get('expiresGameS'), 'g': now})


# ---- sources
@contextlib.contextmanager
def _publish_lock(work, wait_s=10.0):
    """An OS byte lock on work/goals.lock (released if the process dies). It covers only writers that take it, so a
    manual `mod.cmd goal` still races (tools/goalfeed.py would need the same lock)."""
    import msvcrt
    work.mkdir(parents=True, exist_ok=True)
    fd = os.open(work / 'goals.lock', os.O_RDWR | os.O_CREAT | os.O_BINARY)
    try:
        deadline = time.monotonic() + wait_s
        while True:
            try:
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise TimeoutError('goals.lock held for more than %ss' % wait_s)
                time.sleep(0.05)
        try:
            yield
        finally:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    finally:
        os.close(fd)


def live_publish(work=WORK):
    import goalfeed

    def publish(update):
        with _publish_lock(work):  # goalfeed.publish reads then rewrites goals.json: serialize the sidecars
            return goalfeed.publish(dict(update), work)
    return publish


def replay(sc, path, max_lines=None):
    from aireport import parse_lines
    with open(path, encoding='utf-8', errors='replace') as fh:
        for n, line in enumerate(fh, 1):
            if max_lines and n > max_lines:
                break
            if 'AIMOD {' in line:
                for row in parse_lines([line]):
                    sc.on_row(row)


class Follower:
    """Reads new complete lines of game.log. A file that shrank is a new match: read from its start."""

    def __init__(self, path, from_start=False):
        self.path, self.pos = Path(path), 0 if from_start else (Path(path).stat().st_size if Path(path).exists() else 0)
        self.partial = b''
        self.restarted = False  # set when the file shrank; the caller resets the sidecar and clears it

    def lines(self):
        if not self.path.exists():
            return []
        if self.path.stat().st_size < self.pos:
            self.pos, self.partial, self.restarted = 0, b'', True
        with open(self.path, 'rb') as fh:
            fh.seek(self.pos)
            data = fh.read()
            self.pos = fh.tell()
        data = self.partial + data
        *complete, self.partial = data.split(b'\n')
        return [c.decode('utf-8', errors='replace') for c in complete]


def follow(sc, path=GAME_LOG, from_start=False, poll=0.5, max_real_s=None, idle_exit=None):
    from aireport import parse_lines
    fol = Follower(path, from_start)

    def pump():
        got = 0
        lines = fol.lines()
        if fol.restarted:
            fol.restarted = False
            sc.reset()
        for line in lines:
            if 'AIMOD {' in line:
                for row in parse_lines([line]):
                    sc.on_row(row)
                    got += 1
        return got
    sc.drain = pump
    start = last_rows = time.monotonic()
    while True:
        if pump():
            last_rows = time.monotonic()
        if max_real_s and time.monotonic() - start > max_real_s:
            return 'max_real_s'
        if idle_exit and time.monotonic() - last_rows > idle_exit:
            return 'idle'
        time.sleep(poll)


def report(sc):
    out = sc.stats.summary(sc)
    out['faction'], out['provider'] = sc.f, sc.provider.name
    hit, done = sc.ledger.hit_rate()
    out['ledger'] = {'entries': len(sc.ledger.entries), 'hit': hit, 'reviewed': done,
                     'noop_share': round(sum(e.status == 'noop' for e in sc.ledger.entries) / max(len(sc.ledger.entries), 1), 2)}
    for key in ('calls', 'in_tokens', 'out_tokens', 'errors'):
        if hasattr(sc.provider, key):
            out.setdefault('provider_usage', {})[key] = getattr(sc.provider, key)
    return out

