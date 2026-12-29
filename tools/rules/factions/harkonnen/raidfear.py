"""Raid x Instill Fear (CANDIDATES C2): a Harkonnen whose Authority is the binding constraint pillages the neutral village its
Annex scoring wants next, so its Annex gets cheaper, instead of leaving it alone.

Data (work/data.original.cdb, engine `getOccupationActionCostDetails` / `concatAnnexationCostDetails`): the development
`InstillFear` (attribute Outpost_PreviouslyOwned_AnnexCost_MRatio, which no other development carries) blocks the trait `Pillaged` (+100% Annex
Authority for 90 days) and makes every pillage put one stack of the village trait `InstillFear` on it: Outpost_Pillaged_Cost_APercent -0.1 per
stack, stackingLimit 9, no duration (permanent while the village stands), whoever annexes it. The same pillage leaves the village Devastated
for 20 days (untargetable: no Annex either) and takes 2 days. So a stack saves 10% of the base cost but locks the village ~22 days: it only
brings the Annex forward while the missing Authority at its production (getCachedResNetProd per day) still takes longer than that lock
(FEAR_MIN_D); once the shortfall is shorter, waiting is faster and the village is annexed as usual. At the stack cap, or once
affordable, nothing is exempted.

`fear_pick` (called by raid.py after its Annex choices are known) sets `fzt` = the village raid may pillage although it is one of our
Annex choices (or annex-keep's), else Null: the faction has the development, the village is neutral, our Annex of it is unaffordable
(cost summed as `_annex_cost` / bkcamp read it, against the Authority stock), the shortfall at production is over FEAR_MIN_D days, and
fewer than FEAR_STACKS stacks stand on it. The target is sticky (map `fvil` faction -> village, set by `fear_note` when a raid launches on
it): while it is Devastated the Annex scoring's next choice must not be pillaged too (stacks spread over villages help none). It drops when
one of the checks fails. `fzd` = the shortfall in days (999: no production), `fzk` = the stacks now on it; the raid `start` row logs
`fz` = the stack this pillage makes (0: not a fear raid) and `fd`."""
from rules.common import RES_AUTHORITY, _annex_cost, _global_map, _uid
from rules.thresholds import _attr_index

FEAR_ATB = _attr_index('Outpost_PreviouslyOwned_AnnexCost_MRatio')
FEAR_TRAIT = 'InstillFear'
FEAR_STACKS = 9    # trait stacking limit
FEAR_MIN_D = 24    # Devastated plus time to approach and pillage

FEARMAP = 'fvil'


def fear_pick(fb, b, cx, fac, ax, fzt, fzd, fzk):
    """Fill fzt (ent.Entity reg), fzd, fzk (f64 regs) as the module doc says."""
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
    short = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=short, a=cost, b=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSLte', a=short, b=zero, offset=u + 'drop')  # affordable: vanilla annexes it
    days = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=days, src=b.const('f64', 999))
    prod = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=prod, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSLte', a=prod, b=zero, offset=u + 'np')
    fb.op('SDiv', dst=days, a=short, b=prod)
    fb.op('JSLt', a=days, b=b.const('f64', FEAR_MIN_D), offset=u + 'drop')  # saving it is quicker than the 22-day lock
    fb.op('JSLte', a=days, b=b.const('f64', 999), offset=u + 'np')
    fb.op('Mov', dst=days, src=b.const('f64', 999))
    fb.label(u + 'np')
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
