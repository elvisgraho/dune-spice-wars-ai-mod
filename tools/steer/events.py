"""Rows -> events -> a queue that wakes the decider only for real news.

EventDetector reads the steered faction's own rows plus the public `bthreat`. EventQueue applies the queue rules:
events keyed by (kind, subject) replace each other, a call waits `wake` s after the first event, calls are `min_gap`
apart (`p0_gap` with a P0 queued), the queue holds `queue_cap` events (oldest P2, then P1, then P0 are dropped).

v3: `request_events` turns what the RequestBook learned from a row into events: a request's result that changes what the
faction can do next (req_done, req_failed, req_blocked: P0; req_rejected, req_effect: P1) and a new menu entry
(`opportunity`, P1: a newly legal partner, a quote, a ballot). Being admitted or an attempt in progress is not news; a late
report is counted, never woken on. Events about one subject replace each other in the queue (coalescing), so a burst of
rows is one wake."""
from collections import deque

from steer.model import Event, P0, P1, P2
from steer.normalize import normalize_row, parse_normalized_lines  # noqa: F401

POSTURE_HOLD = 60.0   # a posture must stand this long before it is news (the director itself holds 60 s)
DEATH_N, DEATH_WINDOW = 3, 60.0
NET_DAYS = 3          # snap rows (a game day each) with a negative net rate
BUYX_SPAN, BUYX_GAP = 300.0, 90.0
NO_ETA = 999.0        # bthreat's eta when no faction is near a win
IDLE_S = 300.0        # spare force and no Military order this long


class EventDetector:
    def __init__(self, faction, limits, goal_target):
        """goal_target: callable -> the active capture goal's village id, or None."""
        self.f, self.lim, self.goal_target = faction, limits, goal_target
        self.post, self.cand, self.cand_g = None, None, 0.0
        self.mil = set()                # open Military order ids
        self.idle_since, self.idle_fired = None, False
        self.ph = None
        self.deaths, self.death_armed = deque(), True
        self.neg = {'sol': 0, 'wat': 0, 'pc': 0}
        self.buyx_start, self.buyx_last, self.buyx_fired = None, None, False
        self.bk_lvl = None
        self.eta, self.leader = {}, None
        self.last_hb = 0.0

    def observe(self, row, villages=()):
        """villages: what Ownership.observe returned for this row."""
        row = normalize_row(row)
        g, kind, f = row.get('g'), row.get('e'), row.get('f')
        if isinstance(g, bool) or not isinstance(g, (int, float)):
            return []
        out = []
        if kind == 'bthreat' and isinstance(row.get('eta'), (int, float)) and f:
            self.eta[f] = row['eta']
            leader = min(self.eta, key=self.eta.get) if min(self.eta.values()) < NO_ETA else None
            if self.leader is not None and leader is not None and leader != self.leader:
                out.append(Event('leader', leader, P0, g, {'eta': round(self.eta[leader])}))
            self.leader = leader
        elif f == self.f:
            handler = getattr(self, f'_on_{kind}', None)
            if handler:
                out += handler(row, g) or []
            out += self._villages(villages, g)
        elif kind == 'dstat' and row.get('to') == self.f:
            out += self._on_dstat(row, g)
        if g - self.last_hb >= self.lim.heartbeat:
            self.last_hb = g
            out.append(Event('heartbeat', '', P2, g))
        return out

    def _villages(self, seen, g):
        """Owner changes (from the shared Ownership, one entry per village a row names): a village it held is gone
        (P1), the goal's target went to another faction (P1: an enemy-owned village is still a legal Annex target), the
        goal's target is ours (P0 goal_done: ownership read from the row's entity, however it came: siege, treaty, trade).
        An order's Success is not read as the goal's end; losing the village later is `lost`, never a revived goal."""
        out, goal = [], self.goal_target()
        for vid, known, prev, now in seen:
            if known and prev != self.f and now == self.f:
                out.append(Event('taken', str(vid), P1, g))
            if prev == self.f and now != self.f:
                out.append(Event('lost', str(vid), P1, g, {'by': now}))
            if vid == goal and now == self.f:
                out.append(Event('goal_done', str(vid), P0, g))  # the game's verdict: we own it (an order's Success, a peaceful buy, a handover)
            elif vid == goal and now not in (None, self.f) and prev != now:
                out.append(Event('target_lost', str(vid), P1, g, {'owner': now}))
        return out

    def _on_end(self, r, g):
        if r.get('oid') is not None:
            self.mil.discard(r['oid'])

    def _on_stop(self, r, g):
        if r.get('oid') is not None:
            self.mil.discard(r['oid'])

    def _on_order(self, r, g):
        if r.get('type') == 'Military' and r.get('oid') is not None:
            self.mil.add(r['oid'])
            self.idle_since, self.idle_fired = None, False

    def _on_gfx(self, r, g):
        tgt = r.get('tgt')
        if r.get('st') == 'invalid':
            return [Event('target_invalid', str(tgt), P0, g)]
        if r.get('st') == 'expired':
            return [Event('goal_expired', str(tgt), P0, g)]
        if r.get('st') == 'done':  # rules/goals.py _sweep: the game's own ownership check
            return [Event('goal_done', str(tgt), P0, g)]
        if r.get('st') == 'holdend':
            return [Event('hold_cap', str(tgt), P0, g)]
        if r.get('st') == 'nocand' and tgt == self.goal_target():
            return [Event('goal_nocand', str(tgt), P1, g)]

    def _on_dstat(self, r, g):
        # One engine change covers both parties. Offer refusals and failed war calls also
        # log peace / dmz, so those rows cannot establish a change.
        other = r.get('to') if r.get('f') == self.f else r.get('f')
        before, after = r.get('st0'), r.get('st1')
        if other and before and before != after:
            if after == 'War':
                return [Event('war', str(other), P0, g)]
            if before == 'War' and after in ('Peace', 'TributeLiege', 'TributeSubject', 'Alliance'):
                return [Event('peace', str(other), P0, g)]
        return []

    def _on_bkill(self, r, g):
        if r.get('act') == 'level' and r.get('lvl') != self.bk_lvl:
            first, self.bk_lvl = self.bk_lvl is None, r.get('lvl')
            if not first:
                return [Event('bk_level', '', P0, g, {'lvl': self.bk_lvl})]

    def _on_bcamp(self, r, g):
        if r.get('act') == 'state' and r.get('ph') != self.ph:
            first, self.ph = self.ph is None, r.get('ph')
            if not first:
                return [Event('campaign_phase', str(self.ph), P1, g)]

    def _on_strat(self, r, g):
        out, post = [], r.get('post')
        if post != self.post:
            if post != self.cand:
                self.cand, self.cand_g = post, g
            elif g - self.cand_g >= POSTURE_HOLD:
                first, self.post = self.post is None, post
                if not first:
                    out.append(Event('posture', str(post), P1, g))
        else:
            self.cand = post
        spare = isinstance(r.get('S'), (int, float)) and r['S'] > 0
        if spare and not self.mil:
            self.idle_since = g if self.idle_since is None else self.idle_since
            if g - self.idle_since >= IDLE_S and not self.idle_fired:
                self.idle_fired = True
                out.append(Event('idle_force', '', P1, g))
        else:
            self.idle_since, self.idle_fired = None, False
        return out

    def _on_odead(self, r, g):
        self.deaths.append(g)
        while self.deaths and g - self.deaths[0] > DEATH_WINDOW:
            self.deaths.popleft()
        if len(self.deaths) >= DEATH_N and self.death_armed:
            self.death_armed = False
            return [Event('losses', '', P1, g, {'n': len(self.deaths)})]
        if len(self.deaths) < DEATH_N:
            self.death_armed = True

    def _on_snap(self, r, g):
        out = []
        for res, key in (('sol', 'soln'), ('wat', 'watn'), ('pc', 'pcn')):
            v = r.get(key)
            if not isinstance(v, (int, float)):
                continue
            self.neg[res] = self.neg[res] + 1 if v < 0 else 0
            if self.neg[res] == NET_DAYS:
                out.append(Event('net_negative', res, P1, g, {'net': round(v)}))
        return out

    def _on_buyx(self, r, g):
        if self.buyx_last is None or g - self.buyx_last > BUYX_GAP:
            self.buyx_start, self.buyx_fired = g, False
        self.buyx_last = g
        if not self.buyx_fired and g - self.buyx_start >= BUYX_SPAN:
            self.buyx_fired = True
            return [Event('buyx_stall', '', P1, g)]


def request_events(notices, g):
    """Events for the notices [(name, Req | Cmd)] of RequestBook.observe (module docstring)."""
    out = []
    for name, item in notices:
        if name.startswith('cmd_'):
            subject = str(item.did)
            if name == 'cmd_rejected':
                out.append(Event('cmd_rejected', subject, P1, g, {'why': item.why}))
            elif name.startswith('cmd_stage:'):
                stage = name[10:]
                if stage in ('verified', 'settled'):
                    out.append(Event('cmd_done', subject, P0, g, {'st': stage}))
                elif stage in ('refused', 'failed', 'unverifiable'):
                    out.append(Event('cmd_failed', subject, P0, g, {'st': stage, 'why': item.why}))
                elif stage in ('blocked', 'expired', 'unknown', 'inapplicable', 'cancelled'):
                    out.append(Event('cmd_blocked', subject, P0, g, {'st': stage, 'why': item.why}))
                elif stage == 'effect':
                    out.append(Event('cmd_effect', subject, P1, g))
            continue
        subject = str(item.rid)
        if name == 'rejected':
            out.append(Event('req_rejected', subject, P1, g, {'why': item.why}))
        elif name.startswith('stage:'):
            stage = name[6:]
            if stage == 'settled':
                out.append(Event('req_done', subject, P0, g))
            elif stage in ('refused', 'failed'):
                out.append(Event('req_failed', subject, P0, g, {'st': stage}))
            elif stage in ('blocked', 'expired', 'unknown', 'cancelled'):
                out.append(Event('req_blocked', subject, P0, g, {'st': stage, 'why': item.why}))
            elif stage == 'effect':
                out.append(Event('req_effect', subject, P1, g))
    return out


def menu_events(new_items, g):
    """One `opportunity` event per kind of menu entry that was not offered before."""
    return [Event('opportunity', kind, P1, g) for kind in sorted({m.kind for m in new_items})]


class EventQueue:
    def __init__(self, limits):
        self.lim = limits
        self.by_key = {}
        self.first_g = None
        self.dropped = 0
        self.replaced = 0

    def push(self, ev):
        if ev.key in self.by_key:
            self.replaced += 1
        elif self.first_g is None:
            self.first_g = ev.g
        self.by_key[ev.key] = ev
        while len(self.by_key) > self.lim.queue_cap:
            for prio in (P2, P1, P0):
                olds = [e for e in self.by_key.values() if e.prio == prio]
                if olds:
                    del self.by_key[min(olds, key=lambda e: e.g).key]
                    self.dropped += 1
                    break

    def __len__(self):
        return len(self.by_key)

    def worth_a_call(self):
        """True when a P0 or P1 event is queued (a lone heartbeat is not news by itself)."""
        return any(e.prio <= P1 for e in self.by_key.values())

    def ready(self, g, last_call_g):
        """A call may start now: the queue is not empty, `wake` s passed since its first event, and the gap since the
        last call is `min_gap` (`p0_gap` with a P0 queued)."""
        if not self.by_key or self.first_g is None or g - self.first_g < self.lim.wake:
            return False
        gap = self.lim.p0_gap if any(e.prio == P0 for e in self.by_key.values()) else self.lim.min_gap
        return last_call_g is None or g - last_call_g >= gap

    def drain(self):
        evs = sorted(self.by_key.values(), key=lambda e: (e.prio, e.g))
        self.by_key, self.first_g = {}, None
        return evs
