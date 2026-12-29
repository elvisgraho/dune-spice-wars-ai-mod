"""Home Defense leaves our sieges on the attack (the one predicate of the main base's and a village's Defense pick, heal/picks.py)."""
from rules.common import *  # noqa: F401,F403
from rules.common import _order_of, _ratio, _throttle, _log_ev
from rules.defend import _renegades_at
from rules.bkstate import base_under_pressure, home_deadline
from rules.leave import occ_keeper


def home_spare(fb, b, cx, helpers, cand, fac, site, done):
    """`cand` = the Defense's candidate armies (a register, ArrayObj), `site` = the structure it defends (a main base or a village of
    `fac`). The armies of our Military sieges still before Action are removed from `cand` (they stay on the attack) when
      1. no faction besieges or occupies `site` and no renegade takeover is under way (like `bkstate.base_raiders_only`): rebels and
         raiders are the home armies' business, a faction's siege keeps first call;
      2. the home armies that remain (`cand` without those sieges' armies) are at least ENTER x the raiders' power at `site`
         (`aimod_threat` within LOCAL: rebels count there, vanilla's forecast skips them) in `aimod_own` (our armies within LOCAL,
         less the removed ones, each priced as the own total minus the total without it), and
      3. they hold it by the Defense gate's own forecast (DEF_GATE over DEF_FC_T, as `dgate`), which also reads an at-war army
         coming.
    Jumps to `done` (the caller's label) otherwise, with `cand` untouched: no home army left, a weaker home force, a faction.
    Match 140258: Harkonnen's Annexes of Tuoin were cut army by army by prio-10 main-base Defenses (every idle army, about every 0.5 s,
    against rebels at villages next to Carthag) and prio-5 village Defenses; a human handles rebels with part of the army and
    annexes with the rest. Log `dspare` (f, n armies left on the attack, fc% the home force's forecast, site)."""
    me = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=me, src=site)
    sg = b.field(site, 'siege')
    fb.op('JNull', reg=sg, offset='sp_t')
    fb.op('JNotNull', reg=b.field(sg, 'besiegingFaction'), offset=done)
    fb.op('JNotNull', reg=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), offset=done)
    fb.label('sp_t')
    _renegades_at(fb, b, cx, me, done)
    rest = b.call('hl.types.ArrayObj.copy', cand)
    fb.op('JNull', reg=rest, offset=done)
    gone = b.call('hl.types.ArrayObj.copy', cand)  # the removed ones (the sieges' armies)
    fb.op('JNull', reg=gone, offset=done)
    b.call('hl.types.ArrayObj.splice', gone, b.const('i32', 0), b.field(gone, 'length'))
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.field(rest, 'length'))
    ao, ix = fb.reg(cx.t('logic.ai.AIOrder')), fb.reg(cx.t('i32'))
    b.loop_head('sp_l')  # backwards: removal shifts the tail
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset='sp_d')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    sa = b.as_a(b.call('hl.types.ArrayObj.getDyn', rest, k), 'ent.Army', 'sp_l')
    _order_of(fb, b, cx, fac, sa, ao, 'sp_l')
    fb.op('EnumIndex', dst=ix, value=b.field(ao, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset='sp_l')
    fb.op('JSGte', a=b.field(ao, 'phase'), b=b.const('i32', ACTION), offset='sp_l')
    fb.op('JNull', reg=b.cast(fb.get(ao, 'siegeAction'), 'String'), offset='sp_l')
    b.call('hl.types.ArrayObj.push', gone, fb.dyn(sa))
    b.call('hl.types.ArrayObj.splice', rest, k, b.const('i32', 1))
    fb.op('JAlways', offset='sp_l')
    fb.label('sp_d')
    nl = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nl, src=b.field(rest, 'length'))
    fb.op('JSLte', a=nl, b=b.const('i32', 0), offset=done)  # no home army: the Defense takes the marchers as before
    fb.op('JSLte', a=b.field(gone, 'length'), b=b.const('i32', 0), offset=done)  # none on an attack
    # 2. the raiders' power against what stays home
    th = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=th, fun=helpers['threat'], arg0=fac, arg1=me, arg2=b.const('f64', LOCAL))
    fb.op('JSLte', a=th, b=b.const('f64', 0), offset='sp_fc')
    nul = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=nul)
    tot, hp, ex = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('CallN', dst=tot, fun=helpers['own'], args=[fac, me, b.const('f64', LOCAL), nul])
    fb.op('Mov', dst=hp, src=tot)
    gi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=gi, src=b.field(gone, 'length'))
    b.loop_head('sp_g')
    fb.op('JSLte', a=gi, b=b.const('i32', 0), offset='sp_gd')
    fb.op('Sub', dst=gi, a=gi, b=b.const('i32', 1))
    ga = b.as_a(b.call('hl.types.ArrayObj.getDyn', gone, gi), 'ent.Army', 'sp_g')
    fb.op('CallN', dst=ex, fun=helpers['own'], args=[fac, me, b.const('f64', LOCAL), ga])
    fb.op('Sub', dst=ex, a=tot, b=ex)  # its own power (0 when it stands beyond LOCAL)
    fb.op('Sub', dst=hp, a=hp, b=ex)
    fb.op('JAlways', offset='sp_g')
    fb.label('sp_gd')
    fb.op('Mul', dst=th, a=th, b=_ratio(fb, b, ENTER))
    fb.op('JSLt', a=hp, b=th, offset=done)
    # 3. Explicit arrays count every selected army. Only credit those arriving in the Defense window.
    fb.label('sp_fc')
    fa = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fa, value=False)
    fc = fb.reg(cx.t('f64'))
    fb.op('CallN', dst=fc, fun=helpers['forecast'], args=[fac, me, b.const('f64', DEF_FC_T), fa, rest])
    ours = _map_val(fb, b, cx, _global_map(fb, b, cx, 'fco_t'), fac, done)
    theirs = _map_val(fb, b, cx, _global_map(fb, b, cx, 'fct'), fac, done)
    fb.op('JSLte', a=ours, b=b.const('f64', 0), offset=done)
    fb.op('JSLte', a=theirs, b=b.const('f64', 0), offset='sp_check')
    fb.op('SDiv', dst=fc, a=ours, b=theirs)
    fb.label('sp_check')
    fb.op('JSLt', a=fc, b=_ratio(fb, b, DEF_GATE), offset=done)
    j = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=j, src=b.field(cand, 'length'))
    b.loop_head('sp_r')
    fb.op('JSLte', a=j, b=b.const('i32', 0), offset='sp_log')
    fb.op('Sub', dst=j, a=j, b=b.const('i32', 1))
    ra = b.call('hl.types.ArrayObj.getDyn', cand, j)
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', gone, ra), offset='sp_r')
    b.call('hl.types.ArrayObj.splice', cand, j, b.const('i32', 1))
    fb.op('JAlways', offset='sp_r')
    fb.label('sp_log')
    _throttle(fb, b, cx, 'dspare', me, 10, done)
    _log_ev(fb, b, cx, helpers, 'dspare', [('f', fb.get(fac, 'kind')), ('n', fb.dyn(b.field(gone, 'length'))), ('fc%', fc),
                                           ('s', me)])


def _protect_keepers(fb, b, cx, helpers, fac, me, res, desperate, done):
    """Only take one occupation guard if no other eligible defender remains after filtering."""
    zero, one = b.const('i32', 0), b.const('i32', 1)
    k = fb.reg(cx.t('i32'))
    best, ae = fb.reg(cx.t('ent.Army')), fb.reg(cx.t('ent.Entity'))
    eta, soonest = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Null', dst=best)
    fb.op('Mov', dst=soonest, src=b.const('f64', 1 << 30))
    fb.op('JFalse', cond=desperate, offset='mb_scan')
    deadline = home_deadline(fb, b, cx, me, b.field(_state(fb, b, cx), 'time'), 'mb_scan')
    fb.op('Mov', dst=soonest, src=deadline)
    fb.label('mb_scan')
    fb.op('Mov', dst=k, src=b.field(res, 'length'))
    b.loop_head('mb_guards')
    fb.op('JSLte', a=k, b=zero, offset='mb_last')
    fb.op('Sub', dst=k, a=k, b=one)
    a = b.as_a(b.call('hl.types.ArrayObj.getDyn', res, k), 'ent.Army', 'mb_guards')
    occ_keeper(fb, b, cx, a, 'mb_guards')
    b.call('hl.types.ArrayObj.splice', res, k, one)
    fb.op('JFalse', cond=desperate, offset='mb_guards')
    fb.op('Mov', dst=ae, src=a)
    fb.op('Call3', dst=eta, fun=helpers['eta'], arg0=fac, arg1=ae, arg2=me)
    fb.op('JSGte', a=eta, b=soonest, offset='mb_guards')
    fb.op('Mov', dst=best, src=a)
    fb.op('Mov', dst=soonest, src=eta)
    fb.op('JAlways', offset='mb_guards')
    fb.label('mb_last')
    fb.op('JSGt', a=b.field(res, 'length'), b=zero, offset='mb_spare')
    fb.op('JNull', reg=best, offset=done)
    b.call('hl.types.ArrayObj.push', res, fb.dyn(best))
    fb.op('JAlways', offset=done)
    fb.label('mb_spare')


def main_base_pick(fb, b, cx, helpers, fac, site, res, done):
    """Keep the pick only for a live siege, current damage or a losing forecast at this base.

    checkStructures queries each base independently. A quiet alarm would strip lower orders of
    their armies before the engine ends the empty Defense on the next termination check.
    """
    zero = b.const('i32', 0)
    fb.op('JSLte', a=b.field(res, 'length'), b=zero, offset=done)
    fb.op('JNull', reg=site, offset='mb_quiet')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', site), offset='mb_quiet')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', site), b=fac, offset='mb_quiet')
    me, desperate = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('bool'))
    fb.op('Mov', dst=me, src=site)
    fb.op('Bool', dst=desperate, value=False)
    base_under_pressure(fb, b, cx, helpers, fac, me, 'mb_real', 'mb_flags')
    fb.label('mb_real')
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', me), b=_ratio(fb, b, 0.85), offset='mb_pick')
    fb.op('Bool', dst=desperate, value=True)
    fb.op('JAlways', offset='mb_pick')
    fb.label('mb_flags')
    sg = b.field(site, 'siege')
    fb.op('JNull', reg=sg, offset='mb_quiet')
    fb.op('JTrue', cond=b.field(sg, 'isUnderSiege'), offset='mb_pick')
    fb.op('JNotNull', reg=b.field(sg, 'occupier'), offset='mb_pick')
    bs = b.cast(fb.get(sg, 'besiegers', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=bs, offset='mb_quiet')
    fb.op('JSGt', a=b.field(bs, 'length'), b=zero, offset='mb_pick')
    fb.label('mb_quiet')
    n = b.field(res, 'length')
    b.call('hl.types.ArrayObj.splice', res, zero, n)
    _throttle(fb, b, cx, 'dquiet', fac, 10, done)
    _log_ev(fb, b, cx, helpers, 'dquiet', [('f', fb.get(fac, 'kind')), ('n', fb.dyn(n))])
    fb.op('JAlways', offset=done)
    fb.label('mb_pick')
    _protect_keepers(fb, b, cx, helpers, fac, me, res, desperate, done)
    home_spare(fb, b, cx, helpers, res, fac, site, done)
