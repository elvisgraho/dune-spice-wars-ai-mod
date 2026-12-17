"""The end of a testbed match: the `win` row of rules/winend.py in game.log. tools/match.ps1 asks `python -I winrow.py <game.log>
<byte offset>` every few seconds; a line `end: win <victory> <faction> g<g> blk<0|1>` (nothing when there is no row; blk 1: the victory
is blocked, so it is a milestone, not a verified win: tools/matchoutcome.py classifies) ends the match; no row until
the time cap ends it as `end: time` (match.ps1)."""
import re
import sys
from pathlib import Path

ROW = re.compile(r'AIMOD \{e : win, v : (\w+), f : (\w+), blk : (\d+),[^\r\n]*?g : ([0-9.]+)\}')
TAIL = 3 << 20  # a row is the last thing a match writes that matters: the runner polls every few seconds


def find(text):
    """(victory, faction, game seconds, blk) of the first `win` row in the log text, or None."""
    m = ROW.search(text)
    return (m.group(1), m.group(2), float(m.group(4)), int(m.group(3))) if m else None


def read_tail(path, offset=0, cap=TAIL):
    """The log text from byte `offset` (0 when the file is shorter: a new launch recreated it), at most the last `cap` bytes."""
    with open(path, 'rb') as f:
        size = f.seek(0, 2)
        start = max(0 if offset > size else offset, size - cap)
        f.seek(start)
        return f.read().decode('utf-8', 'replace')


def end_line(found):
    victory, faction, g, blk = found
    return f'end: win {victory} {faction} g{g:.0f} blk{blk}'


if __name__ == '__main__':
    try:
        found = find(read_tail(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 0))
    except OSError:
        found = None
    if found:
        print(end_line(found))
