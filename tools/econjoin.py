"""Offline joins for docs/STRATEGY-EVIDENCE.md sections 3 and 5 (read-only, rows only; no decision is re-run).

    econjoin.py LOG... [--json] [--part research|build|gear|economy|heg]

Each function takes the prepared usable rows of ONE session (tools/logdata.py `prepare` / `usable`) and returns plain data.

research(rows)      every engine research (`rdev` start -> done / cut): forecast days (`dur`, x100, at the start) against the actual
                    days, the steering pick and owners it served, the idle gap before it, and the Scientific Congress /
                    Economic Investigation council results (`cnr`) whose 20-day window opened or closed during it (the
                    forecast is stale then). Who a passed resolution applies to is NOT in the row: the window is listed for
                    every faction as a candidate cause, never as a finding.
first_use(rows)     for every unlock a request served (`rdev` done with `req` bits): the first later use of the effect. Route
                    (bit 2): the first `order` with sa Annex of that faction. Campaign (bit 1): the first `bcamp` state row
                    with hp < 100 (main-base damage). `before_deadline`: the unlock came before the pick's own deadline
                    (`rsteer` dl). Nothing later = unused.
build(rows)         every `bstart`: the steer at the pick (`esteer` why / new, `wrank`), the refusals before it (`bres` by
                    result, `bstall`), the `bdone` completion on the same (structure, kind), the build days, and the faction's
                    `snap` net rates before the start and after the completion (upkeep and output, with the number of other
                    completions of that faction in the window as a confounder count). A start with no completion is open.
gear(rows)          every `gear` application (r 1 = Success): the Solari the next `snap` shows against the previous one and the
                    next `fight` row of the faction. A weak proxy: the row names no army.
economy(rows)       per faction, from the `econ` rows: cover (`dsol` days) against the stock at each unaffordable pick (`bres` r =
                    MissingResources), one-off Solari spending (a drop the net rate does not explain, with the rows that
                    paid it in that interval), temporary modifiers (`vo` / `ve` Oppression) against persistent shortage, and
                    how often the reserve `sres` was non-zero.
heg(rows)           per faction, between consecutive `vheg` rows: the Hegemony change against passive production, the tax
                    crossing (`td`), the captures (`gfx` st done) and the unexplained residual, plus the spice stock around
                    each tax crossing (`snap` spi) and the loss that follows a payment.
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import logdata  # noqa: E402

DAY_S = 30.0                  # game seconds per day (rules/bkstate.DAY)
RES_DAYS = 20                 # resolution duration, data (props.duration 20)
RESOLUTIONS = ('ScientificCongress', 'EconomicInvestigation')   # Military +50% / Economy -50% completion speed, data
def _missing_index():
    """EReason index of MissingResources: work/eresult.json (the engine's enum, 16), 16 when the file is absent (41 is ConstructionInProgress)."""
    try:
        return json.loads((Path(__file__).resolve().parents[1] / 'work' / 'eresult.json').read_text(encoding='utf-8')).index('MissingResources')
    except (OSError, ValueError):
        return 16


MISSING = _missing_index()    # bres r of a refusal for resources
SUCCESS = 1
TAX = 1000.0                  # base tax reward (docs/strategy/GENERAL.md); modifiers and grants are the residual
TAX_TOL = 0.5                 # a residual of at least this x TAX in an interval holding a tax crossing is the tax
ONE_OFF = 100.0               # Solari: a drop beyond what the net rate explains smaller than this is noise
KINDS = ('rdev', 'rsteer', 'cnr', 'snap', 'bstart', 'bdone', 'esteer', 'wrank', 'bres', 'bstall', 'gear', 'fight', 'order',
         'bcamp', 'vheg', 'gfx', 'econ', 'buyx', 'chbuy', 'opcast', 'dsend', 'pick', 'hadd', 'win')


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _sid(v):
    return v.get('id') if isinstance(v, dict) else v


def _by(rows, kinds):
    out = defaultdict(list)
    for r in rows:
        if r.get('e') in kinds:
            out[r['e']].append(r)
    return out


def _before(rows, g):
    """Last row with game time <= g (rows sorted by g), else None."""
    pick = None
    for r in rows:
        if r['g'] > g:
            break
        pick = r
    return pick


def _after(rows, g):
    for r in rows:
        if r['g'] >= g:
            return r
    return None


def _windows(rows, day_s):
    """Applied Scientific Congress / Economic Investigation results: (kind, g0, g1). Applied = a faction won the choice
    (`wi` 0) or the yes choice won (`wi` 1, `wk` yes); the row does not say whom the effect reaches."""
    out = []
    for r in rows:
        if r.get('e') == 'cnr' and r.get('r') in RESOLUTIONS and (r.get('wi') == 0 or (r.get('wi') == 1 and r.get('wk') == 'yes')):
            out.append((r['r'], r['g'], r['g'] + RES_DAYS * day_s))
    return out


def research(rows, day_s=DAY_S):
    ev = [r for r in rows if r.get('e') == 'rdev']
    wins = _windows(rows, day_s)
    open_, out, last_done = {}, [], {}
    for r in ev:
        f, dev, act = r.get('f'), r.get('dev'), r.get('act')
        if act == 'start':
            gap = None
            if f in last_done and last_done[f][1] == 0:
                gap = (r['g'] - last_done[f][0]) / day_s
            open_[(f, dev)] = {'f': f, 'dev': dev, 'g0': r['g'], 'forecast_days': (_num(r.get('dur')) or 0) / 100.0 or None,
                               'cost': r.get('cost'), 'pick': r.get('pk'), 'req': r.get('req'), 'idle_before_days': gap,
                               'end': None, 'g1': None, 'actual_days': None, 'ratio': None, 'by': None, 'prog': None}
        elif act in ('done', 'cut'):
            o = open_.pop((f, dev), None)
            if act == 'done':
                last_done[f] = (r['g'], r.get('q'))
            if o is None:
                out.append({'f': f, 'dev': dev, 'end': act, 'g1': r['g'], 'unmatched': True, 'pick': r.get('pk'), 'req': r.get('req'),
                            'by': r.get('by')})
                continue
            o.update(end=act, g1=r['g'], actual_days=(r['g'] - o['g0']) / day_s, by=r.get('by'), prog=(_num(r.get('prog')) or 0) / 100.0)
            if o['forecast_days']:
                o['ratio'] = o['actual_days'] / o['forecast_days']
            out.append(o)
    out.extend(open_.values())
    for o in out:
        if o.get('unmatched'):
            continue
        g1 = o['g1'] if o['g1'] is not None else float('inf')
        o['resolution_changes'] = [{'r': k, 'opens': a, 'closes': c} for k, a, c in wins
                                   if o['g0'] < a < g1 or o['g0'] < c < g1]
    return out


def first_use(rows, day_s=DAY_S):
    by = _by(rows, ('rdev', 'rsteer', 'order', 'bcamp'))
    out = []
    for r in by['rdev']:
        req = int(r.get('req') or 0)
        if r.get('act') != 'done' or not req:
            continue
        f, g = r['f'], r['g']
        for bit, owner in ((2, 'grow'), (1, 'campaign')):
            if not req & bit:
                continue
            if owner == 'grow':
                use = next((x for x in by['order'] if x.get('f') == f and x['g'] > g and x.get('sa') == 'Annex'), None)
            else:
                use = next((x for x in by['bcamp'] if x.get('f') == f and x['g'] > g and x.get('act') == 'state'
                            and (_num(x.get('hp')) or 100) < 100), None)
            pick = _before([x for x in by['rsteer'] if x.get('f') == f and x.get('pick') == r.get('dev')], g)
            dl = (_num(pick.get('dl')) or 0) / 100.0 if pick else 0
            out.append({'f': f, 'dev': r['dev'], 'owner': owner, 'g_done': g, 'first_use_g': use['g'] if use else None,
                        'lag_days': (use['g'] - g) / day_s if use else None, 'unused': use is None,
                        'before_deadline': (g <= pick['g'] + dl * day_s) if pick and dl > 0 else None})
    return out


def _net(snaps, g, after):
    r = _after(snaps, g) if after else _before(snaps, g)
    return None if r is None else {k: r.get(k) for k in ('soln', 'watn', 'pcn', 'fcn', 'mpn', 'tsp', 'cpf')}


def build(rows, day_s=DAY_S, settle=DAY_S):
    by = _by(rows, KINDS)
    snaps = defaultdict(list)
    for r in by['snap']:
        snaps[r['f']].append(r)
    dones = defaultdict(list)
    for r in by['bdone']:
        dones[(r.get('f'), _sid(r.get('s')), r.get('k'))].append(r)
    prev = {}
    out = []
    for st in by['bstart']:
        key = (st.get('f'), _sid(st.get('s')), st.get('k'))
        lo = prev.get(key, -1.0)
        prev[key] = st['g']
        fin = next((d for d in dones[key] if d['g'] >= st['g']), None)
        if fin:
            dones[key].remove(fin)

        def hist(kind):
            return [x for x in by[kind] if (x.get('f'), _sid(x.get('s')), x.get('k')) == key and lo < x['g'] <= st['g']]
        steer, rank = hist('esteer'), hist('wrank')
        ref = Counter(x.get('r') for x in hist('bres'))
        rec = {'f': key[0], 's': key[1], 'k': key[2], 'g_start': st['g'], 'g_done': fin['g'] if fin else None,
               'build_days': (fin['g'] - st['g']) / day_s if fin else None, 'status': 'done' if fin else 'open',
               'steer': {'why': steer[-1].get('why'), 'sc': steer[-1].get('sc'), 'new': steer[-1].get('new')} if steer else None,
               'wrank_bonus': rank[-1].get('b') if rank else None, 'refusals': dict(ref), 'stalls': len(hist('bstall'))}
        if fin:
            a, z = st['g'], fin['g'] + settle
            rec['net_before'] = _net(snaps[key[0]], a, False)
            rec['net_after'] = _net(snaps[key[0]], z, True)
            nb, na = rec['net_before'], rec['net_after']
            rec['net_delta'] = ({k: na[k] - nb[k] for k in nb if _num(nb.get(k)) is not None and _num(na.get(k)) is not None}
                                if nb and na else None)
            rec['others_in_window'] = sum(1 for d in by['bdone'] if d.get('f') == key[0] and d is not fin and a <= d['g'] <= z)
        out.append(rec)
    started = {(d.get('f'), _sid(d.get('s')), d.get('k')) for d in by['bstart']}
    orphans = sum(len(v) for k, v in dones.items() if v)
    return {'builds': out, 'done_without_start': orphans, 'kinds_started': len(started)}


def gear(rows, day_s=DAY_S):
    by = _by(rows, ('gear', 'snap', 'fight'))
    snaps = defaultdict(list)
    for r in by['snap']:
        snaps[r['f']].append(r)
    out = []
    for r in by['gear']:
        f = r.get('f')
        a, z = _before(snaps[f], r['g']), _after(snaps[f], r['g'])
        nxt = next((x for x in by['fight'] if x.get('f') == f and x['g'] >= r['g']), None)
        out.append({'f': f, 'u': r.get('u'), 'gr': r.get('gr'), 'ok': r.get('r') == SUCCESS, 'g': r['g'],
                    'sol_change': (z['sol'] - a['sol']) if a and z and z is not a else None,
                    'next_fight_days': (nxt['g'] - r['g']) / day_s if nxt else None})
    return out


def economy(rows, day_s=DAY_S, missing=MISSING):
    by = _by(rows, KINDS)
    res = {}
    for f in sorted({r['f'] for r in by['econ']}):
        ec = [r for r in by['econ'] if r['f'] == f]
        neg = [r for r in ec if (_num(r.get('soln')) or 0) < 0]
        temp = [r for r in neg if (r.get('vo') or 0) or (r.get('ve') or 0)]
        one = []
        for a, z in zip(ec, ec[1:]):
            dt = (z['g'] - a['g']) / day_s
            resid = (z['sol'] - a['sol']) - (_num(a.get('soln')) or 0) * dt
            if resid < -ONE_OFF:
                paid = Counter(x['e'] for k in ('bstart', 'buyx', 'pick', 'gear', 'chbuy', 'opcast', 'dsend') for x in by[k]
                               if x.get('f') == f and a['g'] <= x['g'] < z['g'])
                one.append({'g': z['g'], 'residual': resid, 'rows': dict(paid)})
        oblig = []
        for x in by['bres']:
            if x.get('f') == f and x.get('r') == missing:
                e = _before(ec, x['g'])
                if e:
                    oblig.append({'g': x['g'], 'k': x.get('k'), 'cover_days': (_num(e.get('dsol')) or 0), 'stock': e.get('sol'),
                                  'free': e.get('sfr'), 'reserved': e.get('sres'), 'net': e.get('soln')})
        res[f] = {'rows': len(ec), 'negative_net': len(neg), 'negative_with_modifier': len(temp),
                  'negative_persistent': len(neg) - len(temp), 'one_off': one, 'one_off_total': sum(o['residual'] for o in one),
                  'one_off_unexplained': sum(1 for o in one if not o['rows']),
                  'unaffordable_picks': oblig, 'reserve_rows': sum(1 for r in ec if (_num(r.get('sres')) or 0) > 0),
                  'overcommitted_rows': sum(1 for r in ec if (_num(r.get('sfr')) or 0) < 0),
                  'min_stock': min((r['sol'] for r in ec), default=None)}
    return res


def heg(rows, day_s=DAY_S, village=None):
    """Hegemony ledger per faction and `vheg` interval. h changes by: passive production (`p`, subtracted), discrete payments
    (`hadd`: the Spice Contract `ImperialTaxPaid` = 1000 x (1 + Research Center 0.2) per data, events, votes, Landsraad
    contest, kills; summed per source) and LEVEL sources the engine sets every refresh (villages, special regions, active
    buildings, developments, agents, sietches: they rise with a capture or a milestone and fall with a loss). So
    `level_change` = h change - passive - payments; `captures` counts `gfx` st done in the interval and `unexplained` is the
    level change left after `village` per capture (None while the map's village value is unknown: then a capture interval
    has no unexplained figure). Logs without `hadd` rows (before this row existed) fall back to the old reading: the whole
    residual, `basis` 'no hadd rows', tax recognised only as a residual of at least half of the 1,000 base."""
    by = _by(rows, ('vheg', 'snap', 'gfx', 'hadd'))
    snaps = defaultdict(list)
    for r in by['snap']:
        snaps[r['f']].append(r)
    caps = [r for r in by['gfx'] if r.get('st') == 'done']
    has_add = bool(by['hadd'])
    out = {}
    for f in sorted({r['f'] for r in by['vheg']}):
        vs = [r for r in by['vheg'] if r['f'] == f]
        adds = [r for r in by['hadd'] if r.get('f') == f]
        iv, lastpay = [], None
        for a, z in zip(vs, vs[1:]):
            dt = (z['g'] - a['g']) / day_s
            passive = (_num(a.get('p')) or 0) / 100.0 * dt
            resid = (_num(z['h']) or 0) - (_num(a['h']) or 0) - passive
            td = (_num(a.get('td')) or 0) / 100.0
            crossed = bool(a.get('tx')) or td <= dt
            n = sum(1 for c in caps if c.get('f') == f and a['g'] < c['g'] <= z['g'])
            src = defaultdict(float)
            for x in adds:
                if a['g'] < x['g'] <= z['g']:
                    src[x.get('src')] += (_num(x.get('v')) or 0) / 100.0
            pay = sum(src.values())
            rec = {'g0': a['g'], 'g1': z['g'], 'h0': a['h'], 'h1': z['h'], 'passive': passive, 'residual': resid,
                   'tax_crossing': crossed, 'captures': n, 'payments': dict(src)}
            if has_add:
                level = resid - pay
                rec.update(basis='hadd', level_change=level, tax_paid=src.get('ImperialTaxPaid', 0.0),
                           unexplained=(level - n * village) if village is not None else (level if n == 0 else None))
                kind = 'tax' if src.get('ImperialTaxPaid') else 'event' if pay > 0 else 'passive'
                if level > ONE_OFF:
                    kind = kind if kind != 'passive' else 'gain'
                elif level < -ONE_OFF:
                    kind = 'loss' if kind == 'passive' else kind
                rec['loss'] = level < -ONE_OFF
            else:
                kind = 'passive'
                if crossed and resid >= TAX_TOL * TAX:
                    kind = 'tax'
                elif resid < -ONE_OFF:
                    kind = 'loss'
                elif resid > ONE_OFF:
                    kind = 'gain'
                rec.update(basis='no hadd rows', tax_remainder=resid - TAX if kind == 'tax' else None)
            rec['kind'] = kind
            if kind == 'tax':
                s0, s1 = _before(snaps[f], a['g']), _after(snaps[f], z['g'])
                rec['spice'] = {'before': s0.get('spi') if s0 else None, 'after': s1.get('spi') if s1 else None}
                lastpay = z['g']
            elif (kind == 'loss' or rec.get('loss')) and lastpay is not None:
                rec['days_after_payment'] = (a['g'] - lastpay) / day_s
            iv.append(rec)
        out[f] = {'rows': len(vs), 'intervals': iv, 'by_kind': dict(Counter(i['kind'] for i in iv))}
    return out


PARTS = {'research': lambda r: {'research': research(r), 'first_use': first_use(r)}, 'build': build, 'gear': gear,
         'economy': economy, 'heg': heg}


def load_rows(path):
    """(usable rows of KINDS, schema) of one archive or log (the way tools/tradeledger.py reads it)."""
    import aireport
    import logarchive
    path = Path(path)
    raw = path.read_bytes()
    schema = logarchive.log_schema(path, logarchive.inspect_archive(path, raw))
    want = tuple('AIMOD {e : %s,' % k for k in KINDS)
    lines = [ln if any(w in ln for w in want) else '' for ln in raw.decode('utf-8', errors='replace').splitlines()]
    rows = logdata.prepare(aireport.parse_lines(lines), schema)
    return [e for e in rows if logdata.usable(e)], schema


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('logs', nargs='+')
    ap.add_argument('--part', choices=sorted(PARTS))
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    for path in args.logs:
        rows, _ = load_rows(path)
        sessions = defaultdict(list)
        for r in rows:
            sessions[r['_session']].append(r)
        for sid, rs in sessions.items():
            rs.sort(key=lambda r: r['g'])
            res = {n: fn(rs) for n, fn in PARTS.items() if not args.part or n == args.part}
            print(json.dumps({'path': str(path), 'session': sid, **res}, default=str) if args.json
                  else '%s session %s: %s' % (Path(path).name, sid, {n: (len(v) if hasattr(v, '__len__') else v) for n, v in res.items()}))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
