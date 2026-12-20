"""Pillage x Annex (AI-POLICY §5a "Pillage cost"): a neutral village we would still annex is not pillaged when the Annex it makes
dearer costs more Hegemony than the loot is worth.

Data (work/data.original.cdb): siege action `Pillage` rewards `hegemony: VillagePillaged`, whose amount is 0, so the Pillage's own
reward is Solari (the village's production, ~1000: PILL_LOOT) and the Devastated trait; its results put the trait `Pillaged` on the
pillager (+100% Annex Authority there for 2700 s = 90 days: the base cost again) and `Devastated` 20 days on the village (no siege action
at all, no Peaceful Annex). `capcontest.annex_now` only guards an Annex payable within RAID_ANNEX_SOON s (1.5 days); a village payable in
5 days was pillaged, and its cost doubled for the 90 days that outlast the match (killplan 20261218-100309: Smugglers at Authority 113,
Annex of Ara-Al'sud 149, Pillage g730, cost 298 until the end and never annexed; Authority 81-245 went to 19 Underworld HQs).

The weighing is Built (94)'s (rules/uhq.py), Hegemony per Authority. The Pillage costs the Authority the Annex gets dearer by (the
village's current Annex cost c: the +100% is its base again) and an Authority buys Hegemony at the cheapest neutral Annex's rate, a
village (`ControlledRegions`, 600..800) / `acmin`: lost = village Hegemony x c / acmin. The loot is worth PILL_LOOT / HEG_PRICE
Hegemony (econ.py prices a Hegemony point at HEG_PRICE Solari, a guess; a Pillage gives no Hegemony itself). Nothing is lost when:
the faction pays no Pillaged penalty (Instill Fear: FEAR_ATB, `raidfear.py` governs its pillages; Illicit Methods: PILL_ATB), the
village carries the trait already (the doubled cost stands, a refresh adds none inside the match), or the Authority stock plus its
net production over the days to the earliest forecast finish (`uhq._days_left`) never reaches c: that Annex is never made.

Refined (killplan 20261218-112940, Smugglers: 90 refusals, 0 pillages, `lost` 800 against `gain` 166 on every row since `lost` = village
Hegemony x c / cref is never below 800 once the Annex is payable by the finish): the loss is only the Annex we would actually make.
(1) Horizon: the Pillaged +100% lasts PILL_DAYS (90, data 2700 s), so the Authority reached is stock + production x min(days to the
finish, PILL_DAYS); the forecast alone read 319 days at g3500, the match ended at g6881. (2) A village the faction's last Annex scoring
pass did not list (map `acsc`, rules/annexstamp.py) is no Annex: free (Sablat / Sadram / Haddad: 27 refusals, never in any `acand` row).
(3) The pass's own pick (`acbs`) is weighed in full (the first design's case, Ara-Al'sud). (4) Any other candidate is free while the
other candidates (`acnn` - 1) are at least as many as the Annexes the reachable Authority buys at the cheapest cost (reach / cref): the
Annex pipeline takes another village at its price, which is the only thing the pillage changes.
`pillage_dear` falls through when the Pillage costs more than it loots (the caller skips it), else jumps to `no`. Logs `raid`
act=skip why=pillcost (au, c = the Annex cost, lost / gain in Hegemony, d days to the finish), once per 60 s per village."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.bkstate import plan_did
from rules.hegvalue import _heg_val, VH_VILLAGE
from rules.uhq import _days_left

PILL_CASH_SOL = 500  # skip Authority protection veto when Solari stock < this (cash crunch)
PILL_CASH_NET = 10   # ... or Solari net production < this
PILL_IDLE_AU = 150   # ... or Authority stock >= this (already sitting on idle Authority)


def pillage_dear(fb, b, cx, helpers, fac, v, ve, no):
    """Neutral village v (Structure register; ve the same as Entity) for faction fac: fall through when pillaging it costs more
    Hegemony than it loots, else jump to `no` (see module doc)."""
    u = _uid('pdr')
    zero = b.const('f64', 0)
    # Cash crunch or idle Authority: never over-veto fast ~1,000-Solari neutral pillages
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', PILL_CASH_SOL), offset=no)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', PILL_CASH_NET), offset=no)
    has = cx.fn('ent.Object.hasAttribute')
    hat = [a.value for a in cx.code.types[has.type.value].definition.args]
    hobj, href, hfac = fb.reg(hat[0]), fb.reg(hat[2]), fb.reg(hat[3])
    fb.op('Mov', dst=hobj, src=fac)
    fb.op('Null', dst=href)
    fb.op('Null', dst=hfac)
    hres = fb.reg(cx.t('bool'))
    for atb in (FEAR_ATB, PILL_ATB):  # no Pillaged +100% for this faction: nothing dearer
        fb.op('Call4', dst=hres, fun=has.findex.value, arg0=hobj, arg1=b.const('i32', atb), arg2=href, arg3=hfac)
        fb.op('JTrue', cond=hres, offset=no)
    cost = _annex_cost(fb, b, cx, v, fac)
    fb.op('JSLte', a=cost, b=zero, offset=no)
    _has_trait(fb, b, cx, v, 'Pillaged', no)  # already taxed
    au, prod, days, hz, reach = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=au, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSGte', a=au, b=b.const('f64', PILL_IDLE_AU), offset=no)
    fb.op('Mov', dst=prod, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSGte', a=prod, b=zero, offset=u + 'p')
    fb.op('Mov', dst=prod, src=zero)
    fb.label(u + 'p')
    _days_left(fb, b, cx, days)
    fb.op('Mov', dst=hz, src=days)  # the Pillaged +100% lasts PILL_DAYS: only the Authority reached inside that window is taxed
    fb.op('JSLte', a=hz, b=b.const('f64', PILL_DAYS), offset=u + 'h')
    fb.op('Mov', dst=hz, src=b.const('f64', PILL_DAYS))
    fb.label(u + 'h')
    fb.op('Mul', dst=reach, a=prod, b=hz)
    fb.op('Add', dst=reach, a=reach, b=au)
    fb.op('JSLt', a=reach, b=cost, offset=no)  # that Annex is never paid inside the window
    # an Annex candidate? (rules/annexstamp.py: the faction's last scoring pass listed it, a village the scan never lists is no Annex)
    now, st = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    stv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'acsc', fac), fb.dyn(ve))
    fb.op('JNull', reg=stv, offset=no)
    fb.op('SafeCast', dst=st, src=stv)
    fb.op('Sub', dst=st, a=now, b=st)
    fb.op('JSGt', a=st, b=b.const('f64', PILL_CAND_FRESH), offset=no)
    cref = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cref, src=cost)
    cmv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acmin'), fb.dyn(fac))
    fb.op('JNull', reg=cmv, offset=u + 'c')
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=cmv)
    fb.op('JSLte', a=q, b=zero, offset=u + 'c')
    fb.op('JSGte', a=q, b=cost, offset=u + 'c')
    fb.op('Mov', dst=cref, src=q)  # the cheapest neutral Annex sets what an Authority buys
    fb.label(u + 'c')
    # the pass's own pick is the Annex we make next: weighed in full (killplan 100309: Ara-Al'sud, the cheapest, pillaged at Authority 113
    # of 149). Any other candidate costs nothing while the Authority reached in the window buys fewer Annexes than the OTHER candidates
    # offer: we take another one at its price (killplan 112940: Mar-dad, Eygah, Nunin of 8-17 candidates, 4 Annexes in reach, 90 refusals)
    bsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acbs'), fb.dyn(fac))
    fb.op('JNull', reg=bsv, offset=u + 'f')
    fb.op('JEq', a=bsv, b=fb.dyn(ve), offset=u + 'f')
    ncv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acnn'), fb.dyn(fac))
    fb.op('JNull', reg=ncv, offset=u + 'f')
    others, need = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=others, src=ncv)
    fb.op('Sub', dst=others, a=others, b=b.const('f64', 1))
    fb.op('SDiv', dst=need, a=reach, b=cref)
    fb.op('JSGte', a=others, b=need, offset=no)
    fb.label(u + 'f')
    lost, gain = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=lost, src=_heg_val(fb, b, cx, fac, 'ControlledRegions', VH_VILLAGE))
    fb.op('Mul', dst=lost, a=lost, b=cost)
    fb.op('SDiv', dst=lost, a=lost, b=cref)
    fb.op('Mov', dst=gain, src=b.const('f64', PILL_LOOT / HEG_PRICE))
    fb.op('JSLte', a=lost, b=gain, offset=no)  # the loot outweighs the Annex it delays
    _throttle(fb, b, cx, 'rpdear', ve, 60, u + 'q')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', fb.string('skip')),
                                         ('why', fb.string('pillcost')), ('tgt', ve), ('au', au), ('c', cost),
                                         ('lost', lost), ('gain', gain), ('d', days)])
    fb.label(u + 'q')
