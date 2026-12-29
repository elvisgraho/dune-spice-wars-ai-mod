"""Water-crisis demolition (`wdem`) and slot reservation (`wdemr` / `wdemc`) standalone HL helper.

Outlined from `rules/quirks.py` into its own cached HL function (`helpers['_wdem']`) so `build_econ_score` stays well
within `CHAIN_BUDGET`. Called from `econ.build_econ_score` BEFORE `solcarry.emit_upkeep_pick` and `_passive_swap`:
- Phase 1 (`wdemr`): protects the freed slot on `se` for up to `WDEM_RES_T` s (exempting `WDEM_PHASE1_EXEMPT` urgent
  buildings, and clearing early once `wn >= WDEM_WATER_CLEAR`, `DewCollector`/`WindTrap` reaches target count in
  `wdemc`, or starts construction with `SameConstructionInProgress`).
- Phase 2 (`wdem`): when `wn < WDEM_WATER_MAX` (10) and no eligible village has an open slot or is building water,
  demolishes ONE lowest-priority filler (`WDEM_FILLERS`, protecting `CraftsWorkshop` on Special Regions `aiWeight >= 20`)
  on the best full non-Spice-unrefined village lacking a fresh `tres`/`sres`/`cres` reservation (ranking by tier, wind,
  and lower `WDEM_FILLERS` index), checking affordability at `WATER_PRIO` (4), reserving `wdemr`/`wdemc`, setting
  `wdemt` cooldown, invalidating `_wcache` (`wct`), and logging `wdem`.
"""
from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403
from rules.quirks import WATER_EMERG_HI, get_mb_adj_hops

WMB_MIN = 2               # minimum neighbour villages for WMB_W / weakwater bypass
WBUSY = ('ConstructionInProgress', 'UpgradeInProgress', 'SameConstructionInProgress')  # open while busy
WPER_VIL = 3              # open = fewer than this many per-wind water buildings there and one can go up without a demolition
WBEST_T = 5               # s: per-faction cache of the best open wind / main-base neighbour count
WDEM_WATER_MAX = 10       # net Water/day below which water-crisis demolition (wdem) frees a slot on the best full village
WDEM_WATER_CLEAR = 14     # net Water/day at/above which an active wdemr slot reservation clears early
WDEM_RES_T = 180          # s: slot reservation window after wdem so fillers cannot steal the freed slot
WDEM_COOLDOWN = 150       # s: faction-wide cooldown between water-crisis demolitions (prevents cascading demos)
WATER_PRIO = 4            # aiPrio for DewCollector/WindTrap affordability check (matches Spice Refinery prio 4)
WDEM_PHASE1_EXEMPT = ('Refinery', 'MissileBattery', 'WaterExtractor', 'Airfield')  # urgent kinds never blocked by wdemr
WDEM_FILLERS = ('MonitoringStation', 'Marketplace', 'PlascreteFactory', 'RecruitmentOffice',
                'CraftsWorkshop', 'DataCenter')  # lowest-priority victims for wdem (never InvestmentOffice/Refinery/SpiceSilos/Airfield/MissileBattery/DewCollector/SpacingGuildBranch/ResearchHub; protects Special CraftsWorkshop, quirk PlascreteFactory & low-Intel DataCenter)
WDEM_PC_QUIRK_FCT = 2.0   # min getUpgradeFactor protecting Minerals/R_MountIdaho PlascreteFactory from wdem
WDEM_DC_INTEL_NET = 15.0  # protect DataCenter from wdem when net Intel/day < this
WDEM_DC_INTEL_MIN = 500.0 # ... or Intel stock < this


def _skip_fresh_res(fb, b, cx, ent_reg, t, skip_lbl):
    """Jump to `skip_lbl` if `ent_reg` has a fresh slot reservation in `tres`, `sres`, or `cres` (within `TRES_T`)."""
    el = fb.reg(cx.t('f64'))
    key = fb.dyn(ent_reg)
    for mname in ('tres', 'sres', 'cres'):
        nx = _uid('wfr')
        rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mname), key)
        fb.op('JNull', reg=rv, offset=nx)
        fb.op('SafeCast', dst=el, src=rv)
        fb.op('Sub', dst=el, a=t, b=el)
        fb.op('JSLt', a=el, b=b.const('f64', 0), offset=nx)
        fb.op('JSLte', a=el, b=b.const('f64', TRES_T), offset=skip_lbl)
        fb.label(nx)


def _is_special_zone(fb, b, cx, z):
    """Bool reg: `True` when zone `z` is a Special Region (`z.inf.props.aiWeight >= 20`)."""
    sp = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sp, value=False)
    u = _uid('wsp')
    fb.op('JNull', reg=z, offset=u)
    aw = fb.get(z, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=aw, offset=u)
    awf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=awf, src=aw)
    fb.op('JSLt', a=awf, b=b.const('f64', 20), offset=u)
    fb.op('Bool', dst=sp, value=True)
    fb.label(u)
    return sp


def _is_pc_protected(fb, b, cx, st, up):
    """Bool reg: `True` when `st`'s `PlascreteFactory` is quirk-protected (`GlassSculptors`, `Industrious`,
    or `getUpgradeFactor(up, 'PlascreteFactory') >= WDEM_PC_QUIRK_FCT` for Minerals / R_MountIdaho)."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    prot = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=prot, value=False)
    u = _uid('wpp')
    done, lp, hit = u + 'd', u + 'l', u + 'h'
    fb.op('JSGte', a=b.call('logic.Upgrades.getUpgradeFactor', up, fb.string('PlascreteFactory')),
          b=b.const('f64', WDEM_PC_QUIRK_FCT), offset=hit)
    vt = b.field(st, 'villageTraits')
    fb.op('JNull', reg=vt, offset=done)
    arr = b.cast(b.field(vt, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=done)
    idx = fb.reg(i32)
    fb.op('Mov', dst=idx, src=zi)
    vlen = b.field(arr, 'length')
    b.loop_head(lp)
    fb.op('JSGte', a=idx, b=vlen, offset=done)
    tid = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, idx), 'String')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=tid, offset=lp)
    for t_nm in ('GlassSculptors', 'Industrious'):
        fb.op('JEq', a=b.call('String.__compare', tid, fb.dyn(fb.string(t_nm))), b=zi, offset=hit)
    fb.op('JAlways', offset=lp)
    fb.label(hit)
    fb.op('Bool', dst=prot, value=True)
    fb.label(done)
    return prot


def _skip_unref_spice(fb, b, cx, is_spice_any, z, up, gkc, nref, ref_k, skip_lbl):
    """Jump to `skip_lbl` when `z` is an owned Spice zone lacking a `Refinery` for a non-`SPICE_ANY` faction."""
    u = _uid('wus')
    fb.op('JTrue', cond=is_spice_any, offset=u)
    fb.op('JNull', reg=z, offset=u)
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', z), offset=u)
    rc = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=rc, fun=gkc.findex.value, arg0=up, arg1=ref_k, arg2=nref)
    fb.op('JSLte', a=rc, b=b.const('i32', 0), offset=skip_lbl)
    fb.label(u)


def _can_add(fb, b, cx, up, ks, extra=()):
    """Bool reg: checkAddUpgrade(up, ks) is Success/MissingResources/TRANSIENT/`extra` (no demolition)."""
    ca = cx.fn('logic.Upgrades.checkAddUpgrade')
    cat = [a.value for a in cx.code.types[ca.type.value].definition.args]
    cret = cx.code.types[ca.type.value].definition.ret.value
    rnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[cret].definition.constructs]
    dref = fb.reg(cat[2])
    fb.op('Ref', dst=dref, src=b.const('i32', 0))
    cnul = [fb.reg(t_) for t_ in cat[3:]]
    for r_ in cnul:
        fb.op('Null', dst=r_)
    rr, ri, ok = fb.reg(cret), fb.reg(cx.t('i32')), fb.reg(cx.t('bool'))
    fb.op('CallN', dst=rr, fun=ca.findex.value, args=[up, ks, dref] + cnul)
    fb.op('EnumIndex', dst=ri, value=rr)
    u = _uid('ca')
    fb.op('Bool', dst=ok, value=True)
    for nm in ('Success', 'MissingResources') + TRANSIENT + tuple(extra):
        fb.op('JEq', a=ri, b=b.const('i32', rnames.index(nm)), offset=u)
    fb.op('Bool', dst=ok, value=False)
    fb.label(u)
    return ok


def _wind(fb, b, cx, z, dst):
    """dst (f64) = zone z's windForce (z non-null)."""
    wf = b.field(z, 'windForce')
    fb.op('ToSFloat' if fb.regs[wf] != cx.t('f64') else 'Mov', dst=dst, src=wf)


def _wopen(fb, b, cx, st, up, ks, no, allow_busy=True, wn=None):
    """Jump to `no` unless `up` holds < WPER_VIL of ks and ks can go up without demolition.
    When `allow_busy` is True, `WBUSY` counts when `n == 0` and `empty > 0` (plus `wn >= WATER_EMERG_HI` when
    `wn` is supplied by `_wcache`); when `allow_busy` is False, busy villages are never considered open."""
    gkc = cx.fn('logic.Upgrades.getKindCount')
    nref, n = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value), fb.reg(cx.t('i32'))
    fb.op('Null', dst=nref)
    fb.op('Call3', dst=n, fun=gkc.findex.value, arg0=up, arg1=ks, arg2=nref)
    fb.op('JSGte', a=n, b=b.const('i32', WPER_VIL), offset=no)
    if not allow_busy:
        fb.op('JFalse', cond=_can_add(fb, b, cx, up, ks), offset=no)
        return
    ok = _uid('wo')
    fb.op('JTrue', cond=_can_add(fb, b, cx, up, ks), offset=ok)
    if wn is not None:
        fb.op('JSLt', a=wn, b=b.const('f64', WATER_EMERG_HI), offset=no)
    fb.op('JNotEq', a=n, b=b.const('i32', 0), offset=no)
    fb.op('JSLte', a=b.call('ent.Structure.getEmptyOutpostSlots', st), b=b.const('i32', 0), offset=no)
    fb.op('JFalse', cond=_can_add(fb, b, cx, up, ks, WBUSY), offset=no)
    fb.label(ok)


def _wcache(fb, b, cx, fac, t, ks, wn, mb_adj_fn):
    """(best, nmb) f64 regs for `fac` & per-wind water kind `ks`: best open wind (-1: none; skipping owned
    un-refineried Spice villages for non-`SPICE_ANY` factions and busy villages while `wn < WATER_EMERG_HI`) and
    main-base neighbor village count, cached `WBEST_T` s in `wct`/`wcw`/`wcm`."""
    best, nmb, w, tf = (fb.reg(cx.t('f64')) for _ in range(4))
    u = _uid('wc')
    mt, mw, mm = (_global_map(fb, b, cx, n) for n in ('wct', 'wcw', 'wcm'))
    fk = fb.dyn(fac)
    tv = b.call('haxe.ds.ObjectMap.get', mt, fk)
    fb.op('JNull', reg=tv, offset=u + 'c')
    fb.op('SafeCast', dst=tf, src=tv)
    fb.op('Sub', dst=tf, a=t, b=tf)
    fb.op('JSGte', a=tf, b=b.const('f64', WBEST_T), offset=u + 'c')
    fb.op('JSLt', a=tf, b=b.const('f64', 0), offset=u + 'c')
    fb.op('SafeCast', dst=best, src=b.call('haxe.ds.ObjectMap.get', mw, fk))
    fb.op('SafeCast', dst=nmb, src=b.call('haxe.ds.ObjectMap.get', mm, fk))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'c')
    fb.op('Mov', dst=best, src=b.const('f64', -1))
    fb.op('Mov', dst=nmb, src=b.const('f64', 0))
    is_sp_any = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=is_sp_any, value=False)
    fkind = fb.get(fac, 'kind')
    fb.op('JNull', reg=fkind, offset=u + 'sp')
    fkinds = b.cast(fkind, 'String')
    for sp_nm in SPICE_ANY:
        nx_sp = _uid('wsp')
        fb.op('JNotEq', a=b.call('String.__compare', fkinds, fb.dyn(fb.string(sp_nm))), b=b.const('i32', 0), offset=nx_sp)
        fb.op('Bool', dst=is_sp_any, value=True)
        fb.label(nx_sp)
    fb.label(u + 'sp')
    gkc = cx.fn('logic.Upgrades.getKindCount')
    rnref = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value)
    fb.op('Null', dst=rnref)
    ref_k = fb.string('Refinery')
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    hops = fb.reg(cx.t('i32'))
    ss = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset=u + 'p')
    i = fb.reg(cx.t('i32'))
    ve = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=i, b=b.field(ss, 'length'), offset=u + 'p')
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=st, offset=u + 'l')
    sk = fb.get(st, 'kind')
    fb.op('JNull', reg=sk, offset=u + 'l')
    sks = b.cast(sk, 'String')
    for vk in ('Village', 'VillageFortified'):
        fb.op('JEq', a=b.call('String.__compare', sks, fb.dyn(fb.string(vk))), b=b.const('i32', 0), offset=u + 'v')
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'v')
    fb.op('Mov', dst=ve, src=st)
    z = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=z, offset=u + 'l')
    fb.op('Call3', dst=hops, fun=gdb.findex.value, arg0=z, arg1=fac, arg2=gnull)
    fb.op('Call3', dst=hops, fun=mb_adj_fn, arg0=fac, arg1=z, arg2=hops)
    fb.op('JNotEq', a=hops, b=b.const('i32', 1), offset=u + 'nb')
    fb.op('Add', dst=nmb, a=nmb, b=b.const('f64', 1))
    fb.label(u + 'nb')
    up = b.field(st, 'upgrades')
    fb.op('JNull', reg=up, offset=u + 'l')
    _skip_unref_spice(fb, b, cx, is_sp_any, z, up, gkc, rnref, ref_k, u + 'l')
    _wopen(fb, b, cx, st, up, ks, u + 'l', wn=wn)
    _wind(fb, b, cx, z, w)
    fb.op('JSLte', a=w, b=best, offset=u + 'l')
    fb.op('Mov', dst=best, src=w)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'p')
    b.call('haxe.ds.ObjectMap.set', mt, fk, fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', mw, fk, fb.dyn(best))
    b.call('haxe.ds.ObjectMap.set', mm, fk, fb.dyn(nmb))
    fb.label(u + 'd')
    return best, nmb


def _wvillage(fb, b, cx, fac, s, z, ks, nmb, mb_adj_fn):
    """(mb, open) Bool registers for village `s` (ent.Structure) in zone `z` (may be null), faction `fac`:
    `mb` = `s` lies next to our main base while >= `WMB_MIN` of our villages do (`nmb`); `open` = `_wopen`
    allowing `WBUSY` when `n == 0` and `emptySlots > 0` so busy newly-annexed villages keep Water boosts."""
    mb, op = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    u = _uid('wv')
    fb.op('Bool', dst=mb, value=False)
    fb.op('Bool', dst=op, value=False)
    fb.op('JNull', reg=z, offset=u + 'o')
    fb.op('JSLt', a=nmb, b=b.const('f64', WMB_MIN), offset=u + 'o')
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    hops = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=hops, fun=gdb.findex.value, arg0=z, arg1=fac, arg2=gnull)
    fb.op('Call3', dst=hops, fun=mb_adj_fn, arg0=fac, arg1=z, arg2=hops)
    fb.op('JNotEq', a=hops, b=b.const('i32', 1), offset=u + 'o')
    fb.op('Bool', dst=mb, value=True)
    fb.label(u + 'o')
    up = b.field(s, 'upgrades')
    fb.op('JNull', reg=up, offset=u + 'd')
    _wopen(fb, b, cx, s, up, ks, u + 'd', allow_busy=True)
    fb.op('Bool', dst=op, value=True)
    fb.label(u + 'd')
    return mb, op


def get_wdem_helper(cx, helpers, new_ids):
    """Return cached HL helper `(ent.Faction, ent.Structure, ent.Entity, logic.Upgrades, String, f64) -> bool`
    that returns `True` when `build_econ_score` should set `why = 'wdem'` and jump to `'nan'`."""
    fid = helpers.get('_wdem')
    if fid is not None:
        return fid
    mb_adj_fn = get_mb_adj_hops(cx, helpers, new_ids)
    i32, f64, b_t = cx.t('i32'), cx.t('f64'), cx.t('bool')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure'), cx.t('ent.Entity'),
                 cx.t('logic.Upgrades'), cx.t('String'), f64], b_t)
    b = B(fb)
    fac, s, se, up, ks, t = 0, 1, 2, 3, 4, 5
    res = fb.reg(b_t)
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()

    zi, i1, i2 = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2)
    fb.op('JNull', reg=fac, offset='done')
    fb.op('JNull', reg=s, offset='done')
    fb.op('JNull', reg=se, offset='done')
    fb.op('JNull', reg=up, offset='done')
    fb.op('JNull', reg=ks, offset='done')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', s), offset='done')
    sk = b.field(s, 'kind')
    fb.op('JNull', reg=sk, offset='done')
    for vk_nm in ('Village', 'VillageFortified'):
        fb.op('JEq', a=b.call('String.__compare', sk, fb.dyn(fb.string(vk_nm))), b=zi, offset='vil')
    fb.op('JAlways', offset='done')
    fb.label('vil')

    is_wk = fb.reg(b_t)
    fb.op('Bool', dst=is_wk, value=False)
    for wk_nm in ('DewCollector', 'WindTrap'):
        nx_w = _uid('wdk')
        fb.op('JNotEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(wk_nm))), b=zi, offset=nx_w)
        fb.op('Bool', dst=is_wk, value=True)
        fb.label(nx_w)
    wn = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_WATER))
    slots = b.call('ent.Structure.getEmptyOutpostSlots', s)

    gkc = cx.fn('logic.Upgrades.getKindCount')
    nref = fb.reg(cx.code.types[gkc.type.value].definition.args[2].value)
    fb.op('Null', dst=nref)
    ca = cx.fn('logic.Upgrades.checkAddUpgrade')
    cat = [a.value for a in cx.code.types[ca.type.value].definition.args]
    cret = cx.code.types[ca.type.value].definition.ret.value
    rnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[cret].definition.constructs]
    dval = fb.reg(i32)
    fb.op('Mov', dst=dval, src=zi)
    dref = fb.reg(cat[2])
    fb.op('Ref', dst=dref, src=dval)
    cnul = [fb.reg(t_) for t_ in cat[3:]]
    for r_ in cnul:
        fb.op('Null', dst=r_)
    rr, ri = fb.reg(cret), fb.reg(i32)
    same_i = b.const('i32', rnames.index('SameConstructionInProgress'))
    full_i = b.const('i32', rnames.index('VillageUpgradesLimitReached'))

    # Phase 1: protect an active wdemr slot reservation on `se` until water starts/reaches target or Water recovers
    wdemr = _global_map(fb, b, cx, 'wdemr')
    wdemc = _global_map(fb, b, cx, 'wdemc')
    wrv = b.call('haxe.ds.ObjectMap.get', wdemr, fb.dyn(se))
    fb.op('JNull', reg=wrv, offset='trig')
    el = fb.reg(f64)
    fb.op('SafeCast', dst=el, src=wrv)
    fb.op('Sub', dst=el, a=t, b=el)
    fb.op('JSGt', a=el, b=b.const('f64', WDEM_RES_T), offset='exp')
    fb.op('JSLt', a=el, b=b.const('f64', 0), offset='exp')
    fb.op('JSGte', a=wn, b=b.const('f64', WDEM_WATER_CLEAR), offset='clr')
    tgt_f, wcnt_f = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=tgt_f, src=b.const('f64', 1))
    wcv = b.call('haxe.ds.ObjectMap.get', wdemc, fb.dyn(se))
    fb.op('JNull', reg=wcv, offset='p1cnt')
    fb.op('SafeCast', dst=tgt_f, src=wcv)
    fb.label('p1cnt')
    wcnt, wcur = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=wcnt, src=zi)
    for wk_chk in ('DewCollector', 'WindTrap'):
        wk_s = fb.string(wk_chk)
        fb.op('Call3', dst=wcur, fun=gkc.findex.value, arg0=up, arg1=wk_s, arg2=nref)
        fb.op('Add', dst=wcnt, a=wcnt, b=wcur)
        fb.op('Mov', dst=dval, src=zi)
        fb.op('CallN', dst=rr, fun=ca.findex.value, args=[up, wk_s, dref] + cnul)
        fb.op('EnumIndex', dst=ri, value=rr)
        fb.op('JEq', a=ri, b=same_i, offset='clr')
    fb.op('ToSFloat', dst=wcnt_f, src=wcnt)
    fb.op('JSGte', a=wcnt_f, b=tgt_f, offset='clr')
    fb.op('JAlways', offset='rkeep')
    fb.label('exp')
    b.call('haxe.ds.ObjectMap.remove', wdemr, fb.dyn(se))
    b.call('haxe.ds.ObjectMap.remove', wdemc, fb.dyn(se))
    fb.op('JAlways', offset='trig')
    fb.label('clr')
    b.call('haxe.ds.ObjectMap.remove', wdemr, fb.dyn(se))
    b.call('haxe.ds.ObjectMap.remove', wdemc, fb.dyn(se))
    fb.op('JAlways', offset='done')
    fb.label('rkeep')
    for ex_k in WDEM_PHASE1_EXEMPT:
        fb.op('JEq', a=b.call('String.__compare', ks, fb.dyn(fb.string(ex_k))), b=zi, offset='done')
    fb.op('JFalse', cond=is_wk, offset='rnan')
    fb.op('JSGt', a=slots, b=zi, offset='done')
    fb.label('rnan')
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='done')

    # Phase 2: trigger demolition on the best full village when net Water < WDEM_WATER_MAX (10)
    fb.label('trig')
    fb.op('JFalse', cond=is_wk, offset='done')
    fb.op('JSGte', a=wn, b=b.const('f64', WDEM_WATER_MAX), offset='done')
    fb.op('JSGt', a=slots, b=zi, offset='done')
    bks.own_base_siege(fb, b, cx, fac, 'done')
    fb.op('JTrue', cond=b.call('ent.Structure.isFighting', s), offset='done')
    wdemt = _global_map(fb, b, cx, 'wdemt')
    wtv = b.call('haxe.ds.ObjectMap.get', wdemt, fb.dyn(fac))
    fb.op('JNull', reg=wtv, offset='cdok')
    wdt = fb.reg(f64)
    fb.op('SafeCast', dst=wdt, src=wtv)
    fb.op('Sub', dst=wdt, a=t, b=wdt)
    fb.op('JSLt', a=wdt, b=b.const('f64', 0), offset='cdok')
    fb.op('JSLt', a=wdt, b=b.const('f64', WDEM_COOLDOWN), offset='done')
    fb.label('cdok')
    _skip_fresh_res(fb, b, cx, se, t, 'done')
    sz = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=sz, offset='done')
    sw = fb.reg(f64)
    swf = b.field(sz, 'windForce')
    fb.op('ToSFloat' if fb.regs[swf] != f64 else 'Mov', dst=sw, src=swf)
    fb.op('JSLt', a=sw, b=b.const('f64', 1), offset='done')

    is_cor, is_spice_any = fb.reg(b_t), fb.reg(b_t)
    fb.op('Bool', dst=is_cor, value=False)
    fb.op('Bool', dst=is_spice_any, value=False)
    fk = fb.get(fac, 'kind')
    fb.op('JNull', reg=fk, offset='fkd')
    fks = b.cast(fk, 'String')
    fb.op('JNotEq', a=b.call('String.__compare', fks, fb.dyn(fb.string('Corrino'))), b=zi, offset='fks')
    fb.op('Bool', dst=is_cor, value=True)
    fb.label('fks')
    for sp_nm in SPICE_ANY:
        nx_sp = _uid('wspn')
        fb.op('JNotEq', a=b.call('String.__compare', fks, fb.dyn(fb.string(sp_nm))), b=zi, offset=nx_sp)
        fb.op('Bool', dst=is_spice_any, value=True)
        fb.label(nx_sp)
    fb.label('fkd')
    ref_k = fb.string('Refinery')
    _skip_unref_spice(fb, b, cx, is_spice_any, sz, up, gkc, nref, ref_k, 'done')

    # Verify checkAddUpgrade(up, ks) == VillageUpgradesLimitReached
    fb.op('Mov', dst=dval, src=zi)
    fb.op('CallN', dst=rr, fun=ca.findex.value, args=[up, ks, dref] + cnul)
    fb.op('EnumIndex', dst=ri, value=rr)
    fb.op('JNotEq', a=ri, b=full_i, offset='done')

    # Affordability check at WATER_PRIO (4): Spice Refinery reservations (prio 4) must not block wdem
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset='done')
    gc = cx.fn('logic.Upgrades.getCost')
    gcn = [fb.reg(t_) for t_ in [a.value for a in cx.code.types[gc.type.value].definition.args][2:]]
    for r_ in gcn:
        fb.op('Null', dst=r_)
    cost = fb.reg(cx.code.types[gc.type.value].definition.ret.value)
    fb.op('CallN', dst=cost, fun=gc.findex.value, args=[up, ks] + gcn)
    fb.op('JNull', reg=cost, offset='done')
    miss = b.call('logic.ai.AIController.getMissingResources', ctl, cost, fb.dyn(b.const('i32', WATER_PRIO)))
    fb.op('JNull', reg=miss, offset='afok')
    fb.op('JSGt', a=b.field(miss, 'length'), b=zi, offset='done')
    fb.label('afok')

    # Find lowest-priority WDEM_FILLERS victim on `s` (skip Special CraftsWorkshop, quirk PlascreteFactory & low-Intel DataCenter)
    s_spec = _is_special_zone(fb, b, cx, sz)
    s_pcp = _is_pc_protected(fb, b, cx, s, up)
    dc_prot = fb.reg(b_t)
    fb.op('Bool', dst=dc_prot, value=True)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_INTEL)),
          b=b.const('f64', WDEM_DC_INTEL_NET), offset='dcp_d')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)),
          b=b.const('f64', WDEM_DC_INTEL_MIN), offset='dcp_d')
    fb.op('Bool', dst=dc_prot, value=False)
    fb.label('dcp_d')
    gk = cx.fn('logic.Upgrades.getKind')
    gkn = [fb.reg(t_) for t_ in [a.value for a in cx.code.types[gk.type.value].definition.args][2:]]
    for r_ in gkn:
        fb.op('Null', dst=r_)
    ku = fb.reg(cx.code.types[gk.type.value].definition.ret.value)
    vuid, vidx = fb.reg(i32), fb.reg(i32)
    vk = fb.reg(cx.t('String'))
    fb.op('Mov', dst=vuid, src=zi)
    fb.op('Mov', dst=vidx, src=b.const('i32', len(WDEM_FILLERS)))
    fb.op('Null', dst=vk)
    for fidx, fk_nm in enumerate(WDEM_FILLERS):
        nx_f = _uid('wdf')
        if fk_nm == 'CraftsWorkshop':
            fb.op('JTrue', cond=s_spec, offset=nx_f)
        elif fk_nm == 'PlascreteFactory':
            fb.op('JTrue', cond=s_pcp, offset=nx_f)
        elif fk_nm == 'DataCenter':
            fb.op('JTrue', cond=dc_prot, offset=nx_f)
        fb.op('CallN', dst=ku, fun=gk.findex.value, args=[up, fb.string(fk_nm)] + gkn)
        fb.op('JNull', reg=ku, offset=nx_f)
        fb.op('SafeCast', dst=vuid, src=fb.get(ku, 'uid'))
        fb.op('Mov', dst=vk, src=fb.string(fk_nm))
        fb.op('Mov', dst=vidx, src=b.const('i32', fidx))
        fb.op('JAlways', offset='vf')
        fb.label(nx_f)
    fb.op('JAlways', offset='done')
    fb.label('vf')

    # Determine `s`'s eligibility tier: tier 2 = 0 copies; tier 1 = Corrino 1-hop with 1 copy & wind >= 3
    sn = fb.reg(i32)
    fb.op('Call3', dst=sn, fun=gkc.findex.value, arg0=up, arg1=ks, arg2=nref)
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    stier = fb.reg(i32)
    fb.op('Mov', dst=stier, src=i2)
    fb.op('JEq', a=sn, b=zi, offset='tok')
    fb.op('JNotEq', a=sn, b=i1, offset='done')
    fb.op('JFalse', cond=is_cor, offset='done')
    fb.op('JSLt', a=sw, b=b.const('f64', 3), offset='done')
    shops = fb.reg(i32)
    fb.op('Call3', dst=shops, fun=gdb.findex.value, arg0=sz, arg1=fac, arg2=gnull)
    fb.op('Call3', dst=shops, fun=mb_adj_fn, arg0=fac, arg1=sz, arg2=shops)
    fb.op('JNotEq', a=shops, b=i1, offset='done')
    fb.op('Mov', dst=stier, src=i1)
    fb.label('tok')

    # Empire-wide scan: abort if any eligible village is open/building ks, or beats `s` on (tier, wind, -vidx)
    ss = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset='done')
    li, stn, stri, stier2, sthops, max_vi = (fb.reg(i32) for _ in range(6))
    ste = fb.reg(cx.t('ent.Entity'))
    stw = fb.reg(f64)
    fb.op('Mov', dst=li, src=zi)
    b.loop_head('lp')
    fb.op('JSGte', a=li, b=b.field(ss, 'length'), offset='ldone')
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, li), 'ent.Structure')
    fb.op('Incr', dst=li)
    fb.op('JNull', reg=st, offset='lp')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', st), offset='lp')
    stk = b.field(st, 'kind')
    fb.op('JNull', reg=stk, offset='lp')
    for vk_nm2 in ('Village', 'VillageFortified'):
        fb.op('JEq', a=b.call('String.__compare', stk, fb.dyn(fb.string(vk_nm2))), b=zi, offset='sv')
    fb.op('JAlways', offset='lp')
    fb.label('sv')
    stup = b.field(st, 'upgrades')
    fb.op('JNull', reg=stup, offset='lp')
    fb.op('Call3', dst=stn, fun=gkc.findex.value, arg0=stup, arg1=ks, arg2=nref)
    fb.op('JSLt', a=stn, b=i2, offset='nd')
    fb.op('JEq', a=stier, b=i1, offset='done')
    fb.label('nd')
    fb.op('Mov', dst=dval, src=zi)
    fb.op('CallN', dst=rr, fun=ca.findex.value, args=[stup, ks, dref] + cnul)
    fb.op('EnumIndex', dst=stri, value=rr)
    fb.op('JEq', a=stri, b=same_i, offset='done')
    fb.op('Mov', dst=ste, src=st)
    stz = b.call('ent.Entity.get_zone', ste)
    _skip_unref_spice(fb, b, cx, is_spice_any, stz, stup, gkc, nref, ref_k, 'lp')
    _skip_fresh_res(fb, b, cx, ste, t, 'lp')
    for opn_nm in ('Success', 'MissingResources') + TRANSIENT:
        fb.op('JEq', a=stri, b=b.const('i32', rnames.index(opn_nm)), offset='done')
    for bsy_nm in ('ConstructionInProgress', 'UpgradeInProgress'):
        nx_b = _uid('wdb')
        fb.op('JNotEq', a=stri, b=b.const('i32', rnames.index(bsy_nm)), offset=nx_b)
        fb.op('JNotEq', a=stn, b=zi, offset=nx_b)
        fb.op('JSGt', a=b.call('ent.Structure.getEmptyOutpostSlots', st), b=zi, offset='done')
        fb.label(nx_b)
    fb.op('JEq', a=st, b=s, offset='lp')
    fb.op('JNotEq', a=stri, b=full_i, offset='lp')
    fb.op('JTrue', cond=b.call('ent.Structure.isFighting', st), offset='lp')
    fb.op('JNull', reg=stz, offset='lp')
    stwf = b.field(stz, 'windForce')
    fb.op('ToSFloat' if fb.regs[stwf] != f64 else 'Mov', dst=stw, src=stwf)
    fb.op('JSLt', a=stw, b=b.const('f64', 1), offset='lp')
    fb.op('Mov', dst=stier2, src=i2)
    fb.op('JEq', a=stn, b=zi, offset='t2')
    fb.op('JNotEq', a=stn, b=i1, offset='lp')
    fb.op('JFalse', cond=is_cor, offset='lp')
    fb.op('JSLt', a=stw, b=b.const('f64', 3), offset='lp')
    fb.op('Call3', dst=sthops, fun=gdb.findex.value, arg0=stz, arg1=fac, arg2=gnull)
    fb.op('Call3', dst=sthops, fun=mb_adj_fn, arg0=fac, arg1=stz, arg2=sthops)
    fb.op('JNotEq', a=sthops, b=i1, offset='lp')
    fb.op('Mov', dst=stier2, src=i1)
    fb.label('t2')
    fb.op('JSLt', a=stier2, b=stier, offset='lp')
    fb.op('Mov', dst=max_vi, src=b.const('i32', len(WDEM_FILLERS)))
    fb.op('JSGt', a=stier2, b=stier, offset='cf')
    fb.op('JSLt', a=stw, b=sw, offset='lp')
    fb.op('JSGt', a=stw, b=sw, offset='cf')
    fb.op('Mov', dst=max_vi, src=vidx)
    fb.label('cf')
    fb.op('JSLte', a=max_vi, b=zi, offset='lp')
    st_spec = _is_special_zone(fb, b, cx, stz)
    st_pcp = _is_pc_protected(fb, b, cx, st, stup)
    for fidx2, fk_nm2 in enumerate(WDEM_FILLERS):
        fb.op('JSGte', a=b.const('i32', fidx2), b=max_vi, offset='lp')
        nx_f2 = _uid('wdf2')
        if fk_nm2 == 'CraftsWorkshop':
            fb.op('JTrue', cond=st_spec, offset=nx_f2)
        elif fk_nm2 == 'PlascreteFactory':
            fb.op('JTrue', cond=st_pcp, offset=nx_f2)
        elif fk_nm2 == 'DataCenter':
            fb.op('JTrue', cond=dc_prot, offset=nx_f2)
        fb.op('CallN', dst=ku, fun=gk.findex.value, args=[stup, fb.string(fk_nm2)] + gkn)
        fb.op('JNotNull', reg=ku, offset='done')
        fb.label(nx_f2)
    fb.op('JAlways', offset='lp')

    # `s` is the best full village and no open/building water village exists: demolish victim `vuid`
    fb.label('ldone')
    rm = cx.fn('logic.Upgrades.removeUpgrade')
    rmt = [a.value for a in cx.code.types[rm.type.value].definition.args]
    rmret = cx.code.types[rm.type.value].definition.ret.value
    rmnames = [c_.name.resolve(cx.code) for c_ in cx.code.types[rmret].definition.constructs]
    inst = fb.reg(rmt[2])
    fb.op('Null', dst=inst)
    rr2, ri2 = fb.reg(rmret), fb.reg(i32)
    fb.op('CallN', dst=rr2, fun=rm.findex.value, args=[up, vuid, inst])
    fb.op('EnumIndex', dst=ri2, value=rr2)
    fb.op('JNotEq', a=ri2, b=b.const('i32', rmnames.index('Success')), offset='done')
    tgt_i = fb.reg(i32)
    fb.op('Add', dst=tgt_i, a=sn, b=i1)
    fb.op('ToSFloat', dst=tgt_f, src=tgt_i)
    b.call('haxe.ds.ObjectMap.set', wdemr, fb.dyn(se), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', wdemc, fb.dyn(se), fb.dyn(tgt_f))
    b.call('haxe.ds.ObjectMap.set', wdemt, fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'wct'), fb.dyn(fac))
    _log_ev(fb, b, cx, helpers, 'wdem', [('f', fb.get(fac, 'kind')), ('s', se), ('k', vk), ('w', sw), ('wat', wn)])
    fb.op('Bool', dst=res, value=True)
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    new_ids.add(fid)
    helpers['_wdem'] = fid
    return fid
