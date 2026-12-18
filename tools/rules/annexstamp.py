"""What the Annex scoring last saw (read by rules/pillagecost.py): which neutral villages were Annex candidates, how many, and the pick.

`annex/valuation.py` writes, per faction, on every scoring pass:
- `acsc` (per-faction map: village -> game time of the pass that listed it as a neutral candidate with an Annex cost above 0);
- `acnn` (faction -> f64, how many neutral candidates that pass listed; set after the cost loop, so it reads the last full pass);
- `acbs` (faction -> the pass's best candidate, the village the Annex pipeline takes next; removed when there is none).
A village the scan never listed (out of reach, unscorable, `getSiegeableVillages` dropped it) is no Annex we would make, and a Pillage of it
delays nothing (killplan 20261218-112940: Sablat, Sadram and Haddad were refused by `pillcost` 27 times, none of them in any `acand` row)."""
from rules.common import *  # noqa: F401,F403


def stamp_candidate(fb, b, cx, fac, se, ncn):
    """Neutral candidate `se` (Entity register) of faction `fac`'s scoring pass: stamp it and count it into `ncn` (f64 register)."""
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'acsc', fac), fb.dyn(se), fb.dyn(now))
    fb.op('Add', dst=ncn, a=ncn, b=b.const('f64', 1))


def stamp_count(fb, b, cx, fac, ncn):
    """The pass's neutral candidate count (f64 register `ncn`), after its cost loop."""
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'acnn'), fb.dyn(fac), fb.dyn(ncn))


def stamp_best(fb, b, cx, fac, best):
    """The pass's best candidate (Entity register, may be null: none)."""
    mp = _global_map(fb, b, cx, 'acbs')
    nul, done = _uid('asbn'), _uid('asbd')
    fb.op('JNull', reg=best, offset=nul)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(fac), fb.dyn(best))
    fb.op('JAlways', offset=done)
    fb.label(nul)
    b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(fac))
    fb.label(done)
