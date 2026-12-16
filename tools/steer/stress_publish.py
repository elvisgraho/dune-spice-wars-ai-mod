r"""Stress goalfeed.publish with N processes, one faction each (docs/strategy/MIXED-PLAY.md section 3). A tool, not a test.

  .venv\Scripts\python.exe tools\steer\stress_publish.py [--procs 4] [--times 25] [--work DIR]

Each process publishes TIMES goals for its own faction, goal k carrying observedGameS=k and targetId=1000+k. At the end
every faction must hold exactly one entry, the last goal, with revision TIMES. Writes only in --work (default: a fresh
temp dir, removed afterwards), never work/goals.json. Exit 0 on pass, 1 on any lost or stale goal."""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]


def worker(work, faction, times):
    sys.path[:] = [str(TOOLS)] + [q for q in sys.path if Path(q or '.').resolve() != Path(__file__).resolve().parent]
    import goalfeed
    for k in range(1, times + 1):
        goalfeed.publish({'faction': faction, 'op': 'set', 'observedGameS': k, 'expiresGameS': 86400,
                          'goal': {'kind': 'capture', 'targetId': 1000 + k, 'priority': 'normal'}}, work)


def check(work, factions, times):
    bad = []
    updates = json.loads((work / 'goals.json').read_text(encoding='utf-8'))['updates']
    state = json.loads((work / 'goals.state.json').read_text(encoding='utf-8'))['revisions']
    for f in factions:
        mine = [u for u in updates if u.get('faction') == f]
        if len(mine) != 1:
            bad.append(f'{f}: {len(mine)} entries')
        elif (mine[0].get('observedGameS'), mine[0].get('revision')) != (times, times):
            bad.append(f"{f}: last goal is observedGameS={mine[0].get('observedGameS')} revision={mine[0].get('revision')}"
                       f', want {times}')
        if state.get(f) != times:
            bad.append(f'{f}: state revision {state.get(f)}, want {times}')
    return bad


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--procs', type=int, default=4)
    p.add_argument('--times', type=int, default=25)
    p.add_argument('--work', type=Path)
    p.add_argument('--worker', help=argparse.SUPPRESS)  # internal: FACTION
    a = p.parse_args()
    if a.worker:
        worker(a.work, a.worker, a.times)
        return 0
    work = a.work or Path(tempfile.mkdtemp(prefix='goalstress-'))
    work.mkdir(parents=True, exist_ok=True)
    factions = [f'F{i}' for i in range(a.procs)]
    kids = [subprocess.Popen([sys.executable, __file__, '--worker', f, '--times', str(a.times), '--work', str(work)])
            for f in factions]
    codes = [k.wait() for k in kids]
    bad = [f'worker {f} exited {c}' for f, c in zip(factions, codes) if c] + check(work, factions, a.times)
    print(f'{a.procs} processes x {a.times} publishes in {work}: ' + ('FAIL' if bad else 'ok, every last goal present'))
    for line in bad:
        print('  ' + line)
    if not bad and not a.work:
        shutil.rmtree(work, ignore_errors=True)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
