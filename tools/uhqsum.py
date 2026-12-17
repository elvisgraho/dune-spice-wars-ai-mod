"""Compact multi-log summary of Smugglers UHQ use. python uhqsum.py LOG... (uses uhqlog's parsing)."""
import re, sys, collections, os
MB = {'Atreides': (520, 887), 'Harkonnen': (1555, 1122)}
rx = re.compile(r'AIMOD \{e : (\w+), f : Smugglers, (.*)')
def num(s, k):
    m = re.search(r'\b' + k + r' : (-?[\d.]+(?:e[-+]?\d+)?)', s); return float(m.group(1)) if m else None
for f in sys.argv[1:]:
    host = {}; res = []; nmax = 0; au = []; bc = None; nres_by_n = collections.Counter()
    with open(f, encoding='utf-8', errors='replace') as h:
        for l in h:
            if not l.startswith('AIMOD {e : '): continue
            m = rx.match(l)
            if not m: continue
            e, s = m.groups(); g = num(s, 'g')
            if e == 'uhqx':
                mm = re.search(r's : \{id : (\d+), k : Village, o : (\w+), p : ([^,]+), x : ([\d.]+), y : ([\d.]+)', s)
                if mm and mm.group(1) not in host:
                    o = mm.group(2); bx = MB.get(o); x, y = float(mm.group(4)), float(mm.group(5))
                    host[mm.group(1)] = (g / 30, o[:3], round(((x-bx[0])**2+(y-bx[1])**2)**.5) if bx else None)
            elif e == 'uhqres': res.append((g / 30, num(s, 'n'), num(s, 'au'), num(s, 'cmin')))
            elif e == 'snap': au.append(num(s, 'au'))
            elif e == 'bcamp' and bc is None:
                mm = re.search(r'tgt : \{id : \d+, k : (\w+), o : (\w+)', s)
                if mm: bc = mm.group(2)
    hs = sorted(host.values())
    cnt = collections.Counter(r[1] for r in hs)
    near = [(round(r[0]), r[1], r[2]) for r in hs if r[2] is not None and r[2] < 250]
    print(os.path.basename(f)[9:22], 'campaign tgt', bc, 'hosts', len(hs), dict(cnt), 'near<250', near)
    print('   res', len(res), 'first', [(round(r[0]), r[1], r[2], r[3]) for r in res[:2]], 'last', [(round(r[0]), r[1], r[2], r[3]) for r in res[-1:]], 'au mean', round(sum(au)/len(au)) if au else None, 'au>=cmin refused', sum(1 for r in res if r[2] >= r[3]))
