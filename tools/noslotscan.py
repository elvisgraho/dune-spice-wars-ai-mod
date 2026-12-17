"""Offline log scan of `heal` act=noslot rows (heal key: the structure has no free slot on the asking army's side).

usage: python tools/noslotscan.py <log> [<log> ...]
Prints per log: heal rows by act, noslot rows by faction / army kind / structure, and Resupply orders by outcome
(Fremen-style sietch trips: a Waiting cancel is `ph1`; later phases are deaths or supply, not slots).
Read-only; the heal key only adds PENALTY to the structure's sort key, it never refuses a trip."""
import collections
import re
import sys


def scan(path):
    heal, fac, kind, struct, orders = (collections.Counter() for _ in range(5))
    seen = set()
    for line in open(path, encoding='utf-8', errors='replace'):
        if line.startswith('AIMOD {e : heal'):
            act = re.search(r'act : (\w+)', line).group(1)
            heal[act] += 1
            if act == 'noslot':
                fac[re.search(r'f : (\w+)', line).group(1)] += 1
                m = re.search(r's : \{id : (\d+), k : (\w+)', line)
                struct[(m.group(2), m.group(1))] += 1
                kind[re.search(r'a : \{id : \d+, k : (\w+)', line).group(1)] += 1
        elif line.startswith('AIMOD {e : end') and 'type : Resupply' in line:
            m = re.search(r'oid : (\d+), f : (\w+), tgt : \{id : \d+, k : (\w+).*?ph : (\d+), why : (\w+)', line)
            if m and m.group(1) not in seen:
                seen.add(m.group(1))
                orders[(m.group(2), m.group(3), m.group(5), 'ph' + m.group(4))] += 1
    print(path.replace('\\', '/').rsplit('/', 1)[-1], 'heal rows', sum(heal.values()), dict(heal))
    print(' noslot by faction', dict(fac), '\n by army kind', dict(kind), '\n by structure', dict(struct))
    print(' Resupply orders (faction, target kind, why, phase):', dict(orders))


if __name__ == '__main__':
    for p in sys.argv[1:]:
        scan(p)
