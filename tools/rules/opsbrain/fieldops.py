"""Locked-in base-kill operation gates, EMP base-kill ops, and field-battle / border-siege combat ops.

Extracted from opsbrain/casting.py to keep casting.py well within the 1,300-line module limit and share helpers cleanly:
  - `_bk_live_go`, `_bk_cd`: campaign Phase-2 liveness and per-base OPS_DUR cooldown checks.
  - `_bk_wave_arrival`: locked-in base-contact gate requiring committed STRIKE, >= BK_OP_MIN_ARMIES (3) non-harvester
    wave armies inside `rad`, and:
      * when `require_base_hit=False` (MGearSabotage / MEMPBomb / MInterdictionZone): >= BK_OP_MIN_LOCK (2) actively
        fighting (`isFighting` or `getFightingTarget != null`) inside `rad` (base OR screening defenders).
      * when `require_base_hit=True` (MDefenseSabotage): >= BK_OP_MIN_BASE (1) directly attacking `blbe`, OR
        >= BK_OP_MIN_HIT (2) actively fighting inside BASE_HIT_R (75u) during a live STRIKE — preventing screening
        defenders at 65..90u from deadlocking the breach kit while still blocking shuffling-edge waste (Match #32).
  - `_bk_corrino_ops`, `_pick_iz_village`: re-exported from `rules/factions/corrino/operations.py`.
  - `_bk_emp_op`: MEMPBomb (-50% Main Base / MissileBattery / mechanical attack speed) on the base zone during a
    locked-in Phase-2 assault.
  - `_field_fight_ops`: Warzone field-battle triggers (`>= 3v3` normal, or `>= 2` own armies with `H >= 100k` / `>= 2`
    enemies when Intel is abundant `>= 300` or holding `>= 3` ready ops outside `MDefenseSabotage` reserve — including
    favorable `bal > OPS_B_HI` major fights) for MEMPBomb, MGearSabotage, MScavengerTeam, and Corrino
    MInterdictionZone (within FIELD_IZ_R).
  - `_field_foot_siege_ops`: border-siege / direct-commanded foothold (`FOOT_ANNEX`) and abundant-ops enemy-village
    `Annex`/`Liberate` siege triggers for MGearSabotage, MEMPBomb, MScavengerTeam, and Corrino MInterdictionZone
    outside a live Phase-2 base go (keeps MDefenseSabotage 100% locked to committed Main Base breaches).
  - `_basedef_ops`: own-Main-Base siege defense (faction-neutral) casting held defensive ops (MCommunicationJamming,
    MEMPBomb, MPoisonReserves, MToxicVapors, MCombatDrugs, MSandCloak, and Corrino MInterdictionZone on the
    besieger's nearby Airfield/Refinery) with `why='basedef'` (excludes MGearSabotage whose `apply.alignment=Enemy`
    forbids own zones).
"""
from rules import bkstate as bks
from rules.armyclaims import _bk_target
from rules.common import (
    ACTION, ATTR_NOFIGHT, B, BK_LIVE_T, FB, MILITARY, REGROUP, RES_INTEL, _army_loop, _global_map, _map_val,
    _my_armies, _state, _uid, game_rows,
)
from rules.factions.corrino.operations import (  # noqa: F401
    FIELD_IZ_R, _bk_corrino_ops, _pick_iz_village,
)

BREACH_R = 95.0        # base-kill ops engagement ring (tightened from 100 so units are committed, not approaching)
BASE_HIT_R = 75.0      # base-contact ring (gun range 80 minus 5u margin: excludes 81-83u shuffling units)
BK_OP_MIN_ARMIES = 3   # minimum non-harvester wave armies inside `rad`
BK_OP_MIN_HIT = 2      # minimum wave armies actively fighting inside BASE_HIT_R (screened-base breach fallback)
BK_OP_MIN_LOCK = 2     # minimum wave armies actively fighting inside `rad` (base or screening defenders)
BK_OP_MIN_BASE = 1     # minimum wave armies directly attacking the Main Base (`getFightingTarget == blbe`) for MDefenseSabotage
FIELD_OP_MIN_N = 3      # field-battle / border-siege ops: >= 3 own combat armies (and >= 3 visible enemies in normal mode)
FIELD_ABUND_INTEL = 300.0  # Intel floor for abundant-ops major field-battle casting (outside Phase >= 1 kit reserve)
FIELD_P0_INTEL = 150.0     # Intel floor for Phase-0 field-battle / siege casting of held tactical ops (outside Phase >= 1 kit reserve)
FIELD_ABUND_OPS = 3     # unused complete ops floor for abundant-ops major field-battle casting
FIELD_MAJOR_H = 100000.0  # visible enemy power H threshold for abundant-ops major field battle
FIELD_ABUND_MIN_N = 2   # min own combat armies for abundant-ops major field battle / foothold siege
OPS_DUR_F = 90         # s: operation duration (matches casting.OPS_DUR)
BASEDEF_R = 110.0       # own-base siege defense scan radius around owned Main Base
BASEDEF_HOST_MIN = 3    # unconditional own-base siege trigger: >= 3 hostile armies within BASEDEF_R
BASEDEF_DMG_HOST_MIN = 2  # damaged own-base siege trigger: >= 2 hostile armies when lifeRatio < BASEDEF_DMG_LR
BASEDEF_DMG_LR = 0.97   # lifeRatio threshold for damaged own-base siege trigger
BASEDEF_HOST_POWER = 150000.0  # hostile combat power floor for defensive Poison/Vapors/Drugs/Jam on own Main Base
BASEDEF_INF_MIN = 2     # minimum own/ally non-mechanical defenders within BASEDEF_R to cast MCombatDrugs
BASEDEF_VAP_MIN = 100000.0  # minimum hostile non-mechanical power in base zone to cast MToxicVapors
BASEDEF_VAP_RATIO = 2.0  # enemy non-mech power must be >= 2x friendly non-mech power in base zone for MToxicVapors


def _build_zone_guns(cx):
    """Return hostile gun power affected by both regional operations, measured at the fight or siege target."""
    from rules.world import _build_cover1

    # Both traits target MissileBattery on the stock data. Other armed buildings (e.g. NeuralNode)
    # influence the battle forecast but do not justify either operation.
    effects = {row['id']: row for row in game_rows('trait', False) if row.get('id') in ('TGearSabotage', 'TEMPBomb')}

    def targets(tid):
        return {a['target']['building'] for a in effects.get(tid, {}).get('attributes') or []
                if a.get('ref') == 'TBuilding_GainTTrait2' and (a.get('target') or {}).get('building')}

    kinds = targets('TGearSabotage') & targets('TEMPBomb')
    guns = cx.emit_once('op_cover1', lambda ctx: _build_cover1(ctx, building_kinds=kinds))
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Zone'), cx.t('ent.Entity')], cx.t('f64'))
    b = B(fb)
    fac, zone, ref = 0, 1, 2
    result = b.var_f64(0)
    guard = fb.try_()
    fb.op('JNull', reg=zone, offset='done')
    fb.op('JNull', reg=ref, offset='done')
    owner = b.field(zone, 'owner')
    fb.op('JNull', reg=owner, offset='done')
    fb.op('JEq', a=owner, b=fac, offset='done')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), fac, owner), offset='done')
    s = fb.reg(cx.t('ent.Structure'))
    fb.op('Mov', dst=s, src=b.call('ent.Zone.getVillage', zone))
    fb.op('JNotNull', reg=s, offset='check')
    # Main-base regions have no village. Match the exact region, including Corrino's forward bases.
    bases = b.field(owner, 'mainBases')
    fb.op('JNull', reg=bases, offset='done')
    i = b.var_i32(0)
    b.loop_head('base')
    fb.op('JSGte', a=i, b=b.field(bases, 'length'), offset='done')
    fb.op('Mov', dst=s, src=b.cast(b.call('hl.types.ArrayObj.getDyn', bases, i), 'ent.Structure'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset='base')
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', s, fac), offset='base')
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', s), b=zone, offset='base')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', s), offset='base')
    fb.label('check')
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', s, fac), offset='done')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', s), b=owner, offset='done')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', s), offset='done')
    power = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=power, fun=guns, arg0=ref, arg1=s, arg2=b.var_null('hl.types.ArrayObj'))
    fb.op('JSLte', a=power, b=b.const('f64', 0), offset='done')
    fb.op('Mov', dst=result, src=power)
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=result)
    return fb.build()


def _zone_guns(fb, cx, fac, zone, ref, dst):
    fb.op('Call3', dst=dst, fun=cx.emit_once('op_zone_guns', _build_zone_guns), arg0=fac, arg1=zone, arg2=ref)


def _bk_live_phase(fb, b, cx, kbe, t, ct, miss):
    """Read the phase only for a base that a campaign member has visited recently."""
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(kbe))
    fb.op('JNull', reg=pv, offset=miss)
    pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=pi, src=pv)
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.SEEN), fb.dyn(kbe))
    fb.op('JNull', reg=sv, offset=miss)
    fb.op('SafeCast', dst=ct, src=sv)
    fb.op('Sub', dst=ct, a=t, b=ct)
    fb.op('JSLt', a=ct, b=b.const('f64', 0), offset=miss)
    fb.op('JSGt', a=ct, b=b.const('f64', BK_LIVE_T), offset=miss)
    return pi


def _bk_live_go(fb, b, cx, kbe, t, ct, miss):
    pi = _bk_live_phase(fb, b, cx, kbe, t, ct, miss)
    fb.op('JNotEq', a=pi, b=b.const('i32', 2), offset=miss)


def _bk_cd(fb, b, mp, kbe, t, ct, miss, go_lbl):
    """Jump to `miss` if map `mp` recorded a cast on `kbe` less than OPS_DUR_F ago; else place `go_lbl`."""
    cv = b.call('haxe.ds.ObjectMap.get', mp, fb.dyn(kbe))
    fb.op('JNull', reg=cv, offset=go_lbl)
    fb.op('SafeCast', dst=ct, src=cv)
    fb.op('Sub', dst=ct, a=t, b=ct)
    fb.op('JSLt', a=ct, b=b.const('f64', OPS_DUR_F), offset=miss)
    fb.label(go_lbl)


def _bk_wave_arrival(fb, b, cx, state, bkl, blbe, loop, miss, end, *,
                     march_ok=False, rad=BREACH_R, require_strike=True, require_base_hit=False):
    """Locked-in base-kill gate: require committed strike (`STRIKE[blbe]`) when `require_strike`, then scan live
    non-harvester at-war wave armies of this exact base and go (plus `march_member` when `march_ok`) and fall through with
    closest `(best_a, best_d)` only when the force is genuinely locked in on `blbe`:
      - n_in >= BK_OP_MIN_ARMIES (3) within `rad`
      - if `require_base_hit=False` (MGearSabotage / MEMPBomb / MInterdictionZone):
        n_lock >= BK_OP_MIN_LOCK (2) actively fighting (`isFighting` or `getFightingTarget != null`) within `rad`,
        whether fighting the base OR screening defenders.
      - if `require_base_hit=True` (MDefenseSabotage):
        n_base >= BK_OP_MIN_BASE (1) directly attacking `blbe` (`getFightingTarget == blbe`), OR
        n_hit >= BK_OP_MIN_HIT (2) actively fighting inside BASE_HIT_R (75u) during a live `STRIKE`."""
    if require_strike:
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(blbe)), offset=miss)
    bsa = b.field(state, 'armies')
    fb.op('JNull', reg=bsa, offset=end)
    u = _uid('bwa')
    i0 = b.const('i32', 0)
    n_in, n_hit, n_lock, n_base, bak = (fb.reg(cx.t('i32')) for _ in range(5))
    for r in (n_in, n_hit, n_lock, n_base):
        fb.op('Mov', dst=r, src=i0)
    best_a = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=best_a)
    baxe = fb.reg(cx.t('ent.Entity'))
    best_d, bdd, bgq = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=best_d, src=b.const('f64', 1e9))
    m_gt = _global_map(fb, b, cx, bks.GO_TIME)
    go = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.GO), blbe, miss)
    bax = _army_loop(fb, b, bsa, b.field(bsa, 'length'), bak, loop, u + 'd')
    fb.op('JNotNull', reg=b.field(bax, 'harvestComponent'), offset=loop)
    bao = b.call('ent.Entity.get_owner', bax)
    fb.op('JNull', reg=bao, offset=loop)
    fb.op('JEq', a=bao, b=bkl, offset=loop)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, bao, bkl), offset=loop)
    if march_ok:
        bks.march_member(fb, b, cx, bax, u + 'y', u + 'w', be=blbe, fac=bao)
        fb.label(u + 'w')
    bwl = bks.wave_left(fb, b, cx, bax, loop)
    bgt = b.call('haxe.ds.ObjectMap.get', m_gt, fb.dyn(bao))
    fb.op('JNull', reg=bgt, offset=loop)
    fb.op('SafeCast', dst=bgq, src=bgt)
    # GO_TIME belongs to the owner, WAVE_LEFT to the army. Neither identifies the base.
    # A previous go or a nearby strike on another base must not unlock this wave's kit.
    fb.op('JNotEq', a=bgq, b=go, offset=loop)
    fb.op('JSLt', a=bwl, b=bgq, offset=loop)
    bks.same_base(fb, b, cx, fb.dyn(bao), blbe, loop)
    level = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PLAN_LEVEL), bao, loop, typ='i32')
    fb.op('JSLt', a=level, b=b.const('i32', 2), offset=loop)
    target = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(bao))
    fb.op('JNotEq', a=target, b=fb.dyn(bkl), offset=loop)
    if march_ok:
        fb.label(u + 'y')
    fb.op('Mov', dst=baxe, src=bax)
    fb.op('Mov', dst=bdd, src=b.call('ent.Entity.getDistTo', baxe, blbe))
    fb.op('JSGt', a=bdd, b=b.const('f64', rad), offset=loop)
    fb.op('Incr', dst=n_in)
    ft = b.call('ent.Entity.getFightingTarget', baxe)
    is_fg = b.call('ent.Entity.isFighting', baxe)
    fb.op('JTrue', cond=is_fg, offset=u + 'fg')
    fb.op('JNull', reg=ft, offset=u + 'bd')
    fb.label(u + 'fg')
    fb.op('Incr', dst=n_lock)
    fb.op('JNotEq', a=ft, b=blbe, offset=u + 'nb')
    fb.op('Incr', dst=n_base)
    fb.label(u + 'nb')
    fb.op('JSGt', a=bdd, b=b.const('f64', BASE_HIT_R), offset=u + 'bd')
    fb.op('Incr', dst=n_hit)
    fb.label(u + 'bd')
    fb.op('JSGte', a=bdd, b=best_d, offset=loop)
    fb.op('Mov', dst=best_d, src=bdd)
    fb.op('Mov', dst=best_a, src=bax)
    fb.op('JAlways', offset=loop)
    fb.label(u + 'd')
    fb.op('JSLt', a=n_in, b=b.const('i32', BK_OP_MIN_ARMIES), offset=miss)
    if require_base_hit:
        fb.op('JSGte', a=n_base, b=b.const('i32', BK_OP_MIN_BASE), offset=u + 'ok')
        if not require_strike:
            fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(blbe)),
                  offset=miss)
        fb.op('JSLt', a=n_hit, b=b.const('i32', BK_OP_MIN_HIT), offset=miss)
        fb.label(u + 'ok')
    else:
        fb.op('JSLt', a=n_lock, b=b.const('i32', BK_OP_MIN_LOCK), offset=miss)
    fb.op('JNull', reg=best_a, offset=miss)
    return best_a, best_d


def _bk_emp_op(fb, b, cx, o_, lst, fac, t, state, opblock):
    """Base-kill MEMPBomb (-50% Main Base / mechanical attack speed, 90 s) on leader's base zone once the wave is
    genuinely locked in (`_bk_wave_arrival`, `rad=BREACH_R`). Cooldown OPS_DUR_F in map `bcemp`."""
    g = fb.try_()
    kl = _bk_target(fb, b, cx, fac, 'be_end')
    kbe = bks.camp_base(fb, b, cx, fac, kl, 'be_end')
    memp = o_.held(lst, 'MEMPBomb', 'be_end')
    ct = fb.reg(cx.t('f64'))
    _bk_live_go(fb, b, cx, kbe, t, ct, 'be_end')
    bcemp = _global_map(fb, b, cx, 'bcemp')
    _bk_cd(fb, b, bcemp, kbe, t, ct, 'be_end', 'be_go')
    kz = b.call('ent.Entity.get_zone', kbe)
    fb.op('JNull', reg=kz, offset='be_end')
    o_.attr(kz, opblock, 'be_end')
    o_.attr(kz, ATTR_NOFIGHT, 'be_end')
    o_.ztrait(kz, 'TEMPBomb', 'be_end')
    eax, ed = _bk_wave_arrival(fb, b, cx, state, kl, kbe, 'be_a', 'be_end', 'be_end', rad=BREACH_R)
    o_.cast('MEMPBomb', memp, 'basekill', 'be_end', zone=kz, extra=[('a', eax), ('d', ed)])
    b.call('haxe.ds.ObjectMap.set', bcemp, fb.dyn(kbe), fb.dyn(t))
    fb.label('be_end')
    fb.end_try(g)


def _abundant_ops(fb, b, cx, lst, fac):
    """bool register: True when `fac` has abundant Intel (>= FIELD_ABUND_INTEL), holds >= FIELD_ABUND_OPS unused
    complete ops, OR is in Phase 0 of a campaign with Intel >= FIELD_P0_INTEL (150), AND is NOT actively reserving
    Intel for a Phase >= 1 MDefenseSabotage strike (`KIT_KEEP[fac]` non-null while campaign `PHASE >= 1`)."""
    u = _uid('fab')
    ab = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ab, value=False)
    in_p0 = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=in_p0, value=False)
    in_p1 = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=in_p1, value=False)
    bkt = _bk_target(fb, b, cx, fac, u + 'nbk')
    kbe = bks.camp_base(fb, b, cx, fac, bkt, u + 'p0')
    phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(kbe))
    fb.op('JNull', reg=phv, offset=u + 'p0')
    phi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=phi, src=phv)
    fb.op('JSGte', a=phi, b=b.const('i32', 1), offset=u + 'p1')
    fb.label(u + 'p0')
    fb.op('Bool', dst=in_p0, value=True)
    fb.op('JAlways', offset=u + 'nbk')
    fb.label(u + 'p1')
    fb.op('Bool', dst=in_p1, value=True)
    fb.label(u + 'nbk')
    fb.op('JFalse', cond=in_p1, offset=u + 'k_ok')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.KIT_KEEP), fb.dyn(fac)),
          offset=u + 'd')
    fb.label(u + 'k_ok')
    fi = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL))
    fb.op('JSGte', a=fi, b=b.const('f64', FIELD_ABUND_INTEL), offset=u + 'y')
    fb.op('JFalse', cond=in_p0, offset=u + 'ops')
    fb.op('JSGte', a=fi, b=b.const('f64', FIELD_P0_INTEL), offset=u + 'y')
    fb.label(u + 'ops')
    fb.op('JNull', reg=lst, offset=u + 'd')
    nh, hi = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nh, src=b.const('i32', 0))
    fb.op('Mov', dst=hi, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=hi, b=b.field(lst, 'length'), offset=u + 'c')
    hm = b.cast(b.call('hl.types.ArrayObj.getDyn', lst, hi), 'logic.faction.Mission')
    fb.op('Incr', dst=hi)
    fb.op('JNull', reg=hm, offset=u + 'l')
    fb.op('JTrue', cond=b.field(hm, 'hasBeenUsed'), offset=u + 'l')
    fb.op('Incr', dst=nh)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'c')
    fb.op('JSLt', a=nh, b=b.const('i32', FIELD_ABUND_OPS), offset=u + 'd')
    fb.label(u + 'y')
    fb.op('Bool', dst=ab, value=True)
    fb.label(u + 'd')
    return ab


def _require_mech(fb, b, cx, fac, state, enemies, zone, miss, *, near=None):
    """Without guns, EMP needs a visible hostile mechanical combat unit inside the effect zone."""
    u = _uid('emp')
    fb.op('JNull', reg=enemies, offset=miss)
    a = _army_loop(fb, b, enemies, b.field(enemies, 'length'), fb.reg(cx.t('i32')), u, miss)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u)
    owner = b.call('ent.Entity.get_owner', a)
    fb.op('JNull', reg=owner, offset=u)
    fb.op('JEq', a=owner, b=fac, offset=u)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, owner), offset=u)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', a, fac), offset=u)
    fb.op('JFalse', cond=b.call('ent.Unit.isMechanical', a), offset=u)
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', a), b=zone, offset=u)
    if near is not None:
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a, near), b=b.const('f64', 130), offset=u)


def _field_fight_ops(fb, b, cx, o_, lst, fac, state, opp, z, ref_e, nours, n_en, enemies, ext, bk_live,
                     bal_hi, keep_gear, opblock, skip_lbl, cast_lbl, *, home_siege=None):
    """Field-battle combat ops inside casting.py's Warzone fight loop (outside live Phase-2 base go or own-base siege):
      Normal mode requires >= 3 own combat armies AND >= 3 visible enemy combat armies (and bal <= OPS_B_HI).
      Abundant-Intel/ops mode (`_abundant_ops`: Intel >= 300 or >= 3 ready ops, not under MDefenseSabotage reserve)
      unlocks major field battles (`nours >= 2` AND (`n_en >= 2` OR `H >= 100k`)), including favorable `bal > OPS_B_HI`
      fights. Each mission still needs a target it can affect:
      1) MEMPBomb on exposed guns or visible mechanical enemies in the effect region.
      2) MGearSabotage on exposed guns only.
      3) MScavengerTeam on `z` when `major` (any zone; turns major-fight casualties into Solari even below OPS_SCAV_B).
      4) MInterdictionZone (Corrino) on `opp`'s nearest reconned Airfield / Refinery within FIELD_IZ_R of the fight."""
    fb.op('JTrue', cond=bk_live, offset=skip_lbl)
    if home_siege is not None:
        fb.op('JTrue', cond=home_siege, offset=skip_lbl)
    abund = _abundant_ops(fb, b, cx, lst, fac)
    major = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=major, value=False)
    fb.op('JFalse', cond=abund, offset='fo_mjd')
    fb.op('JSLt', a=nours, b=b.const('i32', FIELD_ABUND_MIN_N), offset='fo_mjd')
    fb.op('JSGte', a=n_en, b=b.const('i32', FIELD_ABUND_MIN_N), offset='fo_mjy')
    hpow_r = dict(ext).get('H')
    if hpow_r is not None:
        fb.op('JSGte', a=hpow_r, b=b.const('f64', FIELD_MAJOR_H), offset='fo_mjy')
    fb.op('JAlways', offset='fo_mjd')
    fb.label('fo_mjy')
    fb.op('Bool', dst=major, value=True)
    fb.label('fo_mjd')
    fb.op('JTrue', cond=major, offset='fo_go')
    fb.op('JTrue', cond=bal_hi, offset=skip_lbl)
    fb.op('JSLt', a=nours, b=b.const('i32', FIELD_OP_MIN_N), offset=skip_lbl)
    fb.op('JSLt', a=n_en, b=b.const('i32', FIELD_OP_MIN_N), offset=skip_lbl)
    fb.label('fo_go')
    fcv = fb.reg(cx.t('f64'))
    _zone_guns(fb, cx, fac, z, ref_e, fcv)
    fvz = b.call('ent.Zone.getVillage', z)
    fvze = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=fvze, src=ref_e)
    fb.op('JNull', reg=fvz, offset='fo_nc')
    fb.op('Mov', dst=fvze, src=fvz)
    fb.label('fo_nc')
    # 1) The warzone can extend beyond the region where the EMP will land.
    o_.attr(z, ATTR_NOFIGHT, 'fo_sc')
    femp = o_.held(lst, 'MEMPBomb', 'fo_gs')
    o_.ztrait(z, 'TEMPBomb', 'fo_gs')
    fb.op('JSGt', a=fcv, b=b.const('f64', 0), offset='fo_emp_go')
    _require_mech(fb, b, cx, fac, state, enemies, z, 'fo_gs')
    fb.label('fo_emp_go')
    o_.cast('MEMPBomb', femp, 'field', 'fo_gs', zone=z,
            extra=ext + [('T', fcv), ('n', fb.dyn(nours)), ('ne', fb.dyn(n_en))])
    fb.op('JAlways', offset=cast_lbl)
    # 2) Defense Sabotage affects guns only.
    fb.label('fo_gs')
    fb.op('JTrue', cond=keep_gear, offset='fo_sc')
    fb.op('JSLte', a=fcv, b=b.const('f64', 0), offset='fo_sc')
    fgs = o_.held(lst, 'MGearSabotage', 'fo_sc')
    o_.ztrait(z, 'TGearSabotage', 'fo_sc')
    o_.cast('MGearSabotage', fgs, 'field', 'fo_sc', zone=z, extra=ext + [('T', fcv), ('n', fb.dyn(nours))])
    fb.op('JAlways', offset=cast_lbl)
    # 3) MScavengerTeam: abundant-ops major field battle (any zone; turns casualties into Solari even below OPS_SCAV_B)
    fb.label('fo_sc')
    fb.op('JFalse', cond=major, offset='fo_iz')
    fsc = o_.held(lst, 'MScavengerTeam', 'fo_iz')
    o_.ztrait(z, 'TScavengerTeam_Fake', 'fo_iz')
    o_.cast('MScavengerTeam', fsc, 'field', 'fo_iz', zone=z, extra=ext + [('n', fb.dyn(nours))])
    fb.op('JAlways', offset=cast_lbl)
    # 4) MInterdictionZone (Corrino): deny enemy Airfield Shuttle / Carryall near this real field fight
    fb.label('fo_iz')
    fiz = o_.held(lst, 'MInterdictionZone', skip_lbl)
    fb.op('JNull', reg=fvze, offset=skip_lbl)
    fiv = _pick_iz_village(fb, b, cx, o_, fac, opp, fvze, FIELD_IZ_R, opblock, skip_lbl)
    o_.cast('MInterdictionZone', fiz, 'field', skip_lbl, struct=fiv, extra=ext + [('n', fb.dyn(nours))])
    fb.op('JAlways', offset=cast_lbl)


def _field_foot_siege_ops(fb, b, cx, o_, lst, fac, t, state, orders, bk_live, bk_muster, keep_gear, opblock, casted,
                          *, home_siege=None):
    """Border-siege / foothold (`FOOT_ANNEX`) and abundant-ops enemy-village `Annex`/`Liberate` siege op pass:
    outside live Phase-2 base go and own-Main-Base siege (and never touching MDefenseSabotage), casts MGearSabotage,
    MEMPBomb, MScavengerTeam (when abundant), or MInterdictionZone (Corrino, enemy Airfield/Refinery within FIELD_IZ_R):
      A) Active at-war foothold (`FOOT_ANNEX`) with >= 3 own non-harvester armies (or >= 2 when abundant) within 130u
         and >= 1 actively fighting (turreted or abundant).
      B) When `_abundant_ops` is True: active at-war enemy-village `Military` `Annex`/`Liberate` order (ENGAGE/ACTION,
         non-MainBase) with >= 3 own non-harvester armies within 130u that are actively fighting or besieging."""
    g = fb.try_()
    fb.op('JTrue', cond=casted, offset='fs_end')
    fb.op('JTrue', cond=bk_live, offset='fs_end')
    if home_siege is not None:
        fb.op('JTrue', cond=home_siege, offset='fs_end')
    fab = _abundant_ops(fb, b, cx, lst, fac)
    fv = fb.reg(cx.t('ent.Entity'))
    fvo = fb.reg(cx.t('ent.Faction'))
    fz = fb.reg(cx.t('ent.Zone'))
    fcv = fb.reg(cx.t('f64'))
    fn, ffg, fk = (fb.reg(cx.t('i32')) for _ in range(3))
    oi, oix, oph = (fb.reg(cx.t('i32')) for _ in range(3))
    fae = fb.reg(cx.t('ent.Entity'))
    fwhy = fb.reg(cx.t('String'))
    did_foot = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=did_foot, value=False)
    fb.op('Mov', dst=oi, src=b.const('i32', 0))
    fb.op('JFalse', cond=fab, offset='fs_step')
    fb.op('JNull', reg=orders, offset='fs_step')
    fb.op('Mov', dst=oi, src=b.field(orders, 'length'))
    # Single reducible loop over: (A) active foothold once, then (B) abundant-ops enemy-village Annex/Liberate orders
    b.loop_head('fs_step')
    fb.op('JTrue', cond=did_foot, offset='fs_ol')
    fb.op('Bool', dst=did_foot, value=True)
    # A) Active direct-commanded foothold (`FOOT_ANNEX`)
    fv0 = bks.active_foothold(fb, b, cx, fac, t, 'fs_ol')
    fb.op('Mov', dst=fv, src=fv0)
    fb.op('Mov', dst=fvo, src=b.call('ent.Entity.get_owner', fv))
    fb.op('JNull', reg=fvo, offset='fs_ol')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, fvo), offset='fs_ol')
    fb.op('Mov', dst=fz, src=b.call('ent.Entity.get_zone', fv))
    fb.op('JNull', reg=fz, offset='fs_ol')
    fb.op('JNotEq', a=b.field(fz, 'owner'), b=fvo, offset='fs_ol')
    o_.attr(fz, opblock, 'fs_ol')
    _zone_guns(fb, cx, fac, fz, fv, fcv)
    fb.op('JSGt', a=fcv, b=b.const('f64', 0), offset='fs_cnt')
    fb.op('JFalse', cond=fab, offset='fs_ol')
    fb.label('fs_cnt')
    fmy, fml = _my_armies(fb, b, fac, 'fs_ol')
    fb.op('Mov', dst=fn, src=b.const('i32', 0))
    fb.op('Mov', dst=ffg, src=b.const('i32', 0))
    fa = _army_loop(fb, b, fmy, fml, fk, 'fs_a', 'fs_ad')
    fb.op('JNotNull', reg=b.field(fa, 'harvestComponent'), offset='fs_a')
    fb.op('Mov', dst=fae, src=fa)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', fae, fv), b=b.const('f64', 130), offset='fs_a')
    fb.op('Incr', dst=fn)
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', fae), offset='fs_a')
    fb.op('Incr', dst=ffg)
    fb.op('JAlways', offset='fs_a')
    fb.label('fs_ad')
    fb.op('JSLt', a=ffg, b=b.const('i32', 1), offset='fs_ol')
    fb.op('JSGte', a=fn, b=b.const('i32', FIELD_OP_MIN_N), offset='fs_fok')
    fb.op('JFalse', cond=fab, offset='fs_ol')
    fb.op('JSLt', a=fn, b=b.const('i32', FIELD_ABUND_MIN_N), offset='fs_ol')
    fb.label('fs_fok')
    fb.op('Mov', dst=fwhy, src=fb.string('border'))
    fb.op('JAlways', offset='fs_go')
    # B) Abundant-ops active enemy-owned village Annex / Liberate Military order (including cover == 0)
    fb.label('fs_ol')
    fb.op('JSLte', a=oi, b=b.const('i32', 0), offset='fs_end')
    fb.op('Sub', dst=oi, a=oi, b=b.const('i32', 1))
    oo = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, oi), 'logic.ai.AIOrder', 'fs_step')
    fb.op('EnumIndex', dst=oix, value=b.field(oo, 'type'))
    fb.op('JNotEq', a=oix, b=b.const('i32', MILITARY), offset='fs_step')
    fb.op('Mov', dst=oph, src=b.field(oo, 'phase'))
    fb.op('JSLt', a=oph, b=b.const('i32', REGROUP + 1), offset='fs_step')
    fb.op('JSGt', a=oph, b=b.const('i32', ACTION), offset='fs_step')
    osa = b.cast(fb.get(oo, 'siegeAction'), 'String')
    fb.op('JNull', reg=osa, offset='fs_step')
    fb.op('JEq', a=b.call('String.__compare', osa, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='fs_saok')
    fb.op('JNotEq', a=b.call('String.__compare', osa, fb.dyn(fb.string('Liberate'))), b=b.const('i32', 0),
          offset='fs_step')
    fb.label('fs_saok')
    os_ = b.as_a(b.call('logic.ai.AIOrder.getTarget', oo), 'ent.Structure', 'fs_step')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', os_), offset='fs_step')
    fb.op('Mov', dst=fv, src=os_)
    fb.op('Mov', dst=fvo, src=b.call('ent.Entity.get_owner', fv))
    fb.op('JNull', reg=fvo, offset='fs_step')
    fb.op('JEq', a=fvo, b=fac, offset='fs_step')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, fvo), offset='fs_step')
    fb.op('Mov', dst=fz, src=b.call('ent.Entity.get_zone', fv))
    fb.op('JNull', reg=fz, offset='fs_step')
    fb.op('JNotEq', a=b.field(fz, 'owner'), b=fvo, offset='fs_step')
    o_.attr(fz, opblock, 'fs_step')
    oun = b.field(oo, 'units')
    fb.op('JNull', reg=oun, offset='fs_step')
    fb.op('JSLt', a=b.field(oun, 'length'), b=b.const('i32', FIELD_OP_MIN_N), offset='fs_step')
    fb.op('Mov', dst=fn, src=b.const('i32', 0))
    fb.op('Mov', dst=ffg, src=b.const('i32', 0))
    oa = _army_loop(fb, b, oun, b.field(oun, 'length'), fk, 'fs_oa', 'fs_oad')
    fb.op('JNotNull', reg=b.field(oa, 'harvestComponent'), offset='fs_oa')
    fb.op('Mov', dst=fae, src=oa)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', fae, fv), b=b.const('f64', 130), offset='fs_oa')
    fb.op('Incr', dst=fn)
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', fae), offset='fs_oa')
    fb.op('Incr', dst=ffg)
    fb.op('JAlways', offset='fs_oa')
    fb.label('fs_oad')
    fb.op('JSLt', a=fn, b=b.const('i32', FIELD_OP_MIN_N), offset='fs_step')
    fb.op('JSGte', a=ffg, b=b.const('i32', 1), offset='fs_ook')
    osg = b.field(os_, 'siege')
    fb.op('JNull', reg=osg, offset='fs_step')
    fb.op('JNotEq', a=b.field(osg, 'besiegingFaction'), b=fac, offset='fs_step')
    fb.label('fs_ook')
    fb.op('Mov', dst=fwhy, src=fb.string('siege'))
    _zone_guns(fb, cx, fac, fz, fv, fcv)
    # Shared siege-op cast cascade (1 cast per tick; never MDefenseSabotage)
    fb.label('fs_go')
    o_.attr(fz, ATTR_NOFIGHT, 'fs_sc')
    # 1) MGearSabotage on target village's zone
    fb.op('JTrue', cond=keep_gear, offset='fs_emp')
    fb.op('JSLte', a=fcv, b=b.const('f64', 0), offset='fs_emp')
    mgs = o_.held(lst, 'MGearSabotage', 'fs_emp')
    o_.ztrait(fz, 'TGearSabotage', 'fs_emp')
    o_.cast('MGearSabotage', mgs, fwhy, 'fs_emp', zone=fz, extra=[('s', fv), ('T', fcv), ('n', fb.dyn(fn))])
    fb.op('Bool', dst=casted, value=True)
    fb.op('JAlways', offset='fs_end')
    # 2) MEMPBomb on target village's zone (preserve for Main Base gun -50% ASPD when T == 0 during live L2 Phase-1 muster)
    fb.label('fs_emp')
    memp = o_.held(lst, 'MEMPBomb', 'fs_sc')
    o_.ztrait(fz, 'TEMPBomb', 'fs_sc')
    fb.op('JSGt', a=fcv, b=b.const('f64', 0), offset='fs_emp_ok')
    fb.op('JTrue', cond=bk_muster, offset='fs_sc')
    _require_mech(fb, b, cx, fac, state, b.field(state, 'armies'), fz, 'fs_sc', near=fv)
    fb.label('fs_emp_ok')
    o_.cast('MEMPBomb', memp, fwhy, 'fs_sc', zone=fz, extra=[('s', fv), ('T', fcv), ('n', fb.dyn(fn))])
    fb.op('Bool', dst=casted, value=True)
    fb.op('JAlways', offset='fs_end')
    # 3) MScavengerTeam when abundant (converts garrison + defender deaths into Solari)
    fb.label('fs_sc')
    fb.op('JFalse', cond=fab, offset='fs_iz')
    msc = o_.held(lst, 'MScavengerTeam', 'fs_iz')
    o_.ztrait(fz, 'TScavengerTeam_Fake', 'fs_iz')
    o_.cast('MScavengerTeam', msc, fwhy, 'fs_iz', zone=fz, extra=[('s', fv), ('n', fb.dyn(fn))])
    fb.op('Bool', dst=casted, value=True)
    fb.op('JAlways', offset='fs_end')
    # 4) MInterdictionZone (Corrino): deny enemy Airfield Shuttle / Carryall near this siege
    fb.label('fs_iz')
    fiz = o_.held(lst, 'MInterdictionZone', 'fs_step')
    fiv = _pick_iz_village(fb, b, cx, o_, fac, fvo, fv, FIELD_IZ_R, opblock, 'fs_step')
    o_.cast('MInterdictionZone', fiz, fwhy, 'fs_step', struct=fiv, extra=[('n', fb.dyn(fn))])
    fb.op('Bool', dst=casted, value=True)
    fb.label('fs_end')
    fb.end_try(g)


def _basedef_ops(fb, b, cx, o_, lst, fac, state, opblock, casted):
    """Own-Main-Base siege defense (faction-neutral): when a living owned Main Base faces hostile attackers within
    BASEDEF_R (110u), cast defensive ops on the base zone (`why='basedef'`):
      1. MCommunicationJamming (Smugglers) when hostile power >= BASEDEF_HOST_POWER and enemy debuff/support ops
         are active on the base/zone (strips enemy ops & blocks follow-ups; runs first to avoid jamming our own).
      2. MEMPBomb against mechanical attackers (`mech == True`, `n_host >= 3` or damaged with `n_host >= 2`).
      3. MPoisonReserves when hostile power >= BASEDEF_HOST_POWER and two attackers in the zone are losing supply.
      4. MToxicVapors when hostile power >= BASEDEF_HOST_POWER and hostile non-mech power in the base zone is
         >= BASEDEF_VAP_MIN and >= BASEDEF_VAP_RATIO * friendly non-mech power (avoids gassing our own infantry).
      5. MCombatDrugs when hostile power >= BASEDEF_HOST_POWER and >= BASEDEF_INF_MIN friendly non-mech defenders.
      6. MSandCloak (Fremen) when hostile power >= BASEDEF_HOST_POWER (enemy debuff + friendly stealth in zone).
      7. MInterdictionZone (Corrino) on the primary besieger's nearest reconned Airfield / Refinery within
         FIELD_IZ_R when hostile power >= BASEDEF_HOST_POWER (chokes off Shuttle reinforcements to the siege).
    MGearSabotage is excluded because its `apply.alignment = 4` (`Enemy` only) forbids own-owned zones."""
    from rules.opsbrain.bkjam import _basedef_jam

    g = fb.try_()
    fb.op('JTrue', cond=casted, offset='bd_end')

    def _opt_held(mid):
        done = _uid('bdh')
        r = fb.reg(cx.t('logic.faction.Mission'))
        fb.op('Null', dst=r)
        m = o_.held(lst, mid, done)
        fb.op('Mov', dst=r, src=m)
        fb.label(done)
        return r

    mjam = _opt_held('MCommunicationJamming')
    memp = _opt_held('MEMPBomb')
    mpoi = _opt_held('MPoisonReserves')
    mvap = _opt_held('MToxicVapors')
    mdrg = _opt_held('MCombatDrugs')
    msnd = _opt_held('MSandCloak')
    miz = _opt_held('MInterdictionZone')
    for m_ in (mjam, memp, mpoi, mvap, mdrg, msnd, miz):
        fb.op('JNotNull', reg=m_, offset='bd_scan')
    fb.op('JAlways', offset='bd_end')
    fb.label('bd_scan')
    ours = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ours, offset='bd_end')
    sarr = b.field(state, 'armies')
    fb.op('JNull', reg=sarr, offset='bd_end')
    pw = o_.helpers['pw']
    si = fb.reg(cx.t('i32'))
    aj = fb.reg(cx.t('i32'))
    n_host = fb.reg(cx.t('i32'))
    n_inf = fb.reg(cx.t('i32'))
    n_lose = fb.reg(cx.t('i32'))
    mech = fb.reg(cx.t('bool'))
    hpow, h_nonmech, f_nonmech, ap, vcost, host_top = (fb.reg(cx.t('f64')) for _ in range(6))
    host_fac = fb.reg(cx.t('ent.Faction'))
    se = fb.reg(cx.t('ent.Entity'))
    ae = fb.reg(cx.t('ent.Entity'))
    zero = b.const('f64', 0)
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    b.loop_head('bd_s')
    fb.op('JSGte', a=si, b=b.field(ours, 'length'), offset='bd_end')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', ours, si), 'ent.Structure')
    fb.op('Incr', dst=si)
    fb.op('JNull', reg=s, offset='bd_s')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', s), offset='bd_s')
    fb.op('Mov', dst=se, src=s)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset='bd_s')
    bz = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=bz, offset='bd_s')
    o_.attr(bz, opblock, 'bd_s')
    o_.attr(bz, ATTR_NOFIGHT, 'bd_s')
    fb.op('Mov', dst=n_host, src=b.const('i32', 0))
    fb.op('Mov', dst=n_inf, src=b.const('i32', 0))
    fb.op('Mov', dst=n_lose, src=b.const('i32', 0))
    fb.op('Bool', dst=mech, value=False)
    fb.op('Mov', dst=hpow, src=zero)
    fb.op('Mov', dst=h_nonmech, src=zero)
    fb.op('Mov', dst=f_nonmech, src=zero)
    fb.op('Mov', dst=host_top, src=zero)
    fb.op('Null', dst=host_fac)
    a = _army_loop(fb, b, sarr, b.field(sarr, 'length'), aj, 'bd_a', 'bd_ad')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='bd_a')
    fb.op('Mov', dst=ae, src=a)
    ao = b.call('ent.Entity.get_owner', a)
    fb.op('JNull', reg=ao, offset='bd_a')
    dist = b.call('ent.Entity.getDistTo', ae, se)
    fb.op('JSLte', a=dist, b=b.const('f64', BASEDEF_R), offset='bd_near')
    fb.op('JNull', reg=mvap, offset='bd_a')
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', a), b=bz, offset='bd_a')
    fb.label('bd_near')
    fb.op('JEq', a=ao, b=fac, offset='bd_ally')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', a, fac), offset='bd_a')
    fb.op('JTrue', cond=b.call('ent.Army.isAlly', a, se), offset='bd_ally')
    fb.op('JSGt', a=dist, b=b.const('f64', BASEDEF_R), offset='bd_a')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, ao), offset='bd_a')
    fb.op('Incr', dst=n_host)
    fb.op('Call1', dst=ap, fun=pw, arg0=a)
    fb.op('Add', dst=hpow, a=hpow, b=ap)
    fb.op('JSLte', a=ap, b=host_top, offset='bd_hf')
    fb.op('Mov', dst=host_top, src=ap)
    fb.op('Mov', dst=host_fac, src=ao)
    fb.label('bd_hf')
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', a), b=bz, offset='bd_a')
    fb.op('JNull', reg=mpoi, offset='bd_type')
    fb.op('JFalse', cond=b.call('ent.Army.isLosingSupply', a), offset='bd_type')
    fb.op('Incr', dst=n_lose)
    fb.label('bd_type')
    fb.op('JFalse', cond=b.call('ent.Unit.isMechanical', a), offset='bd_hnm')
    fb.op('Bool', dst=mech, value=True)
    fb.op('JAlways', offset='bd_a')
    fb.label('bd_hnm')
    fb.op('Add', dst=h_nonmech, a=h_nonmech, b=ap)
    fb.op('JAlways', offset='bd_a')
    fb.label('bd_ally')
    fb.op('JNotEq', a=b.call('ent.Entity.get_zone', a), b=bz, offset='bd_a')
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', a), offset='bd_a')
    # Drugs need nearby recipients. Vapors also hit reinforcements farther out in the same region.
    fb.op('JSGt', a=dist, b=b.const('f64', BASEDEF_R), offset='bd_cost')
    fb.op('Incr', dst=n_inf)
    fb.label('bd_cost')
    fb.op('JNull', reg=mvap, offset='bd_a')
    fb.op('Call1', dst=ap, fun=pw, arg0=a)
    fb.op('Add', dst=f_nonmech, a=f_nonmech, b=ap)
    fb.op('JAlways', offset='bd_a')
    fb.label('bd_ad')
    lr = b.call('ent.Entity.get_lifeRatio', se)
    defense_fields = [('s', se), ('H', hpow), ('nh', fb.dyn(n_host)), ('hp%', lr)]
    # 1) MCommunicationJamming: strip enemy breach/debuff/support ops on our Main Base before casting our own
    fb.op('JSLt', a=hpow, b=b.const('f64', BASEDEF_HOST_POWER), offset='bd_emp')
    _basedef_jam(fb, b, cx, o_, mjam, fac, b.field(state, 'time'), se, bz, hpow, n_host, lr, 'bd_emp', casted)
    fb.op('JTrue', cond=casted, offset='bd_end')
    # 2) MEMPBomb: strictly gated on mechanical attackers in the base zone
    fb.label('bd_emp')
    fb.op('JNull', reg=memp, offset='bd_poi')
    fb.op('JFalse', cond=mech, offset='bd_poi')
    fb.op('JSGte', a=n_host, b=b.const('i32', BASEDEF_HOST_MIN), offset='bd_emp_go')
    fb.op('JSLt', a=n_host, b=b.const('i32', BASEDEF_DMG_HOST_MIN), offset='bd_poi')
    fb.op('JSGte', a=lr, b=b.const('f64', BASEDEF_DMG_LR), offset='bd_poi')
    fb.label('bd_emp_go')
    o_.ztrait(bz, 'TEMPBomb', 'bd_poi')
    o_.cast('MEMPBomb', memp, 'basedef', 'bd_poi', zone=bz, extra=defense_fields)
    fb.op('Bool', dst=casted, value=True)
    fb.op('JAlways', offset='bd_end')
    # 3) MPoisonReserves: hostile attack >= BASEDEF_HOST_POWER (no friendly fire)
    fb.label('bd_poi')
    fb.op('JSLt', a=hpow, b=b.const('f64', BASEDEF_HOST_POWER), offset='bd_s')
    fb.op('JNull', reg=mpoi, offset='bd_vap')
    fb.op('JSLt', a=n_lose, b=b.const('i32', 2), offset='bd_vap')
    o_.ztrait(bz, 'TPoisonReserves', 'bd_vap')
    o_.cast('MPoisonReserves', mpoi, 'basedef', 'bd_vap', zone=bz,
            extra=defense_fields + [('nl', fb.dyn(n_lose))])
    fb.op('Bool', dst=casted, value=True)
    fb.op('JAlways', offset='bd_end')
    # 4) MToxicVapors: hostile non-mech >= BASEDEF_VAP_MIN and >= BASEDEF_VAP_RATIO * friendly non-mech
    fb.label('bd_vap')
    fb.op('JNull', reg=mvap, offset='bd_drg')
    fb.op('JSLt', a=h_nonmech, b=b.const('f64', BASEDEF_VAP_MIN), offset='bd_drg')
    fb.op('Mul', dst=vcost, a=f_nonmech, b=b.const('f64', BASEDEF_VAP_RATIO))
    fb.op('JSLt', a=h_nonmech, b=vcost, offset='bd_drg')
    o_.ztrait(bz, 'TToxicVapors', 'bd_drg')
    o_.cast('MToxicVapors', mvap, 'basedef', 'bd_drg', zone=bz,
            extra=defense_fields + [('enemyInf', h_nonmech), ('allyInf', f_nonmech)])
    fb.op('Bool', dst=casted, value=True)
    fb.op('JAlways', offset='bd_end')
    # 5) MCombatDrugs: hostile attack >= BASEDEF_HOST_POWER with >= BASEDEF_INF_MIN friendly non-mech defenders
    fb.label('bd_drg')
    fb.op('JNull', reg=mdrg, offset='bd_snd')
    fb.op('JSLt', a=n_inf, b=b.const('i32', BASEDEF_INF_MIN), offset='bd_snd')
    o_.ztrait(bz, 'TCombatDrugs', 'bd_snd')
    o_.cast('MCombatDrugs', mdrg, 'basedef', 'bd_snd', zone=bz,
            extra=defense_fields + [('inf', fb.dyn(n_inf))])
    fb.op('Bool', dst=casted, value=True)
    fb.op('JAlways', offset='bd_end')
    # 6) MSandCloak (Fremen): hostile attack >= BASEDEF_HOST_POWER (enemy sabotage + friendly stealth in zone)
    fb.label('bd_snd')
    fb.op('JNull', reg=msnd, offset='bd_iz')
    o_.ztrait(bz, 'TFremenHiddingTracks', 'bd_iz')
    o_.ztrait(bz, 'TFremenHiddingTracks_Fake', 'bd_iz')
    o_.cast('MSandCloak', msnd, 'basedef', 'bd_iz', zone=bz, extra=defense_fields)
    fb.op('Bool', dst=casted, value=True)
    fb.op('JAlways', offset='bd_end')
    # 7) MInterdictionZone (Corrino): deny besieger's nearest reconned Airfield / Refinery within FIELD_IZ_R
    fb.label('bd_iz')
    fb.op('JNull', reg=miz, offset='bd_s')
    fb.op('JNull', reg=host_fac, offset='bd_s')
    bdiv = _pick_iz_village(fb, b, cx, o_, fac, host_fac, se, FIELD_IZ_R, opblock, 'bd_s')
    o_.cast('MInterdictionZone', miz, 'basedef', 'bd_s', struct=bdiv,
            extra=[('tgt', se), ('H', hpow), ('nh', fb.dyn(n_host)), ('hp%', lr)])
    fb.op('Bool', dst=casted, value=True)
    fb.op('JAlways', offset='bd_end')
    fb.label('bd_end')
    fb.end_try(g)
