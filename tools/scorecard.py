"""Per-match scorecard: outcomes per task kind and faction, so a change is
judged by numbers (and tuned by a ratio) instead of by a new rule. `mod log --score`.

Per faction:
- sieges by action (Annex / Liberate / Pillage / ...): launched, Success, Cancel, cancelled within FAST_S (died at
  launch), armies dead on Military orders (`odead`);
- hunts: started / refused, aborts by reason; raids: started, aborts and refusals by reason;
- rally verdicts (race / commit / giveup / here); task-claim blocks (`claimx`); doctrine (`dpick` style, columns, `dmode` switches); failed unit buys by reason (`buyx`,
  one row per faction per 30 s: buy = vanilla's buy, check = the main base refusing the picked kind);
- economy: villages and armies at the end, net Solari min / end, Manpower rate and stock, water, plascrete.
- army at the end: unit kinds by share of the other factions' `aw` sightings in the last CENSUS_S s (doctrine check)."""
import collections
import json
import math
from pathlib import Path

import logdata
import matchoutcome
import strategypairs

CENSUS_S = 240  # s: the army census reads the last this many seconds of `aw` scans
FAST_S = 5  # s: a siege cancelled this soon after its order died at launch


def _f(e):
    return e.get('f') or '?'


def _tgt_name(e):
    t = e.get('tgt')
    return (t.get('p') or t.get('k')) if isinstance(t, dict) else None


def _order_key(e):
    if isinstance(e.get('oid'), (int, float)):
        return (_f(e), 'id', e['oid'])
    return (_f(e), _tgt_name(e), e.get('sa'))


def siege_outcomes(events):
    """({faction: Counter{(action, 'launch' | 'fast' | end reason): n}}, Counter{faction: armies dead on missions})."""
    sieges = collections.defaultdict(lambda: collections.Counter())
    started = {}  # (f, target, sa) -> launch g
    seen_end = set()  # an order's end is logged by more than one hook
    for e in logdata.order_timeline(events):
        k = e.get('e')
        f = _f(e)
        if k == 'order' and str(e.get('type', '')).startswith('Military') and e.get('sa'):
            if logdata.refused_order(e):
                continue
            sieges[f][(e['sa'], 'launch')] += 1
            started[_order_key(e)] = e.get('g') or 0
        elif k == 'end' and str(e.get('type', '')).startswith('Military') and e.get('sa'):
            key = _order_key(e) if isinstance(e.get('oid'), (int, float)) else (
                f, _tgt_name(e), e['sa'], round(float(e.get('g') or 0), 1))
            if key in seen_end:
                continue
            seen_end.add(key)
            why = e.get('why')
            sieges[f][(e['sa'], why)] += 1
            g0 = started.pop(_order_key(e), None)
            if why == 'Cancel' and g0 is not None and (e.get('g') or 0) - g0 <= FAST_S:
                sieges[f][(e['sa'], 'fast')] += 1
    return sieges, collections.Counter(_f(e) for e in events if e.get('e') == 'odead')


SFIRE_GAP = 15  # s: two `sfire` rows of one target further apart than this are not a pair (rows come every ~5 s)


def siege_fire(events):
    """Lines for the `sfire` rows (rules/sdiag.py): per target, consecutive row pairs <= SFIRE_GAP s apart. A pair is
    steady (usable for rates) when the attacker count `n` is equal in both rows (no arrival, death or departure), cv is
    equal in both rows and dn is 0 in both (no defending army within COVER_R: the loss is guns / militia only). Rate =
    attackers' life lost (ah0 - ah1, floored at 0) per second of steady pair time. Target life lost = tl0 - tl1 when
    positive over all pairs (healing ignored). cv is the forecast's cover term at the target (100k per turret at
    TURRET_H 1500). Pooled: cv 0 = baseline (no turret in reach: attrition / militia), cv > 0 = turrets; excess per 1k
    cv = (cv>0 rate - baseline rate) / mean cv. Compare: Adron 2026-10-04, main base, cover 98k, ~544k life lost in
    230 s = 24 per s per 1k cv. 2026-12-16 match 999193c1: baseline ~5/s, one turret ~6.3/s (too thin)."""
    rows = collections.defaultdict(list)
    for e in events:
        if e.get('e') == 'sfire' and isinstance(e.get('tgt'), dict):
            tg = e['tgt']
            tid = tg.get('id') if tg.get('id') is not None else (tg.get('p') or tg.get('k'))
            rows[(_f(e), tid, _tgt_name(e), bool(e.get('mb')))].append(e)
    out = []
    pool = {0: [0.0, 0.0, 0.0, set()], 1: [0.0, 0.0, 0.0, set()]}  # cv 0 / cv > 0: [life lost, s, cv x s, targets]
    for (f, tid, name, mb), rs in sorted(rows.items(), key=lambda kv: -len(kv[1])):
        rs.sort(key=lambda e: float(e.get('g') or 0))
        secs = tlost = 0.0
        pairs = 0
        for r0, r1 in zip(rs, rs[1:]):
            dt = float(r1.get('g') or 0) - float(r0.get('g') or 0)
            if not 0 < dt <= SFIRE_GAP:
                continue
            pairs += 1
            secs += dt
            tlost += max(float(r0.get('tl') or 0) - float(r1.get('tl') or 0), 0)
            cv0, cv1 = float(r0.get('cv') or 0), float(r1.get('cv') or 0)
            steady = (not float(r0.get('dn') or 0) and not float(r1.get('dn') or 0) and cv0 == cv1
                      and float(r0.get('n') or 0) == float(r1.get('n') or 0))
            if steady:
                p = pool[1 if cv0 > 0 else 0]
                p[0] += max(float(r0.get('ah') or 0) - float(r1.get('ah') or 0), 0)
                p[1] += dt
                p[2] += cv0 * dt
                p[3].add((f, tid))
        if pairs:
            t0 = int(float(rs[0].get('g') or 0)) // 60
            out.append(f"  {f} {'BASE ' if mb else ''}{name} @{t0}m: {len(rs)} rows, {pairs} pairs {secs:.0f} s, "
                       f"target life lost {tlost:.0f} = {tlost / secs:.1f}/s")
    base, tur = pool[0], pool[1]
    brate = base[0] / base[1] if base[1] else 0.0
    if base[1]:
        out.append(f"  steady pairs, cv 0 (no turret in reach): {base[1]:.0f} s, {len(base[3])} targets, "
                   f"our life lost {brate:.1f}/s = baseline (attrition / militia)")
    if tur[1]:
        rate = tur[0] / tur[1]
        mcv = tur[2] / tur[1]
        line = (f"  steady pairs, cv > 0: {tur[1]:.0f} s, {len(tur[3])} targets, mean cv {mcv / 1000:.0f}k, our life "
                f"lost {rate:.1f}/s, excess over baseline {rate - brate:.1f}/s = {1000 * (rate - brate) / mcv:.2f}/s per 1k cv")
        if len(tur[3]) < 3 or tur[1] < 300:
            line += " | too thin (need >= 3 targets and >= 300 s)"
        out.append(line + " (reprice TURRET_H by the excess, not the raw rate, against the Adron 24 main base)")
    return out


def scorecard(events, launch=None, session_rows=None):
    out = []
    facs = sorted({_f(e) for e in events if e.get('e') == 'snap'})
    sieges, dead = siege_outcomes(events)
    hunts = collections.defaultdict(collections.Counter)
    raids = collections.defaultdict(collections.Counter)
    rally = collections.defaultdict(collections.Counter)
    claims = collections.defaultdict(collections.Counter)
    buys = collections.defaultdict(collections.Counter)
    doc = collections.defaultdict(collections.Counter)  # doctrine: style, columns picked, mode switches
    # decision records (rules/value.py `tval`): per kind, the value at stake, armies' value and forecast at start
    tval = collections.defaultdict(lambda: collections.defaultdict(list))
    try:
        rn = json.loads((Path(__file__).resolve().parents[1] / 'work' / 'eresult.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        rn = []
    for e in events:
        k, f = e.get('e'), _f(e)
        if k == 'hunt':
            a = e.get('act')
            if a == 'start':
                hunts[f]['start' if e.get('ok') in (True, 'true') else 'refused'] += 1
            elif a == 'abort':
                hunts[f]['abort ' + str(e.get('why'))] += 1
        elif k == 'raid':
            a = e.get('act')
            if a == 'start':
                raids[f]['start'] += 1
            elif a in ('abort', 'refuse'):
                raids[f][f"{a} {e.get('why')}"] += 1
        elif k == 'rally' and e.get('act') in ('race', 'commit', 'giveup', 'here'):
            rally[f][e['act'] + (f" {e.get('why')}" if e.get('act') in ('race', 'commit') else '')] += 1
        elif k in ('sxfail', 'sxblock', 'untgt'):
            claims[f][k] += 1
        elif k == 'claimx':
            claims[f][str(e.get('src'))] += 1
        elif k == 'dpick':
            doc[f][f"style {e.get('st')}"] = 1
            doc[f][f"col {('early', 'late', 'siege', 'hold')[int(float(e.get('col') or 0)) % 4]}"] += 1
        elif k == 'dmode':
            doc[f]['mode switches'] += 1
        elif k == 'hero' and int(float(e.get('r') or 0)) == 1:  # Success
            doc[f][f"hero {e.get('act')}"] += 1
        elif k == 'gear' and int(float(e.get('r') or 0)) == 1:  # Success
            doc[f]['gear changes'] += 1
        elif k == 'tval':
            tval[f][str(e.get('k'))].append((float(e.get('V') or 0), float(e.get('A') or 0),
                                             float(e.get('fc') or 0) / 100))  # `fc%` is logged as fc x 100
        elif k == 'buyx':
            ri = int(float(e.get('r') or 0))
            buys[f][f"{e.get('at')} {rn[ri] if ri < len(rn) else ri}" + (f" {e.get('k')}" if e.get('k') else '')] += 1
    # army census (doctrine check): unit kinds of each faction as the others' `aw` scans saw them in the last CENSUS_S
    # s (an army per kind, position rounded to 40, counted once): a rough share, sightings not a roster
    gmax = max((float(e.get('g') or 0) for e in events), default=0)
    seen = set()
    for e in events:
        if e.get('e') == 'aw' and float(e.get('g') or 0) >= gmax - CENSUS_S:
            for a in e.get('a') or []:
                if isinstance(a, dict) and a.get('o') and a.get('k'):
                    seen.add((a['o'], a['k'], round(float(a.get('x') or 0) / 40), round(float(a.get('y') or 0) / 40)))
    census = collections.defaultdict(collections.Counter)
    for o, k, _, _ in seen:
        census[o][k] += 1
    # base-kill plan (rules/bkill.py): leader changes, level changes, the last threat row per faction
    bk_lead = [e for e in events if e.get('e') == 'bkill' and e.get('act') == 'leader']
    bk_lvl = collections.defaultdict(list)
    bk_thr = {}
    for e in events:
        if e.get('e') == 'bkill' and e.get('act') == 'level':
            bk_lvl[_f(e)].append(f"{int(float(e.get('g') or 0)) // 60}m {e.get('why')}")
        elif e.get('e') == 'bthreat':
            bk_thr[_f(e)] = e
    snaps = collections.defaultdict(list)
    for e in events:
        if e.get('e') == 'snap':
            snaps[_f(e)].append(e)
    for f in facs:
        ss = snaps[f]

        def v(key):
            x = next((s_[key] for s_ in reversed(ss) if s_.get(key) is not None), None)  # last row carrying it
            return '-' if x is None else f'{float(x):.0f}'
        soln = [float(s['soln']) for s in ss if s.get('soln') is not None]
        out.append(f'== {f}: structures {v("structs")} armies {v("armies")} | Solari net min {min(soln):.0f} end '
                   f'{v("soln")} | Manpower {v("mpn")}/day stock {v("mp")} | water {v("watn")} | plascrete '
                   f'{v("pcn")}/day' if soln else f'== {f}')
        acts = sorted({a for a, _ in sieges[f]})
        rows = []
        for a in acts:
            c = sieges[f]
            rows.append(f"{a} {c[(a, 'launch')]}: ok {c[(a, 'Success')]} cancel {c[(a, 'Cancel')]} "
                        f"(at launch {c[(a, 'fast')]})")
        out.append('  sieges: ' + '; '.join(rows) + f' | armies dead on missions {dead[f]}')
        out.append('  hunts: ' + ', '.join(f'{k} {n}' for k, n in hunts[f].most_common()))
        out.append('  raids: ' + ', '.join(f'{k} {n}' for k, n in raids[f].most_common(8)))
        if rally[f]:
            out.append('  rally: ' + ', '.join(f'{k} {n}' for k, n in rally[f].most_common()))
        if claims[f]:
            out.append('  claims held off / siege memory: ' + ', '.join(f'{k} {n}' for k, n in claims[f].most_common()))
        if doc[f]:
            out.append('  doctrine: ' + ', '.join(f'{k} {n}' if not k.startswith('style') else k for k, n in doc[f].most_common()))
        if census[f]:
            tot = sum(census[f].values())
            out.append('  army at the end (sightings): ' + ', '.join(f'{k} {100 * n // tot}%' for k, n in census[f].most_common(7)))
        if tval[f]:
            def _med(xs):
                xs = sorted(xs)
                return xs[len(xs) // 2]
            rows = []
            for kd, rs in sorted(tval[f].items(), key=lambda x: -len(x[1])):
                fcs = [min(r[2], 99) for r in rs]  # FC_NONE (nobody against us) shown as 99
                rows.append(f'{kd} {len(rs)}: V {_med([r[0] for r in rs]):.0f} A {_med([r[1] for r in rs]):.0f} '
                            f'fc {_med(fcs):.2f} (<1: {sum(1 for x in fcs if x < 1)})')
            out.append('  task records (median value at stake / armies risked / forecast at start): ' + '; '.join(rows))
        if buys[f]:
            out.append('  buys failed (per 30 s): ' + ', '.join(f'{k} {n}' for k, n in buys[f].most_common(6)))
    # task board (rules/board.py): launches that would yield (shadow) per kind -> winner kind, and how those launches
    # ended: the first Military `end` on the same structure after that yield (army targets have no place to match)
    yields = collections.Counter()
    posts = collections.Counter()
    open_y = {}  # (f, place) -> kind of the yielding launch, waiting for its end
    yend = collections.Counter()
    for e in events:  # in log order: an end before the yield is not its outcome
        k = e.get('e')
        if k == 'tyield':
            yields[(_f(e), str(e.get('k')), str(e.get('byk')))] += 1
            pl = _tgt_name(e)
            if pl:
                open_y[(_f(e), pl)] = str(e.get('k'))
        elif k == 'tpost':
            posts[(_f(e), str(e.get('k')))] += 1
        elif k == 'end' and str(e.get('type', '')).startswith('Military'):
            key = (_f(e), _tgt_name(e))
            if key in open_y:
                yend[(key[0], open_y.pop(key), e.get('why'))] += 1
    if yields or posts:
        out.append('== task board (shadow): would-yield launches k -> winner, and their ends')
        for f in facs:
            ys = sorted(((k, w, n) for (ff, k, w), n in yields.items() if ff == f), key=lambda x: -x[2])
            ps = ', '.join(f'{k} {n}' for (ff, k), n in sorted(posts.items()) if ff == f)
            ends = ', '.join(f'{k} {w} {n}' for (ff, k, w), n in sorted(yend.items(), key=lambda x: str(x)) if ff == f)
            out.append(f"  {f}: posts {ps or '-'} | yields " + (', '.join(f'{k}->{w} {n}' for k, w, n in ys) or '-')
                       + (f' | yielded ones ended: {ends}' if ends else ''))
    if bk_thr or bk_lead:
        out.append('== base-kill plan: leader ' + (', '.join(f"{int(float(e.get('g') or 0)) // 60}m {e.get('tgt')}"
                                                          for e in bk_lead) or 'never'))
        for f, e in sorted(bk_thr.items()):
            out.append(f"  {f}: hegemony {float(e.get('h') or 0):.0f} (+{float(e.get('r') or 0):.0f}/day) CHOAM "
                       f"{e.get('c')}% governor {_gov_threat(e.get('gov'))} ETA {float(e.get('eta') or 0):.0f} days | levels "
                       + (', '.join(bk_lvl.get(f, [])) or '-'))
    # stage 3 campaign (rules/bkill.py `bcamp`): phase changes with their numbers, muster sends and go launches
    names = {0: 'attrition', 1: 'muster', 2: 'go', 3: 'regroup'}
    camp = [e for e in events if e.get('e') == 'bcamp']
    if camp:
        ph = [f"{int(float(e.get('g') or 0)) // 60}m {names.get(int(float(e.get('to') or 0)), '?')} "
              f"(D {float(e.get('D') or 0) / 1000:.0f}k M {float(e.get('M') or 0) / 1000:.0f}k "
              f"P {float(e.get('P') or 0) / 1000:.0f}k hp {e.get('hp')}%)" for e in camp if e.get('act') == 'phase']
        sent = collections.Counter(_f(e) for e in camp if e.get('act') == 'muster')
        gos = [f"{_f(e)} {int(float(e.get('g') or 0)) // 60}m n{e.get('n')} {'ok' if e.get('ok') in (True, 'true') else 'refused'}"
               for e in camp if e.get('act') == 'go']
        out.append('  campaign: ' + ('; '.join(ph) or 'no phase change') + ' | muster rows '
                   + (', '.join(f'{f} {n}' for f, n in sent.most_common()) or '-') + ' | go ' + (', '.join(gos) or '-'))
        # supporters' fights / approaches, how each Raze on a leader base ended, the base-kill ops cast
        sup = collections.Counter(f"{_f(e)} {e.get('act')}{'' if e.get('ok') in (True, 'true', None) else ' refused'}"
                                  for e in camp if e.get('act') in ('fight', 'approach', 'gather', 'foot', 'cut', 'nogo'))
        bases = {str(e.get('tgt')) for e in camp}
        razes = [f"{_f(e)} {int(float(e.get('g') or 0)) // 60}m ph{e.get('ph')} n{e.get('n')} {e.get('why')}"
                 for e in events if e.get('e') == 'end' and e.get('sa') == 'Raze' and str(e.get('tgt')) in bases]
        bops = [f"{_f(e)} {int(float(e.get('g') or 0)) // 60}m {e.get('op')}"
                for e in events if e.get('e') == 'opcast' and e.get('why') == 'basekill']
        out.append('  supporters: ' + (', '.join(f'{k} {n}' for k, n in sup.most_common()) or '-')
                   + ' | raze ends ' + (', '.join(razes) or '-') + ' | ops ' + (', '.join(bops) or '-'))
    fire = siege_fire(events)
    if fire:
        out.append('== siege fire (`sfire` rows, rules/sdiag.py): per target, our life lost per second against the forecast cover, '
                   'target life lost per army-second')
        out.extend(fire)
    live = livecheck(events, launch, session_rows)
    if live:
        out.append('== live checks (progress.md; descriptive counts, no thresholds)')
        out.extend('  ' + x for x in live)
    return '\n'.join(out)


# ---- live-check summaries for the rows of commit 19805a6 (progress.md live checks). Descriptive counts only; every
# helper tolerates a missing row kind or field (older logs) and prints nothing for an area with no rows.
def _n(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _vals(rows, key):
    return [x for x in (_n(e.get(key)) for e in rows) if x is not None]


def _med(xs):
    xs = sorted(xs)
    return None if not xs else (xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2)


def _rng(xs, nd=0):
    """`min/med/max (n)` of a number list, '-' when empty."""
    if not xs:
        return '-'
    return f'{min(xs):.{nd}f}/{_med(xs):.{nd}f}/{max(xs):.{nd}f} (n{len(xs)})'


def _cnt(items, top=8):
    c = collections.Counter(int(k) if isinstance(k, float) and k.is_integer() else k for k in items)
    return ', '.join(f'{k} {n}' for k, n in c.most_common(top)) or '-'


def _true(v):
    return v in (True, 'true', 1, 1.0)


def _ek(v):
    return ('id', v['id']) if isinstance(v, dict) and 'id' in v else (str(v) if v is not None else None)


def _er(i):
    try:
        import aireport
        return aireport._ereason(i)
    except Exception:  # noqa: BLE001 - a name is a nicety, the index stays
        return str(i)


def _reasons(rows):
    """Counts of `r` (EReason index; 1 = Success, -1 = refused on use) as `ok N, Name n, ...`."""
    ok = sum(1 for e in rows if _n(e.get('r')) == 1)
    bad = collections.Counter(_er(e.get('r')) for e in rows if _n(e.get('r')) != 1)
    return f'ok {ok}' + ''.join(f', {k} {n}' for k, n in bad.most_common(6))


def _live_worm(ev):
    wf, ws, we = ev['wflee'], ev['wsafe'], ev['weaten']
    neutral = sum(1 for e in we if e.get('o') in (None, 'null'))  # camp units (Renegades): not ours, no flee applies
    we = [e for e in we if e.get('o') not in (None, 'null')]
    if not (wf or ws or we):
        return []
    episodes = set()
    last = {}
    for e in sorted(wf, key=lambda e: _n(e.get('g')) or 0):  # an episode: one army's flee rows closer than 120 s
        k, g = (e.get('f'), _ek(e.get('a'))), _n(e.get('g')) or 0
        if k not in last or g - last[k] > 120:
            episodes.add((k, g))
        last[k] = g
    # pl is read right after the command: only a standing army's path is the new one (0 = unknown otherwise)
    ratio = [p / d for p, d in ((_n(e.get('pl')), _n(e.get('d'))) for e in wf if _true(e.get('still'))) if p and d]
    fled = [e for e in we if (_n(e.get('fled')) or -1) >= 0]
    return ['worm: wflee rows %d (warned episodes ~%d, standing %d, move refused %d, pl/d standing med %s max %s, pl>2d %d) | '
            'wsafe survived %d (dt med %s, order continued %d, order gone %d) | weaten %d (after flee %d, never fled %d, moves 0: %d, neutral %d)'
            % (len(wf), len(episodes), sum(_true(e.get('still')) for e in wf),
               sum(1 for e in wf if e.get('ok') is not None and not _true(e.get('ok')) and e.get('ok') != 'Success'),
               f'{_med(ratio):.2f}' if ratio else '-', f'{max(ratio):.2f}' if ratio else '-', sum(r > 2 for r in ratio),
               len(ws), _fmt(_med(_vals(ws, 'dt'))),
               sum(1 for e in ws if (_n(e.get('ord0')) or 0) > 0 and _n(e.get('ord1')) == _n(e.get('ord0'))),
               sum(1 for e in ws if (_n(e.get('ord0')) or 0) > 0 and not _n(e.get('ord1'))), len(we), len(fled), len(we) - len(fled),
               sum(1 for e in we if _n(e.get('moves')) == 0), neutral)]


def _fmt(v):
    return '-' if v is None else f'{v:.0f}'


def _live_rot(ev):
    rows = ev['rot']
    if not rows:
        return []
    acts = collections.Counter(e.get('act') for e in rows)
    back = [e for e in rows if e.get('act') == 'back']
    regained = [h - h0 for h, h0 in ((_n(e.get('hp')), _n(e.get('hp0'))) for e in back) if h is not None and h0 is not None]
    dead = [e for e in rows if e.get('act') == 'dead']
    out = acts.get('out', 0)
    return ['rotation: ' + ', '.join(f'{k} {n}' for k, n in sorted(acts.items(), key=lambda kv: str(kv[0])))
            + f' | exits {out}, dead {len(dead)}, survived ~{max(out - len(dead), 0)}'
            + f' | hp regained at back min/med/max {_rng(regained)} | hp0 at dead {_rng(_vals(dead, "hp0"))}'
            + f' | end why {_cnt(e.get("why") for e in rows if e.get("act") == "end")}']


def _live_basekill(ev):
    bc = ev['bcamp']
    by = collections.defaultdict(list)
    for e in bc:
        by[e.get('act')].append(e)
    if not any(by.get(a) for a in ('skip', 'kabort', 'kstrike', 'kring', 'wave', 'direct', 'gather')):
        return []
    out = ['base kill: skip why ' + _cnt(e.get('why') for e in by['skip']) + ' | kstrike why '
           + _cnt(e.get('why') for e in by['kstrike']) + f' | kabort {len(by["kabort"])}'
           + (' (ring/need ' + _rng([r / n for r, n in ((_n(e.get('ring')), _n(e.get('need'))) for e in by['kabort'])
                                      if r is not None and n], 2) + ')' if by['kabort'] else '')]
    # each faction's own campaign target (`state` rows: the exact base and its generation `cg`): two factions on different
    # bases must not share strength; a fast match that shows one base for all is the single-leader case
    tg = collections.defaultdict(set)
    for e in by['state']:
        t_ = e.get('tgt') if isinstance(e.get('tgt'), dict) else {}
        tg[e.get('f')].add(f"{t_.get('o')}#{t_.get('id')}" + (f" g{int(_n(e.get('cg')))}" if _n(e.get('cg')) is not None else ''))
    if tg:
        out.append(f'  kring {len(by["kring"])} | campaign target by faction: '
                   + '; '.join(f'{f} {",".join(sorted(v))}' for f, v in sorted(tg.items(), key=lambda kv: str(kv[0]))))
    for a in ('gather', 'kstrike'):
        rows = by[a]
        if rows:
            out.append(f'  {a}: arr {_rng(_vals(rows, "arr"))} sup {_rng(_vals(rows, "sup"))} hold {_rng(_vals(rows, "hold"))}'
                       + (f' need {_rng(_vals(rows, "need"))}' if a == 'gather' else '') + f' ring {_rng(_vals(rows, "ring"))}')
    if by['wave']:
        w = by['wave']
        out.append(f'  wave (departures {len(w)}): target hp% {_rng(_vals(w, "hp"))} since {_rng(_vals(w, "since"))} '
                   f'nw {_rng(_vals(w, "nw"))} K {_rng(_vals(w, "K"))} A {_rng(_vals(w, "A"))}')
    if by['direct']:
        d = by['direct']
        surv = [s / n for s, n in ((_n(e.get('ns')), _n(e.get('n'))) for e in d) if s is not None and n]
        out.append(f'  direct (rows {len(d)}): age {_rng(_vals(d, "age"))} dmin {_rng(_vals(d, "dmin"))} survivors ns/n {_rng(surv, 2)}')
    return out


def _live_victory(ev):
    vp = ev['vplan']
    if not vp:
        return []
    lv = collections.defaultdict(list)
    for e in ev['bkill']:
        if e.get('act') == 'level':
            lv[e.get('f')].append(e)
    pairs = bad = 0
    ex = []
    for e in vp:
        # a `bkill` level row is logged only when the level or why changes, so the level in force at a vplan row is the
        # latest row at or before it (same pass: the vplan row is written first, the level row 0.5 s of game time later)
        vg = _n(e.get('g')) or 0
        prior = [b for b in lv.get(e.get('f'), []) if (_n(b.get('g')) or 0) <= vg + 0.5]
        near = max(prior, key=lambda b: _n(b.get('g')) or 0, default=None)
        if near is None:
            continue
        pairs += 1
        if _n(e.get('lvl')) != _n(near.get('lvl')) or e.get('why') != near.get('why'):
            bad += 1
            if len(ex) < 3:
                ex.append(f"{e.get('f')} {int((_n(e.get('g')) or 0)) // 60}m vplan {e.get('lvl')}/{e.get('why')} vs bkill "
                          f"{near.get('lvl')}/{near.get('why')}")
    wl = _cnt(str(e.get('why')) + ':' + _cnt([e.get('lvl')]).split(' ')[0] for e in vp)
    return [f'victory: vplan rows {len(vp)}, why:lvl {wl}'
            f' | vs the bkill level in force compared {pairs}, mismatch {bad}' + (' [' + '; '.join(ex) + ']' if ex else '')
            + f' | kd {_rng(_vals(vp, "kd"), 1)} target hp% {_rng(_vals(vp, "hp"))} mode {_cnt(e.get("mode") for e in vp)}'
            # the one decision (rules/victory.py): a denial with no counter implemented (gap), a leader's finish within
            # IMMINENT_D days (imm), the routes the game enables, the nearest finish with no leader needed
            + f' | gap {_cnt(e.get("gap") for e in vp if e.get("gap") not in (None, "-"))} imm {sum(1 for e in vp if _n(e.get("imm")))}'
              f' routes {_cnt(e.get("en") for e in vp)} no-leader rows {sum(1 for e in vp if not e.get("lead"))}'
              f' soonest finish {_rng(_vals(vp, "sd"), 1)} d']


def _live_oppress(ev):
    op, oc = ev['opick'], ev['oppress']
    if not (op or oc):
        return []
    pay = _vals(op, 'pay')
    return [f'oppression: opick {len(op)} (pay>0 {sum(p > 0 for p in pay)}/{len(pay)}, p {_rng(_vals(op, "p"))}, '
            f'bn {_rng(_vals(op, "bn"))}, mv% {_rng(_vals(op, "mv"))}, '
            f'cron {sum(v > 0 for v in _vals(op, "cr"))} feyd {sum(v > 0 for v in _vals(op, "fy"))}) | casts {_reasons(oc)}']


def _live_construction(ev):
    bs, es = ev['bstall'], ev['esteer']
    if not (bs or es):
        return []
    full = [e for e in bs if _n(e.get('r')) == 157]   # field parsed, `for : 157` cannot match
    per = collections.Counter((_ek(e.get('s')), e.get('k')) for e in full)   # (village, kind)
    vil = collections.defaultdict(list)
    for e in full:
        vil[_ek(e.get('s'))].append(_n(e.get('g')) or 0)
    vmax = 0   # most rows at one village inside any 900 s window (a row is the 2nd refusal that set a ban)
    for ts in vil.values():
        ts.sort()
        lo = 0
        for hi, t in enumerate(ts):
            while t - ts[lo] >= 900:
                lo += 1
            vmax = max(vmax, hi - lo + 1)
    top = per.most_common(1)
    return [f'construction: bstall {len(bs)} rows, r=157 {len(full)} over {len(per)} (village, kind) pairs in {len(vil)} villages, '
            f'max per pair {top[0][1] if top else 0}, max per village per 900 s {vmax}, '
            f'other r {_cnt(_er(e.get("r")) for e in bs if _n(e.get("r")) != 157)} | esteer why {_cnt(e.get("why") for e in es)}']


def _live_liberate(ev):
    sfc, sfca, sact, sdmg, wf = ev['sfc'], ev['sfca'], ev['sact'], ev['sdmg'], ev['wfail']
    ends = [e for e in ev['end'] if e.get('sa') == 'Liberate' and e.get('why') == 'Cancel']
    if not (sfc or sfca or sact or sdmg or wf):
        return []
    by = collections.defaultdict(list)
    for e in sfc:
        by[(e.get('f'), _ek(e.get('tgt')))].append(e)
    wait = collections.Counter()
    for e in ends:
        if _n(e.get('ph')) != 1:  # PH[1] = Waiting
            continue
        prev = [s for s in by.get((e.get('f'), _ek(e.get('tgt'))), []) if (_n(s.get('g')) or 0) <= (_n(e.get('g')) or 0)]
        wait['no sfc' if not prev else f"pc {prev[-1].get('pc')}"] += 1
    out = [f'liberation: sfc {len(sfc)} (pc {_cnt(e.get("pc") for e in sfc)})'
           + (f', sfca {len(sfca)}' if sfca else '')
           + f' | Liberate Waiting cancels {sum(wait.values())} ({_cnt(wait.elements())})'
           f' | Action cancels {sum(1 for e in ends if _n(e.get("ph")) == 5)}'
           f' | wfail {len(wf)} (with oid {sum(1 for e in wf if e.get("oid") is not None)}, sa {_cnt(e.get("sa") for e in wf)})'
           + (f' | sdmg {len(sdmg)}' if sdmg else '')]
    # Partition sact rows into order-linked, unlinked, and historic place-only (pre-§2 logs without lk/oid).
    # Keep absent forecasts (None) distinct from 0.
    linked = [e for e in sact if e.get('lk') is True or e.get('aid') is not None]
    unlinked = [e for e in sact if ('lk' in e or 'oid' in e) and not (e.get('lk') is True or e.get('aid') is not None)]
    historic = [e for e in sact if 'lk' not in e and 'oid' not in e]
    if sact:
        out.append(f'  sact attribution: linked {len(linked)}, unlinked {len(unlinked)}'
                   + (f', historic unverified (place-only) {len(historic)}' if historic else ''))
    for label, bucket in (('linked', linked), ('unverified place-only', historic)):
        for sa in ('Liberate', 'Pillage'):
            rows = [e for e in bucket if e.get('sa') == sa]
            if not rows:
                continue
            absent_fo = sum(1 for e in rows if e.get('fo') is None)
            absent_ft = sum(1 for e in rows if e.get('ft') is None)
            fm = [a / m for a, m in ((_n(e.get('fo')), _n(e.get('M'))) for e in rows) if a is not None and m]
            fh = [a / h for a, h in ((_n(e.get('ft')), _n(e.get('H'))) for e in rows) if a is not None and h]
            tag = ' [unverified]' if label != 'linked' else ''
            abs_note = f' (absent fo {absent_fo}, ft {absent_ft})' if (absent_fo or absent_ft) else ''
            out.append(f'  sact {sa}{tag} {len(rows)}: fo/M {_rng(fm, 2)} ft/H {_rng(fh, 2)}{abs_note}')
    return out


def _live_war(ev):
    rows = {'dmz war': [e for e in ev['dmz'] if e.get('act') == 'war'],
            'pguard war': [e for e in ev['pguard'] if e.get('act') == 'war'],
            'bkill war': [e for e in ev['bkill'] if e.get('act') == 'war'],
            'pdec blocked': [e for e in ev['pdec'] if e.get('act') == 'blocked'],  # engine predicate refused, waited out
            'opfail': ev['opfail']}
    if not any(rows.values()):
        return []
    out = ['war/ops refusals: ' + ' | '.join(f'{k} {len(v)}: {_reasons(v)}' for k, v in rows.items() if v)]
    if ev['opfail']:
        out.append('  opfail why ' + _cnt(e.get('why') for e in ev['opfail']))
    return out


def _g(e):
    return _n(e.get('g')) or 0


def _gov_threat(v):
    """`bthreat` `gov`: days to the faction's Governor win, negative when it has none."""
    v = _n(v)
    return 'none' if v is None or v < 0 else f'{v:g} d'


def _live_diplomacy(ev):
    ds, da, dw, dt, de = ev['dsend'], ev['dans'], ev['dwar'], ev['dtrt'], ev['dtend']
    if not (ds or da or dw or dt or de):
        return []
    sent = [e for e in ds if _n(e.get('r')) == 1]
    conf = [e for e in da if e.get('act') == 'confirm']
    acc = [e for e in conf if _n(e.get('r')) == 1]
    # TradeExpired = no request was pending: vanilla's answer alert re-confirms an offer already answered (our refusal of a
    # failed confirm, or the expiry) every AI tick until the alert dies; it changes nothing (no escrow, no blocked pair)
    stale = [e for e in conf if _er(e.get('r')) == 'TradeExpired']
    bad = [e for e in conf if _n(e.get('r')) != 1 and e not in stale]
    offers = {(e.get('f'), e.get('from'), e.get('ot')) for e in bad}  # one offer is retried every tick until answered
    ref = [e for e in da if e.get('act') == 'refuse' and e.get('why') != 'confirm']
    exp = [e for e in ref if _true(e.get('exp'))]
    wars = [e for e in dw if _n(e.get('r')) == 1]
    return [f'diplomacy: dsend {len(ds)} (sent {len(sent)}, refused locally {_cnt(_er(e.get("r")) for e in ds if _n(e.get("r")) != 1)}) '
            f'| dans {len(da)}: accepted {len(acc)}, confirm failed {len(offers)} offers ({len(bad)} rows, {_cnt(_er(e.get("r")) for e in bad)}), '
            f'stale re-confirm {len(stale)} rows (TradeExpired, no request pending: noise), '
            f'refused {len(ref) - len(exp)}, expired {len(exp)}, refused after a failed confirm {sum(1 for e in da if e.get("why") == "confirm")} '
            f'| dwar {len(dw)} (declared {len(wars)} by {_cnt(e.get("f") for e in wars)}; refused {_cnt(_er(e.get("r")) for e in dw if _n(e.get("r")) != 1)}) '
            f'| treaties started {len(dt)} (kinds {_cnt(e.get("k") for e in dt)}, renewed {sum(1 for e in dt if _n(e.get("re")) == 1)}) '
            f'ended {len(de)} (age x100 {_rng(_vals(de, "age"))})']


def _share_text(bp):
    if bp is None:
        return '-'
    # Whole basis points distinguish a narrow majority from exactly half.
    return f'{bp / 100:.2f}%' if 0 < abs(bp - 5000) <= 5 else f'{bp / 100:.1f}%'


def _live_choam(ev):
    ch = ev['choam']
    late = max(ev.get('gmax') or [0]) > 31 * 30  # market opens at game day 30 (CH_DAY_S 30 s)
    if not ch:
        if ev['chbuy']:
            return _live_chbuy(ev)
        if ev.get('market_filtered'):
            return []
        return ['choam: NO row although the match passed game day 30'] if late else []
    last, econ = {}, {}
    for e in sorted(ch, key=_g):
        last[e.get('f')] = e
    # choam precedes the purchase. A winning transaction has no later market snapshot.
    for e in ev['chbuy']:
        if (_n(e.get('n')) or 0) <= 0 or any(_n(e.get(k)) is None for k in ('bp1', 'sh1', 'tot')):
            continue
        f = e.get('f')
        if f not in last or (_g(e), e.get('_line') or 0) >= (_g(last[f]), last[f].get('_line') or 0):
            last[f] = e
    for e in sorted(ev['econ'], key=_g):
        econ[e.get('f')] = e
    parts = []
    for f, e in sorted(last.items(), key=lambda kv: str(kv[0])):
        settled = e.get('e') == 'chbuy'
        bp = _n(e.get('bp1' if settled else 'bp'))
        sh = e.get('sh1' if settled else 'sh')
        s = f"{f} share {_share_text(bp)} sh {_r0(sh)}/{_r0(e.get('tot'))}"
        s += ' after buy' if settled else f" eta {e.get('eta')} d lim {e.get('lim')}"
        x = econ.get(f)
        if x and (x.get('sfr') is not None or x.get('dsolf') is not None):
            s += f" (sfr {_r0(x.get('sfr'))} dsolf {_r0(x.get('dsolf'))})"
        parts.append(s)
    return [f'choam: rows {len(ch)} (why {_cnt(e.get("why") for e in ch)}) | last per faction: ' + '; '.join(parts)] + _live_chbuy(ev)


def _live_chbuy(ev):
    """Stake / bid purchases (`chbuy`): per faction the rows by why and mode, the highest share after a purchase (a bid shows
    > 50%) and the lots bought above their own ceiling (must be 0)."""
    cb = ev['chbuy']
    if not cb:
        return []
    bought = [e for e in cb if (_n(e.get('n')) or 0) > 0]
    over = [e for e in bought if _n(e.get('px')) is not None and _n(e.get('ceil')) is not None and _n(e['px']) > _n(e['ceil'])]
    top = {}
    for e in bought:
        bp = _n(e.get('bp1'))
        if bp is not None and bp > top.get(e.get('f'), -1):
            top[e.get('f')] = bp
    return [f'chbuy: rows {len(cb)} (why {_cnt(e.get("why") for e in cb)}, mode {_cnt(e.get("m") for e in bought)}) bought {len(bought)} lots '
            f'| top share after a buy: ' + ', '.join(f'{f} {_share_text(bp)}' for f, bp in sorted(top.items(), key=lambda kv: str(kv[0])))
            + f' | LOTS ABOVE CEILING {len(over)}' * bool(over)]


def _r0(v):
    v = _n(v)
    return '-' if v is None else f'{v:.0f}'


def _gov_days(e):
    """`cnest` `d` (contract `d%`: days x100 to the faction's earliest Governor win, 0 none)."""
    d = _n(e.get('d'))
    return 'no Governor win forecast' if not d else f'Governor win in {d / 100:g} days'


def _live_council(ev):
    cf, cr, cv, ce = ev['cnf'], ev['cnr'], ev['cnv'], ev['cnest']
    if not (cf or cr or cv or ce):
        return []
    import math
    bad = under = 0
    for e in cf:
        us, inf, c = _n(e.get('us')), _n(e.get('inf')), _n(e.get('cv'))   # the contract's `cv%` is the x100 scale of the logged key `cv`
        if us is None or inf is None or c is None:
            continue
        if us != math.floor(c / 100 + inf + 1e-6):
            bad += 1
        if us < c / 100 - 1e-6:
            under += 1
    votes = collections.defaultdict(list)
    for e in cv:
        votes[(e.get('n'), e.get('r'))].append(f"{e.get('f')} {e.get('v')}{'*' if _true(e.get('w')) else ''}")
    res = []
    for e in sorted(cr, key=_g):
        k = (e.get('n'), e.get('r'))
        res.append(f"c{e.get('n')} {e.get('r')} -> {e.get('wk')} v0/v1 {e.get('v0')}/{e.get('v1')} ["
                   + ', '.join(votes.get(k, [])) + ']')
    out = [f'council: councils seen {len(set(e.get("n") for e in cr))} (cnf rows {len(cf)}) | cnf us != floor(cv + inf): mismatch {bad} '
           f'of {len(cf)}, us < cv {under}']
    out.extend('  ' + r for r in res[:12])
    lastr = max(cr, key=_g, default=None)
    if lastr:
        gov, grem = lastr.get('gov'), _n(lastr.get('grem'))   # logged keys `gov` / `grem` (contract `grem%`: days x100, -100 none)
        out.append(f"  governor {gov} ({grem / 100:g} days left)" if gov and grem is not None and grem >= 0
                   else f"  governor {gov or 'none elected'} (last cnr, grem {lastr.get('grem')})")
    est = {}
    for e in sorted(ce, key=_g):
        est[e.get('f')] = e
    if est:
        out.append('  cnest lim: ' + '; '.join(f"{f} {e.get('lim')} {_gov_days(e)}" for f, e in sorted(est.items(), key=lambda kv: str(kv[0]))))
    return out


def _live_survival(ev):
    sv, oc, cf = ev['opsurv'], ev['opcell'], ev['opcfail']
    if not (sv or oc or cf):
        return []
    by = collections.defaultdict(list)
    for e in sorted(sv, key=_g):
        by[e.get('f')].append(e)
    eps, lat, nosrch, held = collections.Counter(), [], 0, []
    for f, rows in by.items():
        t0 = None
        for e in rows:
            m = int(_n(e.get('m')) or 0)
            if m & 1 and t0 is None:
                t0 = _g(e)
                eps[f] += 1
                started = False
            if t0 is not None and not started and m & 2:
                lat.append(_g(e) - t0)
                started = True
            if t0 is not None and not m & 1:
                nosrch += 0 if started else 1
                t0 = None
        last = rows[-1]
        lm = int(_n(last.get('m')) or 0)
        if lm & 4 and not lm & 1 and not any(c.get('f') == f and c.get('why') == 'end' and _g(c) >= _g(last) for c in oc):
            held.append(f)
    return [f'survival ops: detection episodes {_cnt(eps.elements()) if eps else "-"} | first m=1 to started search s {_rng(lat)}, '
            f'cleared with no search {nosrch} | opcell why {_cnt(e.get("why") for e in oc)} | opcfail {len(cf)}'
            + (f' (er {_cnt(_er(e.get("er")) for e in cf)})' if cf else '')
            + (f' | HELD SEARCH NOT RELEASED after detection cleared: {", ".join(map(str, held))}' if held else '')]


def _live_misc_rows(ev):
    out = []
    rs, cfr = ev['rsteer'], ev['cfire']
    vap = [e for e in ev['opcast'] if e.get('op') == 'MToxicVapors']
    if rs:
        out.append(f'research steering: rsteer {len(rs)} why {_cnt(e.get("why") for e in rs)} pick {_cnt(e.get("pick") for e in rs)}')
    if cfr:
        out.append(f'cease fire: cfire {len(cfr)} choice {_cnt(e.get("choice") for e in cfr)} why {_cnt(e.get("why") for e in cfr)}')
    cfh = ev['cfhold']
    if cfh:
        out.append(f'cease fire on the base: cfhold {len(cfh)} choice {_cnt(e.get("choice") for e in cfh)} by {_cnt(e.get("f") for e in cfh)}')
    if vap:
        out.append(f'toxic vapors: casts {len(vap)} by {_cnt(e.get("f") for e in vap)}')
    return out


_STOCK = {'Solari': 'sol', 'Spice': 'spi', 'Water': 'wat', 'Plascrete': 'pc', 'Influence': 'inf'}  # sres res -> snap key


def _live_offercap(ev):
    """Offer cap (rules/offercap.py): `dsend` sres quantities against the giver's stock. A `snap` is logged every 30 s, so the
    stock at the offer is not logged: Plascrete, Influence and Solari grow by up to ~60 % within one snap interval, and the
    ratio to the snap before reads over 0.5 for a capped offer (the 2026-12-16 fast match: 13 of 36 offers, all explained).
    The stock at the offer is taken as the larger of the snap before and the next snap (<= 90 s later) plus what the giver
    sent of that resource from the offer to that snap (income after the offer only raises it, so a real whole-stock offer,
    which leaves ~0, stays over). Same units on a real log: Solari 18473 vs snap sol 25000; Intel has no snap stock and is skipped."""
    snaps = collections.defaultdict(list)
    for e in sorted(ev['snap'], key=_g):
        snaps[e.get('f')].append(e)
    sent = collections.defaultdict(list)  # (giver, res) -> [(g, qty)] of accepted-or-not offers' sres
    for e in ev['dsend']:
        for r in e.get('sres') or []:
            if isinstance(r, dict) and _n(r.get('qty')) is not None:
                sent[(e.get('f'), r.get('res'))].append((_g(e), _n(r.get('qty'))))
    offers = over = overn = low = checked = raw = 0
    ratios = []
    for e in ev['dsend']:
        sres = e.get('sres')
        if not isinstance(sres, list) or not sres:
            continue
        offers += 1
        rows = snaps.get(e.get('f'), [])
        g = _g(e)
        before = max((s for s in rows if _g(s) <= g), key=_g, default=None)
        after = min((s for s in rows if g < _g(s) <= g + 90), key=_g, default=None)
        isover = israwover = islow = False
        for r in sres:
            k = _STOCK.get(r.get('res')) if isinstance(r, dict) else None
            q = _n(r.get('qty')) if isinstance(r, dict) else None
            st = _n(before.get(k)) if before and k else None
            if q is None or not st or st <= 0:
                continue
            checked += 1
            a = _n(after.get(k)) if after else None
            gone = sum(x for t, x in sent[(e.get('f'), r.get('res'))] if g <= t <= _g(after)) if after else q
            at = max(st, a + gone) if a is not None else st
            ratios.append(q / at)
            israwover |= q > math.ceil(0.5 * st) + 1e-6
            isover |= q > math.ceil(0.5 * at) + 1e-6
            islow |= _n(e.get('r')) == 1 and a is not None and a < 0.1 * st
        raw += israwover
        over += isover
        overn += isover and e.get('stl') == 'Normal'
        low += islow
    if not offers:
        return ['offer cap: 0 dsend rows with resources'] if ev['dsend'] else []
    return [f'offer cap: dsend with resources {offers} (qty/stock-at-offer pairs {checked}, med {_fmt2(_med(ratios))} max {_fmt2(max(ratios, default=None))}) '
            f'| qty > ceil(0.5 x stock at offer) {over} (stl Normal {overn}; vs the snap before alone {raw}, the rest is growth within the 30 s snap interval) '
            f'| giver next snap < 10% of the stock before {low}']


def _fmt2(v):
    return '-' if v is None else f'{v:.2f}'


def _live_hegfinish(ev):
    rows = ev['vheg']
    if not rows:
        return ['hegemony finish: vheg 0 rows']
    times, basis = _tax_times(ev)
    tax = [e for e in rows if any(abs(_g(e) - t) <= 60 for t in times) and (_n(e.get('td')) is not None)]
    zero = [e for e in tax if _n(e.get('td')) <= 1e-6]
    when = (f'tax times from the rows ({basis}): ' + ', '.join(f'g{t:.0f}' for t in times)) if times else 'no tax time in the rows (no ImperialTaxPaid hadd, tpay or afocus tx row)'
    return [f'hegemony finish: vheg {len(rows)} rows, factions {len(set(e.get("f") for e in rows))} | fin {_rng(_vals(rows, "fin"), 1)} '
            f'fin0 {_rng(_vals(rows, "fin0"), 1)} | rows cn>0 {sum(v > 0 for v in _vals(rows, "cn"))} cm>0 {sum(v > 0 for v in _vals(rows, "cm"))} '
            f'sv>0 {sum(v > 0 for v in _vals(rows, "sv"))} | td 0 within 60 s of a tax time ({when}): {len(zero)} of {len(tax)} rows']


def _tax_times(ev):
    """Game times of the Imperial tax settlements, read from the rows (never a constant: the schedule is the scenario's): the
    `hadd src ImperialTaxPaid` rows, else the `tpay` rows, else the `tx` (next tax time) of `afocus` rows; times within 60 s are one."""
    sources = (('hadd ImperialTaxPaid', [_g(e) for e in ev.get('hadd', ()) if e.get('src') == 'ImperialTaxPaid']),
               ('tpay', [_g(e) for e in ev.get('tpay', ())]),
               ('afocus tx', [_n(e.get('tx')) for e in ev.get('afocus', ()) if _n(e.get('tx')) is not None]))
    for name, gs in sources:
        if gs:
            out = []
            for g in sorted(gs):
                if not out or g - out[-1] > 60:
                    out.append(g)
            return out, name
    return [], None


def _live_afocus(ev):
    af, gf = ev['afocus'], ev['gfx']
    if not (af or gf):
        return ['annex focus: afocus 0 rows, gfx 0 rows']
    by = collections.Counter((e.get('f'), e.get('st')) for e in af)
    return ['annex focus: afocus ' + (', '.join(f'{f} {st} {n}' for (f, st), n in sorted(by.items(), key=str)) or '0 rows')
            + f' | gfx {len(gf)} (st {_cnt(e.get("st") for e in gf)}; boost {sum(e.get("st") == "boost" for e in gf)} '
              f'wait {sum(e.get("st") == "wait" for e in gf)} done {sum(e.get("st") == "done" for e in gf)} '
              f'holdend {sum(e.get("st") == "holdend" for e in gf)}) | why {_cnt(e.get("why") for e in af)}']


def _live_leadfund(ev):
    """Funding the leader (rules/dipobs.py `_leader_gate`, `dlead` rows): offers we did not send / acceptances we refused
    because the deal gave the leader our response targets the resource its route needs, and the ones allowed because what we
    got closed our own Spice shortage (dfc). The same pair and resource refused more than twice within a game minute is a
    retry loop (vanilla's doTrade offers again at once because the refused send set no timer)."""
    rows = ev['dlead']
    if not rows:
        return []
    ref = [e for e in rows if e.get('dn') in (True, 1)]
    out = [f'leader funding: dlead {len(rows)} act {_cnt(e.get("act") for e in rows)} | refused {len(ref)} allowed (own deficit) '
           f'{sum(1 for e in rows if e.get("dfc") in (True, 1))} | fed {_cnt(e.get("fed") for e in rows)} | '
           f'route {_cnt(e.get("rt") for e in rows)} | response {_cnt(e.get("rsp") for e in rows)}']
    worst = 0
    for e in ref:
        if e.get('act') == 'send':
            worst = max(worst, sum(1 for d in ref if d.get('act') == 'send' and d.get('f') == e.get('f') and d.get('to') == e.get('to')
                                   and d.get('fed') == e.get('fed') and 0 <= _g(d) - _g(e) <= 60))
    if worst > 2:
        out.append(f'  refused sends repeat: {worst} of one pair and resource within 60 s')
    return out


def _pact_offer(e):
    """A truce / pact (ImproveRelations) or ForcePeace offer: the ones `pairs.py` holds a war for (PD_HOLD). A vanilla
    resource or trade-agreement offer is not one (`Trading.doTrade` offers start on their own)."""
    return 'ImproveRelations' in f"{e.get('stre')}{e.get('rtre')}" or e.get('stl') == 'ForcePeace'


def _live_pdec(ev):
    pd, dw = ev['pdec'], ev['dwar']
    if not (pd or dw):
        return []
    out = []
    if pd:
        out.append(f'pair decisions: pdec {len(pd)} act {_cnt(e.get("act") for e in pd)} | why {_cnt(e.get("why") for e in pd)}')
    # a dwar on a pact partner (a treaty started by dtrt and not ended since, or our own truce that succeeded) or within
    # 120 s of our own dsend to the target breaks the "one decision per pair" rule
    bad = []
    for e in dw:
        pair, g = {e.get('f'), e.get('to')}, _g(e)
        recent = any(_pact_offer(d) and d.get('f') == e.get('f') and d.get('to') == e.get('to') and 0 <= g - _g(d) <= 120
                     for d in ev['dsend'])
        started = [d for d in ev['dtrt'] if {d.get('f'), d.get('to')} == pair and _g(d) <= g]
        ended = [d for d in ev['dtend'] if {d.get('f'), d.get('to')} == pair and _g(d) <= g]
        last_end = max((_g(d) for d in ended), default=-1)  # the war's own call logs its dtend first, so it ends the treaty here
        partner = len(started) > len(ended) or any(
            {p.get('f'), p.get('to')} == pair and p.get('act') == 'truce' and _n(p.get('r')) == 1 and last_end < _g(p) <= g for p in pd)
        if recent or partner:
            bad.append((e, recent, partner))
    if dw:
        out.append(f'  dwar {len(dw)}: on a partner {sum(1 for _, _, p in bad if p)}, within 120 s of our dsend {sum(1 for _, r, _ in bad if r)}'
                   + (' [' + '; '.join(f"{e.get('f')}->{e.get('to')} g{int(_g(e))}" for e, _, _ in bad[:3]) + ']' if bad else ''))
    return out


def _live_consistency(ev):
    """Step 3 exit check, judged from the logged rows only (no plan row exists yet, so the chosen action and the
    forgone gain are not read here). Double response: one offer (receiver, sender, `ot`) answered by two different acts
    (accept, refuse, cancel; a failed confirm and its retry refusal are not answers), or two acting `pdec` rows (war / truce /
    force) on one directed pair at one game second. Contradictory declaration: a declared `dwar` that sent / accepted a treaty offer
    within 120 s before, that lacks a matching `pdec` act war while under verified mod control (a path that skips the pair
    decision), or whose `pdec` stance `st` is 2 (a partner). Breaking an open treaty for a war is not one (every declared
    war ends the pair's treaties and has `st0` Peace): it is listed as info, per war the `pdec` why, the treaty's age
    and whether we bought that treaty (a `pdec` act force on the pair since it started). `unrouted
    war`: a `dstat` of st1 War with no `dwar` on the pair within a second (the status changed by a path that declares
    nothing, e.g. treason; a log without `dstat` falls back to a `dbrk` of st0 War, which sees only pairs that had a treaty). Stale offensive command:
    an ArmySiege / ArmyFight `order` on a faction whose treaty with the owner started while the order lived and the order
    outlived it by more than 10 s (`stop` row of its oid, none = until the log ends), an order issued while the treaty was open
    (an order row after the `dtend` of the same game second follows the war that ended the treaty: not issued under peace),
    or a `strike` start inside an open treaty. `bcamp` rows carry the target faction (`tf`) but are not judged here."""
    def pair(a, b):
        return frozenset((a, b))

    treaty = _pact_offer  # the offers `pairs.py` holds a war for; a vanilla trade-agreement offer is not one

    # open treaty intervals per pair: dtrt starts one, dtend or a declared war ends it
    marks = sorted([(_g(e), 0, pair(e.get('f'), e.get('to'))) for e in ev['dtrt']] +
                   [(_g(e), 1, pair(e.get('f'), e.get('to'))) for e in ev['dtend']], key=lambda m: (m[0], m[1]))
    spans, open_ = collections.defaultdict(list), {}
    for g, kind, p in marks:
        if kind == 0 and p not in open_:
            open_[p] = g
        elif kind == 1 and p in open_:
            spans[p].append((open_.pop(p), g))
    for p, g0 in open_.items():
        spans[p].append((g0, float('inf')))

    # double response
    answers = collections.defaultdict(list)
    for e in ev['dans']:
        act = e.get('act')
        if e.get('ot') is None or act not in ('confirm', 'refuse', 'cancel'):
            continue
        if (act == 'confirm' and _n(e.get('r')) != 1) or (act == 'refuse' and e.get('why') == 'confirm'):
            continue
        answers[(e.get('f'), e.get('from'), e.get('ot'))].append((_g(e), act))
    twice = [(k, v) for k, v in answers.items() if len({a for _, a in v}) > 1]
    acts = collections.defaultdict(list)
    for e in ev['pdec']:
        if e.get('act') in ('war', 'truce', 'force'):
            acts[(e.get('f'), e.get('to'), _g(e))].append(e)
    pass2 = [v for v in acts.values() if len(v) > 1]

    # contradictory declaration
    offer, partner, bad, broke = [], [], [], []
    missing, unassigned = 0, collections.Counter()
    for e in ev['dwar']:
        if _n(e.get('r')) != 1:
            continue
        p, g = pair(e.get('f'), e.get('to')), _g(e)
        sent = any(treaty(d) and _n(d.get('r')) == 1 and d.get('f') == e.get('f') and d.get('to') == e.get('to') and 0 <= g - _g(d) <= 120
                   for d in ev['dsend'])
        got = any(treaty(d) and d.get('act') == 'confirm' and _n(d.get('r')) == 1 and pair(d.get('f'), d.get('from')) == p
                  and 0 <= g - _g(d) <= 120 for d in ev['dans'])
        dec, ctrl, off, attributable = strategypairs.declaration_context(e, ev['decisions'], ev['launch'], ev['ai_off'])
        span = next((a for a, b in spans.get(p, ()) if a <= g <= b), None)
        missing_decision = not dec and attributable is True
        if missing_decision:
            missing += 1
        elif not dec:
            unassigned['AI off' if off else ctrl] += 1
        if sent or got:
            offer.append(e)
        on_partner = any(_n(d.get('st')) == 2 for d in dec)
        if on_partner:
            partner.append(e)
        if missing_decision or sent or got or on_partner:
            bad.append(e)
        if span is not None:
            age = next(((_n(d.get('age')) or 0) / 100 for d in ev['dtend'] if pair(d.get('f'), d.get('to')) == p and abs(_g(d) - g) < 1), None)
            bought = any(d.get('act') == 'force' and d.get('f') == e.get('f') and d.get('to') == e.get('to') and span - 1 <= _g(d) <= g
                         for d in ev['pdec'])
            broke.append(f"{e.get('f')}->{e.get('to')} g{int(g)} {dec[0].get('why') if dec else 'no pdec'} age {int(age) if age is not None else '?'}s "
                         f"bought {'y' if bought else 'n'}")
    declared = {(pair(e.get('f'), e.get('to')), _g(e)) for e in ev['declarations']}
    unrouted = {}
    if ev['dstat']:  # every status change: a war (st1 War) with no `dwar` of the pair within a second took another path
        wars = [(d, 'st1') for d in ev['dstat']]
    else:  # a log without `dstat`: the treaty breaks that left War (treason on a pair with a treaty)
        wars = [(d, 'st0') for d in ev['dbrk']]
    for d, key in wars:
        p, g = pair(d.get('f'), d.get('to')), _g(d)
        if d.get(key) == 'War' and not any(q == p and abs(x - g) <= 1 for q, x in declared):
            unrouted.setdefault((p, int(g)), d)

    # stale offensive command
    stops = {}
    for e in sorted(ev['stop'] + ev['end'], key=_g):  # `stop` rows and the `end` row of an order whose units died or left (no `stop`)
        if e.get('oid') is not None:
            stops.setdefault(e.get('oid'), _g(e))
    kept, issued = [], []
    ended_at = {}  # (pair, g of its dtend) -> log line: an order at that very second counts as issued under peace only above it
    for d in ev['dtend']:
        ended_at.setdefault((pair(d.get('f'), d.get('to')), _g(d)), d.get('_line'))
    for e in ev['order']:
        tgt = e.get('tgt')
        foe = tgt.get('o') if isinstance(tgt, dict) else None
        if e.get('act') not in ('ArmySiege', 'ArmyFight') or foe is None or foe == e.get('f'):
            continue
        g = _g(e)
        end = stops.get(e.get('oid'), float('inf'))
        for a, b in spans.get(pair(e.get('f'), foe), ()):
            if a + 1 < g <= b:
                line = ended_at.get((pair(e.get('f'), foe), b))
                # at the end second itself the treaty is already gone when the order row follows the dtend (the war that ended it
                # is declared by the same pass that issues the order); a log row without a line is read as after it
                if g == b and (line is None or e.get('_line') is None or e['_line'] > line):
                    continue
                issued.append(e)
                break
            if g <= a and min(end, b) - a > 10 and end > a:
                kept.append(e)
                break
    strikes = []
    for e in ev['strike']:
        if e.get('act') != 'start':
            continue
        a, en = e.get('a'), e.get('en')
        f, foe = (a.get('o') if isinstance(a, dict) else None), (en.get('o') if isinstance(en, dict) else None)
        if f and foe and any(x + 1 < _g(e) <= y for x, y in spans.get(pair(f, foe), ())):
            strikes.append(e)
    rows = (ev['dans'] or ev['pdec'] or ev['dwar'] or ev['order'] or ev['strike'] or ev['dbrk'] or ev['dstat'])
    if not rows:
        return []

    def eg(e):
        return f"{e.get('f')}->{e.get('to') or e.get('from')} g{int(_g(e))}"

    def ex(label, items):
        return f' [{label} {items[0]}]' if items else ''
    first = lambda xs: [eg(e) for e in xs[:1]]
    stale = len(kept) + len(issued) + len(strikes)
    other = ', '.join(f'{k} {v}' for k, v in sorted(unassigned.items()))
    scope = f'| missing decision outside verified mod control {other} ' if other else ''
    return [f'plan consistency: double response {len(twice) + len(pass2)} (offer answered twice {len(twice)}, pair acted twice in a pass {len(pass2)}) '
            f'| contradictory declaration {len(bad)} (after an offer sent/accepted {len(offer)}, on a partner {len(partner)}, no pair decision {missing}) '
            f'{scope}| unrouted war {len(unrouted)} '
            f'| stale offensive command {stale} (order kept after peace {len(kept)}, issued under peace {len(issued)}, strike under peace {len(strikes)}); '
            f'bcamp (tf) not judged, forgone gain only as pdec lost / hold'
            + ex('offer', [f'{k[1]}->{k[0]} ot{int(_n(k[2]) or 0)} {"/".join(a for _, a in v)}' for k, v in twice[:1]])
            + ex('pass', [f"{pp[0].get('f')}->{pp[0].get('to')} g{int(_g(pp[0]))} {'+'.join(str(e.get('act')) for e in pp)}" for pp in pass2[:1]])
            + ex('war', first(bad))
            + (f'; treaty broken for war {len(broke)} (info) [{"; ".join(broke[:4])}]' if broke else '')
            + ex('unrouted', [f"{d.get('f')}->{d.get('to')} g{int(_g(d))}" for d in list(unrouted.values())[:2]])
            + ex('kept', [f"{e.get('f')} {e.get('act')} on {e['tgt'].get('o')} g{int(_g(e))} until {int(stops.get(e.get('oid'), -1))}" for e in kept[:1]])
            + ex('issued', first(issued))]


def _live_treatycases(ev):
    """The step 3 exit-check cases that `plan consistency:` does not count (docs/TESTBED.md "Step 3 diplomacy cases"); each
    count says the case happened, the verdicts stay with `plan consistency:`. Both sides offered: pact offers of one pair in
    both directions within 60 s, by how many were sent. Unaffordable: a pact offer refused locally for MissingResources and
    whether the pair signed within 120 s anyway (the other side paid). Third-party treaty: a `dtrt` of two factions while a
    third has an ArmySiege / ArmyFight order on one of them; `stopped` = that order ended within 1 s by `AIOrders.onEvent`
    (treaty-scope must leave it alone). War -> peace: `dtrt` from War with a live offensive order of the pair, `alive`
    = still running 1 s later. Offers spanning a leader change: a sent offer whose answer came after a `vplan` sweep with
    another `lead` than at the send (AI receivers answer within about 1.4 s, so only a forced delay produces one)."""
    pacts = [e for e in ev['dsend'] if _pact_offer(e)]
    trts = ev['dtrt']
    if not (pacts or trts):
        return []
    pair = lambda e: frozenset((e.get('f'), e.get('to')))  # noqa: E731
    short = lambda e: f"{e.get('f')}->{e.get('to')} g{int(_g(e))}"  # noqa: E731

    by = collections.defaultdict(list)
    for e in sorted(pacts, key=_g):
        by[pair(e)].append(e)
    both = []
    for rows in by.values():
        i = 0
        while i < len(rows):
            win = [r for r in rows[i:] if _g(r) - _g(rows[i]) <= 60]
            if len({r.get('f') for r in win}) > 1:
                both.append(win)
                i += len(win)
            else:
                i += 1
    outcome = lambda win: ('none sent', 'one sent', 'both sent')[len({r.get('f') for r in win if _n(r.get('r')) == 1})]  # noqa: E731
    mr = [e for e in pacts if _er(e.get('r')) == 'MissingResources']
    paid = [e for e in mr if any(pair(d) == pair(e) and 0 <= _g(d) - _g(e) <= 120 for d in trts)]

    end = {}
    for e in sorted(ev['stop'] + ev['end'], key=_g):
        if e.get('oid') is not None:
            end.setdefault(e['oid'], (_g(e), e.get('src')))
    orders = [e for e in ev['order'] if e.get('act') in ('ArmySiege', 'ArmyFight') and isinstance(e.get('tgt'), dict)]

    def live(f_ok, foe_ok, g, delay=0):
        return [o for o in orders if f_ok(o.get('f')) and o['tgt'].get('o') in foe_ok and _g(o) <= g + delay
                and end.get(o.get('oid'), (float('inf'),))[0] >= g - 1]

    seen, third, killed = set(), [], []
    inv = collections.defaultdict(set)
    for d in trts:
        inv[int(_g(d))] |= {d.get('f'), d.get('to')}
    for d in trts:
        key = (pair(d), int(_g(d)))
        if key in seen:
            continue
        seen.add(key)
        g = _g(d)
        for o in live(lambda f: f not in inv[int(g)], pair(d), g):
            third.append((d, o))
            at, src = end.get(o.get('oid'), (float('inf'), None))
            if abs(at - g) <= 1 and src == 'AIOrders.onEvent':
                killed.append((d, o))
    wp = [d for d in trts if d.get('st0') == 'War' and d.get('st1') == 'Peace']
    wp_live = [(d, o) for d in wp for o in live(lambda f, d=d: f in pair(d), pair(d), _g(d)) if o['tgt'].get('o') != o.get('f')]
    wp_alive = [(d, o) for d, o in wp_live if end.get(o.get('oid'), (float('inf'),))[0] > _g(d) + 1]

    sweeps = sorted({(int(_g(e)), e.get('lead')) for e in ev['vplan']}, key=lambda s: (s[0], s[1] or ''))   # `lead` is None while no leader stands
    def lead_at(g):
        row = [s for s in sweeps if s[0] <= g]
        return frozenset(x for t, x in row if x and t == row[-1][0]) if row else frozenset()
    sends = {(e.get('f'), e.get('to'), e.get('ot')): e for e in ev['dsend'] if _n(e.get('r')) == 1 and e.get('ot') is not None}
    span = []
    for a in ev['dans']:
        s = sends.get((a.get('from'), a.get('f'), a.get('ot')))
        if s is None or a.get('act') not in ('confirm', 'refuse') or (a.get('act') == 'confirm' and _n(a.get('r')) != 1):
            continue
        if any(_g(s) < t <= _g(a) and lead_at(t) != lead_at(_g(s)) for t, _ in sweeps):
            span.append((s, a))
    ex = lambda label, items: f' [{label} {items[0]}]' if items else ''  # noqa: E731
    return [f'diplomacy cases: both sides offered {len(both)} ({_cnt(outcome(w) for w in both)}) '
            f'| unaffordable pact offer {len(mr)} (pair signed within 120 s {len(paid)}) '
            f'| third-party treaty {len(seen)} (live order of a third faction on a party {len(third)}, stopped by it {len(killed)}) '
            f'| war->peace {len(wp)} (live offensive order of the pair {len(wp_live)}, alive 1 s later {len(wp_alive)}) '
            f'| offers spanning a leader change {len(span)} ({_cnt(a.get("act") for _, a in span)})'
            + ex('both', [f"{short(w[0])} " + ' / '.join(f"{r['f']} {_er(r.get('r'))}" for r in w[:2]) for w in both[:1]])
            + ex('unpaid', [short(e) for e in mr[:1]])
            + ex('stopped', [f"{o.get('f')} {o.get('act')} on {o['tgt'].get('o')} by treaty {short(d)}" for d, o in killed[:1]])
            + ex('alive', [f"{o.get('f')} {o.get('act')} on {o['tgt'].get('o')} after {short(d)}" for d, o in wp_alive[:1]])
            + ex('spanning', [f"{short(s)} answered g{int(_g(a))} {a.get('act')}" for s, a in span[:1]])]


def _live_opvan(ev):
    ov = ev['opvan']
    if not ov:
        return []
    cs = [e for e in ov if e.get('op') == 'CellSearch']
    return [f'launches: opvan {len(ov)} (op {_cnt(e.get("op") for e in ov)}) | CellSearch with s {sum(e.get("s") is not None for e in cs)}, '
            f'without s {sum(e.get("s") is None for e in cs)}']


def _live_roleplay(ev):
    """Roleplay ban adherence per `rpon` rule (A may not declare on B before `until`): violations, blocked choices, expiry,
    verdict. Scenario rules (`rpon` src scn or none) judge the whole match; each adviser entry (src adv) is its own line over
    its episode, from its `rpon` to its `rpoff` or `until`, whichever is first."""
    out = []
    for on in sorted((e for e in ev['rpon'] if e.get('src') != 'adv'), key=_g):
        a, b = on.get('f'), on.get('to')
        until = _n(on.get('until'))
        live = lambda e: until is None or _g(e) < until  # noqa: E731 - the ban still holds at this row
        pair = lambda e: e.get('f') == a and e.get('to') == b  # noqa: E731
        wars = [e for e in ev['dwar'] if pair(e) and live(e)]
        routed = [_g(e) for e in ev['dwar'] if pair(e)]
        stat = [e for e in ev['dstat'] if pair(e) and live(e) and e.get('st1') == 'War'
                and e.get('st0') in ('Peace', 'TributeLiege', 'TributeSubject') and not any(abs(_g(e) - g) <= 1 for g in routed)]
        blk = [e for e in ev['rpblk'] if pair(e)]
        vet = [e for e in ev['rpblk'] if e.get('f') == a and e.get('src') == 'op' and e.get('to') is None]
        late = [e for e in blk if not live(e)]
        tru = [e for e in ev['dtru'] if pair(e) and live(e)]
        bad = wars or stat or late
        verdict = 'VIOLATION' if bad else ('ok' if blk or tru else 'inconclusive (the ban never bit)')
        by = {}
        for e in blk:
            by.setdefault(e.get('src'), []).append(e)
        parts = [f'{src} x{len(v)} (g {int(_g(v[0]))}..{int(_g(v[-1]))}, M/E {_r0(v[-1].get("M"))}/{_r0(v[-1].get("E"))})'
                 for src, v in sorted(by.items(), key=lambda kv: str(kv[0]))]
        line = (f'roleplay {a}->{b} until {"match end" if until is None else int(until)}: {verdict} | voluntary dwar {len(wars)} '
                f'| War without dwar (treason or an effect, unattributed) {len(stat)} | blocked {len(blk)}'
                + (f' [{"; ".join(parts)}]' if parts else '') + f' | dtru {len(tru)}'
                + (f' | ops vetoed {len(vet)} [{_cnt(e.get("op") for e in vet)}]' if vet else ''))
        if late:
            line += f' | EXPIRY BUG: {len(late)} rpblk rows after until (last g {int(_g(late[-1]))})'
        elif until is not None:
            line += f' | expired at g {int(until)}'
        out.append(line)
    offs = sorted((e for e in ev['rpoff'] if e.get('src') != 'scn'), key=_g)
    for on in sorted((e for e in ev['rpon'] if e.get('src') == 'adv'), key=_g):
        a, b, start, until = on.get('f'), on.get('to'), _g(on), _n(on.get('until'))
        pair = lambda e: e.get('f') == a and e.get('to') == b  # noqa: E731
        # A replacement closes the old entry and opens the new one at exactly the same g.
        # Consume the end once, otherwise it also hides violations of the replacement.
        off = next((offs.pop(i) for i, x in enumerate(offs) if pair(x) and _g(x) >= start), None)
        ends = [x for x in (until, _g(off) if off else None) if x is not None]
        end = min(ends) if ends else None
        inwin = lambda e: _g(e) >= start and (end is None or _g(e) < end)  # noqa: E731 - the entry holds at this row
        wars = [e for e in ev['dwar'] if pair(e) and inwin(e)]
        routed = [_g(e) for e in ev['dwar'] if pair(e)]
        stat = [e for e in ev['dstat'] if pair(e) and inwin(e) and e.get('st1') == 'War'
                and e.get('st0') in ('Peace', 'TributeLiege', 'TributeSubject') and not any(abs(_g(e) - g) <= 1 for g in routed)]
        blk = [e for e in ev['rpblk'] if pair(e) and inwin(e)]
        verdict = 'VIOLATION' if wars or stat else ('ok' if blk else 'inconclusive (the ban never bit)')
        why = (f'ended g {int(_g(off))} ({off.get("why")})' if off is not None and end == _g(off)
               else f'expires g {int(until)}' if until is not None else 'to match end')
        out.append(f'roleplay adviser {a}->{b} from g {int(start)}, {why}: {verdict} | voluntary dwar {len(wars)} '
                   f'| War without dwar (treason or an effect, unattributed) {len(stat)} | blocked {len(blk)}'
                   + (f' [{_cnt(e.get("src") for e in blk)}]' if blk else ''))
    return out


LIVE_KINDS = ('wflee', 'wsafe', 'weaten', 'rot', 'bcamp', 'bkill', 'vplan', 'opick', 'oppress', 'bstall', 'esteer', 'sfc',
              'sfca', 'sact', 'sdmg', 'wfail', 'dmz', 'pguard', 'pdec', 'opfail', 'end', 'dsend', 'dans', 'dwar', 'dtrt', 'dtend', 'choam', 'chbuy', 'econ',
              'cnf', 'cnr', 'cnv', 'cnest', 'opsurv', 'opcell', 'opcfail', 'rsteer', 'cfire', 'cfhold', 'opcast', 'snap', 'vheg', 'afocus', 'gfx',
              'opvan', 'dlead', 'order', 'stop', 'strike', 'dbrk', 'dstat', 'rpon', 'rpoff', 'rpblk', 'dtru', 'hadd', 'tpay')


def livecheck(events, launch=None, session_rows=None):
    """Compact per-area summaries of the rows the live checks of progress.md ask for (`mod log`, `mod log --score`)."""
    ev = {k: [] for k in LIVE_KINDS}
    for e in events:
        if e.get('e') in ev and not logdata.refused_order(e):
            ev[e['e']].append(e)
    ev['gmax'] = [max((_g(e) for e in events), default=0)]
    ev['market_filtered'] = not ev['choam'] and session_rows is not None and any(
        r.get('e') == 'choam' and not r.get('_validation_errors') and r.get('_parse', 'full') == 'full' for r in session_rows)
    # A filtered status change still needs its declaration. A filtered declaration
    # still needs its decision and the actor's control history from this session.
    ev.update(launch=launch, decisions=[], declarations=[], ai_off=[])
    if ev['dwar'] or ev['dstat'] or ev['dbrk']:
        toggles = []
        for r in events if session_rows is None else session_rows:
            if r.get('e') not in ('pdec', 'dwar', 'call'):
                continue
            if r.get('_validation_errors') or r.get('_parse', 'full') != 'full':
                continue
            if r.get('e') == 'pdec' and r.get('act') == 'war':
                ev['decisions'].append(r)
            elif r.get('e') == 'dwar' and _n(r.get('r')) == 1:
                ev['declarations'].append(r)
            elif r.get('e') == 'call' and str(r.get('fn')).endswith('set_isAI'):
                toggles.append(dict(r, _validation_errors=[]))
        ev['ai_off'] = matchoutcome.ai_off_periods(toggles)
    out = []
    for fn in (_live_worm, _live_rot, _live_basekill, _live_victory, _live_oppress, _live_construction, _live_liberate,
               _live_war, _live_diplomacy, _live_choam, _live_council, _live_survival, _live_misc_rows,
               _live_offercap, _live_hegfinish, _live_afocus, _live_pdec, _live_opvan, _live_leadfund, _live_consistency,
               _live_treatycases, _live_roleplay):
        try:
            out.extend(fn(ev))
        except Exception as exc:  # noqa: BLE001 - one malformed row must not hide the other areas
            out.append(f'{fn.__name__[6:]}: summary failed ({type(exc).__name__}: {exc})')
    return out
