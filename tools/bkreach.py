"""Why a base-kill campaign never leaves phase 0: summarize one archive's `bcamp` rows.

    python tools/bkreach.py <archive.log> [g_from]

Prints, per faction after g_from: the `state` rows' phase counts, the mean of the `pmx` reasons P - Pm is made of
(busy / gate / life / nostg: bkcamp/numbers.py) as shares of P, the mean Pm / Da (the entry bar is BC_POT = 1.65), and
how many `sdrop` rows cast a drop. A `gate` share near 1 with ready drops going to trips is the arrival projection
refusing every army (killplan 120610); `busy` high is armies held by other orders."""
import collections
import re
import sys


def num(row, key):
    m = re.search(r'[ ,{]' + key + r' : (-?[\d.]+)', row)
    return float(m.group(1)) if m else None


def main(path, g0):
    ph = collections.defaultdict(collections.Counter)
    pmx = collections.defaultdict(list)
    ratio = collections.defaultdict(list)
    casts = collections.Counter()
    for row in open(path, encoding='utf-8', errors='replace'):
        m = re.search(r'AIMOD \{e : (\w+), f : (\w+)', row)
        if not m or m.group(1) not in ('bcamp', 'sdrop'):
            continue
        g = num(row, 'g')
        if g is None or g < g0:
            continue
        e, f = m.groups()
        if e == 'sdrop':
            if 'act : cast' in row:
                casts[f] += 1
            continue
        if 'act : state' in row:
            ph[f][int(num(row, 'ph'))] += 1
            pm, da = num(row, 'Pm'), num(row, 'Da')
            if da:
                ratio[f].append(pm / da)
        elif 'act : pmx' in row and num(row, 'p'):
            p = num(row, 'p')
            pmx[f].append([num(row, k) / p for k in ('busy', 'gate', 'life', 'nostg', 'pm')])
    for f in sorted(ph):
        r, x = ratio[f], pmx[f]
        mean = [round(sum(c) / len(x), 2) for c in zip(*x)] if x else []
        print(f, 'phases', dict(ph[f]), 'Pm/Da mean', round(sum(r) / len(r), 2) if r else None,
              'max', round(max(r), 2) if r else None, 'share of P busy/gate/life/nostg/pm', mean,
              'drops cast', casts[f])


if __name__ == '__main__':
    main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 0.0)
