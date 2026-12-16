"""Grades the `raze` match table in progress.md ("Next match checks") from one match log.

`grade(events)` returns one dict per table row: {check, verdict: pass|fail|no-data, evidence, ungraded}.
- pass: every gradable part of the row met its threshold, and the row had data.
- fail: a gradable part missed its threshold (the evidence names event times `g` and ids).
- no-data: the log has no row the check could be judged on (for example no `direct` row).
- ungraded: the parts of the row that compare against an earlier match ("base damage improves", "enemy losses
  improve"). No baseline is stored, so the tool prints the measured numbers and leaves the comparison to a human.
  A `pass` with a non-empty `ungraded` list is not a full pass: keep the row until the comparison is done.

Clocks are game seconds (`g`). Events come from `logdata.load_events` (the rows and line numbers `mod log`
uses; one match: the CLI picks the session with the most `bcamp` rows). Constants are imported from the rule modules, so they follow a retune.

CLI: python tools/razecheck.py <archive.log>   (one line per check; exit 0 whatever the verdicts)
"""
import collections
import math
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import logdata  # noqa: E402

PASS, FAIL, NODATA = 'pass', 'fail', 'no-data'
KINDS = ('bcamp', 'dact', 'opcast', 'trap', 'odead', 'end', 'focus', 'window')

PASS_GAP = 1.0        # s: bkcamp commands of one faction closer together than this are one campaign pass
BASE_NEAR = 100       # a Move whose point lies this close to the base "walks at the base"
OBJ_FAR = 150         # ... and this far from the wave's objective
FOCUS_WINDOW = 10     # s
FOCUS_MAX_TARGETS = 2
FOCUS_MIN_ATTACKERS = 3   # a window with fewer attackers is no focus-fire situation
FOCUS_SHARE = 0.8     # grader's choice for "concentrate": this share of windows must have <= 2 targets
FOCUS_CELL = 250      # map units: the attacker's position cell stands in for its zone (`dact` carries no zone)
OP_COINCIDE_T = 30    # s: Defense Breaches cast and base attack rows this close are coincident
SIEGE_GAP = 30        # s: two `bcp` rows of one base further apart than this are not one siege step
LOSS_R = 250          # a coalition army that died this close to the base died at its siege
OP_EFFECT_W = 120     # s: damage window before / after the cast
BREACH_OPS = ('MDefenseSabotage', 'MDefenseBreaches')   # the base-kill op (rules/thresholds.py BK_OPS)


def _result(check, verdict, evidence, ungraded=()):
    return {'check': check, 'verdict': verdict, 'evidence': evidence, 'ungraded': list(ungraded)}


def _g(e):
    return float(e.get('g') or 0)


def _ent(e, key):
    v = e.get(key)
    return v if isinstance(v, dict) else {}


def _d(ax, ay, bx, by):
    return math.hypot(ax - bx, ay - by)


def _pos(d):
    x, y = d.get('x'), d.get('y')
    return (x, y) if isinstance(x, (int, float)) and isinstance(y, (int, float)) else None


def _dist(a, b):
    pa, pb = _pos(a), _pos(b)
    return _d(*pa, *pb) if pa and pb else None


def _name(d):
    return f"{d.get('p') or d.get('k') or '?'}#{int(d['id']) if d.get('id') is not None else '?'}"


def _passes(events, faction_rows):
    """Group a faction's rows (time ordered) into campaign passes: rows less than PASS_GAP apart."""
    out, cur = [], []
    for e in faction_rows:
        if cur and _g(e) - _g(cur[-1]) > PASS_GAP:
            out.append(cur)
            cur = []
        cur.append(e)
    if cur:
        out.append(cur)
    return out


def _bcamp(events, act=None):
    return [e for e in events if e.get('e') == 'bcamp' and (act is None or e.get('act') == act)]


def _bk_dact(events):
    return [e for e in events if e.get('e') == 'dact' and str(e.get('src', '')).startswith('bkcamp')]


def _by_faction(rows):
    d = collections.defaultdict(list)
    for e in rows:
        d[e.get('f')].append(e)
    return d


def _base_hp(events):
    """First and last base hp (percent) per faction from `bcamp` rows that carry one."""
    out = {}
    for f, rows in _by_faction([e for e in _bcamp(events) if isinstance(e.get('hp'), (int, float))]).items():
        out[f] = (rows[0]['hp'], rows[-1]['hp'], _g(rows[0]), _g(rows[-1]))
    return out


def check_one_wave_objective(events):
    """`dob`: passes in which a member's wave attacked more than one target, and Moves toward the base while the
    wave's objective was elsewhere.

    A pass is the member's `dact` commands from `bkcamp` (src `bkcamp.*`) less than PASS_GAP s apart that also
    contain a `bcamp direct` row (the raze wave logic ran). Pass when, over all such passes: (1) the ArmyFight /
    ArmySiege commands name one target id each pass, and (2) no Move sends an army to a point within BASE_NEAR of
    the base and farther than OBJ_FAR from the pass's non-base target. Fail on any pass that breaks (1) or (2).
    No-data when no pass has both a `direct` row and an attack command.
    Not graded: "base damage improves" (needs an earlier match); the base hp series is reported."""
    name = 'One wave objective (dob)'
    ungraded = ['base damage improves (no baseline)']
    directs = _by_faction(_bcamp(events, 'direct'))
    cmds = _by_faction(_bk_dact(events))
    split, walk, passes = [], [], 0
    for f, drows in directs.items():
        for p in _passes(events, cmds.get(f, [])):
            g0, g1 = _g(p[0]), _g(p[-1])
            dr = next((d for d in drows if g0 - PASS_GAP <= _g(d) <= g1 + PASS_GAP), None)
            attacks = [e for e in p if e.get('k') in ('ArmyFight', 'ArmySiege') and _ent(e, 'tgt').get('id') is not None]
            if dr is None or not attacks:
                continue
            passes += 1
            base = _ent(dr, 'tgt')
            ids = {_ent(e, 'tgt')['id'] for e in attacks}
            if len(ids) > 1:
                split.append(f"{f} g={g0:.0f} {len(ids)} targets {sorted(int(i) for i in ids)}")
            elsewhere = [_ent(e, 'tgt') for e in attacks if _ent(e, 'tgt').get('id') != base.get('id')]
            if not elsewhere:
                continue
            obj = elsewhere[0]
            for e in p:
                if e.get('k') != 'Move' or not isinstance(e.get('requestedX'), (int, float)):
                    continue
                req = {'x': e['requestedX'], 'y': e['requestedY']}
                db, do = _dist(req, base), _dist(req, obj)
                if db is not None and do is not None and db <= BASE_NEAR and do > OBJ_FAR:
                    walk.append(f"{f} g={_g(e):.0f} army {_name(_ent(e, 'a'))} to base while objective {_name(obj)}")
    hp = _base_hp(events)
    hps = ', '.join(f"{f} {a:.0f}->{b:.0f}% over g {g0:.0f}-{g1:.0f}" for f, (a, b, g0, g1) in sorted(hp.items()))
    ev = f"{passes} raze passes; {len(split)} split, {len(walk)} walk-at-base; base hp: {hps or 'no hp rows'}"
    if split or walk:
        ev += ' | ' + '; '.join((split[:2] + walk[:2]))
        return _result(name, FAIL, ev, ungraded)
    if not passes:
        return _result(name, NODATA, ev + ' | no pass with a `direct` row and an attack command', ungraded)
    return _result(name, PASS, ev, ungraded)


def check_focus_fire(events):
    """Targets per faction and zone concentrate on 1-2 enemies per 10 s, and no trap fires.

    Over every `dact` ArmyFight, per (faction, FOCUS_CELL map cell of the attacker, 10 s window) holding at least
    FOCUS_MIN_ATTACKERS distinct attackers, count distinct target ids. The attacker's cell stands in for its zone
    (`dact` has no zone). Pass when at least FOCUS_SHARE (80%, the grader's reading of "concentrate") of those
    windows have <= 2 targets and the log has no `trap` row. Fail otherwise. No-data when no window qualifies.
    Not graded: "enemy losses improve" (needs an earlier match); the `odead` army deaths per faction are reported."""
    name = 'Focus fire'
    ungraded = ['enemy losses improve (no baseline)']
    wins = collections.defaultdict(lambda: ([], set()))   # key -> (attacker ids, target ids)
    for e in events:
        if e.get('e') != 'dact' or e.get('k') != 'ArmyFight':
            continue
        a, t = _ent(e, 'a'), _ent(e, 'tgt')
        pa = _pos(a)
        if pa is None or t.get('id') is None:
            continue
        key = (e.get('f'), int(pa[0] // FOCUS_CELL), int(pa[1] // FOCUS_CELL), int(_g(e) // FOCUS_WINDOW))
        wins[key][0].append(a.get('id'))
        wins[key][1].add(t['id'])
    sel = [(k, len(v[1])) for k, v in wins.items() if len(set(v[0])) >= FOCUS_MIN_ATTACKERS]
    traps = [e for e in events if e.get('e') == 'trap']
    dead = collections.Counter(e.get('f') for e in events if e.get('e') == 'odead')
    deads = ', '.join(f"{f} {n}" for f, n in sorted(dead.items(), key=lambda x: str(x[0]))) or 'none'
    retargets = sum(1 for e in events if e.get('e') == 'focus')
    if not sel:
        return _result(name, NODATA, f"no 10 s window with {FOCUS_MIN_ATTACKERS}+ attackers; traps {len(traps)}; "
                       f"odead {deads}", ungraded)
    ok = sum(1 for _, n in sel if n <= FOCUS_MAX_TARGETS)
    share = ok / len(sel)
    worst = sorted(sel, key=lambda x: -x[1])[:2]
    ev = (f"{ok}/{len(sel)} windows ({share:.0%}) have <= {FOCUS_MAX_TARGETS} targets (need {FOCUS_SHARE:.0%}); "
          f"worst {', '.join(f'{k[0]} g~{k[3] * FOCUS_WINDOW} {n} targets' for k, n in worst)}; "
          f"`focus` retargets {retargets}; traps {len(traps)}; odead {deads}")
    if share < FOCUS_SHARE or traps:
        if traps:
            ev += f" | trap src {traps[0].get('src')} g={_g(traps[0]):.0f}"
        return _result(name, FAIL, ev, ungraded)
    return _result(name, PASS, ev, ungraded)


def _slope(samples, g0, g1):
    """Hp lost per second over [g0, g1] from (g, hp) samples (raw or percent: the unit of the samples); None with fewer than two samples."""
    pts = [(g, h) for g, h in samples if g0 <= g <= g1]
    if len(pts) < 2 or pts[-1][0] == pts[0][0]:
        return None
    return (pts[0][1] - pts[-1][1]) / (pts[-1][0] - pts[0][0])


def check_defense_breaches(events):
    """`opcast` of Defense Breaches (the base-kill op MDefenseSabotage) at the base coincides with the attack, and
    the base loses hp faster during its effect.

    Coincides: a `bcamp direct` / `raze` row on the cast's base, or a bkcamp ArmySiege / ArmyFight `dact` on it, at
    most OP_COINCIDE_T s from the cast (the base is matched by id, else by position within 5). Damage per second:
    base hp lost per second in the OP_EFFECT_W s after the cast against the OP_EFFECT_W s before (raw `life` of the
    `bcp` rows of any member on that base, as hp/min; else the rounded percent of any `bcamp` row, as %/min, which
    reads 0 for a loss under 0.5 %); it improves when the after rate is higher. Pass when every cast
    coincides and its hp rates improve where measurable; fail when one does not coincide or the rate drops;
    no-data when there is no such cast, or no cast has two hp samples on both sides (hp is logged in whole percent
    about every minute, so this is often unmeasurable)."""
    name = 'Defense Breaches'
    casts = [e for e in events if e.get('e') == 'opcast' and e.get('op') in BREACH_OPS]
    if not casts:
        return _result(name, NODATA, 'no Defense Breaches opcast')
    attacks = [e for e in events if (e.get('e') == 'bcamp' and e.get('act') in ('direct', 'raze'))
               or (e.get('e') == 'dact' and str(e.get('src', '')).startswith('bkcamp')
                   and e.get('k') in ('ArmySiege', 'ArmyFight'))]
    hp_rows = [e for e in _bcamp(events) if isinstance(e.get('hp'), (int, float))]
    life_rows = _bcp(events)

    def on_base(row, base):
        t = _ent(row, 'tgt')
        if base.get('id') is not None and t.get('id') is not None:
            return t['id'] == base['id']
        d = _dist(t, base)
        return d is not None and d <= 5

    bad, good, unmeasured = [], [], 0
    for c in casts:
        base = _ent(c, 's') or _ent(c, 'zs')
        g = _g(c)
        near = [e for e in attacks if abs(_g(e) - g) <= OP_COINCIDE_T and on_base(e, base)]
        tag = f"{c.get('f')} g={g:.0f} {_name(base)}"
        if not near:
            bad.append(tag + f' no attack on the base within {OP_COINCIDE_T}s')
            continue
        unit = 'hp/min'
        samples = sorted({(_g(e), e['life']) for e in life_rows if on_base(e, base)})
        before = _slope(samples, g - OP_EFFECT_W, g)
        after = _slope(samples, g, g + OP_EFFECT_W)
        if before is None or after is None:
            unit = '%/min'
            samples = sorted({(_g(e), e['hp']) for e in hp_rows if on_base(e, base)})
            before = _slope(samples, g - OP_EFFECT_W, g)
            after = _slope(samples, g, g + OP_EFFECT_W)
        if before is None or after is None:
            unmeasured += 1
            good.append(tag + ' coincides, hp rate not measurable')
        elif after > before:
            good.append(tag + f' coincides, hp loss {before * 60:.2f}->{after * 60:.2f} {unit}')
        else:
            bad.append(tag + f' hp loss {before * 60:.2f}->{after * 60:.2f} {unit} did not improve')
    ev = f"{len(casts)} casts: {len(good)} ok, {len(bad)} bad, {unmeasured} without a measurable hp rate"
    if bad:
        return _result(name, FAIL, ev + ' | ' + '; '.join(bad[:3]))
    if unmeasured == len(casts):
        return _result(name, NODATA, ev + ' | ' + '; '.join(good[:2]))
    return _result(name, PASS, ev + ' | ' + '; '.join(good[:2]))


def _hp_rates(series, latched):
    """Base hp loss in percent per minute over the `series` ([(g, hp)]) split by `latched` ([(g0, g1)]): returns
    (latched, unlatched) as (percent lost, minutes). The rows are samples, so each step between two rows is spread
    evenly over its time and split by how much of it lies inside a latched span."""
    out = [[0.0, 0.0], [0.0, 0.0]]
    for (ga, ha), (gb, hb) in zip(series, series[1:]):
        if gb <= ga:
            continue
        inside = sum(max(0.0, min(gb, b) - max(ga, a)) for a, b in latched)
        inside = min(inside, gb - ga)
        for i, part in ((0, inside), (1, gb - ga - inside)):
            out[i][0] += (ha - hb) * part / (gb - ga)
            out[i][1] += part / 60
    return tuple(tuple(b) for b in out)


# ---- base-kill metrics: numbers for the report, never graded (docs/strategy/BASE-KILL-BRAINSTORM.md) ----

def _bcp(events):
    """`bcamp bcp` rows (one per go pass: raw `life` / `lifemax`, `n80` our armies inside the guns), numeric ones only."""
    return [e for e in _bcamp(events, 'bcp') if isinstance(e.get('life'), (int, float))
            and isinstance(e.get('lifemax'), (int, float)) and e['lifemax'] > 0 and isinstance(e.get('n80'), (int, float))]


def _base_series(events):
    """{base id: [(g, base percent)]}: from `bcp` rows (raw life), else from the `hp` percent of any `bcamp` row (old
    archives: whole percents). Sorted by g, one sample per g."""
    rows = [(e, 100.0 * e['life'] / e['lifemax']) for e in _bcp(events)]
    if not rows:
        rows = [(e, float(e['hp'])) for e in _bcamp(events) if isinstance(e.get('hp'), (int, float))]
    out = collections.defaultdict(dict)
    for e, pct in rows:
        out[_ent(e, 'tgt').get('id')][_g(e)] = pct
    return {k: sorted(v.items()) for k, v in out.items()}


def metric_siege(events):
    """Siege rate: base percent lost per minute over the steps (rows of one base, at most SIEGE_GAP apart) where the
    coalition had an army inside the guns (sum over members of their latest `n80` > 0); mean and peak armies inside."""
    name = 'Siege rate'
    by_base = collections.defaultdict(list)
    for e in _bcp(events):
        by_base[_ent(e, 'tgt').get('id')].append(e)
    if not by_base:
        return name, 'no-data: no `bcamp bcp` rows (archive from before the instrumentation)'
    lost = minutes = 0.0
    inside = []
    for rows in by_base.values():
        rows.sort(key=_g)
        last = {}
        for a, b in zip(rows, rows[1:]):
            last[a.get('f')] = a['n80']
            total = sum(last.values())
            gap = _g(b) - _g(a)
            if total > 0 and 0 < gap <= SIEGE_GAP:
                lost += 100.0 * (a['life'] - b['life']) / a['lifemax']
                minutes += gap / 60
                inside.append(total)
    if not inside:
        return name, f'no-data: no step with an army inside {GUN_R_LOG}'
    return name, (f"{lost / minutes:.2f} %/min over {minutes:.1f} min with a wave army inside {GUN_R_LOG}; armies inside "
                  f"mean {sum(inside) / len(inside):.1f} peak {max(inside):.0f}")


GUN_R_LOG = 80


def metric_losses(events):
    """Armies lost per 1% of base: `odead` rows of coalition armies (not the base owner's) within LOSS_R of the base,
    over the base percent lost (first sample minus lowest). Old archives work off the rounded `hp` percent."""
    name = 'Armies lost per 1% of base'
    series = _base_series(events)
    bases = {}
    for e in _bcamp(events):
        b = _ent(e, 'tgt')
        if _pos(b) and b.get('id') in series:
            bases[b['id']] = b
    if not bases:
        return name, 'no-data: no base percent samples'
    dead = [e for e in events if e.get('e') == 'odead']
    parts = []
    for bid, base in bases.items():
        ser = series[bid]
        pct = ser[0][1] - min(p for _, p in ser)
        n = sum(1 for e in dead if e.get('f') != base.get('o') and _pos(_ent(e, 'a')) and _dist(_ent(e, 'a'), base) <= LOSS_R)
        parts.append(f"{base.get('o')} base: {n} armies died within {LOSS_R}, base lost {pct:.1f}%"
                     + (f" -> {n / pct:.2f} per 1%" if pct > 0 else ''))
    return name, '; '.join(parts)


def _windows(events):
    """Strike windows [(g0, g1)] merged over members: a `window` open row starts one at its `t0`, its close row ends it
    (at the close row's g); one still open at the end of the log lasts to the last row."""
    rows = sorted((e for e in events if e.get('e') == 'window' and isinstance(e.get('t0'), (int, float))), key=_g)
    end = max((_g(e) for e in events), default=0.0)
    opened, spans = {}, []
    for e in rows:
        key = (e.get('f'), e['t0'])
        if e.get('w') == 'open':
            opened[key] = e['t0']
        elif e.get('w') == 'close':
            opened.pop(key, None)
            spans.append((float(e['t0']), _g(e)))
    spans += [(float(t0), end) for t0 in opened.values()]
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def metric_windows(events):
    """Strike windows (`window` rows: the defender's army part Da under half its running median for 60 s): seconds in
    total, and the base percent lost per minute inside against outside them."""
    name = 'Strike windows'
    if not any(e.get('e') == 'window' for e in events):
        if _bcp(events):
            return name, '0 windows (the instrumentation was on, Da never stayed under half its median for 60 s)'
        return name, 'no-data: no `window` rows (archive from before the instrumentation)'
    spans = _windows(events)
    secs = sum(b - a for a, b in spans)
    ins = [0.0, 0.0]
    out = [0.0, 0.0]
    for ser in _base_series(events).values():
        (a, b) = _hp_rates(ser, spans)
        ins[0] += a[0]; ins[1] += a[1]; out[0] += b[0]; out[1] += b[1]
    rate = lambda t: f"{t[0] / t[1]:.2f} %/min over {t[1]:.1f} min" if t[1] > 0 else 'no samples'
    return name, f"{len(spans)} windows, {secs:.0f} s; base lost inside: {rate(ins)}; outside: {rate(out)}"


METRICS = (metric_siege, metric_losses, metric_windows)


def metrics(events):
    """[(name, text)] for the report. A metric that cannot be computed returns 'no-data: ...' (never raises on an old or
    odd log)."""
    out = []
    for m in METRICS:
        try:
            out.append(m(events))
        except Exception as ex:  # a report line must not take the grader down
            out.append((m.__name__, f'no-data: {type(ex).__name__}: {ex}'))
    return out


CHECKS = (check_one_wave_objective, check_focus_fire, check_defense_breaches)


def grade(events):
    return [c(events) for c in CHECKS]


def load(path):
    """(events, dropped) of the match in a log file, read by `logdata.load_events` (the rows and line numbers `mod log`
    uses; only the kinds the checks read are parsed). The session with the most `bcamp` rows is kept (a log can hold
    more than one match). dropped: rows of those kinds left out as failed, salvaged or invalid."""
    events, dropped = logdata.load_events(path, KINDS)
    counts = collections.Counter(e['_session'] for e in events if e.get('e') == 'bcamp')
    if not counts:
        return events, dropped
    best = counts.most_common(1)[0][0]
    return [e for e in events if e['_session'] == best], dropped


def main(argv):
    if len(argv) != 2:
        print(__doc__.splitlines()[-1])
        return 2
    events, dropped = load(argv[1])
    if dropped:
        print(f"{'warning':8} left out of the grading: " + ', '.join(f'{n} {k}' for k, n in sorted(dropped.items()))
              + ' rows (damaged or invalid; `mod log` drops them too)')
    for r in grade(events):
        extra = f" [not graded: {'; '.join(r['ungraded'])}]" if r['ungraded'] else ''
        print(f"{r['verdict']:8} {r['check']}: {r['evidence']}{extra}")
    for name, text in metrics(events):
        print(f"{'metric':8} {name}: {text}")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
