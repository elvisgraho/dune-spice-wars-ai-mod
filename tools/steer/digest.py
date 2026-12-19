"""The per-faction digest: a compact JSON object built from the rows that faction's own rules
logged, plus the public `bthreat` numbers. Nothing about another faction's armies or positions reaches it.

Rows read (aireport.parse_lines dicts): snap, strat, bcamp (act state), bthreat, dmode, order, phase, end, stop, ascore,
odead, gack, gfx, rpon, rpoff. Everything else is ignored, so a new row kind cannot change a digest.

The `rules` block (adviser roleplay rules): `rev` the faction's last accepted rules revision (the baseRevision a rules
edit must carry), `victims` the other factions still alive (a bthreat row within ALIVE_AGE: an eliminated faction has no
main base and logs none), `items` the active rules of this faction, `src` adv (editable) or scn (the scenario's, read
only), each with a stable id (never reused in a match), `max` the adviser list bound. `fit` never trims it.

v3 blocks. `ops`: what the adviser may do in THIS build, the kinds the game's `gcap` row reported; an operation with no
game-side owner is not listed at all. `req` (steer/requests.py RequestBook.view): `rev` the request slot's last accepted
revision (the baseRevision of a request), `caps` the executed kinds, `menu` the exact actions it may pick by id, `inflight`
the request being executed (stages apart: admitted, attempt, sent, settled, effect), `queued`, `last` the finished ones, and
`withheld` why the menu is empty (no session token, no executor, slot busy, cut to fit). `focus`: one small view per event
of this call (a request's stages, the bans in force when a war or peace began, the goal) so the provider sees the facts
the event is about. Trimming, in order: `focus`, the request history, the long lists, the menu (withheld, never shown
without the context its entries need), then campaign / doctrine / losses."""
import json
from collections import deque

import goalspec
from steer.model import METRICS, SRC_ADV, SRC_SCN, Rule
from steer.normalize import normalize_row

TARGET_AGE = 120.0   # an ascore row older than this no longer makes its village a candidate
LOSS_WINDOW = 300.0  # odead rows counted
NO_ETA = 999.0       # bthreat's eta when no faction is near a win
ALIVE_AGE = 900.0    # a faction with no bthreat row for this long is treated as eliminated
TREND_SNAPS = 5      # snap rows (one per game day) the net-rate trend looks at
FOCUS_MAX = 3        # event views per digest


def _name(ent):
    if not isinstance(ent, dict):
        return None
    return ent.get('p') or ent.get('k')


def _id(ent):
    v = ent.get('id') if isinstance(ent, dict) else None
    return int(v) if isinstance(v, (int, float)) else None


def _sign(v):
    return (v > 0) - (v < 0)


class DigestBuilder:
    def __init__(self, faction, limits, ownership, book=None):
        self.f, self.lim, self.world = faction, limits, ownership
        self.book = book             # steer/requests.py RequestBook, or None (no v3)
        self.g = 0.0
        self.snap, self.snaps = {}, deque(maxlen=TREND_SNAPS)
        self.strat, self.camp, self.dmode = {}, {}, None
        self.eta = {}                # faction -> win ETA (bthreat, public)
        self.orders = {}             # oid -> {act, tgt, ph, n}
        self.cands = {}              # village id -> {name, s, g}; the owner is read live from `world`
        self.deaths = deque()        # game s of own odead rows
        self.goal = {}               # rev, tgt, exp, st, need, qty, prev_qty
        self.rows_seen = 0
        self.seen = {}               # faction -> game s of its last bthreat row
        self.rev = 0                 # last accepted revision of the rules slot
        self.scn = {}                # victim -> until: the scenario's rules (rpon src scn), read only
        self.adv = {}                # victim -> until: the adviser list the game accepted
        self.ids = {}                # (src, victim) -> rule id; the counter never reuses one
        self.next_id = 1
        self.pending_rules = {}      # published rules revision -> the adviser list it asks for
        self.pairs = {}              # peer -> latest visible diplomatic status from dstat

    # ---- feeding
    def observe(self, row):
        """Fold one normalized row in. Returns nothing: events come from EventDetector, which reads the same rows."""
        row = normalize_row(row)
        g = row.get('g')
        if isinstance(g, (int, float)) and not isinstance(g, bool):
            self.g = max(self.g, float(g))
        kind, f = row.get('e'), row.get('f')
        if kind == 'bthreat':
            viewer = row.get('viewer')
            if viewer is not None and viewer != self.f:
                return
            if row.get('pub') is False and f != self.f:
                return
            if isinstance(row.get('eta'), (int, float)) and not isinstance(row.get('eta'), bool) and f:
                self.eta[f] = row['eta']
                self.seen[f] = self.g
            return
        if kind == 'dstat':
            to = row.get('to')
            after = row.get('st1')
            if isinstance(after, str) and after:
                if f == self.f and isinstance(to, str) and to:
                    self.pairs[to] = after
                elif to == self.f and isinstance(f, str) and f:
                    self.pairs[f] = after
        if f != self.f:
            return
        self.rows_seen += 1
        handler = getattr(self, f'_on_{kind}', None)
        if handler:
            handler(row)

    def _on_snap(self, r):
        self.snap = r
        self.snaps.append({k: r.get(k) for k in ('soln', 'watn', 'pcn')})

    def _on_strat(self, r):
        self.strat = r

    def _on_bcamp(self, r):
        if r.get('act') == 'state':
            self.camp = r

    def _on_dmode(self, r):
        self.dmode = r.get('m')

    def _on_order(self, r):
        if isinstance(r.get('oid'), (int, float)):
            self.orders[int(r['oid'])] = {'act': r.get('act'), 'tgt': _name(r.get('tgt')), 'ph': 0, 'n': r.get('n'),
                                          'type': r.get('type')}

    def _on_phase(self, r):
        o = self.orders.get(int(r['oid'])) if isinstance(r.get('oid'), (int, float)) else None
        if o is not None:
            o['ph'] = r.get('to', r.get('ph'))  # `ph` is the phase left, `to` the one entered

    def _on_end(self, r):
        if isinstance(r.get('oid'), (int, float)):
            self.orders.pop(int(r['oid']), None)

    _on_stop = _on_end

    def _on_ascore(self, r):
        vid = _id(r.get('tgt'))
        if vid is not None and isinstance(r.get('s'), (int, float)):
            self.cands[vid] = {'name': _name(r['tgt']), 's': r['s'], 'g': r.get('g', self.g)}

    def _on_odead(self, r):
        self.deaths.append(r.get('g', self.g))

    def _on_rpon(self, r):
        # A manual edit or a replay has no local pending_rules entry.
        if isinstance(r.get('to'), str):
            table = self.adv if r.get('src') == SRC_ADV else self.scn
            table[r['to']] = r.get('until')

    def _on_rpoff(self, r):
        # Earlier rpoff rows omitted src. Only one owner can hold a rule on a given victim.
        src = r.get('src') or (SRC_ADV if r.get('to') in self.adv else SRC_SCN)
        (self.scn if src == SRC_SCN else self.adv).pop(r.get('to'), None)
        self.ids.pop((src, r.get('to')), None)

    def expect_rules(self, rev, rules):
        """A rules update was published as revision `rev`: `rules` (goals-file rule dicts) is the adviser list the game
        takes if it accepts."""
        self.pending_rules[rev] = {r['faction']: r['untilGameS'] for r in rules}

    def _rule_id(self, src, victim):
        if (src, victim) not in self.ids:
            self.ids[(src, victim)] = self.next_id
            self.next_id += 1
        return self.ids[(src, victim)]

    def rules_view(self):
        """The rules block of the digest (see the module docstring). Expired rules drop out here, not only on rpoff."""
        items = [Rule(self._rule_id(src, v), v, u, src) for src, table in ((SRC_SCN, self.scn), (SRC_ADV, self.adv))
                 for v, u in table.items() if u is None or u > self.g]
        alive = sorted(f for f, g in self.seen.items() if f != self.f and self.g - g <= ALIVE_AGE)
        return {'rev': self.rev, 'victims': alive, 'items': [r.view() for r in items], 'max': goalspec.MAX_RULES}

    def _on_gack(self, r):
        tok = r.get('match') if r.get('match') is not None else r.get('tok')
        if tok is not None and self.book is not None and self.book.match is not None and tok != self.book.match:
            return
        rev = r.get('rev')
        if r.get('op') in ('request', 'command'):
            return  # request / command acks belong to RequestBook, never overwrite goal or rules state
        if r.get('op') == 'rules' or (not r.get('op') and rev in self.pending_rules):
            rules = self.pending_rules.pop(rev, None)
            if r.get('status') != 'accepted' or not isinstance(rev, int) or rev < self.rev:
                return
            self.rev = rev
            if rules is not None:
                for victim in set(self.adv) - set(rules):
                    self.ids.pop((SRC_ADV, victim), None)  # a removed rule's id is gone for good
                self.adv = rules
            return
        if r.get('status') != 'accepted' or not isinstance(rev, int):
            return
        exp = r.get('exp')
        self.goal = {'rev': rev, 'tgt': r.get('tgt'), 'exp': exp, 'st': 'accepted'}

    def _on_gfx(self, r):
        gl = self.goal
        if not gl or r.get('rev') != gl.get('rev'):
            return
        gl['st'] = r.get('st')
        if r.get('st') in ('expired', 'invalid'):
            gl['over'] = r['st']  # the game ended the goal: its outcome, not an active goal
        if r.get('st') == 'wait':
            gl['prev_qty'], gl['qty'], gl['need'] = gl.get('qty'), r.get('qty'), r.get('need')

    # ---- reading
    def goal_active(self):
        gl = self.goal
        return bool(gl.get('tgt')) and not gl.get('done') and not gl.get('over') and isinstance(gl.get('exp'), (int, float)) and self.g < gl['exp']

    def goal_progressing(self):
        """Active and not stuck: boosted or leading, or waiting with the missing quantity still shrinking."""
        gl = self.goal
        if not self.goal_active() or gl.get('st') in ('nocand', 'holdend'):
            return False
        if gl.get('st') == 'wait':
            prev, qty = gl.get('prev_qty'), gl.get('qty')
            return isinstance(prev, (int, float)) and isinstance(qty, (int, float)) and qty < prev
        return True

    def goal_view(self):
        gl = self.goal
        return {'tgt': gl.get('tgt'), 'st': gl.get('st'), 'need': gl.get('need'),
                'qty': round(gl['qty']) if isinstance(gl.get('qty'), (int, float)) else None,
                'exp': gl.get('exp'), 'over': gl.get('over'), 'active': self.goal_active(), 'progressing': self.goal_progressing()}

    def metrics(self):
        s = self.snap
        return {'structs': s.get('structs'), 'armies': s.get('armies'), 'sol': s.get('sol'), 'wat': s.get('wat'),
                'win_eta': self.eta.get(self.f)}

    def targets(self):
        """Candidate villages seen in the last TARGET_AGE s with a score above 0 (the goal lead and hold treat a score <= 0
        as vanilla's invalid target): the only ids a goal may name. Best score first."""
        live = [(v['s'], vid, v) for vid, v in self.cands.items()
                if self.g - v['g'] <= TARGET_AGE and self.world.get(vid) != self.f and v['s'] > 0]
        live.sort(key=lambda t: (-t[0], t[1]))
        return [{'id': vid, 'name': v['name'], 's': round(v['s']), 'o': self.world.get(vid)}
                for _, vid, v in live[:self.lim.targets_max]]

    def losses(self):
        while self.deaths and self.g - self.deaths[0] > LOSS_WINDOW:
            self.deaths.popleft()
        return len(self.deaths)

    def ops_view(self):
        """What may be asked in this build. Only operations with a game-side owner appear (docs: CAPABILITIES)."""
        ops = ['noop', 'set', 'clear']
        if self.lim.rules_on:
            ops.append('rules')
        caps = sorted(self.book.caps or ()) if self.book is not None and self.lim.req_on else []
        out = {'ops': ops, 'request': caps}
        if self.book is not None and self.book.cmd_caps:
            out['command'] = sorted(self.book.cmd_caps)
        return out

    def focus(self, events):
        """One small view per event of the call (module docstring), at most FOCUS_MAX. Facts only: no provider text."""
        out = {}
        for e in events:
            view = None
            if e.kind.startswith('req_') and self.book is not None:
                req = self.book.by_rid.get(int(e.subject)) if e.subject.isdigit() else None
                view = req.brief() if req is not None else None
            elif e.kind in ('war', 'peace'):
                view = {'with': e.subject, 'banned': e.subject in self.scn or e.subject in self.adv}
            elif e.kind.startswith('goal_') or e.kind == 'target_invalid':
                view = {'tgt': self.goal.get('tgt'), 'st': self.goal.get('st')}
            if view is not None and len(out) < FOCUS_MAX:
                out[f'{e.kind}:{e.subject}'] = view
        return out

    def build(self, budget, ledger_tail, events=()):
        """The digest dict, trimmed under limits.digest_hard (soft target digest_soft). budget: {left, locked}."""
        s, st, c = self.snap, self.strat, self.camp
        net = {}
        for key, name in (('soln', 'sol'), ('watn', 'wat'), ('pcn', 'pc')):
            vals = [x[key] for x in self.snaps if isinstance(x.get(key), (int, float))]
            net[name] = [round(vals[-1]) if vals else None, _sign(sum(vals) / len(vals)) if vals else 0]
        eta = dict(self.eta)
        d = {'f': self.f, 'g': round(self.g),
             'econ': {k: round(s[k]) for k in ('sol', 'wat', 'pc', 'spi', 'mp', 'au', 'cp', 'cpf', 'structs', 'armies')
                      if isinstance(s.get(k), (int, float))} | {'net': net},
             'posture': {'post': st.get('post'), 'S': round(st['S'] / 1000) if isinstance(st.get('S'), (int, float)) else None,
                         'tgt': _name(st.get('tgt'))},
             'campaign': {k: (round(c[k]) if isinstance(c.get(k), (int, float)) else c.get(k)) for k in ('ph', 'hp')} |
                         {'tgt': _name(c.get('tgt'))} if c else None,
             'threat': {'eta': {k: round(v) for k, v in eta.items()},
                        'leader': min(eta, key=eta.get) if eta and min(eta.values()) < NO_ETA else None},
             'doctrine': None if self.dmode is None else int(self.dmode),
             'missions': [{'a': o['act'], 't': o['tgt'], 'ph': o['ph']} for o in self.orders.values()
                          if o.get('type') == 'Military'][:self.lim.missions_max],
             'targets': self.targets(),
             'losses': self.losses(),
             'goal': self.goal_view(),
             **({'rules': self.rules_view()} if self.lim.rules_on else {}),
             'ops': self.ops_view(),
             **({'req': self.book.view(self.g)} if self.book is not None and self.lim.req_on else {}),
             **({'focus': f} if (f := self.focus(events)) else {}),
             'budget': budget,
             'ledger': ledger_tail}
        return self.fit(d)

    def dialogue_context(self, peer=None):
        """Compact sanitized background summary for dialogue digests (never raw logs or private data)."""
        s, st = self.snap, self.strat
        eta = dict(self.eta)
        ctx = {
            'econ': {k: round(s[k]) for k in ('sol', 'wat', 'pc', 'spi', 'mp', 'au', 'inf', 'structs', 'armies')
                     if isinstance(s.get(k), (int, float))},
            'posture': {'post': st.get('post'), 'tgt': _name(st.get('tgt'))},
            'threat': {'eta': {k: round(v) for k, v in eta.items()},
                       'leader': min(eta, key=eta.get) if eta and min(eta.values()) < NO_ETA else None},
            'losses': self.losses(),
        }
        if peer is not None and peer in self.pairs:
            ctx['pairStatus'] = self.pairs[peer]
        return ctx

    def fit(self, d):
        """Shrink `d` until it serializes under digest_hard: lists first (missions, targets, ledger), then optional
        blocks. Records what was cut in d['cut'] so the reader knows."""
        cut = []
        if size(d) > self.lim.digest_soft:
            if d.pop('focus', None) is not None:
                cut.append('focus')
        if size(d) > self.lim.digest_soft and 'req' in d:
            d['req'] = self.book.view(self.g, trim=1)  # the history of finished requests goes first
            cut.append('req.last')
        order = (('missions', 3), ('targets', 3), ('ledger', 4), ('missions', 0), ('ledger', 2), ('targets', 2))
        for key, n in order:
            if size(d) <= self.lim.digest_soft:
                break
            if len(d[key]) > n:
                d[key] = d[key][:n] if key != 'ledger' else d[key][-n:] if n else []
                cut.append(key)
        if size(d) > self.lim.digest_soft and d.get('req', {}).get('menu'):
            d['req'] = self.book.view(self.g, trim=2)  # essential context for the menu no longer fits: withhold the actions
            cut.append('req.menu')
        for key in ('campaign', 'doctrine', 'losses'):
            if size(d) <= self.lim.digest_hard:
                break
            d.pop(key, None)
            cut.append(key)
        if cut:
            d['cut'] = cut
        return d


def size(d):
    return len(dump(d).encode('utf-8'))


def dump(d):
    return json.dumps(d, separators=(',', ':'), sort_keys=True)


def content_hash(d):
    """Hash of the digest's discrete facts (not clocks, stocks, scores or the ledger): 'no new event, no call' compares
    these, so a heartbeat over an unchanged situation costs nothing."""
    econ, goal = d['econ'], d['goal']
    core = [d['posture']['post'], d['posture']['tgt'], (d.get('campaign') or {}).get('ph'), d['threat']['leader'],
            d.get('doctrine'), len(d['missions']), [t['id'] for t in d['targets']], econ.get('structs'),
            econ.get('armies'), goal['tgt'], goal['st'], goal['active'], goal['progressing'], d['budget']['left'],
            d.get('rules'), d['budget'].get('rleft'), d.get('ops'), d['budget'].get('qleft'),
            [d['req'].get('rev'), (d['req'].get('inflight') or {}).get('st'), [m['id'] for m in d['req']['menu']],
             d['req'].get('queued')] if 'req' in d else None]
    return hash(dump(core))


assert set(METRICS) == {'structs', 'armies', 'sol', 'wat', 'win_eta'}  # metrics() above returns exactly these
