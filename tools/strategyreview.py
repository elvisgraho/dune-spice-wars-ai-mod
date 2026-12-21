"""Four-player race review of one match session: a pure offline reader of prepared rows (docs/STRATEGY-FEEDBACK.md 2, 3, 6).

Input: the rows of `logdata.prepare` (the stream `mod.py cmd_log` builds), one session at a time. No game decisions, no
log reading: `review` takes rows, `cached_review` adds the content-hash cache. Rules this module keeps:

- Only usable rows (`logdata.usable`) are evidence; the rest are counted as coverage.
- The outcome category and the cut row come from tools/matchoutcome.py only (`classify` / `session_record` / `cut_rows`:
  win, milestone or censored with its reason and flags). Rows after the cut never reach any state or the pair histories.
- AI-off periods (`matchoutcome.ai_off_periods`) never open or extend an episode: a window an AI-off span interrupts ends at
  the span's start, and plan rows of a faction that is off are excluded and counted.
- One pass in file order. A snapshot of all four players (latest observation of each row kind with its age) is taken
  after the last row of a tick whose rows changed something material, so linked rows of one tick resolve first.
- `el / es / elr / kd / rev` (vplan), `eta / d` (bthreat), `fin / fin0` (vheg), `eta / need` (choam) and `d` (cnest) are
  forecasts. They are stored under `forecast`, never as an outcome. Days are `DAY_S` game seconds: that is the timing
  of the pinned build (rules/bkstate.DAY); no row carries a per-build day length, so it is an assumption, recorded.
- Decision view vs retrospective view: `decision_view` keeps a player's own rows and the public ones (`PUBLIC_KINDS`);
  every other player's private rows are retrospective evidence only.
- Feasibility of an episode is `supported`, `blocked` or `unknown`, from raw checks (`_feasibility`). A veto alone is
  not proof and a missing candidate is not proof of no alternative: unobserved checks stay `unknown`.
- Health and strategy stay separate: nothing here sets a finding or an error.
"""
from collections import Counter, defaultdict
import json
import math
from pathlib import Path

import combatreview
import logdata
import matchoutcome
import strategypairs
import strategyagg
import strategypush

REVIEW_VERSION = 6   # bump on any change of what this module returns
# The cache key: this module's version plus the versions of the embedded tools, so a change of
# any tool's content invalidates cached reviews (cached files of another key are ignored).
ANALYZER_VERSION = (
    f'{REVIEW_VERSION}.p{strategypairs.VERSION}.m{matchoutcome.VERSION}'
    f'.u{strategypush.VERSION}.c{combatreview.VERSION}'
)
DAY_S = 30            # game s per game day (rules/bkstate.DAY of the pinned build); assumed, no row states it
H_WIN = 30000         # Hegemony score of a Hegemony win (rules/bkill.H_WIN)
NONE_DAYS = 999       # the rows' "no finish / no estimate" days
SAMPLE_S = 300        # quiet-period snapshot cadence (game s); the race rows themselves come every 60 s
CHAIN_S = 30          # rows of one chain: effects within this many game s of the first
CHAIN_ORDER = {'forced_peace': 0, 'forced_peace_refused': 0, 'truce': 1, 'coalition': 2, 'campaign_phase': 3, 'response_change': 4, 'leader': 5}   # reading order of turning points
PHASES = ('attrition', 'muster', 'go', 'regroup')   # rules/bkstate.PHASE: bcamp `ph`
ACTIVE_PLANS = ('intervene', 'disrupt', 'deny', 'accelerate')
CACHE_DIR = Path(__file__).resolve().parents[1] / 'work' / 'reports' / 'strategy'

# row kind -> (observed fields, forecast fields)
BRIEF = {
    'vplan': (('plan', 'lead', 'rl', 'rs', 'lvl', 'mode', 'rej', 'why', 'need', 'gap', 'fb', 'imm', 'sr', 'lim', 'en', 'hp'),
              ('el', 'es', 'elr', 'kd', 'rev', 'kr', 'sd')),
    'vheg': (('h', 'p', 'tx', 'td', 'tn', 'cn', 'cm', 'sv'), ('fin', 'fin0')),
    'bthreat': (('h', 'r', 'c', 'gov', 'rt'), ('eta', 'd')),
    'choam': (('why', 'sh', 'bp', 'tot', 'open', 'lim', 'sol', 'can'), ('eta', 'need')),
    'chbuy': (('why', 'm', 'n', 'cost', 'sh1', 'bp1', 'can'), ()),
    'cnest': (('lim', 'el', 'hold', 'gov', 'grem', 'n'), ('d',)),
    'camp': (('ph', 'hp', 'P', 'D', 'tid', 'town'), ()),
    'snap': (('inf', 'sol'), ()),
}
# Rows other players can see. bkill.py: the threat table is "public numbers, the same for every AI"; council results are
# public. Everything else (plans, campaign state, market stakes, estimates) is the owner's private reading.
SNAP_KINDS = ('vplan', 'vheg', 'bthreat', 'choam', 'camp', 'cnest')   # the race rows a snapshot carries
PUBLIC_KINDS = {'bthreat': 'bkill.py docstring: threat table, public numbers', 'cnr': 'council result'}
# mechanic -> row kinds that observe it (a mechanic with none of them in the session is listed unobserved)
MECHANICS = {
    'assassination / counterintelligence': ('opsurv', 'opcast', 'opcell', 'opcfail', 'opvan'),
    'research': ('rsteer', 'rsloop'),
    'council ballots': ('cnr', 'cnv', 'cnobj'),
    'market': ('choam', 'chbuy'),
    'Governor estimate': ('cnest',),
    'campaign state': ('bcamp',),
    'diplomacy': ('dsend', 'dans', 'dstat'),
    'raids': ('raid',),
}
# what the rows cannot show, by the evidence spec (docs/STRATEGY-EVIDENCE.md), whatever the row counts say
UNSUPPORTED = ('assassination start / detection / termination as one chain', 'each player\'s own ballot choice (cnv.w is only the winning side)',
               'research start and completion instants', 'tax settlement amounts', 'the resolved scenario and settings')
_REASONS = []


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _reason(code):
    if not _REASONS:
        try:
            _REASONS.extend(json.loads((Path(__file__).with_name('ereason.json')).read_text(encoding='utf-8')))
        except (OSError, ValueError):
            _REASONS.append('?')
    return _REASONS[int(code)] if _num(code) and 0 <= int(code) < len(_REASONS) else f'#{code}'


def _days_s(days):
    return days * DAY_S if _num(days) and days < NONE_DAYS else None


def _evidence(row):
    """A row the review may use: fully parsed and valid (`logdata.usable`), with a game clock and a source line to cite."""
    return logdata.usable(row) and _num(row.get('g')) and row.get('_line') is not None


def _result(rec, usable_after):
    """The review's `result` from matchoutcome's session record (categories win / milestone / censored map one to one).
    faction / route are the record's winner / victory; g / line are the cut row (None without one)."""
    return {'category': rec['category'], 'reason': rec['reason'], 'detail': rec['detail'], 'faction': rec['winner'],
            'route': rec['victory'], 'g': rec['cut_g'], 'line': rec['cut_line'], 'blk': rec['blk'], 'rows_after_cut': usable_after,
            'reward': rec['reward'], 'flags': list(rec['flags']), 'clean': rec['clean'], 'exercise_censored': rec['exercise_censored'],
            'participants': list(rec['participants'])}


def _brief(kind, row):
    obs, fc = BRIEF[kind]
    return {'obs': {k: row[k] for k in obs if k in row}, 'forecast': {k: row[k] for k in fc if k in row}}


def _entity(e):
    return (e.get('id'), e.get('o')) if isinstance(e, dict) else (None, None)


class _Race:
    """The single pass: latest observations, trackers, episodes and the snapshots."""

    def __init__(self):
        self.obs = defaultdict(dict)        # faction -> kind -> {'g','line','obs','forecast'}
        self.pair = {}                      # (actor, other) -> {'st','g','line'} from dstat
        self.camp = {}                      # (faction, target id) -> campaign stats
        self.orders = {}                    # oid -> {'f','g','line','sa','act','town','end'}
        self.ends = {}                      # oid -> (why, g) first end / stop row
        self.episodes, self.open = [], {}   # closed episodes; faction -> open episode
        self.events = []                    # material events (chains are built from them)
        self.timeline, self.dirty = [], []
        self.cost = defaultdict(Counter)
        self.raid = defaultdict(Counter)
        self.blocked = []                   # pdec act blocked rows
        self.peaces = []                    # peace accept rows
        self.force_failed = []              # dsend ForcePeace refused locally (r != 1)
        self.forced = []                    # dsend ForcePeace rows
        self.kinds = Counter()
        self.factions = []
        self.leader = {}                    # 'bkill act leader' rows: g, faction
        self.last_snap = None
        self.h_series = defaultdict(list)   # faction -> [(g, h)]
        self.bp_series = defaultdict(list)
        self.off = defaultdict(list)        # faction -> [(from_g, to_g or None)] AI-off periods (matchoutcome.ai_off_periods)
        self.retreats = defaultdict(list)   # faction -> [g] of retreat rows
        self.excluded = Counter()           # faction -> plan rows ignored because its AI was off

    # ---- observations
    def see(self, kind, f, row, brief=None):
        if f is None:
            return None
        if f not in self.factions and kind in ('vplan', 'vheg', 'bthreat'):
            self.factions.append(f)
        rec = dict(brief or _brief(kind, row), g=row['g'], line=row['_line'])
        self.obs[f][kind] = rec
        return rec

    def flag(self, g, line, kind, material=True, **info):
        if material:
            self.dirty.append(kind)
        self.events.append(dict(info, g=g, line=line, kind=kind))

    def snapshot(self, g, line, why):
        state = {}
        for f in self.factions:
            state[f] = {k: {'age': round(g - v['g'], 2), 'line': v['line'], 'obs': v['obs'], 'forecast': v['forecast']}
                        for k, v in self.obs.get(f, {}).items() if k in SNAP_KINDS}
        self.timeline.append({'g': g, 'line': line, 'why': sorted(set(why)), 'state': state})
        self.last_snap = g

    # ---- episodes
    def _close(self, f, g, line, censored=False, ended='plan_change'):
        ep = self.open.pop(f, None)
        if ep:
            ep.update(g1=g, line1=line, censored=censored, ended=ended)
            self.episodes.append(ep)

    def _is_off(self, f, g):
        return any(a <= g and (b is None or g < b) for a, b in self.off.get(f, ()))

    def _off_start(self, f, lo, hi):
        return min((a for a, _ in self.off.get(f, ()) if lo < a <= hi), default=None)

    def plan(self, row):
        f, g = row['f'], row['g']
        plan, lead = row.get('plan'), row.get('lead')
        ep = self.open.get(f)
        if ep:   # an AI-off span ends the window at its start: what happens while the AI is off is no missed opportunity
            start = self._off_start(f, ep['seen_g'], g)
            if start is not None:
                self._close(f, start, ep['seen_line'], censored=True, ended='ai_off')
        if self._is_off(f, g):
            self.excluded[f] += 1
            return
        now = _brief('vplan', row)
        time, legal = _time_check(plan, now['forecast']), _legal_check(self, f, lead, plan)
        # a window splits on a genuine change in feasibility: the objective, the target, the deadline check or the legal state
        key = (plan, lead, time['result'], legal['result']) if plan in ACTIVE_PLANS or plan == 'lead' else None
        ep = self.open.get(f)
        if ep and ep['key'] != key:
            self._close(f, g, row['_line'])
            ep = None
        if key and not ep:
            ep = self.open[f] = {'faction': f, 'key': key, 'objective': plan, 'target': lead, 'g0': g, 'line0': row['_line'],
                                 'checks': 0, 'seen_g': g, 'seen_line': row['_line'], 'changes': [], 'first': now, 'last': None, 'orders': [], 'blocked': []}
            ep['label'], ep['checks_detail'] = _feasibility(plan, time, legal)
        if ep:
            ep['checks'] += 1
            ep['seen_g'], ep['seen_line'] = g, row['_line']
            prev = ep['last']
            if prev:
                for k in ('need', 'gap', 'fb', 'why', 'mode', 'rej', 'lim'):
                    a, b = prev['obs'].get(k), now['obs'].get(k)
                    if a != b:
                        ep['changes'].append({'g': g, 'line': row['_line'], 'field': k, 'from': a, 'to': b})
            ep['last'] = now
        before = self.obs.get(f, {}).get('vplan')
        if before and (before['obs'].get('plan'), before['obs'].get('lead')) != (plan, lead):
            self.flag(g, row['_line'], 'plan', faction=f, frm=before['obs'].get('plan'), to=plan, lead=lead)
        elif not before and plan in ACTIVE_PLANS:
            self.flag(g, row['_line'], 'plan', faction=f, frm=None, to=plan, lead=lead)

    # ---- the row dispatch
    def feed(self, row):
        e, f, g, line = row.get('e'), row.get('f'), row['g'], row['_line']
        self.kinds[e] += 1
        if e == 'vplan':
            self.plan(row)
            self.see('vplan', f, row)
        elif e == 'vheg':
            self.see('vheg', f, row)
            if _num(row.get('h')):
                self.h_series[f].append((g, row['h']))
        elif e == 'bthreat':
            old = self.obs.get(f, {}).get('bthreat')
            self.see('bthreat', f, row)
            if old and old['obs'].get('rt') != row.get('rt'):
                self.flag(g, line, 'route', faction=f, frm=old['obs'].get('rt'), to=row.get('rt'))
        elif e == 'choam':
            old = self.obs.get(f, {}).get('choam')
            self.see('choam', f, row)
            if _num(row.get('bp')):
                self.bp_series[f].append((g, row['bp']))
            if old and old['obs'].get('sh') != row.get('sh'):  # market trading is material only while a CHOAM finish is forecast
                live = _num(row.get('eta')) and row['eta'] < 99
                self.flag(g, line, 'shares', material=live, faction=f, frm=old['obs'].get('sh'), to=row.get('sh'))
        elif e == 'chbuy':
            self.see('chbuy', f, row)
            if _num(row.get('n')) and row['n'] > 0:
                self.cost[f]['Solari (shares)'] += row.get('cost') if _num(row.get('cost')) else 0
                self.cost[f]['share purchases'] += 1
                live = _num(self.obs.get(f, {}).get('choam', {}).get('forecast', {}).get('eta')) and self.obs[f]['choam']['forecast']['eta'] < 99
                self.flag(g, line, 'purchase', material=live, faction=f, n=row['n'], cost=row.get('cost'))
        elif e == 'cnest':
            self.see('cnest', f, row)
        elif e == 'snap':
            self.see('snap', f, row)
        elif e == 'cnr':
            if _num(row.get('v0')) and row['v0'] > 0:
                self.flag(g, line, 'council', resolution=row.get('r'), winner=row.get('wk'), votes=[row.get('v0'), row.get('v1')])
        elif e == 'bkill' and row.get('act') == 'leader':
            self.leader = {'g': g, 'line': line, 'faction': row.get('tgt')}
            self.flag(g, line, 'leader', faction=row.get('tgt'), by=f)
        elif e == 'bcamp' and row.get('act') == 'state':
            self.campaign(row)
        elif e == 'raid':
            self.raid[f][row.get('act') if row.get('act') != 'refuse' else 'refuse:' + str(row.get('why'))] += 1
        elif e == 'retreat' and row.get('act') == 'retreat':
            self.retreats[f].append(g)
        elif e == 'order':
            self.order(row)
        elif e in ('end', 'stop'):
            self.end(row)
        elif e == 'dstat':
            old = self.pair.get((f, row.get('to')), {}).get('st')
            self.pair[(f, row.get('to'))] = {'st': row.get('st1'), 'g': g, 'line': line}
            if old != row.get('st1'):
                self.flag(g, line, 'pair', faction=f, other=row.get('to'), frm=row.get('st0'), to=row.get('st1'))
        elif e == 'dsend' and row.get('stl') == 'ForcePeace' and row.get('r') != 1 and _num(row.get('r')):
            # refused locally (contract: `r` != 1 means nothing left and nothing was charged): an attempt, never a purchase
            self.force_failed.append({'g': g, 'line': line, 'actor': f, 'to': row.get('to'), 'r': row.get('r'), 'reason': _reason(row.get('r')),
                                      'quote': {c.get('res'): c.get('qty') for c in row.get('cost') or [] if isinstance(c, dict)}})
        elif e == 'dsend' and row.get('stl') == 'ForcePeace':
            cost = {c.get('res'): c.get('qty') for c in row.get('cost') or [] if isinstance(c, dict)}
            for res, qty in cost.items():
                self.cost[f]['Influence' if res == 'Influence' else str(res)] += qty or 0
            self.forced.append({'g': g, 'line': line, 'actor': f, 'to': row.get('to'), 'cost': cost, 'ot': row.get('ot')})
            self.flag(g, line, 'forced_peace', faction=f, other=row.get('to'), cost=cost)
        elif e == 'peace' and row.get('act') == 'accept':
            self.peaces.append({'g': g, 'line': line, 'f': f, 'from': row.get('from'), 'why': row.get('why')})
        elif e == 'pdec' and row.get('act') == 'blocked':
            rec = {'g': g, 'line': line, 'f': f, 'to': row.get('to'), 'r': row.get('r'), 'reason': _reason(row.get('r')),
                   'why': row.get('why')}
            self.blocked.append(rec)
            ep = self.open.get(f)
            if ep and ep['target'] == row.get('to'):
                ep['blocked'].append(rec)

    def campaign(self, row):
        f, g, line = row['f'], row['g'], row['_line']
        tid, town = _entity(row.get('tgt'))
        town = town or (row.get('tf') if row.get('tf') not in (None, '-') else None)  # `tf`: the target base's owner on every row
        if not isinstance(row.get('ph'), (int, float)):
            return
        c = self.camp.setdefault((f, tid), {'faction': f, 'target_id': tid, 'target_owner': town, 'samples': 0,
                                            'phases': Counter(), 'min_hp': None, 'first_g': g, 'last_g': g, 'last_ph': None,
                                            'first_line': line, 'last_line': line, 'P': None, 'D': None, 'ph_first_g': {}, 'series': []})
        ph = int(row['ph'])
        hp = row.get('hp')
        self.see('camp', f, row, {'obs': {'ph': ph, 'hp': hp, 'P': row.get('P'), 'D': row.get('D'), 'tid': tid, 'town': town},
                                  'forecast': {}})
        c['samples'] += 1
        c['last_md'] = {k: row.get(k) for k in ('M', 'D', 'Larm')}
        c['series'].append((g, ph, hp))
        c['phases'][ph] += 1
        c['last_g'], c['last_line'] = g, line
        c['ph_first_g'].setdefault(ph, {'g': g, 'line': line})
        if _num(hp) and (c['min_hp'] is None or hp < c['min_hp']):
            c['min_hp'] = hp
        if c['P'] is None:
            c['P'], c['D'] = row.get('P'), row.get('D')
        if c['last_ph'] is not None and c['last_ph'] != ph:
            self.flag(g, line, 'campaign', faction=f, frm=c['last_ph'], to=ph, target=town, hp=hp)
        c['last_ph'] = ph

    def order(self, row):
        if not str(row.get('type', '')).startswith('Military') or row.get('act') not in ('ArmySiege', 'ArmyFight'):
            return
        tid, town = _entity(row.get('tgt'))
        oid = row.get('oid')
        if oid in self.orders:
            return
        rec = {'f': row['f'], 'g': row['g'], 'line': row['_line'], 'sa': row.get('sa'), 'act': row['act'], 'town': town,
               'oid': oid}
        self.orders[oid] = rec
        ep = self.open.get(row['f'])
        if ep and town is not None and town == ep['target']:
            ep['orders'].append(rec)

    def end(self, row):
        oid = row.get('oid')
        if oid is None or oid in self.ends:
            return
        why = row.get('why')
        self.ends[oid] = (why, row['g'], row['_line'])
        if oid not in self.orders and str(row.get('type', '')).startswith('Military') and row.get('act') in ('ArmySiege', 'ArmyFight'):
            # an order that began before the rows we hold, or whose `order` row was not usable: its end still counts
            tid, town = _entity(row.get('tgt'))
            self.orders[oid] = {'f': row['f'], 'g': None, 'line': None, 'sa': row.get('sa'), 'act': row['act'], 'town': town,
                                'oid': oid}
            ep = self.open.get(row['f'])
            if ep and town is not None and town == ep['target']:
                ep['orders'].append(self.orders[oid])
        if why == 'Cancel' and oid in self.orders:
            self.cost[self.orders[oid]['f']]['orders cancelled (any target)'] += 1

    def tick_end(self, g, line):
        due = self.last_snap is None or g - self.last_snap >= SAMPLE_S
        if self.dirty or due:
            self.snapshot(g, line, self.dirty or ['sample'])
        self.dirty = []


def _fmt_g(g):
    return f'g{g:.0f}' if _num(g) else 'g?'


def _pair_state(race, a, b):
    return race.pair.get((a, b), {}).get('st')


UNOBSERVED = 'not observed in the rows'


def _time_check(objective, fc):
    """Deadline against setup: forecast kill days vs the leader's real finish days. Both are forecasts. Only an
    `intervene` is a kill; `disrupt` exists because a kill cannot beat the finish, so no time check applies."""
    kd, elr = fc.get('kd'), fc.get('elr')
    if objective != 'intervene':
        return {'result': 'unknown', 'basis': 'no kill forecast applies to this objective'}
    if _num(kd) and _num(elr) and kd < NONE_DAYS and elr < NONE_DAYS:
        return {'result': 'pass' if kd <= elr else 'fail', 'basis': f'forecast kill {kd:g} d vs leader finish {elr:g} d (both forecasts)'}
    return {'result': 'unknown', 'basis': 'no kill or finish forecast on the row'}


def _legal_check(race, faction, target, objective):
    if target is None or objective not in ('intervene', 'disrupt'):
        return {'result': 'unknown', 'basis': 'no war needed or no target'}
    if _pair_state(race, faction, target) == 'Peace':
        return {'result': 'fail', 'basis': 'at peace (dstat)'}
    return {'result': 'pass', 'basis': 'war observed (dstat)' if (faction, target) in race.pair else
            'assumed war: no status change seen yet, the start status is not logged', 'assumed': (faction, target) not in race.pair}


def _feasibility(objective, time, legal):
    """supported / blocked / unknown from the checks made when the window opened. A failed check blocks; supported
    needs every check that applies to pass; anything not observed stays unknown (never a proof either way)."""
    checks = {'time': time, 'legal': legal}
    for name in ('affordability after reserves', 'travel and setup time', 'information', 'commitments'):
        checks[name] = {'result': 'unknown', 'basis': UNOBSERVED}
    need = ('legal',) if objective == 'disrupt' else ('time', 'legal')
    if 'fail' in {c['result'] for c in checks.values()}:
        return 'blocked', checks
    return ('supported' if objective in ('intervene', 'disrupt') and all(checks[c]['result'] == 'pass' for c in need)
            else 'unknown'), checks


def _campaign_effect(race, ep, earliest):
    """What the actor's campaign vs the episode target showed inside the episode's own span (observed rows only). The
    actor's first window against a target also takes the campaign samples that precede its first plan row (the plan
    rows come every 60 s, the campaign may already stand)."""
    lo = float('-inf') if ep['g0'] == earliest.get((ep['faction'], ep['target'])) else ep['g0']
    out = {'samples': 0, 'max_phase': None, 'min_hp': None, 'first_phase_g': {}}
    for (f, tid), c in race.camp.items():
        if f != ep['faction'] or c['target_owner'] != ep['target']:
            continue
        for g, ph, hp in c['series']:
            if g < lo or g > ep['g1'] or (g == ep['g1'] and not ep['censored']):   # a boundary sample belongs to the later window
                continue
            out['samples'] += 1
            out['max_phase'] = ph if out['max_phase'] is None else max(out['max_phase'], ph)
            if _num(hp) and (out['min_hp'] is None or hp < out['min_hp']):
                out['min_hp'] = hp
            out['first_phase_g'].setdefault(ph, g)
    return out


def _phase_name(ph):
    return PHASES[ph] if ph is not None and 0 <= ph < len(PHASES) else str(ph)


def _stall_stage(ep, race):
    """Earliest observed break of an intervention: recognition, choice, funding, mobilization, execution, conversion,
    reassessment. Only stages the rows can show are judged; funding and reassessment stay unobserved. A window cut by
    the milestone is partial follow-up: its last stage stays `unknown`, never a verdict."""
    eff = ep['effect']
    if ep['objective'] not in ('intervene', 'disrupt'):
        return None
    if eff['samples'] == 0:
        n = len(ep['orders'])
        orders = f'{n} siege orders by this actor on this target in the window' if n else 'no siege order by this actor on this target in the window'
        if not race.camp:   # no bcamp row anywhere: the log cannot show a campaign, so "never ordered" is not established
            return {'stage': 'mobilization', 'status': 'unknown',
                    'basis': f'no campaign state rows (bcamp) anywhere in this log, so "never ordered" cannot be told from "not logged"; {orders}'}
        return {'stage': 'mobilization', 'status': 'unknown',
                'basis': f'the log has campaign state rows (bcamp) for other actors or targets but none for this actor and target in the window: '
                         f'no campaign was observed against it; {orders}'}
    if eff['max_phase'] == 0:
        return {'stage': 'mobilization', 'status': 'supported',
                'basis': f'all {eff["samples"]} campaign samples in attrition (phase 0), target life min {eff["min_hp"]:g}%'}
    if eff['max_phase'] == 1:
        return {'stage': 'execution', 'status': 'supported', 'basis': f'mustered ({eff["samples"]} samples) but no go observed, target life min {eff["min_hp"]:g}%'}
    return {'stage': 'conversion', 'status': 'unknown',
            'basis': f'campaign reached {_phase_name(eff["max_phase"])}, lowest target life {eff["min_hp"]:g}%; base kill not observed'}


def _finish_episodes(race, last_g, last_line):
    for f in list(race.open):
        race._close(f, last_g, last_line, censored=True, ended='cut')
    out = []
    earliest = {}
    for ep in race.episodes:
        k = (ep['faction'], ep['target'])
        earliest[k] = min(ep['g0'], earliest.get(k, ep['g0']))
    for ep in race.episodes:
        ep['effect'] = _campaign_effect(race, ep, earliest)
        ep['stall'] = _stall_stage(ep, race)
        launches = [o for o in ep['orders']]
        ends = Counter(race.ends[o['oid']][0] if o['oid'] in race.ends else 'open' for o in launches)
        ep['launched'] = len(launches)
        ep['order_ends'] = dict(ends)
        ep['followup'] = ('partial (the AI was switched off)' if ep['ended'] == 'ai_off' else
                          'partial (cut at the match milestone or log end)' if ep['censored'] else 'complete (plan changed)')
        ep.pop('key')
        ep.pop('seen_g')
        ep.pop('seen_line')
        out.append(ep)
    return out


def decision_view(entry, faction):
    """The snapshot as `faction` could read it: its own rows plus the public kinds of the others (PUBLIC_KINDS). The
    retrospective view is `entry['state']` itself."""
    view = {}
    for f, kinds in entry['state'].items():
        view[f] = kinds if f == faction else {k: v for k, v in kinds.items() if k in PUBLIC_KINDS}
    return view


def _latest_h(race, f, g):
    series = [x for x in race.h_series.get(f, []) if x[0] <= g]
    return series[-1] if series else None


def _faction_line(race, f, final_g, episodes, outcome):
    obs = race.obs.get(f, {})
    thr, heg, ch = obs.get('bthreat'), obs.get('vheg'), obs.get('choam')
    mine = [ep for ep in episodes if ep['faction'] == f]
    eps = [ep for ep in mine if ep['objective'] != 'lead']
    against = [ep for ep in episodes if ep['target'] == f and ep['objective'] in ('intervene', 'disrupt')]
    raids = race.raid.get(f, Counter())
    attacks = [o for o in race.orders.values() if o['f'] == f]
    d = {'faction': f, 'is_milestone_holder': outcome['faction'] == f}
    # intended finish
    route, days = (thr['obs'].get('rt'), thr['forecast'].get('d')) if thr else (None, None)
    finish = {'route': route if route and route != 'none' else None, 'forecast_days': days if _num(days) and days < NONE_DAYS else None}
    if heg:
        finish['h'] = heg['obs'].get('h')
        finish['of'] = H_WIN
        finish['age_s'] = round(final_g - heg['g'], 1)
        fin = heg['forecast'].get('fin')
        finish['heg_forecast_g'] = (heg['g'] + _days_s(fin)) if _days_s(fin) is not None else None
        finish['forecast_basis_line'] = heg['line']
    if ch:
        finish['choam'] = {k: ch['obs'].get(k) for k in ('sh', 'bp', 'tot', 'lim')}
        finish['choam']['eta_days'] = ch['forecast'].get('eta')
    eta = ch['forecast'].get('eta') if ch else None
    finish['forecast_finish_g'] = (finish.get('heg_forecast_g') if route == 'heg'
                                   else ch['g'] + eta * DAY_S if route == 'choam' and _num(eta) and eta < 99 else None)
    d['finish'] = finish
    # limiting resource
    lim = [x for x in ((ch['obs'].get('lim') if ch and route == 'choam' else None),
                       obs.get('vplan', {}).get('obs', {}).get('lim')) if x and x != '-']
    d['limit'] = lim[0] if lim else None
    # plan and obstacle
    plan = obs.get('vplan')
    d['plan'] = {'plan': plan['obs'].get('plan'), 'lead': plan['obs'].get('lead')} if plan else None
    obstacle = None
    own = {'samples': sum(ep['effect']['samples'] for ep in eps),
           'max_phase': max((ep['effect']['max_phase'] for ep in eps if ep['effect']['max_phase'] is not None), default=None),
           'min_hp': min((ep['effect']['min_hp'] for ep in eps if ep['effect']['min_hp'] is not None), default=None)}
    d['campaign'] = own
    own_stall = _stall_stage({'effect': own, 'objective': 'intervene', 'orders': [o for ep in eps for o in ep['orders']]}, race) if eps else None
    if own_stall:
        obstacle = {'kind': 'own intervention stalled', **own_stall}
    elif against:
        obstacle = {'kind': 'opposed by', 'rivals': sorted({ep['faction'] for ep in against}),
                    'basis': f'{len({ep["faction"] for ep in against})} rivals planned {against[0]["objective"]} against it'}
    d['obstacle'] = obstacle
    d['rivals_against'] = sorted({ep['faction'] for ep in against})
    d['episodes'] = [{'objective': ep['objective'], 'target': ep['target'], 'g0': ep['g0'], 'g1': ep['g1'], 'checks': ep['checks'],
                      'feasibility': ep['label'], 'launched': ep['launched'], 'order_ends': ep['order_ends'],
                      'max_phase': ep['effect']['max_phase'], 'min_hp': ep['effect']['min_hp']} for ep in mine]
    d['attack_orders'] = len(attacks)
    d['attack_sources'] = dict(Counter(str(o['sa'] or o['act']) for o in attacks))
    d['never_attacked'] = not attacks and not raids.get('start')
    d['raids'] = {'starts': raids.get('start', 0), 'refusals': sum(v for k, v in raids.items() if k.startswith('refuse:')),
                  'refusal_reasons': {k[7:]: v for k, v in raids.most_common() if k.startswith('refuse:')}}
    d['cost'] = dict(race.cost.get(f, {}))
    d['evidence_lines'] = {k: obs[k]['line'] for k in ('vheg', 'bthreat', 'vplan', 'camp', 'choam') if k in obs}
    lead = next((ep for ep in mine if ep['objective'] == 'lead'), None)
    if lead:
        a, b = _latest_h(race, f, lead['g0']), _latest_h(race, f, final_g)
        d['lead'] = {'since_g': lead['g0'], 'h_then': a[1] if a else None, 'h_now': b[1] if b else None}
    return d


def _next_observed(race, f, outcome, d):
    """The first observed result after the faction's last review that settles its own finish or its intervention."""
    if outcome['faction'] == f and outcome['category'] != 'censored':
        fg = d['finish'].get('heg_forecast_g') if outcome['route'] == 'Hegemony' else None
        fc = f'; last vheg forecast {_fmt_g(fg)}, {outcome["g"] - fg:+.0f} s' if _num(fg) and _num(outcome['g']) else ''
        return {'what': f'{outcome["route"]} {"milestone (blocked)" if outcome["blk"] == 1 else "win"} at {_fmt_g(outcome["g"])}{fc}',
                'line': outcome['line']}
    why = _binding(race, f, outcome)
    if why:
        return {'what': why, 'line': None}
    return {'what': 'no campaign of this faction against the match leader was sampled; nothing settles its plan before the cut', 'line': None}


def _binding(race, f, outcome):
    """The binding obstacle of f's campaign against the faction that holds the milestone, from the campaign rows alone: base life left
    against the time the leader left, the members on the target, retreat rows in the go window. None without such a campaign."""
    lead = outcome.get('faction')
    if outcome['category'] == 'censored' or not lead or lead == f or not _num(outcome.get('g')):
        return None
    mine = [c for (cf, _), c in race.camp.items() if cf == f and c['target_owner'] == lead]
    if not mine:
        return None
    c = max(mine, key=lambda x: x['samples'])
    last_g, last_ph, hp = c['series'][-1]
    top = max(c['phases'])
    left = outcome['g'] - last_g
    members = {cf: x for (cf, tid), x in race.camp.items() if tid == c['target_id']}
    in_go = sorted(m for m, x in members.items() if x['last_ph'] is not None and x['last_ph'] >= 2)
    base = f'{c["samples"]} samples'
    if top < 2:
        what = ('attrition only (no muster reached)' if top == 0 else 'mustered, no go reached')
        return (f'binding: {what}; {base} on the {lead} base, life min {c["min_hp"]:g}%; the leader\'s milestone came {left:.0f} s after the last sample; '
                f'members in go {len(in_go)}/{len(members)}')
    go = c['ph_first_g'][2]['g']
    hp0 = next((h for g, ph, h in c['series'] if ph >= 2 and _num(h)), None)
    rate = (hp0 - hp) / (last_g - go) if _num(hp0) and _num(hp) and last_g > go else None
    need = hp / rate if rate and rate > 0 and _num(hp) else None
    rr = [g for m in members for g in race.retreats.get(m, ()) if go <= g <= outcome['g']]
    md = '; '.join(f'{m} M {x["last_md"]["M"]:.3g} vs D {x["last_md"]["D"]:.3g}' for m, x in sorted(members.items())
                   if x.get('last_md') and _num(x['last_md'].get('M')) and _num(x['last_md'].get('D')))
    kill = (f'life fell {hp0:g} -> {hp:g}% in {last_g - go:.0f} s of go ({rate:.3f} pt/s), ~{need:.0f} s more at that rate' if need is not None
            else f'life {hp:g}% at the last sample, no fall measured in go')
    return (f'binding: {"time" if need is None or need > left else "none shown (life would fall in time)"}; go from {_fmt_g(go)}, {kill}, against {left:.0f} s '
            f'from the last sample to the leader\'s milestone; members in go at their last sample {len(in_go)}/{len(members)} (last phases: {", ".join(f"{m} {_phase_name(x['last_ph'])}" for m, x in sorted(members.items()))}); '
            f'retreat rows by members in the go window {len(rr)}; last muster vs base defense: {md or "not logged"}')


def _pair_change(pairs, category, actor, target, g, tol=1.0):
    """The strategypairs change of `category` by `actor` on `target` at g (the pair histories' own attribution), else None."""
    for c in pairs['changes']:
        if c['category'] == category and c['actor'] == actor and c['target'] == target and abs(c['g'] - g) <= tol:
            return c
    return None


def _truce_context(race, episodes, c):
    """Why a voluntary truce is a turning point: it ended a war between the pair while one of them had an active plan against
    the other or a campaign on the other's base stood. Else None (a truce nobody was fighting over is not one)."""
    pair = {c['actor'], c['target']}
    for ep in episodes:
        if ep['objective'] in ACTIVE_PLANS and {ep['faction'], ep['target']} == pair and ep['g0'] - CHAIN_S <= c['g'] <= ep['g1'] + CHAIN_S:
            return f'{ep["faction"]} had {ep["objective"]} vs {ep["target"]} ({_fmt_g(ep["g0"])}-{_fmt_g(ep["g1"])})'
    for (f, _), cp in race.camp.items():
        if {f, cp['target_owner']} == pair and cp['first_g'] <= c['g'] <= cp['last_g'] + CHAIN_S:
            return f'{f} campaign on a {cp["target_owner"]} base ({_fmt_g(cp["first_g"])}-{_fmt_g(cp["last_g"])})'
    return None


def _chains(race, outcome, pairs, episodes):
    """Turning-point chains over the whole match: events of one cause within CHAIN_S s are one chain, reported once. A forced
    peace is ONE chain: the review's linked effects (pair / plan changes, cancelled orders, refused wars) plus the pair
    history's own reading of the same change (who paid, the bar). A forced peace only the pair history saw is a chain too."""
    chains = []
    matched = set()
    for fp in race.forced:
        near = [e for e in race.events if e['kind'] in ('pair', 'plan') and 0 <= e['g'] - fp['g'] <= CHAIN_S and e.get('faction') in (fp['actor'], fp['to'])]
        cancelled = [(oid, race.ends[oid]) for oid, o in race.orders.items()
                     if oid in race.ends and race.ends[oid][0] == 'Cancel' and race.ends[oid][1] is not None
                     and abs(race.ends[oid][1] - fp['g']) <= 1 and o['f'] == fp['to'] and o['town'] == fp['actor']]
        grace = [b for b in race.blocked if 0 <= b['g'] - fp['g'] <= CHAIN_S and b['f'] == fp['to'] and b['to'] == fp['actor']]
        lines = sorted({fp['line']} | {x['line'] for x in near} | {r[2] for _, r in cancelled} | {b['line'] for b in grace})
        after = (outcome['g'] - fp['g']) if outcome['category'] != 'censored' and _num(outcome['g']) and 0 <= outcome['g'] - fp['g'] <= 120 else None
        pc = _pair_change(pairs, 'forced_peace', fp['actor'], fp['to'], fp['g'])
        extra = []
        if pc:
            matched.add(pc['id'])
            lines = sorted(set(lines) | {pc['line']})
            extra = [x for x in (strategypairs._bar(pc),) if x] + [f'AMBIGUOUS: {" / ".join(pc["ambiguity"])}'] * bool(pc['ambiguity'])
        ccs = [c for (cf, _), c in race.camp.items() if cf == fp['to'] and c['target_owner'] == fp['actor']]
        ph = max(([x for x in c['series'] if x[0] <= fp['g']] for c in ccs), key=len, default=[])
        charged = {fp['actor']: ', '.join(f'{q} {r}' for r, q in fp['cost'].items()) or 'cost not logged',
                   fp['to']: f'{len(cancelled)} order(s) cancelled, {len(grace)} war refusal(s)'
                             + (f', its campaign on {fp["actor"]} was at {_phase_name(ph[-1][1])} (base life {ph[-1][2]}%)' if ph else '')}
        chains.append({'kind': 'forced_peace', 'g': fp['g'], 'actor': fp['actor'], 'affected': fp['to'], 'cost': fp['cost'], 'charged': charged,
                       'observed': [f'{fp["actor"]} bought ForcePeace on {fp["to"]} ({", ".join(f"{q} {r}" for r, q in fp["cost"].items())})',
                                    f'charged: {fp["actor"]} paid {charged[fp["actor"]]}; {fp["to"]} lost {charged[fp["to"]]}']
                                   + [f'{len(cancelled)} order(s) of {fp["to"]} against {fp["actor"]} cancelled in that tick'] * bool(cancelled)
                                   + [f'{b["f"]} war on {b["to"]} refused: {b["reason"]}' for b in grace] + extra
                                   + ([f'milestone {after:.0f} s later (association, not a measured effect)'] if after is not None else []),
                       'evidence_lines': lines})
    for x in race.force_failed:   # an attempt the engine refused: no purchase, no status change, nothing charged
        ccs = [c for (cf, _), c in race.camp.items() if cf == x['to'] and c['target_owner'] == x['actor']]
        ph = max(([y for y in c['series'] if y[0] <= x['g']] for c in ccs), key=len, default=[])
        chains.append({'kind': 'forced_peace_refused', 'g': x['g'], 'actor': x['actor'], 'affected': x['to'], 'cost': None,
                       'charged': {x['actor']: 'nothing (refused locally)'},
                       'observed': [f'{x["actor"]} tried ForcePeace on {x["to"]} (quote {", ".join(f"{q} {r}" for r, q in x["quote"].items()) or "unlogged"}); '
                                    f'refused locally: {x["reason"]}; no status change, nothing charged; the war stayed on'
                                    + (f'; {x["to"]}\'s campaign on {x["actor"]} was at {_phase_name(ph[-1][1])} (base life {ph[-1][2]}%)' if ph else '')],
                       'evidence_lines': [x['line']]})
    for c in pairs['changes']:
        if c['category'] == 'forced_peace' and c['id'] not in matched:   # no dsend ForcePeace row: the pair history alone saw it
            paid = '; '.join(f'{f} gave {strategypairs._res(v)}' for f, v in c['paid'].items() if v is not None) or 'payer unobserved'
            chains.append({'kind': 'forced_peace', 'g': c['g'], 'actor': c['actor'], 'affected': c['target'], 'cost': None,
                           'observed': [f'{c["actor"]} forced peace on {c["target"]} ({paid})'] + [x for x in (strategypairs._bar(c),) if x],
                           'evidence_lines': [c['line']]})
    for c in pairs['changes']:
        if c['category'] == 'voluntary_deal':
            why = _truce_context(race, episodes, c)
            if why:
                paid = '; '.join(f'{f} gave {strategypairs._res(v)}' for f, v in c['paid'].items() if v is not None)
                chains.append({'kind': 'truce', 'g': c['g'], 'actor': c['actor'], 'affected': c['target'], 'cost': None,
                               'observed': [f'voluntary truce, offered by {c["actor"]} accepted by {c["target"]}, while {why}']
                                           + [x for x in (paid, strategypairs._bar(c)) if x],
                               'evidence_lines': [c['line']]})
    plans = [e for e in race.events if e['kind'] == 'plan' and e['to'] in ('intervene', 'disrupt', 'accelerate', 'deny')]
    if plans:
        first = plans[0]
        group = [e for e in plans if e['g'] - first['g'] <= CHAIN_S and e['lead'] == first['lead']]
        peaces = [p for p in race.peaces if abs(p['g'] - first['g']) <= 60]
        if len({e['faction'] for e in group}) >= 2:
            chains.append({'kind': 'coalition', 'g': min([first['g']] + [p['g'] for p in peaces]), 'actor': sorted({e['faction'] for e in group}), 'affected': first['lead'],
                           'observed': [f'{len({e["faction"] for e in group})} players moved to {first["to"]} against {first["lead"]}']
                                       + ([f'{len(peaces)} peace accepts (why {peaces[0]["why"]}) within 60 s'] if peaces else []),
                           'evidence_lines': sorted({e['line'] for e in group} | {p['line'] for p in peaces})})
    for e in race.events:
        if e['kind'] == 'plan' and e['frm'] in ('intervene',) and e['to'] in ('disrupt', 'none', 'accelerate'):
            chains.append({'kind': 'response_change', 'g': e['g'], 'actor': e['faction'], 'affected': e['lead'],
                           'observed': [f'{e["faction"]} {e["frm"]} -> {e["to"]}'], 'evidence_lines': [e['line']]})
            break
    camp = [e for e in race.events if e['kind'] == 'campaign' and e['to'] > e['frm']]
    if camp:
        e = camp[0]
        chains.append({'kind': 'campaign_phase', 'g': e['g'], 'actor': e['faction'], 'affected': e['target'],
                       'observed': [f'{e["faction"]} campaign {_phase_name(e["frm"])} -> {_phase_name(e["to"])}, target life {e["hp"]}%'],
                       'evidence_lines': [e['line']]})
    lead = [e for e in race.events if e['kind'] == 'leader']
    if lead:
        e = lead[0]
        chains.append({'kind': 'leader', 'g': e['g'], 'actor': e['by'], 'affected': e['faction'],
                       'observed': [f'{e["faction"]} confirmed as consensus leader (bkill act leader)'], 'evidence_lines': [e['line']]})
    chains.sort(key=lambda c: (CHAIN_ORDER[c['kind']], c['g']))
    return chains


def _campaigns(race):
    """One entry per attacked base, not per participant: a shared battle counts once, with each participant's own samples."""
    out = {}
    for (f, tid), c in race.camp.items():
        b = out.setdefault(tid, {'target_id': tid, 'owner': c['target_owner'], 'participants': {}, 'min_hp': None, 'max_phase': None,
                                 'first_g': c['first_g'], 'last_g': c['last_g']})
        b['participants'][f] = {'samples': c['samples'], 'phases': {_phase_name(k): v for k, v in sorted(c['phases'].items())},
                                'first_line': c['first_line'], 'last_line': c['last_line'], 'P': c['P'], 'D': c['D']}
        if c['min_hp'] is not None:
            b['min_hp'] = c['min_hp'] if b['min_hp'] is None else min(b['min_hp'], c['min_hp'])
        top = max(c['phases']) if c['phases'] else None
        if top is not None:
            b['max_phase'] = top if b['max_phase'] is None else max(b['max_phase'], top)
        b['first_g'], b['last_g'] = min(b['first_g'], c['first_g']), max(b['last_g'], c['last_g'])
    return list(out.values())


def _pending(race, final_g, outcome):
    out = []
    for f in race.factions:
        obs = race.obs.get(f, {})
        heg, ch, ce = obs.get('vheg'), obs.get('choam'), obs.get('cnest')
        if heg and _days_s(heg['forecast'].get('fin')) is not None:
            against = sorted({ep['faction'] for ep in race.episodes + list(race.open.values())
                              if ep['target'] == f and ep['objective'] in ('intervene', 'disrupt')})
            out.append({'event': 'hegemony finish', 'certainty': 'forecast', 'beneficiary': f, 'affected': [x for x in race.factions if x != f],
                        'deadline_g': heg['g'] + _days_s(heg['forecast']['fin']), 'prerequisites': {'tax_payable_in_days': heg['obs'].get('td'),
                        'captures_counted': heg['obs'].get('cn')}, 'committed': against, 'current_blocker': 'none observed' if not against
                        else f'{len(against)} rival plan(s) against it', 'evidence_line': heg['line'],
                        'next_observation': 'next vheg row (every 60 s)'})
        if ch and _num(ch['forecast'].get('eta')) and ch['forecast']['eta'] < 99:
            out.append({'event': 'CHOAM majority', 'certainty': 'forecast', 'beneficiary': f, 'limit': ch['obs'].get('lim'),
                        'deadline_g': ch['g'] + ch['forecast']['eta'] * DAY_S, 'evidence_line': ch['line']})
        if ce and _num(ce['forecast'].get('d')) and ce['forecast']['d'] > 0:
            out.append({'event': 'Governor election', 'certainty': 'forecast', 'beneficiary': f, 'limit': ce['obs'].get('lim'),
                        'deadline_g': ce['g'] + ce['forecast']['d'] / 100 * DAY_S, 'evidence_line': ce['line']})
    return out


def _questions(race, episodes, outcome, faction_lines):
    q = {}
    # 1 Can the plan finish? forecast vs first commitment, arrival, sustained effect
    q1 = []
    for ep in episodes:
        if ep['objective'] not in ('intervene', 'disrupt'):
            continue
        fc = ep['first']['forecast']
        first_order = min((o['g'] for o in ep['orders'] if o['g'] is not None), default=None)
        phases = ep['effect']['first_phase_g']
        q1.append({'actor': ep['faction'], 'target': ep['target'], 'objective': ep['objective'], 'g0': ep['g0'], 'g1': ep['g1'],
                   'forecast_kill_days': fc.get('kd'), 'forecast_leader_finish_days': fc.get('elr'),
                   'first_order_g': first_order, 'first_muster_g': phases.get(1),
                   'first_go_g': phases.get(2), 'max_phase': ep['effect']['max_phase'], 'min_target_life': ep['effect']['min_hp'],
                   'stall': ep['stall'], 'feasibility': ep['label']})
    q['can_the_plan_finish'] = q1
    # 2 Did the leader convert its advantage? lead window to the milestone
    q2 = []
    for ep in episodes:
        if ep['objective'] != 'lead':
            continue
        start = _latest_h(race, ep['faction'], ep['g0'])
        end = _latest_h(race, ep['faction'], ep['g1'])
        q2.append({'actor': ep['faction'], 'lead_since_g': ep['g0'], 'h_at_lead': start[1] if start else None,
                   'h_at_cut': end[1] if end else None, 'checks': ep['checks'],
                   'imminent_flag': ep['last']['obs'].get('imm') if ep['last'] else None,
                   'milestone': outcome['g'] if outcome['faction'] == ep['faction'] else None,
                   'denied_or_obligations': 'unknown: no row shows a denied finish'})
    q['converted_advantage'] = q2
    # 3 Who profited? route deltas of all four over the intervention window against the costs paid
    starts = [ep['g0'] for ep in episodes if ep['objective'] in ('intervene', 'disrupt')]
    t0 = min(starts) if starts else None
    q3 = []
    if t0 is not None:
        for f in race.factions:
            a, b = _latest_h(race, f, t0), (race.h_series[f][-1] if race.h_series.get(f) else None)
            bp = race.bp_series.get(f) or []
            bpa = [x for x in bp if x[0] <= t0]
            q3.append({'faction': f, 'window_g': [t0, b[0] if b else None], 'hegemony_start': a[1] if a else None,
                       'hegemony_end': b[1] if b else None, 'choam_bp_start': bpa[-1][1] if bpa else None,
                       'choam_bp_end': bp[-1][1] if bp else None, 'paid': dict(race.cost.get(f, {}))})
    q['who_profited'] = q3
    return q


def _scenario_text(launch):
    """The scenario the launch record names (the same reading as pilotcheck: `scenario_name`); the rows themselves never carry it."""
    name = (launch or {}).get('scenario_name')
    if name:
        return f'{name} (from the launch record; the rows do not carry it, so forced exercises such as KILL_DAYS_DIV are visible only there)'
    return 'unknown: no bound launch record and the rows do not carry the resolved scenario (forced exercises such as KILL_DAYS_DIV are not visible)'


def _coverage(usable, session_rows, outcome, race, cut_rows, ai_off, launch=None):
    dropped = Counter()
    for r in session_rows:
        if not logdata.usable(r):
            dropped['failed' if r.get('_parse') == 'failed' else 'salvaged' if r.get('_parse') == 'salvaged' else 'invalid'] += 1
        elif not _evidence(r):
            dropped['no game clock or source line'] += 1
    kinds = Counter(r.get('e') for r in cut_rows)
    present = {m: sum(kinds.get(k, 0) for k in ks) for m, ks in MECHANICS.items()}
    gs = [r['g'] for r in cut_rows if _num(r.get('g'))]
    long_off = [p for p in ai_off if p[2] is None or p[2] - p[1] > matchoutcome.AI_OFF_SETUP_S]
    return {'rows': len(session_rows), 'usable': len(usable), 'rows_in_review': len(cut_rows), 'dropped': dict(dropped), 'rows_after_cut': outcome['rows_after_cut'],
            'first_g': min(gs) if gs else None, 'last_g': max(gs) if gs else None, 'factions': list(race.factions),
            'day_s': DAY_S, 'timing': 'assumed from rules/bkstate.DAY; rows carry no day length',
            'scenario': _scenario_text(launch), 'scenario_name': (launch or {}).get('scenario_name'),
            'censor_reason': outcome['reason'], 'flags': list(outcome['flags']),
            'ai_off': [{'faction': f, 'from_g': a, 'to_g': b} for f, a, b in ai_off], 'plan_rows_excluded_ai_off': dict(race.excluded),
            'exclusions': [x for x in (('blocked victory' if outcome['category'] == 'milestone' else None),
                                       (f'{kinds["trap"]} runtime trap rows' if kinds.get('trap') else None),
                                       (f'AI off {len(long_off)} period(s) beyond the setup allowance' if long_off else None)) if x],
            'mechanics_observed': {m: n for m, n in present.items() if n}, 'mechanics_unobserved': [m for m, n in present.items() if not n],
            'mechanics_note': 'row counts show that a mechanic is logged, not that it succeeded; a quiet log is not a successful defense',
            'unsupported': list(UNSUPPORTED)}


def _all_ai_off_periods(rows):
    """AI-off `(faction, from_g, to_g)` spans for every faction (extends matchoutcome.ai_off_periods to seats like Corrino)."""
    state, since, out = {}, {}, []
    for e in rows:
        fn = e.get('fn')
        if e.get('e') != 'call' or not isinstance(fn, str) or not fn.endswith('set_isAI') or not logdata.usable(e):
            continue
        on = e.get('a1') if isinstance(e.get('a1'), bool) else e.get('r')
        f, g = e.get('f'), e.get('g')
        if not isinstance(on, bool) or not _num(g) or not isinstance(f, str) or not f:
            continue
        if not on and state.get(f, True):
            since[f] = float(g)
        elif on and not state.get(f, True):
            out.append((f, since.pop(f), float(g)))
        state[f] = on
    out.extend((f, g, None) for f, g in since.items())
    return sorted(out, key=lambda p: (p[1], p[0]))


def _control_of(launch, faction):
    """Control mode of `faction` from launch `setup.controls`; explicit `'unknown'` when absent."""
    ctrl = (((launch or {}).get('setup') or {}).get('controls') or {}).get(faction)
    return str(ctrl) if isinstance(ctrl, str) and ctrl else 'unknown'


def _ai_off_overlap(ai_off, faction, g0, g1):
    """Total seconds of AI-off intervals for `faction` overlapping `[g0, g1]`."""
    if not _num(g0) or not _num(g1) or g1 <= g0:
        return 0.0
    total = 0.0
    for f, a, b in ai_off:
        if f != faction or not _num(a):
            continue
        lo, hi = max(g0, a), min(g1, b if _num(b) else g1)
        if hi > lo:
            total += hi - lo
    return total


def _attribution_scope(launch, ai_off, faction, g0, g1):
    ctrl = _control_of(launch, faction)
    off_s = round(_ai_off_overlap(ai_off, faction, g0, g1), 2)
    attr = 'unknown' if ctrl == 'unknown' else (ctrl == 'mod' and off_s == 0.0)
    return {'control': ctrl, 'ai_off_s': off_s, 'fault_attributable': attr}


def _declaration_checks(cut_rows, launch, ai_off):
    """Audit successful `dwar` rows against co-timed `pdec`, launch `setup.controls`, and AI-off spans (separate from scorecard)."""
    pdecs = [r for r in cut_rows if r.get('e') == 'pdec' and r.get('act') == 'war']
    out = []
    for r in cut_rows:
        if r.get('e') != 'dwar' or r.get('r') != 1:
            continue
        f, to, g = r.get('f'), r.get('to'), r['g']
        hit = next((p for p in pdecs if p.get('f') == f and p.get('to') == to and abs(p['g'] - g) <= 1.0), None)
        ctrl = _control_of(launch, f)
        off = any(af == f and a <= g and (b is None or g < b) for af, a, b in ai_off)
        attr = 'unknown' if ctrl == 'unknown' else (ctrl == 'mod' and not off)
        fault = False if hit else (True if attr is True else ('unknown' if attr == 'unknown' else False))
        out.append({'g': g, 'line': r['_line'], 'actor': f, 'target': to, 'has_pdec': bool(hit),
                    'pdec_line': hit['_line'] if hit else None, 'pdec_why': hit.get('why') if hit else None,
                    'control': ctrl, 'ai_off': off, 'fault_attributable': attr, 'missing_pdec_fault': fault})
    return out


def _wait_traces(pairs, cut_rows, order_attr, launch, ai_off, final_g):
    """Join `sections.pairs` peace intervals to `cnpay`, `bcamp` (`nowar`/`nrel`/phases/strikes/damage), and order attribution."""
    cnpay_by_f = defaultdict(list)
    bcamp_by_ft = defaultdict(list)
    for r in cut_rows:
        e = r.get('e')
        if e == 'cnpay' and r.get('f'):
            cnpay_by_f[r['f']].append(r)
        elif e == 'bcamp' and r.get('f') and r.get('tf') not in (None, '-'):
            bcamp_by_ft[(r['f'], r['tf'])].append(r)
    peace_changes = defaultdict(list)
    for ch in pairs.get('changes', ()):
        if ch['direction'] == 'peace':
            peace_changes[ch['pair']].append(ch['g'])
    traces = []
    for iv in pairs.get('peace_intervals', ()):
        actor, target, g0, g1 = iv['actor'], iv['target'], iv['start_g'], iv['end_g']
        hi = g1 if g1 is not None else (final_g if final_g is not None else g0)
        brows = bcamp_by_ft.get((actor, target), ())
        nowars = [r for r in brows if r.get('act') == 'nowar' and g0 - 0.01 <= r['g'] <= hi + 0.01]
        nrels = [r for r in brows if r.get('act') == 'nrel' and g0 - 0.01 <= r['g'] <= hi + 0.01]
        cnpays = [{'g': r['g'], 'line': r['_line'], 'council': int(r['n']) if _num(r.get('n')) else None,
                   'inf_before': r.get('inf'), 'paid_inf': r.get('pi'), 'inf_after': r.get('inf2'),
                   'au_before': r.get('au'), 'au_after': r.get('au2')}
                  for r in cnpay_by_f.get(actor, ()) if g0 - 0.01 <= r['g'] <= hi + 0.01]
        cs = iv.get('campaign_start')
        camp_lo = cs['g'] if cs else (g0 if iv.get('campaign_active_at_start') else None)
        post = None
        if iv['end_reason'] in ('dwar', 'dstat') and g1 is not None:
            next_p = next((pg for pg in peace_changes.get(iv['pair'], ()) if pg > g1 + 0.01), None)
            post = strategypush.post_war_followup(brows, g1, next_p if next_p is not None else (final_g or g1))
        traces.append({
            'key': iv['key'], 'directed_pair': iv['directed_pair'], 'pair': iv['pair'],
            'actor': actor, 'target': target, 'change_id': iv['change_id'],
            'control': _attribution_scope(launch, ai_off, actor, g0, hi),
            'target_control': _control_of(launch, target),
            'peace': {'g': g0, 'line': iv['start_line'], 'category': iv['category'], 'truce_kind': iv['truce_kind'],
                      'truce_why': iv['truce_why'], 'truce_decision_line': iv['truce_decision_line'],
                      'initiated_by_actor': iv['initiated_by_actor'], 'grace_until_g': iv['grace_until_g'],
                      'grace_open_at_cutoff': iv['grace_open_at_cutoff']},
            'resolution': {'end_g': g1, 'end_line': iv['end_line'], 'end_reason': iv['end_reason'],
                           'wait_outcome': iv['wait_outcome'], 'end_actor': iv['end_actor'],
                           'end_why': iv['end_why'], 'end_did': iv['end_did'], 'duration_s': iv['duration_s']},
            'first_attempt_after': iv['first_attempt_after'],
            'campaign_active_at_start': iv['campaign_active_at_start'], 'campaign_start': cs,
            'handoff': iv['handoff'], 'retarget': iv['retarget'],
            'blocker_transitions': iv['blocker_transitions'], 'events': iv['events'],
            'cnpay': cnpays,
            'bcamp_wait': {
                'nowar_count': len(nowars), 'nowar_first_g': nowars[0]['g'] if nowars else None,
                'nowar_last_g': nowars[-1]['g'] if nowars else None,
                'nowar_n_min': min((r.get('n') for r in nowars if _num(r.get('n'))), default=None),
                'nowar_n_max': max((r.get('n') for r in nowars if _num(r.get('n'))), default=None),
                'nowar_dids': sorted({int(r['vd']) for r in nowars if _num(r.get('vd')) and r['vd'] > 0}),
                'nowar_samples': [{'g': r['g'], 'line': r['_line'],
                                   'did': int(r['vd']) if _num(r.get('vd')) and r['vd'] > 0 else None,
                                   'n': r.get('n')} for r in nowars],
                'nrel_count': len(nrels),
                'nrel_samples': [{'g': r['g'], 'line': r['_line'],
                                  'did': int(r['vd']) if _num(r.get('vd')) and r['vd'] > 0 else None,
                                  'n': r.get('n'), 'na': r.get('na'), 'left': r.get('left')} for r in nrels],
            },
            'local_orders': strategypush.orders_in_window(order_attr, actor, g0, hi, target=target, sub_lo=camp_lo),
            'post_war': post,
        })
    return traces


def review(session_rows, session=1, source_sha256=None, schema=None, launch=None, last_session=True):
    """The review of one session. session_rows: its prepared rows in file order (any validity). schema / launch /
    last_session are matchoutcome's inputs (the log contract, the launch record, whether no later session follows): they
    only decide WHY a session without a win row is censored. `sections.pairs` is strategypairs on the same cut rows."""
    rec = matchoutcome.session_record(session_rows, schema, launch, last_session)
    cut_all = matchoutcome.cut_rows(session_rows, rec)
    usable = [r for r in session_rows if _evidence(r)]
    cut_rows = [r for r in cut_all if _evidence(r)]
    outcome = _result(rec, len(usable) - len(cut_rows))
    ai_off = matchoutcome.ai_off_periods(cut_all)
    race = _Race()
    for f, a, b in ai_off:
        race.off[f].append((a, b))
    cur = None
    for row in cut_rows:
        if cur is not None and row['g'] != cur[0]:
            race.tick_end(*cur)
        cur = (row['g'], row['_line'])
        race.feed(row)
    final_g = cur[0] if cur else None
    if cur:
        race.tick_end(*cur)
    episodes = _finish_episodes(race, final_g, cur[1] if cur else None) if cur else []
    lines = {f: _faction_line(race, f, final_g, episodes, outcome) for f in race.factions}
    for f, d in lines.items():
        d['next_observed'] = _next_observed(race, f, outcome, d)
    pairs = strategypairs.pair_histories(cut_all)
    chains = _chains(race, outcome, pairs, episodes)
    windows = [ep for ep in episodes if ep['objective'] != 'lead']
    assessed = [ep for ep in windows if ep['label'] != 'unknown']
    order_attr = strategypush.attribute_orders(cut_rows, only_cancelled=False, include_open=True) if final_g is not None else []
    push = strategypush.analyze(cut_rows, race.factions, outcome, final_g, race.camp, race.forced, race.force_failed, order_attr=order_attr) if final_g is not None else None
    all_ai_off = _all_ai_off_periods(cut_all)
    wait_traces = _wait_traces(pairs, cut_rows, order_attr, launch, all_ai_off, final_g)
    decl_checks = _declaration_checks(cut_rows, launch, all_ai_off)
    combat = combatreview.analyze(cut_rows, session=session, source_sha256=source_sha256, factions=race.factions,
                                  outcome=outcome, ai_off=ai_off, day_s=DAY_S)
    for f, d in lines.items():
        d['confirmed_effects'] = combat['confirmed_by_faction'].get(f, [])
    setup = (launch or {}).get('setup') or {}
    context = {'cohort': rec.get('cohort'), 'scenario': (launch or {}).get('scenario_name'),
               'build': ((launch or {}).get('git') or {}).get('revision'), 'build_dirty': ((launch or {}).get('git') or {}).get('dirty'),
               'seat': setup.get('slot_faction'), 'opposition': {f: c for f, c in (setup.get('controls') or {}).items()},
               'seed': setup.get('seed'), 'decision_record': any(r.get('e') == 'vdec' for r in cut_rows)}
    rev = {'analyzer_version': ANALYZER_VERSION, 'push': push, 'combat': combat, 'context': context, 'session': session, 'source_sha256': source_sha256, 'available': bool(race.factions),
           'result': outcome, 'coverage': _coverage(usable, session_rows, outcome, race, cut_rows, ai_off, launch),
           'factions': lines, 'timeline': race.timeline, 'pending': _pending(race, final_g, outcome),
           'episodes': [{k: v for k, v in ep.items() if k not in ('first', 'last', 'orders')} | {'forecast_first': ep['first']['forecast']}
                        for ep in episodes],
           'counts': {'raw_checks': sum(ep['checks'] for ep in windows), 'distinct_windows': len(windows),
                      'assessed_windows': len(assessed), 'feasible_windows': sum(ep['label'] == 'supported' for ep in windows),
                      'blocked_windows': sum(ep['label'] == 'blocked' for ep in windows),
                      'unresolved': sum(ep['label'] == 'unknown' for ep in windows),
                      'conversion_windows': len(episodes) - len(windows)},
           'questions': _questions(race, episodes, outcome, lines), 'chains': chains,
           'campaigns': _campaigns(race),
           'visibility': {'public_kinds': PUBLIC_KINDS, 'note': 'decision_view(entry, faction): own rows plus public kinds; other players\' plans, campaign state and market rows are retrospective only'},
           'sections': {'pairs': pairs, 'wait_traces': wait_traces, 'declaration_checks': decl_checks}, 'comparison': None, 'next_experiment': None}
    rev['next_experiment'] = _next_experiment(rev)
    return rev


def review_all(prepared, source_sha256=None, schema=None, launch=None):
    """{session: review} for a prepared stream: sessions never mix; only the last session can still be running."""
    out = {}
    sessions = logdata.sessions(prepared)
    for sid in sessions:
        out[sid] = review([r for r in prepared if r['_session'] == sid], sid, source_sha256, schema, launch, sid == sessions[-1])
    return out


# ---- the short review -------------------------------------------------------------------------------------------

def _best_campaign(rev):
    best = None
    for ep in rev.get('episodes', []):
        e = ep.get('effect') or {}
        if e.get('max_phase') is not None:
            key = (e['max_phase'], -(e['min_hp'] if e.get('min_hp') is not None else 100))
            best = key if best is None else max(best, key)
    return best


NEXT_BY_STAGE = {
    'mobilization': ('Compare the forecast assembly time with the first muster row',
                     'a matched run where the same forecast is followed by a muster row'),
    'execution': ('Compare forecast arrival with the observed muster-to-go gap and the other participants\' arrival',
                  'a run where a muster is followed by a go inside the leader\'s remaining time'),
    'conversion': ('Compare life samples after regroup with the forecast kill days and the time left for a further strike',
                   'a run where a go leaves lasting life loss, or the same go with the other participants arriving'),
}


def _next_experiment(rev):
    depth = {'mobilization': 0, 'execution': 1, 'conversion': 2}
    stalls = sorted(((ep, ep['stall']) for ep in rev['episodes'] if ep.get('stall')), key=lambda x: (-depth[x[1]['stage']], x[0]['g0']))
    if not stalls:
        return {'question': 'No intervention window to examine. Which observation is missing for the largest unknown?',
                'observation_needed': 'see coverage.mechanics_unobserved', 'discriminator': None}
    ep, st = stalls[0]
    fc = ep['forecast_first']
    ask, disc = NEXT_BY_STAGE[st['stage']]
    return {'question': f'At the review of {_fmt_g(ep["g0"])} (actor {ep["faction"]}, target {ep["target"]}; the furthest attempt stalled at '
                        f'{st["stage"]}): could each participant arrive, inflict enough lasting damage and still have a route to win? {ask}.',
            'observation_needed': f'observed muster, go and target-life rows of the attempt against the leader finish forecast ({fc.get("elr")} d); '
                                  'the forecast kill days is the base-hp model (rules/victory.py VP_BASE_HP / VP_FULL_D), a constant, not a measurement, '
                                  'so it is no evidence; an equivalent case that succeeded; if none was timely, earlier spending or the forecast',
            'discriminator': disc + '; this match establishes neither the effect of a patch nor the value of attacking more often',
            'stage': st['stage'], 'status': st['status'], 'basis': st['basis']}


def attach_comparison(rev, others):
    """One comparison from cached reviews of other matches (same analyzer version): the campaign that got furthest
    where this one did not. Scenario equivalence is never assumed."""
    mine = _best_campaign(rev)
    best = None
    for o in others:
        if o.get('source_sha256') == rev.get('source_sha256') and o.get('session') == rev.get('session'):
            continue
        k = _best_campaign(o)
        if k and (mine is None or k > mine) and (best is None or k > best[0]):
            best = (k, o)
    if best:
        k, o = best
        rev['comparison'] = {'source_sha256': o.get('source_sha256'), 'session': o.get('session'), 'max_phase': k[0],
                             'min_target_life': -k[1], 'outcome': o['result']['category'],
                             'caveat': 'scenario, build and settings equivalence not verified'}
    if rev.get('combat'):
        combatreview.attach_cross_match_comparisons(rev['combat'], others)
    return rev


def pick_chains(chains, limit=3):
    """At most `limit` turning points, one per kind in the kinds' order, each reported once: of several chains of one
    kind the one with the most linked effects (the latest on a tie, closest to the finish), else the first."""
    by = defaultdict(list)
    for c in chains:
        by[c['kind']].append(c)
    out = []
    for kind, cs in sorted(by.items(), key=lambda kv: min(CHAIN_ORDER.get(kv[0], 9) for _ in kv[1])):
        best = max(cs, key=lambda c: (len(c['observed']), c['g'])) if kind in ('forced_peace', 'forced_peace_refused') else cs[0]
        out.append(dict(best, similar=len(cs) - 1))
    return out[:limit]


def short(rev):
    """The five-part review: one result and coverage line, four faction lines, up to three turning points, one
    comparison, one next experiment."""
    res, cov = rev['result'], rev['coverage']
    if res['category'] == 'censored':
        cut = f'; cut at line {res["line"]} {_fmt_g(res["g"])} ({res["rows_after_cut"]} later rows excluded)' if res['line'] else ''
        result = (f'Result: censored ({res["reason"]}: {res["detail"]}) at {_fmt_g(cov["last_g"])}{cut}; no winner, final reward null for all.')
    else:
        kind = 'blocked milestone (the game goes on, no reward)' if res['category'] == 'milestone' else 'win'
        result = f'Result: {res["faction"]} {res["route"]} {kind} at {_fmt_g(res["g"])} (line {res["line"]}); review cut there, {res["rows_after_cut"]} later rows excluded.'
    result += (f' Coverage: session {rev["session"]}, {cov["usable"]}/{cov["rows"]} usable rows, dropped {cov["dropped"] or "none"}'
               f'; {len(cov["mechanics_unobserved"])} mechanics unobserved ({", ".join(cov["mechanics_unobserved"]) or "-"});'
               f' days = {cov["day_s"]} s assumed; scenario {cov["scenario_name"] or "unknown"}.'
               + (f' Flags: {", ".join(cov["flags"])}.' if cov['flags'] else ' Flags: none.')
               + (f' Not for strength comparison: {", ".join(cov["exclusions"])}.' if cov['exclusions'] else ''))
    lines = []
    for f, d in rev['factions'].items():
        fin = d['finish']
        own = f'route {fin["route"] or "none observed"}'
        if fin.get('forecast_finish_g') is not None:
            own += f' (forecast {_fmt_g(fin["forecast_finish_g"])})'
        if fin.get('h') is not None:
            own += f'; heg {fin["h"]:.0f}/{fin["of"]} age {fin["age_s"]:g} s'
        if fin.get('choam') and fin['choam'].get('bp'):
            own += f'; CHOAM {fin["choam"]["bp"] / 100:g}%'
        if d['limit']:
            own += f'; limit {d["limit"]}'
        spans = []
        for e in d['episodes']:
            if e['objective'] == 'lead':
                continue
            if spans and spans[-1][0] == (e['objective'], e['target']):
                spans[-1][1].append(e)
            else:
                spans.append(((e['objective'], e['target']), [e]))
        what = ', '.join(f'{k[0]} vs {k[1]} {_fmt_g(es[0]["g0"])}-{_fmt_g(es[-1]["g1"])}' for k, es in spans)
        eps = [e for e in d['episodes'] if e['objective'] != 'lead']
        what = (f'{what}; {sum(e["checks"] for e in eps)} checks, {sum(e["launched"] for e in eps)} orders vs target '
                f'({sum(e["order_ends"].get("Cancel", 0) for e in eps)} cancelled)') if eps else \
            ('leads' if d['plan'] and d['plan']['plan'] == 'lead' else 'no active plan')
        if d.get('lead'):
            hs = ['?' if v is None else f'{v:.0f}' for v in (d['lead']['h_then'], d['lead']['h_now'])]  # no reading yet at the lead's start
            what += f'; lead since {_fmt_g(d["lead"]["since_g"])}, h {hs[0]} -> {hs[1]}'
        r = d['raids']
        what += f'; raids {r["starts"]} starts / {r["refusals"]} refusals'
        if d['cost']:
            what += '; spent ' + ', '.join(f'{k} {v:g}' for k, v in d['cost'].items())
        ob = d['obstacle']
        obs_txt = (ob['basis'] if ob else 'none observed')
        if d['never_attacked']:
            obs_txt += f'; never attacked ({d["raids"]["refusals"]} raid refusals: {", ".join(f"{k} {v}" for k, v in list(d["raids"]["refusal_reasons"].items())[:3])})'
        src = ' '.join(f'{k} {v}' for k, v in d['evidence_lines'].items())
        lines.append(f'{f}: {own} | {what} | obstacle: {obs_txt} | next: {d["next_observed"]["what"]} [last rows: {src}]')
    tps = []
    for c in pick_chains(rev['chains']):
        more = f' (+{c["similar"]} similar in the match)' if c.get('similar') else ''
        tps.append(f'{_fmt_g(c["g"])} {c["kind"]}{more}: ' + '; '.join(c['observed']) + f' [lines {c["evidence_lines"][:6]}]')
    cmp_ = rev.get('comparison')
    comparison = (f'Comparison: other match {str(cmp_["source_sha256"])[:10]} s{cmp_["session"]} got a campaign to phase {cmp_["max_phase"]}, '
                  f'target life {cmp_["min_target_life"]}% ({cmp_["outcome"]}); {cmp_["caveat"]}.') if cmp_ else \
        'Comparison: none in the cache with a campaign that got further.'
    nx = rev['next_experiment']
    c = rev['counts']
    nexte = (f'Next: {nx["question"]} Needs: {nx["observation_needed"]}.' if nx else 'Next: none.')
    pr = rev['sections'].get('pairs')
    pair_lines = strategypairs.short_lines(pr) if pr else []
    wait_lines = []
    for wt in rev['sections'].get('wait_traces') or ():
        bw, ho, pw = wt['bcamp_wait'], wt.get('handoff'), wt.get('post_war')
        if not (wt['first_attempt_after'] or ho or bw['nowar_count'] or bw['nrel_count'] or wt['peace'].get('truce_why') == 'break'):
            continue
        kind = wt['peace'].get('truce_kind') or wt['peace'].get('category')
        parts = [f'{wt["directed_pair"]} peace {_fmt_g(wt["peace"]["g"])}->{_fmt_g(wt["resolution"]["end_g"])} ({kind}, ctrl {wt["control"]["control"]})']
        if ho:
            parts.append(f'handoff {ho["from_kind"]}->{ho["to_kind"]} {_fmt_g(ho["g"])} did={ho["did"]} (grace overlap {ho["campaign_grace_overlap_s"]:g}s)')
        if bw['nowar_count'] or bw['nrel_count']:
            parts.append(f'nowar {bw["nowar_count"]} (n {bw["nowar_n_min"]}-{bw["nowar_n_max"]}) / nrel {bw["nrel_count"]}')
        if pw and pw.get('first_strike_g') is not None:
            parts.append(f'strike {_fmt_g(pw["first_strike_g"])} (+{pw["decl_to_strike_s"]:.0f}s)')
        wait_lines.append(' | '.join(parts))
    push = rev.get('push')
    push_lines = [strategypush.push_line(d, push['window']) for d in push['faction'].values()] if push else []
    ledger_lines = [strategypush.ledger_line(f, push['ledger'].get(f, [])) for f in push['faction']] if push else []
    combat_lines = combatreview.format_short_lines(rev.get('combat'))
    window_lines = []
    for ep in rev['episodes']:
        if ep['objective'] == 'lead':
            continue
        st = ep.get('stall')
        window_lines.append(f'Window {ep["faction"]} {ep["objective"]} vs {ep["target"]} {_fmt_g(ep["g0"])}-{_fmt_g(ep["g1"])}: {ep["label"]}; '
                            + (f'stalled at {st["stage"]} ({st["status"]}): {st["basis"]}' if st else 'no stall stage for this objective'))
    return {'result': result, 'factions': lines, 'push': push_lines, 'ledger': ledger_lines, 'combat': combat_lines,
            'window_list': window_lines, 'pairs': pair_lines, 'wait_traces': wait_lines, 'turning_points': tps, 'comparison': comparison, 'next': nexte,
            'windows': f'Windows: {c["raw_checks"]} raw checks, {c["distinct_windows"]} distinct, {c["assessed_windows"]} assessed, '
                       f'{c["feasible_windows"]} supported, {c["blocked_windows"]} blocked, {c["unresolved"]} unknown.'}


def format_short(rev):
    s = short(rev)
    return '\n'.join([s['result'], *s['factions'], *s['push'], *s['ledger'], *s.get('combat', []),
                      *(f'Pair {x}' for x in s['pairs']),
                      *(f'Turning point {i}: {t}' for i, t in enumerate(s['turning_points'], 1)),
                      s['windows'], *s['window_list'], s['comparison'], s['next']])


# ---- cache by content hash, session and analyzer version -----------------------------------------------------------

def cache_file(cache_dir, sha256, session):
    return Path(cache_dir) / f'{sha256[:16]}-s{session}-v{ANALYZER_VERSION}.json'


def load_cached(cache_dir=CACHE_DIR):
    """Every cached review of the current analyzer version, one per (archive hash, session): reruns never double-count."""
    out = {}
    for p in sorted(Path(cache_dir).glob(f'*-v{ANALYZER_VERSION}.json')) if Path(cache_dir).is_dir() else []:
        try:
            rev = json.loads(p.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if rev.get('analyzer_version') == ANALYZER_VERSION and rev.get('source_sha256'):
            out[(rev['source_sha256'], rev.get('session'))] = rev
    return out


def cached_review(session_rows, sha256, session, cache_dir=CACHE_DIR, schema=None, launch=None, last_session=True):
    """review() stored under work/reports/strategy/<hash16>-s<session>-v<version>.json; the cached file is returned
    when it exists. The key is the archive hash, the session and ANALYZER_VERSION (this module plus strategypairs and
    matchoutcome versions). The comparison is attached from the other cached sessions and is not stored."""
    path = cache_file(cache_dir, sha256, session)
    rev = None
    try:
        rev = json.loads(path.read_text(encoding='utf-8'))
        if rev.get('analyzer_version') != ANALYZER_VERSION or rev.get('source_sha256') != sha256:
            rev = None
    except (OSError, ValueError):
        pass
    if rev is None:
        rev = review(session_rows, session, sha256, schema, launch, last_session)
        try:
            Path(cache_dir).mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix('.tmp')
            tmp.write_text(json.dumps(rev, allow_nan=False, default=str), encoding='utf-8')
            tmp.replace(path)
        except (OSError, ValueError):
            pass  # a cache that cannot be written never fails the report
    return attach_comparison(rev, [v for k, v in load_cached(cache_dir).items() if k != (sha256, session)])


def summarize_cache(cache_dir=CACHE_DIR, by=('faction', 'route')):
    """Aggregates over the cached sessions without reparsing an archive: outcome categories, per intervention stall stage the
    affected windows / assessed windows with the sessions behind them, and `groups` (strategyagg.aggregate over the dimensions
    `by`): per group the eligible matches, the matches affected by each bad-action kind, and the push-to-victory numbers.
    Groups are sorted by key, never ranked."""
    revs = list(load_cached(cache_dir).values())
    stages = defaultdict(lambda: {'windows': 0, 'sessions': set()})
    assessed = windows = 0
    for r in revs:
        for ep in r['episodes']:
            if ep['objective'] in ('intervene', 'disrupt'):
                windows += 1
                if ep['label'] != 'unknown':
                    assessed += 1
                if ep.get('stall') and ep['stall']['status'] == 'supported':
                    s = stages[ep['stall']['stage']]
                    s['windows'] += 1
                    s['sessions'].add((r['source_sha256'][:10], r['session']))
    return {'sessions': len(revs), 'outcomes': dict(Counter(r['result']['category'] for r in revs)),
            'intervention_windows': windows, 'assessed': assessed,
            'stall_stages': {k: {'windows': v['windows'], 'sessions': len(v['sessions'])} for k, v in stages.items()},
            'groups': strategyagg.aggregate(revs, by),
            'combat_groups': strategyagg.aggregate_combat(revs),
            'by': list(by)}
