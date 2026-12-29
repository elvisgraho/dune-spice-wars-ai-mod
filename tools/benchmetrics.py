"""Benchmark metrics of one archived match, and the paired comparison of two arms (docs/TESTBED.md "Benchmark").

    benchmetrics.py LOG [--json]     per-faction metrics of one archive (work/logs/*.log)

Every metric reads rows the game writes for every AI faction (hook rows: `snap`, `order`, `end`, `odead`, `fight`, `pick`...),
so a faction on vanilla AI (switch VANILLA_FACTIONS) is measured the same way. Reused: logdata.load_events (the rows and
validation `mod log` uses), scorecard.siege_outcomes (launched / ended sieges, armies dead on missions), razecheck's base
series (base percent from `bcamp` rows). Definitions sit on each function; units are game seconds (`g`) unless named."""
import argparse
import bisect
import collections
import json
import math
import random
import statistics
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import logdata  # noqa: E402
import razecheck  # noqa: E402
import scorecard  # noqa: E402

OWN_KINDS = ('pick', 'fightb', 'phase', 'acand', 'wrank', 'bres', 'heal', 'tension', 'raid', 'capl', 'bcamp')
KINDS = ('snap', 'order', 'end', 'odead', 'fight', 'weaten', 'selfsup') + OWN_KINDS
SIEGE = frozenset({'Annex', 'Pillage', 'Raze', 'Liberate', 'PillageSietch', 'Dismantle'})
CHECK_MIN = (10, 20, 30, 45, 60, 90, 120)  # game minutes at which a series is read
CHECK_WIN = 150   # s: a checkpoint reads the snaps within this of it
STEP = 30         # s: territory is sampled this often
INC_FROM = 300    # s: income statistics skip the opening (start stock, no villages yet)
ELIM_GAP = 90     # s: a faction whose last `snap` is this much older than the match's last one is out
EPISODE_GAP = 120  # s: siege orders on one village this close together are one threat
RESP_R = 300      # a defense order / fight this close to the threatened village answers the threat
RESP_PRE = 60     # s: a response up to this long before the threat row counts as already there (latency 0)
RESP_WINDOW = 600  # s: no response by then = unanswered (latency censored at this)


def _g(e):
    return float(e.get('g') or 0)


def _median(xs):
    return statistics.median(xs) if xs else None


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def _slope(xs, ys):
    """Least-squares slope of ys over xs, None under 3 points."""
    if len(xs) < 3:
        return None
    mx, my = _mean(xs), _mean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else None


def load(path):
    """(events, dropped) of the match in one archive: the session with most `snap` rows (a log can hold several)."""
    events, dropped = logdata.load_events(path, KINDS)
    counts = collections.Counter(e['_session'] for e in events if e.get('e') == 'snap')
    if not counts:
        return events, dropped
    best = counts.most_common(1)[0][0]
    return [e for e in events if e['_session'] == best], dropped


def village_chains(events):
    """{village id: [(g, owner)]}: every row that carries a village entity (`k` Village, with `o` = owner then, null =
    neutral) is an observation of its owner at that row's g; consecutive equal owners merge. A change between two
    observations is attributed to the later one, so a village that changes hands unobserved is missed."""
    obs = collections.defaultdict(list)
    for e in events:
        g = _g(e)
        for v in e.values():
            if isinstance(v, dict) and v.get('k') == 'Village' and v.get('id') is not None and 'o' in v:
                obs[int(v['id'])].append((g, v['o']))
    chains = {}
    for vid, rows in obs.items():
        rows.sort(key=lambda r: r[0])
        chain = []
        for g, o in rows:
            if not chain or chain[-1][1] != o:
                chain.append((g, o))
        chains[vid] = chain
    return chains


def territory(chains, facs, g_end):
    """Per faction: villages held at the end / peak / at each checkpoint (by the last observation at or before it),
    village-minutes held, villages gained (a chain entry whose owner is f), lost (f held it, someone else, or nobody,
    holds it next), lost to an enemy faction, and retention = held at end / peak."""
    times = [i * STEP for i in range(int(g_end // STEP) + 1)]
    series = {f: [0] * len(times) for f in facs}
    gained = collections.Counter()
    lost = collections.Counter()
    lost_enemy = collections.Counter()
    for chain in chains.values():
        gs = [g for g, _ in chain]
        prev = None
        for g, o in chain:
            if o in series:
                gained[o] += 1
            if prev in series:
                lost[prev] += 1
                if o is not None:
                    lost_enemy[prev] += 1
            prev = o
        for i, t in enumerate(times):
            j = bisect.bisect_right(gs, t) - 1
            if j >= 0 and chain[j][1] in series:
                series[chain[j][1]][i] += 1
    out = {}
    for f in facs:
        s = series[f]
        peak = max(s, default=0)
        at = {m: s[min(len(s) - 1, int(m * 60 // STEP))] for m in CHECK_MIN if m * 60 <= g_end}
        out[f] = {'villages_end': s[-1] if s else 0, 'villages_peak': peak, 'villages_at': at,
                  'village_min': sum(s) * STEP / 60, 'gained': gained[f], 'lost': lost[f], 'lost_enemy': lost_enemy[f],
                  'retention': (s[-1] / peak) if peak else None}
    return out


def economy(rows, g_end):
    """From one faction's daily `snap` rows. inc = `soln`, the net Solari production the game reports (per game day;
    production minus unit upkeep, so it can be negative). inc_mean over [INC_FROM, end], inc_end over the last 6 snaps,
    inc_slope in Solari/day per game hour (least squares over [INC_FROM, end]), inc_at / structs_at: means of the snaps
    within CHECK_WIN of a checkpoint. structs counts every structure (villages, buildings), not villages only."""
    def at(key):
        out = {}
        for m in CHECK_MIN:
            vals = [r[key] for r in rows if abs(_g(r) - m * 60) <= CHECK_WIN and isinstance(r.get(key), (int, float))]
            if vals:
                out[m] = _mean(vals)
        return out

    late = [r for r in rows if _g(r) >= INC_FROM and isinstance(r.get('soln'), (int, float))]
    last = [r for r in rows if isinstance(r.get('soln'), (int, float))][-6:]
    return {'inc_mean': _mean([r['soln'] for r in late]), 'inc_end': _mean([r['soln'] for r in last]),
            'inc_slope': (lambda s: None if s is None else s * 3600)(_slope([_g(r) for r in late], [r['soln'] for r in late])),
            'inc_at': at('soln'), 'structs_at': at('structs'),
            'structs_end': rows[-1].get('structs') if rows else None, 'cp_end': rows[-1].get('cp') if rows else None,
            'mpn_mean': _mean([r['mpn'] for r in rows if _g(r) >= INC_FROM and isinstance(r.get('mpn'), (int, float))]),
            'sol_end': rows[-1].get('sol') if rows else None}


def responsiveness(events, g_end):
    """Threat to response, per defending faction. Threat: a Military siege order (Annex, Pillage, Raze, Liberate...) by
    another faction on a village whose owner `o` is us; orders on the same village less than EPISODE_GAP apart are one
    threat. Response: our first `Defense` order or Military ArmyFight order whose target lies within RESP_R of the
    village, or our first `fight` row (a warzone started) within RESP_R, from RESP_PRE s before the threat to
    RESP_WINDOW s after. latency = response g - threat g (0 if it came first); none = unanswered, counted at
    RESP_WINDOW in the median; a threat with no response and less than RESP_WINDOW left in the match is dropped
    (its window is cut off). The opportunity side has no arm-agnostic row (our own `acand` / `strat` rows are absent
    on a vanilla faction), so it is not measured."""
    resp = collections.defaultdict(list)
    threats = []
    last = {}
    for e in sorted((e for e in events if e.get('e') in ('order', 'fight')), key=_g):
        f, t = e.get('f'), e.get('tgt')
        if e['e'] == 'fight':
            if isinstance(e.get('wx'), (int, float)):
                resp[f].append((_g(e), e['wx'], e['wy']))
        elif not logdata.refused_order(e) and isinstance(t, dict) and isinstance(t.get('x'), (int, float)):
            typ = str(e.get('type'))
            if typ.startswith('Defense') or (typ == 'Military' and e.get('act') == 'ArmyFight'):
                resp[f].append((_g(e), t['x'], t['y']))
            elif typ == 'Military' and e.get('sa') in SIEGE and t.get('k') == 'Village' and t.get('o') not in (None, f):
                key = (t['o'], t['id'])
                if _g(e) - last.get(key, -1e9) > EPISODE_GAP:
                    threats.append((t['o'], _g(e), t['x'], t['y']))
                last[key] = _g(e)
    per = collections.defaultdict(list)
    for f, g0, x, y in threats:
        lat = None
        for g, rx, ry in resp[f]:
            if g0 - RESP_PRE <= g <= g0 + RESP_WINDOW and math.hypot(rx - x, ry - y) <= RESP_R:
                lat = max(0.0, g - g0)
                break
        if lat is not None or g0 + RESP_WINDOW <= g_end:
            per[f].append(lat)
    out = {}
    for f, lats in per.items():
        out[f] = {'thr_n': len(lats), 'thr_answered': sum(x is not None for x in lats),
                  'resp_median': _median([RESP_WINDOW if x is None else x for x in lats]),
                  'resp_unanswered': sum(x is None for x in lats) / len(lats)}
    return out


def objectives(events):
    """Siege orders per faction (scorecard.siege_outcomes): launched, ended, ok = end `Success`, cancel, fast = cancelled
    within scorecard.FAST_S of launch; rate = ok / ended; annex_*: the same for Annex; base_kills = Raze ends `Success`
    on a target that is not a village (a main base), each order once."""
    sieges, dead = scorecard.siege_outcomes(events)
    out = {}
    for f, c in sieges.items():
        ended = sum(n for (a, why), n in c.items() if why not in ('launch', 'fast'))
        ok = sum(n for (a, why), n in c.items() if why == 'Success')
        ao = c[('Annex', 'Success')]
        aend = sum(n for (a, why), n in c.items() if a == 'Annex' and why not in ('launch', 'fast'))
        out[f] = {'launched': sum(n for (a, why), n in c.items() if why == 'launch'), 'ended': ended, 'ok': ok,
                  'cancel': sum(n for (a, why), n in c.items() if why == 'Cancel'),
                  'fast': sum(n for (a, why), n in c.items() if why == 'fast'),
                  'rate': ok / ended if ended else None, 'annex_ok': ao, 'annex_rate': ao / aend if aend else None}
    seen = set()
    kills = collections.Counter()
    for e in events:
        t = e.get('tgt')
        if e.get('e') == 'end' and e.get('sa') == 'Raze' and e.get('why') == 'Success' and isinstance(t, dict) \
                and t.get('k') != 'Village' and e.get('oid') not in seen:
            seen.add(e.get('oid'))
            kills[e.get('f')] += 1
    for f in set(out) | set(kills):
        out.setdefault(f, {})['base_kills'] = kills[f]
    return out, dead


def base_hp(events):
    """{owner: lowest percent of one of its main bases seen in `bcamp` rows (100 = never hit; None = no rows)}."""
    owner = {}
    for e in razecheck._bcamp(events):
        t = e.get('tgt')
        if isinstance(t, dict) and t.get('id') is not None:
            owner[t['id']] = t.get('o')
    out = {}
    for bid, ser in razecheck._base_series(events).items():
        if owner.get(bid):
            out[owner[bid]] = min(out.get(owner[bid], 100.0), min(p for _, p in ser))
    return out


def seating(events):
    """{faction: (x, y)}: the first `selfsup` army of each AI faction at g < 2 (its main base). The human slot's
    faction has no row until `ai true`; the check is whether a rotation moved the bases."""
    out = {}
    for e in events:
        a = e.get('a')
        if e.get('e') == 'selfsup' and _g(e) < 2 and e.get('f') not in out and isinstance(a, dict) and 'x' in a:
            out[e['f']] = (round(a['x'] / 20) * 20, round(a['y'] / 20) * 20)
    return out


def metrics(events, horizon=None, outcome=None):
    """{'match': {...}, 'factions': {f: {...}}} of one match, read up to `horizon` game minutes (None = the whole log; runs
    of one comparison are read at one horizon, because their game time per real minute differs). Outcome: alive = the faction's last `snap` is within
    ELIM_GAP of the match's last one; out_g = its last snap g if not (a defeated faction's daily update stops: unverified,
    no archive has one); winner = the only faction alive, else None; place = rank by villages at the end (ties by
    structures, then armies); won / top are 0-1 indicators (won = sole snapshot survivor, top = place 1). Those, `alive`
    and `place` are DIAGNOSTICS inferred from snapshots: they establish no victory. The result is `win`: from `outcome` (the
    run's tools/matchoutcome.py record, read from the `win` row) 1 for the verified winner, 0 for each other participant of a
    verified win, None for every faction when the game was a milestone or censored (a null reward, never a loss)."""
    if horizon:
        events = [e for e in events if _g(e) <= horizon * 60]
    snaps = collections.defaultdict(list)
    for e in events:
        if e.get('e') == 'snap' and e.get('f'):
            snaps[e['f']].append(e)
    for rows in snaps.values():
        rows.sort(key=_g)
    facs = sorted(snaps)
    if not facs:
        return {'match': {'error': 'no snap rows'}, 'factions': {}}
    g_end = max(_g(r[-1]) for r in snaps.values())
    t_rows = [(r['t'], _g(r)) for rows in snaps.values() for r in rows[:1] + rows[-1:] if 't' in r]
    t0, t1 = min(t_rows), max(t_rows, key=lambda x: x[1])
    rate = (t1[1] - t0[1]) / (t1[0] - t0[0]) if t1[0] > t0[0] else None
    terr = territory(village_chains(events), facs, g_end)
    obj, dead = objectives(events)
    resp = responsiveness(events, g_end)
    hp = base_hp(events)
    eaten = collections.Counter(e.get('o') for e in events if e.get('e') == 'weaten')
    seat = seating(events)
    out = {}
    for f in facs:
        rows = snaps[f]
        m = {'alive': int(_g(rows[-1]) >= g_end - ELIM_GAP), 'last_g': _g(rows[-1])}
        m.update(terr[f])
        m.update(economy(rows, g_end))
        hours = max(g_end, 1) / 3600
        m.update({'dead': dead[f], 'dead_per_h': dead[f] / hours, 'worm_eaten': eaten[f],
                  'armies_peak': max(r.get('armies') or 0 for r in rows), 'armies_end': rows[-1].get('armies'),
                  'base_hp_min': hp.get(f)})
        m.update({f'siege_{k}': v for k, v in obj.get(f, {}).items()})
        m.update({k: v for k, v in resp.get(f, {}).items()} or {'thr_n': 0})
        m['seat'] = seat.get(f)
        out[f] = m
    order = sorted(facs, key=lambda f: (-out[f]['villages_end'], -(out[f]['structs_end'] or 0), -(out[f]['armies_end'] or 0)))
    alive = [f for f in facs if out[f]['alive']]
    for i, f in enumerate(order):
        out[f]['place'] = i + 1
        out[f]['top'] = int(i == 0 and out[f]['alive'])
        out[f]['won'] = int(len(alive) == 1 and f in alive)
        reward = (outcome or {}).get('reward')
        out[f]['win'] = reward.get(f) if isinstance(reward, dict) else None
    return {'match': {'g_end': g_end, 'rate': rate, 'alive': alive, 'winner_inferred': alive[0] if len(alive) == 1 else None,
                      'outcome': (outcome or {}).get('category'), 'outcome_reason': (outcome or {}).get('reason'),
                      'winner': (outcome or {}).get('winner') if (outcome or {}).get('category') == 'win' else None,
                      'out': {f: out[f]['last_g'] for f in facs if not out[f]['alive']}},
            'factions': out}


# ---- comparison -----------------------------------------------------------------------------------------------------

# (key, label, better): better 1 = higher is better, -1 = lower, 0 = no direction
HEADLINE = (
    ('win', 'verified win (win row, blk 0)', 1), ('won', 'sole snapshot survivor (diagnostic)', 1), ('top', 'ends first on villages', 1), ('alive', 'survived', 1),
    ('villages_end', 'villages at end', 1), ('villages_peak', 'villages peak', 1), ('retention', 'retention (end / peak)', 1),
    ('lost', 'villages lost', -1), ('lost_enemy', 'villages lost to an enemy', -1), ('village_min', 'village-minutes held', 1),
    ('inc_mean', 'net Solari income, mean', 1), ('inc_end', 'net Solari income, last 6 days', 1),
    ('inc_slope', 'income slope (per game h)', 1), ('structs_end', 'structures at end', 1),
    ('dead_per_h', 'armies dead on missions per game h', -1), ('armies_end', 'armies at end', 1),
    ('siege_rate', 'siege completion (ok / ended)', 1), ('siege_annex_rate', 'Annex completion', 1),
    ('siege_launched', 'sieges launched', 0), ('siege_base_kills', 'main bases razed', 1),
    ('base_hp_min', 'own base lowest hp %', 1), ('resp_median', 'threat response latency, median s', -1),
    ('resp_unanswered', 'threats unanswered (share)', -1))
BOOT = 4000
PERM = 20000


def _boot_ci(diffs, rng):
    means = sorted(_mean([rng.choice(diffs) for _ in diffs]) for _ in range(BOOT))
    return means[int(0.025 * BOOT)], means[int(0.975 * BOOT) - 1]


def _perm_p(diffs, rng):
    """Two-sided sign-flip test of mean difference 0: exact up to 14 pairs, else PERM random flips."""
    obs = abs(sum(diffs))
    n = len(diffs)
    if n <= 14:
        hits = sum(abs(sum(d if (mask >> i) & 1 else -d for i, d in enumerate(diffs))) >= obs - 1e-12 for mask in range(2 ** n))
        return hits / 2 ** n
    hits = sum(abs(sum(d if rng.random() < 0.5 else -d for d in diffs)) >= obs - 1e-12 for _ in range(PERM))
    return (hits + 1) / (PERM + 1)


def compare(units, arm_a, arm_b, keys=None, seed=12345):
    """units: [{'unit': hashable pairing key, 'arm': name, 'm': {metric: value}}]. A unit that has both arms is a pair
    (several records of one unit and arm average first). Per metric: n pairs, mean of A and B, mean difference B - A,
    its sd, a 95% bootstrap interval, a sign-flip p, n_needed (pairs for the same effect at 80% power ~ (2.8 sd / d)^2),
    and a verdict: `noise` when the interval holds 0 and p >= 0.1, `B better` / `B worse` by the metric's direction
    otherwise (`B higher` / `B lower` when it has none). Fewer than 5 pairs is `n<5`, never a verdict."""
    rng = random.Random(seed)
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    for u in units:
        by[(u['unit'], u['arm'])]['rows'].append(u['m'])
    rows = []
    for key, label, better in HEADLINE:
        if keys and key not in keys:
            continue
        va, vb = {}, {}
        for (unit, arm), d in by.items():
            if arm not in (arm_a, arm_b):
                continue
            vals = [m[key] for m in d['rows'] if isinstance(m.get(key), (int, float)) and not isinstance(m.get(key), bool)]
            if vals:
                (va if arm == arm_a else vb)[unit] = _mean(vals)
        pairs = sorted(set(va) & set(vb), key=str)
        diffs = [vb[u] - va[u] for u in pairs]
        row = {'key': key, 'label': label, 'n': len(pairs), 'a': _mean([va[u] for u in pairs]),
               'b': _mean([vb[u] for u in pairs]), 'sd_a': statistics.pstdev([va[u] for u in pairs]) if pairs else None,
               'sd_b': statistics.pstdev([vb[u] for u in pairs]) if pairs else None}
        if len(pairs) < 5:
            row.update(diff=_mean(diffs), verdict='n<5')
        else:
            lo, hi = _boot_ci(diffs, rng)
            p = _perm_p(diffs, rng)
            d, sd = _mean(diffs), statistics.stdev(diffs)
            noise = lo <= 0 <= hi and p >= 0.1
            row.update(diff=d, sd=sd, lo=lo, hi=hi, p=p, n_needed=None if not d else math.ceil((2.8 * sd / abs(d)) ** 2))
            row['verdict'] = 'noise' if noise else (('B better' if d * better > 0 else 'B worse') if better
                                                    else ('B higher' if d > 0 else 'B lower'))
        rows.append(row)
    return rows


def compare_by_seed(units, arm_a, arm_b, keys=None, seed=12345, seed_fn=None):
    """Aggregate paired differences WITHIN seed (map) before estimating uncertainty across maps.
    Never treats multiple faction differences from the same map as independent samples.

    units: [{'unit': hashable pairing key, 'arm': name, 'm': {metric: value}, optional 'seed': seed}].
    seed_fn: extracts map seed from a unit dict (defaults to `u['seed']` if present, else `u['unit'][1]`).
    Returns one row per metric with `n_maps` (number of paired seeds), `n_units` (paired units), `a`, `b`, `diff`,
    `seed_diffs` ({seed: mean_diff}), `exploratory` (True when n_maps < 5), and CI/p only when n_maps >= 5."""
    rng = random.Random(seed)
    by = collections.defaultdict(lambda: collections.defaultdict(list))
    unit_seed = {}
    for u in units:
        key_u = u['unit']
        by[(key_u, u['arm'])]['rows'].append(u['m'])
        if key_u not in unit_seed:
            if seed_fn is not None:
                unit_seed[key_u] = seed_fn(u)
            elif 'seed' in u:
                unit_seed[key_u] = u['seed']
            elif isinstance(key_u, (tuple, list)) and len(key_u) >= 2:
                unit_seed[key_u] = key_u[1]
            else:
                unit_seed[key_u] = key_u
    rows = []
    for key, label, better in HEADLINE:
        if keys and key not in keys:
            continue
        va, vb = {}, {}
        for (unit, arm), d in by.items():
            if arm not in (arm_a, arm_b):
                continue
            vals = [m[key] for m in d['rows'] if isinstance(m.get(key), (int, float)) and not isinstance(m.get(key), bool)]
            if vals:
                (va if arm == arm_a else vb)[unit] = _mean(vals)
        pairs = sorted(set(va) & set(vb), key=str)
        by_seed_a = collections.defaultdict(list)
        by_seed_b = collections.defaultdict(list)
        by_seed_d = collections.defaultdict(list)
        for u in pairs:
            sd_key = unit_seed[u]
            by_seed_a[sd_key].append(va[u])
            by_seed_b[sd_key].append(vb[u])
            by_seed_d[sd_key].append(vb[u] - va[u])
        seeds = sorted(by_seed_d, key=str)
        seed_a = {s: _mean(by_seed_a[s]) for s in seeds}
        seed_b = {s: _mean(by_seed_b[s]) for s in seeds}
        seed_diffs = {s: _mean(by_seed_d[s]) for s in seeds}
        diffs = [seed_diffs[s] for s in seeds]
        n_maps = len(seeds)
        row = {
            'key': key, 'label': label, 'n': n_maps, 'n_maps': n_maps, 'n_units': len(pairs),
            'a': _mean([seed_a[s] for s in seeds]), 'b': _mean([seed_b[s] for s in seeds]),
            'sd_a': statistics.pstdev([seed_a[s] for s in seeds]) if seeds else None,
            'sd_b': statistics.pstdev([seed_b[s] for s in seeds]) if seeds else None,
            'seed_diffs': seed_diffs, 'exploratory': n_maps < 5,
        }
        if n_maps == 0:
            row.update(diff=None, verdict='no_pairs')
        elif n_maps < 5:
            row.update(diff=_mean(diffs), verdict=f'exploratory ({n_maps} maps)')
        else:
            lo, hi = _boot_ci(diffs, rng)
            p = _perm_p(diffs, rng)
            d, sd = _mean(diffs), statistics.stdev(diffs)
            noise = lo <= 0 <= hi and p >= 0.1
            row.update(diff=d, sd=sd, lo=lo, hi=hi, p=p, n_needed=None if not d else math.ceil((2.8 * sd / abs(d)) ** 2))
            row['verdict'] = 'noise' if noise else (('B better' if d * better > 0 else 'B worse') if better
                                                    else ('B higher' if d > 0 else 'B lower'))
        rows.append(row)
    return rows


def format_compare_by_seed(rows, arm_a, arm_b):
    out = [f"{'metric':38} {'maps':>4} {'units':>5} {arm_a:>9} {arm_b:>9} {'diff B-A':>9} {'95% CI / per-seed':>26} {'p':>5}  verdict"]
    for r in rows:
        if r.get('exploratory') and r.get('seed_diffs'):
            sd_str = ', '.join(f'{s}:{d:+.2f}' for s, d in r['seed_diffs'].items())
        elif 'lo' in r:
            sd_str = f"[{_f(r.get('lo'))}, {_f(r.get('hi'))}]"
        else:
            sd_str = ''
        out.append(f"{r['label']:38} {r['n_maps']:>4} {r['n_units']:>5} {_f(r['a']):>9} {_f(r['b']):>9} "
                   f"{_f(r.get('diff')):>9} {sd_str:>26} {_f(r.get('p'), 3):>5}  {r['verdict']}")
    return '\n'.join(out)


def repeat_spread(units, keys=None):
    """{metric: pooled sd} of records that share a unit and an arm (reps of one setup): the match-to-match noise at an
    identical (scenario, seed, seating, faction). None for a metric with no such group."""
    by = collections.defaultdict(list)
    for u in units:
        by[(u['unit'], u['arm'])].append(u['m'])
    out = {}
    for key, _, _ in HEADLINE:
        if keys and key not in keys:
            continue
        var = []
        for recs in by.values():
            vals = [m[key] for m in recs if isinstance(m.get(key), (int, float)) and not isinstance(m.get(key), bool)]
            if len(vals) > 1:
                var.append(statistics.variance(vals))
        out[key] = math.sqrt(_mean(var)) if var else None
    return out


def _f(x, nd=2):
    return '-' if x is None else (str(int(x)) if isinstance(x, int) or (isinstance(x, float) and x == int(x) and abs(x) > 99) else f'{x:.{nd}f}')


def format_compare(rows, arm_a, arm_b):
    out = [f"{'metric':38} {'n':>3} {arm_a:>10} {arm_b:>10} {'diff B-A':>9} {'95% CI':>17} {'p':>5} {'n need':>6}  verdict"]
    for r in rows:
        ci = f"[{_f(r.get('lo'))}, {_f(r.get('hi'))}]" if 'lo' in r else ''
        out.append(f"{r['label']:38} {r['n']:>3} {_f(r['a']):>10} {_f(r['b']):>10} {_f(r.get('diff')):>9} {ci:>17} "
                   f"{_f(r.get('p'), 3):>5} {_f(r.get('n_needed')):>6}  {r['verdict']}")
    return '\n'.join(out)


def format_one(res):
    mt = res['match']
    if 'error' in mt:
        return mt['error']
    out = [f"match: {mt['g_end'] / 60:.1f} game min, {mt['rate'] or 0:.2f} game s per real s, alive {', '.join(mt['alive'])}"
           f", verified winner {mt.get('winner') or 'none'} (outcome {mt.get('outcome') or 'unread'}; sole snapshot survivor "
           f"{mt['winner_inferred'] or 'none'}, a diagnostic)" + (f", out {mt['out']}" if mt['out'] else '')]
    cols = [('alive', 'alive'), ('place', 'place'), ('villages_end', 'vil'), ('villages_peak', 'peak'), ('gained', 'gain'),
            ('lost', 'lost'), ('retention', 'ret'), ('inc_mean', 'inc mean'), ('inc_end', 'inc end'), ('inc_slope', 'slope/h'),
            ('structs_end', 'structs'), ('dead', 'dead'), ('armies_end', 'armies'), ('siege_launched', 'sieges'),
            ('siege_ok', 'ok'), ('siege_rate', 'rate'), ('siege_base_kills', 'bkill'), ('base_hp_min', 'basehp'),
            ('thr_n', 'threats'), ('thr_answered', 'answd'), ('resp_median', 'resp s')]
    out.append(f"{'':10}" + ''.join(f'{h:>9}' for _, h in cols))
    for f, m in sorted(res['factions'].items()):
        out.append(f'{f:10}' + ''.join(f'{_f(m.get(k), 1):>9}' for k, _ in cols))
    for key in ('villages_at', 'inc_at', 'structs_at'):
        out.append(f'{key}: ' + '; '.join(f"{f} " + ' '.join(f'{k}m:{_f(v, 0)}' for k, v in m.get(key, {}).items())
                                          for f, m in sorted(res['factions'].items())))
    out.append('seat: ' + ', '.join(f'{f} {m["seat"]}' for f, m in sorted(res['factions'].items()) if m.get('seat')))
    return '\n'.join(out)


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('log')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv[1:])
    events, dropped = load(args.log)
    if dropped:
        print('left out: ' + ', '.join(f'{n} {k}' for k, n in sorted(dropped.items())) + ' rows', file=sys.stderr)
    import matchoutcome
    sessions = matchoutcome.analyze_archive(args.log)['sessions']
    sid = events[0]['_session'] if events else None
    res = metrics(events, outcome=next((x for x in sessions if x['session'] == sid), None))
    print(json.dumps(res, indent=1, default=str) if args.json else format_one(res))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
