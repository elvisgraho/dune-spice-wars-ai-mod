"""Instill Fear buys a cheaper future neutral Annex when funding takes longer than a raid.

The development blocks Pillaged and applies a permanent -10% Authority stack to
the village. Devastated still prevents capture for 20 days. Share the funding
window with ordinary raid scoring so both paths agree when to leave it open.
The faction's fvil entry remembers an accepted raid through Devastated. Drop it
on ownership change, invalid cost, a short wait or the stack cap.
"""
from rules.annexfunds import annex_wait_days
from rules.common import PILL_LOCK_D, _annex_cost, _global_map, _uid, game_rows
from rules.thresholds import _attr_index

FEAR_ATB = _attr_index('Outpost_PreviouslyOwned_AnnexCost_MRatio')
FEAR_TRAIT = 'InstillFear'
FEAR_STACKS = next(r['props']['stackingLimit'] for r in game_rows('trait', False) if r['id'] == FEAR_TRAIT)
FEARMAP = 'fvil'


def fear_pick(fb, b, cx, fac, ax, fzt, fzd, fzk):
    """Set the target, funding delay in days and current stacks, or Null and zeroes."""
    u = _uid('fz')
    zero = b.const('f64', 0)
    fb.op('Null', dst=fzt)
    fb.op('Mov', dst=fzd, src=zero)
    fb.op('Mov', dst=fzk, src=zero)
    has = cx.fn('ent.Object.hasAttribute')
    hat = [a.value for a in cx.code.types[has.type.value].definition.args]
    hobj, href, hfac = fb.reg(hat[0]), fb.reg(hat[2]), fb.reg(hat[3])
    fb.op('Mov', dst=hobj, src=fac)
    fb.op('Null', dst=href)
    fb.op('Null', dst=hfac)
    hres = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=hres, fun=has.findex.value, arg0=hobj, arg1=b.const('i32', FEAR_ATB), arg2=href, arg3=hfac)
    fb.op('JFalse', cond=hres, offset=u + 'x')
    fvm = _global_map(fb, b, cx, FEARMAP)
    cand = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=cand)
    kept = b.call('haxe.ds.ObjectMap.get', fvm, fb.dyn(fac))
    fb.op('JNull', reg=kept, offset=u + 'ax')
    fb.op('Mov', dst=cand, src=b.cast(kept, 'ent.Entity'))
    fb.op('JAlways', offset=u + 'chk')
    fb.label(u + 'ax')
    fb.op('Mov', dst=cand, src=ax)
    fb.label(u + 'chk')
    fb.op('JNull', reg=cand, offset=u + 'x')
    # neutral only (an owned village's Annex is Liberate / a siege, not this)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', cand), offset=u + 'drop')
    cs = fb.reg(cx.t('ent.Structure'))
    fb.op('Mov', dst=cs, src=b.cast(fb.dyn(cand), 'ent.Structure'))
    cost = _annex_cost(fb, b, cx, cs, fac)
    fb.op('JSLte', a=cost, b=zero, offset=u + 'drop')
    _, days = annex_wait_days(fb, b, cx, fac, cost)
    fb.op('JSLt', a=days, b=b.const('f64', PILL_LOCK_D), offset=u + 'drop')
    # stacks on it now (TraitsManager.getTraitTotalStacksCount of the village's traits)
    tm = b.call('ent.Object.get_traits', cand)
    fb.op('JNull', reg=tm, offset=u + 'ok')
    gf = cx.fn('logic.TraitsManager.getTraitTotalStacksCount')
    ga = [a.value for a in cx.code.types[gf.type.value].definition.args]
    regs = [tm, fb.string(FEAR_TRAIT)]
    for k in range(2, len(ga)):
        r = fb.reg(ga[k])
        fb.op('Null', dst=r)
        regs.append(r)
    gn = fb.reg(cx.t('i32'))
    fb.op('CallN', dst=gn, fun=gf.findex.value, args=regs)
    fb.op('JSGte', a=gn, b=b.const('i32', FEAR_STACKS), offset=u + 'drop')
    fb.op('ToSFloat', dst=fzk, src=gn)
    fb.label(u + 'ok')
    fb.op('Mov', dst=fzt, src=cand)
    fb.op('Mov', dst=fzd, src=days)
    fb.op('JAlways', offset=u + 'x')
    fb.label(u + 'drop')
    b.call('haxe.ds.ObjectMap.remove', fvm, fb.dyn(fac))
    fb.label(u + 'x')


def fear_note(fb, b, cx, fac, best, fzt, fzk, fzo):
    """At a raid launch: fzo (f64 reg, set 0 by the caller) = the stack this pillage makes when `best` is the fear target
    (fzt), and the target becomes sticky."""
    u = _uid('fn')
    fb.op('JNull', reg=fzt, offset=u)
    fb.op('JNotEq', a=best, b=fzt, offset=u)
    fb.op('Add', dst=fzo, a=fzk, b=b.const('f64', 1))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, FEARMAP), fb.dyn(fac), fb.dyn(best))
    fb.label(u)
