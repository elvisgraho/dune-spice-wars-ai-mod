"""Ground deployable unit AI (Step 24): unified mount/dismount & deploy/undeploy controller across ALL ground
non-harvester deployables (`!ent.Unit.isFlying(a) && a.harvestComponent == null`):
  - Archetype A: Corrino Artillery (`C_Drone` / `C_Drone_Deployed`) — standoff positioning, rock preference, blind-spot
    diver escape, overrun retreat, post-commit idle teardown, and commit-window micro protection.
  - Archetype B: Vernius Repair Stations (`V_Elite`, `V_Hero_1` Nuwa) — proactive activation when friendly Drones
    (`hasFlag(23)`) need repair, clean teardown via `tryUndeploy(false)` + `noMoveAbilities` cleanup on low HP, idle,
    or army march-away.
  - Archetype C: Fremen AA Mobile Turret (`F_Special` / `F_Special_2`) — proactive AA install when hostile flyers enter
    `AA_DEPLOY_R` (95u), survival / anti-diver teardown + backstep (complementing `deploy.py`'s 135u hysteresis).

Zero overlap with flying ships/frigates (`isFlying`) or harvesters (`harvestComponent != null`). Worm safety (`wfled` /
`wepi` / `wormonly`) always takes precedence.

Public exports for Wave 2 wiring:
  - `deploy_micro_block(fb, b, cx, army, now, kind, target_reg, skip_lbl)` — callable from `rules/micro.py`.
  - `build_deployunits(cx, helpers, new_ids)` -> `fun_id` for `AIMilitary.regularUpdate` chain in `behave.py`.
"""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules.commands import LEASE_MISSION, _move_to, _safe_pos, cmd_lease_held, in_order_type
from rules.deploy import UNIT_TGT, _get_drone_need_fn, build_air
from rules.vgate import vanilla_gate
from rules.worm import _get_nearest_rock_fn

# Hysteresis, cooldown, and survival constants (local to deployunits.py; do not edit thresholds.py)
DEP_COMMIT_T = 10.0       # s: minimum deploy commit window before non-emergency teardown or chase-retarget
DEP_REDEP_CD = 8.0        # s: cooldown after undeploy before re-deploying
DEP_OWN_TTL = 15.0        # s: tactical move/retreat ownership TTL (`drt`/`drx`/`dry`)
DEP_TICK_T = 1.0          # s: per-faction regularUpdate tick period
DEP_ART_FLEE_HP = 0.50    # C_Drone_Deployed HP floor under fire/targeted
DEP_ART_DEP_HP = 0.55     # C_Drone minimum mobile HP to deploy (hysteresis above DEP_ART_FLEE_HP)
DEP_ART_CRIT_HP = 0.35    # C_Drone_Deployed unconditional critical HP retreat floor
DEP_ART_DIVER_PAD = 6.0   # u: blind-spot diver breach margin above R_min (floor 28u)
DEP_ART_SAFE_PAD = 20.0   # u: safe hostile distance margin above R_min before deploying (floor 44u)
DEP_ART_OPT_PAD = 12.0    # u: optimal standoff pad inside R_max (`R_opt = R_max - DEP_ART_OPT_PAD`)
DEP_REP_FLEE_HP = 0.38    # V_Elite survival teardown HP floor under fire
DEP_NUWA_FLEE_HP = 0.42   # V_Hero_1 Nuwa survival teardown HP floor under fire
DEP_FREM_FLEE_HP = 0.45   # F_Special / F_Special_2 survival floor
AA_DEPLOY_R = 95.0        # u: hostile flyer range for proactive FSpecialInstall
AA_UNDEPLOY_R = 135.0     # u: hostile flyer hysteresis range (matches deploy.py)

_REP_COMMIT_T = 8.0       # s: repair station idle commit window before teardown
_DRT_ARRIVE_R = 4.5       # u: arrival radius clearing tactical move ownership (`drt`)
_ART_STEP_LOG_T = 5.0     # s: per-unit throttle for `depact` step logs


def _cache_fid(cx, key, fid, new_ids=None):
    cx.__dict__[key] = fid
    cx.__dict__.setdefault('_aimod_du_fids', set()).add(fid)
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _get_cached_fid(cx, key, new_ids=None):
    fid = cx.__dict__.get(key)
    if fid is not None and new_ids is not None:
        new_ids.add(fid)
    return fid


def _stamp_drt(fb, b, cx, a, sx, sy, now):
    for k_, v_ in (('drx', sx), ('dry', sy), ('drt', now)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, k_), fb.dyn(a), fb.dyn(v_))


def deploy_move_owned(fb, b, cx, a, now, active_lbl):
    """Keep the tactical step or withdrawal until arrival at the snapped point or DEP_OWN_TTL."""
    u = _uid('drta')
    drt = _global_map(fb, b, cx, 'drt')
    drv = b.call('haxe.ds.ObjectMap.get', drt, fb.dyn(a))
    fb.op('JNull', reg=drv, offset=u + 'd')
    q, q2, rx, ry = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('SafeCast', dst=q, src=drv)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', DEP_OWN_TTL), offset=u + 'c')
    vx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'drx'), fb.dyn(a))
    vy = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dry'), fb.dyn(a))
    fb.op('JNull', reg=vx, offset=u + 'c')
    fb.op('JNull', reg=vy, offset=u + 'c')
    fb.op('SafeCast', dst=rx, src=vx)
    fb.op('SafeCast', dst=ry, src=vy)
    _dist2(fb, b, a, rx, ry, q, q2)
    fb.op('JSGt', a=q, b=b.const('f64', _DRT_ARRIVE_R ** 2), offset=active_lbl)
    fb.label(u + 'c')
    b.call('haxe.ds.ObjectMap.remove', drt, fb.dyn(a))
    fb.label(u + 'd')


def _ensure_dpt_age(fb, b, cx, dpt, a, now):
    """Ensure `dpt[a]` is stamped if absent; return `dep_age` (`now - dpt[a]`, 0 if just stamped)."""
    u = _uid('dpa')
    dep_age = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dep_age, src=b.const('f64', 0))
    dpv = b.call('haxe.ds.ObjectMap.get', dpt, fb.dyn(a))
    fb.op('JNotNull', reg=dpv, offset=u + 'h')
    b.call('haxe.ds.ObjectMap.set', dpt, fb.dyn(a), fb.dyn(now))
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'h')
    fb.op('SafeCast', dst=dep_age, src=dpv)
    fb.op('Sub', dst=dep_age, a=now, b=dep_age)
    fb.label(u + 'd')
    return dep_age


def _dut_cooldown_jump(fb, b, cx, a, now, cd_s, skip_lbl):
    """Jump to `skip_lbl` if `dut[a]` is set and `now - dut[a] < cd_s`."""
    u = _uid('duc')
    duv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dut'), fb.dyn(a))
    fb.op('JNull', reg=duv, offset=u)
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=duv)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', cd_s), offset=skip_lbl)
    fb.label(u)


def _army_loop_militia(fb, b, arr, alen, i, name, done):
    """Loop head like `_army_loop`, but keeps live non-transported village militia (`isMilitia == True`)."""
    fb.op('Int', dst=i, ptr=b.code.add_i32(0).value)
    b.loop_head(name)
    fb.op('JSGte', a=i, b=alen, offset=done)
    a = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'ent.Army')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=a, offset=name)
    fb.op('JTrue', cond=b.call('ent.Entity.isTransported', a), offset=name)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', a), offset=name)
    return a


def _hostile_visible(fb, b, cx, st, fac, x, xe, skip_lbl):
    """Fall through iff `x` (`xe = (Entity)x`) is a visible hostile (at-war, targeting raider, or hostile neutral militia)."""
    u = _uid('hv')
    ow = b.call('ent.Entity.get_owner', xe)
    fb.op('JNull', reg=ow, offset=u + 'r')
    fb.op('JEq', a=ow, b=fac, offset=skip_lbl)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, ow), offset=skip_lbl)
    fb.op('JAlways', offset=u + 'v')
    fb.label(u + 'r')
    rd = b.field(x, 'raid')
    fb.op('JNull', reg=rd, offset=u + 'm')
    fb.op('JNotEq', a=b.field(rd, 'targetFaction'), b=fac, offset=skip_lbl)
    fb.op('JAlways', offset=u + 'v')
    fb.label(u + 'm')
    fb.op('JFalse', cond=b.field(x, 'isMilitia'), offset=skip_lbl)
    fb.op('JTrue', cond=b.call('ent.Entity.isFightingFaction', xe, fac), offset=u + 'v')
    ms = b.field(x, 'militiaSource')
    fb.op('JNull', reg=ms, offset=skip_lbl)
    sg = b.field(ms, 'siege')
    fb.op('JNull', reg=sg, offset=skip_lbl)
    fb.op('JNotEq', a=b.field(sg, 'besiegingFaction'), b=fac, offset=skip_lbl)
    fb.label(u + 'v')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', xe, fac), offset=skip_lbl)


def _is_worm_active(fb, b, cx, a, ae, now, active_lbl, helpers=None):
    """Jump to `active_lbl` when worm safety owns this army (`wfled` within WORM_HOLD, `wepi` active, or `wormonly`)."""
    u = _uid('duw')
    wv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfled'), fb.dyn(a))
    fb.op('JNull', reg=wv, offset=u + 'ep')
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=wv)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSLte', a=q, b=b.const('f64', WORM_HOLD), offset=active_lbl)
    fb.label(u + 'ep')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wepi'), fb.dyn(a)), offset=active_lbl)
    h = helpers if helpers is not None else getattr(cx, 'helpers', None)
    if h is not None and h.get('wormonly') is not None:
        wh = fb.reg(cx.t('bool'))
        fb.op('Call1', dst=wh, fun=h['wormonly'], arg0=ae)
        fb.op('JTrue', cond=wh, offset=active_lbl)


def _get_pt_is_own_struct_fn(cx, new_ids=None):
    """Cached HL fn: `(fac: Faction, px: f64, py: f64) -> bool`. True when `(px, py)` is within 10u of an own structure."""
    fid = _get_cached_fid(cx, '_aimod_du_ownst', new_ids)
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('f64'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    structs = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset='end')
    slen, i = b.field(structs, 'length'), b.const('i32', 0)
    d2, tmp = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    ste = fb.reg(cx.t('ent.Entity'))
    b.loop_head('loop')
    fb.op('JSGte', a=i, b=slen, offset='end')
    st = b.as_a(b.call('hl.types.ArrayObj.getDyn', structs, i), 'ent.Structure', 'inc')
    fb.op('Mov', dst=ste, src=st)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ste), offset='inc')
    _dist2(fb, b, ste, 1, 2, d2, tmp)
    fb.op('JSGt', a=d2, b=b.const('f64', 100), offset='inc')
    fb.op('Bool', dst=out, value=True)
    fb.op('JAlways', offset='end')
    fb.label('inc')
    fb.op('Incr', dst=i)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    return _cache_fid(cx, '_aimod_du_ownst', fb.build(), new_ids)


def _get_is_artillery_fn(cx, new_ids=None):
    """Cached HL fn: `(a: Army) -> bool`. True for `C_Drone` (`requiresDeployToAttack`) or `C_Drone_Deployed`."""
    fid = _get_cached_fid(cx, '_aimod_du_isart', new_ids)
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JTrue', cond=b.call('ent.Army.requiresDeployToAttack', 0), offset='yes')
    kd = b.field(0, 'kind')
    fb.op('JNull', reg=kd, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('C_Drone_Deployed'))), b=b.const('i32', 0),
          offset='end')
    fb.label('yes')
    fb.op('Bool', dst=out, value=True)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    return _cache_fid(cx, '_aimod_du_isart', fb.build(), new_ids)


def _get_micro_block_fn(cx, new_ids=None):
    """Cached HL fn: `(a: Army, now: f64, kind_i: i32, tgt: Entity, flee_mode: i32) -> bool`.
    `kind_i`: 0=attack, 1=reposition, 2=flee. `flee_mode`: 0=unknown, 1=warzone retreat, 2=kite-flee."""
    fid = _get_cached_fid(cx, '_aimod_du_mblk', new_ids)
    if fid is not None:
        return fid
    is_art = _get_is_artillery_fn(cx, new_ids)
    iar = cx.fn('ent.Army.isInAttackRange')
    iar_ref_t = cx.code.types[iar.type.value].definition.args[2].value
    fb = FB(cx, [cx.t('ent.Army'), cx.t('f64'), cx.t('i32'), cx.t('ent.Entity'), cx.t('i32')], cx.t('bool'))
    b = B(fb)
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', 0), offset='end')
    fb.op('JNotNull', reg=b.field(0, 'harvestComponent'), offset='end')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=0)
    _is_worm_active(fb, b, cx, 0, ae, 1, 'end')

    zi = b.const('i32', 0)
    fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', 0), offset='dep')
    fb.op('JFalse', cond=b.call('ent.Unit.isInDeployLock', 0), offset='chk_drt')
    fb.label('dep')
    fb.op('JEq', a=2, b=b.const('i32', 1), offset='block')  # reposition: ALWAYS block when deployed or in lock
    fb.op('JEq', a=2, b=b.const('i32', 2), offset='dep_flee')
    art = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=art, fun=is_art, arg0=0)
    fb.op('JTrue', cond=art, offset='dep_atk_rng')
    kd = b.field(0, 'kind')
    fb.op('JNull', reg=kd, offset='chk_drt')
    fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('V_Elite'))), b=zi, offset='block')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('V_Hero_1'))), b=zi, offset='chk_drt')
    fb.label('dep_atk_rng')
    fb.op('JNull', reg=3, offset='chk_drt')
    nref = fb.reg(iar_ref_t)
    fb.op('Null', dst=nref)
    in_r = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=in_r, fun=iar.findex.value, arg0=0, arg1=3, arg2=nref)
    fb.op('JTrue', cond=in_r, offset='chk_drt')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='block')
    dpv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dpt'), fb.dyn(0))
    fb.op('JNull', reg=dpv, offset='chk_drt')
    age = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=age, src=dpv)
    fb.op('Sub', dst=age, a=1, b=age)
    fb.op('JSLt', a=age, b=b.const('f64', DEP_COMMIT_T), offset='block')
    fb.op('JAlways', offset='chk_drt')

    fb.label('dep_flee')
    fb.op('JEq', a=4, b=b.const('i32', 1), offset='chk_drt')  # genuine warzone retreat
    fb.op('JEq', a=4, b=b.const('i32', 2), offset='block')    # vanilla kite-flee
    dr_chk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'drt'), fb.dyn(0))
    fb.op('JNull', reg=dr_chk, offset='block')
    dq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=dq, src=dr_chk)
    fb.op('Sub', dst=dq, a=1, b=dq)
    fb.op('JSGte', a=dq, b=b.const('f64', DEP_OWN_TTL), offset='block')

    fb.label('chk_drt')
    deploy_move_owned(fb, b, cx, 0, 1, 'block')
    fb.op('JAlways', offset='end')
    fb.label('block')
    fb.op('Bool', dst=out, value=True)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    return _cache_fid(cx, '_aimod_du_mblk', fb.build(), new_ids)


def deploy_micro_block(fb, b, cx, army, now, kind, target_reg, skip_lbl):
    """Micro guard for ground deployables (callable from `rules/micro.py` in Wave 2).
    `kind`: `'attack'`, `'reposition'`, or `'flee'`. `target_reg`: Entity for `'attack'`, `None` / `opponents` ArrayObj /
    point (`PointImpl` / `{x, y}`) for `'flee'`, or `None` for `'reposition'`. Jumps to `skip_lbl` when blocked."""
    kind_map = {'attack': 0, 'reposition': 1, 'flee': 2}
    if kind not in kind_map:
        raise ValueError(f'deploy_micro_block: unknown kind {kind!r}')
    mblk = _get_micro_block_fn(cx)
    u = _uid('dmb')
    blk = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=blk, value=False)
    ar = army if fb.regs[army] == cx.t('ent.Army') else b.as_a(army, 'ent.Army', u + 'd')
    fb.op('JNull', reg=ar, offset=u + 'd')
    tgt = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=tgt)
    fmode = b.const('i32', 0)
    if kind == 'attack' and target_reg is not None:
        if fb.regs[target_reg] == cx.t('ent.Entity'):
            fb.op('Mov', dst=tgt, src=target_reg)
        else:
            te = b.as_a(target_reg, 'ent.Entity', u + 't0')
            fb.op('Mov', dst=tgt, src=te)
            fb.label(u + 't0')
    elif kind == 'flee' and target_reg is not None:
        tt = fb.regs[target_reg]
        if tt == cx.t('hl.types.ArrayObj'):
            fb.op('Mov', dst=fmode, src=b.const('i32', 1))
            fb.op('JNull', reg=target_reg, offset=u + 'fd')
            fb.op('JSLte', a=b.field(target_reg, 'length'), b=b.const('i32', 0), offset=u + 'fd')
            fb.op('Mov', dst=fmode, src=b.const('i32', 2))
            fb.label(u + 'fd')
        else:
            tdef = cx.code.types[tt].definition
            flist = tdef.resolve_fields(cx.code) if hasattr(tdef, 'resolve_fields') else getattr(tdef, 'fields', [])
            fnames = [f.name.resolve(cx.code) for f in flist]
            if 'x' in fnames and 'y' in fnames:
                ownst = _get_pt_is_own_struct_fn(cx)
                fb.op('JNull', reg=target_reg, offset=u + 'fd')
                ae = fb.reg(cx.t('ent.Entity'))
                fb.op('Mov', dst=ae, src=ar)
                fac = b.call('ent.Entity.get_owner', ae)
                fb.op('JNull', reg=fac, offset=u + 'fd')
                px, py = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
                fb.op('Field', dst=px, obj=target_reg, field=fnames.index('x'))
                fb.op('Field', dst=py, obj=target_reg, field=fnames.index('y'))
                is_st = fb.reg(cx.t('bool'))
                fb.op('Call3', dst=is_st, fun=ownst, arg0=fac, arg1=px, arg2=py)
                fb.op('Mov', dst=fmode, src=b.const('i32', 2))
                fb.op('JFalse', cond=is_st, offset=u + 'fd')
                fb.op('Mov', dst=fmode, src=b.const('i32', 1))
                fb.label(u + 'fd')
    fb.op('CallN', dst=blk, fun=mblk, args=[ar, now, b.const('i32', kind_map[kind]), tgt, fmode])
    fb.label(u + 'd')
    fb.op('JTrue', cond=blk, offset=skip_lbl)


def _get_log_depact_fn(cx, helpers, new_ids):
    """Cached HL fn: `(fac: Faction, a: Army, act: String, why: String) -> void` logging `depact`."""
    if helpers is None or 'log' not in helpers or 'ent' not in helpers:
        return None
    fid = _get_cached_fid(cx, '_aimod_du_log', new_ids)
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('String'), cx.t('String')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=1)
    _log_ev(fb, b, cx, helpers, 'depact', [('f', fb.get(0, 'kind')), ('a', 1), ('act', 2), ('why', 3),
                                           ('hp%', b.call('ent.Entity.get_lifeRatio', ae))])
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=void)
    return _cache_fid(cx, '_aimod_du_log', fb.build(), new_ids)


def _emit_depact(fb, b, cx, log_fid, fac, a, act, why):
    if log_fid is not None:
        void = fb.reg(cx.t('void'))
        fb.op('Call4', dst=void, fun=log_fid, arg0=fac, arg1=a, arg2=fb.string(act), arg3=fb.string(why))


def _get_clean_nomove_fn(cx, new_ids):
    """Cached HL fn: `(orders: ArrayObj, a: Army) -> i32`. Strips stale `noMoveAbilities` entries for `a`."""
    fid = _get_cached_fid(cx, '_aimod_du_cnm', new_ids)
    if fid is not None:
        return fid
    eq = [n.findex.value for n in cx.code.natives if n.name.resolve(cx.code) == 'type_enum_eq']
    if len(eq) != 1:
        raise ValueError(f'deployunits: expected one native type_enum_eq, found {eq}')
    fb = FB(cx, [cx.t('hl.types.ArrayObj'), cx.t('ent.Army')], cx.t('i32'))
    b = B(fb)
    nm = b.const('i32', 0)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    on, zi, one = b.field(0, 'length'), b.const('i32', 0), b.const('i32', 1)
    k, j, same = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('bool'))
    unit, tgt = fb.reg(cx.t('ent.Unit')), fb.reg(cx.t('DisplayTarget'))
    fb.op('Mov', dst=unit, src=1)
    fb.op('MakeEnum', dst=tgt, construct=UNIT_TGT, args=[unit])
    fb.op('Mov', dst=k, src=zi)
    b.loop_head('ord')
    fb.op('JSGte', a=k, b=on, offset='end')
    o = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, k), 'logic.ai.AIOrder')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=o, offset='ord')
    blocks = b.field(o, 'noMoveAbilities')
    fb.op('JNull', reg=blocks, offset='ord')
    fb.op('Mov', dst=j, src=b.field(blocks, 'length'))
    b.loop_head('blk')
    fb.op('JSLte', a=j, b=zi, offset='ord')
    fb.op('Sub', dst=j, a=j, b=one)
    ab = b.as_a(b.call('hl.types.ArrayObj.getDyn', blocks, j), 'logic.faction.Ability', 'blk')
    fb.op('Call2', dst=same, fun=eq[0], arg0=b.field(ab, 'src'), arg1=tgt)
    fb.op('JFalse', cond=same, offset='blk')
    b.call('hl.types.ArrayObj.remove', blocks, fb.dyn(ab))
    fb.op('Incr', dst=nm)
    fb.op('JAlways', offset='blk')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=nm)
    return _cache_fid(cx, '_aimod_du_cnm', fb.build(), new_ids)


def _get_try_undeploy_fn(cx, new_ids):
    """Cached HL fn: `(orders: ArrayObj, a: Army, now: f64) -> bool`.
    Calls `tryUndeploy(a, ref(false))`, strips `noMoveAbilities`, stamps `dut[a] = now`, clears `dpt[a]`."""
    fid = _get_cached_fid(cx, '_aimod_du_undep', new_ids)
    if fid is not None:
        return fid
    cnm = _get_clean_nomove_fn(cx, new_ids)
    tu = cx.fn('ent.Unit.tryUndeploy')
    ref_t = cx.code.types[tu.type.value].definition.args[1].value
    fb = FB(cx, [cx.t('hl.types.ArrayObj'), cx.t('ent.Army'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ok, value=False)
    g = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    auto, ref = fb.reg(cx.t('bool')), fb.reg(ref_t)
    fb.op('Bool', dst=auto, value=False)
    fb.op('Ref', dst=ref, src=auto)
    fb.op('Call2', dst=ok, fun=tu.findex.value, arg0=1, arg1=ref)
    fb.op('JFalse', cond=ok, offset='end')
    nm = fb.reg(cx.t('i32'))
    fb.op('Call2', dst=nm, fun=cnm, arg0=0, arg1=1)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'dut'), fb.dyn(1), fb.dyn(2))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'dpt'), fb.dyn(1))
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=ok)
    return _cache_fid(cx, '_aimod_du_undep', fb.build(), new_ids)


def _get_use_unit_ability_fn(cx, new_ids):
    """Cached HL fn: `(fac: Faction, a: Army, ab_id: String, now: f64) -> bool`."""
    fid = _get_cached_fid(cx, '_aimod_du_uab', new_ids)
    if fid is not None:
        return fid
    cua, uao = cx.fn('logic.faction.AbilityManager.canUseAbilityOn'), cx.fn('logic.faction.AbilityManager.useAbilityOn')
    cua_a = [a.value for a in cx.code.types[cua.type.value].definition.args]
    uao_a = [a.value for a in cx.code.types[uao.type.value].definition.args]
    rt = cx.code.types[uao.type.value].definition.ret.value
    succ_i = [c.name.resolve(cx.code) for c in cx.code.types[rt].definition.constructs].index('Success')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('String'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    g = fb.try_()
    for r in (0, 1, 2):
        fb.op('JNull', reg=r, offset='end')
    abm = b.call('ent.Faction.get_abilities', 0)
    fb.op('JNull', reg=abm, offset='end')
    unit, dt, pdo = fb.reg(cx.t('ent.Unit')), fb.reg(cx.t('DisplayTarget')), fb.reg(cx.t('dynobj'))
    fb.op('Mov', dst=unit, src=1)
    fb.op('MakeEnum', dst=dt, construct=UNIT_TGT, args=[unit])
    fb.op('New', dst=pdo)
    fb.op('DynSet', obj=pdo, field=cx.s('src'), src=fb.dyn(dt))
    ca, ua = fb.reg(cua_a[2]), fb.reg(uao_a[2])
    fb.op('ToVirtual', dst=ca, src=pdo)
    fb.op('ToVirtual', dst=ua, src=pdo)
    nregs = [fb.reg(t) for t in (cua_a[3], cua_a[4], uao_a[3], uao_a[4])]
    for r in nregs:
        fb.op('Null', dst=r)
    can = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=can, fun=cua.findex.value, args=[abm, 2, ca, nregs[0], nregs[1]])
    fb.op('JFalse', cond=can, offset='end')
    res, ix = fb.reg(rt), fb.reg(cx.t('i32'))
    fb.op('CallN', dst=res, fun=uao.findex.value, args=[abm, 2, ua, nregs[2], nregs[3]])
    fb.op('JNull', reg=res, offset='end')
    fb.op('EnumIndex', dst=ix, value=res)
    fb.op('JNotEq', a=ix, b=b.const('i32', succ_i), offset='end')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'dpt'), fb.dyn(1), fb.dyn(3))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'drt'), fb.dyn(1))
    fb.op('Bool', dst=out, value=True)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    return _cache_fid(cx, '_aimod_du_uab', fb.build(), new_ids)


def _get_nearest_hostile_fn(cx, new_ids):
    """Cached HL fn: `(fac: Faction, a: Entity, max_r: f64, ground_only: bool) -> Army | null`."""
    fid = _get_cached_fid(cx, '_aimod_du_nhost', new_ids)
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64'), cx.t('bool')], cx.t('ent.Army'))
    b = B(fb)
    best = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=best)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    st = _state(fb, b, cx)
    armies = b.field(st, 'armies')
    fb.op('JNull', reg=armies, offset='end')
    i, bd, d, xe = fb.reg(cx.t('i32')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=bd, src=2)
    x = _army_loop_militia(fb, b, armies, b.field(armies, 'length'), i, 'loop', 'end')
    fb.op('JNotNull', reg=b.field(x, 'harvestComponent'), offset='loop')
    fb.op('JFalse', cond=3, offset='chk')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', x), offset='loop')
    fb.label('chk')
    fb.op('Mov', dst=xe, src=x)
    _hostile_visible(fb, b, cx, st, 0, x, xe, 'loop')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', 1, xe))
    fb.op('JSGt', a=d, b=bd, offset='loop')
    fb.op('Mov', dst=bd, src=d)
    fb.op('Mov', dst=best, src=x)
    fb.op('JAlways', offset='loop')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=best)
    return _cache_fid(cx, '_aimod_du_nhost', fb.build(), new_ids)


def _get_has_target_in_range_fn(cx, new_ids):
    """Cached HL fn: `(fac: Faction, a: Army, ord_tgt: Entity) -> bool`."""
    fid = _get_cached_fid(cx, '_aimod_du_htgt', new_ids)
    if fid is not None:
        return fid
    iar = cx.fn('ent.Army.isInAttackRange')
    iar_ref_t = cx.code.types[iar.type.value].definition.args[2].value
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    st = _state(fb, b, cx)
    nref, ok = fb.reg(iar_ref_t), fb.reg(cx.t('bool'))
    fb.op('Null', dst=nref)
    fb.op('JNull', reg=2, offset='scan_a')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', 2), offset='scan_a')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', 2, 0), offset='scan_a')
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', 2, 0), offset='scan_a')
    ow0 = b.call('ent.Entity.get_owner', 2)
    fb.op('JNull', reg=ow0, offset='scan_a')  # neutral raiders/militia handled in scan_a; neutral Villages unattackable
    fb.op('JEq', a=ow0, b=0, offset='scan_a')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, ow0), offset='scan_a')
    ost = b.as_a(2, 'ent.Structure', 'ord_atk')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', ost), offset='scan_a')
    fb.label('ord_atk')
    fb.op('Call3', dst=ok, fun=iar.findex.value, arg0=1, arg1=2, arg2=nref)
    fb.op('JTrue', cond=ok, offset='yes')
    fb.label('scan_a')
    armies = b.field(st, 'armies')
    fb.op('JNull', reg=armies, offset='scan_s')
    i, xe = fb.reg(cx.t('i32')), fb.reg(cx.t('ent.Entity'))
    x = _army_loop_militia(fb, b, armies, b.field(armies, 'length'), i, 'al', 'scan_s')
    fb.op('JNotNull', reg=b.field(x, 'harvestComponent'), offset='al')
    fb.op('Mov', dst=xe, src=x)
    _hostile_visible(fb, b, cx, st, 0, x, xe, 'al')
    fb.op('JFalse', cond=b.call('ent.Unit.canBeAttacked', x, 0), offset='al')
    fb.op('Call3', dst=ok, fun=iar.findex.value, arg0=1, arg1=xe, arg2=nref)
    fb.op('JTrue', cond=ok, offset='yes')
    fb.op('JAlways', offset='al')
    fb.label('scan_s')
    facs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    zi, k, j = b.const('i32', 0), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=k, src=zi)
    b.loop_head('fl')
    fb.op('JSGte', a=k, b=b.field(facs, 'length'), offset='end')
    of = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=of, offset='fl')
    fb.op('JEq', a=of, b=0, offset='fl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, of), offset='fl')
    ss = b.cast(fb.get(of, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset='fl')
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('sl')
    fb.op('JSGte', a=j, b=b.field(ss, 'length'), offset='fl')
    sv = b.call('hl.types.ArrayObj.getDyn', ss, j)
    fb.op('Incr', dst=j)
    ss_s = b.as_a(sv, 'ent.Structure', 'sl')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', ss_s), offset='sl')
    fb.op('Mov', dst=se, src=ss_s)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset='sl')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', se, 0), offset='sl')
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', se, 0), offset='sl')
    fb.op('Call3', dst=ok, fun=iar.findex.value, arg0=1, arg1=se, arg2=nref)
    fb.op('JTrue', cond=ok, offset='yes')
    fb.op('JAlways', offset='sl')
    fb.label('yes')
    fb.op('Bool', dst=out, value=True)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    return _cache_fid(cx, '_aimod_du_htgt', fb.build(), new_ids)


def _get_step_to_pt_fn(cx, new_ids):
    """Cached HL fn: `(fac: Faction, a: Army, px: f64, py: f64, now: f64) -> bool`. `_move_to` + stamps `drt/drx/dry`."""
    fid = _get_cached_fid(cx, '_aimod_du_steppt', new_ids)
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('f64'), cx.t('f64'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    sx, sy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _move_to(fb, b, cx, 1, 2, 3, 0, rejected='end', sent_point=(sx, sy))
    _stamp_drt(fb, b, cx, 1, sx, sy, 4)
    fb.op('Bool', dst=out, value=True)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    return _cache_fid(cx, '_aimod_du_steppt', fb.build(), new_ids)


def _get_retreat_home_fn(cx, helpers, new_ids):
    """Cached HL fn: `(fac: Faction, a: Army, now: f64) -> bool`. Retreats `a` to nearest safe own structure."""
    fid = _get_cached_fid(cx, '_aimod_du_rhome', new_ids)
    if fid is not None:
        return fid
    from rules.strand import _nearest_home
    steppt = _get_step_to_pt_fn(cx, new_ids)
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    ae, near = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=1)
    nd, px, py = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _nearest_home(fb, b, cx, helpers, 0, 1, ae, near, nd, 'fb_mb', 'durh')
    fb.op('JAlways', offset='has_near')
    fb.label('fb_mb')
    mb = b.call('ent.Faction.get_mainBase', 0)
    fb.op('JNull', reg=mb, offset='end')
    fb.op('Mov', dst=near, src=mb)
    fb.label('has_near')
    _safe_pos(fb, b, cx, near, b.field(ae, 'posx'), b.field(ae, 'posy'), px, py, fallback='fb_pos')
    fb.op('JAlways', offset='do_mv')
    fb.label('fb_pos')
    fb.op('Mov', dst=px, src=b.field(near, 'posx'))
    fb.op('Mov', dst=py, src=b.field(near, 'posy'))
    fb.label('do_mv')
    fb.op('CallN', dst=out, fun=steppt, args=[0, 1, px, py, 2])
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    return _cache_fid(cx, '_aimod_du_rhome', fb.build(), new_ids)


def _get_backstep_fn(cx, new_ids):
    """Cached HL fn: `(fac: Faction, a: Army, away_x: f64, away_y: f64, step_d: f64, now: f64) -> bool`."""
    fid = _get_cached_fid(cx, '_aimod_du_bstep', new_ids)
    if fid is not None:
        return fid
    steppt = _get_step_to_pt_fn(cx, new_ids)
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('f64'), cx.t('f64'), cx.t('f64'), cx.t('f64')],
            cx.t('bool'))
    b = B(fb)
    out = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    dx, dy, d2, ln, px, py = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Sub', dst=dx, a=b.field(1, 'posx'), b=2)
    fb.op('Sub', dst=dy, a=b.field(1, 'posy'), b=3)
    fb.op('Mul', dst=d2, a=dx, b=dx)
    fb.op('Mul', dst=ln, a=dy, b=dy)
    fb.op('Add', dst=d2, a=d2, b=ln)
    fb.op('JSLte', a=d2, b=b.const('f64', 1), offset='end')
    fb.op('Mov', dst=ln, src=b.call('hxd.$Math.sqrt', d2))
    fb.op('Mul', dst=px, a=dx, b=4)
    fb.op('SDiv', dst=px, a=px, b=ln)
    fb.op('Add', dst=px, a=b.field(1, 'posx'), b=px)
    fb.op('Mul', dst=py, a=dy, b=4)
    fb.op('SDiv', dst=py, a=py, b=ln)
    fb.op('Add', dst=py, a=b.field(1, 'posy'), b=py)
    fb.op('CallN', dst=out, fun=steppt, args=[0, 1, px, py, 5])
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    return _cache_fid(cx, '_aimod_du_bstep', fb.build(), new_ids)


def _get_artillery_tick_fn(cx, helpers, new_ids):
    """Cached HL fn: `(fac: Faction, orders: ArrayObj, a: Army, now: f64) -> void`.
    Archetype A — Corrino Artillery (`C_Drone` / `C_Drone_Deployed`)."""
    fid = _get_cached_fid(cx, '_aimod_du_art', new_ids)
    if fid is not None:
        return fid
    nhost = _get_nearest_hostile_fn(cx, new_ids)
    htgt = _get_has_target_in_range_fn(cx, new_ids)
    undep = _get_try_undeploy_fn(cx, new_ids)
    rhome = _get_retreat_home_fn(cx, helpers, new_ids)
    bstep = _get_backstep_fn(cx, new_ids)
    steppt = _get_step_to_pt_fn(cx, new_ids)
    nrock = _get_nearest_rock_fn(cx)
    new_ids.add(nrock)
    log_fid = _get_log_depact_fn(cx, helpers, new_ids)
    own_fn, thr_fn = helpers.get('own'), helpers.get('threat')

    fb = FB(cx, [cx.t('ent.Faction'), cx.t('hl.types.ArrayObj'), cx.t('ent.Army'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    g = fb.try_()
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=2)
    r_max, r_min, r_opt, hp, d_e, d_t = (fb.reg(cx.t('f64')) for _ in range(6))
    q, q2, lim, d_want, px, py = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Mov', dst=r_max, src=b.call('ent.Entity.get_attackRange', ae))
    fb.op('JSGt', a=r_max, b=b.const('f64', 1), offset='rmax_ok')
    fb.op('Mov', dst=r_max, src=b.const('f64', 80))
    fb.label('rmax_ok')
    fb.op('Mov', dst=r_min, src=b.call('ent.Unit.getMinRange', 2))
    fb.op('Sub', dst=r_opt, a=r_max, b=b.const('f64', DEP_ART_OPT_PAD))
    fb.op('Mov', dst=hp, src=b.call('ent.Entity.get_lifeRatio', ae))

    f_false, ok = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=f_false, value=False)
    st = _state(fb, b, cx)
    e_near = fb.reg(cx.t('ent.Army'))
    fb.op('Mov', dst=q, src=b.const('f64', 80))
    fb.op('JSLte', a=r_max, b=q, offset='rscan_ok')
    fb.op('Mov', dst=q, src=r_max)
    fb.label('rscan_ok')
    fb.op('Call4', dst=e_near, fun=nhost, arg0=0, arg1=ae, arg2=q, arg3=f_false)
    fb.op('Mov', dst=d_e, src=b.const('f64', 9999))
    fb.op('JNull', reg=e_near, offset='e_ok')
    fb.op('Mov', dst=d_e, src=b.call('ent.Entity.getDistTo', ae, e_near))
    fb.label('e_ok')

    ord_r = fb.reg(cx.t('logic.ai.AIOrder'))
    ord_tgt, tgt = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=ord_tgt)
    fb.op('Null', dst=tgt)
    _order_of(fb, b, cx, 0, 2, ord_r, 'no_ord')
    ot = b.field(ord_r, 'type')
    fb.op('JNull', reg=ot, offset='no_ord')
    oix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=oix, value=ot)
    fb.op('JEq', a=oix, b=b.const('i32', MILITARY), offset='ord_mil')
    fb.op('JNotEq', a=oix, b=b.const('i32', DEFENSE), offset='no_ord')
    fb.op('JNull', reg=e_near, offset='no_ord')
    fb.op('Mov', dst=tgt, src=e_near)
    fb.op('JAlways', offset='no_ord')
    fb.label('ord_mil')
    rt = b.cast(b.call('logic.ai.AIOrder.getTarget', ord_r), 'ent.Entity')
    fb.op('JNull', reg=rt, offset='no_ord')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', rt), offset='no_ord')
    tow = b.call('ent.Entity.get_owner', rt)
    fb.op('JNull', reg=tow, offset='mil_st')
    fb.op('JEq', a=tow, b=0, offset='no_ord')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, tow), offset='no_ord')
    fb.label('mil_st')
    fb.op('Mov', dst=ord_tgt, src=rt)
    tst0 = b.as_a(rt, 'ent.Structure', 'mil_atk')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', tst0), offset='mil_mb')
    fb.op('JNull', reg=e_near, offset='no_ord')  # Village unattackable: only aim at hostile army/militia
    fb.op('Mov', dst=tgt, src=e_near)
    fb.op('JAlways', offset='no_ord')
    fb.label('mil_mb')
    fb.op('JNull', reg=tow, offset='no_ord')
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', rt, 0), offset='no_ord')
    fb.label('mil_atk')
    fb.op('Mov', dst=tgt, src=rt)
    fb.label('no_ord')
    dpt = _global_map(fb, b, cx, 'dpt')
    fb.op('JFalse', cond=b.call('ent.Unit.isDeployed', 2), offset='mobile')

    # --- Deployed C_Drone_Deployed ---
    dep_age = _ensure_dpt_age(fb, b, cx, dpt, 2, 3)
    why_s = fb.reg(cx.t('String'))
    fb.op('Null', dst=why_s)
    act_mode = b.const('i32', 0)  # 1=home, 2=backstep, 3=undeploy-only
    # (i) Low HP emergency
    fb.op('JSLt', a=hp, b=_ratio(fb, b, DEP_ART_CRIT_HP), offset='td_hp')
    fb.op('JSGte', a=hp, b=_ratio(fb, b, DEP_ART_FLEE_HP), offset='chk_diver')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='td_hp')
    fb.op('JNull', reg=e_near, offset='chk_diver')
    fb.op('JNotEq', a=b.call('ent.Entity.getFightingTarget', e_near), b=ae, offset='chk_diver')
    fb.label('td_hp')
    fb.op('Mov', dst=why_s, src=fb.string('art_hp'))
    fb.op('Mov', dst=act_mode, src=b.const('i32', 1))
    fb.op('JAlways', offset='do_td')
    # (ii) Blind-spot diver breach
    fb.label('chk_diver')
    fb.op('JNull', reg=e_near, offset='chk_idle')
    fb.op('Add', dst=lim, a=r_min, b=b.const('f64', DEP_ART_DIVER_PAD))
    fb.op('JSGte', a=lim, b=b.const('f64', 28), offset='div_lim')
    fb.op('Mov', dst=lim, src=b.const('f64', 28))
    fb.label('div_lim')
    fb.op('JSGt', a=d_e, b=lim, offset='chk_overrun')
    fb.op('JEq', a=b.call('ent.Entity.getFightingTarget', e_near), b=ae, offset='td_div')
    if own_fn is not None and thr_fn is not None:
        fb.op('Call4', dst=q, fun=own_fn, arg0=0, arg1=ae, arg2=b.const('f64', 70), arg3=2)
        fb.op('Call3', dst=q2, fun=thr_fn, arg0=0, arg1=ae, arg2=b.const('f64', 80))
        fb.op('JSLt', a=q, b=q2, offset='td_div')
    fb.op('JSGte', a=hp, b=_ratio(fb, b, 0.72), offset='chk_overrun')
    fb.op('Add', dst=lim, a=r_min, b=b.const('f64', 4))
    fb.op('JSLte', a=d_e, b=lim, offset='td_div')
    fb.op('JAlways', offset='chk_overrun')
    fb.label('td_div')
    fb.op('Mov', dst=why_s, src=fb.string('art_diver'))
    fb.op('Mov', dst=act_mode, src=b.const('i32', 2))
    fb.op('JSGte', a=hp, b=_ratio(fb, b, 0.45), offset='do_td')
    fb.op('Mov', dst=act_mode, src=b.const('i32', 1))
    fb.op('JAlways', offset='do_td')
    # (iii) Overrun front
    fb.label('chk_overrun')
    if own_fn is not None and thr_fn is not None:
        fb.op('JSGt', a=d_e, b=b.const('f64', 75), offset='chk_idle')
        fb.op('Call4', dst=q, fun=own_fn, arg0=0, arg1=ae, arg2=b.const('f64', 70), arg3=2)
        fb.op('Call3', dst=q2, fun=thr_fn, arg0=0, arg1=ae, arg2=b.const('f64', 80))
        fb.op('JSLte', a=q2, b=b.const('f64', 0), offset='chk_idle')
        fb.op('Mul', dst=q2, a=q2, b=_ratio(fb, b, 0.35))
        fb.op('JSGte', a=q, b=q2, offset='chk_idle')
        fb.op('Mov', dst=why_s, src=fb.string('art_overrun'))
        fb.op('Mov', dst=act_mode, src=b.const('i32', 1))
        fb.op('JAlways', offset='do_td')
    # (iv) Post-commit idle (or immediate teardown when stranded alone on a non-MainBase Village with no target)
    fb.label('chk_idle')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='end')
    has_t = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=has_t, fun=htgt, arg0=0, arg1=2, arg2=tgt)
    fb.op('JTrue', cond=has_t, offset='end')
    fb.op('JNull', reg=ord_r, offset='idle_age')
    fb.op('JNull', reg=ord_tgt, offset='idle_age')
    ost = b.as_a(ord_tgt, 'ent.Structure', 'idle_age')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', ost), offset='idle_age')
    ou = b.field(ord_r, 'units')
    fb.op('JNull', reg=ou, offset='idle_age')
    fb.op('JSLte', a=b.field(ou, 'length'), b=b.const('i32', 1), offset='td_idle')
    fb.label('idle_age')
    fb.op('JSLt', a=dep_age, b=b.const('f64', DEP_COMMIT_T), offset='end')
    fb.label('td_idle')
    fb.op('Mov', dst=why_s, src=fb.string('art_idle'))
    fb.op('Mov', dst=act_mode, src=b.const('i32', 3))

    fb.label('do_td')
    fb.op('Call3', dst=ok, fun=undep, arg0=1, arg1=2, arg2=3)
    fb.op('JFalse', cond=ok, offset='end')
    if log_fid is not None:
        fb.op('Call4', dst=void, fun=log_fid, arg0=0, arg1=2, arg2=fb.string('undeploy'), arg3=why_s)
    fb.op('JEq', a=act_mode, b=b.const('i32', 1), offset='td_home')
    fb.op('JNotEq', a=act_mode, b=b.const('i32', 2), offset='end')
    fb.op('JNull', reg=e_near, offset='td_home')
    fb.op('CallN', dst=ok, fun=bstep, args=[0, 2, b.field(e_near, 'posx'), b.field(e_near, 'posy'),
                                            b.const('f64', 45), 3])
    fb.op('JTrue', cond=ok, offset='end')
    fb.label('td_home')
    fb.op('Call3', dst=ok, fun=rhome, arg0=0, arg1=2, arg2=3)
    fb.op('JTrue', cond=ok, offset='end')
    fb.op('JNull', reg=e_near, offset='td_pend')
    fb.op('CallN', dst=ok, fun=bstep, args=[0, 2, b.field(e_near, 'posx'), b.field(e_near, 'posy'),
                                            b.const('f64', 45), 3])
    fb.op('JTrue', cond=ok, offset='end')
    fb.label('td_pend')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'drp'), fb.dyn(2), fb.dyn(3))
    mb_p = b.call('ent.Faction.get_mainBase', 0)
    fb.op('JNull', reg=mb_p, offset='end')
    _stamp_drt(fb, b, cx, 2, b.field(mb_p, 'posx'), b.field(mb_p, 'posy'), 3)
    fb.op('JAlways', offset='end')

    # --- Mobile C_Drone ---
    fb.label('mobile')
    drp = _global_map(fb, b, cx, 'drp')
    dpv = b.call('haxe.ds.ObjectMap.get', drp, fb.dyn(2))
    fb.op('JNull', reg=dpv, offset='mob_hp')
    b.call('haxe.ds.ObjectMap.remove', drp, fb.dyn(2))
    fb.op('SafeCast', dst=q, src=dpv)
    fb.op('Sub', dst=q, a=3, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', DEP_OWN_TTL), offset='mob_hp')
    fb.op('Call3', dst=ok, fun=rhome, arg0=0, arg1=2, arg2=3)
    fb.op('JTrue', cond=ok, offset='end')
    fb.op('JNull', reg=e_near, offset='end')
    fb.op('CallN', dst=ok, fun=bstep, args=[0, 2, b.field(e_near, 'posx'), b.field(e_near, 'posy'),
                                            b.const('f64', 45), 3])
    fb.op('JAlways', offset='end')
    fb.label('mob_hp')
    fb.op('JSLt', a=hp, b=_ratio(fb, b, DEP_ART_DEP_HP), offset='end')
    fmv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'fmsent'), fb.dyn(2))
    fb.op('JNull', reg=fmv, offset='fm_ok')
    fb.op('SafeCast', dst=q, src=fmv)
    fb.op('Sub', dst=q, a=3, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', DEP_REDEP_CD), offset='end')
    fb.label('fm_ok')
    undep_age = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=undep_age, src=b.const('f64', 999))
    duv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'dut'), fb.dyn(2))
    fb.op('JNull', reg=duv, offset='du_ok')
    fb.op('SafeCast', dst=undep_age, src=duv)
    fb.op('Sub', dst=undep_age, a=3, b=undep_age)
    fb.label('du_ok')
    safe_r = fb.reg(cx.t('f64'))
    fb.op('Add', dst=safe_r, a=r_min, b=b.const('f64', DEP_ART_SAFE_PAD))
    fb.op('JSGte', a=safe_r, b=b.const('f64', 44), offset='sr_ok')
    fb.op('Mov', dst=safe_r, src=b.const('f64', 44))
    fb.label('sr_ok')
    deploy_move_owned(fb, b, cx, 2, 3, 'end')
    fb.op('JSLt', a=undep_age, b=b.const('f64', DEP_REDEP_CD), offset='chk_cd_e')
    fb.op('JAlways', offset='chk_tgt')
    fb.label('chk_cd_e')
    fb.op('JSLt', a=d_e, b=safe_r, offset='end')
    fb.label('chk_tgt')
    fb.op('JNull', reg=tgt, offset='end')
    fb.op('Mov', dst=d_t, src=b.call('ent.Entity.getDistTo', ae, tgt))
    fb.op('Add', dst=lim, a=r_max, b=b.const('f64', 25))
    fb.op('JSGt', a=d_t, b=lim, offset='end')
    fb.op('Mov', dst=d_want, src=r_opt)
    fb.op('JSLte', a=r_max, b=b.const('f64', 80), offset='dw_ok')
    tst = b.as_a(tgt, 'ent.Structure', 'dw_ok')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', tst), offset='dw_ok')
    fb.op('Mov', dst=d_want, src=b.const('f64', 87))
    fb.label('dw_ok')
    fb.op('Add', dst=lim, a=r_min, b=b.const('f64', 15))
    fb.op('JSLt', a=d_e, b=lim, offset='step_host')
    fb.op('Add', dst=lim, a=r_min, b=b.const('f64', 12))
    fb.op('JSLt', a=d_t, b=lim, offset='step_tgt')
    fb.op('JSLt', a=d_want, b=b.const('f64', 85), offset='chk_dep')
    fb.op('JSLt', a=d_t, b=b.const('f64', 82), offset='step_tgt')
    fb.op('JAlways', offset='chk_dep')

    fb.label('step_host')
    fb.op('JNull', reg=e_near, offset='end')
    fb.op('CallN', dst=ok, fun=bstep, args=[0, 2, b.field(e_near, 'posx'), b.field(e_near, 'posy'),
                                            b.const('f64', 45), 3])
    fb.op('JFalse', cond=ok, offset='end')
    _throttle(fb, b, cx, 'depstep', 2, _ART_STEP_LOG_T, 'end')
    _emit_depact(fb, b, cx, log_fid, 0, 2, 'step', 'art_pos')
    fb.op('JAlways', offset='end')

    fb.label('step_tgt')
    fb.op('JSLte', a=d_t, b=b.const('f64', 1), offset='end')
    fb.op('Sub', dst=q, a=d_want, b=d_t)
    fb.op('JSLt', a=q, b=b.const('f64', 8.0), offset='chk_dep')
    fb.op('Sub', dst=q, a=b.field(ae, 'posx'), b=b.field(tgt, 'posx'))
    fb.op('Sub', dst=q2, a=b.field(ae, 'posy'), b=b.field(tgt, 'posy'))
    fb.op('Mul', dst=px, a=q, b=d_want)
    fb.op('SDiv', dst=px, a=px, b=d_t)
    fb.op('Add', dst=px, a=b.field(tgt, 'posx'), b=px)
    fb.op('Mul', dst=py, a=q2, b=d_want)
    fb.op('SDiv', dst=py, a=py, b=d_t)
    fb.op('Add', dst=py, a=b.field(tgt, 'posy'), b=py)
    fb.op('CallN', dst=ok, fun=steppt, args=[0, 2, px, py, 3])
    fb.op('JFalse', cond=ok, offset='end')
    _throttle(fb, b, cx, 'depstep', 2, _ART_STEP_LOG_T, 'end')
    _emit_depact(fb, b, cx, log_fid, 0, 2, 'step', 'art_pos')
    fb.op('JAlways', offset='end')

    fb.label('chk_dep')
    fb.op('Add', dst=lim, a=r_min, b=b.const('f64', 16))
    fb.op('JSLt', a=d_t, b=lim, offset='end')
    fb.op('Sub', dst=lim, a=r_max, b=b.const('f64', 5))
    fb.op('JSGt', a=d_t, b=lim, offset='end')
    fb.op('JSLt', a=d_e, b=safe_r, offset='end')
    fb.op('JSLt', a=undep_age, b=b.const('f64', DEP_REDEP_CD), offset='end')
    fb.op('JFalse', cond=b.call('ent.Unit.canDeploy', 2), offset='end')
    fb.op('Call3', dst=ok, fun=htgt, arg0=0, arg1=2, arg2=tgt)
    fb.op('JFalse', cond=ok, offset='end')
    fb.op('JFalse', cond=b.call('ent.Entity.isOnSand', ae), offset='do_dep')
    rk = fb.reg(cx.t('h2d.col.PointImpl'))
    fb.op('Call1', dst=rk, fun=nrock, arg0=2)
    fb.op('JNull', reg=rk, offset='do_dep')
    fb.op('Mov', dst=px, src=b.field(rk, 'x'))
    fb.op('Mov', dst=py, src=b.field(rk, 'y'))
    _dist2(fb, b, ae, px, py, q, q2)
    fb.op('JSLte', a=q, b=b.const('f64', 9), offset='do_dep')
    fb.op('JSGt', a=q, b=b.const('f64', 625), offset='do_dep')
    _dist2(fb, b, tgt, px, py, q, q2)
    fb.op('Add', dst=lim, a=r_min, b=b.const('f64', 18))
    fb.op('Mul', dst=lim, a=lim, b=lim)
    fb.op('JSLt', a=q, b=lim, offset='do_dep')
    fb.op('Sub', dst=lim, a=r_max, b=b.const('f64', 6))
    fb.op('Mul', dst=lim, a=lim, b=lim)
    fb.op('JSGt', a=q, b=lim, offset='do_dep')
    fb.op('CallN', dst=ok, fun=steppt, args=[0, 2, px, py, 3])
    fb.op('JFalse', cond=ok, offset='do_dep')
    _throttle(fb, b, cx, 'depstep', 2, _ART_STEP_LOG_T, 'end')
    _emit_depact(fb, b, cx, log_fid, 0, 2, 'step', 'art_rock')
    fb.op('JAlways', offset='end')

    fb.label('do_dep')
    fb.op('Mov', dst=ok, src=b.call('ent.Unit.tryDeploy', 2))
    fb.op('JFalse', cond=ok, offset='end')
    b.call('haxe.ds.ObjectMap.set', dpt, fb.dyn(2), fb.dyn(3))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'drt'), fb.dyn(2))
    _emit_depact(fb, b, cx, log_fid, 0, 2, 'deploy', 'art_dep')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=void)
    return _cache_fid(cx, '_aimod_du_art', fb.build(), new_ids)


def _get_repair_tick_fn(cx, helpers, new_ids):
    """Cached HL fn: `(fac: Faction, orders: ArrayObj, a: Army, now: f64, is_nuwa: bool) -> void`.
    Archetype B — Vernius Repair Stations (`V_Elite`, `V_Hero_1` Nuwa)."""
    fid = _get_cached_fid(cx, '_aimod_du_rep', new_ids)
    if fid is not None:
        return fid
    drone_need = _get_drone_need_fn(cx, new_ids)
    nhost = _get_nearest_hostile_fn(cx, new_ids)
    undep = _get_try_undeploy_fn(cx, new_ids)
    uab = _get_use_unit_ability_fn(cx, new_ids)
    rhome = _get_retreat_home_fn(cx, helpers, new_ids)
    log_fid = _get_log_depact_fn(cx, helpers, new_ids)
    own_fn, thr_fn = helpers.get('own'), helpers.get('threat')

    fb = FB(cx, [cx.t('ent.Faction'), cx.t('hl.types.ArrayObj'), cx.t('ent.Army'), cx.t('f64'), cx.t('bool')],
            cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    g = fb.try_()
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=2)
    rep_r, flee_hp, hp, q, q2 = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=rep_r, src=b.const('f64', 35))
    fb.op('Mov', dst=flee_hp, src=_ratio(fb, b, DEP_REP_FLEE_HP))
    fb.op('JFalse', cond=4, offset='r_ok')
    fb.op('Mov', dst=rep_r, src=b.const('f64', 50))
    fb.op('Mov', dst=flee_hp, src=_ratio(fb, b, DEP_NUWA_FLEE_HP))
    fb.label('r_ok')
    fb.op('Mov', dst=hp, src=b.call('ent.Entity.get_lifeRatio', ae))
    zi, nd = b.const('i32', 0), fb.reg(cx.t('i32'))
    ok, f_false, f_true = fb.reg(cx.t('bool')), fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=f_false, value=False)
    fb.op('Bool', dst=f_true, value=True)
    fb.op('JFalse', cond=b.call('ent.Unit.isDeployed', 2), offset='mobile')

    # --- Deployed Repair Station ---
    dep_age = _ensure_dpt_age(fb, b, cx, _global_map(fb, b, cx, 'dpt'), 2, 3)
    fb.op('JSGte', a=hp, b=flee_hp, offset='chk_idle')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='td_hp')
    en = fb.reg(cx.t('ent.Army'))
    fb.op('Call4', dst=en, fun=nhost, arg0=0, arg1=ae, arg2=b.const('f64', 45), arg3=f_false)
    fb.op('JNull', reg=en, offset='chk_idle')
    fb.label('td_hp')
    fb.op('Call3', dst=ok, fun=undep, arg0=1, arg1=2, arg2=3)
    fb.op('JFalse', cond=ok, offset='end')
    _emit_depact(fb, b, cx, log_fid, 0, 2, 'undeploy', 'rep_hp')
    fb.op('Call3', dst=ok, fun=rhome, arg0=0, arg1=2, arg2=3)
    fb.op('JAlways', offset='end')

    fb.label('chk_idle')
    fb.op('JSLt', a=dep_age, b=b.const('f64', _REP_COMMIT_T), offset='chk_march')
    fb.op('Add', dst=q, a=rep_r, b=b.const('f64', 12))
    fb.op('Call4', dst=nd, fun=drone_need, arg0=0, arg1=ae, arg2=q, arg3=_ratio(fb, b, 0.95))
    fb.op('JSGt', a=nd, b=zi, offset='chk_march')
    fb.op('Call3', dst=ok, fun=undep, arg0=1, arg1=2, arg2=3)
    fb.op('JFalse', cond=ok, offset='end')
    _emit_depact(fb, b, cx, log_fid, 0, 2, 'undeploy', 'rep_idle')
    fb.op('JAlways', offset='end')

    fb.label('chk_march')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='end')
    ord_r = fb.reg(cx.t('logic.ai.AIOrder'))
    _order_of(fb, b, cx, 0, 2, ord_r, 'chk_away')
    fb.op('JEq', a=b.field(ord_r, 'phase'), b=b.const('i32', REGROUP), offset='td_march')
    ot = b.field(ord_r, 'type')
    fb.op('JNull', reg=ot, offset='chk_away')
    oix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=oix, value=ot)
    fb.op('JEq', a=oix, b=b.const('i32', RESUPPLY), offset='td_march')
    fb.label('chk_away')
    fb.op('JSLt', a=dep_age, b=b.const('f64', 4), offset='end')
    fb.op('Add', dst=q, a=rep_r, b=b.const('f64', 18))
    fb.op('Call4', dst=nd, fun=drone_need, arg0=0, arg1=ae, arg2=q, arg3=b.const('f64', 2))
    fb.op('JSGt', a=nd, b=zi, offset='end')
    fb.label('td_march')
    fb.op('Call3', dst=ok, fun=undep, arg0=1, arg1=2, arg2=3)
    fb.op('JFalse', cond=ok, offset='end')
    _emit_depact(fb, b, cx, log_fid, 0, 2, 'undeploy', 'rep_march')
    fb.op('JAlways', offset='end')

    # --- Mobile Repair Station ---
    fb.label('mobile')
    fb.op('JSLt', a=hp, b=_ratio(fb, b, 0.50), offset='end')
    _dut_cooldown_jump(fb, b, cx, 2, 3, DEP_REDEP_CD, 'end')
    deploy_move_owned(fb, b, cx, 2, 3, 'end')
    fb.op('Sub', dst=q, a=rep_r, b=b.const('f64', 5))
    fb.op('Call4', dst=nd, fun=drone_need, arg0=0, arg1=ae, arg2=q, arg3=_ratio(fb, b, 0.90))
    fb.op('JSLte', a=nd, b=zi, offset='end')
    em = fb.reg(cx.t('ent.Army'))
    fb.op('Call4', dst=em, fun=nhost, arg0=0, arg1=ae, arg2=b.const('f64', 12), arg3=f_true)
    fb.op('JNull', reg=em, offset='do_dep')
    if own_fn is not None and thr_fn is not None:
        fb.op('Call4', dst=q, fun=own_fn, arg0=0, arg1=ae, arg2=b.const('f64', 35), arg3=2)
        fb.op('Call3', dst=q2, fun=thr_fn, arg0=0, arg1=ae, arg2=b.const('f64', 35))
        fb.op('JSLt', a=q, b=q2, offset='end')
    else:
        fb.op('JAlways', offset='end')
    fb.label('do_dep')
    ab_s = fb.reg(cx.t('String'))
    fb.op('Mov', dst=ab_s, src=fb.string('VEliteInstall'))
    fb.op('JFalse', cond=4, offset='call_ab')
    fb.op('Mov', dst=ab_s, src=fb.string('V_Hero_1_Skill'))
    fb.label('call_ab')
    fb.op('Call4', dst=ok, fun=uab, arg0=0, arg1=2, arg2=ab_s, arg3=3)
    fb.op('JFalse', cond=ok, offset='end')
    _emit_depact(fb, b, cx, log_fid, 0, 2, 'deploy', 'rep_dep')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=void)
    return _cache_fid(cx, '_aimod_du_rep', fb.build(), new_ids)


def _get_fremen_aa_tick_fn(cx, helpers, air_fid, new_ids):
    """Cached HL fn: `(fac: Faction, orders: ArrayObj, a: Army, now: f64, is_deployed: bool) -> void`.
    Archetype C — Fremen AA Mobile Turret (`F_Special` / `F_Special_2`)."""
    fid = _get_cached_fid(cx, '_aimod_du_faa', new_ids)
    if fid is not None:
        return fid
    nhost = _get_nearest_hostile_fn(cx, new_ids)
    undep = _get_try_undeploy_fn(cx, new_ids)
    uab = _get_use_unit_ability_fn(cx, new_ids)
    bstep = _get_backstep_fn(cx, new_ids)
    rhome = _get_retreat_home_fn(cx, helpers, new_ids)
    log_fid = _get_log_depact_fn(cx, helpers, new_ids)

    fb = FB(cx, [cx.t('ent.Faction'), cx.t('hl.types.ArrayObj'), cx.t('ent.Army'), cx.t('f64'), cx.t('bool')],
            cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    g = fb.try_()
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=2)
    hp = b.call('ent.Entity.get_lifeRatio', ae)
    zi, na = b.const('i32', 0), fb.reg(cx.t('i32'))
    ok, f_false, f_true = fb.reg(cx.t('bool')), fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=f_false, value=False)
    fb.op('Bool', dst=f_true, value=True)
    fb.op('JFalse', cond=4, offset='mobile')

    # --- Deployed F_Special_2 ---
    _ensure_dpt_age(fb, b, cx, _global_map(fb, b, cx, 'dpt'), 2, 3)
    en = fb.reg(cx.t('ent.Army'))
    fb.op('JSGte', a=hp, b=_ratio(fb, b, DEP_FREM_FLEE_HP), offset='chk_diver')
    fb.op('Call4', dst=en, fun=nhost, arg0=0, arg1=ae, arg2=b.const('f64', 45), arg3=f_false)
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='td_hp')
    fb.op('JNull', reg=en, offset='chk_diver')
    fb.label('td_hp')
    fb.op('Call3', dst=ok, fun=undep, arg0=1, arg1=2, arg2=3)
    fb.op('JFalse', cond=ok, offset='end')
    _emit_depact(fb, b, cx, log_fid, 0, 2, 'undeploy', 'aa_hp')
    fb.op('JNull', reg=en, offset='td_home')
    fb.op('CallN', dst=ok, fun=bstep, args=[0, 2, b.field(en, 'posx'), b.field(en, 'posy'), b.const('f64', 35), 3])
    fb.op('JAlways', offset='end')
    fb.label('td_home')
    fb.op('Call3', dst=ok, fun=rhome, arg0=0, arg1=2, arg2=3)
    fb.op('JAlways', offset='end')

    fb.label('chk_diver')
    eg = fb.reg(cx.t('ent.Army'))
    fb.op('Call4', dst=eg, fun=nhost, arg0=0, arg1=ae, arg2=b.const('f64', 24), arg3=f_true)
    fb.op('JNull', reg=eg, offset='end')
    fb.op('JNotEq', a=b.call('ent.Entity.getFightingTarget', eg), b=ae, offset='end')
    fb.op('JSLt', a=hp, b=_ratio(fb, b, 0.65), offset='td_div')
    fb.op('Call3', dst=na, fun=air_fid, arg0=0, arg1=ae, arg2=b.const('f64', 80))
    fb.op('JSGt', a=na, b=zi, offset='end')
    fb.label('td_div')
    fb.op('Call3', dst=ok, fun=undep, arg0=1, arg1=2, arg2=3)
    fb.op('JFalse', cond=ok, offset='end')
    _emit_depact(fb, b, cx, log_fid, 0, 2, 'undeploy', 'aa_diver')
    fb.op('CallN', dst=ok, fun=bstep, args=[0, 2, b.field(eg, 'posx'), b.field(eg, 'posy'), b.const('f64', 35), 3])
    fb.op('JAlways', offset='end')

    # --- Mobile F_Special ---
    fb.label('mobile')
    fb.op('JSLt', a=hp, b=_ratio(fb, b, DEP_FREM_FLEE_HP), offset='end')
    _dut_cooldown_jump(fb, b, cx, 2, 3, DEP_REDEP_CD, 'end')
    deploy_move_owned(fb, b, cx, 2, 3, 'end')
    eg2 = fb.reg(cx.t('ent.Army'))
    fb.op('Call4', dst=eg2, fun=nhost, arg0=0, arg1=ae, arg2=b.const('f64', 22), arg3=f_true)
    fb.op('JNotNull', reg=eg2, offset='end')
    fb.op('Call3', dst=na, fun=air_fid, arg0=0, arg1=ae, arg2=b.const('f64', AA_DEPLOY_R))
    fb.op('JSLte', a=na, b=zi, offset='end')
    fb.op('Call4', dst=ok, fun=uab, arg0=0, arg1=2, arg2=fb.string('FSpecialInstall'), arg3=3)
    fb.op('JFalse', cond=ok, offset='end')
    _emit_depact(fb, b, cx, log_fid, 0, 2, 'deploy', 'aa_dep')
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=void)
    return _cache_fid(cx, '_aimod_du_faa', fb.build(), new_ids)


def build_deployunits(cx, helpers, new_ids):
    """Build `aimod_deployunits(mil, dt)` for `AIMilitary.regularUpdate` chain (Wave 2 wiring).
    Throttled `DEP_TICK_T` (1.0 s) per faction; skips vanilla factions, flyers, harvesters, and worm-active armies."""
    air_fid = helpers.get('air') if helpers is not None else None
    if air_fid is None:
        air_fid = _get_cached_fid(cx, '_aimod_du_air', new_ids)
        if air_fid is None:
            air_fid = _cache_fid(cx, '_aimod_du_air', build_air(cx), new_ids)
    is_art = _get_is_artillery_fn(cx, new_ids)
    art_tick = _get_artillery_tick_fn(cx, helpers, new_ids)
    rep_tick = _get_repair_tick_fn(cx, helpers, new_ids)
    faa_tick = _get_fremen_aa_tick_fn(cx, helpers, air_fid, new_ids)
    new_ids.update(cx.__dict__.get('_aimod_du_fids', ()))

    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='end')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    vanilla_gate(fb, b, fac, 'end')
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    _tick(fb, b, cx, now, DEP_TICK_T, 'end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    my_armies, mlen = _my_armies(fb, b, fac, 'end')
    dpt = _global_map(fb, b, cx, 'dpt')
    i, zi, ae = fb.reg(cx.t('i32')), b.const('i32', 0), fb.reg(cx.t('ent.Entity'))
    f_false, f_true, is_a = fb.reg(cx.t('bool')), fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=f_false, value=False)
    fb.op('Bool', dst=f_true, value=True)
    s_vel, s_vh1 = fb.dyn(fb.string('V_Elite')), fb.dyn(fb.string('V_Hero_1'))
    s_fsp, s_fs2 = fb.dyn(fb.string('F_Special')), fb.dyn(fb.string('F_Special_2'))

    a = _army_loop(fb, b, my_armies, mlen, i, 'army', 'end')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset='army')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='army')
    fb.op('Mov', dst=ae, src=a)
    _is_worm_active(fb, b, cx, a, ae, now, 'army', helpers)
    fb.op('JFalse', cond=b.call('ent.Unit.isInDeployLock', a), offset='disp')
    fb.op('JFalse', cond=b.call('ent.Unit.isDeployed', a), offset='army')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', dpt, fb.dyn(a)), offset='army')
    b.call('haxe.ds.ObjectMap.set', dpt, fb.dyn(a), fb.dyn(now))
    fb.op('JAlways', offset='army')

    fb.label('disp')
    cmd_lease_held(fb, b, cx, a, LEASE_MISSION, 'army', new_ids)
    in_order_type(fb, b, cx, fac, a, RESUPPLY, 'army')
    fb.op('Call1', dst=is_a, fun=is_art, arg0=a)
    fb.op('JFalse', cond=is_a, offset='chk_kind')
    fb.op('Call4', dst=void, fun=art_tick, arg0=fac, arg1=orders, arg2=a, arg3=now)
    fb.op('JAlways', offset='army')

    fb.label('chk_kind')
    kd = b.field(a, 'kind')
    fb.op('JNull', reg=kd, offset='army')
    for lbl, nxt, s_k, fn_, flag_r in (
        ('k_vel', 'k_vh1', s_vel, rep_tick, f_false),
        ('k_vh1', 'k_fsp', s_vh1, rep_tick, f_true),
        ('k_fsp', 'k_fs2', s_fsp, faa_tick, f_false),
        ('k_fs2', 'army', s_fs2, faa_tick, f_true),
    ):
        fb.label(lbl)
        fb.op('JNotEq', a=b.call('String.__compare', kd, s_k), b=zi, offset=nxt)
        fb.op('CallN', dst=void, fun=fn_, args=[fac, orders, a, now, flag_r])
        fb.op('JAlways', offset='army')

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid
