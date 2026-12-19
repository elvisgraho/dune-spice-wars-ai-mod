"""Base-kill campaign helper: foothold / stepping-stone village walk gate (`_village_leg`, split out of muster.py).

Separates short foothold village legs from long base-kill marches (`_arrive_gate`):
- Uses `helpers['rlen']` (zone-route length without `rlenw`'s `RLEN_WORM_D = 95.24` base-kill worm hold): live `footsg`
  across 172353 / 171421 / 174920 proved stacks arrive at 1-hop villages (147-215 units) with 95-100% max supply; charging
  95.24 units on top of `BC_VIL_ARR` (66.67) blocked adjacent neutral stepping stones (`Zay-dak` 147, `Za-iel` 165, `Lardah` 147)
  at `ms = 140-185` (`footx why=4 nc=0 nl>0` for 103 rows in 172353).
- In the candidate scan (`from_land=True`), starts from `nearest_nodrain_struct(fac, tgt, x)` — the exact own no-drain
  structure where `ff_gather_point` gathers the pack — rather than `stg` (nearest to `be`).
- Credits a ready unlocked Supply Drop (`DROP_FREE`, fresh within `SD_FRESH`, or active `DROP_ZONES` on `tgt`'s zone) for
  non-mechanical armies, lowering the arrival floor from `BC_VIL_ARR` (66.67) to `SUP_RESERVE` (16.67), matching
  `aimod_raidsup` while `sdrop.py` protects and casts that drop on `FOOT_ANNEX` if the fight runs low."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.bkcamp.capkeep import nearest_nodrain_struct
from rules.bkcamp.shared import *  # noqa: F401,F403

BC_VIL_ARR = 30 * SUP_DRAIN_S + SUP_RESERVE  # supply an army must still hold on reaching a village it will besiege: ~30 s of drain (the
                                             # militia fight until the occupation range is entered, where the drain stops: `isInHostileZone` false in `isInOccupationRange`)
                                             # + the reserve (50 + 17 = 67). Not BC_DEP_SUP x max: that share is for the base fight, with no drain stop


def _foot_drop_credit(fb, b, cx, fac, tgt, yes, army=None):
    """Jump to `yes` when a free Supply Drop (`DROP_FREE`, fresh within `SD_FRESH`) or an active drop on `tgt`'s zone
    (`DROP_ZONES`) covers the militia fight at `tgt`; falls through otherwise (and for mechanical armies)."""
    u = _uid('fdc')
    if army is not None:
        fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', army), offset=u + 'n')
    t, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _safe_time(fb, b, cx, t, u + 'n')
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_FREE), fb.dyn(fac))
    fb.op('JNull', reg=v, offset=u + 'z')
    fb.op('SafeCast', dst=q, src=v)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLte', a=q, b=b.const('f64', SD_FRESH), offset=yes)
    fb.label(u + 'z')
    z = b.call('ent.Entity.get_zone', tgt)
    fb.op('JNull', reg=z, offset=u + 'n')
    zv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, bks.DROP_ZONES, fac), fb.dyn(z))
    fb.op('JNull', reg=zv, offset=u + 'n')
    fb.op('SafeCast', dst=q, src=zv)
    fb.op('JSGt', a=q, b=t, offset=yes)
    fb.label(u + 'n')


def _village_leg(fb, b, cx, helpers, fac, x, tgt, sup, short, walker=None, *, from_land=False, army=None):
    """Jump to `short` when the walk of `x` (an Entity register: an army, or our staging structure for the pick) to the village `tgt`
    leaves it under its arrival floor (`BC_VIL_ARR`, or `SUP_RESERVE` with `_foot_drop_credit`) of supply `sup` (an f64 register);
    falls through otherwise. The one test of "this army can walk to that village", read by the claim loop's gate, the capture's power
    test (`_ff_power`), the pack's count and the pick's reach: they cannot disagree. Off our land the leg is the whole route to the
    village, from our land the village's own distance to our no-drain ground when that is shorter, scaled by the route's detour (`_detour`).
    `from_land`: candidate pick scan starting from `nearest_nodrain_struct(fac, tgt, x)` (where `ff_gather_point` gathers the pack).
    `walker` (bool register, claim loop only): the go is out and `x` is already off our land (more than BC_STAGE_AT from it) on the way to
    the village: it is not refused while the route on is no longer than the way back to our land."""
    u = _uid('vleg')
    leg, lnd, flr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    if from_land:
        stx = fb.reg(cx.t('ent.Entity'))
        nearest_nodrain_struct(fb, b, cx, fac, tgt, x, stx)
        src = stx
    else:
        src = x
    fb.op('Call3', dst=leg, fun=helpers['rlen'], arg0=src, arg1=tgt, arg2=b.const('f64', 0))
    fb.op('Call2', dst=lnd, fun=helpers['ndland'], arg0=fac, arg1=src)
    fw, bk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # the route on / the way back to our land (read by `walker` below)
    fb.op('Mov', dst=fw, src=leg)
    fb.op('Mov', dst=bk, src=lnd)
    fb.op('JSGt', a=lnd, b=b.const('f64', BC_STAGE_AT), offset=u + 'l')  # already off our land: the whole route is walked off it
    fb.op('Call2', dst=lnd, fun=helpers['ndland'], arg0=fac, arg1=tgt)
    # the village's distance to our land is a straight line; the army walks the route over it too (`_detour`, as `_arrive_gate`)
    fb.op('Mul', dst=lnd, a=lnd, b=_detour(fb, b, cx, src, tgt, leg))
    fb.op('JSLte', a=leg, b=lnd, offset=u + 'l')
    fb.op('Mov', dst=leg, src=lnd)
    fb.label(u + 'l')
    fb.op('Mul', dst=leg, a=leg, b=_ratio(fb, b, SUP_U))
    fb.op('Sub', dst=leg, a=sup, b=leg)
    fb.op('Mov', dst=flr, src=_ratio(fb, b, BC_VIL_ARR))
    _foot_drop_credit(fb, b, cx, fac, tgt, u + 'dc', army=army)
    fb.op('JAlways', offset=u + 'nd')
    fb.label(u + 'dc')
    fb.op('Mov', dst=flr, src=_ratio(fb, b, SUP_RESERVE))
    fb.label(u + 'nd')
    if walker is None:
        fb.op('JSLt', a=leg, b=flr, offset=short)
        return
    fb.op('JSGte', a=leg, b=flr, offset=u + 'k')
    fb.op('JFalse', cond=walker, offset=short)
    fb.op('JSLte', a=bk, b=b.const('f64', BC_STAGE_AT), offset=short)  # on our land: no walk off it to keep
    fb.op('JSGt', a=fw, b=bk, offset=short)  # the way back is shorter: refused
    fb.label(u + 'k')
