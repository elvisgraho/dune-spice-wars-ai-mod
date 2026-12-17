"""Authority idle while the Annex reserve refuses HQs: per log, the days from the first refusal row with au >= cmin
(the Annex affordable) to the next Authority drop (an Annex or HQ bought) in the Smugglers snap series.
python uhqidle.py LOG..."""
import re, sys, os
def num(s, k):
    m = re.search(r'\b' + k + r' : (-?[\d.]+(?:e[-+]?\d+)?)', s); return float(m.group(1)) if m else None
rx = re.compile(r'AIMOD \{e : (snap|uhqres), f : Smugglers, (.*)')
tot = []
for f in sys.argv[1:]:
    snaps = []; res = []
    with open(f, encoding='utf-8', errors='replace') as h:
        for l in h:
            if not l.startswith('AIMOD {e : '): continue
            m = rx.match(l)
            if not m: continue
            e, s = m.groups(); g = num(s, 'g') / 30
            if e == 'snap': snaps.append((g, num(s, 'au')))
            else: res.append((g, num(s, 'au'), num(s, 'cmin'), num(s, 'n')))
    idle = []
    done = set()
    for g, au, cm, n in res:
        if au < cm: continue
        nxt = next(((sg, sa) for (sg, sa), (pg, pa) in zip(snaps[1:], snaps) if sg > g and sa < pa - 20), None)
        if nxt and nxt[0] not in done:
            done.add(nxt[0]); idle.append(round(nxt[0] - g, 1))
        elif not nxt: idle.append(None)
    d = [x for x in idle if x is not None]
    print(os.path.basename(f)[9:15], 'spells', len(idle), 'idle days to next spend', idle[:12], 'mean', round(sum(d)/len(d), 1) if d else None)
