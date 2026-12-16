"""The per-faction digest: a compact JSON object built from the rows that faction's own rules
logged, plus the public `bthreat` numbers. Nothing about another faction's armies or positions reaches it.

Rows read (aireport.parse_lines dicts): snap, strat, bcamp (act state), bthreat, dmode, order, phase, end, stop, ascore,
odead, gack, gfx. Everything else is ignored, so a new row kind cannot change a digest."""
import json
from collections import deque

from steer.model import METRICS

TARGET_AGE = 120.0   # an ascore row older than this no longer makes its village a candidate
LOSS_WINDOW = 300.0  # odead rows counted
NO_ETA = 999.0       # bthreat's eta when no faction is near a win
TREND_SNAPS = 5      # snap rows (one per game day) the net-rate trend looks at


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
    def __init__(self, faction, limits, ownership):
        self.f, self.lim, self.world = faction, limits, ownership
        self.g = 0.0
        self.snap, self.snaps = {}, deque(maxlen=TREND_SNAPS)
        self.strat, self.camp, self.dmode = {}, {}, None
        self.eta = {}                # faction -> win ETA (bthreat, public)
        self.orders = {}             # oid -> {act, tgt, ph, n}
        self.cands = {}              # village id -> {name, s, g}; the owner is read live from `world`
        self.deaths = deque()        # game s of own odead rows
        self.goal = {}               # rev, tgt, exp, st, need, qty, prev_qty
        self.rows_seen = 0

    # ---- feeding
    def observe(self, row):
        """Fold one row in. Returns nothing: events come from EventDetector, which reads the same rows."""
        g = row.get('g')
        if isinstance(g, (int, float)):
            self.g = max(self.g, float(g))
        kind, f = row.get('e'), row.get('f')
        if kind == 'bthreat' and isinstance(row.get('eta'), (int, float)) and f:
            self.eta[f] = row['eta']
            return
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

    def _on_gack(self, r):
        if r.get('status') != 'accepted':
            return
        exp = r.get('exp')
        self.goal = {'rev': r.get('rev'), 'tgt': r.get('tgt'), 'exp': exp, 'st': 'accepted'}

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

    def build(self, budget, ledger_tail):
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
             'budget': budget,
             'ledger': ledger_tail}
        return self.fit(d)

    def fit(self, d):
        """Shrink `d` until it serializes under digest_hard: lists first (missions, targets, ledger), then optional
        blocks. Records what was cut in d['cut'] so the reader knows."""
        cut = []
        order = (('missions', 3), ('targets', 3), ('ledger', 4), ('missions', 0), ('ledger', 2), ('targets', 2))
        for key, n in order:
            if size(d) <= self.lim.digest_soft:
                break
            if len(d[key]) > n:
                d[key] = d[key][:n] if key != 'ledger' else d[key][-n:] if n else []
                cut.append(key)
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
            econ.get('armies'), goal['tgt'], goal['st'], goal['active'], goal['progressing'], d['budget']['left']]
    return hash(dump(core))


assert set(METRICS) == {'structs', 'armies', 'sol', 'wat', 'win_eta'}  # metrics() above returns exactly these
