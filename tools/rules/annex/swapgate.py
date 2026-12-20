"""The Annex top-3 swap's worth test (docs/AI-POLICY.md, Annex "cheaper first", item (3); called from valuation.py at
`afswap`). The swap spends the Authority on the cheaper `pick` now and puts the best `t1` back by the pick's whole cost;
waiting lands `t1` first, the pick after. In Hegemony-days with the faction's Authority rate r (cancels), c2 the pick's
cost, m what `t1` still lacks: swapping wins only when v2 (c2 + m) > v1 c2 (v = the village's Hegemony on landing,
+VH_SPECIAL in a special region). Equal values (the old rule) always swap; a special-region best (+1000, and its workshop)
is waited for when the pick is a plain village (killplan 20261218-153731 Smugglers: Hay-ur c 179 swapped to Arkanim c 149
at 147 Authority, `aswap` g3200-3460, landed g4482 at 5 a day; 144005 Harkonnen's Pelesek swapped to Tuoin / Lardah)."""
from rules.common import *  # noqa: F401,F403
from rules.common import _annex_cost, _uid
from rules.hegfinish import _village_value
from rules.hegvalue import VH_VILLAGE


def swap_waits(fb, b, cx, fac, t1, pick, miss1, stand):
    """Jumps to `stand` (the best stands: vanilla waits on it) when swapping `t1` for `pick` loses Hegemony-days; falls
    through to the swap otherwise, or when `miss1` (t1's missing list) is empty / null or the Authority rate is not
    positive (swap as before)."""
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    sk_ = _uid('asv')
    fb.op('JNull', reg=miss1, offset=sk_)
    fb.op('JSLte', a=b.field(miss1, 'length'), b=zi, offset=sk_)
    fb.op('JSLte', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)), b=zero, offset=sk_)
    sv1 = _village_value(fb, b, cx, t1, b.const('f64', VH_VILLAGE))
    sv2 = _village_value(fb, b, cx, pick, b.const('f64', VH_VILLAGE))
    sm_, sc2c, sl_, sr_ = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('DynGet', dst=sm_, obj=b.call('hl.types.ArrayObj.getDyn', miss1, zi), field=cx.s('qty'))
    fb.op('Mov', dst=sc2c, src=_annex_cost(fb, b, cx, b.cast(fb.dyn(pick), 'ent.Structure'), fac))
    fb.op('Add', dst=sl_, a=sc2c, b=sm_)
    fb.op('Mul', dst=sl_, a=sl_, b=sv2)
    fb.op('Mul', dst=sr_, a=sc2c, b=sv1)
    fb.op('JSLt', a=sl_, b=sr_, offset=stand)
    fb.label(sk_)
