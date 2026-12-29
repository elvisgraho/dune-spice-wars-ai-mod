"""Harkonnen Toxic Vapors (MToxicVapors): cast on a zone where enemy armies are pinned for most of its 90 s.

Zone trait TToxicVapors puts TToxicVapors_Armies on every non-mechanical army inside, whoever owns it: no regeneration
and -0.3 life per day (1% / s, OPZ_VAPOR_RATE), 3 days = 90 s. Two cases, one decision (`zone_try`):
  a) a village of ours is being besieged / captured by an at-war faction: the armies standing in its zone,
  b) a Military order of ours between Regroup and Engage whose target zone holds enemy armies while its nearest army is
     still VAP_ARR_MIN_T..VAP_ARR_MAX_T of walking away (the vapors are over when it arrives: our armies take none).
Value: expected life removed in power, the sum over the visible non-mechanical at-war armies in the zone of
power x min(life, VAP_LIFE), VAP_MOVE_K of that for an army that is moving (it walks out). Our, allied and neutral armies
in the zone count the same into the cost side. Cast when the value is at least VAP_MIN_L and VAP_FRIEND_K x the cost
side. The op is bought last of Harkonnen's loadout (rules/opsbrain/loadouts.py): the slots of its other ops come first.
Row `opcast` op MToxicVapors: why defend / siege, L value, Lo cost side, n enemy armies counted, s village / target.
"""
from rules.common import (
    ATTR_OPBLOCK, CONTEST_SPD, MILITARY, OPS_CFB_LIFE, OPS_LATE, REGROUP, _army_loop, _ratio,
)

RULE_LOG_GROUP = 'opsbrain'
VAP_MIN_L = 60000    # Toxic Vapors: expected life removed from visible enemy armies, in power (~1 army worth), at least this
VAP_LIFE = 0.9       # ... an army that stays the full 90 s loses this life share (OPZ_VAPOR_RATE 0.01 / s x OPS_DUR 90)
VAP_MOVE_K = 0.3     # ... a moving army stays this share of it (it walks out; a besieging / defending one stands)
VAP_FRIEND_K = 3     # ... and at least this x the same sum over our / allied / neutral armies in the zone (it hurts them too)
VAP_ARR_MIN_T = 90   # s: a Military order's target zone: its nearest army still this far away (the vapors are over on arrival) ...
VAP_ARR_MAX_T = 150  # ... and no farther than this (the cast stays near the fight)
VAP_PH_MAX = 4       # ... order phase Regroup (REGROUP) .. Engage (this)


def _vapors(fb, b, cx, o_, lst, fac, t, state, pw, orders, casted):
    """Emit the Toxic Vapors pass of the ops tick (after the sieges block): sets `casted` on a cast."""
    g = fb.try_()
    mvp = o_.held(lst, 'MToxicVapors', 'tv_end')
    sarr = b.field(state, 'armies')
    fb.op('JNull', reg=sarr, offset='tv_end')
    z = fb.reg(cx.t('ent.Zone'))
    s = fb.reg(cx.t('ent.Structure'))
    se = fb.reg(cx.t('ent.Entity'))
    k = fb.reg(cx.t('i32'))

    def zone_try(p, why, extra):
        """Zone z: the gates, the value, the cast (falls through to `p`x when any fails; `tv_done` after a cast)."""
        o_.attr(z, ATTR_OPBLOCK, p + 'x')
        o_.ztrait(z, 'TToxicVapors', p + 'x')  # never stacked (whoever cast it)
        fb.label(p + 'ev')
        lv, lo, nv = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
        fb.op('Mov', dst=lv, src=b.const('f64', 0))
        fb.op('Mov', dst=lo, src=b.const('f64', 0))
        fb.op('Mov', dst=nv, src=b.const('i32', 0))
        j = fb.reg(cx.t('i32'))
        x = _army_loop(fb, b, sarr, b.field(sarr, 'length'), j, p + 'a', p + 'd')
        fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', x), offset=p + 'a')  # spared by the vapors
        xe = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=xe, src=x)
        fb.op('JNotEq', a=b.call('ent.Entity.get_zone', xe), b=z, offset=p + 'a')
        xo = b.call('ent.Entity.get_owner', xe)
        fb.op('JNull', reg=xo, offset=p + 'a')
        # val = power x the life share it loses in the 90 s (a moving army stays VAP_MOVE_K of it), at most its life
        val, share, life = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Call1', dst=val, fun=pw, arg0=x)
        fb.op('Mov', dst=share, src=_ratio(fb, b, VAP_LIFE))
        fb.op('JFalse', cond=b.call('ent.Unit.isMoving', x), offset=p + 'm')
        fb.op('Mul', dst=share, a=share, b=_ratio(fb, b, VAP_MOVE_K))
        fb.label(p + 'm')
        fb.op('Mov', dst=life, src=b.call('ent.Entity.get_lifeRatio', xe))
        fb.op('JSLte', a=share, b=life, offset=p + 'l')
        fb.op('Mov', dst=share, src=life)
        fb.label(p + 'l')
        fb.op('Mul', dst=val, a=val, b=share)
        fb.op('JEq', a=xo, b=fac, offset=p + 'f')
        fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, xo), offset=p + 'f')
        fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', x, fac), offset=p + 'a')  # fog
        fb.op('Add', dst=lv, a=lv, b=val)
        fb.op('Incr', dst=nv)
        fb.op('JAlways', offset=p + 'a')
        fb.label(p + 'f')  # ours, an ally's, a neutral's: hurt as well
        fb.op('Add', dst=lo, a=lo, b=val)
        fb.op('JAlways', offset=p + 'a')
        fb.label(p + 'd')
        fb.op('JSLt', a=lv, b=b.const('f64', VAP_MIN_L), offset=p + 'x')
        cost = fb.reg(cx.t('f64'))
        fb.op('Mul', dst=cost, a=lo, b=b.const('f64', VAP_FRIEND_K))
        fb.op('JSLt', a=lv, b=cost, offset=p + 'x')
        o_.cast('MToxicVapors', mvp, why, p + 'x', zone=z, extra=extra + [('L', lv), ('Lo', lo), ('n', fb.dyn(nv))])
        fb.op('Bool', dst=casted, value=True)
        fb.op('JAlways', offset='tv_done')
        fb.label(p + 'x')

    # a) our village under siege / occupation by an at-war faction (the Cease Fire trigger's test, progress below OPS_LATE)
    sts = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sts, offset='tv_o')
    fb.op('Mov', dst=k, src=b.field(sts, 'length'))
    b.loop_head('tv_s')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='tv_o')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    fb.op('Mov', dst=s, src=b.cast(b.call('hl.types.ArrayObj.getDyn', sts, k), 'ent.Structure'))
    fb.op('JNull', reg=s, offset='tv_s')
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset='tv_s')
    bf = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=bf, src=b.field(sg, 'besiegingFaction'))
    fb.op('JNotNull', reg=bf, offset='tv_bf')
    fb.op('Mov', dst=bf, src=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg))
    fb.op('JNull', reg=bf, offset='tv_s')
    fb.label('tv_bf')
    fb.op('JEq', a=bf, b=fac, offset='tv_s')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, bf), offset='tv_s')
    fb.op('JSGte', a=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', sg), b=_ratio(fb, b, OPS_LATE),
          offset='tv_s')
    fb.op('Mov', dst=se, src=s)
    fb.op('Mov', dst=z, src=b.call('ent.Entity.get_zone', se))
    fb.op('JNull', reg=z, offset='tv_s')
    zone_try('tva', 'defend', [('s', se)])
    fb.op('JAlways', offset='tv_s')

    # b) a Military order's target zone while its armies are still on the way (arrival after the vapors are over)
    fb.label('tv_o')
    # a2) our main base razed (its life ratio under OPS_CFB_LIFE, the Cease Fire bar): the armies shooting it stand in its zone
    mbv = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mbv, offset='tv_ob')
    fb.op('Mov', dst=se, src=mbv)
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', se), b=_ratio(fb, b, OPS_CFB_LIFE), offset='tv_ob')
    fb.op('Mov', dst=z, src=b.call('ent.Entity.get_zone', se))
    fb.op('JNull', reg=z, offset='tv_ob')
    zone_try('tvm', 'base', [('s', se)])
    fb.label('tv_ob')
    fb.op('Mov', dst=k, src=b.field(orders, 'length'))
    o = fb.reg(cx.t('logic.ai.AIOrder'))
    idx, ph, ju = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    nd, dd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    b.loop_head('tv_l')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='tv_done')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    fb.op('Mov', dst=o, src=b.cast(b.call('hl.types.ArrayObj.getDyn', orders, k), 'logic.ai.AIOrder'))
    fb.op('JNull', reg=o, offset='tv_l')
    fb.op('EnumIndex', dst=idx, value=b.field(o, 'type'))
    fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset='tv_l')
    fb.op('Mov', dst=ph, src=b.field(o, 'phase'))
    fb.op('JSLt', a=ph, b=b.const('i32', REGROUP), offset='tv_l')
    fb.op('JSGt', a=ph, b=b.const('i32', VAP_PH_MAX), offset='tv_l')
    fb.op('Mov', dst=s, src=b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', 'tv_l'))
    fb.op('Mov', dst=se, src=s)
    fb.op('Mov', dst=z, src=b.call('ent.Entity.get_zone', se))
    fb.op('JNull', reg=z, offset='tv_l')
    un = b.field(o, 'units')
    fb.op('JNull', reg=un, offset='tv_l')
    fb.op('Mov', dst=nd, src=b.const('f64', 100000))
    ux = _army_loop(fb, b, un, b.field(un, 'length'), ju, 'tv_u', 'tv_ud')
    uxe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=uxe, src=ux)
    fb.op('Mov', dst=dd, src=b.call('ent.Entity.getDistTo', uxe, se))
    fb.op('JSGte', a=dd, b=nd, offset='tv_u')
    fb.op('Mov', dst=nd, src=dd)
    fb.op('JAlways', offset='tv_u')
    fb.label('tv_ud')
    fb.op('JSLt', a=nd, b=b.const('f64', VAP_ARR_MIN_T * CONTEST_SPD), offset='tv_l')
    fb.op('JSGt', a=nd, b=b.const('f64', VAP_ARR_MAX_T * CONTEST_SPD), offset='tv_l')
    zone_try('tvb', 'siege', [('s', se), ('d', nd)])
    fb.op('JAlways', offset='tv_l')
    fb.label('tv_done')
    fb.label('tv_end')
    fb.end_try(g)
