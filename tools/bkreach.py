"""Why a base-kill campaign never leaves phase 0: summarize one archive's `bcamp` rows.

    python tools/bkreach.py <archive.log> [g_from]

Prints, per faction after g_from: the `state` rows' phase counts, the mean of the `pmx` reasons P - Pm is made of
(busy / gate / life / nostg: bkcamp/numbers.py) as shares of P, the mean Pm / Da (the entry bar is BC_POT = 1.65), and
how many `sdrop` rows cast a drop. A `gate` share near 1 with ready drops going to trips is the arrival projection
refusing every army (killplan 120610); `busy` high is armies held by other orders.
Then the verdict inputs: `need` = BC_POT x Da / P, the share of ALL member power that must be reachable for the entry bar
(above ~0.7 no projection can pass it: killplan 132825 needed 0.74 with Da 0.81M against P 1.8M, 125641 needed 0.53 with
Da 0.55M); `gfar` = the part of `gate` refused even at max supply (a walk the army cannot carry: only a foothold nearer
the base or a stronger leader-side change helps; the rest of `gate` is supply short now); and the foothold pick's
`footx` rows by why (3 staging already near, 4 no candidate passed, 5 power) with how many candidates the Annex cost
refused (`ncost` = `nc`: Authority, not distance, blocks the foothold)."""
import collections
import pathlib
import re
import sys


def pot():
    """BC_POT = BC_KILL x 1.1 from rules/bkcamp/phase.py (plain `NAME = number` lines; importing it loads the game data)."""
    src = (pathlib.Path(__file__).resolve().parent / 'rules' / 'bkcamp' / 'phase.py').read_text(encoding='utf-8')
    m = re.search(r'^BC_KILL\s*=\s*([\d.]+)', src, re.M)
    return float(m.group(1)) * 1.1 if m else 1.65


def num(row, key):
    m = re.search(r'[ ,{]' + key + r' : (-?[\d.]+)', row)
    return float(m.group(1)) if m else None


def main(path, g0):
    ph = collections.defaultdict(collections.Counter)
    pmx = collections.defaultdict(list)
    ratio = collections.defaultdict(list)
    casts = collections.Counter()
    need = collections.defaultdict(list)
    gfar = collections.defaultdict(list)
    foot = collections.defaultdict(collections.Counter)
    den = collections.defaultdict(lambda: [0, 0])  # `bkden` rows (neutral Annexes held back for the foothold's Authority) / candidates dropped
    pbar = pot()
    for row in open(path, encoding='utf-8', errors='replace'):
        m = re.search(r'AIMOD \{e : (\w+), f : (\w+)', row)
        if not m or m.group(1) not in ('bcamp', 'sdrop', 'bkden'):
            continue
        g = num(row, 'g')
        if g is None or g < g0:
            continue
        e, f = m.groups()
        if e == 'bkden':
            den[f][0] += 1
            den[f][1] += int(num(row, 'n') or 0)
            continue
        if e == 'sdrop':
            if 'act : cast' in row:
                casts[f] += 1
            continue
        if 'act : state' in row:
            ph[f][int(num(row, 'ph'))] += 1
            pm, da = num(row, 'Pm'), num(row, 'Da')
            if da:
                ratio[f].append(pm / da)
                if num(row, 'P'):
                    need[f].append((num(row, 'kp') or pbar) * da / num(row, 'P'))  # `kp`: the entry bar in force (the late-race pair), else the normal one
        elif 'act : pmx' in row and num(row, 'p'):
            p = num(row, 'p')
            pmx[f].append([num(row, k) / p for k in ('busy', 'gate', 'life', 'nostg', 'pm')])
            if num(row, 'gfar') is not None:
                gfar[f].append(num(row, 'gfar') / p)
        elif 'act : footx' in row:
            nc, nk = num(row, 'nc') or 0, num(row, 'ncost') or 0
            foot[f]['why %d%s' % (num(row, 'why'), ' all unaffordable' if nc and nk >= nc else '')] += 1
    for f in sorted(ph):
        r, x = ratio[f], pmx[f]
        mean = [round(sum(c) / len(x), 2) for c in zip(*x)] if x else []
        print(f, 'phases', dict(ph[f]), 'Pm/Da mean', round(sum(r) / len(r), 2) if r else None,
              'max', round(max(r), 2) if r else None, 'share of P busy/gate/life/nostg/pm', mean,
              'drops cast', casts[f])
        n_, g_ = need[f], gfar[f]
        print('   need (BC_POT x Da / P) mean', round(sum(n_) / len(n_), 2) if n_ else None,
              '| gfar share of P', round(sum(g_) / len(g_), 2) if g_ else None, '| footx', dict(foot[f]),
              '| bkden rows / neutral dropped', den[f])


if __name__ == '__main__':
    main(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 0.0)
