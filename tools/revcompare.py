"""Compare two match logs (OLD, NEW) per AI faction and in total, normalised per game hour.

Release gate of docs/STRATEGIC-PLANS.md step 4: target retention, missed opportunities, losses and time to the
next scoring event against the previous revision; stop adding abstractions if the decisions are unchanged.

    .venv/Scripts/python.exe -B tools/revcompare.py OLD.log NEW.log

Rows are parsed by tools/aireport.py (parse_lines). Offline comparison of two logs only; it judges nothing
(matches differ in seed and seating, README "What offline tests may check"). Metric meanings: docs/TESTBED.md.
"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from aireport import parse_lines  # noqa: E402

# decision rows (what the AI chose), not telemetry; compared as counts per game hour
DECISION_KINDS = {
    'order', 'end', 'stop', 'pdec', 'afocus', 'strat', 'strike', 'chbuy', 'disc', 'raid', 'hunt', 'rally', 'space',
    'bunker', 'dsend', 'dans', 'dwar', 'dbrk', 'dtrt', 'treaty', 'odead', 'okeep', 'tdrop', 'sweak', 'bkill',
    'alone', 'scout', 'drain', 'opcast', 'opfail', 'opveto', 'opgate', 'strand', 'retreat', 'spos', 'tveto',
    'obuy', 'buyx', 'cpdis', 'sengage', 'tpick', 'peace', 'fpeace', 'dmz', 'dpick',
}


def load(path):
    with open(path, encoding='utf-8', errors='replace') as fh:
        return parse_lines(fh)


def hours(events):
    """Game hours of the log (largest `g`)."""
    g = max((e['g'] for e in events if isinstance(e.get('g'), (int, float))), default=0)
    return max(g / 3600.0, 1e-9)


def ai_factions(events):
    """AI factions = those with daily `snap` rows."""
    return sorted({e['f'] for e in events if e['e'] == 'snap' and isinstance(e.get('f'), str)})


def _share(num, den):
    return num / den if den else None


def faction_metrics(events, f):
    """Raw counts and times for one faction (or all when f is None)."""
    rows = [e for e in events if f is None or e.get('f') == f]
    m = defaultdict(float)
    drops = Counter()
    captures = []
    focused = set()
    structs = []
    heg = []
    for e in rows:
        k, g = e['e'], e.get('g')
        act, st, why = e.get('act'), e.get('st'), e.get('why')
        if k == 'afocus':
            if st == 'set':
                m['focus_set'] += 1
                m['focus_reset'] += e.get('tgt') in focused   # same target set again after an earlier set
                focused.add(e.get('tgt'))
            elif st in ('done', 'drop'):
                m['focus_end'] += 1
                drops['focus ' + str(st) + ' ' + str(why)] += 1
                if st == 'done' or why == 'gone':   # target resolved (ours, or taken / gone), not abandoned
                    m['focus_resolved'] += 1
                if why == 'gone':
                    m['miss_focus_gone'] += 1
        elif k == 'strike' and act == 'end':
            m['strike_end'] += 1
            m['strike_done'] += why == 'done'
            if why in ('ran', 'weak'):
                m['miss_strike_lost'] += 1
        elif k == 'strat' and act == 'drop':
            m['press_end'] += 1
            m['press_done'] += why == 'done'
            if why in ('weak', 'slow'):
                m['miss_press_dropped'] += 1
            drops['press drop ' + str(why)] += 1
        elif k == 'end' and e.get('type') == 'Military' and e.get('act') == 'ArmySiege':
            m['siege_end'] += 1
            ok = why == 'Success'
            m['siege_ok'] += ok
            if ok and e.get('sa') == 'Annex' and isinstance(g, (int, float)):
                captures.append(g)
        elif k == 'odead':
            m['armies_lost'] += 1
        elif k == 'pdec':
            if act == 'blocked':
                m['miss_pdec_blocked'] += 1
            elif act == 'wait':
                m['miss_pdec_wait'] += 1
        elif k == 'chbuy' and why in ('price', 'budget', 'refused'):
            m['miss_chbuy_' + why] += 1
        elif k == 'disc':
            if act == 'launch':
                pass
            elif act == 'noslot':
                m['miss_disc_noslot'] += 1
            else:
                m['miss_disc_refused'] += 1
        elif k == 'raid' and act == 'refuse':
            m['miss_raid_refused'] += 1
        elif k == 'snap' and isinstance(e.get('structs'), (int, float)) and isinstance(g, (int, float)):
            structs.append((g, e['structs']))
        elif k == 'vheg' and isinstance(e.get('h'), (int, float)) and isinstance(g, (int, float)):
            heg.append((g, e['h']))
    m['structs_lost'] = sum(max(0.0, a[1] - b[1]) for a, b in zip(structs, structs[1:]))
    m['structs_gained'] = sum(max(0.0, b[1] - a[1]) for a, b in zip(structs, structs[1:]))
    m['captures'] = len(captures)
    captures.sort()
    gaps = [b - a for a, b in zip(captures, captures[1:])]
    m['_gaps'] = gaps
    m['first_capture_s'] = captures[0] if captures else None
    heg.sort()
    m['heg_gain'] = heg[-1][1] - heg[0][1] if len(heg) > 1 else 0.0
    m['_drops'] = drops
    return m


def total_metrics(per_faction):
    """Sum of the per-faction metrics (series like structs / vheg are per faction, never mixed across them)."""
    tot = defaultdict(float)
    tot['_drops'], tot['_gaps'] = Counter(), []
    firsts = []
    for m in per_faction:
        for k, v in m.items():
            if k == '_drops':
                tot[k] += v
            elif k == '_gaps':
                tot[k] += v
            elif k == 'first_capture_s':
                firsts.append(v)
            elif v is not None:
                tot[k] += v
    firsts = [v for v in firsts if v is not None]
    tot['first_capture_s'] = sum(firsts) / len(firsts) if firsts else None
    return tot


def decision_rates(events, f, hrs):
    """Count per game hour of each decision row kind/act/why for the faction (all when f is None)."""
    c = Counter()
    for e in events:
        if e['e'] not in DECISION_KINDS or (f is not None and e.get('f') != f):
            continue
        key = e['e']
        sub = e.get('act') or e.get('st')
        if sub:
            key += '/' + str(sub)
        if e.get('why') is not None:
            key += ':' + str(e['why'])
        c[key] += 1
    return {k: v / hrs for k, v in c.items()}


def delta_report(old, new, top=12):
    """(overlap share, top deltas) of two rate dicts. overlap = sum(min) / sum(max): 100% = identical decisions."""
    keys = set(old) | set(new)
    mx = sum(max(old.get(k, 0), new.get(k, 0)) for k in keys)
    mn = sum(min(old.get(k, 0), new.get(k, 0)) for k in keys)
    ds = sorted(keys, key=lambda k: -abs(new.get(k, 0) - old.get(k, 0)))[:top]
    return (mn / mx if mx else 1.0), [(k, old.get(k, 0), new.get(k, 0)) for k in ds]


def _fmt(v, pct=False, nd=1):
    if v is None:
        return '-'
    return f'{100 * v:.0f}%' if pct else f'{v:.{nd}f}'


def metric_lines(mo, mn, ho, hn):
    """[(label, old, new)] where per-hour counts use each log's own hours; shares and means are not scaled."""
    def per_h(key):
        return mo[key] / ho, mn[key] / hn
    lines = []
    lines.append(('focus resolved (done|gone / ended)', _fmt(_share(mo['focus_resolved'], mo['focus_end']), True),
                  _fmt(_share(mn['focus_resolved'], mn['focus_end']), True)))
    lines.append(('focus set /h', *map(_fmt, per_h('focus_set'))))
    lines.append(('focus re-set same tgt /h', *map(_fmt, per_h('focus_reset'))))
    lines.append(('strike done (done / ends)', _fmt(_share(mo['strike_done'], mo['strike_end']), True),
                  _fmt(_share(mn['strike_done'], mn['strike_end']), True)))
    lines.append(('press done (done / drops)', _fmt(_share(mo['press_done'], mo['press_end']), True),
                  _fmt(_share(mn['press_done'], mn['press_end']), True)))
    lines.append(('siege success (ok / ended)', _fmt(_share(mo['siege_ok'], mo['siege_end']), True),
                  _fmt(_share(mn['siege_ok'], mn['siege_end']), True)))
    for key in sorted({k for k in list(mo) + list(mn) if k.startswith('miss_')}):
        lines.append((f'missed {key[5:]} /h', *map(_fmt, per_h(key))))
    lines.append(('armies lost /h', *map(_fmt, per_h('armies_lost'))))
    lines.append(('structures lost /h', *map(_fmt, per_h('structs_lost'))))
    lines.append(('structures gained /h', *map(_fmt, per_h('structs_gained'))))
    lines.append(('village captures /h', *map(_fmt, per_h('captures'))))
    mean = [sum(m['_gaps']) / len(m['_gaps']) if m['_gaps'] else None for m in (mo, mn)]
    lines.append(('s between captures (mean)', _fmt(mean[0], nd=0), _fmt(mean[1], nd=0)))
    lines.append(('s to first capture', _fmt(mo['first_capture_s'], nd=0), _fmt(mn['first_capture_s'], nd=0)))
    lines.append(('Hegemony gained /h (vheg h)', *map(lambda v: _fmt(v, nd=0), per_h('heg_gain'))))
    return lines


def compare(old_events, new_events):
    ho, hn = hours(old_events), hours(new_events)
    facs = sorted(set(ai_factions(old_events)) | set(ai_factions(new_events)))
    out = [f'OLD {ho:.2f} game h, {len(old_events)} rows | NEW {hn:.2f} game h, {len(new_events)} rows | per-hour = per game hour']
    per = {f: (faction_metrics(old_events, f), faction_metrics(new_events, f)) for f in facs}
    per[None] = (total_metrics([p[0] for p in per.values()]), total_metrics([p[1] for p in per.values()]))
    for f in facs + [None]:
        mo, mn = per[f]
        out.append(f"\n## {f or 'TOTAL (AI factions summed)'}")
        out.append(f"{'metric':<34}{'OLD':>9}{'NEW':>9}")
        out += [f'{lab:<34}{a:>9}{b:>9}' for lab, a, b in metric_lines(mo, mn, ho, hn)]
        for tag, cnt in (('OLD', mo['_drops']), ('NEW', mn['_drops'])):
            if cnt:
                out.append(f'  {tag} drops: ' + ', '.join(f'{k} {v}' for k, v in cnt.most_common(6)))
        ov, ds = delta_report(decision_rates(old_events, f, ho), decision_rates(new_events, f, hn))
        out.append(f'decisions: overlap {100 * ov:.0f}% (sum min / sum max of per-hour counts over {len(DECISION_KINDS)} decision kinds; 100% = unchanged)')
        out += [f'  {k:<34}{a:>8.1f}{b:>8.1f}  {b - a:+.1f}/h' for k, a, b in ds]
    return '\n'.join(out)


def main(argv):
    if len(argv) != 3:
        print('usage: revcompare.py OLD.log NEW.log')
        return 2
    print(compare(load(argv[1]), load(argv[2])))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
