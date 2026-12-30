"""Hegemony weight of a village: what taking it from the Hegemony leader costs the leader's race.

aimod_vheg(v) -> f64 = HEG_SPEC_W if v lies in a special region (its region's props.aiWeight >= 20, as victory.py and
annex/valuation.py read it: the +1000 `SpecialRegions` level) + HEG_CRAFT_W per working Crafts Workshop in it (building kind
`CraftsWorkshop`, `Structure.buildings`, `BaseBuilding.get_isWorking`: the passive 8 / day source `THegemony_BaseGain_Flat`, which
accumulates for the building's owner while it works; an Annex or Liberate of the village ends it for the old owner). A
Pillage does NOT end it (REVERSING "How Hegemony is gained"), so only the capture actions are worth more here.
Readers (the existing rankings, no picker of its own): strat's leader-village press pick (distance / (1 + HEG_PREF x weight)),
the village-reach steer's stepping stones (annex/scoring.py), and the `bkpress` / `strat` / `raid` rows' `hw`.
Fails safe: 0 in a trap (a village nothing is known of is a plain village)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.stratframe import emit_threat_tier

CRAFTS = 'CraftsWorkshop'   # the passive-Hegemony building (rules/research.py PASSIVE_BUILDING)
HEG_EMERG_H = 26000.0       # public Hegemony floor for Tier 1 (Urgent) Hegemony Emergency
HEG_EMERG_ETA = 18.0        # real Hegemony finish ETA (days) for Tier 1 (Urgent)
HEG_DESP_H = 28000.0        # public Hegemony floor for Tier 2 (Desperate) Hegemony Emergency
HEG_DESP_ETA = 10.0         # real Hegemony finish ETA (days) for Tier 2 (Desperate)
VIC_EMERG_D = 15.0          # days: any-route REAL_ETA floor for Tier 1 Victory Emergency
CH_EMERG_D = 25.0           # days: CHOAM CH_FINISH floor for Tier 1 Victory Emergency
CH_DESP_D = 12.0            # days: CHOAM CH_FINISH floor for Tier 2 Victory Emergency
CH_EMERG_SH = 0.38          # CHOAM share ratio floor for Tier 1 Victory Emergency (38% of 50% win)
CH_DESP_SH = 0.44           # CHOAM share ratio floor for Tier 2 Victory Emergency (44% of 50% win)


def emit_heg_emerg(fb, b, cx, st, fac, tgt, out_tier):
    """Set `out_tier` (`i32` reg) to the public-state Hegemony Emergency tier of enemy `tgt` relative to `fac`:
    0 = none, 1 = urgent (Hegemony >= 26,000 or Hegemony REAL_ETA <= 18.0d), 2 = desperate (>= 28,000 or <= 10.0d).
    Requires `tgt` live (`get_mainBase` non-null), at war with `fac`, and Hegemony victory enabled (`ROUTES_RAW`/`ROUTES_ON` bit 1)."""
    u = _uid('he_')
    done, chk_h, chk_eta, t1, t2 = u + 'd', u + 'h', u + 'e', u + '1', u + '2'
    i0, i1, i2 = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2)
    fb.op('Mov', dst=out_tier, src=i0)
    if st is None:
        st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset=done)
    fb.op('JNull', reg=fac, offset=done)
    fb.op('JNull', reg=tgt, offset=done)
    fb.op('JEq', a=fac, b=tgt, offset=done)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', tgt), offset=done)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, tgt), offset=done)
    rm = fb.reg(cx.t('i32'))
    rrv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), fb.dyn(st))
    fb.op('JNull', reg=rrv, offset=u + 'ron')
    fb.op('SafeCast', dst=rm, src=rrv)
    fb.op('And', dst=rm, a=rm, b=i1)
    fb.op('JEq', a=rm, b=i0, offset=done)
    fb.op('JAlways', offset=chk_h)
    fb.label(u + 'ron')
    rov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_ON), fb.dyn(st))
    fb.op('JNull', reg=rov, offset=chk_h)
    fb.op('SafeCast', dst=rm, src=rov)
    fb.op('And', dst=rm, a=rm, b=i1)
    fb.op('JEq', a=rm, b=i0, offset=done)
    fb.label(chk_h)
    val = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=val, src=b.call('ent.Faction.getResource', tgt, b.const('i32', 7)))
    fb.op('JSGte', a=val, b=b.const('f64', HEG_DESP_H), offset=t2)
    fb.op('JSLt', a=val, b=b.const('f64', HEG_EMERG_H), offset=chk_eta)
    fb.op('Mov', dst=out_tier, src=i1)
    fb.label(chk_eta)
    rtv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_NAME), fb.dyn(tgt))
    fb.op('JNull', reg=rtv, offset=u + 'et')
    rts = b.cast(rtv, 'String')
    fb.op('JNull', reg=rts, offset=u + 'et')
    fb.op('JNotEq', a=b.call('String.__compare', rts, fb.dyn(fb.string('heg'))), b=i0, offset=done)
    fb.label(u + 'et')
    etv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(tgt))
    fb.op('JNull', reg=etv, offset=done)
    fb.op('SafeCast', dst=val, src=etv)
    fb.op('JSLt', a=val, b=b.const('f64', 0), offset=done)
    fb.op('JSLte', a=val, b=b.const('f64', HEG_DESP_ETA), offset=t2)
    fb.op('JSLte', a=val, b=b.const('f64', HEG_EMERG_ETA), offset=t1)
    fb.op('JAlways', offset=done)
    fb.label(t1)
    fb.op('Mov', dst=out_tier, src=i1)
    fb.op('JAlways', offset=done)
    fb.label(t2)
    fb.op('Mov', dst=out_tier, src=i2)
    fb.label(done)


def _build_heg_emerg(cx):
    """aimod_heg_emerg(st, fac, tgt) -> i32: cached HL wrapper around `emit_heg_emerg`."""
    fb = FB(cx, [cx.t('logic.state.State'), cx.t('ent.Faction'), cx.t('ent.Faction')], cx.t('i32'))
    b = B(fb)
    res = fb.reg(cx.t('i32'))
    emit_heg_emerg(fb, b, cx, 0, 1, 2, res)
    fb.op('Ret', ret=res)
    return fb.build()


def heg_emerg_tier(fb, cx, helpers, st, fac, tgt, out_tier, *, new_ids=None):
    """Call cached `_build_heg_emerg` when `helpers` is available, else inline `emit_heg_emerg`."""
    if helpers is not None:
        key = '_heg_emerg'
        if key not in helpers:
            helpers[key] = _build_heg_emerg(cx)
        if new_ids is not None:
            new_ids.add(helpers[key])
        fb.op('Call3', dst=out_tier, fun=helpers[key], arg0=st, arg1=fac, arg2=tgt)
        return
    emit_heg_emerg(fb, B(fb), cx, st, fac, tgt, out_tier)


def emit_vic_emerg(fb, b, cx, st, fac, tgt, out_tier, *, emerg_d=VIC_EMERG_D, desp_d=HEG_DESP_ETA,
                   ch_emerg_d=CH_EMERG_D, ch_desp_d=CH_DESP_D):
    """Set `out_tier` (`i32` reg) to the public-state Victory/Hegemony Emergency tier of enemy `tgt` relative to `fac`:
    0 = none, 1 = urgent (Hegemony Tier 1, any enabled route REAL_ETA <= `emerg_d`, or CHOAM CH_FINISH <= `ch_emerg_d` /
    shares >= `CH_EMERG_SH`), 2 = desperate (Hegemony Tier 2, REAL_ETA <= `desp_d`, or CHOAM CH_FINISH <= `ch_desp_d` /
    shares >= `CH_DESP_SH`)."""
    u = _uid('ve_')
    done, chc, ron, chf, chs, t1, t2 = u + 'd', u + 'c', u + 'r', u + 'f', u + 's', u + '1', u + '2'
    i0, i1, i2 = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2)
    if st is None:
        st = _state(fb, b, cx)
    emit_heg_emerg(fb, b, cx, st, fac, tgt, out_tier)
    fb.op('JSGte', a=out_tier, b=i2, offset=done)
    fb.op('JNull', reg=st, offset=done)
    fb.op('JNull', reg=fac, offset=done)
    fb.op('JNull', reg=tgt, offset=done)
    fb.op('JEq', a=fac, b=tgt, offset=done)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', tgt), offset=done)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, tgt), offset=done)
    od = fb.dyn(tgt)
    eta = fb.reg(cx.t('f64'))
    f_ed, f_dd, f_z0 = b.const('f64', float(emerg_d)), b.const('f64', float(desp_d)), b.const('f64', 0)
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), od)
    fb.op('JNull', reg=rv, offset=chc)
    fb.op('SafeCast', dst=eta, src=rv)
    fb.op('JSLt', a=eta, b=f_z0, offset=chc)
    fb.op('JSLte', a=eta, b=f_dd, offset=t2)
    fb.op('JSGt', a=eta, b=f_ed, offset=chc)
    fb.op('Mov', dst=out_tier, src=i1)
    fb.label(chc)
    rm = fb.reg(cx.t('i32'))
    rr = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), fb.dyn(st))
    fb.op('JNull', reg=rr, offset=ron)
    fb.op('SafeCast', dst=rm, src=rr)
    fb.op('And', dst=rm, a=rm, b=i2)
    fb.op('JEq', a=rm, b=i0, offset=done)
    fb.op('JAlways', offset=chf)
    fb.label(ron)
    ro = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_ON), fb.dyn(st))
    fb.op('JNull', reg=ro, offset=chf)
    fb.op('SafeCast', dst=rm, src=ro)
    fb.op('And', dst=rm, a=rm, b=i2)
    fb.op('JEq', a=rm, b=i0, offset=done)
    fb.label(chf)
    cv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CH_FINISH), od)
    fb.op('JNull', reg=cv, offset=chs)
    fb.op('SafeCast', dst=eta, src=cv)
    fb.op('JSLt', a=eta, b=f_z0, offset=chs)
    fb.op('JSLte', a=eta, b=b.const('f64', float(ch_desp_d)), offset=t2)
    fb.op('JSGt', a=eta, b=b.const('f64', float(ch_emerg_d)), offset=chs)
    fb.op('Mov', dst=out_tier, src=i1)
    fb.label(chs)
    mkt = b.field(st, 'choamMarket')
    fb.op('JNull', reg=mkt, offset=done)
    fb.op('JFalse', cond=b.call('logic.state.ChoamMarket.isMarketOpen', mkt), offset=done)
    fb.op('JNull', reg=b.call('logic.state.ChoamMarket.getHolder', mkt, tgt), offset=done)
    fb.op('Mov', dst=eta, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', mkt, tgt))
    fb.op('JSGte', a=eta, b=_ratio(fb, b, CH_DESP_SH), offset=t2)
    fb.op('JSGte', a=eta, b=_ratio(fb, b, CH_EMERG_SH), offset=t1)
    fb.op('JAlways', offset=done)
    fb.label(t1)
    fb.op('Mov', dst=out_tier, src=i1)
    fb.op('JAlways', offset=done)
    fb.label(t2)
    fb.op('Mov', dst=out_tier, src=i2)
    fb.label(done)


def _build_vic_emerg(cx):
    """aimod_vic_emerg(st, fac, tgt) -> i32: war-gated wrapper delegating to canonical `stratframe.hl_threat_tier`."""
    fb = FB(cx, [cx.t('logic.state.State'), cx.t('ent.Faction'), cx.t('ent.Faction')], cx.t('i32'))
    b = B(fb)
    res = b.var_i32(0)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    fb.op('JNull', reg=1, offset='done')
    fb.op('JNull', reg=2, offset='done')
    fb.op('JEq', a=1, b=2, offset='done')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', 0, 1, 2), offset='done')
    emit_threat_tier(fb, b, cx, 1, 2, res)
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def vic_emerg_tier(fb, cx, helpers, st, fac, tgt, out_tier, *, new_ids=None):
    """Call cached `_build_vic_emerg` (`stratframe.hl_threat_tier` gated on `areAtWar`)."""
    if st is None:
        st = _state(fb, B(fb), cx)
    fid = cx.emit_once('hl_vic_emerg', _build_vic_emerg, new_ids=new_ids)
    fb.op('Call3', dst=out_tier, fun=fid, arg0=st, arg1=fac, arg2=tgt)


def build_vheg(cx):
    """aimod_vheg(v: Structure) -> f64 (see module doc)."""
    fb = FB(cx, [cx.t('ent.Structure')], cx.t('f64'))
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=b.const('f64', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    # a special region: the +1000 level
    z = b.call('ent.Entity.get_zone', 0)
    fb.op('JNull', reg=z, offset='bld')
    awd = fb.get(z, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=awd, offset='bld')
    awf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=awf, src=awd)
    fb.op('JSLt', a=awf, b=b.const('f64', 20), offset='bld')
    fb.op('Add', dst=res, a=res, b=_ratio(fb, b, HEG_SPEC_W))
    fb.label('bld')
    bp = b.field(0, 'buildings')
    fb.op('JNull', reg=bp, offset='end')
    arr = b.cast(b.field(bp, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset='end')
    an = b.field(arr, 'length')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('kl')
    fb.op('JSGte', a=k, b=an, offset='end')
    bd = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, k), 'ent.BaseBuilding')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=bd, offset='kl')
    kd = b.field(bd, 'kind')
    fb.op('JNull', reg=kd, offset='kl')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(CRAFTS))), b=b.const('i32', 0), offset='kl')
    fb.op('JFalse', cond=b.call('ent.BaseBuilding.get_isWorking', bd), offset='kl')
    fb.op('Add', dst=res, a=res, b=_ratio(fb, b, HEG_CRAFT_W))
    fb.op('JAlways', offset='kl')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_stake(cx, vheg):
    """aimod_stake(v: Structure) -> f64 in [DEF_STAKE_FLOOR, 1]: the factor every defense bar of v is multiplied by,
    1 / (1 + DEF_STAKE_K x aimod_vheg(v)) (a plain village 1: unchanged; a special-region village 0.5). User: defense
    must be in proportion to what losing the village costs; Aldalus (special region, 1800 Hegemony) was conceded at
    0.88 of the besieger's side. Fails safe: 1 in a trap."""
    fb = FB(cx, [cx.t('ent.Structure')], cx.t('f64'))
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=b.const('f64', 1))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    w = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=w, fun=vheg, arg0=0)
    fb.op('Mul', dst=w, a=w, b=_ratio(fb, b, DEF_STAKE_K))
    fb.op('Add', dst=w, a=w, b=b.const('f64', 1))
    fb.op('SDiv', dst=res, a=b.const('f64', 1), b=w)
    fb.op('JSGte', a=res, b=_ratio(fb, b, DEF_STAKE_FLOOR), offset='end')
    fb.op('Mov', dst=res, src=_ratio(fb, b, DEF_STAKE_FLOOR))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()
