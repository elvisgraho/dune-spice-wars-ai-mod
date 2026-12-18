"""Home Defense leaves our sieges on the attack (the one predicate of the main base's and a village's Defense pick, heal/picks.py)."""
from rules.common import *  # noqa: F401,F403
from rules.common import _order_of, _ratio, _throttle, _log_ev
from rules.defend import _renegades_at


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
    # 3. the Defense gate's forecast of the home armies alone
    fb.label('sp_fc')
    fa = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fa, value=False)
    fc = fb.reg(cx.t('f64'))
    fb.op('CallN', dst=fc, fun=helpers['forecast'], args=[fac, me, b.const('f64', DEF_FC_T), fa, rest])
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
