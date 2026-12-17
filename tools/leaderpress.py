"""What the coalition did against the hegemony leader's villages, from one AIMOD log (docs/AI-POLICY.md "Joint press").

    python tools/leaderpress.py <log> [--leader Atreides] [--from-g 840]

Prints, for the leader (default: the owner most raided / pressed by the others) from game second --from-g on:
 1. power: each faction's own total `T` and the leader's, from the `strat` rows (the coalition's sum against its stack);
 2. raid verdicts against the leader's villages per faction: `refuse` by why, and for `weak` how far our ready power
    (M) stood from the far bar (RAID_OWNED_FAR x their side H / terrain; 1.0 = at it; a row above 1 failed the local test: ENTER x
    what stands within LOCAL), for `ready` the supply
    reach (the vanilla siege check admits a village at most SD_VAN_K x supply / (SUP_U x VSUP_PATH) from our land);
 3. `bkpress` rows: villages seen / out of reach (no ready army within the press reach) / soft, rows with joint credit;
 4. every raid `start` on a leader village and how its order ended (`end` why / phase, how long it lived, the raid's own
    `abort` or the strat press `drop` that stopped it);
 5. army-seconds of the others' Military orders by target kind (leader / neutral).
A row is `AIMOD {e : kind, f : Faction, ...}`, time `g` (30 g = one game day). One pass over the file."""
import argparse
import collections
import re
import statistics
from pathlib import Path



def _threshold(name):
    """A plain `NAME = number` line of rules/thresholds.py (importing it loads the game data: not needed here)."""
    m = re.search(r'^' + name + r'\s*=\s*([\d.]+)', (Path(__file__).resolve().parent / 'rules' / 'thresholds.py').read_text(
        encoding='utf-8'), re.M)
    return float(m.group(1))


RAID_OWNED_FAR, SD_VAN_K, SUP_U, VSUP_PATH = (_threshold(n) for n in ('RAID_OWNED_FAR', 'SD_VAN_K', 'SUP_U', 'VSUP_PATH'))
KEEP = {'raid', 'bkpress', 'strat', 'order', 'end', 'dstop', 'sact', 'bkill'}
REACH = SD_VAN_K / (SUP_U * VSUP_PATH)  # land distance a unit of supply buys the vanilla siege check (a log estimate: the mod prices the engine's real path, VSUP_PATH is its fallback)


def field(row, key):
    m = re.search(r'[{, ]' + re.escape(key) + r' : ([^,}]+)', row)
    return m.group(1) if m else None


def village(row):
    """(owner, name) of the row's tgt village."""
    m = re.search(r'tgt : \{[^}]*?o : (\w+), p : ([^,]+),', row)
    return (None if m.group(1) == 'null' else m.group(1), m.group(2)) if m else (None, None)


def read(path):
    rows = collections.defaultdict(list)
    for line in Path(path).open(encoding='utf-8', errors='replace'):
        m = re.search(r'AIMOD \{e : (\w+)', line)
        if m and m.group(1) in KEEP:
            rows[m.group(1)].append(line.strip())
    return rows


def pick_leader(rows):
    """The consensus leader: the `bkill act leader` rows' target (the faction the base-kill coalition is bound to; the last
    one standing wins). Counting the villages the others raided named the most-raided owner instead (killplan 132825: Fremen,
    whose villages Harkonnen and Smugglers raided, over Atreides, the leader). Without such rows (an older archive) the
    most raided owner, as before."""
    named = [field(r, 'tgt') for r in rows['bkill'] if field(r, 'act') == 'leader']
    if named:
        return named[-1]
    c = collections.Counter()
    for r in rows['raid']:
        o, _ = village(r)
        if o and o != field(r, 'f') and field(r, 'act') in ('refuse', 'start'):
            c[o] += 1
    return c.most_common(1)[0][0] if c else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('log')
    ap.add_argument('--leader')
    ap.add_argument('--from-g', type=float, default=840)
    a = ap.parse_args()
    rows = read(a.log)
    leader = a.leader or pick_leader(rows)
    g0 = a.from_g
    print(f'leader {leader}, from g{g0:.0f}; supply reach = {REACH:.2f} x army supply (land distance)')

    print('\n1. power T (strat rows, median per 500 g)')
    tt = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in rows['strat']:
        if field(r, 'post') and float(field(r, 'g')) >= g0:
            tt[int(float(field(r, 'g')) // 500 * 500)][field(r, 'f')].append(float(field(r, 'T')))
    for g in sorted(tt):
        parts = {f: int(statistics.median(v)) for f, v in sorted(tt[g].items())}
        coal = sum(v for f, v in parts.items() if f != leader)
        print(f'  g{g}: {parts}  coalition {coal}  vs leader {parts.get(leader)}')

    print('\n2. raid verdicts on leader villages')
    ver = collections.defaultdict(collections.Counter)
    ratio = collections.defaultdict(list)
    ready = collections.defaultdict(list)
    for r in rows['raid']:
        if float(field(r, 'g') or 0) < g0 or village(r)[0] != leader or field(r, 'f') == leader:
            continue
        f, act, why = field(r, 'f'), field(r, 'act'), field(r, 'why')
        ver[f][f'{act} {why}' if why else act] += 1
        if why == 'weak' and act == 'refuse' and float(field(r, 'H')) > 0:
            need = float(field(r, 'H')) * RAID_OWNED_FAR / (float(field(r, 'tf')) / 100)
            ratio[f].append(float(field(r, 'M')) / need)
        if why == 'ready' and act == 'refuse':
            ready[f].append((village(r)[1], int(field(r, 'sd')), int(field(r, 'dm')), int(field(r, 'nr'))))
    for f, c in sorted(ver.items()):
        print(f'  {f}: {dict(c)}')
        if ratio[f]:
            v = sorted(ratio[f])
            print(f'     weak: ready power / bar  min {v[0]:.2f}  median {v[len(v) // 2]:.2f}  max {v[-1]:.2f}  (1.0 = launch)')
        if ready[f]:
            vs = collections.Counter(x[0] for x in ready[f])
            print(f'     ready: land distance sd by village {dict((n, [x[1] for x in ready[f] if x[0] == n][0]) for n in vs)}'
                  f'; nearest army median {int(statistics.median(x[2] for x in ready[f]))}')

    print('\n3. bkpress rows (villages n / no ready army in reach / soft / rows with joint credit)')
    bp = collections.defaultdict(list)
    for r in rows['bkpress']:
        if float(field(r, 'g')) >= g0:
            bp[field(r, 'f')].append((int(field(r, 'n')), int(field(r, 'reach')), int(field(r, 'soft')), int(field(r, 'jn')),
                                   int(field(r, 'ar') or 0), int(field(r, 'ay') or 0), int(field(r, 'ah') or 0)))
    for f, v in sorted(bp.items()):
        print(f'  {f}: rows {len(v)}  mean n {statistics.mean(x[0] for x in v):.1f}  out of reach {statistics.mean(x[1] for x in v):.1f}'
              f'  soft {statistics.mean(x[2] for x in v):.1f}  jn>0 {sum(1 for x in v if x[3] > 0)}'
              f'  armies in reach ar {statistics.mean(x[4] for x in v):.0f} ready ay {statistics.mean(x[5] for x in v):.0f}'
              f' campaign-held ah {statistics.mean(x[6] for x in v):.0f}')

    print('\n4. raid starts on leader villages and how they ended')
    orders = {}
    for r in rows['order']:
        if 'type : Military' in r:
            orders[field(r, 'oid')] = (float(field(r, 'g')), r)
    ends = {field(r, 'oid'): r for r in rows['end'] if 'type : Military' in r}
    stops = {field(r, 'oid'): field(r, 'src') for r in rows['dstop']}
    for oid, (g, r) in sorted(orders.items(), key=lambda x: x[1][0]):
        o, name = village(r)
        f = field(r, 'f')
        if g < g0 or o != leader or f == leader:
            continue
        e = ends.get(oid)
        ge = float(field(e, 'g')) if e else None
        print(f'  g{g:.0f} {f} {field(r, "sa")} {name} n {field(r, "n")}: ' + (
            f'ended g{ge:.0f} ({ge - g:.0f} g) {field(e, "why")} ph {field(e, "ph")} by {stops.get(oid) or "engine"}' if e else 'not ended'))

    print('\n5. army-g of the others\' Military orders by target')
    agg = collections.defaultdict(float)
    for oid, (g, r) in orders.items():
        f = field(r, 'f')
        if g < g0 or f == leader:
            continue
        o, _ = village(r)
        e = ends.get(oid)
        span = (float(field(e, 'g')) if e else g) - g
        agg[(f, field(r, 'sa'), 'leader' if o == leader else 'neutral/other')] += span * int(field(r, 'n') or 0)
    for k, v in sorted(agg.items()):
        print(f'  {k}: {v:.0f}')


if __name__ == '__main__':
    main()
