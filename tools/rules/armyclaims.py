"""Army holds and base-kill target reads for the AI rules: the emergency hold record (EMERG_*), the claim tests every
pick and rally reads (_claimed, _rallying, _campaign_owned, _pick_filter), and the faction's own campaign target
(_bk_target, _bk_partner, _bk_split). Split out of common.py (rule size limit)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.budget import AUTH_NON_DENIAL_ANNEX, emit_auth_avail


def _camp_phase_fresh(fb, b, cx, fac, cb, t, no):
    """Jump to `no` unless `cb` has a fresh campaign `SEEN` pass (`<= BK_LIVE_T`) and `fac` has a fresh
    `PM_POST > 0` for `cb` (`<= bks.BC_D_FRESH`). Prevents stale `PHASE` or `gofoot`/zero-reach members from
    locking out Annex/Liberate/Pillage/Discovery or dropping `occhold` protection."""
    q = fb.reg(cx.t('f64'))
    _age(fb, b, cx, _global_map(fb, b, cx, bks.SEEN), cb, t, no, dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', 0), offset=no)
    fb.op('JSGt', a=q, b=b.const('f64', BK_LIVE_T), offset=no)
    bks.power_post(fb, b, fb.dyn(fac), fb.dyn(cb),
                   _global_map(fb, b, cx, bks.P_POST_B), _global_map(fb, b, cx, bks.P_POST_T),
                   t, bks.BC_D_FRESH, q, no)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PM_POST), fac, no, dst=q)
    fb.op('JSLte', a=q, b=b.const('f64', 0), offset=no)


def _bk_partner(fb, b, cx, fac, e, yes):
    """Jump to `yes` when e is fac's coalition partner: fac's own base-kill target (its own victory decision, rules/victory.py,
    level >= 1) is not e, and e is publicly at war with that target and not at war with fac (the same public reading as the
    pair stance, rules/pairs.py `aimod_pstance`; never e's own plan level or target: another AI's private decision). Partners
    (user: the coalition broke its own truces over border villages). A null e is no partner."""
    no = _uid('bkpn')
    bkt = _bk_target(fb, b, cx, fac, no)
    fb.op('JNull', reg=e, offset=no)
    fb.op('JEq', a=e, b=bkt, offset=no)
    fb.op('JEq', a=e, b=fac, offset=no)
    st = _state(fb, b, cx)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, e, bkt), offset=no)
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, e), offset=no)
    fb.op('JAlways', offset=yes)
    fb.label(no)


def build_bk_divert(cx):
    """aimod_bk_divert(fac: ent.Faction, owner: ent.Faction) -> bool: True when `owner` is `fac`'s base-kill target
    and a living third party publicly at war with `owner` is applying real military pressure: either proven public
    active war contact (`aimod_war_active(pfx, owner)` <= 120s) OR FoW-safe visible combat/incursion
    (`Entity.isVisibleForFaction(a, fac)`): visible `pfx` fighting/sieging in `owner` zone, visible `owner`
    fighting/sieging in `pfx` zone, or >= 2 visible `pfx` combat armies inside `owner` zones. Cached on `cx.__dict__`."""
    fid = cx.__dict__.get('_bk_divert_fid')
    if fid is not None:
        return fid
    from rules.reputation import build_war_active, _siege_fac
    wact_fn = build_war_active(cx)
    i32 = cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    bkt = _bk_target(fb, b, cx, 0, 'end')
    fb.op('JNotEq', a=bkt, b=1, offset='end')
    pst = _state(fb, b, cx)
    fb.op('JNull', reg=pst, offset='end')
    pfs = b.cast(fb.get(pst, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=pfs, offset='end')
    ost = b.cast(fb.get(1, 'structures', 'array'), 'hl.types.ArrayObj')
    pk, si, ai, oi, vis_in = (fb.reg(i32) for _ in range(5))
    wa = fb.reg(cx.t('bool'))
    ae = fb.reg(cx.t('ent.Entity'))
    sf = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=pk, src=b.const('i32', 0))
    b.loop_head('lp')
    fb.op('JSGte', a=pk, b=b.field(pfs, 'length'), offset='end')
    pfx = b.as_a(b.call('hl.types.ArrayObj.getDyn', pfs, pk), 'ent.Faction', 'nx')
    fb.op('JEq', a=pfx, b=0, offset='nx')
    fb.op('JEq', a=pfx, b=1, offset='nx')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', pfx), offset='nx')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', pst, pfx, 1), offset='nx')
    fb.op('Call2', dst=wa, fun=wact_fn, arg0=pfx, arg1=1)
    fb.op('JTrue', cond=wa, offset='yes')
    # Public siege on `owner`'s living structures by `pfx` (visible outside FoW and before `rep_wact` refreshes)
    fb.op('JNull', reg=ost, offset='chk_vis')
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    b.loop_head('slp')
    fb.op('JSGte', a=si, b=b.field(ost, 'length'), offset='chk_vis')
    os_ = b.as_a(b.call('hl.types.ArrayObj.getDyn', ost, si), 'ent.Structure', 'snx')
    fb.op('Mov', dst=ae, src=os_)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ae), offset='snx')
    _siege_fac(fb, b, os_, sf)
    fb.op('JEq', a=sf, b=pfx, offset='yes')
    fb.label('snx')
    fb.op('Incr', dst=si)
    fb.op('JAlways', offset='slp')
    fb.label('chk_vis')
    # FoW-safe visible combat/incursion by pfx inside owner's zones
    fb.op('Mov', dst=vis_in, src=b.const('i32', 0))
    parr, plen = _my_armies(fb, b, pfx, 'chk_own')
    pa = _army_loop(fb, b, parr, plen, ai, 'plp', 'chk_own')
    fb.op('JNotNull', reg=b.field(pa, 'harvestComponent'), offset='plp')
    fb.op('Mov', dst=ae, src=pa)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ae, 0), offset='plp')
    pz = b.call('ent.Entity.get_zone', ae)
    fb.op('JNull', reg=pz, offset='plp')
    fb.op('JNotEq', a=b.field(pz, 'owner'), b=1, offset='plp')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='yes')
    fb.op('JNotNull', reg=b.field(pa, 'occupiedStructure'), offset='yes')
    fb.op('Incr', dst=vis_in)
    fb.op('JSGte', a=vis_in, b=b.const('i32', 2), offset='yes')
    fb.op('JAlways', offset='plp')
    # FoW-safe visible fighting/sieging by owner inside pfx's zones
    fb.label('chk_own')
    oarr, olen = _my_armies(fb, b, 1, 'nx')
    oa = _army_loop(fb, b, oarr, olen, oi, 'olp', 'nx')
    fb.op('JNotNull', reg=b.field(oa, 'harvestComponent'), offset='olp')
    fb.op('Mov', dst=ae, src=oa)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ae, 0), offset='olp')
    oz = b.call('ent.Entity.get_zone', ae)
    fb.op('JNull', reg=oz, offset='olp')
    fb.op('JNotEq', a=b.field(oz, 'owner'), b=pfx, offset='olp')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='yes')
    fb.op('JNotNull', reg=b.field(oa, 'occupiedStructure'), offset='yes')
    fb.op('JAlways', offset='olp')
    fb.label('nx')
    fb.op('Incr', dst=pk)
    fb.op('JAlways', offset='lp')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_bk_divert_fid'] = fid
    return fid


def _bk_split(fb, b, cx, fac, owner, yes, no):
    """Jump to `yes` when `owner` is `fac`'s base-kill target and a living third party is applying real public or
    FoW-visible military pressure on `owner` (`aimod_bk_divert`), else to `no`. Used by `siege.py`, `forecast.py`,
    and `world.aimod_home`."""
    r = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=r, fun=build_bk_divert(cx), arg0=fac, arg1=owner)
    fb.op('JTrue', cond=r, offset=yes)
    fb.op('JAlways', offset=no)


EMERG_UNTIL = 'emu'  # army -> game time its emergency owner holds it until (the one record; readers: _emerg_held)
EMERG_BY = 'emb'     # army -> who holds it (EMERG_ROT / EMERG_OPZ)
EMERG_ROT, EMERG_OPZ = 1, 2
EMERG_P = 1000  # the priority an emergency hold reads as in `_claimed` (above every ask, P_MAINBASE 100 included)  # rules/rotate.py base-kill rotation, rules/opzone.py operation-zone exit
SURPLUS_AU_EXEMPT = 180.0  # surplus Authority floor allowing neutral 1-hop / Spice Annex picks through P_RALLY in Phase 1/3
DISRUPT_NEUT_AU = 250.0    # hoarded Authority floor allowing neutral Annex during PLAN_LEVEL <= 1 to bypass non-EMERG/non-Defense staging/patrol/disrupt claims (<= P_CAPTURE)
SPEC_NEUT_AU = 240.0       # hoarded Authority floor allowing neutral Special Region Annex outside Phase 1/2 to bypass non-EMERG/non-Defense staging/patrol/disrupt claims (<= P_CAPTURE)
EXPAND_SURPLUS_AU = 300.0  # surplus/near-cap Authority floor allowing ANY affordable neutral Annex pick through plain P_RALLY outside Phase 2 / defense rally
STAGE_HOLD_P = 20.0        # staged `gfar` hold priority (matches bkcamp/go.py BC_STAGE_HOLD_P: above P_IDLE Patrol, below P_HEAL Resupply)


def build_in_military_order(cx):
    """aimod_in_mil_order(a: ent.Army) -> bool: True when army `a` is currently in a live MILITARY or DISCOVERY AIOrder
    of its owner (so `_rallying` returns False and muster/peace-staging do not yank it off an Annex or Discovery trip).
    Cached once per image (`cx.__dict__['_in_mil_order_fid']`) so `_rallying` adds only 1 bool register at call sites."""
    fid = cx.__dict__.get('_in_mil_order_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fac = b.call('ent.Entity.get_owner', 0)
    ord_ = fb.reg(cx.t('logic.ai.AIOrder'))
    _order_of(fb, b, cx, fac, 0, ord_, 'end')
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=b.field(ord_, 'type'))
    fb.op('JEq', a=ix, b=b.const('i32', MILITARY), offset='yes')
    fb.op('JNotEq', a=ix, b=b.const('i32', DISCOVERY), offset='end')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_in_mil_order_fid'] = fid
    return fid


def build_siege_rally_exempt(cx):
    """aimod_siege_exempt(fac: ent.Faction, tgt: ent.Entity, kind: String) -> i32:
    Whether a siege pick / fieldable forecast for `(fac, tgt, kind)` may bypass staging/disrupt claims (never
    `EMERG_P`, `march_member` / `P_RAZE`, `P_MAINBASE`, `P_CONTEST`, or `P_DEFENSE`):
    - `3`: neutral village (Annex/null kind, affordable, no active home defense rally `rly` or `own_base_siege`)
           when EITHER:
           (a) discovered Special Region (`z.inf.props.aiWeight >= 20`) AND `Authority >= SPEC_NEUT_AU` (240) AND
               `bkcamp` is NOT actively in Phase 1 (muster) or Phase 2 (go), OR
           (b) `PLAN_LEVEL <= 1` (no active level-2 base-kill assault) AND `Authority >= DISRUPT_NEUT_AU` (250),
               preserving Base #2's `DEPLOY_AU_FOLLOW` cushion for non-1-hop/non-Spice targets when `dbres` is active
           -> bypasses non-`EMERG`, non-`P_DEFENSE`, non-occupying staging/patrol/disrupt claims (`<= P_CAPTURE`);
    - `2`: enemy-held 1-hop Main-Base-adjacent village (touching Base #1 or #2, at war, Annex/Liberate/null kind) ->
           home-ring reclaim bypasses `P_RALLY` even with `CAPTURE_TARGET` set;
    - `1`: neutral village (Annex/null kind, affordable, outside Phase 2 Go, no active home defense rally `rly` or
           `own_base_siege`) when either:
           (a) 1-hop Main-Base-adjacent OR discovered Spice village (Phase 0 / `nowar` / no campaign, OR surplus
               Authority `>= SURPLUS_AU_EXEMPT`), or
           (b) ANY neutral village with surplus/near-cap Authority `>= EXPAND_SURPLUS_AU` (300), preserving Base #2's
               `DEPLOY_AU_FOLLOW` (230) Authority cushion whenever `dbres` is active -> bypasses plain `P_RALLY`
               without `CAPTURE_TARGET`;
    - `0`: no exemption. When `tgt` is null, reads `acbs[fac]` (the final Annex ranking leader)."""
    fid = cx.__dict__.get('_siege_exempt_fid')
    if fid is not None:
        return fid
    i32 = cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('String')], i32)
    b = B(fb)
    res = fb.reg(i32)
    fb.op('Mov', dst=res, src=b.const('i32', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    te = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=te, src=1)
    fb.op('JNotNull', reg=te, offset='has_t')
    acv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acbs'), fb.dyn(0))
    fb.op('JNull', reg=acv, offset='neut_fb')
    fb.op('SafeCast', dst=te, src=acv)
    fb.op('JNull', reg=te, offset='neut_fb')
    fb.label('has_t')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', te), offset='neut_fb')
    ts = b.as_a(fb.dyn(te), 'ent.Structure', 'neut_fb')
    z = b.call('ent.Entity.get_zone', te)
    fb.op('JNull', reg=z, offset='neut_fb')
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    hops = fb.reg(i32)
    fb.op('Call3', dst=hops, fun=gdb.findex.value, arg0=z, arg1=0, arg2=gnull)
    own = b.call('ent.Entity.get_owner', te)
    fb.op('JNull', reg=own, offset='neut')
    # Enemy-held 1-hop home-ring reclaim: Annex / Liberate / null kind, at war, touches any active owned Main Base
    fb.op('JEq', a=own, b=0, offset='neut_fb')
    fb.op('JNotEq', a=hops, b=one, offset='neut_fb')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, own), offset='neut_fb')
    fb.op('JNull', reg=2, offset='ret2')
    fb.op('JEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=zi, offset='ret2')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Liberate'))), b=zi, offset='end')
    fb.label('ret2')
    fb.op('Mov', dst=res, src=b.const('i32', 2))
    fb.op('JAlways', offset='end')
    # Fallback when tgt is null (Annex pick) and acbs is null or non-1-hop enemy: if an affordable neutral Annex
    # candidate exists (`acmin`), hoarded Authority (>= DISRUPT_NEUT_AU) outside active Phase-2 Go still grants ex=3.
    fb.label('neut_fb')
    fb.op('JNotNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='nfb_k')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=zi, offset='end')
    fb.label('nfb_k')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(0)), offset='end')
    if getattr(cx, 'helpers', None) and 'threat' in cx.helpers and 'forecast' in cx.helpers:
        bks.own_base_siege(fb, b, cx, 0, 'end')
    cmv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acmin'), fb.dyn(0))
    fb.op('JNull', reg=cmv, offset='end')
    cost_fb = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cost_fb, src=cmv)
    fb.op('JSLte', a=cost_fb, b=b.const('f64', 0), offset='end')
    au_fb = b.call('ent.Faction.getResource', 0, b.const('i32', RES_AUTHORITY))
    avail_fb = emit_auth_avail(fb, b, cx, 0, AUTH_NON_DENIAL_ANNEX)
    fb.op('JSLt', a=avail_fb, b=cost_fb, offset='end')
    fb.op('JSLt', a=au_fb, b=b.const('f64', DISRUPT_NEUT_AU), offset='end')
    fb.label('nfb_ph')
    plv_fb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(0))
    fb.op('JNull', reg=plv_fb, offset='ret3')
    pli_fb = fb.reg(i32)
    fb.op('SafeCast', dst=pli_fb, src=plv_fb)
    fb.op('JSLte', a=pli_fb, b=one, offset='ret3')
    bkt_fb = _bk_target(fb, b, cx, 0, 'ret3')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, bkt_fb), offset='ret3')
    cb_fb = bks.camp_base(fb, b, cx, 0, bkt_fb, 'ret3')
    _camp_phase_fresh(fb, b, cx, 0, cb_fb, b.field(st, 'time'), 'ret3')
    phv_fb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cb_fb))
    fb.op('JNull', reg=phv_fb, offset='ret3')
    ph_fb = fb.reg(i32)
    fb.op('SafeCast', dst=ph_fb, src=phv_fb)
    fb.op('JEq', a=ph_fb, b=b.const('i32', 2), offset='end')
    fb.op('JNotEq', a=ph_fb, b=one, offset='ret3')
    fb.op('JSGte', a=au_fb, b=b.const('f64', EXPAND_SURPLUS_AU), offset='ret3')
    fb.op('JAlways', offset='end')
    # Neutral Annex: affordable, no active home defense rally or main-base siege, not Phase 2 Go;
    # 1-hop / discovered Spice needs Phase 0/nowar or >= SURPLUS_AU_EXEMPT; any other neutral needs >= EXPAND_SURPLUS_AU
    # (and keeps DEPLOY_AU_FOLLOW = 230 Authority cushion whenever Base #2 save `dbres` is active).
    fb.label('neut')
    fb.op('JNull', reg=2, offset='nk_ok')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=zi, offset='end')
    fb.label('nk_ok')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(0)), offset='end')
    if getattr(cx, 'helpers', None) and 'threat' in cx.helpers and 'forecast' in cx.helpers:
        bks.own_base_siege(fb, b, cx, 0, 'end')
    cost = _annex_cost(fb, b, cx, ts, 0)
    fb.op('JSLte', a=cost, b=b.const('f64', 0), offset='end')
    au = b.call('ent.Faction.getResource', 0, b.const('i32', RES_AUTHORITY))
    fb.op('JSLt', a=au, b=cost, offset='end')
    avail_fl = emit_auth_avail(fb, b, cx, 0, AUTH_NON_DENIAL_ANNEX)
    # Stepping-stone / foothold neutral exemption (matches annex/scoring.py): FOOT_ANNEX, dn_br bridge advancing
    # >= 100u toward bkt's camp base at cost < denial_need - 80, or fresh spstep stone advancing toward a supply-blocked
    # enemy village. Exempt alongside Special Regions, 1-hop neutrals, and discovered Spice from Base #2's 230 Au hold
    # (which is also inside vanilla AUTH_PRIO3 via DEPLOY_AU_FOLLOW_PRIO=4) and from denial_need / chain_need.
    is_step = b.var_bool(False)
    fb.op('JNotEq', a=fb.dyn(te), b=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(0)),
          offset='nt_st_br')
    fb.op('Bool', dst=is_step, value=True)
    fb.op('JAlways', offset='nt_st_dn')
    fb.label('nt_st_br')
    if getattr(cx, 'helpers', None) and 'land' in cx.helpers:
        land_fn = cx.helpers['land']
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_REACH), fb.dyn(0)),
              offset='nt_st_sp')
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(0)),
              offset='nt_st_sp')
        dn_br = bks.denial_need(fb, b, cx, 0, 'nt_st_sp')
        fb.op('JSGte', a=au, b=dn_br, offset='nt_st_sp')
        br_mc = fb.reg(cx.t('f64'))
        fb.op('Sub', dst=br_mc, a=dn_br, b=b.const('f64', 80.0))
        fb.op('JSGte', a=cost, b=br_mc, offset='nt_st_sp')
        br_bkt = _bk_target(fb, b, cx, 0, 'nt_st_sp')
        br_mb = bks.camp_base(fb, b, cx, 0, br_bkt, 'nt_st_sp')
        br_own = fb.reg(cx.t('f64'))
        fb.op('Call2', dst=br_own, fun=land_fn, arg0=0, arg1=br_mb)
        fb.op('JSGte', a=br_own, b=b.const('f64', 1 << 29), offset='nt_st_sp')
        fb.op('Sub', dst=br_own, a=br_own, b=b.const('f64', 100.0))
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', te, br_mb), b=br_own, offset='nt_st_sp')
        fb.op('Bool', dst=is_step, value=True)
        fb.op('JAlways', offset='nt_st_dn')
        fb.label('nt_st_sp')
        spst = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spstep'), fb.dyn(0))
        fb.op('JNull', reg=spst, offset='nt_st_dn')
        spv_e = b.as_a(fb.get(spst, 'v'), 'ent.Entity', 'nt_st_dn')
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', spv_e), offset='nt_st_dn')
        spt_d = fb.get(spst, 't')
        fb.op('JNull', reg=spt_d, offset='nt_st_dn')
        spt_f = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=spt_f, src=spt_d)
        fb.op('Sub', dst=spt_f, a=b.field(st, 'time'), b=spt_f)
        fb.op('JSGt', a=spt_f, b=b.const('f64', START * 2), offset='nt_st_dn')
        spvo = b.call('ent.Entity.get_owner', spv_e)
        fb.op('JNull', reg=spvo, offset='nt_st_dn')
        fb.op('JEq', a=spvo, b=0, offset='nt_st_dn')
        fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, spvo), offset='nt_st_dn')
        sp_d = fb.reg(cx.t('f64'))
        fb.op('Call2', dst=sp_d, fun=land_fn, arg0=0, arg1=spv_e)
        fb.op('JSGte', a=b.call('ent.Entity.getDistTo', te, spv_e), b=sp_d, offset='nt_st_dn')
        fb.op('Bool', dst=is_step, value=True)
    fb.label('nt_st_dn')
    # Hoarded Authority (>= 240) on an affordable neutral Special Region outside active Phase-1 muster / Phase-2 Go:
    # bypass non-EMERG/non-Defense/non-occupying staging claims (<= P_CAPTURE) so +1,800 Hegemony Special Regions convert.
    fb.op('JSLt', a=au, b=b.const('f64', SPEC_NEUT_AU), offset='nt_d3')
    fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', z, fb.dyn(0)), offset='nt_d3')
    awd = fb.get(z, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=awd, offset='nt_d3')
    awf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=awf, src=awd)
    fb.op('JSLt', a=awf, b=b.const('f64', 20), offset='nt_d3')
    bkts = _bk_target(fb, b, cx, 0, 'ret3')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, bkts), offset='ret3')
    cbs = bks.camp_base(fb, b, cx, 0, bkts, 'ret3')
    _camp_phase_fresh(fb, b, cx, 0, cbs, b.field(st, 'time'), 'ret3')
    phvs = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cbs))
    fb.op('JNull', reg=phvs, offset='ret3')
    phs = fb.reg(i32)
    fb.op('SafeCast', dst=phs, src=phvs)
    fb.op('JEq', a=phs, b=one, offset='nt_d3')
    fb.op('JNotEq', a=phs, b=b.const('i32', 2), offset='ret3')
    # Hoarded Authority (>= 250) during PLAN_LEVEL <= 1 OR outside Phase-1/2 (Phase 0/3), or >= 300 outside Phase-2 Go:
    # bypass non-EMERG/non-Defense/non-occupying disrupt/staging/footcap claims (<= P_CAPTURE) so neutral Annexes convert.
    fb.label('nt_d3')
    fb.op('JSLt', a=au, b=b.const('f64', DISRUPT_NEUT_AU), offset='nt_hops')
    plv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(0))
    fb.op('JNull', reg=plv, offset='nt_d3_db')
    pli = fb.reg(i32)
    fb.op('SafeCast', dst=pli, src=plv)
    fb.op('JSLte', a=pli, b=one, offset='nt_d3_db')
    bkt3 = _bk_target(fb, b, cx, 0, 'nt_d3_db')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, bkt3), offset='nt_d3_db')
    cb3 = bks.camp_base(fb, b, cx, 0, bkt3, 'nt_d3_db')
    _camp_phase_fresh(fb, b, cx, 0, cb3, b.field(st, 'time'), 'nt_d3_db')
    phv3 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cb3))
    fb.op('JNull', reg=phv3, offset='nt_d3_db')
    ph3 = fb.reg(i32)
    fb.op('SafeCast', dst=ph3, src=phv3)
    fb.op('JEq', a=ph3, b=b.const('i32', 2), offset='nt_hops')
    fb.op('JNotEq', a=ph3, b=one, offset='nt_d3_db')
    fb.op('JSLt', a=au, b=b.const('f64', EXPAND_SURPLUS_AU), offset='nt_hops')
    fb.label('nt_d3_db')
    fb.op('JEq', a=hops, b=one, offset='ret3')
    fb.op('JTrue', cond=is_step, offset='ret3')
    fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', z, fb.dyn(0)), offset='nt_d3_c')
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', z), offset='ret3')
    fb.label('nt_d3_c')
    fb.op('JSLt', a=avail_fl, b=cost, offset='nt_hops')
    fb.label('ret3')
    fb.op('Mov', dst=res, src=b.const('i32', 3))
    fb.op('JAlways', offset='end')
    fb.label('nt_hops')
    fb.op('JEq', a=hops, b=one, offset='nt_qual')
    fb.op('JTrue', cond=is_step, offset='nt_qual')
    fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', z, fb.dyn(0)), offset='nt_gen')
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', z), offset='nt_qual')
    # General neutral village (non-1-hop, non-Spice, non-stepping-stone): require surplus/near-cap Authority & full cushion
    fb.label('nt_gen')
    fb.op('JSLt', a=au, b=b.const('f64', EXPAND_SURPLUS_AU), offset='end')
    fb.op('JSLt', a=avail_fl, b=cost, offset='end')
    fb.label('nt_qual')
    bkt = _bk_target(fb, b, cx, 0, 'ret1')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, bkt), offset='ret1')  # nowar: allow
    cb = bks.camp_base(fb, b, cx, 0, bkt, 'ret1')
    _camp_phase_fresh(fb, b, cx, 0, cb, b.field(st, 'time'), 'ret1')
    phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cb))
    fb.op('JNull', reg=phv, offset='ret1')
    ph = fb.reg(i32)
    fb.op('SafeCast', dst=ph, src=phv)
    fb.op('JEq', a=ph, b=zi, offset='ret1')  # Phase 0: allow
    fb.op('JEq', a=ph, b=b.const('i32', 2), offset='end')  # Phase 2 active base assault: keep campaign armies
    fb.op('JSLt', a=au, b=b.const('f64', SURPLUS_AU_EXEMPT), offset='end')  # Phase 1/3: require surplus Authority
    fb.label('ret1')
    fb.op('Mov', dst=res, src=one)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_siege_exempt_fid'] = fid
    return fid


def build_disc_rally_exempt(cx):
    """aimod_disc_exempt(fac: ent.Faction) -> i32:
    Whether a World Discovery pick (`checkWorldEvents`, `tag='discovery'`) for `fac` may borrow idle staged armies
    on non-hostile ground (never `EMERG_P`, `march_member` / `P_RAZE`, `CAPTURE_TARGET`, `P_MAINBASE`, `P_CONTEST`,
    `P_CAPTURE`, `P_DEFENSE`, `P_SIEGE`, `P_CHASE`, or `P_HEAL`):
    - `0`: active home defense rally (`rly`) or active own-base siege (`own_base_siege`) -> no exemption;
    - `1`: active Phase-2 base assault (`ph == 2`), OR the faction already has an active `DISCOVERY` order -> only
           `STAGE_HOLD_P` (20, `gfar` excluded armies) may grab a Discovery; all `P_RALLY` / `P_RAZE` campaign armies
           stay untouched (caps `P_RALLY` borrowing to at most 1 idle non-hostile unit at a time);
    - `2`: outside Phase-2 Go (peace / no campaign / Phase 0 / 1 / 3) with no active `DISCOVERY` order -> allow
           borrowing 1 idle non-hostile `P_RALLY` (without `CAPTURE_TARGET`) or `STAGE_HOLD_P` unit for a safe nearby
           Discovery."""
    fid = cx.__dict__.get('_disc_exempt_fid')
    if fid is not None:
        return fid
    i32 = cx.t('i32')
    fb = FB(cx, [cx.t('ent.Faction')], i32)
    b = B(fb)
    res = fb.reg(i32)
    fb.op('Mov', dst=res, src=b.const('i32', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(0)), offset='end')
    if getattr(cx, 'helpers', None) and 'threat' in cx.helpers and 'forecast' in cx.helpers:
        bks.own_base_siege(fb, b, cx, 0, 'end')
    bkt = _bk_target(fb, b, cx, 0, 'ret2')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, bkt), offset='ret2')
    cb = bks.camp_base(fb, b, cx, 0, bkt, 'ret2')
    _camp_phase_fresh(fb, b, cx, 0, cb, b.field(st, 'time'), 'ret2')
    phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cb))
    fb.op('JNull', reg=phv, offset='ret2')
    ph = fb.reg(i32)
    fb.op('SafeCast', dst=ph, src=phv)
    fb.op('JNotEq', a=ph, b=b.const('i32', 2), offset='ret2')
    fb.op('Mov', dst=res, src=b.const('i32', 1))  # Phase 2 Go: STAGE_HOLD_P (gfar) only
    fb.op('JAlways', offset='end')
    fb.label('ret2')
    # Allow borrowing at most 1 idle non-hostile P_RALLY unit at a time (0-day cooldown must not scatter staging)
    ctl = b.field(0, 'aiController')
    fb.op('JNull', reg=ctl, offset='ret2_ok')
    aio = b.field(ctl, 'aiOrders')
    fb.op('JNull', reg=aio, offset='ret2_ok')
    ords = b.field(aio, 'orders')
    fb.op('JNull', reg=ords, offset='ret2_ok')
    oi, oix = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=oi, src=b.field(ords, 'length'))
    b.loop_head('dord')
    fb.op('JSLte', a=oi, b=b.const('i32', 0), offset='ret2_ok')
    fb.op('Sub', dst=oi, a=oi, b=b.const('i32', 1))
    oo = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, oi), 'logic.ai.AIOrder', 'dord')
    fb.op('EnumIndex', dst=oix, value=b.field(oo, 'type'))
    fb.op('JNotEq', a=oix, b=b.const('i32', DISCOVERY), offset='dord')
    fb.op('Mov', dst=res, src=b.const('i32', 1))  # already running a Discovery: STAGE_HOLD_P only
    fb.op('JAlways', offset='end')
    fb.label('ret2_ok')
    fb.op('Mov', dst=res, src=b.const('i32', 2))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_disc_exempt_fid'] = fid
    return fid


def _emerg_set(fb, b, cx, army, owner, span):
    """An emergency owner takes `army` for `span` s (f64 register; `owner` an EMERG_* int): the army's other commanders
    (vanilla micro, _skip_striking rules, strike's march, every claim / pick) leave it alone until then or `_emerg_clear`.
    One record for every owner: a hold written again replaces the earlier one."""
    until = fb.reg(cx.t('f64'))
    fb.op('Add', dst=until, a=b.field(_state(fb, b, cx), 'time'), b=span)
    ov = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ov, src=b.const('f64', owner))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, EMERG_UNTIL), fb.dyn(army), fb.dyn(until))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, EMERG_BY), fb.dyn(army), fb.dyn(ov))


def _emerg_clear(fb, b, cx, army, owner):
    """Release only this owner's hold. Tracking may outlive it and overlap a new evacuation."""
    done = _uid('emclear')
    current = _map_val(fb, b, cx, _global_map(fb, b, cx, EMERG_BY), army, done)
    fb.op('JNotEq', a=current, b=b.const('f64', owner), offset=done)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, EMERG_UNTIL), fb.dyn(army))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, EMERG_BY), fb.dyn(army))
    fb.label(done)


def _emerg_held(fb, b, cx, army, ok, end, not_owner=None):
    """The one reader of the emergency record: set bool `ok` and fall through when `army` is held by an emergency owner
    (now before its hold's end); jump to `end` otherwise. not_owner (an EMERG_* int): a hold of that owner doesn't count
    (the owner asking about its own army)."""
    u = _uid('emh')
    uv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, EMERG_UNTIL), fb.dyn(army))
    fb.op('JNull', reg=uv, offset=end)
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=uv)
    fb.op('JSGte', a=b.field(_state(fb, b, cx), 'time'), b=q, offset=end)
    if not_owner is not None:
        bv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, EMERG_BY), fb.dyn(army))
        fb.op('JNull', reg=bv, offset=u)
        fb.op('SafeCast', dst=q, src=bv)
        fb.op('JEq', a=q, b=b.const('f64', not_owner), offset=end)
        fb.label(u)
    fb.op('Bool', dst=ok, value=True)


def assassination_detected(fb, b, cx, fac, dst):
    """Set bool register `dst` to True iff `fac` has an active detected enemy assassination
    (`fac.stateData.assassinationDetected.array.length > 0`), else False."""
    u = _uid('adet')
    fb.op('Bool', dst=dst, value=False)
    fb.op('JNull', reg=fac, offset=u + 'd')
    sd = b.field(fac, 'stateData')
    fb.op('JNull', reg=sd, offset=u + 'd')
    ad = b.field(sd, 'assassinationDetected')
    fb.op('JNull', reg=ad, offset=u + 'd')
    arr = b.cast(b.field(ad, 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=u + 'd')
    fb.op('JSLte', a=b.field(arr, 'length'), b=b.const('i32', 0), offset=u + 'd')
    fb.op('Bool', dst=dst, value=True)
    fb.label(u + 'd')


def release_campaign_claim(fb, b, cx, helpers, army, why='investigate'):
    """Cleanly release any `bkcamp` campaign claim/march membership on `army` when borrowed by a survival task
    such as `Investigate` (clears `MARCH_GO`/`MARCH_BASE`, `tkp`, `tkt`, `CLAIMED`, `CAPTURE_TARGET`, `SENT`)."""
    bks.march_release(fb, b, cx, helpers, army, 'loss', why)
    ad = fb.dyn(army)
    for key in ('tkp', 'tkt', bks.CLAIMED, bks.CAPTURE_TARGET, bks.SENT):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, key), ad)


def _claimed(fb, b, cx, a, prio, t, held, free, *, siege_exempt=None, disc_exempt=None, inv_exempt=None):
    """Jump to `held` if army a is held by an emergency owner (_emerg_held), is a protected marcher (bkstate `march_member`) and
    prio is under P_RAZE, holds a live claim above register prio at time t, or an equal one owned by a mission (map
    bkstate.CAPTURE_TARGET: a tie keeps the incumbent), else to `free`. When `siege_exempt` is provided (from `_pick_filter`
    `tag='siege'`) or called from `fieldable.build_field` (`(Faction, Entity, f64, String)`), a live `P_RALLY` claim yields to
    1-hop home-ring reclaims (`ex == 2`, even with `CAPTURE_TARGET`) and qualifying neutral expansion (`ex == 1`, without
    `CAPTURE_TARGET`). When `disc_exempt` is provided (from `_pick_filter` `tag='discovery'`), idle staged armies on
    non-hostile ground (`STAGE_HOLD_P` when `disc_exempt >= 1`, plain `P_RALLY` without `CAPTURE_TARGET` when
    `disc_exempt == 2`) yield to vanilla's single-army Discovery pick. When `inv_exempt` is True (or a True bool register),
    `Investigate` under an active detected assassination bypasses `bkcamp` claims (`P_RALLY`, `P_CAPTURE`, `P_RAZE`,
    `MARCH_GO`) while still respecting `EMERG_P`, `P_MAINBASE`, and `P_CONTEST`."""
    u = _uid('cl')
    cp, ct = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cp, src=b.const('f64', EMERG_P))  # an emergency owner's hold outranks every claim and ask
    eh = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=eh, value=False)
    _emerg_held(fb, b, cx, a, eh, u + 'ne')
    fb.op('JAlways', offset=held)
    fb.label(u + 'ne')
    # a protected marcher (bkstate `march_member`: admitted to its faction's march on the exact base, in the base's current go)
    # holds at the assault's priority whatever its claim stamp says: the record is the marcher, the claim only its renewal. It
    # keeps every ask under P_RAZE off it (hunts, defense picks, joins, rally, the power forecast's mission test); the main
    # base's P_MAINBASE and an emergency owner still outrank it, and an ask at P_RAZE ties to free (its own renewal)
    if inv_exempt is not True:
        if inv_exempt is not None:
            fb.op('JTrue', cond=inv_exempt, offset=u + 'nmem')
        bks.march_member(fb, b, cx, a, u + 'mem', u + 'nmem')
        fb.label(u + 'mem')
        fb.op('Mov', dst=cp, src=b.const('f64', P_RAZE))  # what the `claimx` row reports as the held priority
        fb.op('JSGt', a=cp, b=prio, offset=held)
        fb.label(u + 'nmem')
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkp'), fb.dyn(a))
    fb.op('JNull', reg=pv, offset=free)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkt'), fb.dyn(a))
    fb.op('JNull', reg=tv, offset=free)
    fb.op('SafeCast', dst=cp, src=pv)
    fb.op('SafeCast', dst=ct, src=tv)
    fb.op('Sub', dst=ct, a=t, b=ct)
    fb.op('JSGt', a=ct, b=b.const('f64', CLAIM_TTL), offset=free)
    # Siege rally/disrupt exemption: ex == 3 (hoarded-Au neutral Special Region outside Phase 1/2, or neutral Annex
    # at PLAN_LEVEL <= 1) bypasses non-Defense, non-occupying claims <= P_CAPTURE; ex == 1/2 (neutral expansion /
    # 1-hop home-ring reclaim) applies only to P_RALLY.
    is_field = (siege_exempt is None and fb._nargs == 4
                and fb.regs[:4] == [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64'), cx.t('String')])
    if siege_exempt is not None or is_field:
        fb.op('JSLte', a=cp, b=prio, offset=u + 'nex')
        fb.op('JSGt', a=cp, b=b.const('f64', P_CAPTURE), offset=u + 'nex')
        fb.op('JEq', a=cp, b=b.const('f64', P_DEFENSE), offset=u + 'nex')
        if siege_exempt is not None:
            ex = siege_exempt
        else:
            ex = fb.reg(cx.t('i32'))
            fb.op('Call3', dst=ex, fun=build_siege_rally_exempt(cx), arg0=0, arg1=1, arg2=3)
        fb.op('JSLte', a=ex, b=b.const('i32', 0), offset=u + 'nex')
        fb.op('JNotEq', a=ex, b=b.const('i32', 3), offset=u + 'ex12')
        fb.op('JNotNull', reg=b.field(a, 'occupiedStructure'), offset=u + 'nex')
        fb.op('JAlways', offset=free)
        fb.label(u + 'ex12')
        fb.op('JNotEq', a=cp, b=b.const('f64', P_RALLY), offset=u + 'nex')
        fb.op('JEq', a=ex, b=b.const('i32', 2), offset=free)
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAPTURE_TARGET), fb.dyn(a)),
              offset=free)
        fb.label(u + 'nex')
    if disc_exempt is not None:
        # World Discovery exemption: non-hostile staged armies (`STAGE_HOLD_P` at dex >= 1, plain `P_RALLY` without
        # `CAPTURE_TARGET` at dex == 2) yield to vanilla's single-army Discovery pick.
        fb.op('JSLte', a=disc_exempt, b=b.const('i32', 0), offset=u + 'ndex')
        fb.op('JEq', a=cp, b=b.const('f64', STAGE_HOLD_P), offset=u + 'dchk')
        fb.op('JNotEq', a=disc_exempt, b=b.const('i32', 2), offset=u + 'ndex')
        fb.op('JNotEq', a=cp, b=b.const('f64', P_RALLY), offset=u + 'ndex')
        fb.label(u + 'dchk')
        fb.op('JTrue', cond=b.call('ent.Army.isInHostileZone', a), offset=u + 'ndex')
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAPTURE_TARGET), fb.dyn(a)),
              offset=free)
        fb.label(u + 'ndex')
    if inv_exempt is not None:
        if inv_exempt is not True:
            fb.op('JFalse', cond=inv_exempt, offset=u + 'niex')
        fb.op('JSGte', a=cp, b=b.const('f64', P_MAINBASE), offset=held)
        fb.op('JEq', a=cp, b=b.const('f64', P_RAZE), offset=free)
        fb.op('JEq', a=cp, b=b.const('f64', P_CAPTURE), offset=free)
        fb.op('JEq', a=cp, b=b.const('f64', P_RALLY), offset=free)
        if inv_exempt is not True:
            fb.label(u + 'niex')
    fb.op('JSGt', a=cp, b=prio, offset=held)
    fb.op('JNotEq', a=cp, b=prio, offset=free)
    owner = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAPTURE_TARGET), fb.dyn(a))
    fb.op('JNotNull', reg=owner, offset=held)
    fb.op('JAlways', offset=free)
    return cp


def _read_bk_target(fb, b, cx, fac, map_key, no):
    """Read a victory target faction from `map_key` when `fac`'s `PLAN_LEVEL` is >= 1 and the target is non-null and not
    `fac`, else jump to `no`."""
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset=no)
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JSLt', a=li, b=b.const('i32', 1), offset=no)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, map_key), fb.dyn(fac))
    fb.op('JNull', reg=tv, offset=no)
    ld = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=ld, src=b.cast(tv, 'ent.Faction'))
    fb.op('JNull', reg=ld, offset=no)
    fb.op('JEq', a=ld, b=fac, offset=no)
    return ld


def _bk_target(fb, b, cx, fac, no):
    """The faction's own campaign target (docs/AI-POLICY.md "Campaign target"): the enemy faction register when fac's level is
    >= 1 (disrupt / intervene), else jump to `no`. The target is fac's victory decision (rules/victory.py: map `vtgt`
    faction -> the leader its response is about), never a State-wide reading, so another faction's decision cannot move
    it. A deny, accelerate or lead response is level 0, so a label alone never makes the leader a target. Map `bkv`
    faction -> level (the projection of the response). The exact base is bkstate.camp_base (map `bcb`)."""
    return _read_bk_target(fb, b, cx, fac, bks.V_TGT, no)


def _bk_target2(fb, b, cx, fac, no):
    """The faction's SECOND racer (map `vtg2`, rules/victory.py; docs/AI-POLICY.md "Two racers"): the other racer that is not our
    `_bk_target`, while our level is >= 1; else jump to `no`. A war / village-denial target only: the base campaign never reads it."""
    return _read_bk_target(fb, b, cx, fac, bks.V_TGT2, no)


def _at_rally_point(fb, b, cx, army, point, now, arrived):
    """Use the same gathering area for dispatch, local power and Defense selection."""
    away = _uid('rly_away')
    fb.op('JNull', reg=point, offset=away)
    distance = b.call('ent.Entity.getDistTo', army, point)
    radius = fb.reg(cx.t('f64'))
    fb.op('Add', dst=radius, a=b.call('ent.Entity.get_radius', point), b=b.const('f64', RALLY_AT))
    fb.op('JSLte', a=distance, b=radius, offset=arrived)
    # A recent successful trip to this point can finish just outside the arrival radius.
    fb.op('Add', dst=radius, a=radius, b=b.const('f64', RALLY_AT_HYST))
    fb.op('JSGt', a=distance, b=radius, offset=away)
    dest = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rallydest'), fb.dyn(army))
    fb.op('JNotEq', a=dest, b=fb.dyn(point), offset=away)
    age = _age(fb, b, cx, _global_map(fb, b, cx, 'rallymv'), army, now, away)
    fb.op('JSLte', a=age, b=b.const('f64', RALLY_HYST_T), offset=arrived)
    fb.label(away)


def _rallying(fb, b, cx, a, t, yes, no):
    """Jump to `yes` if army a holds a live rally claim (P_RALLY: walking to a rally point) at time t, else to `no`. A protected
    marcher (bkstate `march_member`) never reads as rallying."""
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkp'), fb.dyn(a))
    fb.op('JNull', reg=pv, offset=no)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkt'), fb.dyn(a))
    fb.op('JNull', reg=tv, offset=no)
    cp, ct = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cp, src=pv)
    fb.op('SafeCast', dst=ct, src=tv)
    fb.op('Sub', dst=ct, a=t, b=ct)
    fb.op('JSGt', a=ct, b=b.const('f64', CLAIM_TTL), offset=no)
    fb.op('JNotEq', a=cp, b=b.const('f64', P_RALLY), offset=no)
    im = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=im, fun=build_in_military_order(cx), arg0=a)
    fb.op('JTrue', cond=im, offset=no)  # an army already picked into a live MILITARY order is not rallying
    # a marcher's claim is the assault's, never a rally walk (its first pass is claimed at P_RALLY before the send is accepted)
    bks.march_member(fb, b, cx, a, no, yes)


def _capture_record(fb, b, cx, a, yes):
    """Jump to `yes` when army a is a running capture's member (map bkstate.CAPTURE_TARGET: the muster's record, ended by `ownrel` or a
    refused claim), else fall through. Its claim is P_RALLY like a rally walker's, but it is the capture's pack, not a gatherer: a rule
    that takes rally walkers for its own task (the hunt's contest) must not take it (match 153731: Atreides' contest of its own Sadram, V 0,
    took 5 of the 13 armies of the Eyno foothold capture at g6010; the power test then failed, `footx` why 5, and the capture never ran)."""
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAPTURE_TARGET), fb.dyn(a)), offset=yes)


def _campaign_owned(fb, b, cx, a, t, yes, no):
    """Jump to `yes` if army a belongs to the base-kill campaign at time t, else to `no`: the campaign claimed it (map
    bkstate.CLAIMED: muster, ring march, strike, direct raze; each pass renews it every BC_T s) within CLAIM_TTL s. The one
    definition of "a ring / raze army is the campaign's until its go ends": a rule that moves armies on its own account
    (rally, vanilla micro's Reposition, the fight retreat's Resupply) reads this instead of adding its own exception."""
    cv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CLAIMED), fb.dyn(a))
    fb.op('JNull', reg=cv, offset=no)
    ct = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ct, src=cv)
    fb.op('Sub', dst=ct, a=t, b=ct)
    fb.op('JSGt', a=ct, b=b.const('f64', CLAIM_TTL), offset=no)
    fb.op('JAlways', offset=yes)


def _pick_filter(fb, b, cx, helpers, res, ask, tag, keep_lbl):
    """In a pick wrapper: remove from array register `res` every army held above `ask` (an f64 register); log
    `claimx`. Jumps to keep_lbl when done."""
    u = _uid('pf')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    sex = None
    dex = None
    rb_blk = None
    p1_blk = None
    ask_use = ask
    if tag == 'siege':
        # Compute 1-hop home-ring / Spice / surplus-Au siege rally exemption once per getUnits call (Annex qprio=3 and
        # Liberate/Pillage qprio=1 -> blocked from stealing non-spare campaign-owned armies during active PLAN_LEVEL >= 2
        # Phase 1 Muster / Phase 2 Go, except Annex on our own FOOT_ANNEX foothold village; otherwise Annex -> 1/2/3 and
        # Liberate -> 2 on enemy 1-hop village; Dismantle/PillageSietch qprio=2 -> block campaign-reserved armies during
        # active PLAN_LEVEL >= 2 in ANY phase including Phase 3 Regroup; Raze qprio=4 -> 0).
        sex = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=sex, src=b.const('i32', 0))
        rb_blk = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=rb_blk, value=False)
        p1_blk = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=p1_blk, value=False)
        ask_use = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=ask_use, src=ask)
        qfac = b.field(b.field(0, 'controller'), 'owner')
        fb.op('JNull', reg=qfac, offset=u + 'sx')
        qpr = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=qpr, src=b.const('i32', 0))
        qpv, _ = _vfield(fb, b, 1, 'priority')
        if fb.regs[qpv] == cx.t('i32'):
            fb.op('Mov', dst=qpr, src=qpv)
        else:
            fb.op('JNull', reg=qpv, offset=u + 'qp')
            fb.op('SafeCast', dst=qpr, src=fb.dyn(qpv))
            fb.label(u + 'qp')
        qne = fb.reg(cx.t('ent.Entity'))
        fb.op('Null', dst=qne)
        qk = fb.reg(cx.t('String'))
        fb.op('JEq', a=qpr, b=b.const('i32', 3), offset=u + 'q13')
        fb.op('JNotEq', a=qpr, b=b.const('i32', 1), offset=u + 'q2')
        fb.label(u + 'q13')
        # During an active PLAN_LEVEL >= 2 Phase-1 Muster or Phase-2 Go, block vanilla Liberate/Pillage (qprio=1) and
        # non-foothold Annex (qprio=3, acbs != FOOT_ANNEX) from bypassing P_RALLY or stealing non-spare campaign-owned
        # armies (SPARE_ARMY / REL_ARMY remain eligible; Annex on our own FOOT_ANNEX stays allowed).
        bks.plan_level_below(fb, b, cx, qfac, 2, u + 'qex')
        q1_bkt = _bk_target(fb, b, cx, qfac, u + 'qex')
        q1_st = _state(fb, b, cx)
        fb.op('JNull', reg=q1_st, offset=u + 'qex')
        fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', q1_st, qfac, q1_bkt), offset=u + 'qex')
        q1_cb = bks.camp_base(fb, b, cx, qfac, q1_bkt, u + 'qex')
        fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', b.cast(q1_cb, 'ent.Structure')), offset=u + 'qex')
        _camp_phase_fresh(fb, b, cx, qfac, q1_cb, t, u + 'qex')
        q1_phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(q1_cb))
        fb.op('JNull', reg=q1_phv, offset=u + 'qex')
        q1_ph = fb.reg(cx.t('i32'))
        fb.op('SafeCast', dst=q1_ph, src=q1_phv)
        fb.op('JSLt', a=q1_ph, b=b.const('i32', 1), offset=u + 'qex')
        fb.op('JSGt', a=q1_ph, b=b.const('i32', 2), offset=u + 'qex')
        fb.op('JNotEq', a=qpr, b=b.const('i32', 3), offset=u + 'qblk')
        q3_fa = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(qfac))
        fb.op('JNull', reg=q3_fa, offset=u + 'qblk')
        fb.op('JEq', a=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acbs'), fb.dyn(qfac)),
              b=q3_fa, offset=u + 'qex')
        fb.label(u + 'qblk')
        fb.op('Bool', dst=p1_blk, value=True)
        fb.op('JAlways', offset=u + 'sx')
        fb.label(u + 'qex')
        fb.op('Mov', dst=qk, src=fb.string('Liberate'))
        fb.op('JNotEq', a=qpr, b=b.const('i32', 3), offset=u + 'qcall')
        fb.op('Mov', dst=qk, src=fb.string('Annex'))
        fb.label(u + 'qcall')
        fb.op('Call3', dst=sex, fun=build_siege_rally_exempt(cx), arg0=qfac, arg1=qne, arg2=qk)
        fb.op('JAlways', offset=u + 'sx')
        fb.label(u + 'q2')
        fb.op('JNotEq', a=qpr, b=b.const('i32', 2), offset=u + 'sx')
        bks.plan_level_below(fb, b, cx, qfac, 2, u + 'sx')
        fb.op('Bool', dst=rb_blk, value=True)
        fb.op('Mov', dst=ask_use, src=b.const('f64', STAGE_HOLD_P - 1.0))
        fb.label(u + 'sx')
    elif tag == 'discovery':
        # Compute World Discovery rally exemption once per getUnits call (0 = rly/own_base_siege, 1 = Phase 2 Go gfar
        # only, 2 = plain P_RALLY without CAPTURE_TARGET + STAGE_HOLD_P on non-hostile ground).
        dex = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=dex, src=b.const('i32', 0))
        dfac = b.field(b.field(0, 'controller'), 'owner')
        fb.op('JNull', reg=dfac, offset=u + 'dx')
        fb.op('Call1', dst=dex, fun=build_disc_rally_exempt(cx), arg0=dfac)
        fb.label(u + 'dx')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.field(res, 'length'))
    b.loop_head(u)
    fb.op('JSLte', a=i, b=b.const('i32', 0), offset=keep_lbl)
    fb.op('Sub', dst=i, a=i, b=b.const('i32', 1))
    a = b.as_a(b.call('hl.types.ArrayObj.getDyn', res, i), 'ent.Army', u)
    if tag not in ('SendAssassin', 'assassin'):
        # Never draft pre-trained / idle Assassins into combat, discovery, or patrol orders.
        _has_trait(fb, b, cx, a, 'Assassin_Trait', u + 'as')
        akd = b.field(a, 'kind')
        fb.op('JNull', reg=akd, offset=u + 'na')
        azi = b.const('i32', 0)
        for nm in ('Assassin', 'Assassin_Resolution', 'Assassin_Conquest'):
            fb.op('JEq', a=b.call('String.__compare', akd, fb.dyn(fb.string(nm))), b=azi, offset=u + 'as')
        fb.op('JAlways', offset=u + 'na')
        fb.label(u + 'as')
        b.call('hl.types.ArrayObj.remove', res, fb.dyn(a))
        fb.op('JAlways', offset=u)
        fb.label(u + 'na')
    if rb_blk is not None:
        # During active PLAN_LEVEL >= 2 (any phase, including Phase 3 Regroup), prevent Dismantle / PillageSietch
        # (qprio=2) from claiming campaign-owned, spare, or kit-wait-released armies.
        fb.op('JFalse', cond=rb_blk, offset=u + 'nrb')
        _campaign_owned(fb, b, cx, a, t, u + 'rbh', u + 'rb1')
        fb.label(u + 'rb1')
        rba = _age(fb, b, cx, _global_map(fb, b, cx, bks.SPARE_ARMY), a, t, u + 'rb2')
        fb.op('JSLte', a=rba, b=b.const('f64', CLAIM_TTL), offset=u + 'rbh')
        fb.label(u + 'rb2')
        rba2 = _age(fb, b, cx, _global_map(fb, b, cx, bks.REL_ARMY), a, t, u + 'nrb')
        fb.op('JSLte', a=rba2, b=b.const('f64', CLAIM_TTL), offset=u + 'rbh')
        fb.op('JAlways', offset=u + 'nrb')
        fb.label(u + 'rbh')
        b.call('hl.types.ArrayObj.remove', res, fb.dyn(a))
        fb.op('JAlways', offset=u)
        fb.label(u + 'nrb')
    if p1_blk is not None:
        # During active PLAN_LEVEL >= 2 Phase-1 Muster / Phase-2 Go, prevent vanilla Liberate/Pillage (qprio=1) and
        # non-foothold Annex (qprio=3) from pulling non-spare campaign-owned armies; SPARE_ARMY and REL_ARMY stay eligible.
        fb.op('JFalse', cond=p1_blk, offset=u + 'np1')
        _campaign_owned(fb, b, cx, a, t, u + 'p1c', u + 'np1')
        fb.label(u + 'p1c')
        p1a = _age(fb, b, cx, _global_map(fb, b, cx, bks.SPARE_ARMY), a, t, u + 'p1r')
        fb.op('JSLte', a=p1a, b=b.const('f64', CLAIM_TTL), offset=u + 'np1')
        fb.label(u + 'p1r')
        p1a2 = _age(fb, b, cx, _global_map(fb, b, cx, bks.REL_ARMY), a, t, u + 'p1h')
        fb.op('JSLte', a=p1a2, b=b.const('f64', CLAIM_TTL), offset=u + 'np1')
        fb.label(u + 'p1h')
        b.call('hl.types.ArrayObj.remove', res, fb.dyn(a))
        fb.op('JAlways', offset=u)
        fb.label(u + 'np1')
    cp = _claimed(fb, b, cx, a, ask_use, t, u + 'h', u, siege_exempt=sex, disc_exempt=dex)
    fb.label(u + 'h')
    b.call('hl.types.ArrayObj.remove', res, fb.dyn(a))
    _throttle(fb, b, cx, 'claimx', a, 30, u)
    _log_ev(fb, b, cx, helpers, 'claimx', [('f', fb.get(b.call('ent.Entity.get_owner', a), 'kind')), ('a', a),
                                           ('held', cp), ('ask', ask), ('src', tag)])
    fb.op('JAlways', offset=u)
