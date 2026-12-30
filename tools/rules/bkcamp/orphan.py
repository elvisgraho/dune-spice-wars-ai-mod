"""Base-kill campaign helpers: orphaned village occupation sweeper (`_emit_orphan_occ`, `_sweep_orphan_occ`) and
Phase-2 foothold occupation hold (`_emit_fh_occ_hold`)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.occhold import OCCHOLD_LIB_GUARD

ORPHAN_NEAR_AU_RATIO = 0.70  # during intervene:2 (PLAN_LEVEL >= 2), don't Liberate an enemy foothold when au >= 70% of Annex cost
ORPHAN_NEAR_AU_REF = 150.0   # baseline foothold Annex cost (FF_AUTH) for _emit_bait_free_pay pre-dispatch check


def _emit_orphan_occ(cx, helpers, arg_types, new_ids):
    """Orphaned village occupation sweeper emitted as its own HashLink function (called from `muster.py` inside
    `build_bk_campaign`'s trap, adding 0 registers to `build_bk_campaign`). Keep this name non-`build_*` so
    `inject._trap_src()` stays attributed to `bkcamp.build_bk_campaign`.
    Args: `(fac, st, be, ld, vsm, ffv, orders)` -> void.
    When direct `ArmySiege` (`sa=null`, e.g. `footgo`) wins militia on a village after `footcap` already switched `ffv`
    elsewhere (Had-Al'po bug: militia died with `occupationAction == null` and nothing ever started Annex / Liberate /
    Pillage), scan `st.villages` for any living non-`ffv` village not owned by `fac` with `siege.getOccupierFaction()
    == fac`, an occupier in range, no live siege order and no occupation action. Start Annex -> Liberate (if enemy-owned) -> Pillage
    (skipping Pillage on a leader village during a village strike `vsm`), logging `footann` / `footalt`."""
    from rules.bkcamp.capkeep import siege_order_on
    from rules.bkcamp.shared import BC_FOOT_NEAR

    fb = FB(cx, arg_types, cx.t('void'))
    b = B(fb)
    fac, st, be, ld, vsm, ffv, orders = range(7)
    void = fb.reg(cx.t('void'))
    fb.op('JNull', reg=fac, offset='oo_d')
    fb.op('JNull', reg=st, offset='oo_d')
    vils = b.field(st, 'villages')
    fb.op('JNull', reg=vils, offset='oo_d')
    ffsoa = cx.fn('ent.comp.SiegeComponent.startOccupationAction')
    ffsat = [a_.value for a_ in cx.code.types[ffsoa.type.value].definition.args]
    fffr = fb.reg(ffsat[3])
    fb.op('Null', dst=fffr)
    ffer = fb.reg(cx.code.types[ffsoa.type.value].definition.ret.value)
    sa = fb.reg(cx.t('String'))
    fb.op('Null', dst=sa)
    no_b, ok_b = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=no_b, value=False)
    fb.op('Bool', dst=ok_b, value=True)
    ove = fb.reg(cx.t('ent.Entity'))
    fcm = _global_map(fb, b, cx, bks.FOOT_CLAIM)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('oo_l')
    fb.op('JSGte', a=k, b=b.field(vils, 'length'), offset='oo_d')
    ovs = b.cast(b.call('hl.types.ArrayObj.getDyn', vils, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=ovs, offset='oo_l')
    fb.op('Mov', dst=ove, src=ovs)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ove), offset='oo_l')
    fb.op('JEq', a=ove, b=ffv, offset='oo_l')  # ffv was just handled above ff_d
    own = b.call('ent.Entity.get_owner', ove)
    fb.op('JEq', a=own, b=fac, offset='oo_l')
    sg = b.field(ovs, 'siege')
    fb.op('JNull', reg=sg, offset='oo_l')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset='oo_l')
    fb.op('JNotNull', reg=b.field(sg, 'occupationAction'), offset='oo_l')
    # A live order can be between conquest and payment. Its next action belongs to that order
    # (20261221-122017, Had-Al'po: the sweep started Pillage under Annex order 66895).
    siege_order_on(fb, b, cx, orders, ovs, 'oo_l', helpers=helpers, new_ids=new_ids)
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.hasOccupierInRange', sg), offset='oo_l')
    # Guard footann: only Annex if neutral, owned by current target `ld`, or within BC_FOOT_NEAR of current `camp_base` `be`.
    lv_i = fb.reg(cx.t('i32'))
    au_c, cost_c, au_bar = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=lv_i, src=b.const('i32', 0))
    fb.op('Mov', dst=au_c, src=b.const('f64', 0))
    fb.op('Mov', dst=cost_c, src=b.const('f64', 0))
    fb.op('JNull', reg=own, offset='oo_ann')
    # Read PLAN_LEVEL + Authority/cost once for enemy villages:
    # - During disrupt (PLAN_LEVEL == 1), skip unaffordable Annex and Liberate immediately (0 Authority).
    # - During intervene (PLAN_LEVEL >= 2), if Annex fails but au >= 0.70 * cost, hold instead of Liberating.
    lv_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=lv_v, offset='oo_auok')
    fb.op('SafeCast', dst=lv_i, src=lv_v)
    fb.op('Mov', dst=au_c, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    f_ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=f_ctl, offset='oo_auc')
    fb.op('Mov', dst=au_c, src=_annex_authority(fb, b, f_ctl))
    fb.label('oo_auc')
    fb.op('Mov', dst=cost_c, src=_annex_cost(fb, b, cx, ovs, fac))
    fb.op('JNotEq', a=lv_i, b=b.const('i32', 1), offset='oo_auok')
    fb.op('JSLt', a=au_c, b=cost_c, offset='oo_lib')
    fb.label('oo_auok')
    fb.op('JEq', a=own, b=ld, offset='oo_ann')
    fb.op('JNull', reg=be, offset='oo_lib')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ove, be), b=b.const('f64', BC_FOOT_NEAR), offset='oo_lib')
    fb.label('oo_ann')
    fb.op('Call4', dst=ffer, fun=ffsoa.findex.value, arg0=sg, arg1=fb.string('Annex'), arg2=fac, arg3=fffr)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footann'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ove), ('r', ffer)])
    fb.op('JNotNull', reg=b.field(sg, 'occupationAction'), offset='oo_l')
    # During intervene:2 (PLAN_LEVEL >= 2), don't throw away a nearly-affordable enemy foothold to Liberate.
    fb.op('JNull', reg=own, offset='oo_lib')
    fb.op('JSLt', a=lv_i, b=b.const('i32', 2), offset='oo_lib')
    fb.op('Mul', dst=au_bar, a=cost_c, b=_ratio(fb, b, ORPHAN_NEAR_AU_RATIO))
    fb.op('JSGte', a=au_c, b=au_bar, offset='oo_l')
    fb.label('oo_lib')
    fb.op('JNull', reg=own, offset='oo_pil')
    fb.op('Mov', dst=sa, src=fb.string('Liberate'))
    fb.op('Call4', dst=ffer, fun=ffsoa.findex.value, arg0=sg, arg1=sa, arg2=fac, arg3=fffr)
    fb.op('JNotNull', reg=b.field(sg, 'occupationAction'), offset='oo_alt')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footalt'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ove), ('sa', sa), ('ok', no_b), ('r', ffer)])
    fb.label('oo_pil')
    # strike pass (`vsm`): never Pillage a leader village (keeps ownership & workshop; Liberate ran above)
    fb.op('JFalse', cond=vsm, offset='oo_pgo')
    fb.op('JEq', a=ove, b=be, offset='oo_l')
    fb.op('JNull', reg=own, offset='oo_pgo')
    fb.op('JEq', a=own, b=ld, offset='oo_l')
    fb.label('oo_pgo')
    fb.op('Mov', dst=sa, src=fb.string('Pillage'))
    fb.op('Call4', dst=ffer, fun=ffsoa.findex.value, arg0=sg, arg1=sa, arg2=fac, arg3=fffr)
    fb.op('JNotNull', reg=b.field(sg, 'occupationAction'), offset='oo_alt')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footalt'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ove), ('sa', sa), ('ok', no_b), ('r', ffer)])
    fb.op('JAlways', offset='oo_l')
    fb.label('oo_alt')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footalt'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ove), ('sa', sa), ('ok', ok_b), ('r', ffer)])
    fcv = b.call('haxe.ds.ObjectMap.get', fcm, fb.dyn(ove))
    fb.op('JNull', reg=fcv, offset='oo_l')
    fb.op('JNotEq', a=b.cast(fcv, 'ent.Faction'), b=fac, offset='oo_l')
    b.call('haxe.ds.ObjectMap.remove', fcm, fb.dyn(ove))
    fb.op('JAlways', offset='oo_l')
    fb.label('oo_d')
    fb.op('Ret', ret=void)
    return fb.build()


def _emit_bait_free_pay(fb, sbait, ffo, ld, pay_lbl):
    """Allow 0-Authority Liberate fallback for enemy villages owned by `ld` when:
    - `sbait` is active, OR
    - `PLAN_LEVEL == 1` (`disrupt:1`: unconditional bypass for `ffo == ld` so `vstrike`/`footgo` never stalls on
      `au < cm` regardless of `bkl` state), OR
    - `ld` is the consensus leader (`bkl[st] == ld`): unconditional at `PLAN_LEVEL < 2` (`capmode`), and gated on
      `au < 0.70 * ORPHAN_NEAR_AU_REF` during `intervene:2` (`PLAN_LEVEL >= 2`, `sbait` False) so the faction waits
      briefly to Annex instead of throwing away its stepping-stone foothold to Liberate.
    Never bypasses Authority cost for neutral stepping stones (`ffo == null`)."""
    u = _uid('bfp')
    fb.op('JNull', reg=ffo, offset=u)
    fb.op('JNotEq', a=ffo, b=ld, offset=u)
    fb.op('JTrue', cond=sbait, offset=pay_lbl)
    b = B(fb)
    cx = fb.cx
    ctrl = b.field(0, 'controller')
    fac = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=fac)
    pl_i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pl_i, src=b.const('i32', -1))
    fb.op('JNull', reg=ctrl, offset=u + 'bkl')
    fb.op('Mov', dst=fac, src=b.field(ctrl, 'owner'))
    fb.op('JNull', reg=fac, offset=u + 'bkl')
    pl_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=pl_v, offset=u + 'bkl')
    fb.op('SafeCast', dst=pl_i, src=pl_v)
    fb.op('JEq', a=pl_i, b=b.const('i32', 1), offset=pay_lbl)
    fb.label(u + 'bkl')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset=u)
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.LEADER), fb.dyn(st))
    fb.op('JNull', reg=lv, offset=u)
    fb.op('JNotEq', a=b.cast(lv, 'ent.Faction'), b=ld, offset=u)
    fb.op('JSLt', a=pl_i, b=b.const('i32', 2), offset=pay_lbl)
    au = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=au, src=_annex_authority(fb, b, ctrl))
    fb.op('JSLt', a=au, b=b.const('f64', ORPHAN_NEAR_AU_RATIO * ORPHAN_NEAR_AU_REF), offset=pay_lbl)
    fb.label(u)


def _sweep_orphan_occ(fb, cx, helpers, fac, st, be, ld, vsm, ffv, orders, new_ids=None, *, void=None):
    """Emit `_emit_orphan_occ` (cached in `helpers`), register it in `new_ids`, and call it (`ffv=None` sweeps all villages)."""
    if ffv is None:
        ffv = fb.reg(cx.t('ent.Entity'))
        fb.op('Null', dst=ffv)
    args = [fac, st, be, ld, vsm, ffv, orders]
    fid = helpers.get('_orphan_occ')
    if fid is None:
        fid = _emit_orphan_occ(cx, helpers, [fb.regs[r] for r in args], new_ids)
        helpers['_orphan_occ'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    dst = fb.reg(cx.t('void')) if void is None else void
    fb.op('CallN', dst=dst, fun=fid, args=args)
    return fid


def _emit_fh_occ_hold(cx, helpers=None, new_ids=None):
    """Standalone HL helper (non-`build_*`, 0 extra regs in `build_bk_campaign`): `(fac, siege) -> bool`.
    Returns True to keep holding Phase 2, False to release:
    - No `occupationAction` yet or `Annex`: True.
    - `Liberate`: True while contested, militia active, fewer than `OCCHOLD_LIB_GUARD` (3) healthy supplied in-range
      occupiers, OR `_build_occ_uncontested(fac, siege.entity)` is False (local/relief threat exceeds
      `OCCHOLD_LOCAL_TH_K * pinned_pw`, matching `occhold`'s local-threat gate so Phase 1 -> 2 does not release into
      an `occhold` pin deadlock). False only when both `>= 3` healthy guards AND uncontested threat gate pass.
    - Anything else (e.g. `Pillage`): False."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.comp.SiegeComponent')], cx.t('bool'))
    b = B(fb)
    fac, siege = 0, 1
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=siege, offset='end')
    fb.op('JNull', reg=b.field(siege, 'occupationAction'), offset='hold')
    kind = b.call('ent.comp.SiegeComponent.getOccupationActionKind', siege)
    fb.op('JNull', reg=kind, offset='end')
    fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='hold')
    fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Liberate'))), b=b.const('i32', 0), offset='end')
    fb.op('JTrue', cond=b.field(siege, 'contested'), offset='hold')
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.hasActiveMilitia', siege), offset='hold')
    occ_apd = b.field(siege, 'occupyingArmies')
    fb.op('JNull', reg=occ_apd, offset='hold')
    occ_raw = b.field(occ_apd, 'array')
    fb.op('JNull', reg=occ_raw, offset='hold')
    occ_arr = b.cast(occ_raw, 'hl.types.ArrayObj')
    fb.op('JNull', reg=occ_arr, offset='hold')
    olen = b.field(occ_arr, 'length')
    fb.op('JSLt', a=olen, b=b.const('i32', OCCHOLD_LIB_GUARD), offset='hold')
    life_min, sup_min = _ratio(fb, b, PICK_LIFE), _ratio(fb, b, DR_HOLD_SUP)
    i, hcnt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    sq = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hcnt, src=b.const('i32', 0))
    a = _army_loop(fb, b, occ_arr, olen, i, 'fhl', 'hold')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', a), b=fac, offset='fhl')
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', siege, a), offset='fhl')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset='fhl')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=life_min, offset='fhl')
    _supply_share(fb, b, cx, a, 'fhl', q=sq)
    fb.op('JSLt', a=sq, b=sup_min, offset='fhl')
    fb.op('Incr', dst=hcnt)
    fb.op('JSGte', a=hcnt, b=b.const('i32', OCCHOLD_LIB_GUARD), offset='chk_th')
    fb.op('JAlways', offset='fhl')
    fb.label('chk_th')
    from rules.bkcamp.capkeep import get_occ_uncontested_fid
    occ_unc = get_occ_uncontested_fid(cx, helpers, new_ids)
    se = b.field(siege, 'entity')
    fb.op('JNull', reg=se, offset='hold')
    ss = b.as_a(se, 'ent.Structure', 'hold')
    unc = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=unc, fun=occ_unc, arg0=fac, arg1=ss)
    fb.op('JFalse', cond=unc, offset='hold')
    fb.op('JAlways', offset='end')
    fb.label('hold')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()
