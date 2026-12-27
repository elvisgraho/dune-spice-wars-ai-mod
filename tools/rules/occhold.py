"""Occupiers stay (`aimod_occhold`): multi-guard hold out of vanilla's Resupply/Patrol/Discovery during active occupation.

Engine (`SiegeComponent.updateOccupation`): occupation speed does NOT scale with army count — 1 permanent ground keeper
occupies at the exact same speed as 19 units. Holding every occupying army froze entire stacks for 165+ s. Units do NOT
lose Supply while occupying a village inside `isInOccupationRange`.

Rule: `aimod_occhold(army) -> bool`, read by heal/picks.py (`no_regen_heal`, `checkPatrols`, `checkWorldEvents`),
tasks.py (`build_tasks_tick` order stripping + 2 s recenter sweep), and bkcamp:
- Fast-reject (`False`, clearing `ocpin` stamp): null/no `occupiedStructure`, no `occupationAction`, not our occupation,
  main base, flying, out of occupation range, `life < LIFE_CRIT` (survival escape valve), or `hasSupply` with `supply <= 0`.
- Active combat (`sg.contested` or `sg.hasActiveMilitia()`): hold all in-range armies (`True`).
- Uncontested active occupation:
  - Neutral village (`oc.get_owner() == null`): preserve single weakest permanent ground keeper (`lth <= 0`, LOCAL 250u:
    `nvil_threat` / `threat` + `neutral` + `cover`) and deterministic lowest-`__uid` defenders until `ENTER * lth`.
  - Enemy-owned village (`oc.get_owner() != null`):
    - Active `Liberate` or `Annex`: pin up to `OCCHOLD_LIB_GUARD = 3` healthiest/strongest occupiers (ranked by
      `(tier, pw, -__uid)` where `tier` = healthy + permanent) so neither `bkcamp` nor vanilla strips the liberation
      guard. Once all 3 guards are pinned and local and incoming threat is low (`<= OCCHOLD_LOCAL_TH_K * pinned_pw`),
      release surplus occupiers (#4..#18) so `vstrike`/`muster` can immediately roll them onto the next enemy village in
      parallel; when local threat exceeds `0.5 * pinned_pw`, hold additional healthy lowest-`__uid` defenders until
      `ENTER * loc_th`.
    - Other enemy-owned occupation (e.g. `Pillage`): preserve strongest healthy permanent ground keeper and cover wider
      threat (`OCC_WIDE_R` = 500u, floored by `OCC_OWN_GUARD_W * owner_pw`).
- Stamps `OCCHOLD_PIN_MAP` (`ocpin`: army -> state.time) on `True` (removed on `False`) so early-built rules (`leave.py`,
  `tasks.py:build_held`) share the exact pinned guard set. False on any error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.commands import _move_to, _moving_to_point, _take_army

OCC_OWN_GUARD_W = 0.40       # enemy-owned Pillage: floor risk threat with this share of owner_pw (cf. BC_FF_OWN_W = 0.45)
OCC_WIDE_R = 2 * LOCAL       # enemy-owned Pillage: wider visible-threat radius (500u)
OCC_HEALTHY_LIFE = PICK_LIFE  # enemy-owned village: healthy combatant life threshold (0.50)
OCCHOLD_LIB_GUARD = 3        # enemy-owned Liberate/Annex: pin up to 3 healthiest/strongest occupiers in the ring
OCCHOLD_LOCAL_TH_K = 0.50    # release surplus beyond 3 guards when local threat (LOCAL) <= 0.50 * pinned_pw
OCCHOLD_PIN_MAP = 'ocpin'    # army -> state.time when aimod_occhold returned True (read by leave.py / tasks.py)
OCCHOLD_PIN_TTL = 6.0        # s: pin stamp freshness (> BC_T 5 s and TASK_T 2 s)
OCC_RECENTER_D = 22.0        # recenter drifted occhold guard toward village center when dist > this
OCC_RECENTER_EDGE_D = 23.0   # rim-drift guard when chasing an enemy beyond 24u / outside ring
OCC_RECENTER_HARD_D = 24.0   # never let the last in-range keeper chase a rim enemy past this
OCC_RECENTER_T = 5.0         # s: throttle for normal recenter Move (> OUR_HOLD_T = 4s so micro is not locked out)
OCC_RECENTER_URG_T = 2.5     # s: throttle for urgent rim/last-keeper recenter Move
OCC_SAFE_SKIP_D = 6.0        # u: skip recenter when already within this distance of getSafePosition(oce, armyPt)


def emit_safe_pos(fb, b, cx, tgt_e, from_e):
    """`(sx, sy)` f64 regs = `ent.Entity.getSafePosition(tgt_e, Point(from_e.posx, from_e.posy), null, null)`,
    falling back to `(tgt_e.posx, tgt_e.posy)` when null."""
    u = _uid('gsp')
    sx, sy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sx, src=b.field(tgt_e, 'posx'))
    fb.op('Mov', dst=sy, src=b.field(tgt_e, 'posy'))
    gsp = cx.fn('ent.Entity.getSafePosition')
    ga = [a.value for a in cx.code.types[gsp.type.value].definition.args]
    pt = fb.reg(ga[1])
    fb.op('New', dst=pt)
    pfields = [f.name.resolve(cx.code) for f in cx.code.types[ga[1]].definition.fields]
    fb.op('SetField', obj=pt, field=pfields.index('x'), src=b.field(from_e, 'posx'))
    fb.op('SetField', obj=pt, field=pfields.index('y'), src=b.field(from_e, 'posy'))
    nd, ni = fb.reg(ga[2]), fb.reg(ga[3])
    fb.op('Null', dst=nd)
    fb.op('Null', dst=ni)
    sp = fb.reg(cx.code.types[gsp.type.value].definition.ret.value)
    fb.op('Call4', dst=sp, fun=gsp.findex.value, arg0=tgt_e, arg1=pt, arg2=nd, arg3=ni)
    fb.op('JNull', reg=sp, offset=u)
    fb.op('Mov', dst=sx, src=b.field(sp, 'x'))
    fb.op('Mov', dst=sy, src=b.field(sp, 'y'))
    fb.label(u)
    return sx, sy


def strip_noncombat_orders(fb, b, cx, ords, a, adyn, k, ix, zi, one, done, *, stripped=None):
    """Remove `a` from any live `PATROL` / `RESUPPLY` / `DISCOVERY` order in `ords` via `_take_army`."""
    u = _uid('snc')
    fb.op('JNull', reg=ords, offset=done)
    fb.op('Mov', dst=k, src=b.field(ords, 'length'))
    b.loop_head(u + 'l')
    fb.op('JSLte', a=k, b=zi, offset=done)
    fb.op('Sub', dst=k, a=k, b=one)
    fb.op('JSGte', a=k, b=b.field(ords, 'length'), offset=u + 'l')
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', ords, k), 'logic.ai.AIOrder', u + 'l')
    ou = b.field(o, 'units')
    fb.op('JNull', reg=ou, offset=u + 'l')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', ou, adyn), offset=u + 'l')
    ot = b.field(o, 'type')
    fb.op('JNull', reg=ot, offset=u + 'l')
    fb.op('EnumIndex', dst=ix, value=ot)
    for ot_c in (PATROL, RESUPPLY):
        fb.op('JEq', a=ix, b=b.const('i32', ot_c), offset=u + 's')
    fb.op('JNotEq', a=ix, b=b.const('i32', DISCOVERY), offset=u + 'l')
    fb.label(u + 's')
    _take_army(fb, b, cx, o, a)
    if stripped is not None:
        fb.op('Bool', dst=stripped, value=True)
    fb.op('JAlways', offset=u + 'l')


def _emit_slot_cmp(fb, tier, p, u, ts, ps, us, lose, win):
    """Jump to `win` if `(tier, p, -u) > (ts, ps, -us)`, else to `lose`."""
    fb.op('JSLt', a=tier, b=ts, offset=lose)
    fb.op('JSGt', a=tier, b=ts, offset=win)
    fb.op('JSLt', a=p, b=ps, offset=lose)
    fb.op('JSGt', a=p, b=ps, offset=win)
    fb.op('JSGte', a=u, b=us, offset=lose)
    fb.op('JAlways', offset=win)


def include_relief(fb, b, cx, helpers, fac, village, entity, owner, power):
    """Raise local army power to cover defenders in the siege keep window, without the global owner floor."""
    done = _uid('relief_done')
    rem, _ = _cap_rem(fb, b, cx, village, b.field(_state(fb, b, cx), 'time'), done)
    window = b.const('f64', SIEGE_INC_T)
    radius = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=radius, src=window)
    fb.op('JSGte', a=rem, b=window, offset=done + '_range')
    fb.op('Mov', dst=radius, src=rem)
    fb.label(done + '_range')
    fb.op('Mul', dst=radius, a=radius, b=b.const('f64', CONTEST_SPD))
    fb.op('JSLte', a=radius, b=b.const('f64', LOCAL), offset=done)
    incoming = fb.reg(cx.t('f64'))
    fb.op('CallN', dst=incoming, fun=helpers['dthreat'], args=[fac, entity, radius, owner, b.const('f64', 0)])
    fb.op('JSLte', a=incoming, b=power, offset=done)
    fb.op('Mov', dst=power, src=incoming)
    fb.label(done)


def build_occhold(cx, helpers):
    fb = FB(cx, [cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    oc = b.field(0, 'occupiedStructure')
    fb.op('JNull', reg=oc, offset='unhold')
    sg = b.field(oc, 'siege')
    fb.op('JNull', reg=sg, offset='unhold')
    fb.op('JNull', reg=b.field(sg, 'occupationAction'), offset='unhold')  # no action running: nothing to hold the gauge for
    own = b.call('ent.Entity.get_owner', 0)
    fb.op('JNull', reg=own, offset='unhold')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=own, offset='unhold')  # not our occupation
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', oc), offset='unhold')  # the base-kill campaign's own
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', 0), offset='unhold')  # flyers cannot occupy
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, 0), offset='unhold')  # out of range
    life_min, zero = _ratio(fb, b, LIFE_CRIT), b.const('f64', 0)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', 0), b=life_min, offset='unhold')
    # Units do NOT lose supply while occupying inside `isInOccupationRange`; only release if literally 0 supply (attrition).
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', 0), b=zero, offset='sup0_ok')
    fb.op('JSLte', a=b.call('ent.Army.get_supply', 0), b=zero, offset='unhold')
    fb.label('sup0_ok')
    oce = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=oce, src=oc)
    vo = b.call('ent.Entity.get_owner', oce)
    fb.op('JNull', reg=vo, offset='war_ok')
    fb.op('JEq', a=vo, b=own, offset='war_ok')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), own, vo), offset='unhold')
    fb.label('war_ok')
    q = fb.reg(cx.t('f64'))
    # Active combat: keep holding every in-range occupier
    fb.op('JTrue', cond=b.field(sg, 'contested'), offset='hold')
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.hasActiveMilitia', sg), offset='hold')
    # Uncontested active occupation: scan sg.occupyingArmies
    occ_apd = b.field(sg, 'occupyingArmies')
    fb.op('JNull', reg=occ_apd, offset='hold')
    occ_raw = b.field(occ_apd, 'array')
    fb.op('JNull', reg=occ_raw, offset='hold')
    occ_arr = b.cast(occ_raw, 'hl.types.ArrayObj')
    fb.op('JNull', reg=occ_arr, offset='hold')
    olen = b.field(occ_arr, 'length')
    fb.op('JSLte', a=olen, b=b.const('i32', 0), offset='hold')
    enemy_own = fb.reg(cx.t('bool'))
    is_lib_ann = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=enemy_own, value=False)
    fb.op('Bool', dst=is_lib_ann, value=False)
    fb.op('JNull', reg=vo, offset='eo_d')
    fb.op('JEq', a=vo, b=own, offset='eo_d')
    fb.op('Bool', dst=enemy_own, value=True)
    kind = b.call('ent.comp.SiegeComponent.getOccupationActionKind', sg)
    fb.op('JNull', reg=kind, offset='eo_d')
    fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Liberate'))), b=b.const('i32', 0), offset='eo_la')
    fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='eo_d')
    fb.label('eo_la')
    fb.op('Bool', dst=is_lib_ann, value=True)
    fb.label('eo_d')
    no_ent = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=no_ent)
    t_false = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_false, value=False)
    no_arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=no_arr)
    local = b.const('f64', LOCAL)
    loc_th, lth = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    th_fn = helpers.get('nvil_threat') or helpers['threat']
    fb.op('Call3', dst=loc_th, fun=th_fn, arg0=own, arg1=oce, arg2=local)
    fb.op('JFalse', cond=is_lib_ann, offset='local_only')
    include_relief(fb, b, cx, helpers, own, oc, oce, vo, loc_th)
    fb.label('local_only')
    if 'neutral' in helpers:
        fb.op('Call3', dst=q, fun=helpers['neutral'], arg0=own, arg1=oce, arg2=local)
        fb.op('Add', dst=loc_th, a=loc_th, b=q)
    fb.op('CallN', dst=q, fun=helpers['cover'], args=[own, oce, no_ent, t_false, no_arr])
    fb.op('Add', dst=loc_th, a=loc_th, b=q)
    fb.op('Mov', dst=lth, src=loc_th)
    fb.op('JFalse', cond=enemy_own, offset='th_done')
    fb.op('JTrue', cond=is_lib_ann, offset='th_done')
    # Non-Liberate/Annex enemy occupation (e.g. Pillage): keep wider 500u + owner_pw floor
    fb.op('Call3', dst=lth, fun=th_fn, arg0=own, arg1=oce, arg2=b.const('f64', OCC_WIDE_R))
    if 'neutral' in helpers:
        fb.op('Call3', dst=q, fun=helpers['neutral'], arg0=own, arg1=oce, arg2=local)
        fb.op('Add', dst=lth, a=lth, b=q)
    fb.op('CallN', dst=q, fun=helpers['cover'], args=[own, oce, no_ent, t_false, no_arr])
    fb.op('Add', dst=lth, a=lth, b=q)
    if 'owner_pw' in helpers:
        fb.op('Call2', dst=q, fun=helpers['owner_pw'], arg0=own, arg1=oc)
        fb.op('Mul', dst=q, a=q, b=_ratio(fb, b, OCC_OWN_GUARD_W))
        fb.op('JSLte', a=q, b=lth, offset='th_done')
        fb.op('Mov', dst=lth, src=q)
    fb.label('th_done')
    pw = helpers['pw']
    healthy_min = _ratio(fb, b, OCC_HEALTHY_LIFE)
    i = fb.reg(cx.t('i32'))
    p, lr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    u, tier = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    i0, one_i, two_i, four_i = b.const('i32', 0), b.const('i32', 1), b.const('i32', 2), b.const('i32', 4)
    pin_map = _global_map(fb, b, cx, OCCHOLD_PIN_MAP)
    now_t = b.field(_state(fb, b, cx), 'time')
    pin_ttl = b.const('f64', OCCHOLD_PIN_TTL)
    pin_t = fb.reg(cx.t('f64'))
    big, big_i = b.const('f64', 1 << 30), b.const('i32', 0x7fffffff)
    weak, weakr = fb.reg(cx.t('ent.Army')), fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=weak)
    fb.op('Null', dst=weakr)
    best, bestr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best, src=big)
    fb.op('Mov', dst=bestr, src=big)
    best_u, bestr_u = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=best_u, src=big_i)
    fb.op('Mov', dst=bestr_u, src=big_i)
    # Top-3 slots for enemy-owned village (ranked by tier 1..8: +4 for already-ocpin/fighting/stationary guards ahead of unpinned moving passersby, power p, lowest __uid)
    a1, a2, a3 = (fb.reg(cx.t('ent.Army')) for _ in range(3))
    t1, t2, t3 = (fb.reg(cx.t('i32')) for _ in range(3))
    p1, p2, p3 = (fb.reg(cx.t('f64')) for _ in range(3))
    u1, u2, u3 = (fb.reg(cx.t('i32')) for _ in range(3))
    for ar, tr, pr, ur in ((a1, t1, p1, u1), (a2, t2, p2, u2), (a3, t3, p3, u3)):
        fb.op('Null', dst=ar)
        fb.op('Mov', dst=tr, src=i0)
        fb.op('Mov', dst=pr, src=zero)
        fb.op('Mov', dst=ur, src=big_i)
    # Pass 1: neutral -> weakest permanent ground keeper; enemy-owned -> top-3 healthiest/strongest ground occupiers
    a = _army_loop(fb, b, occ_arr, olen, i, 'p1', 'p1d')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', a), b=own, offset='p1')
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, a), offset='p1')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset='p1')
    fb.op('Mov', dst=lr, src=b.call('ent.Entity.get_lifeRatio', a))
    fb.op('JSLt', a=lr, b=life_min, offset='p1')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', a), b=zero, offset='p1_sok')
    fb.op('JSLte', a=b.call('ent.Army.get_supply', a), b=zero, offset='p1')
    fb.label('p1_sok')
    fb.op('Call1', dst=p, fun=pw, arg0=a)
    fb.op('Mov', dst=u, src=b.field(a, '__uid'))
    fb.op('JTrue', cond=enemy_own, offset='p1_en')
    fb.op('JSGt', a=p, b=best, offset='p1r')
    fb.op('JSLt', a=p, b=best, offset='p1w_set')
    fb.op('JSGte', a=u, b=best_u, offset='p1r')
    fb.label('p1w_set')
    fb.op('Mov', dst=best, src=p)
    fb.op('Mov', dst=best_u, src=u)
    fb.op('Mov', dst=weak, src=a)
    fb.label('p1r')
    fb.op('JFalse', cond=b.call('ent.Unit.hasSafeRegen', a), offset='p1')
    fb.op('JSGt', a=p, b=bestr, offset='p1')
    fb.op('JSLt', a=p, b=bestr, offset='p1r_set')
    fb.op('JSGte', a=u, b=bestr_u, offset='p1')
    fb.label('p1r_set')
    fb.op('Mov', dst=bestr, src=p)
    fb.op('Mov', dst=bestr_u, src=u)
    fb.op('Mov', dst=weakr, src=a)
    fb.op('JAlways', offset='p1')
    fb.label('p1_en')
    fb.op('Mov', dst=tier, src=one_i)
    fb.op('JSLt', a=lr, b=healthy_min, offset='p1e_h')
    fb.op('Add', dst=tier, a=tier, b=two_i)
    fb.label('p1e_h')
    fb.op('JFalse', cond=b.call('ent.Unit.hasSafeRegen', a), offset='p1e_r')
    fb.op('Add', dst=tier, a=tier, b=one_i)
    fb.label('p1e_r')
    # Prefer already-ocpin-pinned, fighting, or stationary guards strictly ahead (+4 tier) of unpinned moving passersby
    # so a walking army passing through the occupation ring never evicts a stationary guard out of a1..a3.
    pv = b.call('haxe.ds.ObjectMap.get', pin_map, fb.dyn(a))
    fb.op('JNull', reg=pv, offset='p1e_np')
    fb.op('SafeCast', dst=pin_t, src=pv)
    fb.op('Sub', dst=pin_t, a=now_t, b=pin_t)
    fb.op('JSLt', a=pin_t, b=zero, offset='p1e_np')
    fb.op('JSLte', a=pin_t, b=pin_ttl, offset='p1e_st')
    fb.label('p1e_np')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', a), offset='p1e_st')
    fb.op('JTrue', cond=b.call('ent.Unit.isMoving', a), offset='p1e_mv')
    fb.op('JNotNull', reg=b.call('ent.Entity.getActionDesc', a), offset='p1e_mv')
    fb.label('p1e_st')
    fb.op('Add', dst=tier, a=tier, b=four_i)
    fb.label('p1e_mv')
    _emit_slot_cmp(fb, tier, p, u, t1, p1, u1, 'p1e_2', 'p1e_s1')
    fb.label('p1e_s1')
    for dst_, src_ in ((a3, a2), (t3, t2), (p3, p2), (u3, u2), (a2, a1), (t2, t1), (p2, p1), (u2, u1)):
        fb.op('Mov', dst=dst_, src=src_)
    fb.op('Mov', dst=a1, src=a)
    fb.op('Mov', dst=t1, src=tier)
    fb.op('Mov', dst=p1, src=p)
    fb.op('Mov', dst=u1, src=u)
    fb.op('JAlways', offset='p1')
    fb.label('p1e_2')
    _emit_slot_cmp(fb, tier, p, u, t2, p2, u2, 'p1e_3', 'p1e_s2')
    fb.label('p1e_s2')
    for dst_, src_ in ((a3, a2), (t3, t2), (p3, p2), (u3, u2)):
        fb.op('Mov', dst=dst_, src=src_)
    fb.op('Mov', dst=a2, src=a)
    fb.op('Mov', dst=t2, src=tier)
    fb.op('Mov', dst=p2, src=p)
    fb.op('Mov', dst=u2, src=u)
    fb.op('JAlways', offset='p1')
    fb.label('p1e_3')
    _emit_slot_cmp(fb, tier, p, u, t3, p3, u3, 'p1', 'p1e_s3')
    fb.label('p1e_s3')
    fb.op('Mov', dst=a3, src=a)
    fb.op('Mov', dst=t3, src=tier)
    fb.op('Mov', dst=p3, src=p)
    fb.op('Mov', dst=u3, src=u)
    fb.op('JAlways', offset='p1')
    fb.label('p1d')
    acc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=acc, src=zero)
    fb.op('JTrue', cond=enemy_own, offset='p1_ed')
    fb.op('JNull', reg=weakr, offset='p1k')
    fb.op('Mov', dst=weak, src=weakr)
    fb.op('Mov', dst=best, src=bestr)
    fb.label('p1k')
    fb.op('JNull', reg=weak, offset='hold')
    fb.op('JEq', a=0, b=weak, offset='hold')
    fb.op('JSLte', a=lth, b=zero, offset='unhold')
    fb.op('Mov', dst=acc, src=best)
    fb.op('JAlways', offset='p2_go')
    fb.label('p1_ed')
    fb.op('JNull', reg=a1, offset='hold')
    fb.op('JEq', a=0, b=a1, offset='hold')
    fb.op('JFalse', cond=is_lib_ann, offset='p1_pil')
    # Enemy Liberate/Annex: pin top-3 healthiest/strongest guards; release surplus when local threat <= 0.50 * pinned_pw
    fb.op('JEq', a=0, b=a2, offset='hold')
    fb.op('JEq', a=0, b=a3, offset='hold')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', 0), b=healthy_min, offset='unhold')
    fb.op('Add', dst=acc, a=p1, b=p2)
    fb.op('Add', dst=acc, a=acc, b=p3)
    fb.op('Mul', dst=q, a=acc, b=_ratio(fb, b, OCCHOLD_LOCAL_TH_K))
    fb.op('JSLte', a=loc_th, b=q, offset='unhold')
    fb.op('JAlways', offset='p2_go')
    fb.label('p1_pil')
    fb.op('JSLte', a=lth, b=zero, offset='unhold')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', 0), b=healthy_min, offset='unhold')
    fb.op('Mov', dst=acc, src=p1)
    fb.label('p2_go')
    # Threat exceeds guard coverage: hold additional lowest-__uid defenders until cumulative power reaches ENTER * lth
    req_pw = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=req_pw, a=lth, b=_ratio(fb, b, ENTER))
    fb.op('JSGte', a=acc, b=req_pw, offset='unhold')
    my_u = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=my_u, src=b.field(0, '__uid'))
    p2_life = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=p2_life, src=life_min)
    fb.op('JFalse', cond=enemy_own, offset='p2_lr')
    fb.op('Mov', dst=p2_life, src=healthy_min)
    fb.label('p2_lr')
    x = _army_loop(fb, b, occ_arr, olen, i, 'p2', 'hold')
    fb.op('JEq', a=x, b=weak, offset='p2')
    fb.op('JEq', a=x, b=a1, offset='p2')
    fb.op('JFalse', cond=is_lib_ann, offset='p2_sk')
    fb.op('JEq', a=x, b=a2, offset='p2')
    fb.op('JEq', a=x, b=a3, offset='p2')
    fb.label('p2_sk')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', x), b=own, offset='p2')
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, x), offset='p2')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', x), offset='p2')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', x), b=p2_life, offset='p2')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', x), b=zero, offset='p2_sok')
    fb.op('JSLte', a=b.call('ent.Army.get_supply', x), b=zero, offset='p2')
    fb.label('p2_sok')
    fb.op('Mov', dst=u, src=b.field(x, '__uid'))
    fb.op('JSGte', a=u, b=my_u, offset='p2')
    fb.op('Call1', dst=p, fun=pw, arg0=x)
    fb.op('Add', dst=acc, a=acc, b=p)
    fb.op('JSGte', a=acc, b=req_pw, offset='unhold')
    fb.op('JAlways', offset='p2')
    fb.label('hold')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, OCCHOLD_PIN_MAP), fb.dyn(0),
           fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='end')
    fb.label('unhold')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, OCCHOLD_PIN_MAP), fb.dyn(0))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def _emit_occ_recenter_sweep(cx, helpers):
    """Standalone HL helper `(fac, st) -> void` called every `TASK_T` (2 s) from `tasks.py`:
    1. Refreshes `aimod_occhold` (and `ocpin` stamp) for every living ground occupier of `fac` (including orderless ones).
    2. Recenters any `occhold`-pinned guard that drifted `> OCC_RECENTER_D` (22u) from its `occupiedStructure` back toward
       the village center via `Move` — skipping `spos_owned`, immobile (`getSpeed <= 0`), `!hasControl`, worm-held, or
       already-moving (`getActionDesc != null` on normal recenter) units; when fighting, allows ranged fire within weapon
       range (`daft <= attackRange`) and enemies contesting inside `<= 24u`, while recentering guards chasing rim
       (`> 24u`) or out-of-ring enemies beyond weapon range."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('logic.state.State')], cx.t('void'))
    b = B(fb)
    fac, st = 0, 1
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=st, offset='end')
    my, mlen = _my_armies(fb, b, fac, 'end')
    t = b.field(st, 'time')
    t_d = fb.dyn(t)
    rec_map = _global_map(fb, b, cx, 'ocrec')
    d_soft = b.const('f64', OCC_RECENTER_D)
    d_edge = b.const('f64', OCC_RECENTER_EDGE_D)
    d_hard = b.const('f64', OCC_RECENTER_HARD_D)
    rec_t, urg_t = b.const('f64', OCC_RECENTER_T), b.const('f64', OCC_RECENTER_URG_T)
    f0 = b.const('f64', 0)
    spd_ref_t = cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value
    spd_noref = fb.reg(spd_ref_t)
    fb.op('Null', dst=spd_noref)
    i, k, kcnt = (fb.reg(cx.t('i32')) for _ in range(3))
    ae, oce = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    d, dft, daft, age, sd2, sdt = (fb.reg(cx.t('f64')) for _ in range(6))
    safe_skip2 = b.const('f64', OCC_SAFE_SKIP_D * OCC_SAFE_SKIP_D)
    ocq = fb.reg(cx.t('bool'))
    oc_fn = helpers.get('occhold')
    wh_fn = helpers.get('wormonly')
    if oc_fn is None:
        fb.op('JAlways', offset='end')
    else:
        from rules.micro import skip_withdrawing, spos_owned
        a = _army_loop(fb, b, my, mlen, i, 'lp', 'end')
        fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='lp')
        fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset='lp')
        oc = b.field(a, 'occupiedStructure')
        fb.op('JNull', reg=oc, offset='lp')
        sg = b.field(oc, 'siege')
        fb.op('JNull', reg=sg, offset='lp')
        fb.op('JNull', reg=b.field(sg, 'occupationAction'), offset='lp')
        fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset='lp')
        fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', oc), offset='lp')
        fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, a), offset='lp')
        fb.op('Call1', dst=ocq, fun=oc_fn, arg0=a)
        fb.op('JFalse', cond=ocq, offset='lp')
        # Gate recenter Moves on control, mobility, worm safety, and spos ownership (pin refresh above still ran)
        fb.op('JFalse', cond=b.call('ent.Unit.hasControl', a), offset='lp')
        skip_withdrawing(fb, b, cx, a, t, 'lp')
        fb.op('JSLte', a=b.call('ent.Unit.getSpeed', a, spd_noref), b=f0, offset='lp')
        fb.op('Mov', dst=ae, src=a)
        if wh_fn is not None:
            fb.op('Call1', dst=ocq, fun=wh_fn, arg0=ae)
            fb.op('JTrue', cond=ocq, offset='lp')
        spos_owned(fb, b, cx, a, t, 'rec_nsp')
        fb.op('JAlways', offset='lp')
        fb.label('rec_nsp')
        fb.op('Mov', dst=oce, src=oc)
        fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', ae, oce))
        fb.op('JSLte', a=d, b=d_soft, offset='lp')
        ft = b.call('ent.Entity.getFightingTarget', ae)
        fb.op('JNull', reg=ft, offset='rec_norm')
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', ft), offset='rec_norm')
        fb.op('JEq', a=ft, b=oce, offset='lp')
        fta = b.as_a(ft, 'ent.Army', 'lp')
        # Allow ranged guards inside the ring to keep firing in weapon range (never pull into melee)
        fb.op('Mov', dst=daft, src=b.call('ent.Entity.getDistTo', ae, ft))
        fb.op('JSLte', a=daft, b=b.call('ent.Entity.get_attackRange', ae), offset='lp')
        # Target already outside occupation range and beyond weapon range: recenter immediately
        fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, fta), offset='rec_urg')
        # Target contesting inside <= 24u of village center: allow fighting it (matching leave.py, even for last keeper)
        fb.op('Mov', dst=dft, src=b.call('ent.Entity.getDistTo', ft, oce))
        fb.op('JSLte', a=dft, b=d_hard, offset='lp')
        # Rim target (> 24u, inside ring) beyond weapon range: recenter if drifted > d_edge (23u) or last in-range keeper
        fb.op('JSGt', a=d, b=d_edge, offset='rec_urg')
        fb.op('Mov', dst=kcnt, src=b.const('i32', 0))
        occ_apd = b.field(sg, 'occupyingArmies')
        fb.op('JNull', reg=occ_apd, offset='rec_urg')
        occ_raw = b.field(occ_apd, 'array')
        fb.op('JNull', reg=occ_raw, offset='rec_urg')
        occ_arr = b.cast(occ_raw, 'hl.types.ArrayObj')
        fb.op('JNull', reg=occ_arr, offset='rec_urg')
        x = _army_loop(fb, b, occ_arr, b.field(occ_arr, 'length'), k, 'kl', 'kd')
        fb.op('JNotEq', a=b.call('ent.Entity.get_owner', x), b=fac, offset='kl')
        fb.op('JTrue', cond=b.call('ent.Unit.isFlying', x), offset='kl')
        fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, x), offset='kl')
        fb.op('Incr', dst=kcnt)
        fb.op('JAlways', offset='kl')
        fb.label('kd')
        fb.op('JSLte', a=kcnt, b=b.const('i32', 1), offset='rec_urg')
        fb.op('JAlways', offset='lp')
        fb.label('rec_urg')
        rv1 = b.call('haxe.ds.ObjectMap.get', rec_map, fb.dyn(a))
        fb.op('JNull', reg=rv1, offset='rec_go')
        fb.op('SafeCast', dst=age, src=rv1)
        fb.op('Sub', dst=age, a=t, b=age)
        fb.op('JSLt', a=age, b=urg_t, offset='lp')
        fb.op('JAlways', offset='rec_go')
        fb.label('rec_norm')
        fb.op('JNotNull', reg=b.call('ent.Entity.getActionDesc', ae), offset='lp')
        rv0 = b.call('haxe.ds.ObjectMap.get', rec_map, fb.dyn(a))
        fb.op('JNull', reg=rv0, offset='rec_go')
        fb.op('SafeCast', dst=age, src=rv0)
        fb.op('Sub', dst=age, a=t, b=age)
        fb.op('JSLt', a=age, b=rec_t, offset='lp')
        fb.label('rec_go')
        sx, sy = emit_safe_pos(fb, b, cx, oce, ae)
        _dist2(fb, b, ae, sx, sy, sd2, sdt)
        fb.op('JSLte', a=sd2, b=safe_skip2, offset='lp')
        _moving_to_point(fb, b, cx, a, sx, sy, OCC_SAFE_SKIP_D, 'lp')
        _move_to(fb, b, cx, a, sx, sy, fac, rejected='lp')
        b.call('haxe.ds.ObjectMap.set', rec_map, fb.dyn(a), t_d)
        fb.op('JAlways', offset='lp')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def emit_occ_recenter_sweep(fb, cx, helpers, fac, st, *, new_ids=None, void=None):
    """Call cached `_emit_occ_recenter_sweep` (0 extra regs in caller when `void` is provided)."""
    key = '_occ_rec_sw'
    if key not in helpers:
        helpers[key] = _emit_occ_recenter_sweep(cx, helpers)
    if new_ids is not None:
        new_ids.add(helpers[key])
    dst = fb.reg(cx.t('void')) if void is None else void
    fb.op('Call2', dst=dst, fun=helpers[key], arg0=fac, arg1=st)
