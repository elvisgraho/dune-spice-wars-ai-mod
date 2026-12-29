"""Filter operation purchases to loadout wants, preserving assassination priorities.

OPS_RESTORE adds wanted operations omitted by vanilla's candidate filter.
"""
import weakref

from rules import bkstate as bks
from rules.bkcamp.shared import BC_DEEP_LOG_D
from rules.common import *  # noqa: F401,F403
from rules.armyclaims import _bk_target
from rules.vgate import gate_site
from rules.opsbrain.designate import kit_due, kit_preparer, land_level
from rules.opsbrain.asnrace import (
    ASN_START_INTEL, ASN_START_SOLARI, ASN_VAL_T, ASN_VAL_TGT, _get_cell_count_fn,
    emit_asn_buy_ok, emit_need, mission_present,
)
from rules.opsbrain.loadouts import OPS_VANILLA, _ops_mission, _wants_for
from rules.opsbrain.slots import _assassination
from rules.solcarry import (
    KIT_SOL_MAP, KIT_SOL_T_MAP, KIT_SOL_TGT_MAP, KIT_SOL_TTL, KIT_SOL_W_MAP, clear_kit_reserve,
)


OPB_CHG = 30  # s: least gap between two `opbuy` rows written for a changed offer
OPB_LOG = 120  # s: `opbuy` (buy candidates after the loadout filter) log period per faction


# Cease Fire's Intel price (data `mission` MCeaseFire cost; the engine quote carries modifiers, this is the data base): the
# reserve Atreides keeps for it. Killplan 20261217-221611: Landsraad 2 opened Cease Fire at 42 Intel, 100-Intel ops had
# eaten the start 1000, it was bought 260 s later (g3600) and the base fell with nothing held.
CF_INTEL = next(q['qty'] for r in game_rows('mission') if r['id'] == 'MCeaseFire' for q in r['cost']
                if q['res'] == 'Intel')
DS_INTEL = next(q['qty'] for r in game_rows('mission') if r['id'] == 'MDefenseSabotage' for q in r['cost']
                if q['res'] == 'Intel')
DS_SOLARI = next(q['qty'] for r in game_rows('mission') if r['id'] == 'MDefenseSabotage' for q in r['cost']
                 if q['res'] == 'Solari')
DS_SOL_INT_MIN = 200.0  # Intel floor to activate the MDefenseSabotage Solari reserve (before buildings drain Solari to 0)
DS_SD_INT_MAX = 250.0   # Intel cap for unconditional Phase-2 MSupplyDrop exemption under MDefenseSabotage reserve (Match #17 Bug #3A)
DS_SD_P2_INT_MAX = 320.0  # Hard Intel cap in active campaign: once >= 320 Intel, hold for MDefenseSabotage instead of spending 100 on MSupplyDrop
DS_SD_P2_ETA_S = 90.0   # s (3 days): allow Phase-2 MSupplyDrop under DS_SD_P2_INT_MAX when MDefenseSabotage takes > 90 s at net Intel prod
DS_KEEP_INT_MIN = 250.0  # Intel floor to keep MDefenseSabotage reserve across brief lvl 2->0 blinks while at war with live leader `bkl` (Match #20 Bug #1a)
DS_BLIP_GRACE_S = 30.0   # s: preserve MDefenseSabotage Intel reserve across transient 1-tick lock/level blips (Match #33 g=6631)
DS_P0_KEEP = 150.0       # Phase-0 capped Intel reserve when MDefenseSabotage is not immediately affordable (keeps tactical ops flowing)
DS_P0_BUY_MIN = 200.0    # Phase-0 Intel floor unlocking tactical ops (MGearSabotage, MInterdictionZone, MEMPBomb, MScavengerTeam, MSupplyDrop)
DS_P0_SAVE_K = 0.50      # Phase-0 striking-range P / D_SHARED floor to hold full MDefenseSabotage Intel reserve
DS_P0_SAVE_ETA = 35.0    # days: Phase-0 leader REAL_ETA ceiling to hold full MDefenseSabotage Intel reserve
DS_FINISH_HP = 0.20      # target mainBase lifeRatio <= 20%: never buy/reserve MDefenseSabotage for a dying base (buy combat ops now)
DS_IMMINENT_ETA = 5.0    # days: when leader REAL_ETA <= 5d, release MDefenseSabotage reserve (too late to save+prep) so combat ops fire now
OPS_SURPLUS_INT = 300.0  # Abundant-Intel floor: when not saving for MDefenseSabotage, also offer MEMPBomb & MScavengerTeam so Intel doesn't hoard at 400+
ASN_UNIT_INTEL = 200.0       # Intel reserve for recruiting an Assassin while actively assassinating with 0 living/queued
ASN_UNIT_INTEL_DISC = 100.0  # ... halved when NegotiationTactics (Nefarious Contacts) is researched
ASN_ACTIVE_INTEL = 150.0     # Intel floor while an active assassination is detected or has <= 2 cells (upkeep + Assassin contingency)
_ASN_COST_CACHE = {}


def _get_asn_cost_fn(cx, new_ids=None):
    """Cached standalone HL helper `(mm, tgt, want_sol) -> f64`: live engine Intel (`want_sol == 0`) or Solari
    (`want_sol != 0`) quote for `Assassination` on `tgt`, falling back to `ASN_START_INTEL` / `ASN_START_SOLARI`."""
    key = id(cx.code)
    entry = _ASN_COST_CACHE.get(key)
    if entry is not None and entry[0]() is cx.code:
        return entry[1]
    i32, f64 = cx.t('i32'), cx.t('f64')
    fb = FB(cx, [cx.t('logic.faction.MissionManager'), cx.t('ent.Faction'), i32], f64)
    b = B(fb)
    res = fb.reg(f64)
    fb.op('Mov', dst=res, src=b.const('f64', ASN_START_INTEL))
    fb.op('JEq', a=2, b=b.const('i32', 0), offset='init_d')
    fb.op('Mov', dst=res, src=b.const('f64', ASN_START_SOLARI))
    fb.label('init_d')
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    avm = b.call('logic.faction.MissionManager.getAvailableMissions', 0)
    fb.op('JNull', reg=avm, offset='end')
    avc = b.call('hl.types.ArrayObj.copy', avm)
    j = fb.reg(i32)
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head('l')
    fb.op('JSGte', a=j, b=b.field(avc, 'length'), offset='end')
    el = b.call('hl.types.ArrayObj.getDyn', avc, j)
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=el, offset='l')
    inf = fb.get(el, 'inf')
    fb.op('JNull', reg=inf, offset='l')
    mid = b.cast(fb.get(inf, 'id'), 'String')
    fb.op('JNull', reg=mid, offset='l')
    fb.op('JNotEq', a=b.call('String.__compare', mid, fb.dyn(fb.string('Assassination'))), b=b.const('i32', 0),
          offset='l')
    tf = b.cast(fb.get(el, 'targetFaction'), 'ent.Faction')
    fb.op('JNotEq', a=tf, b=1, offset='l')
    cq = b.call('logic.faction.MissionManager.getMissionCost', 0, inf, tf)
    fb.op('JNull', reg=cq, offset='end')
    q = fb.reg(f64)
    fb.op('JEq', a=2, b=b.const('i32', 0), offset='q_int')
    fb.op('Mov', dst=q, src=b.call('$HTools.getResAmount', fb.string('Solari'), cq))
    fb.op('JAlways', offset='q_chk')
    fb.label('q_int')
    fb.op('Mov', dst=q, src=b.call('$HTools.getResAmount', fb.string('Intel'), cq))
    fb.label('q_chk')
    fb.op('JSLte', a=q, b=b.const('f64', 0), offset='end')
    fb.op('Mov', dst=res, src=q)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    fid = fb.build()
    if new_ids is not None:
        new_ids.add(fid)
    _ASN_COST_CACHE[key] = (weakref.ref(cx.code), fid)
    return fid


def _land_agents(fb, b, cx, fac):
    """i32 register: number of agents assigned to ILandsraad for `fac` (0 when it has no spy manager)."""
    gaf = cx.fn('$HSpying.getAssignmentFromInfiltration')
    gaf_a = [a_.value for a_ in cx.code.types[gaf.type.value].definition.args]
    tn = fb.reg(gaf_a[1])
    fb.op('Null', dst=tn)
    cnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=b.const('i32', 0))
    done = _uid('la')
    spm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=spm, offset=done)
    asg = fb.reg(cx.code.types[gaf.type.value].definition.ret.value)
    fb.op('Call2', dst=asg, fun=gaf.findex.value, arg0=fb.string('ILandsraad'), arg1=tn)
    fb.op('Mov', dst=cnt, src=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, asg))
    fb.label(done)
    return cnt


def _cf_present(fb, b, cx, mm, yes):
    """Jump to `yes` when a Cease Fire is started or held (complete, unused) in mission manager `mm`; else fall through."""
    mission_present(fb, b, cx, mm, 'MCeaseFire', yes)


BK_SAVE_OPS = ('MInterdictionZone', 'MEMPBomb')  # high-value base-kill / combat ops: restored from vanilla's filter & saved for once Supply Drop is held
# Wanted ops vanilla's candidate filter drops wrongly: added back. Note: InfiltrationCells is NOT restored during
# isAssassinating() because the engine hard-forbids it (EReason.VictoryMissionAlreadyOngoing in both
# MissionManager.getMissionLockReason and AbilityManager.noUseReasonOn when isAssassinatingTarget(tgt) is true).
OPS_RESTORE = ('MCeaseFire', 'MDefenseSabotage') + BK_SAVE_OPS


def _keep_only_when(fb, b, cx, res, dids, target, keep_ids, tag):
    """When `target` is in `res`, remove every candidate whose id is not in `keep_ids` (logging drops to `dids`)."""
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(tag + '_f')
    fb.op('JSGte', a=k, b=b.field(res, 'length'), offset=tag + '_e')
    el = b.call('hl.types.ArrayObj.getDyn', res, k)
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=el, offset=tag + '_f')
    eid = b.cast(fb.get(el, 'inf', 'id'), 'String')
    fb.op('JNull', reg=eid, offset=tag + '_f')
    fb.op('JNotEq', a=b.call('String.__compare', eid, fb.dyn(fb.string(target))), b=b.const('i32', 0), offset=tag + '_f')
    fb.op('Mov', dst=k, src=b.field(res, 'length'))
    b.loop_head(tag + '_d')
    fb.op('JSLte', a=k, b=b.const('i32', 0), offset=tag + '_e')
    fb.op('Sub', dst=k, a=k, b=b.const('i32', 1))
    el = b.call('hl.types.ArrayObj.getDyn', res, k)
    fb.op('JNull', reg=el, offset=tag + '_d')
    eid = b.cast(fb.get(el, 'inf', 'id'), 'String')
    fb.op('JNull', reg=eid, offset=tag + '_d')
    for kid in keep_ids:
        fb.op('JEq', a=b.call('String.__compare', eid, fb.dyn(fb.string(kid))), b=b.const('i32', 0), offset=tag + '_d')
    b.call('hl.types.ArrayObj.splice', res, k, b.const('i32', 1))
    b.call('hl.types.ArrayObj.push', dids, fb.dyn(eid))
    fb.op('JAlways', offset=tag + '_d')
    fb.label(tag + '_e')


def build_ops_buy(cx, helpers, new_ids):
    """opsbuy: checkMissions' getAllPossibleMissions call -> wrapper (candidates = wants + OPS_VANILLA); and the
    rank scores, applied by build_ops_scores on the spyingMissions result."""
    orig = cx.fn('logic.ai.Spying.getAllPossibleMissions')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Call1', dst=res, fun=orig.findex.value, arg0=0)  # vanilla, outside any trap
    guard = fb.try_()
    fb.op('JNull', reg=res, offset='end')
    fac = b.cast(fb.get(0, 'f'), 'ent.Faction')
    fb.op('JNull', reg=fac, offset='end')
    state = _state(fb, b, cx)
    keep = fb.reg(cx.t('haxe.ds.StringMap'))
    fb.op('New', dst=keep)
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=cx.fn('haxe.ds.$StringMap.__constructor__').findex.value, arg0=keep)
    one = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=one, value=True)

    def emit(mid, rank):
        b.call('haxe.ds.StringMap.set', keep, fb.string(mid), fb.dyn(one))
    for mid in OPS_VANILLA:
        if mid != 'CellSearch':
            emit(mid, 0)
    # Cell Search only while an assassination against us is detected (user): it does nothing else
    _assassination(fb, b, fac, 'ncs')
    emit('CellSearch', 0)
    fb.label('ncs')
    _wants_for(fb, b, cx, fac, state, emit)
    # base-kill ops (common.BK_OPS, user: the base attack uses ops its members prepare, never stacked): candidates
    # for the member that prepares the kit: plan level >= 2 (our own) and the first faction publicly at war with the
    # leader (rules/opsbrain/designate.py). No other member's plan level or held ops are read (private).
    prep = fb.reg(cx.t('bool'))  # set below: this faction prepares the kit (the Intel reserve further down)
    fb.op('Bool', dst=prep, value=False)
    kres = fb.reg(cx.t('bool'))  # set below: reserve 500 Intel for MDefenseSabotage (preparer, pre-war bkv >= 2, prev-front, or leader-war w/ Intel >= 250)
    fb.op('Bool', dst=kres, value=False)
    due = fb.reg(cx.t('bool'))  # set below: the strike is due (kit_due: Phase 2 or fresh KIT_WANT; gates MAdministrativeBurden & KIT_SOL_W_MAP)
    fb.op('Bool', dst=due, value=False)
    ds_offer = fb.reg(cx.t('bool'))  # set below: MDefenseSabotage is offered this pass (all level-2 / fallback war passes when ILandsraad >= 2)
    fb.op('Bool', dst=ds_offer, value=False)
    lvl2 = fb.reg(cx.t('bool'))  # True on live PLAN_LEVEL >= 2 target; False on remembered-front / live-leader-war blink fallback
    fb.op('Bool', dst=lvl2, value=False)
    bkl_r = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=bkl_r)
    bkv = _global_map(fb, b, cx, bks.PLAN_LEVEL)
    blv = b.call('haxe.ds.ObjectMap.get', bkv, fb.dyn(fac))
    fb.op('JNull', reg=blv, offset='bko_fb')
    bli = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=bli, src=blv)
    fb.op('JSLt', a=bli, b=b.const('i32', 2), offset='bko_fb')
    bkl = _bk_target(fb, b, cx, fac, 'bko_fb')
    fb.op('Mov', dst=bkl_r, src=bkl)
    fb.op('Bool', dst=lvl2, value=True)
    fb.op('JAlways', offset='bko_chk')
    # Match #20 Bug #1a: preserve MDefenseSabotage Intel reserve (and offer when at war & ILandsraad >= 2 & !has_ds)
    # across brief lvl 2 -> 0 -> 2 blinks / wave-recovery dips when (a) fac holds a valid remembered front
    # (`bks.valid_prev_front`, matching agents.py::_land_target) OR (b) fac is publicly at war with the live
    # consensus leader (`bkl[state]`) with Intel >= DS_KEEP_INT_MIN (250). Never touches CellSearch / Assassination.
    fb.label('bko_fb')
    pf_b = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=pf_b)
    pf_hp = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pf_hp, src=b.const('f64', 1))
    bks.valid_prev_front(fb, b, cx, state, fac, b.field(state, 'time'), bkl_r, pf_b, pf_hp, 'bko_fb_ld')
    # Changed target: if V_TGT already points at a different enemy faction, do not hold a reserve for the old front.
    fb_vt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=fb_vt, offset='bko_chk')
    fb.op('JEq', a=b.as_a(fb_vt, 'ent.Faction', 'bko_chk'), b=bkl_r, offset='bko_chk')
    fb.op('Null', dst=bkl_r)
    fb.label('bko_fb_ld')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)),
          b=b.const('f64', DS_KEEP_INT_MIN), offset='bko_end')
    ld_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(state))
    fb.op('JNull', reg=ld_v, offset='bko_end')
    ld_c = b.as_a(ld_v, 'ent.Faction', 'bko_end')
    fb.op('JEq', a=ld_c, b=fac, offset='bko_end')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, ld_c), offset='bko_end')
    ld_vt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=ld_vt, offset='bko_fb_ok')
    fb.op('JNotEq', a=b.as_a(ld_vt, 'ent.Faction', 'bko_fb_ok'), b=ld_c, offset='bko_end')
    fb.label('bko_fb_ok')
    fb.op('Mov', dst=bkl_r, src=ld_c)
    fb.label('bko_chk')
    # P0-3 (Match #59) / Step 63B: never offer, keep, or reserve MDefenseSabotage when target mainBase is dying
    # (alive & lifeRatio <= DS_FINISH_HP = 0.20) or leader REAL_ETA is imminent (0 < elr <= DS_IMMINENT_ETA = 5d);
    # release kres so banked Intel immediately buys MGearSabotage / MEMPBomb / MSupplyDrop to finish the base.
    bk_be = bks.camp_base(fb, b, cx, fac, bkl_r, 'bko_ndy')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', bk_be), offset='bko_ndy')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', b.as_a(bk_be, 'ent.Structure', 'bko_ndy')),
          offset='bko_ndy')
    fb.op('JSLte', a=b.call('ent.Entity.get_lifeRatio', bk_be), b=b.const('f64', DS_FINISH_HP), offset='bko_end')
    fb.label('bko_ndy')
    bk_ev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(bkl_r))
    fb.op('JNull', reg=bk_ev, offset='bko_nim')
    bk_eq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=bk_eq, src=bk_ev)
    fb.op('JSLte', a=bk_eq, b=b.const('f64', 0), offset='bko_nim')
    fb.op('JSLte', a=bk_eq, b=b.const('f64', DS_IMMINENT_ETA), offset='bko_end')
    fb.label('bko_nim')
    # at war with the leader (both ops need War / Hostility: a member whose declaration was refused would hold one
    # it can't cast); before war is declared, still bank 500 Intel once Landsraad 2 is unlocked (and Solari once
    # Landsraad 1 + Intel >= DS_SOL_INT_MIN at PLAN_LEVEL >= 2) so Strike 1 has the kit — live level-2 only.
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', state, fac, bkl_r), offset='bko_war')
    fb.op('JFalse', cond=lvl2, offset='bko_end')
    fb.op('JSLt', a=land_level(fb, b, cx, fac), b=b.const('i32', 1), offset='bko_end')
    fb.op('Bool', dst=kres, value=True)
    fb.op('JAlways', offset='bko_end')
    fb.label('bko_war')
    kit_preparer(fb, b, cx, state, fac, bkl_r, 'bko_nprep')
    fb.op('Bool', dst=prep, value=True)
    fb.op('Bool', dst=kres, value=True)
    # Match #17 Bug #3A: allow buying MDefenseSabotage in ALL level-2 campaign phases (0, 1, 2, 3) whenever
    # ILandsraad >= 2 (and not Atreides under own_base_siege, which takes Cease Fire first), so the kit starts
    # preparing during Phase-3 regroup / Phase-0 prep and is ready the instant the next wave launches.
    # MAdministrativeBurden and Phase-1 kitwait recruiting pause (KIT_SOL_W_MAP) remain gated on `due` (`kit_due`, lvl2 only).
    fb.op('JFalse', cond=lvl2, offset='bko_nd')
    kit_due(fb, b, cx, state, fac, bkl_r, 'bko_nd')
    fb.op('Bool', dst=due, value=True)
    fb.op('Bool', dst=ds_offer, value=True)
    for mid in BK_OPS:
        emit(mid, 0)
    fb.op('JAlways', offset='bko_end')
    fb.label('bko_nd')
    fb.op('JSLt', a=land_level(fb, b, cx, fac), b=b.const('i32', 2), offset='bko_end')
    bk_kd = b.cast(fb.get(fac, 'kind'), 'String')
    fb.op('JNull', reg=bk_kd, offset='bko_ds')
    fb.op('JNotEq', a=b.call('String.__compare', bk_kd, fb.dyn(fb.string('Atreides'))), b=b.const('i32', 0),
          offset='bko_ds')
    bks.own_base_siege(fb, b, cx, fac, 'bko_end')
    fb.label('bko_ds')
    fb.op('Bool', dst=ds_offer, value=True)
    emit('MDefenseSabotage', 0)
    fb.op('JAlways', offset='bko_end')
    fb.label('bko_nprep')
    # At war with bkl_r (PLAN_LEVEL >= 2 or fallback) but another partner currently holds kit_preparer: still bank 500 Intel while
    # Landsraad 2 is unlocked (or Landsraad 1 with >= 2 agents staffed, climbing/recovering to 2) and NO war partner already holds
    # MDefenseSabotage (fresh KIT_BREACH), so we never drain Intel to 0 and get locked out of kit_preparer permanently.
    np_ll = land_level(fb, b, cx, fac)
    fb.op('JSGte', a=np_ll, b=b.const('i32', 2), offset='bko_np_ok')
    fb.op('JSLt', a=np_ll, b=b.const('i32', 1), offset='bko_end')
    fb.op('JSLt', a=_land_agents(fb, b, cx, fac), b=b.const('i32', 2), offset='bko_end')
    fb.label('bko_np_ok')
    kb_fs = b.cast(fb.get(state, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=kb_fs, offset='bko_setr')
    kb_mp = _global_map(fb, b, cx, bks.KIT_BREACH)
    kb_t = b.field(state, 'time')
    kb_q = fb.reg(cx.t('f64'))
    kb_i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kb_i, src=b.const('i32', 0))
    b.loop_head('bko_kl')
    fb.op('JSGte', a=kb_i, b=b.field(kb_fs, 'length'), offset='bko_setr')
    kb_f = b.cast(b.call('hl.types.ArrayObj.getDyn', kb_fs, kb_i), 'ent.Faction')
    fb.op('Incr', dst=kb_i)
    fb.op('JNull', reg=kb_f, offset='bko_kl')
    fb.op('JEq', a=kb_f, b=bkl_r, offset='bko_kl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, kb_f, bkl_r), offset='bko_kl')
    kb_v = b.call('haxe.ds.ObjectMap.get', kb_mp, fb.dyn(kb_f))
    fb.op('JNull', reg=kb_v, offset='bko_kl')
    fb.op('SafeCast', dst=kb_q, src=kb_v)
    fb.op('Sub', dst=kb_q, a=kb_t, b=kb_q)
    fb.op('JSLte', a=kb_q, b=b.const('f64', bks.PREP_FRESH), offset='bko_end')
    fb.op('JAlways', offset='bko_kl')
    fb.label('bko_setr')
    fb.op('Bool', dst=kres, value=True)
    fb.label('bko_end')
    # Determine whether the campaign against `bkl_r` has actually entered PHASE >= 1 (staging/go/regroup).
    # During Phase 0 (attrition/mobilization, PHASE absent or == 0), cap KIT_KEEP to DS_P0_KEEP (unless MDefenseSabotage
    # is literally affordable right now) and keep tactical ops flowing so Intel doesn't stall unused for 1,000+s (Match #39).
    k_ph1 = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=k_ph1, value=False)
    fb.op('JNull', reg=bkl_r, offset='bko_phd')
    kp_be = bks.camp_base(fb, b, cx, fac, bkl_r, 'bko_phd')
    kp_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(kp_be))
    fb.op('JNull', reg=kp_v, offset='bko_phd')
    kp_i = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=kp_i, src=kp_v)
    fb.op('JSLt', a=kp_i, b=b.const('i32', 1), offset='bko_phd')
    fb.op('Bool', dst=k_ph1, value=True)
    fb.label('bko_phd')
    # Phase-0 striking-range MDefenseSabotage save (`k_p0_ds`): when lvl2, PHASE == 0, ILandsraad >= 2, and either
    # leader REAL_ETA <= DS_P0_SAVE_ETA (35d) or fresh own P >= DS_P0_SAVE_K (0.50) * D_SHARED, hold full
    # MDefenseSabotage Intel reserve instead of capping at DS_P0_KEEP (150) so non-emergency ops don't drain Intel.
    k_p0_ds = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=k_p0_ds, value=False)
    fb.op('JFalse', cond=lvl2, offset='p0ds_d')
    fb.op('JTrue', cond=k_ph1, offset='p0ds_d')
    fb.op('JSLt', a=land_level(fb, b, cx, fac), b=b.const('i32', 2), offset='p0ds_d')
    p0_q = fb.reg(cx.t('f64'))
    p0_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(bkl_r))
    fb.op('JNull', reg=p0_v, offset='p0ds_p')
    fb.op('SafeCast', dst=p0_q, src=p0_v)
    fb.op('JSLte', a=p0_q, b=b.const('f64', 0), offset='p0ds_p')
    fb.op('JSLte', a=p0_q, b=b.const('f64', DS_P0_SAVE_ETA), offset='p0ds_y')
    fb.label('p0ds_p')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.P_POST_T), fac, b.field(state, 'time'), 'p0ds_d', dst=p0_q)
    fb.op('JSGt', a=p0_q, b=b.const('f64', bks.BC_D_FRESH), offset='p0ds_d')
    p0_pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.P_POST), fb.dyn(fac))
    fb.op('JNull', reg=p0_pv, offset='p0ds_d')
    p0_dv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.D_SHARED), fb.dyn(fac))
    fb.op('JNull', reg=p0_dv, offset='p0ds_d')
    p0_d = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=p0_q, src=p0_pv)
    fb.op('SafeCast', dst=p0_d, src=p0_dv)
    fb.op('JSLte', a=p0_d, b=b.const('f64', 0), offset='p0ds_d')
    fb.op('Mul', dst=p0_d, a=p0_d, b=b.const('f64', DS_P0_SAVE_K))
    fb.op('JSLt', a=p0_q, b=p0_d, offset='p0ds_d')
    fb.label('p0ds_y')
    fb.op('Bool', dst=k_p0_ds, value=True)
    fb.label('p0ds_d')
    # Abundant-Intel spending expansion (>= OPS_SURPLUS_INT, or >= DS_P0_BUY_MIN in Phase 0): offer MEMPBomb and
    # MScavengerTeam unless saving in PHASE >= 1 (or Phase-0 striking-range `k_p0_ds`) for MDefenseSabotage (!has_def_sab).
    sur_i = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL))
    fb.op('JSGte', a=sur_i, b=b.const('f64', OPS_SURPLUS_INT), offset='sur_g')
    fb.op('JFalse', cond=kres, offset='sur_end')
    fb.op('JTrue', cond=k_ph1, offset='sur_end')
    fb.op('JTrue', cond=k_p0_ds, offset='sur_end')
    fb.op('JSLt', a=sur_i, b=b.const('f64', DS_P0_BUY_MIN), offset='sur_end')
    fb.op('JAlways', offset='sur_ok')
    fb.label('sur_g')
    fb.op('JFalse', cond=kres, offset='sur_ok')
    fb.label('sur_chk')
    fb.op('JTrue', cond=k_ph1, offset='sur_hm')
    fb.op('JFalse', cond=k_p0_ds, offset='sur_ok')
    fb.label('sur_hm')
    smm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=smm, offset='sur_end')
    mission_present(fb, b, cx, smm, 'MDefenseSabotage', 'sur_ok')
    fb.op('JAlways', offset='sur_end')
    fb.label('sur_ok')
    for smid in ('MEMPBomb', 'MScavengerTeam'):
        emit(smid, 0)
    fb.label('sur_end')
    # drop candidates not kept (backwards)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.field(res, 'length'))
    dids = _new_array(fb, b, cx)
    dropped = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=dropped, src=b.const('i32', 0))
    b.loop_head('l')
    fb.op('JSLte', a=i, b=b.const('i32', 0), offset='ld')
    fb.op('Sub', dst=i, a=i, b=b.const('i32', 1))
    el = b.call('hl.types.ArrayObj.getDyn', res, i)
    fb.op('JNull', reg=el, offset='l')
    mid = b.cast(fb.get(el, 'inf', 'id'), 'String')
    fb.op('JNull', reg=mid, offset='l')
    fb.op('JTrue', cond=b.call('haxe.ds.StringMap.exists', keep, mid), offset='l')
    fb.op('JTrue', cond=b.call('$StringTools.startsWith', mid, fb.string('CB_')), offset='l')
    _ops_mission(fb, b, mid, 'l_drop')
    fb.op('JAlways', offset='l')  # a modded mission: kept
    fb.label('l_drop')
    b.call('hl.types.ArrayObj.remove', res, el)
    b.call('hl.types.ArrayObj.push', dids, fb.dyn(mid))
    fb.op('Incr', dst=dropped)
    fb.op('JAlways', offset='l')
    fb.label('ld')
    # restore wanted ops vanilla's filter (closure f41070) drops for no reason of ours: MCeaseFire is removed while
    # ANY player is not at peace with us, i.e. offered only when it is useless (Atreides held Landsraad 2 all match
    # 23:25 and never saw it). Taken from getAvailableMissions: not locked (levels), not started / complete
    mmr = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=mmr, offset='rs_end')
    avm = b.call('logic.faction.MissionManager.getAvailableMissions', mmr)
    fb.op('JNull', reg=avm, offset='rs_end')

    def restore(mid, rank):
        if mid not in OPS_RESTORE:
            return
        u = _uid('rs')
        j = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=j, src=b.const('i32', 0))
        b.loop_head(u)
        fb.op('JSGte', a=j, b=b.field(avm, 'length'), offset=u + 'd')
        el3 = b.call('hl.types.ArrayObj.getDyn', avm, j)
        fb.op('Incr', dst=j)
        fb.op('JNull', reg=el3, offset=u)
        inf3 = fb.get(el3, 'inf')
        fb.op('JNull', reg=inf3, offset=u)
        id3 = b.cast(fb.get(inf3, 'id'), 'String')
        fb.op('JNull', reg=id3, offset=u)
        fb.op('JNotEq', a=b.call('String.__compare', id3, fb.dyn(fb.string(mid))), b=b.const('i32', 0), offset=u)
        tf3 = b.cast(fb.get(el3, 'targetFaction'), 'ent.Faction')
        fb.op('JTrue', cond=b.call('logic.faction.MissionManager.isMissionLocked', mmr, inf3, tf3), offset=u)
        fb.op('JTrue', cond=b.call('logic.faction.MissionManager.isMissionStarted', mmr, id3, tf3), offset=u)
        fb.op('JTrue', cond=b.call('logic.faction.MissionManager.isMissionComplete', mmr, id3, tf3), offset=u)
        fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', res, el3), offset=u + 'd')
        b.call('hl.types.ArrayObj.push', res, el3)
        fb.op('JAlways', offset=u + 'd')
        fb.label(u + 'd')
    _wants_for(fb, b, cx, fac, state, restore)
    # base-kill & surplus ops this faction may buy now (in `keep`: the plan/surplus gates above) too
    for mid in BK_OPS + ('MEMPBomb',):
        if mid in OPS_RESTORE:
            u = _uid('rsb')
            fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', keep, fb.string(mid)), offset=u)
            restore(mid, 0)
            fb.label(u)
    fb.label('rs_end')
    # Assassination purchase gate (before `as_f` so a blocked / stale Assassination neither buys nor wipes out
    # legitimate ops): invalidate `ASN_VAL_T` while `isAssassinating()`, and explicitly drop any `Assassination`
    # candidate while `isAssassinating()` is true (preventing a second Assassination purchase when `checkMissions`'s
    # `isAssassinating` gate is bypassed), when `Deescalation` is active, when `checkAssassinationTarget` / `asnrace`
    # has not freshly re-validated the target after an assassination ended, or when live `need > eta (+ hyst)`.
    is_asn = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=is_asn, value=False)
    asg_sp = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=asg_sp, offset='asg_chk')
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinating', asg_sp), offset='asg_chk')
    fb.op('Bool', dst=is_asn, value=True)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, ASN_VAL_T), fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, ASN_VAL_TGT), fb.dyn(fac))
    fb.label('asg_chk')
    asg_n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=asg_n, src=b.field(res, 'length'))
    b.loop_head('asg_l')
    fb.op('JSLte', a=asg_n, b=b.const('i32', 0), offset='asg_end')
    fb.op('Sub', dst=asg_n, a=asg_n, b=b.const('i32', 1))
    asg_el = b.call('hl.types.ArrayObj.getDyn', res, asg_n)
    fb.op('JNull', reg=asg_el, offset='asg_l')
    asg_id = b.cast(fb.get(asg_el, 'inf', 'id'), 'String')
    fb.op('JNull', reg=asg_id, offset='asg_l')
    fb.op('JNotEq', a=b.call('String.__compare', asg_id, fb.dyn(fb.string('Assassination'))), b=b.const('i32', 0),
          offset='asg_l')
    fb.op('JTrue', cond=is_asn, offset='asg_drop')
    asg_tf = b.cast(fb.get(asg_el, 'targetFaction'), 'ent.Faction')
    emit_asn_buy_ok(fb, b, cx, new_ids, fac, state, asg_tf, 'asg_drop')
    fb.op('JAlways', offset='asg_l')
    fb.label('asg_drop')
    b.call('hl.types.ArrayObj.splice', res, asg_n, b.const('i32', 1))
    b.call('hl.types.ArrayObj.push', dids, fb.dyn(asg_id))
    fb.op('JAlways', offset='asg_l')
    fb.label('asg_end')
    # save for Assassination (user): while it is buyable (500 Intel + 1000 Solari), nothing else is bought except a
    # Supply Drop (and Cell Search: Solari only, vanilla's answer to an assassination against us)
    _keep_only_when(fb, b, cx, res, dids, 'Assassination',
                    ('Assassination', 'InfiltrationCells', 'MSupplyDrop', 'CellSearch') + BK_OPS, 'as')
    # Defense Breaches reserve: the kit preparer (designate.kit_preparer) with Defense Breaches unlocked (Landsraad 2) and
    # neither started nor held (the kit is wanted and missing) buys no other operation that leaves its Intel under the engine's
    # quote of Defense Breaches — including during muster before `due` (when MDefenseSabotage is withheld from `res` so vanilla
    # does not buy it early, yet KIT_KEEP / KIT_NEED still bank Intel so the preparer hits `kit_gate` ready to buy immediately).
    # Killplan 590cda3d: the preparer sat at 39-260 Intel against the quote's 500 (+0.37/s) for the whole kit wait because
    # 100 Intel operations (Gear Sabotage, Supply Drop, Sand Cloak ...) were bought as fast as it earned.
    # Kept whatever the Intel: the kit itself (Administrative Burden, the other 500 Intel base-kill op, is held back like the
    # rest), Supply Drop (the campaign's, slots.py rule 3 cancels a held op to buy it), Cell Search (the answer to a detected
    # assassination: Solari only), Assassination (and InfiltrationCells while ASN_TARGET is active, matching cr_d / or_d),
    # and Cease Fire while `due` is false.
    kri = fb.reg(cx.t('f64'))  # the reserve: the quote's Intel (0: no reserve this pass)
    krs = fb.reg(cx.t('f64'))  # the quote's Solari (0: no Solari reserve this pass)
    fb.op('Mov', dst=kri, src=b.const('f64', 0))
    fb.op('Mov', dst=krs, src=b.const('f64', 0))
    knm = _global_map(fb, b, cx, bks.KIT_NEED)  # the Intel the kit still lacks (tradegoods.py asks for it); gone unless set below
    b.call('haxe.ds.ObjectMap.remove', knm, fb.dyn(fac))
    kkm = _global_map(fb, b, cx, bks.KIT_KEEP)  # the quote itself: the trade gives keep it (a gap of 0 still holds the Intel)
    b.call('haxe.ds.ObjectMap.remove', kkm, fb.dyn(fac))
    # Snapshot any still-fresh Solari reserve timestamp & target before clearing so a remembered-front
    # recovery pass (`lvl2 == False`) can preserve a live reserve across brief blinks without ever renewing `bckrt`
    # from memory alone (Plan-Consistency 3B).
    now_t = b.field(state, 'time')
    prev_krt = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=prev_krt, src=b.const('f64', -1))
    prev_krf = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=prev_krf)
    krsm = _global_map(fb, b, cx, KIT_SOL_MAP)
    krtm = _global_map(fb, b, cx, KIT_SOL_T_MAP)
    krwm = _global_map(fb, b, cx, KIT_SOL_W_MAP)
    krfm = _global_map(fb, b, cx, KIT_SOL_TGT_MAP)
    pk_tv = b.call('haxe.ds.ObjectMap.get', krtm, fb.dyn(fac))
    fb.op('JNull', reg=pk_tv, offset='kr_pkd')
    pk_t = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=pk_t, src=pk_tv)
    pk_age = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=pk_age, a=now_t, b=pk_t)
    fb.op('JSLt', a=pk_age, b=b.const('f64', 0), offset='kr_pkd')
    fb.op('JSGt', a=pk_age, b=b.const('f64', KIT_SOL_TTL), offset='kr_pkd')
    fb.op('Mov', dst=prev_krt, src=pk_t)
    pk_fv = b.call('haxe.ds.ObjectMap.get', krfm, fb.dyn(fac))
    fb.op('JNull', reg=pk_fv, offset='kr_pkd')
    fb.op('Mov', dst=prev_krf, src=b.as_a(pk_fv, 'ent.Faction', 'kr_pkd'))
    fb.label('kr_pkd')
    clear_kit_reserve(fb, b, cx, fac)
    krim = _global_map(fb, b, cx, 'bckrit')  # timestamp when unlocked MDefenseSabotage quote was last confirmed (grace for 1-tick blips)
    fb.op('JFalse', cond=kres, offset='kr_clr')
    kmm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=kmm, offset='kr_clr')
    mission_present(fb, b, cx, kmm, 'MDefenseSabotage', 'kr_clr')
    # Scan getAvailableMissions (not `res`): when `due` is false, MDefenseSabotage was intentionally omitted from `keep` / `res`,
    # so scanning `res` always saw kri=0 and made KIT_KEEP / KIT_NEED and the `due == False` MCeaseFire branch dead code.
    ds_locked = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ds_locked, value=False)
    kavm = b.call('logic.faction.MissionManager.getAvailableMissions', kmm)
    fb.op('JNull', reg=kavm, offset='kr_qd')
    kavc = b.call('hl.types.ArrayObj.copy', kavm)  # the engine's mission arrays are shared statics
    kj = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kj, src=b.const('i32', 0))
    b.loop_head('kr_q')
    fb.op('JSGte', a=kj, b=b.field(kavc, 'length'), offset='kr_qd')
    elk = b.call('hl.types.ArrayObj.getDyn', kavc, kj)
    fb.op('Incr', dst=kj)
    fb.op('JNull', reg=elk, offset='kr_q')
    infk = fb.get(elk, 'inf')
    fb.op('JNull', reg=infk, offset='kr_q')
    idk = b.cast(fb.get(infk, 'id'), 'String')
    fb.op('JNull', reg=idk, offset='kr_q')
    fb.op('JNotEq', a=b.call('String.__compare', idk, fb.dyn(fb.string('MDefenseSabotage'))), b=b.const('i32', 0),
          offset='kr_q')
    tfk = b.cast(fb.get(elk, 'targetFaction'), 'ent.Faction')
    fb.op('JFalse', cond=b.call('logic.faction.MissionManager.isMissionLocked', kmm, infk, tfk), offset='kr_qnl')
    fb.op('Bool', dst=ds_locked, value=True)
    fb.op('JAlways', offset='kr_q')
    fb.label('kr_qnl')
    fb.op('JTrue', cond=b.call('logic.faction.MissionManager.isMissionStarted', kmm, idk, tfk), offset='kr_q')
    fb.op('JTrue', cond=b.call('logic.faction.MissionManager.isMissionComplete', kmm, idk, tfk), offset='kr_q')
    ckq = b.call('logic.faction.MissionManager.getMissionCost', kmm, infk, tfk)
    fb.op('JNull', reg=ckq, offset='kr_qd')
    fb.op('Mov', dst=kri, src=b.call('$HTools.getResAmount', fb.string('Intel'), ckq))
    fb.op('Mov', dst=krs, src=b.call('$HTools.getResAmount', fb.string('Solari'), ckq))
    fb.label('kr_qd')
    fb.op('JSLte', a=kri, b=b.const('f64', 0), offset='kr_nf')
    b.call('haxe.ds.ObjectMap.set', krim, fb.dyn(fac), fb.dyn(now_t))
    fb.op('JAlways', offset='kr_ok')
    fb.label('kr_nf')
    k_ll = land_level(fb, b, cx, fac)
    fb.op('JSLt', a=k_ll, b=b.const('i32', 2), offset='kr_l1')
    fb.op('JFalse', cond=ds_locked, offset='kr_fb_ok')
    # Transient lock blip at ILandsraad >= 2: hold DS_INTEL reserve for <= DS_BLIP_GRACE_S without renewing timestamp;
    # sustained lost access (> 30 s) cleanly releases the reserve (Plan-Consistency 3B).
    kr_tv = b.call('haxe.ds.ObjectMap.get', krim, fb.dyn(fac))
    fb.op('JNull', reg=kr_tv, offset='kr_clr')
    kr_t = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=kr_t, src=kr_tv)
    fb.op('Sub', dst=kr_t, a=now_t, b=kr_t)
    fb.op('JSLt', a=kr_t, b=b.const('f64', 0), offset='kr_clr')
    fb.op('JSGt', a=kr_t, b=b.const('f64', DS_BLIP_GRACE_S), offset='kr_clr')
    fb.op('JAlways', offset='kr_fb_ok')
    fb.label('kr_l1')
    # Match #33 g=6631: when ILandsraad == 1 with >= 2 agents actively assigned (climbing 1->2 or recovering from a
    # 1-tick 2->1 dip) OR within DS_BLIP_GRACE_S of a live quote, preserve the full DS_INTEL/DS_SOLARI reserve via
    # `kr_ok` so surplus/loadout ops (MScavengerTeam, MEMPBomb) never drain 477->198 Intel on a single-tick dip.
    fb.op('JSLt', a=k_ll, b=b.const('i32', 1), offset='kr_clr')
    fb.op('JSGte', a=_land_agents(fb, b, cx, fac), b=b.const('i32', 2), offset='kr_fb_ok')
    kr_tv2 = b.call('haxe.ds.ObjectMap.get', krim, fb.dyn(fac))
    fb.op('JNull', reg=kr_tv2, offset='kr_l1_sol')
    kr_t2 = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=kr_t2, src=kr_tv2)
    fb.op('Sub', dst=kr_t2, a=now_t, b=kr_t2)
    fb.op('JSLt', a=kr_t2, b=b.const('f64', 0), offset='kr_l1_sol')
    fb.op('JSLte', a=kr_t2, b=b.const('f64', DS_BLIP_GRACE_S), offset='kr_fb_ok')
    fb.label('kr_l1_sol')
    b.call('haxe.ds.ObjectMap.remove', krim, fb.dyn(fac))
    # At PLAN_LEVEL >= 2 and ILandsraad == 1 (< 2 agents assigned), still post the Solari reserve once
    # Intel >= DS_SOL_INT_MIN (200) so buildings don't drain the treasury to 0 before unlock (Match #21).
    fb.op('JFalse', cond=lvl2, offset='kr_end')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)),
          b=b.const('f64', DS_SOL_INT_MIN), offset='kr_end')
    b.call('haxe.ds.ObjectMap.set', krsm, fb.dyn(fac), fb.dyn(b.const('f64', DS_SOLARI)))
    b.call('haxe.ds.ObjectMap.set', krtm, fb.dyn(fac), fb.dyn(now_t))
    fb.op('JNull', reg=bkl_r, offset='kr_end')
    b.call('haxe.ds.ObjectMap.set', krfm, fb.dyn(fac), fb.dyn(bkl_r))
    fb.op('JAlways', offset='kr_end')
    fb.label('kr_clr')
    b.call('haxe.ds.ObjectMap.remove', krim, fb.dyn(fac))
    fb.op('JAlways', offset='kr_end')
    fb.label('kr_fb_ok')
    fb.op('Mov', dst=kri, src=b.const('f64', DS_INTEL))
    fb.op('Mov', dst=krs, src=b.const('f64', DS_SOLARI))
    fb.label('kr_ok')
    k_int = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL))
    k_sol = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    # Prioritize MDefenseSabotage over every non-essential op whenever it is offered in `res` and literally affordable
    # right now (`k_int >= full kri` and `k_sol >= krs`) — evaluated BEFORE any Phase-0 reserve cap.
    k_dsbuy = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=k_dsbuy, value=False)
    fb.op('JFalse', cond=ds_offer, offset='kr_dsd')
    fb.op('JSLt', a=k_int, b=kri, offset='kr_dsd')
    fb.op('JSLt', a=k_sol, b=krs, offset='kr_dsd')
    kd_i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kd_i, src=b.const('i32', 0))
    b.loop_head('kr_dsl')
    fb.op('JSGte', a=kd_i, b=b.field(res, 'length'), offset='kr_dsd')
    kd_e = b.call('hl.types.ArrayObj.getDyn', res, kd_i)
    fb.op('Incr', dst=kd_i)
    fb.op('JNull', reg=kd_e, offset='kr_dsl')
    kd_inf = fb.get(kd_e, 'inf')
    fb.op('JNull', reg=kd_inf, offset='kr_dsl')
    kd_id = b.cast(fb.get(kd_inf, 'id'), 'String')
    fb.op('JNull', reg=kd_id, offset='kr_dsl')
    fb.op('JNotEq', a=b.call('String.__compare', kd_id, fb.dyn(fb.string('MDefenseSabotage'))), b=b.const('i32', 0),
          offset='kr_dsl')
    fb.op('Bool', dst=k_dsbuy, value=True)
    fb.label('kr_dsd')
    # Phase-0 reserve cap: enforce the full 500-Intel reserve when PHASE >= 1 (staging/go/regroup), when in Phase-0
    # striking range with ILandsraad >= 2 (`k_p0_ds`), OR when MDefenseSabotage is literally affordable right now (`k_dsbuy`).
    fb.op('JTrue', cond=k_ph1, offset='kr_post')
    fb.op('JTrue', cond=k_p0_ds, offset='kr_post')
    fb.op('JTrue', cond=k_dsbuy, offset='kr_post')
    fb.op('JSLte', a=kri, b=b.const('f64', DS_P0_KEEP), offset='kr_post')
    fb.op('Mov', dst=kri, src=b.const('f64', DS_P0_KEEP))
    fb.label('kr_post')
    b.call('haxe.ds.ObjectMap.set', kkm, fb.dyn(fac), fb.dyn(kri))
    kgap = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=kgap, a=kri, b=k_int)
    fb.op('JSLte', a=kgap, b=b.const('f64', 0), offset='kr_ng')
    b.call('haxe.ds.ObjectMap.set', knm, fb.dyn(fac), fb.dyn(kgap))
    fb.label('kr_ng')
    # Urgent MSupplyDrop & fallback MGearSabotage exemptions (Match #17 Bug #3A, Match #22, Match #27, Match #30, Match #53):
    #  1) k_sdok (Priority 1, MSupplyDrop): whenever `fac` has a live base-kill campaign (`lvl2` / PLAN_LEVEL >= 2 OR
    #     `k_ph1` / PHASE >= 1), holds 0 started/complete MSupplyDrop ops, AND `k_int < DS_SD_P2_INT_MAX` (320),
    #     exempt MSupplyDrop from the kit Intel/Solari hold (only `k_dsbuy` when MDefenseSabotage is literally
    #     affordable right now takes priority on that tick); once Intel >= 320, hold cleanly for MDefenseSabotage.
    #  2) k_gsok (Priority 2, MGearSabotage — breaks Match #27 1,156 s MSupplyDrop vs 500-Intel deadlock): PHASE >= 1,
    #     MSupplyDrop is already started/held, no MGearSabotage is started/held, fac is at war with bkl_r,
    #     k_int < kri and k_int < DS_SD_INT_MAX (250), and MDefenseSabotage cannot be reached within DS_SD_P2_ETA_S
    #     (90 s) at net Intel prod.
    k_sdok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=k_sdok, value=False)
    k_gsok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=k_gsok, value=False)
    fb.op('JTrue', cond=lvl2, offset='kr_sd_ck')
    fb.op('JFalse', cond=k_ph1, offset='kr_sdd')
    fb.label('kr_sd_ck')
    mission_present(fb, b, cx, kmm, 'MSupplyDrop', 'kr_gs_chk')
    fb.op('JFalse', cond=k_p0_ds, offset='kr_sd_cap')
    # Phase-0 striking-range save (`k_p0_ds`): block MSupplyDrop unless deep-desert reach
    # (`ndland(fac, be) > BC_DEEP_LOG_D`) holds 0 drops and needs its first drop to avoid `Pm = 0`.
    if 'ndland' in helpers:
        fb.op('JNull', reg=bkl_r, offset='kr_sdd')
        ksd_be = bks.camp_base(fb, b, cx, fac, bkl_r, 'kr_sdd')
        ksd_nd = fb.reg(cx.t('f64'))
        fb.op('Call2', dst=ksd_nd, fun=helpers['ndland'], arg0=fac, arg1=ksd_be)
        fb.op('JSLte', a=ksd_nd, b=b.const('f64', float(BC_DEEP_LOG_D)), offset='kr_sdd')
        fb.op('JAlways', offset='kr_sd_y')
    else:
        fb.op('JAlways', offset='kr_sdd')
    fb.label('kr_sd_cap')
    fb.op('JSGte', a=k_int, b=b.const('f64', DS_SD_P2_INT_MAX), offset='kr_sdd')
    fb.label('kr_sd_y')
    fb.op('Bool', dst=k_sdok, value=True)
    fb.op('JAlways', offset='kr_sdd')
    fb.label('kr_gs_chk')
    fb.op('JTrue', cond=is_asn, offset='kr_sdd')  # Match #64 P1-1: never burn low Intel on MGearSabotage during active assassination
    fb.op('JFalse', cond=k_ph1, offset='kr_sdd')
    fb.op('JSGte', a=k_int, b=kri, offset='kr_sdd')
    fb.op('JSGte', a=k_int, b=b.const('f64', DS_SD_INT_MAX), offset='kr_sdd')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, bkl_r), offset='kr_sdd')
    mission_present(fb, b, cx, kmm, 'MGearSabotage', 'kr_cd_chk')
    fb.op('JAlways', offset='kr_gs_ip')
    fb.label('kr_cd_chk')
    mission_present(fb, b, cx, kmm, 'MCombatDrugs', 'kr_sdd')
    fb.label('kr_gs_ip')
    k_gip = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_INTEL))
    fb.op('JSLte', a=k_gip, b=b.const('f64', 0), offset='kr_gs_y')
    k_gproj = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=k_gproj, a=k_gip, b=b.const('f64', DS_SD_P2_ETA_S / bks.KIT_DAY_S))
    fb.op('Add', dst=k_gproj, a=k_int, b=k_gproj)
    fb.op('JSGte', a=k_gproj, b=kri, offset='kr_sdd')
    fb.label('kr_gs_y')
    fb.op('Bool', dst=k_gsok, value=True)
    fb.label('kr_sdd')
    # Solari reserve for MDefenseSabotage (Match #15 Bug #2, Match #21, Plan-Consistency 3B):
    # - Live level-2 (`lvl2 == True`): once Intel >= DS_SOL_INT_MIN (200) and krs > 0, post/refresh `bckrs`,
    #   `bckrt = now_t`, `bckrf = bkl_r` (and `bckrw = now_t` when actively waiting in Phase-1 kitwait).
    # - Remembered-front / blink fallback (`lvl2 == False`): memory alone CANNOT mint or renew `bckrt`; only
    #   preserve an already-fresh `prev_krt` (within KIT_SOL_TTL) for the same target while `prep` holds.
    k_sres = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=k_sres, value=False)
    fb.op('JSLt', a=k_int, b=b.const('f64', DS_SOL_INT_MIN), offset='kr_sr_d')
    fb.op('JSLte', a=krs, b=b.const('f64', 0), offset='kr_sr_d')
    ks_ts = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ks_ts, src=now_t)
    fb.op('JTrue', cond=lvl2, offset='kr_sr_p')
    fb.op('JFalse', cond=prep, offset='kr_sr_d')
    fb.op('JSLt', a=prev_krt, b=b.const('f64', 0), offset='kr_sr_d')
    fb.op('JNull', reg=prev_krf, offset='kr_sr_m')
    fb.op('JNotEq', a=prev_krf, b=bkl_r, offset='kr_sr_d')
    fb.label('kr_sr_m')
    fb.op('Mov', dst=ks_ts, src=prev_krt)
    fb.label('kr_sr_p')
    fb.op('Bool', dst=k_sres, value=True)
    ks_t = fb.dyn(ks_ts)
    b.call('haxe.ds.ObjectMap.set', krsm, fb.dyn(fac), fb.dyn(krs))
    b.call('haxe.ds.ObjectMap.set', krtm, fb.dyn(fac), ks_t)
    fb.op('JNull', reg=bkl_r, offset='kr_sr_nt')
    b.call('haxe.ds.ObjectMap.set', krfm, fb.dyn(fac), fb.dyn(bkl_r))
    fb.label('kr_sr_nt')
    fb.op('JFalse', cond=due, offset='kr_sr_d')
    fb.op('JNull', reg=bkl_r, offset='kr_sr_d')
    ks_be = bks.camp_base(fb, b, cx, fac, bkl_r, 'kr_sr_d')
    ks_ph = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(ks_be))
    fb.op('JNull', reg=ks_ph, offset='kr_sr_w')
    ks_pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ks_pi, src=ks_ph)
    fb.op('JEq', a=ks_pi, b=b.const('i32', 2), offset='kr_sr_d')  # Phase-2 strike: never pause unit recruiting
    fb.label('kr_sr_w')
    b.call('haxe.ds.ObjectMap.set', krwm, fb.dyn(fac), ks_t)
    fb.label('kr_sr_d')
    kas = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(fac))
    kn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=kn, src=b.field(res, 'length'))
    b.loop_head('kr_d')  # backwards: removal shifts the tail
    fb.op('JSLte', a=kn, b=b.const('i32', 0), offset='kr_end')
    fb.op('Sub', dst=kn, a=kn, b=b.const('i32', 1))
    ekd = b.call('hl.types.ArrayObj.getDyn', res, kn)
    fb.op('JNull', reg=ekd, offset='kr_d')
    idd = b.cast(fb.get(ekd, 'inf', 'id'), 'String')
    fb.op('JNull', reg=idd, offset='kr_d')
    for keepid in ('MDefenseSabotage', 'Assassination', 'CellSearch'):
        fb.op('JEq', a=b.call('String.__compare', idd, fb.dyn(fb.string(keepid))), b=b.const('i32', 0), offset='kr_d')
    # keep InfiltrationCells while actively racing an assassination target (`ASN_TARGET`, matching cr_d / or_d)
    fb.op('JNull', reg=kas, offset='kr_nas')
    fb.op('JEq', a=b.call('String.__compare', idd, fb.dyn(fb.string('InfiltrationCells'))), b=b.const('i32', 0), offset='kr_d')
    fb.label('kr_nas')
    fb.op('JTrue', cond=k_dsbuy, offset='kr_drp')  # MDefenseSabotage is affordable right now: buy it before any other op
    # Phase 0 (attrition/mobilization): allow buying core tactical ops once Intel >= DS_P0_BUY_MIN (200) unless saving (`k_p0_ds`).
    fb.op('JTrue', cond=k_ph1, offset='kr_np0')
    fb.op('JTrue', cond=k_p0_ds, offset='kr_np0')
    fb.op('JSLt', a=k_int, b=b.const('f64', DS_P0_BUY_MIN), offset='kr_np0')
    for tacid in ('MSupplyDrop', 'MGearSabotage', 'MInterdictionZone', 'MEMPBomb', 'MScavengerTeam'):
        fb.op('JEq', a=b.call('String.__compare', idd, fb.dyn(fb.string(tacid))), b=b.const('i32', 0), offset='kr_d')
    fb.label('kr_np0')
    fb.op('JFalse', cond=k_sdok, offset='kr_nsd')
    fb.op('JEq', a=b.call('String.__compare', idd, fb.dyn(fb.string('MSupplyDrop'))), b=b.const('i32', 0), offset='kr_d')
    fb.label('kr_nsd')
    fb.op('JFalse', cond=k_gsok, offset='kr_ngs')
    for gsid in ('MGearSabotage', 'MCombatDrugs'):
        fb.op('JEq', a=b.call('String.__compare', idd, fb.dyn(fb.string(gsid))), b=b.const('i32', 0), offset='kr_d')
    fb.label('kr_ngs')
    # kit not on offer (pre-war, non-preparer, or Atreides under own_base_siege): Cease Fire (Atreides' defence of the
    # base, same 500 Intel) is not held back by the kit reserve; when MDefenseSabotage is on offer it is
    fb.op('JTrue', cond=ds_offer, offset='kr_cf')
    fb.op('JEq', a=b.call('String.__compare', idd, fb.dyn(fb.string('MCeaseFire'))), b=b.const('i32', 0), offset='kr_d')
    fb.label('kr_cf')
    ckd = b.call('logic.faction.MissionManager.getMissionCost', kmm, fb.get(ekd, 'inf'),
                 b.cast(fb.get(ekd, 'targetFaction'), 'ent.Faction'))
    fb.op('JNull', reg=ckd, offset='kr_d')
    kci = b.call('$HTools.getResAmount', fb.string('Intel'), ckd)
    fb.op('JSLte', a=kci, b=b.const('f64', 0), offset='kr_cs')  # costs no Intel: still check Solari reserve
    kleft = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=kleft, a=k_int, b=kci)
    fb.op('JSLt', a=kleft, b=kri, offset='kr_drp')  # would break the kit's Intel reserve
    fb.label('kr_cs')
    fb.op('JFalse', cond=k_sres, offset='kr_d')
    kcs = b.call('$HTools.getResAmount', fb.string('Solari'), ckd)
    fb.op('JSLte', a=kcs, b=b.const('f64', 0), offset='kr_d')  # costs no Solari
    ksleft = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=ksleft, a=k_sol, b=kcs)
    fb.op('JSGte', a=ksleft, b=krs, offset='kr_d')  # still leaves the kit's Solari
    fb.label('kr_drp')
    b.call('hl.types.ArrayObj.splice', res, kn, b.const('i32', 1))
    b.call('hl.types.ArrayObj.push', dids, fb.dyn(idd))
    fb.op('JAlways', offset='kr_d')
    fb.label('kr_end')
    # Cease Fire reserve (Atreides, no Cease Fire started or held): no other Intel operation is offered that leaves the
    # Intel under Cease Fire's price (CF_INTEL; 500 Intel + 500 Solari, income ~0.1 / s: it was never saved for). Kept: Cease
    # Fire itself, the assassination answer, the base-kill kit and a plan member's Supply Drop (as the kit reserve above)
    cfk = b.cast(fb.get(fac, 'kind'), 'String')
    fb.op('JNull', reg=cfk, offset='cr_end')
    fb.op('JNotEq', a=b.call('String.__compare', cfk, fb.dyn(fb.string('Atreides'))), b=b.const('i32', 0),
          offset='cr_end')
    cmm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=cmm, offset='cr_end')
    _cf_present(fb, b, cx, cmm, 'cr_end')
    # The reserve's Intel gap is posted like the kit's (maps KIT_NEED / KIT_KEEP, read by tradegoods.py / trade.py): Intel
    # is earned only by Data Centers (+3 a day each, `building` DataCenter, enemy-region neighbours), counter-intel agents
    # and quests, and Atreides had none for g0-4200 of 144005 (Intel flat at 50 / 175, then +0.1 / s) while holding 20k idle
    # Solari: the goods pass buys the gap with Solari from a partner's idle Intel and gives none of the reserve away. The
    # kit preparer's own post (set above) wins.
    cgk = b.call('haxe.ds.ObjectMap.get', kkm, fb.dyn(fac))
    fb.op('JNotNull', reg=cgk, offset='cr_np')
    b.call('haxe.ds.ObjectMap.set', kkm, fb.dyn(fac), fb.dyn(b.const('f64', CF_INTEL)))
    cgp = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=cgp, a=b.const('f64', CF_INTEL), b=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)))
    fb.op('JSLte', a=cgp, b=b.const('f64', 0), offset='cr_np')
    b.call('haxe.ds.ObjectMap.set', knm, fb.dyn(fac), fb.dyn(cgp))
    fb.label('cr_np')
    cn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cn, src=b.field(res, 'length'))
    b.loop_head('cr_d')  # backwards: removal shifts the tail
    fb.op('JSLte', a=cn, b=b.const('i32', 0), offset='cr_end')
    fb.op('Sub', dst=cn, a=cn, b=b.const('i32', 1))
    ecd = b.call('hl.types.ArrayObj.getDyn', res, cn)
    fb.op('JNull', reg=ecd, offset='cr_d')
    idc = b.cast(fb.get(ecd, 'inf', 'id'), 'String')
    fb.op('JNull', reg=idc, offset='cr_d')
    for keepid in ('MCeaseFire', 'CellSearch') + BK_OPS:
        fb.op('JEq', a=b.call('String.__compare', idc, fb.dyn(fb.string(keepid))), b=b.const('i32', 0), offset='cr_d')
    # a racer's Cells / Assassination (opsbrain/asnrace.py) may spend the reserve, but not while our own base is under real or
    # imminent attack (`bkstate.own_base_siege`, the predicate of every "the base needs its power first" rule): then Cease Fire
    # is what the Intel is for, and they face the same test as every other operation
    for keepid in ('Assassination', 'InfiltrationCells'):
        nk = _uid('crk')
        fb.op('JNotEq', a=b.call('String.__compare', idc, fb.dyn(fb.string(keepid))), b=b.const('i32', 0), offset=nk)
        bks.own_base_siege(fb, b, cx, fac, 'cr_x')
        fb.op('JAlways', offset='cr_d')
        fb.label(nk)
    fb.op('JNotEq', a=b.call('String.__compare', idc, fb.dyn(fb.string('MSupplyDrop'))), b=b.const('i32', 0),
          offset='cr_x')
    fb.op('JTrue', cond=k_ph1, offset='cr_d')  # active campaign PHASE >= 1 keeps its Supply Drop
    bks.plan_level_below(fb, b, cx, fac, 2, 'cr_x')  # a plan member keeps its Supply Drop (the campaign's)
    fb.op('JAlways', offset='cr_d')
    fb.label('cr_x')
    ckc = b.call('logic.faction.MissionManager.getMissionCost', cmm, fb.get(ecd, 'inf'),
                 b.cast(fb.get(ecd, 'targetFaction'), 'ent.Faction'))
    fb.op('JNull', reg=ckc, offset='cr_d')
    kcc = b.call('$HTools.getResAmount', fb.string('Intel'), ckc)
    fb.op('JSLte', a=kcc, b=b.const('f64', 0), offset='cr_d')  # costs no Intel
    kl2 = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=kl2, a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)), b=kcc)
    fb.op('JSGte', a=kl2, b=b.const('f64', CF_INTEL), offset='cr_d')  # still leaves Cease Fire's Intel
    b.call('hl.types.ArrayObj.splice', res, cn, b.const('i32', 1))
    b.call('hl.types.ArrayObj.push', dids, fb.dyn(idc))
    fb.op('JAlways', offset='cr_d')
    fb.label('cr_end')
    # Base-kill high-Intel op reserve (BK_SAVE_OPS, e.g. MInterdictionZone 200): when a level >= 2
    # base-kill member already holds/prepares Supply Drop and has an unlocked, unheld BK_SAVE_OPS candidate in `res`,
    # hold back cheaper ops (such as 100-Intel Gear Sabotage or non-racer Infiltration Cells) that would leave Intel
    # under the cheapest present BK_SAVE_OPS quote, preventing the 100-Intel drain trap.
    bks.plan_level_below(fb, b, cx, fac, 2, 'or_end')
    orm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=orm, offset='or_end')
    mission_present(fb, b, cx, orm, 'MSupplyDrop', 'or_sd')
    fb.op('JAlways', offset='or_end')
    fb.label('or_sd')
    ori = fb.reg(cx.t('f64'))  # minimum positive Intel quote among BK_SAVE_OPS candidates in `res` (0: none)
    fb.op('Mov', dst=ori, src=b.const('f64', 0))
    orj = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=orj, src=b.const('i32', 0))
    b.loop_head('or_q')
    fb.op('JSGte', a=orj, b=b.field(res, 'length'), offset='or_qd')
    elo = b.call('hl.types.ArrayObj.getDyn', res, orj)
    fb.op('Incr', dst=orj)
    fb.op('JNull', reg=elo, offset='or_q')
    info = fb.get(elo, 'inf')
    fb.op('JNull', reg=info, offset='or_q')
    ido = b.cast(fb.get(info, 'id'), 'String')
    fb.op('JNull', reg=ido, offset='or_q')
    or_hit = _uid('orh')
    for saveid in BK_SAVE_OPS:
        fb.op('JEq', a=b.call('String.__compare', ido, fb.dyn(fb.string(saveid))), b=b.const('i32', 0), offset=or_hit)
    fb.op('JAlways', offset='or_q')
    fb.label(or_hit)
    coq = b.call('logic.faction.MissionManager.getMissionCost', orm, info,
                 b.cast(fb.get(elo, 'targetFaction'), 'ent.Faction'))
    fb.op('JNull', reg=coq, offset='or_q')
    oqi = b.call('$HTools.getResAmount', fb.string('Intel'), coq)
    fb.op('JSLte', a=oqi, b=b.const('f64', 0), offset='or_q')
    fb.op('JSLte', a=ori, b=b.const('f64', 0), offset='or_set')
    fb.op('JSGte', a=oqi, b=ori, offset='or_q')
    fb.label('or_set')
    fb.op('Mov', dst=ori, src=oqi)
    fb.op('JAlways', offset='or_q')
    fb.label('or_qd')
    fb.op('JSLte', a=ori, b=b.const('f64', 0), offset='or_end')
    # post KIT_KEEP / KIT_NEED if neither the kit reserve nor Cease Fire reserve already posted one (so trades keep saved Intel)
    ogk = b.call('haxe.ds.ObjectMap.get', kkm, fb.dyn(fac))
    fb.op('JNotNull', reg=ogk, offset='or_np')
    b.call('haxe.ds.ObjectMap.set', kkm, fb.dyn(fac), fb.dyn(ori))
    ogp = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=ogp, a=ori, b=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)))
    fb.op('JSLte', a=ogp, b=b.const('f64', 0), offset='or_np')
    b.call('haxe.ds.ObjectMap.set', knm, fb.dyn(fac), fb.dyn(ogp))
    fb.label('or_np')
    oas = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(fac))
    orn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=orn, src=b.field(res, 'length'))
    b.loop_head('or_d')  # backwards: removal shifts the tail
    fb.op('JSLte', a=orn, b=b.const('i32', 0), offset='or_end')
    fb.op('Sub', dst=orn, a=orn, b=b.const('i32', 1))
    eod = b.call('hl.types.ArrayObj.getDyn', res, orn)
    fb.op('JNull', reg=eod, offset='or_d')
    iddo = b.cast(fb.get(eod, 'inf', 'id'), 'String')
    fb.op('JNull', reg=iddo, offset='or_d')
    for keepid in ('Assassination', 'CellSearch', 'MSupplyDrop', 'MCeaseFire') + BK_OPS + BK_SAVE_OPS:
        fb.op('JEq', a=b.call('String.__compare', iddo, fb.dyn(fb.string(keepid))), b=b.const('i32', 0), offset='or_d')
    # keep InfiltrationCells only while actively racing an assassination target (otherwise 100-Intel drain)
    fb.op('JNull', reg=oas, offset='or_x')
    fb.op('JEq', a=b.call('String.__compare', iddo, fb.dyn(fb.string('InfiltrationCells'))), b=b.const('i32', 0), offset='or_d')
    fb.label('or_x')
    cod = b.call('logic.faction.MissionManager.getMissionCost', orm, fb.get(eod, 'inf'),
                 b.cast(fb.get(eod, 'targetFaction'), 'ent.Faction'))
    fb.op('JNull', reg=cod, offset='or_d')
    oci = b.call('$HTools.getResAmount', fb.string('Intel'), cod)
    fb.op('JSLte', a=oci, b=b.const('f64', 0), offset='or_d')  # costs no Intel
    oleft = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=oleft, a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)), b=oci)
    fb.op('JSGte', a=oleft, b=ori, offset='or_d')  # still leaves the saved op's Intel
    b.call('hl.types.ArrayObj.splice', res, orn, b.const('i32', 1))
    b.call('hl.types.ArrayObj.push', dids, fb.dyn(iddo))
    fb.op('JAlways', offset='or_d')
    fb.label('or_end')
    # Affordability (killplan 144005): vanilla's checkMissions buys nothing unless the Intel stock covers the dearest
    # candidate's Intel price (`maxIntel` over every candidate, affordable or not), then picks by score whatever it can
    # or cannot pay. A 500-Intel want (Awaken the People, Communication Jamming, Toxic Vapors, Cease Fire) therefore froze every
    # 100-Intel op while the stock sat at 300-460 (Fremen, Harkonnen, Smugglers, Atreides: 1-3 casts a match). A candidate
    # whose engine quote exceeds the stock (Intel or Solari) is not offered this pass; the reserves above already removed
    # what must not be bought while saving, so the saved-for op simply waits until it is affordable.
    afm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=afm, offset='af_end')
    afi = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=afi, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)))
    afs = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=afs, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)))
    afn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=afn, src=b.field(res, 'length'))
    b.loop_head('af_d')  # backwards: removal shifts the tail
    fb.op('JSLte', a=afn, b=b.const('i32', 0), offset='af_end')
    fb.op('Sub', dst=afn, a=afn, b=b.const('i32', 1))
    efd = b.call('hl.types.ArrayObj.getDyn', res, afn)
    fb.op('JNull', reg=efd, offset='af_d')
    idf = b.cast(fb.get(efd, 'inf', 'id'), 'String')
    fb.op('JNull', reg=idf, offset='af_d')
    cf_ = b.call('logic.faction.MissionManager.getMissionCost', afm, fb.get(efd, 'inf'),
                 b.cast(fb.get(efd, 'targetFaction'), 'ent.Faction'))
    fb.op('JNull', reg=cf_, offset='af_d')
    fb.op('JSLt', a=afi, b=b.call('$HTools.getResAmount', fb.string('Intel'), cf_), offset='af_x')
    fb.op('JSGte', a=afs, b=b.call('$HTools.getResAmount', fb.string('Solari'), cf_), offset='af_d')
    fb.label('af_x')
    b.call('hl.types.ArrayObj.splice', res, afn, b.const('i32', 1))
    b.call('hl.types.ArrayObj.push', dids, fb.dyn(idf))
    fb.op('JAlways', offset='af_d')
    fb.label('af_end')
    # no Cells / Assassination on a racer whose assassination we stopped on our own progress rate (asnrace.py, map `asnx`)
    xb = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_BLOCK), fb.dyn(fac)), 'ent.Faction')
    fb.op('JNull', reg=xb, offset='ax_end')
    axn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=axn, src=b.field(res, 'length'))
    b.loop_head('ax_d')
    fb.op('JSLte', a=axn, b=b.const('i32', 0), offset='ax_end')
    fb.op('Sub', dst=axn, a=axn, b=b.const('i32', 1))
    exd = b.call('hl.types.ArrayObj.getDyn', res, axn)
    fb.op('JNull', reg=exd, offset='ax_d')
    idx = b.cast(fb.get(exd, 'inf', 'id'), 'String')
    fb.op('JNull', reg=idx, offset='ax_d')
    fb.op('JNotEq', a=b.cast(fb.get(exd, 'targetFaction'), 'ent.Faction'), b=xb, offset='ax_d')
    ax_hit = _uid('axh')
    for xid in ('Assassination', 'InfiltrationCells'):
        fb.op('JEq', a=b.call('String.__compare', idx, fb.dyn(fb.string(xid))), b=b.const('i32', 0), offset=ax_hit)
    fb.op('JAlways', offset='ax_d')
    fb.label(ax_hit)
    b.call('hl.types.ArrayObj.splice', res, axn, b.const('i32', 1))
    b.call('hl.types.ArrayObj.push', dids, fb.dyn(idx))
    fb.op('JAlways', offset='ax_d')
    fb.label('ax_end')
    # Pre-assassination Intel/Solari bank (asnrace.py, killplan 164535, Match #57 P0-2a): active only while
    # `ASN_TARGET[fac]` is set, `!isAssassinating()`, and `Assassination` is not yet started/held.
    # - Committed pre-assassination (`>= 2` planted InfiltrationCells on `ab`): protect the full `Assassination`
    #   Intel and Solari reserve (live quote or 500 Intel / 1,000 Solari) against non-essential tactical ops even
    #   BEFORE `Assassination` appears in `res`.
    # - Slack gate (`ab_cells < 2` or surplus above reserve): when `REAL_ETA[ab] < ETA_MAX`, drop any Intel op whose
    #   Intel cost pushes `emit_need` past `REAL_ETA[ab]`.
    # Kept: Assassination, InfiltrationCells, CellSearch, MCeaseFire, BK_OPS, and MSupplyDrop when `absd` holds.
    fb.op('JTrue', cond=is_asn, offset='ab_end')
    ab = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(fac)), 'ent.Faction')
    fb.op('JNull', reg=ab, offset='ab_end')
    abm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=abm, offset='ab_end')
    mission_present(fb, b, cx, abm, 'Assassination', 'ab_end')
    ab_cells = fb.reg(cx.t('i32'))
    fb.op('Call2', dst=ab_cells, fun=_get_cell_count_fn(cx, new_ids), arg0=fac, arg1=ab)
    ab_save = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ab_save, value=False)
    fb.op('JSLt', a=ab_cells, b=b.const('i32', 2), offset='ab_sc')
    fb.op('Bool', dst=ab_save, value=True)
    fb.label('ab_sc')
    ab_has_eta = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ab_has_eta, value=False)
    abd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=abd, src=b.const('f64', bks.ETA_MAX))
    abe = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), fb.dyn(ab))
    fb.op('JNull', reg=abe, offset='ab_ec')
    fb.op('SafeCast', dst=abd, src=abe)
    fb.op('JSGte', a=abd, b=b.const('f64', bks.ETA_MAX), offset='ab_ec')
    fb.op('Bool', dst=ab_has_eta, value=True)
    fb.label('ab_ec')
    fb.op('JTrue', cond=ab_save, offset='ab_go')
    fb.op('JFalse', cond=ab_has_eta, offset='ab_end')
    fb.label('ab_go')
    ab_ri = fb.reg(cx.t('f64'))
    ab_rs = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ab_ri, src=b.const('f64', 0))
    fb.op('Mov', dst=ab_rs, src=b.const('f64', 0))
    fb.op('JFalse', cond=ab_save, offset='ab_rc')
    ab_cfn = _get_asn_cost_fn(cx, new_ids)
    fb.op('Call3', dst=ab_ri, fun=ab_cfn, arg0=abm, arg1=ab, arg2=b.const('i32', 0))
    fb.op('Call3', dst=ab_rs, fun=ab_cfn, arg0=abm, arg1=ab, arg2=b.const('i32', 1))
    fb.label('ab_rc')
    ab_ci = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL))
    ab_cs = b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))
    # exempt MSupplyDrop when sdwant / DROP_CAMP is fresh OR when fac has a live base-kill campaign
    # (`lvl2` / PLAN_LEVEL >= 2 or `k_ph1` / PHASE >= 1) and holds 0 started/complete MSupplyDrop ops
    # so assassination / InfiltrationCells Intel holds never starve an active campaign (Match #53 g=6790..7195)
    absd = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=absd, value=False)
    ab_t = b.field(state, 'time')
    ab_q = fb.reg(cx.t('f64'))
    for mp_name, ttl in (('sdwant', SD_WANT_T), (bks.DROP_CAMP, SD_FRESH)):
        sk_sd = _uid('abs')
        sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mp_name), fb.dyn(fac))
        fb.op('JNull', reg=sv, offset=sk_sd)
        fb.op('SafeCast', dst=ab_q, src=sv)
        fb.op('Sub', dst=ab_q, a=ab_t, b=ab_q)
        fb.op('JSGt', a=ab_q, b=b.const('f64', ttl), offset=sk_sd)
        fb.op('Bool', dst=absd, value=True)
        fb.label(sk_sd)
    ab_co, ab_cd = _uid('abco'), _uid('abcd')
    fb.op('JTrue', cond=absd, offset=ab_cd)
    fb.op('JTrue', cond=lvl2, offset=ab_co)
    fb.op('JFalse', cond=k_ph1, offset=ab_cd)
    fb.label(ab_co)
    mission_present(fb, b, cx, abm, 'MSupplyDrop', ab_cd)
    fb.op('Bool', dst=absd, value=True)
    fb.label(ab_cd)
    abn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=abn, src=b.field(res, 'length'))
    b.loop_head('ab_d')
    fb.op('JSLte', a=abn, b=b.const('i32', 0), offset='ab_end')
    fb.op('Sub', dst=abn, a=abn, b=b.const('i32', 1))
    abl = b.call('hl.types.ArrayObj.getDyn', res, abn)
    fb.op('JNull', reg=abl, offset='ab_d')
    abi = b.cast(fb.get(abl, 'inf', 'id'), 'String')
    fb.op('JNull', reg=abi, offset='ab_d')
    for keepid in ('Assassination', 'InfiltrationCells', 'CellSearch', 'MCeaseFire') + BK_OPS:
        fb.op('JEq', a=b.call('String.__compare', abi, fb.dyn(fb.string(keepid))), b=b.const('i32', 0), offset='ab_d')
    ab_nsd = _uid('absd')
    fb.op('JFalse', cond=absd, offset=ab_nsd)
    fb.op('JEq', a=b.call('String.__compare', abi, fb.dyn(fb.string('MSupplyDrop'))), b=b.const('i32', 0), offset='ab_d')
    fb.label(ab_nsd)
    abc = b.call('logic.faction.MissionManager.getMissionCost', abm, fb.get(abl, 'inf'),
                 b.cast(fb.get(abl, 'targetFaction'), 'ent.Faction'))
    fb.op('JNull', reg=abc, offset='ab_d')
    abq = b.call('$HTools.getResAmount', fb.string('Intel'), abc)
    fb.op('JFalse', cond=ab_save, offset='ab_eta')
    ab_left = fb.reg(cx.t('f64'))
    fb.op('JSLte', a=abq, b=b.const('f64', 0), offset='ab_sol')
    fb.op('Sub', dst=ab_left, a=ab_ci, b=abq)
    fb.op('JSLt', a=ab_left, b=ab_ri, offset='ab_drop')
    fb.label('ab_sol')
    ab_sq = b.call('$HTools.getResAmount', fb.string('Solari'), abc)
    fb.op('JSLte', a=ab_sq, b=b.const('f64', 0), offset='ab_eta')
    fb.op('Sub', dst=ab_left, a=ab_cs, b=ab_sq)
    fb.op('JSLt', a=ab_left, b=ab_rs, offset='ab_drop')
    fb.label('ab_eta')
    fb.op('JFalse', cond=ab_has_eta, offset='ab_d')
    fb.op('JSLte', a=abq, b=b.const('f64', 0), offset='ab_d')  # costs no Intel
    abx = fb.reg(cx.t('f64'))
    emit_need(fb, b, cx, fac, abq, abx)
    fb.op('JSGte', a=abd, b=abx, offset='ab_d')  # still on time with it bought
    fb.label('ab_drop')
    b.call('hl.types.ArrayObj.splice', res, abn, b.const('i32', 1))
    b.call('hl.types.ArrayObj.push', dids, fb.dyn(abi))
    fb.op('JAlways', offset='ab_d')
    fb.label('ab_end')
    # Active assassination Intel reserve (Match #64 P1-1): while `spm.isAssassinating()`:
    #  1) If Assassin training is unlocked (`SpyingLogistic` / `PhysicalWiring`) and 0 Assassin units are living or
    #     queued at mainBase, reserve the Assassin recruit price (`ASN_UNIT_INTEL` 200, or 100 with `NegotiationTactics`).
    #  2) If the active assassination is detected OR has <= 2 remaining cells (`ic <= 2`), reserve at least
    #     `ASN_ACTIVE_INTEL` (150 Intel) even while >= 1 Assassin is alive so non-emergency combat ops (e.g.
    #     `MGearSabotage`) cannot drain the last Intel needed for upkeep and emergency Assassin replacement.
    # CellSearch, InfiltrationCells, MSupplyDrop, and MDefenseSabotage stay exempt.
    aur_spm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=aur_spm, offset='aur_end')
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinating', aur_spm), offset='aur_end')
    aur_keep = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=aur_keep, src=b.const('f64', 0))
    aur_dvl = b.call('ent.Faction.get_developments', fac)
    fb.op('JNull', reg=aur_dvl, offset='aur_act')
    fb.op('JTrue', cond=b.call('logic.faction.Developments.has', aur_dvl, fb.string('SpyingLogistic')),
          offset='aur_dvok')
    fb.op('JFalse', cond=b.call('logic.faction.Developments.has', aur_dvl, fb.string('PhysicalWiring')),
          offset='aur_act')
    fb.label('aur_dvok')
    aur_arr, aur_len = _my_armies(fb, b, fac, 'aur_qchk')
    aur_ai = fb.reg(cx.t('i32'))
    aur_a = _army_loop(fb, b, aur_arr, aur_len, aur_ai, 'aur_al', 'aur_qchk', transported=True)
    _has_trait(fb, b, cx, aur_a, 'Assassin_Trait', 'aur_act')
    fb.op('JAlways', offset='aur_al')
    fb.label('aur_qchk')
    aur_mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=aur_mb, offset='aur_cost')
    aur_q = b.call('ent.Structure.getRecruiting', aur_mb, fb.string('Assassin'))
    fb.op('JNull', reg=aur_q, offset='aur_cost')
    fb.op('JSGt', a=b.field(aur_q, 'length'), b=b.const('i32', 0), offset='aur_act')
    fb.label('aur_cost')
    fb.op('Mov', dst=aur_keep, src=b.const('f64', ASN_UNIT_INTEL))
    fb.op('JFalse', cond=b.call('logic.faction.Developments.has', aur_dvl, fb.string('NegotiationTactics')),
          offset='aur_act')
    fb.op('Mov', dst=aur_keep, src=b.const('f64', ASN_UNIT_INTEL_DISC))
    fb.label('aur_act')
    aur_ic = b.call('logic.faction.SpyManager.getAssassinationInfiltrationCellCount', aur_spm)
    fb.op('JSLte', a=aur_ic, b=b.const('i32', 2), offset='aur_flr')
    aur_tgt = b.call('logic.faction.SpyManager.getAssassinationTarget', aur_spm)
    fb.op('JNull', reg=aur_tgt, offset='aur_chk')
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinatingTargetDetected', aur_spm, aur_tgt),
          offset='aur_chk')
    fb.label('aur_flr')
    fb.op('JSGte', a=aur_keep, b=b.const('f64', ASN_ACTIVE_INTEL), offset='aur_chk')
    fb.op('Mov', dst=aur_keep, src=b.const('f64', ASN_ACTIVE_INTEL))
    fb.label('aur_chk')
    fb.op('JSLte', a=aur_keep, b=b.const('f64', 0), offset='aur_end')
    aur_gk = b.call('haxe.ds.ObjectMap.get', kkm, fb.dyn(fac))
    fb.op('JNotNull', reg=aur_gk, offset='aur_filt')
    b.call('haxe.ds.ObjectMap.set', kkm, fb.dyn(fac), fb.dyn(aur_keep))
    fb.label('aur_filt')
    aur_mm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=aur_mm, offset='aur_end')
    aur_int = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL))
    aur_n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=aur_n, src=b.field(res, 'length'))
    b.loop_head('aur_d')
    fb.op('JSLte', a=aur_n, b=b.const('i32', 0), offset='aur_end')
    fb.op('Sub', dst=aur_n, a=aur_n, b=b.const('i32', 1))
    aur_el = b.call('hl.types.ArrayObj.getDyn', res, aur_n)
    fb.op('JNull', reg=aur_el, offset='aur_d')
    aur_id = b.cast(fb.get(aur_el, 'inf', 'id'), 'String')
    fb.op('JNull', reg=aur_id, offset='aur_d')
    for keepid in ('CellSearch', 'InfiltrationCells', 'MSupplyDrop', 'MDefenseSabotage'):
        fb.op('JEq', a=b.call('String.__compare', aur_id, fb.dyn(fb.string(keepid))), b=b.const('i32', 0),
              offset='aur_d')
    aur_c = b.call('logic.faction.MissionManager.getMissionCost', aur_mm, fb.get(aur_el, 'inf'),
                   b.cast(fb.get(aur_el, 'targetFaction'), 'ent.Faction'))
    fb.op('JNull', reg=aur_c, offset='aur_d')
    aur_ci = b.call('$HTools.getResAmount', fb.string('Intel'), aur_c)
    fb.op('JSLte', a=aur_ci, b=b.const('f64', 0), offset='aur_d')
    aur_left = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=aur_left, a=aur_int, b=aur_ci)
    fb.op('JSGte', a=aur_left, b=aur_keep, offset='aur_d')
    b.call('hl.types.ArrayObj.splice', res, aur_n, b.const('i32', 1))
    b.call('hl.types.ArrayObj.push', dids, fb.dyn(aur_id))
    fb.op('JAlways', offset='aur_d')
    fb.label('aur_end')
    # Prioritize MSupplyDrop over non-critical ops when (lvl2 or k_ph1), 0 MSupplyDrop held/started, and it is in `res`.
    fb.op('JTrue', cond=lvl2, offset='sdp_c')
    fb.op('JFalse', cond=k_ph1, offset='sdp_e')
    fb.label('sdp_c')
    sdm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=sdm, offset='sdp_e')
    mission_present(fb, b, cx, sdm, 'MSupplyDrop', 'sdp_e')
    _keep_only_when(fb, b, cx, res, dids, 'MSupplyDrop',
                    ('MSupplyDrop', 'MDefenseSabotage', 'CellSearch', 'InfiltrationCells', 'Assassination'), 'sdp')
    # `opbuy` (OPB_LOG per faction): the candidates vanilla may buy from now
    # The row is read at the first call after its timer, where vanilla has bought what was affordable one call earlier, so a
    # periodic row alone showed `cand` [] all match (20261218-164535, 236 rows). It is also written when the offer changed (the
    # candidate or drop count differs from the last row: what was offered, what the filters dropped), at most every OPB_CHG s
    osg = fb.reg(cx.t('i32'))
    fb.op('Mul', dst=osg, a=b.field(res, 'length'), b=b.const('i32', 64))
    fb.op('Add', dst=osg, a=osg, b=b.field(dids, 'length'))
    osm = _global_map(fb, b, cx, 'opbs')
    oov = b.call('haxe.ds.ObjectMap.get', osm, fb.dyn(fac))
    fb.op('JNull', reg=oov, offset='ob_chg')
    ooi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ooi, src=oov)
    fb.op('JEq', a=ooi, b=osg, offset='ob_per')
    fb.label('ob_chg')
    _throttle(fb, b, cx, 'opbuy2', fac, OPB_CHG, 'ob_per')
    b.call('haxe.ds.ObjectMap.set', osm, fb.dyn(fac), fb.dyn(osg))
    fb.op('JAlways', offset='ob_log')
    fb.label('ob_per')
    _throttle(fb, b, cx, 'opbuy', fac, OPB_LOG, 'end')
    fb.label('ob_log')
    ids = _new_array(fb, b, cx)
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('lg')
    fb.op('JSGte', a=i, b=b.field(res, 'length'), offset='lgd')
    el2 = b.call('hl.types.ArrayObj.getDyn', res, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=el2, offset='lg')
    b.call('hl.types.ArrayObj.push', ids, fb.get(el2, 'inf', 'id'))
    fb.op('JAlways', offset='lg')
    fb.label('lgd')
    # the engine's quote of the Assassination candidate (`MissionManager.getMissionCost`: data cost with the
    # replacements, e.g. Nefarious Contacts) and its target: 0 / null when it is not a candidate
    aqi, aqs = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    atf = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=aqi, src=b.const('f64', 0))
    fb.op('Mov', dst=aqs, src=b.const('f64', 0))
    fb.op('Null', dst=atf)
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('aq')
    fb.op('JSGte', a=i, b=b.field(res, 'length'), offset='aqd')
    elq = b.call('hl.types.ArrayObj.getDyn', res, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=elq, offset='aq')
    idq = b.cast(fb.get(elq, 'inf', 'id'), 'String')
    fb.op('JNull', reg=idq, offset='aq')
    fb.op('JNotEq', a=b.call('String.__compare', idq, fb.dyn(fb.string('Assassination'))), b=b.const('i32', 0),
          offset='aq')
    mmq = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=mmq, offset='aqd')
    fb.op('Mov', dst=atf, src=b.cast(fb.get(elq, 'targetFaction'), 'ent.Faction'))
    cq = b.call('logic.faction.MissionManager.getMissionCost', mmq, fb.get(elq, 'inf'), atf)
    fb.op('JNull', reg=cq, offset='aqd')
    fb.op('Mov', dst=aqi, src=b.call('$HTools.getResAmount', fb.string('Intel'), cq))
    fb.op('Mov', dst=aqs, src=b.call('$HTools.getResAmount', fb.string('Solari'), cq))
    fb.label('aqd')
    _log_ev(fb, b, cx, helpers, 'opbuy', [('f', fb.get(fac, 'kind')), ('cand', ids), ('drop', dids),
                                          ('intel', b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL))),
                                          ('sol', b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI))),
                                          ('as', fb.get(atf, 'kind')), ('aqi', aqi), ('aqs', aqs), ('kr', kri), ('due', due)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    caller = cx.fn('logic.ai.Spying.checkMissions')
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'opsbuy: expected 1 getAllPossibleMissions call in checkMissions, found {len(sites)}')
    gate_site(cx, sites[0], w, new_ids, 0, ('f',))  # rules/vgate.py
    # P0-1 (Match #57): vanilla `Spying.checkMissions` op 141 returns early on `f.spyManager.isAssassinating()`
    # before calling `getAllPossibleMissions`, causing 700-800 s complete op-buying blackouts during active
    # assassinations. Bypass that single gate for modded factions while preserving VANILLA_FACTIONS via `gate_site`
    # on `SpyManager.owner`; our `getAllPossibleMissions` wrapper above explicitly drops any `Assassination`
    # candidate while `isAssassinating()` and reserves Assassin recruit Intel (`aur_end`).
    orig_isa = cx.fn('logic.faction.SpyManager.isAssassinating')
    ft_isa = cx.code.types[orig_isa.type.value].definition
    fb_isa = FB(cx, [a.value for a in ft_isa.args], ft_isa.ret.value, fun_type=orig_isa.type.value)
    r_false = fb_isa.reg(cx.t('bool'))
    fb_isa.op('Bool', dst=r_false, value=False)
    fb_isa.op('Ret', ret=r_false)
    w_isa = fb_isa.build()
    new_ids.add(w_isa)
    isa_sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
                 and op.df['fun'].value == orig_isa.findex.value]
    if len(isa_sites) != 1:
        raise ValueError(f'opsbuy: expected 1 isAssassinating call in checkMissions, found {len(isa_sites)}')
    gate_site(cx, isa_sites[0], w_isa, new_ids, 0, ('owner',))
    return {'opsbuy': 1}
