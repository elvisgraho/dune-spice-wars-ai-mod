"""What the Annex scoring last saw: which neutral villages were Annex candidates, how many, the pick, and the Annex reserve.

`annex/valuation.py` and `annex/scoring.py` write per faction on each completed Annex pass:
- `acsc` (per-faction map: village -> game time of the pass that listed it as a neutral candidate with an Annex cost above 0);
- `acnn` (faction -> f64, how many neutral candidates that pass listed; set after the cost loop, so it reads the last full pass);
- `acbs` (faction -> highest positive final score after filters and Spice priority, cleared when none survive).
  The engine still draws from the top candidates by weight.
- `acmin` / `acmt` (`stamp_reserve`: faction -> cheapest neutral candidate's Authority cost and sample game time; `acmin` is removed
  when there is no neutral candidate, and `auth_bound` checks freshness within TR_AB_FRESH s against the faction's Authority stock).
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


def stamp_reserve(fb, b, cx, fac, cnmin, big):
    """Annex reserve: the cheapest neutral candidate's Authority cost per faction (maps `acmin` / `acmt` time), read by
    `auth_bound` and the Underworld HQ cap (rules/uhq.py) so escalating HQ installs don't eat the next easy Annex. Enemy
    villages don't hold it (user: with the map taken, Smugglers saved 175-205 Authority for Atreides' Hadras and the like
    and were refused 24 HQs at 15, match 2026-10-23 21:0x): clears old `acmin` before testing `cnmin < big` so an old
    timestamp alone cannot establish a reserve."""
    acm_lbl = _uid('an_acm')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'acmin'), fb.dyn(fac))  # none neutral: no reserve now
    fb.op('JSGte', a=cnmin, b=big, offset=acm_lbl)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'acmin'), fb.dyn(fac), fb.dyn(cnmin))
    acmt_now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=acmt_now, src=b.field(_state(fb, b, cx), 'time'))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'acmt'), fb.dyn(fac), fb.dyn(acmt_now))
    fb.label(acm_lbl)


def auth_bound(fb, b, cx, fac, free):
    """Fall through when faction `fac` is Authority-bound: a fresh Annex reserve reading (maps `acmin` / `acmt`, stamped by
    `stamp_reserve`: the cheapest neutral candidate's Authority cost, within TR_AB_FRESH s of its scoring) above its Authority
    stock, so each Authority is a step toward that Annex. Jump to `free` otherwise (no reading, a stale one, or the cost is
    covered). A Trade / Research / Political Agreement costs 10 now and 10 % of Authority production for as long as the pair
    keeps the peace (treaty `TreatyUpkeep`, both sides); its gain is Solari / Knowledge / Influence the Annex does not need
    (killplan 20261218-061533: Harkonnen d73-d90 aup 7.2 -> 4.96 for Trade Agreements while its Annex cost was ~188)."""
    cmv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acmin'), fb.dyn(fac))
    fb.op('JNull', reg=cmv, offset=free)
    cmt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acmt'), fb.dyn(fac))
    fb.op('JNull', reg=cmt, offset=free)
    cmf, age, au = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=age, src=cmt)
    fb.op('Sub', dst=age, a=b.field(_state(fb, b, cx), 'time'), b=age)
    fb.op('JSGt', a=age, b=b.const('f64', TR_AB_FRESH), offset=free)
    fb.op('SafeCast', dst=cmf, src=cmv)
    fb.op('Mov', dst=au, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSGte', a=au, b=cmf, offset=free)


def stamp_best(fb, b, cx, fac, candidates, n, scores):
    """Publish the highest positive final score. Return (leader or null, number of entries) for annempty."""
    head, ranked = _uid('asb'), _uid('asbr')
    i, entries = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    score, top_score = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    top = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=top)
    fb.op('Mov', dst=top_score, src=b.const('f64', 0))
    for r_ in (i, entries):
        fb.op('Mov', dst=r_, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=i, b=n, offset=ranked)
    entity = b.call('hl.types.ArrayObj.getDyn', candidates, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=entity, offset=head)
    value = b.call('haxe.ds.ObjectMap.get', scores, entity)
    fb.op('JNull', reg=value, offset=head)
    fb.op('Incr', dst=entries)
    fb.op('SafeCast', dst=score, src=value)
    fb.op('JSLte', a=score, b=top_score, offset=head)
    fb.op('Mov', dst=top_score, src=score)
    fb.op('Mov', dst=top, src=b.cast(entity, 'ent.Entity'))
    fb.op('JAlways', offset=head)
    fb.label(ranked)
    mp = _global_map(fb, b, cx, 'acbs')
    nul, done = _uid('asbn'), _uid('asbd')
    fb.op('JNull', reg=top, offset=nul)
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(fac), fb.dyn(top))
    fb.op('JAlways', offset=done)
    fb.label(nul)
    b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(fac))
    fb.label(done)
    return top, entries
