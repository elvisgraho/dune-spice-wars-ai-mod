"""`emit_racer`: is a faction one of the factions racing to the hegemony win, read from public numbers only. The Diplomatic
Congresses vote (rules/ballotviews.py `_cg_score`, rules/cgwar.py) asks it of both sides of a war its winner would end: the
winner is forced into peace with every faction it is at war with (`Faction_ForceTruce`, docs/REVERSING.md "Diplomatic
Congresses result", the only thing the resolution does), so a trailer's win ends the pressure it puts on a racer and a racer's
win frees the racer. A racer is the named leader (map `bkl`, whatever its route) or any faction in the late hegemony band,
>= `LATE_KEEP` x `LATE_HEG` (the band that keeps a sitting leader and makes a `heg_contender`, rules/bkstate.py). The band is
read on the public Hegemony score, not on the leader decision: the decision names a leader only after the second racer is
past `LATE_HEG` too or a lead of `LEAD_HEG`, so a ballot of two racers at 19.7k / 20.1k (20261218-164535 c8, g4801; the leader
came g4940) saw no leader and valued three trailer wars on them as wars to be ended."""
from rules.common import *  # noqa: F401,F403
from rules.bkstate import LATE_HEG, LATE_KEEP, LEADER

RES_HEG = 7  # the Hegemony score in `ent.Faction.getResource` (rules/bkstate.py `heg_contender`)


def emit_racer(fb, b, cx, st, x, yes):
    """Jump to label `yes` when faction `x` (register or argument index) is a racer: the public leader of state register `st`
    (map `bkl`) or at Hegemony >= LATE_KEEP x LATE_HEG. Falls through otherwise."""
    nol = _uid('rwn')
    ldc = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, LEADER), fb.dyn(st)), 'ent.Faction')
    fb.op('JNull', reg=ldc, offset=nol)
    fb.op('JEq', a=x, b=ldc, offset=yes)
    fb.label(nol)
    xh = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=xh, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_HEG)))
    fb.op('JSGte', a=xh, b=b.const('f64', LATE_HEG * LATE_KEEP), offset=yes)
