"""Army ownership report (read-only): who commanded one army twice, who wrote over a stronger claim, which one-army
redirects cancelled a whole order, which missions an emergency took and never gave back, and what happened to each
`strat` press. Per faction and game minute (`g` // 60), from one match log or archive.

    .venv\\Scripts\\python.exe tools\\ownership_report.py LOG [--from MIN] [--to MIN] [--by-minute] [--json]

Writers are the `dact` / `dstop` rows (`src` = the building rule, none = vanilla). An order's armies, type, target
and phase come from the `order` / `phase` / `end` rows (arm = id/hp/x|...). Columns:
  conflict  two writes on one army within CONFLICT_S game s by different writers (adjacent pairs; ours/ours,
            ours/vanilla, vanilla/vanilla counted apart)
  reversal  consecutive successful A-B-A commands within REVERSAL_S game s, including one writer switching
            its own target. Overlapping triples count separately. These are review candidates, not failure verdicts.
  ignored   a write by one of our rules that asks less than the live order's claim on the army (proxy of tasks.py:
            Military on a structure 50, from phase Action 70; group 40; Defense 60; Resupply 30; Patrol / Discovery 10)
            and is not an emergency rule; rally asks P_RALLY 65, the others FREE_P 40
  whole     a `dstop stop` of an order with more than one army by one of our rules (collateral = its other armies that
            the same rule did not also write within WHOLE_S s)
  lost      an emergency (worm flee, rsguard, leash, strand; vanilla micro's stop) took an army out of a live Military /
            Defense order and no order on the same target held it again within RESUME_S game s
  press     `strat` post press picks, and how many got a Military order on the target within PRESS_S s
Counts are lower bounds where a row is throttled (claimx once per army per 30 s)."""
import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import logdata  # noqa: E402
import strategypush  # noqa: E402

CONFLICT_S, WHOLE_S, RESUME_S, PRESS_S, BLOCK_S = 1.0, 2.0, 240.0, 15.0, 60.0
REVERSAL_S, MOVE_NEAR = 8.0, 12.0
EMERGENCY = ('worm.build_worm_flee', 'rsguard.build_rsguard', 'leash.', 'strand.build_strand',
             'worm.build_worm_release', 'opzone.')
OWN_ORDER = ('strike.', 'spos.', 'desert.')  # steward the order's own armies (strike, siege positioning): not a claim breach
VANILLA_EMERG =('AIUnits.unitMicroManagement',)
ASK = {'rally.build_rally': 65, 'gather.build_gather': 65, 'stage.build_stage': 65, 'bkcamp.build_bk_campaign': 65}  # others FREE_P 40
TYPES = {1: 'Military', 2: 'Defense', 4: 'Resupply', 5: 'Discovery', 6: 'Patrol'}
ACTION = 5
KINDS = ['dact', 'dstop', 'order', 'phase', 'end', 'stop', 'claimx', 'capconflict', 'ownrel', 'strat', 'capyield',
         'ocan', 'uleave', 'tkeep', 'dtrt', 'dstat', 'cnr', 'cnv', 'wfail', 'tcan']


def arm_ids(text):
    return [int(p.split('/')[0]) for p in (text or '').split('|') if p and p[0].isdigit()]


def base_type(t):
    return (t or '').split('(')[0]


class Order:
    def __init__(self, e):
        self.oid, self.f, self.type = e['oid'], e.get('f'), base_type(e.get('type'))
        self.tgt = (e.get('tgt') or {}).get('id')
        self.tk = (e.get('tgt') or {}).get('k')
        self.sa, self.t0, self.t1 = e.get('sa'), e['g'], 1e18
        self.arm = set(arm_ids(e.get('arm')))
        self.phase_at = []  # (g, ph)
        self.removed = {}  # army -> g

    def prio(self, g, army):
        if self.removed.get(army, 1e18) <= g:
            return 0
        if self.type == 'Defense':
            return 60
        if self.type == 'Resupply':
            return 30
        if self.type != 'Military':
            return 10
        if self.tk in ('Army', 'Group', None):
            return 40
        ph = max((p for (gg, p) in self.phase_at if gg <= g), default=0)
        return 70 if ph >= ACTION else 50

    def live(self, g, army):
        return self.t0 <= g <= self.t1 and army in self.arm and self.removed.get(army, 1e18) > g


def writer(e):
    return e.get('src') or 'vanilla'


def is_emergency(src):
    return any(src.startswith(x) for x in EMERGENCY)


def _destination(e):
    if e['k'] == 'Move':
        point = e.get('tx'), e.get('ty')
        return point if all(map(logdata.finite, point)) else None
    target = e.get('tgt')
    if isinstance(target, dict) and logdata.identity(target.get('id')):
        return int(target['id'])


def _same_command(a, b):
    if a['k'] != b['k']:
        return False
    if a['k'] == 'Move':
        return math.dist(_destination(a), _destination(b)) <= MOVE_NEAR
    return _destination(a) == _destination(b)


def reversals(events):
    """Yield triples in log order. A refusal never replaced the previous command."""
    history = {}
    for e in events:
        if e['e'] != 'dact' or not logdata.identity(e['a'].get('id')):
            continue
        key = e['_session'], e['f'], e['a']['id']
        if not e.get('result') or not logdata.finite(e.get('g')):
            history.pop(key, None)
            continue
        if e['result'] != 'Success':
            continue
        if _destination(e) is None:
            history.pop(key, None)
            continue
        a, b = history.get(key, (None, None))
        history[key] = b, e
        if a and a['g'] <= b['g'] <= e['g'] <= a['g'] + REVERSAL_S:
            if _same_command(a, e) and not _same_command(a, b) and not _same_command(b, e):
                yield a, b, e


def build(events):
    orders, writes = {}, []
    for e in logdata.order_timeline(events):
        k, s = e['e'], e['_session']
        g = e.get('g')
        if g is None:
            continue
        if k == 'order' and logdata.identity(e.get('oid')):
            orders[(s, e['oid'])] = Order(e)
        elif k == 'phase' and (s, e.get('oid')) in orders:
            orders[(s, e['oid'])].phase_at.append((g, e.get('ph', 0)))
        elif k == 'end' and (s, e.get('oid')) in orders:
            orders[(s, e['oid'])].t1 = g
    for e in events:
        k, s, g = e['e'], e['_session'], e.get('g')
        if g is None:
            continue
        if k == 'dact' and e.get('a'):
            writes.append((s, g, e.get('f'), e['a']['id'], writer(e), e.get('k'), None, e))
        elif k == 'dstop':
            o = orders.get((s, e.get('oid')))
            if e.get('k') == 'removeUnit' and e.get('a'):
                if o:
                    o.removed[e['a']['id']] = g
                writes.append((s, g, e.get('f'), e['a']['id'], writer(e), 'removeUnit', e.get('oid'), e))
            elif o:
                for a in o.arm:
                    if o.live(g, a):
                        writes.append((s, g, e.get('f'), a, writer(e), 'stop', e.get('oid'), e))
        elif k == 'stop' and e.get('src') in VANILLA_EMERG:
            for a in arm_ids(e.get('arm')):
                writes.append((s, g, e.get('f'), a, e['src'], 'vstop', e.get('oid'), e))
    writes.sort(key=lambda w: (w[0], w[1]))
    return orders, writes


def analyse(events, lo=None, hi=None):
    orders, writes = build(events)
    inwin = lambda g: (lo is None or g >= lo * 60) and (hi is None or g < hi * 60)  # noqa: E731
    cnt = defaultdict(Counter)  # (fac, minute) -> Counter
    pairs = Counter()
    ex = defaultdict(list)

    def bump(f, g, key, n=1, sample=None):
        if inwin(g):
            cnt[(f, int(g // 60))][key] += n
            if sample is not None and len(ex[key]) < 6:
                ex[key].append(sample)

    for triple in reversals(events):
        last = triple[-1]
        path = ' -> '.join(f"{writer(e)}:{e['k']}" for e in triple)
        sample = (last['_session'], last['f'], last['a']['id'], path,
                  [(round(e['g'], 2), _destination(e)) for e in triple])
        bump(last['f'], last['g'], 'reversal', sample=sample)
        bump(last['f'], last['g'], 'reversal.' + path)

    # conflicts: adjacent writes on one army, different writers
    by_army = defaultdict(list)
    for w in writes:
        by_army[(w[0], w[3])].append(w)
    for (s, a), ws in by_army.items():
        for p, q in zip(ws, ws[1:]):
            if q[1] - p[1] <= CONFLICT_S and p[4] != q[4]:
                kind = ('vanilla/vanilla' if p[4] == q[4] == 'vanilla' else
                        'ours/vanilla' if 'vanilla' in (p[4], q[4]) else 'ours/ours')
                bump(q[2], q[1], 'conflict.' + kind, sample=(round(q[1], 1), a, p[4], p[5], q[4], q[5]))
                if inwin(q[1]):
                    pairs[(kind, p[4] + ':' + p[5], q[4] + ':' + q[5])] += 1
    # ignored: a non-emergency, non-vanilla writer under a live stronger order claim
    seen = set()
    for (s, g, f, a, src, k, oid, e) in writes:
        if src == 'vanilla' or is_emergency(src) or src in VANILLA_EMERG or src.startswith(OWN_ORDER):
            continue
        ask = ASK.get(src, 40)
        best = 0
        for (s2, oid2), o in orders.items():
            if s2 == s and oid2 != oid and o.live(g, a):
                best = max(best, o.prio(g, a))
        if best > ask and (s, a, src, int(g)) not in seen:
            seen.add((s, a, src, int(g)))
            bump(f, g, 'ignored', sample=(round(g, 1), a, src, k, 'live prio', best))
            bump(f, g, 'ignored.' + src.split('.')[0])
    # whole-order cancels by one of our rules: a `dstop stop` of an order with n > 1 armies. Only Military orders log
    # their armies, so the collateral is n minus the distinct armies the same rule also wrote within WHOLE_S s (its
    # redirected ones; at least one: the redirect that caused the stop)
    for e in events:
        # k removeUnit (commands._take_army) leaves the order running, so only stops count (logs from before it did
        # cancel a pre-Action order read lower here)
        if e['e'] != 'dstop' or e.get('n', 0) < 2 or e.get('g') is None or e.get('k') != 'stop':
            continue
        s, g, f, src = e['_session'], e['g'], e.get('f'), writer(e)
        o = orders.get((s, e.get('oid')))
        typ = o.type if o else TYPES.get(int(e.get('ot', -1)), '?')
        touched = {w[3] for w in writes if w[0] == s and w[2] == f and w[4] == src and abs(w[1] - g) <= WHOLE_S
                   and w[5] != 'stop'}
        coll = max(0, int(e['n']) - max(1, len(touched)))
        bump(f, g, 'whole', sample=(round(g, 1), src, typ, 'n', int(e['n']), 'collateral', coll))
        bump(f, g, 'whole.armies', coll)
        bump(f, g, 'whole.' + typ)
        bump(f, g, 'whole.src.' + src.split('.')[0])
    # missions lost to an emergency
    new_orders = sorted((o for o in orders.values()), key=lambda o: o.t0)
    for (s, g, f, a, src, k, oid, e) in writes:
        if not (is_emergency(src) or src in VANILLA_EMERG):
            continue
        o = orders.get((s, oid))
        if not o or o.type not in ('Military', 'Defense'):
            continue
        back = any(n.f == o.f and n.type == o.type and n.tgt == o.tgt and a in n.arm and g < n.t0 <= g + RESUME_S
                   for n in new_orders if n is not o)
        bump(f, g, 'emerg.mission')
        if not back:
            bump(f, g, 'lost', sample=(round(g, 1), a, src, o.type, 'tgt', o.tgt))
            bump(f, g, 'lost.' + src.split('.')[0])
    # claim refusals and capture conflicts logged by the build
    for e in events:
        g = e.get('g')
        if g is not None and e['e'] in ('claimx', 'capconflict', 'ownrel', 'capyield'):
            bump(e.get('f'), g, e['e'])
    # strat presses
    mil = defaultdict(list)
    for o in orders.values():
        if o.type == 'Military':
            mil[(o.f, o.tgt)].append(o.t0)
    claimx = defaultdict(list)
    for e in events:
        if e['e'] == 'claimx' and e.get('g') is not None:
            claimx[e.get('f')].append(e)
    first = {}
    for e in events:
        if e['e'] == 'strat' and e.get('post') == 'press' and e.get('tgt') and e.get('g') is not None:
            first.setdefault((e['_session'], e['f'], e['tgt']['id']), e)
    press = []
    for (s, f, tid), e in first.items():
        g = e['g']
        ts = [t for t in mil.get((f, tid), []) if g - 1 <= t <= g + 240]
        lag = min(ts) - g if ts else None
        blockers = Counter((x.get('src'), x.get('held')) for x in claimx[f] if g - 2 <= x['g'] <= g + BLOCK_S)
        bump(f, g, 'press')
        if any(src == 'siege' for (src, _h) in blockers):
            bump(f, g, 'press.siegeblocked')  # vanilla's siege pick dropped a held army within BLOCK_S of the press
        if lag is not None and lag <= PRESS_S:
            bump(f, g, 'press.fast')
        elif lag is not None:
            bump(f, g, 'press.slow')
        else:
            bump(f, g, 'press.none')
        press.append({'f': f, 'g': round(g), 'tgt': tid, 'lag': None if lag is None else round(lag, 1),
                      'claimx': dict((str(k), v) for k, v in blockers.items())})
    return cnt, pairs, ex, press


COLS = ['conflict.ours/ours', 'conflict.ours/vanilla', 'conflict.vanilla/vanilla', 'reversal', 'ignored', 'whole', 'whole.armies',
        'emerg.mission', 'lost', 'claimx', 'capconflict', 'capyield', 'press', 'press.fast', 'press.slow', 'press.none', 'press.siegeblocked']


def attribute_cancels(events, lo=None, hi=None):
    """Join `ocan`, `uleave`, `tkeep`, `stop`, `end`, `wfail`, `tcan`, `dstop`, `dtrt`, `dstat`, and council outcomes
    by session, order, and affected parties. Returns `(cancels, survived_overlaps)` where `cancels` separates
    `observed`, `possible_interference`, and `unknown`, and `survived_overlaps` holds non-cancelled orders that saw
    `ocan` / `tkeep`."""
    attr = strategypush.attribute_orders(events, only_cancelled=False, lo=lo, hi=hi)
    cancels = [a for a in attr if a['outcome'] == 'Cancel']
    survived = [a for a in attr if a['outcome'] != 'Cancel' and a['possible_interference']]
    return cancels, survived


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('log')
    ap.add_argument('--from', dest='lo', type=float, help='first game minute')
    ap.add_argument('--to', dest='hi', type=float, help='game minute to stop before')
    ap.add_argument('--by-minute', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    events, dropped = logdata.load_events(a.log, kinds=KINDS)
    cnt, pairs, ex, press = analyse(events, a.lo, a.hi)
    cancels, survived = attribute_cancels(events, a.lo, a.hi)
    c_status = Counter(x['status'] for x in cancels)
    c_obs = Counter(x['observed_cause']['kind'] for x in cancels if x['observed_cause'])
    tot = defaultdict(Counter)
    for (f, m), c in cnt.items():
        tot[f].update(c)
    if a.json:
        print(json.dumps({'totals': {f: dict(c) for f, c in tot.items()},
                          'by_minute': {f'{f}@{m}': dict(c) for (f, m), c in sorted(cnt.items(), key=str)},
                          'pairs': [[*k, v] for k, v in pairs.most_common(40)], 'examples': ex, 'press': press,
                          'cancel_status': dict(c_status), 'cancel_observed': dict(c_obs),
                          'cancels': cancels, 'survived_overlaps': survived}))
        return
    print('dropped rows:', dropped)
    short = [c.replace('conflict.', 'c.').replace('vanilla', 'van') for c in COLS]
    print('%-10s' % 'faction' + ''.join('%13s' % s for s in short))
    for f in sorted(tot, key=str):
        print('%-10s' % f + ''.join('%13d' % tot[f][c] for c in COLS))
    if a.by_minute:
        print('\nby game minute (nonzero columns)')
        for (f, m), c in sorted(cnt.items(), key=str):
            print(f, m, {k: v for k, v in c.items() if k in COLS and v})
    print('\ntop writer pairs (first writer -> second, <= %.1f s):' % CONFLICT_S)
    for k, v in pairs.most_common(14):
        print(' %5d  %s | %s -> %s' % (v, *k))
    print(f'\nReversals count overlapping successful A-B-A commands within {REVERSAL_S:g}s (Move tolerance {MOVE_NEAR:g}u).')
    for key in ('reversal', 'ignored', 'whole', 'lost'):
        srcs = Counter()
        for c in cnt.values():
            for k2, v in c.items():
                if k2.startswith(key + '.') and k2 != 'whole.armies':
                    srcs[k2] += v
        print('\n%s by source / type: %s' % (key, dict(srcs.most_common(12))))
        for s in ex[key]:
            print('   e.g.', s)
    slow = [p for p in press if p['lag'] is None or p['lag'] > PRESS_S]
    print('\npresses %d, no order within %ds: %d' % (len(press), PRESS_S, len(slow)))
    for p in slow[:8]:
        print('  ', p)
    print('\norder cancels %d (status: %s; observed: %s); survived ocan/tkeep overlaps: %d'
          % (len(cancels), dict(c_status), dict(c_obs), len(survived)))
    print('  elapsed_s is diagnostic only; time already spent is a sunk cost')
    for x in [c for c in cancels if c['type'] == 'Military' or c['status'] != 'observed'][:12]:
        el = f'{x["elapsed_s"]:.1f}s' if x['elapsed_s'] is not None else '?'
        print('   s%s oid %s %s %s -> %s [%s] elapsed %s | %s'
              % (x['session'], x['oid'], x['faction'], x['sa'] or x['type'], x['tgt'], x['status'], el,
                 strategypush.format_attribution(x)))


if __name__ == '__main__':
    main()
