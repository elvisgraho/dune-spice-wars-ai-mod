"""The Annex top-3 swap's worth test (docs/AI-POLICY.md, Annex "cheaper first", item (3); called from valuation.py at
`afswap`). The swap spends the Authority on the cheaper `pick` now and puts the best `t1` back by the pick's whole cost;
waiting lands `t1` first, the pick after. In Hegemony-days with the faction's Authority rate r (cancels), c2 the pick's
cost, m what `t1` still lacks: swapping wins only when v2 (c2 + m) > v1 c2 (v = the village's Hegemony on landing,
+VH_SPECIAL in a special region). Equal values (the old rule) always swap; a special-region best (+1000, and its workshop)
is waited for when the pick is a plain village (killplan 20261218-153731 Smugglers: Hay-ur c 179 swapped to Arkanim c 149
at 147 Authority, `aswap` g3200-3460, landed g4482 at 5 a day; 144005 Harkonnen's Pelesek swapped to Tuoin / Lardah).

During `V_RESP == 'accelerate'` or near Hegemony victory (`heg >= SWAP_SPRINT_HEG`), do not idle on an unaffordable `t1`
when `pick` is already affordable (`au >= c2`) unless `t1` is within ~30 s (`<= 1 day` at net Authority prod) AND
`c1 - au <= SWAP_SOON_AUTH` (Match #57 g=7000-7580: Corrino sat on 169-203 Au for 580 s waiting on Hayno c=226 while
Annalulah c=169 was affordable, finishing 716 Heg short of 30k)."""
from rules.common import *  # noqa: F401,F403
from rules.common import _annex_cost, _global_map, _uid
from rules.bkstate import V_RESP
from rules.hegfinish import _village_value
from rules.hegvalue import VH_VILLAGE

SWAP_SPRINT_HEG = 27000.0  # Hegemony sprint floor: annex affordable `pick` now instead of waiting on `t1`
SWAP_SOON_AUTH = 15.0      # Authority shortfall cap: still allow worth-test wait only when `t1` is within ~30 s and <= this


def swap_waits(fb, b, cx, fac, t1, pick, miss1, stand):
    """Jumps to `stand` (the best stands: vanilla waits on it) when swapping `t1` for `pick` loses Hegemony-days; falls
    through to the swap otherwise, or when `miss1` (t1's missing list) is empty / null, Authority rate is not positive,
    or the faction is in `accelerate` / Hegemony sprint with `pick` already affordable and `t1` not imminent."""
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    sk_, spr_, norm_, heg_ = _uid('asv'), _uid('ass'), _uid('asn'), _uid('ash')
    fb.op('JNull', reg=miss1, offset=sk_)
    fb.op('JSLte', a=b.field(miss1, 'length'), b=zi, offset=sk_)
    aup = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=aup, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSLte', a=aup, b=zero, offset=sk_)
    sc2c = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sc2c, src=_annex_cost(fb, b, cx, b.cast(fb.dyn(pick), 'ent.Structure'), fac))
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, V_RESP), fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=heg_)
    fb.op('JEq', a=b.call('String.__compare', b.cast(rv, 'String'), fb.dyn(fb.string('accelerate'))), b=zi, offset=spr_)
    fb.label(heg_)
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', 7)), b=b.const('f64', SWAP_SPRINT_HEG), offset=norm_)
    fb.label(spr_)
    fb.op('JSLte', a=sc2c, b=zero, offset=norm_)
    sau = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sau, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSLt', a=sau, b=sc2c, offset=norm_)
    sc1c = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sc1c, src=_annex_cost(fb, b, cx, b.cast(fb.dyn(t1), 'ent.Structure'), fac))
    fb.op('JSGte', a=sau, b=sc1c, offset=norm_)
    sdiff = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=sdiff, a=sc1c, b=sau)
    fb.op('JSGt', a=sdiff, b=b.const('f64', SWAP_SOON_AUTH), offset=sk_)
    fb.op('JSGt', a=sdiff, b=aup, offset=sk_)
    fb.label(norm_)
    sv1 = _village_value(fb, b, cx, t1, b.const('f64', VH_VILLAGE))
    sv2 = _village_value(fb, b, cx, pick, b.const('f64', VH_VILLAGE))
    sm_, sl_, sr_ = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('DynGet', dst=sm_, obj=b.call('hl.types.ArrayObj.getDyn', miss1, zi), field=cx.s('qty'))
    fb.op('Add', dst=sl_, a=sc2c, b=sm_)
    fb.op('Mul', dst=sl_, a=sl_, b=sv2)
    fb.op('Mul', dst=sr_, a=sc2c, b=sv1)
    fb.op('JSLt', a=sl_, b=sr_, offset=stand)
    fb.label(sk_)
