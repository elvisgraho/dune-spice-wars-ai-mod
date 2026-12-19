"""Combat outcome observer (docs/COMBAT-FEEDBACK.md §3, docs/LOG-CONTRACT.md "Combat outcome observer rows"):
observation-only engine hooks with ZERO gameplay or decision changes.

Every wrapper snapshots facts in a try_() trap, calls the original engine method OUTSIDE every trap with its exact
arguments, returns its exact result, and logs/records in a second try_() trap. No rule reads any map or row written
here, and the observer never calls `_cap_rem`, forecasts, selectors or `doAction`.

Hooked engine methods (resolved by name and verified in both hlboot.dat and hlbootdx.dat):
- `ent.Structure.changeOwner` -> `sown` (per-caller `src` attribution: init / neutral / elim / peaceful / siege /
  ability / rpc / other; skips unchanged no-ops where prev owner == new owner).
- `ent.comp.SiegeComponent.occupationActionEffects` -> `sdone` (snapshots action, occupier and previous owner before
  effects run; emits after effects with both previous and new owner).
- `ent.Entity.onReceiveDamage` -> bounded aggregation into `cdmg` (filtered at source: skips zero life-delta hits;
  tracks life before/after, actual harm vs heal, hit count, first/last hit time); emits compact `edmg` rows on death
  or bounded periodic flush (`build_cobs_flush`).
- `ent.Entity.onDeath` -> flushes `cdmg[victim]` (`edmg` why `death`) and emits single terminal `edead` row with cause,
  killer and assist summary.
- `ent.BaseBuilding.die` / `ent.BaseBuilding.onDeath` -> snapshots parent structure ID, owner, upgrade ID and building
  kind into `bsnap` BEFORE `die` removes the upgrade; emits `bdead` (`act` `die` on `die`, `act` `destroy` merged with
  snapshot + `DeathReason` on `onDeath`).
- `ent.comp.SiegeComponent.updateOccupation` -> `occ` on occupation state transitions (`advancing`, `paused` contested
  or nofight, `decaying`, `empty`, `restarted`) plus a bounded heartbeat (`OCC_HB_T`), recording occupier/contender IDs,
  progress and actual `getOccupationActionTime` duration. Unoccupied untracked structures take a zero-allocation fast
  path.

Shared global ObjectMaps (all bounded / auto-swept by `rules/sweep.py` and `build_cobs_flush`):
- `cdmg`:  owner=combatobs; key=victim `ent.Entity` -> `hl.types.ArrayObj` of per-instigator `dynobj` records
           (capped at `DMG_MAX_SRC` sources per victim); validity=active damage window; released on `Entity.onDeath`,
           on flush in `build_cobs_flush`, and by `sweep.py` for dead entities.
- `cdmgq`: owner=combatobs; key=`State` -> `hl.types.ArrayObj` of tracked victims (capped at `DMG_MAX_VICTIMS`);
           compacted every `DMG_FLUSH_T` s in `build_cobs_flush`.
- `bsnap`: owner=combatobs; key=`ent.BaseBuilding` -> `dynobj` pre-removal snapshot `{bk, uid, psid, pk, pp, o}`;
           written in `BaseBuilding.die`, consumed & removed in `BaseBuilding.onDeath`, swept by `sweep.py` for
           non-combat removals (demolition / deficit).
- `cocc`:  owner=combatobs; key=`ent.comp.SiegeComponent` -> `dynobj` last occupation state; written in
           `updateOccupation`, removed immediately when `occupier` becomes null, pruned in `build_cobs_flush`.
- `coccq`: owner=combatobs; key=`State` -> `hl.types.ArrayObj` of tracked `SiegeComponent`s; compacted in
           `build_cobs_flush`.
- `cobft`: owner=combatobs; key=`State` -> `f64` last flush time (1 entry; global throttle for `build_cobs_flush`)."""
from aware import B
from inject import FB, _sites
from rules import cost
from rules.build import redirect_all
from rules.common import _global_map, _log_ev, _new_array, _state, _throttle, _tick, _uid

# Engine method targets (resolved by name in both boots)
FN_CHANGE_OWNER = 'ent.Structure.changeOwner'
FN_OCC_EFFECTS = 'ent.comp.SiegeComponent.occupationActionEffects'
FN_OCC_UPDATE = 'ent.comp.SiegeComponent.updateOccupation'
FN_RECV_DMG = 'ent.Entity.onReceiveDamage'
FN_ENTITY_DEATH = 'ent.Entity.onDeath'
FN_BLDG_DIE = 'ent.BaseBuilding.die'
FN_BLDG_DEATH = 'ent.BaseBuilding.onDeath'

# Shared global ObjectMap names (see module docstring for owner / key / validity / release)
MAP_DMG = 'cdmg'
MAP_DMG_Q = 'cdmgq'
MAP_BSNAP = 'bsnap'
MAP_OCC = 'cocc'
MAP_OCC_Q = 'coccq'
MAP_FLUSH_T = 'cobft'

# Bounds and cadences (game seconds / entry caps)
DMG_MAX_SRC = 16       # max distinct instigators tracked per live victim
DMG_MAX_VICTIMS = 256  # max concurrent victims tracked in cdmgq
DMG_FLUSH_T = 10       # s between periodic damage flush / occ prune passes
DMG_IDLE_T = 5         # s since last hit before an idle damage record flushes
DMG_MAX_T = 15         # s max aggregation window before flushing an active damage record
DMG_FLUSH_CAP = 64     # max edmg rows emitted per periodic flush pass
OCC_HB_T = 10          # s bounded heartbeat while an occupation holds steady state
OCC_MAX_IDS = 16       # max occupier / contender army IDs listed per occ row

# Occupation state codes stored in cocc[sc].st
OCC_NONE = 0
OCC_EMPTY = 1
OCC_DECAY = 2
OCC_PAUSED_C = 3
OCC_PAUSED_NF = 4
OCC_ADVANCING = 5

# Attribute id for NoFight / Cease Fire (verified in SiegeComponent.updateOccupation)
ATB_NO_FIGHT = 626

# Caller -> compact source tag for Structure.changeOwner (`sown`)
SOWN_SRC = {
    'ent.$Structure.__constructor__': 'init',
    'logic.state.State.initBattleStart': 'init',
    'ent.Structure.changeToNeutral': 'neutral',
    'ent.Player.loseGame': 'elim',
    'ent.comp.CaptureComponent.resolve': 'peaceful',
    'ent.comp.SiegeComponent.occupationActionEffects': 'siege',
    'logic.faction.AbilityManager.doUseAbility': 'ability',
    'ent.Structure.rpcChangeOwner__impl': 'rpc',
}


def _shell(cx, name):
    """(orig_id, arg_types, ret_type, fb, b) for a wrapper matching `name`'s exact signature."""
    orig = cx.fn(name)
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    return orig.findex.value, args, ft.ret.value, fb, B(fb)


def _call_orig(fb, res, tid, n):
    """Call original `tid` with registers 0..n-1 outside any trap."""
    if n <= 4:
        fb.op(f'Call{n}', dst=res, fun=tid, **{f'arg{i}': i for i in range(n)})
    else:
        fb.op('CallN', dst=res, fun=tid, args=list(range(n)))


def _nul(fb, t):
    r = fb.reg(t)
    fb.op('Null', dst=r)
    return r


def _false(fb, cx):
    r = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=r, value=False)
    return r


def _zero(fb, b, cx, t='f64'):
    r = fb.reg(cx.t(t))
    fb.op('Mov', dst=r, src=b.const(t, 0))
    return r


def _init_i32(fb, b, cx, val):
    r = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=r, src=b.const('i32', val))
    return r


def _init_f64(fb, b, cx, val):
    r = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=r, src=b.const('f64', val))
    return r


def _fac_kind(fb, b, dst, fac):
    """If `fac` (ent.Faction) is non-null, store `fac.kind` (String) into `dst`."""
    sk = _uid('cfk')
    fb.op('JNull', reg=fac, offset=sk)
    fb.op('Mov', dst=dst, src=b.field(fac, 'kind'))
    fb.label(sk)


def _occupier_info(fb, b, cx, occ_reg, f_dst, rk_dst):
    """Decode `ent.comp.OccupierKind` into faction kind `f_dst` (String) and raid kind `rk_dst` (String)."""
    done = _uid('ocid')
    fb.op('JNull', reg=occ_reg, offset=done)
    ot = cx.code.types[cx.t('ent.comp.OccupierKind')].definition
    names = [c.name.resolve(cx.code) for c in ot.constructs]
    ci_f, ci_r = names.index('EFaction'), names.index('ERaid')
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=occ_reg)
    l_r = _uid('ocir')
    fb.op('JNotEq', a=ix, b=b.const('i32', ci_f), offset=l_r)
    fac = fb.reg(ot.constructs[ci_f].params[0].value)
    fb.op('EnumField', dst=fac, value=occ_reg, construct=ci_f, field=0)
    _fac_kind(fb, b, f_dst, fac)
    fb.op('JAlways', offset=done)
    fb.label(l_r)
    fb.op('JNotEq', a=ix, b=b.const('i32', ci_r), offset=done)
    raid = fb.reg(ot.constructs[ci_r].params[0].value)
    fb.op('EnumField', dst=raid, value=occ_reg, construct=ci_r, field=0)
    fb.op('JNull', reg=raid, offset=done)
    fb.op('Mov', dst=rk_dst, src=b.field(raid, 'kind'))
    _fac_kind(fb, b, f_dst, b.field(raid, 'owner'))
    fb.label(done)


def _death_info(fb, b, cx, reason_reg, cause_dst, kl_dst):
    """Decode `ent.DeathReason` into `cause_dst` (String) and `kl_dst` (ent.Entity, null unless KilledBy)."""
    done = _uid('cdid')
    fb.op('Mov', dst=cause_dst, src=fb.string('Unknown'))
    fb.op('JNull', reg=reason_reg, offset=done)
    dt = cx.code.types[cx.t('ent.DeathReason')].definition
    names = [c.name.resolve(cx.code) for c in dt.constructs]
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=reason_reg)
    for cname in ('KilledBy', 'Decay', 'Supply', 'None'):
        if cname not in names:
            continue
        ci = names.index(cname)
        nxt = _uid('cdin')
        fb.op('JNotEq', a=ix, b=b.const('i32', ci), offset=nxt)
        fb.op('Mov', dst=cause_dst, src=fb.string(cname))
        if cname == 'KilledBy':
            killer = fb.reg(dt.constructs[ci].params[0].value)
            fb.op('EnumField', dst=killer, value=reason_reg, construct=ci, field=0)
            fb.op('Mov', dst=kl_dst, src=killer)
        fb.op('JAlways', offset=done)
        fb.label(nxt)
    fb.label(done)


def _str_ne(fb, b, cx, s1, s2, diff_lbl):
    """Jump to `diff_lbl` when two nullable String registers differ (null == null is equal)."""
    same, chk = _uid('sneq'), _uid('snck')
    fb.op('JNotNull', reg=s1, offset=chk)
    fb.op('JNull', reg=s2, offset=same)
    fb.op('JAlways', offset=diff_lbl)
    fb.label(chk)
    fb.op('JNull', reg=s2, offset=diff_lbl)
    fb.op('JNotEq', a=b.call('String.__compare', s1, fb.dyn(s2)), b=b.const('i32', 0), offset=diff_lbl)
    fb.label(same)


def _acc_two(fb, b, cx, slot_name, ta, tb, tc, td):
    """Accumulate (tb - ta) + (td - tc) into cost slot `slot_name` (observer overhead excluding original call)."""
    pre, post = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=pre, a=tb, b=ta)
    fb.op('Sub', dst=post, a=td, b=tc)
    fb.op('Add', dst=pre, a=pre, b=post)
    cost.acc(fb, b, cx, cost.unique(cx, slot_name), pre)


def _get_or_init_queue(fb, b, cx, map_name, state):
    """Return `hl.types.ArrayObj` stored at `map_name[state]`, allocating it on first use."""
    qmap = _global_map(fb, b, cx, map_name)
    qv = b.call('haxe.ds.ObjectMap.get', qmap, fb.dyn(state))
    qarr = fb.reg(cx.t('hl.types.ArrayObj'))
    have, mk = _uid('qhv'), _uid('qmk')
    fb.op('JNull', reg=qv, offset=mk)
    fb.op('Mov', dst=qarr, src=b.cast(qv, 'hl.types.ArrayObj'))
    fb.op('JAlways', offset=have)
    fb.label(mk)
    fb.op('Mov', dst=qarr, src=_new_array(fb, b, cx))
    b.call('haxe.ds.ObjectMap.set', qmap, fb.dyn(state), fb.dyn(qarr))
    fb.label(have)
    return qarr


# ------------------------------------------------------------------ shared helpers

def build_id_list(cx, new_ids):
    """aimod_cobs_ids(arr: hl.types.ArrayObj) -> String: compact '[id1,id2,...]' of up to OCC_MAX_IDS entity __uids."""
    fb = FB(cx, [cx.t('hl.types.ArrayObj')], cx.t('String'))
    b = B(fb)
    out = fb.reg(cx.t('String'))
    fb.op('Mov', dst=out, src=fb.string('[]'))
    g = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    n = b.field(0, 'length')
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset='done')
    add = '$String.__add__'
    txt = fb.reg(cx.t('String'))
    fb.op('Mov', dst=txt, src=fb.string('['))
    comma = fb.string(',')
    i = _zero(fb, b, cx, 'i32')
    cnt = _zero(fb, b, cx, 'i32')
    cap = b.const('i32', OCC_MAX_IDS)
    z = b.const('i32', 0)
    b.loop_head('il')
    fb.op('JSGte', a=i, b=n, offset='ie')
    fb.op('JSGte', a=cnt, b=cap, offset='ie')
    el = b.call('hl.types.ArrayObj.getDyn', 0, i)
    fb.op('Incr', dst=i)
    ent = b.as_a(el, 'ent.Entity', 'il')
    uid = b.field(ent, '__uid')
    fb.op('JEq', a=cnt, b=z, offset='ifirst')
    fb.op('Mov', dst=txt, src=b.call(add, txt, comma))
    fb.label('ifirst')
    fb.op('Mov', dst=txt, src=b.call(add, txt, b.call('$Std.string', fb.dyn(uid))))
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset='il')
    fb.label('ie')
    fb.op('Mov', dst=out, src=b.call(add, txt, fb.string(']')))
    fb.label('done')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def build_edmg_emit(cx, helpers, new_ids):
    """aimod_cobs_edmg(victim: ent.Entity, rec: dynobj, why: String) -> void: emit one aggregated `edmg` row."""
    fb = FB(cx, [cx.t('ent.Entity'), cx.t('dynobj'), cx.t('String')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    src_e = _nul(fb, cx.t('ent.Entity'))
    ak = _nul(fb, cx.t('String'))
    n = _zero(fb, b, cx, 'i32')
    d = _zero(fb, b, cx, 'f64')
    hl = _zero(fb, b, cx, 'f64')
    l0 = _zero(fb, b, cx, 'f64')
    l1 = _zero(fb, b, cx, 'f64')
    t0 = _zero(fb, b, cx, 'f64')
    t1 = _zero(fb, b, cx, 'f64')
    fb.op('DynGet', dst=src_e, obj=1, field=cx.s('s'))
    fb.op('DynGet', dst=ak, obj=1, field=cx.s('ak'))
    fb.op('DynGet', dst=n, obj=1, field=cx.s('n'))
    fb.op('DynGet', dst=d, obj=1, field=cx.s('d'))
    fb.op('DynGet', dst=hl, obj=1, field=cx.s('hl'))
    fb.op('DynGet', dst=l0, obj=1, field=cx.s('l0'))
    fb.op('DynGet', dst=l1, obj=1, field=cx.s('l1'))
    fb.op('DynGet', dst=t0, obj=1, field=cx.s('t0'))
    fb.op('DynGet', dst=t1, obj=1, field=cx.s('t1'))
    _log_ev(fb, b, cx, helpers, 'edmg', [
        ('v', 0), ('src', src_e), ('ak', ak), ('n', n),
        ('d', d), ('hl', hl), ('l0', l0), ('l1', l1), ('t0', t0), ('t1', t1), ('why', 2),
    ])
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid


# ------------------------------------------------------------------ 1. Transfer & completion

def build_sown(cx, helpers, new_ids):
    """Hook `ent.Structure.changeOwner` across all direct call sites with per-caller `src` trampolines -> `sown`."""
    orig = cx.fn(FN_CHANGE_OWNER)
    tid = orig.findex.value
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]  # (ent.Structure, ent.Faction, Ref<Bool>, Ref<Bool>)
    ret_t = ft.ret.value
    timed = cost.enabled()

    # Shared body: aimod_sown(s, f, isInit, isAbandon, src: String) -> void
    fb = FB(cx, args + [cx.t('String')], ret_t)
    b = B(fb)
    res = fb.reg(ret_t)
    ta = cost.now(fb, cx) if timed else None
    prev_own = _nul(fb, cx.t('ent.Faction'))
    o0 = _nul(fb, cx.t('String'))
    o1 = _nul(fb, cx.t('String'))
    is_init = _false(fb, cx)
    is_ab = _false(fb, cx)

    g1 = fb.try_()
    fb.op('JNull', reg=0, offset='s1_end')
    fb.op('Mov', dst=prev_own, src=b.call('ent.Entity.get_owner', 0))
    _fac_kind(fb, b, o0, prev_own)
    fb.op('JNull', reg=2, offset='s1_ab')
    fb.op('Unref', dst=is_init, src=2)
    fb.label('s1_ab')
    fb.op('JNull', reg=3, offset='s1_end')
    fb.op('Unref', dst=is_ab, src=3)
    fb.label('s1_end')
    fb.end_try(g1)

    tb = cost.now(fb, cx) if timed else None
    _call_orig(fb, res, tid, len(args))
    tc = cost.now(fb, cx) if timed else None

    g2 = fb.try_()
    fb.op('JNull', reg=0, offset='s2_end')
    cur_own = b.call('ent.Entity.get_owner', 0)
    fb.op('JEq', a=prev_own, b=cur_own, offset='s2_end')  # no-op transfer (e.g. neutral -> neutral init)
    _fac_kind(fb, b, o1, cur_own)
    _log_ev(fb, b, cx, helpers, 'sown', [
        ('s', 0), ('o0', o0), ('o1', o1), ('src', 4), ('init', is_init), ('ab', is_ab),
    ])
    fb.label('s2_end')
    fb.end_try(g2)

    if timed:
        _acc_two(fb, b, cx, 'obs.sown', ta, tb, tc, cost.now(fb, cx))
    fb.label('ret')
    fb.op('Ret', ret=res)
    body = fb.build()
    new_ids.add(body)

    # One tiny trampoline per distinct caller source tag
    groups = _sites(cx.code, tid, new_ids)
    if not groups:
        raise ValueError(f'combatobs: no direct call sites for {FN_CHANGE_OWNER}')
    trampolines = {}
    n = 0
    for caller_name, refs in groups.items():
        tag = SOWN_SRC.get(caller_name, 'other')
        if tag not in trampolines:
            tfb = FB(cx, args, ret_t, fun_type=orig.type.value)
            tres = tfb.reg(ret_t)
            tfb.op('CallN', dst=tres, fun=body, args=list(range(len(args))) + [tfb.string(tag)])
            tfb.op('Ret', ret=tres)
            tw = tfb.build()
            new_ids.add(tw)
            trampolines[tag] = tw
        w = trampolines[tag]
        for ref in refs:
            ref.value = w
            n += 1
    return {'cobs:sown': n}


def build_sdone(cx, helpers, new_ids):
    """Hook `ent.comp.SiegeComponent.occupationActionEffects`: snapshot action/actor/owner before effects -> `sdone`."""
    tid, args, ret_t, fb, b = _shell(cx, FN_OCC_EFFECTS)
    timed = cost.enabled()
    res = fb.reg(ret_t)
    ta = cost.now(fb, cx) if timed else None
    st_ent = _nul(fb, cx.t('ent.Entity'))
    sa = _nul(fb, cx.t('String'))
    occ_f = _nul(fb, cx.t('String'))
    occ_rk = _nul(fb, cx.t('String'))
    o0 = _nul(fb, cx.t('String'))
    o1 = _nul(fb, cx.t('String'))

    g1 = fb.try_()
    fb.op('JNull', reg=0, offset='sd1_end')
    fb.op('Mov', dst=sa, src=b.call('ent.comp.SiegeComponent.getOccupationActionKind', 0))
    fb.op('JNull', reg=sa, offset='sd1_end')
    fb.op('Mov', dst=st_ent, src=b.field(0, 'entity'))
    _occupier_info(fb, b, cx, b.field(0, 'occupier'), occ_f, occ_rk)
    fb.op('JNull', reg=st_ent, offset='sd1_end')
    _fac_kind(fb, b, o0, b.call('ent.Entity.get_owner', st_ent))
    fb.label('sd1_end')
    fb.end_try(g1)

    tb = cost.now(fb, cx) if timed else None
    _call_orig(fb, res, tid, len(args))
    tc = cost.now(fb, cx) if timed else None

    g2 = fb.try_()
    fb.op('JNull', reg=sa, offset='sd2_end')
    fb.op('JNull', reg=st_ent, offset='sd2_log')
    _fac_kind(fb, b, o1, b.call('ent.Entity.get_owner', st_ent))
    fb.label('sd2_log')
    _log_ev(fb, b, cx, helpers, 'sdone', [
        ('s', st_ent), ('f', occ_f), ('rk', occ_rk), ('sa', sa), ('o0', o0), ('o1', o1),
    ])
    fb.label('sd2_end')
    fb.end_try(g2)

    if timed:
        _acc_two(fb, b, cx, 'obs.sdone', ta, tb, tc, cost.now(fb, cx))
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    n = redirect_all(cx, tid, w, new_ids, 'cobs:sdone')
    return {'cobs:sdone': n}


# ------------------------------------------------------------------ 2. Damage, death, buildings

def build_edmg(cx, new_ids):
    """Hook `ent.Entity.onReceiveDamage` via `redirect_all`: filter 0-delta hits and aggregate per (victim, source)."""
    tid, args, ret_t, fb, b = _shell(cx, FN_RECV_DMG)
    # args: 0=this(Entity), 1=instigator(Entity), 2=prevLife(f64), 3=atkKind(AttackKind), 4=atkType(AttackType)
    timed = cost.enabled()
    res = fb.reg(ret_t)
    ta = cost.now(fb, cx) if timed else None

    g1 = fb.try_()
    fb.op('JNull', reg=0, offset='dm_end')
    cur_l = b.field(0, 'life')
    fb.op('JNotEq', a=cur_l, b=2, offset='dm_chg')
    cost.count(fb, b, cx, 'obs.edmg.zero')
    fb.op('JAlways', offset='dm_end')

    fb.label('dm_chg')
    zero = b.const('f64', 0)
    dmg_add = _zero(fb, b, cx, 'f64')
    hl_add = _zero(fb, b, cx, 'f64')
    delta = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=delta, a=2, b=cur_l)
    fb.op('JSLt', a=delta, b=zero, offset='dm_hl')
    fb.op('Mov', dst=dmg_add, src=delta)
    fb.op('JAlways', offset='dm_dir')
    fb.label('dm_hl')
    fb.op('Sub', dst=hl_add, a=cur_l, b=2)
    fb.label('dm_dir')

    ak_s = _nul(fb, cx.t('String'))
    fb.op('JNull', reg=3, offset='dm_ak')
    fb.op('Mov', dst=ak_s, src=b.call('$Std.string', fb.dyn(3)))
    fb.label('dm_ak')

    state = _state(fb, b, cx)
    now = b.field(state, 'time')
    cdmg = _global_map(fb, b, cx, MAP_DMG)
    av = b.call('haxe.ds.ObjectMap.get', cdmg, fb.dyn(0))
    arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('JNull', reg=av, offset='dm_newv')
    fb.op('Mov', dst=arr, src=b.cast(av, 'hl.types.ArrayObj'))
    fb.op('JAlways', offset='dm_scan')

    fb.label('dm_newv')
    qarr = _get_or_init_queue(fb, b, cx, MAP_DMG_Q, state)
    fb.op('JSLt', a=b.field(qarr, 'length'), b=b.const('i32', DMG_MAX_VICTIMS), offset='dm_addv')
    cost.count(fb, b, cx, 'obs.edmg.drop')
    fb.op('JAlways', offset='dm_end')
    fb.label('dm_addv')
    fb.op('Mov', dst=arr, src=_new_array(fb, b, cx))
    b.call('haxe.ds.ObjectMap.set', cdmg, fb.dyn(0), fb.dyn(arr))
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', qarr, fb.dyn(0)), offset='dm_scan')
    b.call('hl.types.ArrayObj.push', qarr, fb.dyn(0))

    fb.label('dm_scan')
    alen = b.field(arr, 'length')
    i = _zero(fb, b, cx, 'i32')
    rs = _nul(fb, cx.t('ent.Entity'))
    b.loop_head('dm_l')
    fb.op('JSGte', a=i, b=alen, offset='dm_miss')
    el = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=el, offset='dm_l')
    rec = b.cast(el, 'dynobj')
    fb.op('DynGet', dst=rs, obj=rec, field=cx.s('s'))
    fb.op('JNotEq', a=rs, b=1, offset='dm_l')
    # Update existing (victim, instigator) record
    rn = fb.reg(cx.t('i32'))
    rd = fb.reg(cx.t('f64'))
    rh = fb.reg(cx.t('f64'))
    fb.op('DynGet', dst=rn, obj=rec, field=cx.s('n'))
    fb.op('Incr', dst=rn)
    b.put(rec, 'n', rn)
    fb.op('DynGet', dst=rd, obj=rec, field=cx.s('d'))
    fb.op('Add', dst=rd, a=rd, b=dmg_add)
    b.put(rec, 'd', rd)
    fb.op('DynGet', dst=rh, obj=rec, field=cx.s('hl'))
    fb.op('Add', dst=rh, a=rh, b=hl_add)
    b.put(rec, 'hl', rh)
    b.put(rec, 'l1', cur_l)
    b.put(rec, 't1', now)
    fb.op('JNull', reg=ak_s, offset='dm_end')
    b.put(rec, 'ak', ak_s)
    fb.op('JAlways', offset='dm_end')

    fb.label('dm_miss')
    fb.op('JSLt', a=alen, b=b.const('i32', DMG_MAX_SRC), offset='dm_add')
    cost.count(fb, b, cx, 'obs.edmg.drop')
    fb.op('JAlways', offset='dm_end')
    fb.label('dm_add')
    nrec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=nrec)
    b.put(nrec, 's', 1)
    b.put(nrec, 'ak', ak_s)
    b.put(nrec, 'n', b.const('i32', 1))
    b.put(nrec, 'd', dmg_add)
    b.put(nrec, 'hl', hl_add)
    b.put(nrec, 'l0', 2)
    b.put(nrec, 'l1', cur_l)
    b.put(nrec, 't0', now)
    b.put(nrec, 't1', now)
    b.call('hl.types.ArrayObj.push', arr, fb.dyn(nrec))
    fb.label('dm_end')
    fb.end_try(g1)

    if timed:
        tb = cost.now(fb, cx)
        d_t = fb.reg(cx.t('f64'))
        fb.op('Sub', dst=d_t, a=tb, b=ta)
        cost.acc(fb, b, cx, cost.unique(cx, 'obs.edmg'), d_t)
    _call_orig(fb, res, tid, len(args))
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    n = redirect_all(cx, tid, w, new_ids, 'cobs:edmg')
    return {'cobs:edmg': n}


def build_edead(cx, helpers, new_ids, emit_edmg):
    """Hook `ent.Entity.onDeath` via `redirect_all`: flush `cdmg[victim]` (`edmg`) and emit terminal `edead` row."""
    tid, args, ret_t, fb, b = _shell(cx, FN_ENTITY_DEATH)
    # args: 0=this(Entity), 1=reason(DeathReason)
    timed = cost.enabled()
    res = fb.reg(ret_t)
    ta = cost.now(fb, cx) if timed else None
    cause = _nul(fb, cx.t('String'))
    kl = _nul(fb, cx.t('ent.Entity'))

    g1 = fb.try_()
    _death_info(fb, b, cx, 1, cause, kl)
    fb.end_try(g1)

    tb = cost.now(fb, cx) if timed else None
    _call_orig(fb, res, tid, len(args))
    tc = cost.now(fb, cx) if timed else None

    g2 = fb.try_()
    fb.op('JNull', reg=0, offset='ed_end')
    asst = _zero(fb, b, cx, 'i32')
    tdmg = _zero(fb, b, cx, 'f64')
    best_t1 = _init_f64(fb, b, cx, -1)
    lasts = _nul(fb, cx.t('ent.Entity'))
    cdmg = _global_map(fb, b, cx, MAP_DMG)
    av = b.call('haxe.ds.ObjectMap.get', cdmg, fb.dyn(0))
    fb.op('JNull', reg=av, offset='ed_log')
    b.call('haxe.ds.ObjectMap.remove', cdmg, fb.dyn(0))
    arr = b.cast(av, 'hl.types.ArrayObj')
    alen = b.field(arr, 'length')
    i = _zero(fb, b, cx, 'i32')
    why_d = fb.string('death')
    void = fb.reg(cx.t('void'))
    rd, rt1 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    rs = _nul(fb, cx.t('ent.Entity'))
    b.loop_head('ed_l')
    fb.op('JSGte', a=i, b=alen, offset='ed_log')
    el = b.call('hl.types.ArrayObj.getDyn', arr, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=el, offset='ed_l')
    rec = b.cast(el, 'dynobj')
    fb.op('Call3', dst=void, fun=emit_edmg, arg0=0, arg1=rec, arg2=why_d)
    fb.op('Incr', dst=asst)
    fb.op('DynGet', dst=rd, obj=rec, field=cx.s('d'))
    fb.op('Add', dst=tdmg, a=tdmg, b=rd)
    fb.op('DynGet', dst=rt1, obj=rec, field=cx.s('t1'))
    fb.op('JSLt', a=rt1, b=best_t1, offset='ed_l')
    fb.op('Mov', dst=best_t1, src=rt1)
    fb.op('DynGet', dst=rs, obj=rec, field=cx.s('s'))
    fb.op('Mov', dst=lasts, src=rs)
    fb.op('JAlways', offset='ed_l')

    fb.label('ed_log')
    _log_ev(fb, b, cx, helpers, 'edead', [
        ('v', 0), ('cause', cause), ('kl', kl), ('asst', asst), ('tdmg', tdmg), ('lasts', lasts),
    ])
    fb.label('ed_end')
    fb.end_try(g2)

    if timed:
        _acc_two(fb, b, cx, 'obs.edead', ta, tb, tc, cost.now(fb, cx))
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    n = redirect_all(cx, tid, w, new_ids, 'cobs:edead')
    return {'cobs:edead': n}


def _snapshot_building(fb, b, cx, bldg, be, bk, uid, psid, pk, pp, ow_k):
    """Read building metadata (parent structure ID/kind/place, owner, upgradeID, kind) into pre-initialized regs."""
    sk = _uid('bsk')
    fb.op('JNull', reg=bldg, offset=sk)
    fb.op('Mov', dst=bk, src=b.field(bldg, 'kind'))
    fb.op('Mov', dst=uid, src=b.field(bldg, 'upgradeID'))
    st = b.field(bldg, 'structure')
    ow = b.call('ent.Entity.get_owner', be)
    fb.op('JNull', reg=st, offset=sk + 'o')
    fb.op('Mov', dst=psid, src=b.field(st, '__uid'))
    fb.op('Mov', dst=pk, src=b.field(st, 'kind'))
    fb.op('Mov', dst=pp, src=b.field(st, 'placeName'))
    fb.op('JNotNull', reg=ow, offset=sk + 'o')
    fb.op('Mov', dst=ow, src=b.call('ent.Entity.get_owner', st))
    fb.label(sk + 'o')
    _fac_kind(fb, b, ow_k, ow)
    fb.label(sk)


def build_bdead(cx, helpers, new_ids):
    """Hook `ent.BaseBuilding.die` (pre-upgrade-removal snapshot + `bdead` act `die`) and `ent.BaseBuilding.onDeath`
    (merges snapshot + `DeathReason` -> `bdead` act `destroy`)."""
    timed = cost.enabled()

    # 1) BaseBuilding.die(this, immediate) -> void
    tid1, args1, ret_t1, fb1, b1 = _shell(cx, FN_BLDG_DIE)
    res1 = fb1.reg(ret_t1)
    ta1 = cost.now(fb1, cx) if timed else None
    be1 = fb1.reg(cx.t('ent.Entity'))
    fb1.op('Mov', dst=be1, src=0)
    bk1 = _nul(fb1, cx.t('String'))
    uid1 = _init_i32(fb1, b1, cx, -1)
    psid1 = _init_i32(fb1, b1, cx, -1)
    pk1 = _nul(fb1, cx.t('String'))
    pp1 = _nul(fb1, cx.t('String'))
    o1 = _nul(fb1, cx.t('String'))
    nc1 = _nul(fb1, cx.t('String'))
    nk1 = _nul(fb1, cx.t('ent.Entity'))

    g1 = fb1.try_()
    fb1.op('JNull', reg=0, offset='bd1_end')
    _snapshot_building(fb1, b1, cx, 0, be1, bk1, uid1, psid1, pk1, pp1, o1)
    snap = fb1.reg(cx.t('dynobj'))
    fb1.op('New', dst=snap)
    b1.put(snap, 'bk', bk1)
    b1.put(snap, 'uid', uid1)
    b1.put(snap, 'psid', psid1)
    b1.put(snap, 'pk', pk1)
    b1.put(snap, 'pp', pp1)
    b1.put(snap, 'o', o1)
    b1.call('haxe.ds.ObjectMap.set', _global_map(fb1, b1, cx, MAP_BSNAP), fb1.dyn(0), fb1.dyn(snap))
    fb1.label('bd1_end')
    fb1.end_try(g1)

    tb1 = cost.now(fb1, cx) if timed else None
    _call_orig(fb1, res1, tid1, len(args1))
    tc1 = cost.now(fb1, cx) if timed else None

    g1b = fb1.try_()
    fb1.op('JNull', reg=0, offset='bd1b_end')
    _log_ev(fb1, b1, cx, helpers, 'bdead', [
        ('act', 'die'), ('b', be1), ('bk', bk1), ('uid', uid1),
        ('psid', psid1), ('pk', pk1), ('pp', pp1), ('o', o1), ('cause', nc1), ('kl', nk1),
    ])
    fb1.label('bd1b_end')
    fb1.end_try(g1b)

    if timed:
        _acc_two(fb1, b1, cx, 'obs.bdie', ta1, tb1, tc1, cost.now(fb1, cx))
    fb1.label('ret')
    fb1.op('Ret', ret=res1)
    w1 = fb1.build()
    new_ids.add(w1)
    n1 = redirect_all(cx, tid1, w1, new_ids, 'cobs:bdie')

    # 2) BaseBuilding.onDeath(this, reason) -> void
    tid2, args2, ret_t2, fb2, b2 = _shell(cx, FN_BLDG_DEATH)
    res2 = fb2.reg(ret_t2)
    ta2 = cost.now(fb2, cx) if timed else None
    be2 = fb2.reg(cx.t('ent.Entity'))
    fb2.op('Mov', dst=be2, src=0)
    bk2 = _nul(fb2, cx.t('String'))
    uid2 = _init_i32(fb2, b2, cx, -1)
    psid2 = _init_i32(fb2, b2, cx, -1)
    pk2 = _nul(fb2, cx.t('String'))
    pp2 = _nul(fb2, cx.t('String'))
    o2 = _nul(fb2, cx.t('String'))
    cause2 = _nul(fb2, cx.t('String'))
    kl2 = _nul(fb2, cx.t('ent.Entity'))

    g2 = fb2.try_()
    fb2.op('JNull', reg=0, offset='bd2_end')
    _death_info(fb2, b2, cx, 1, cause2, kl2)
    smap = _global_map(fb2, b2, cx, MAP_BSNAP)
    sv = b2.call('haxe.ds.ObjectMap.get', smap, fb2.dyn(0))
    fb2.op('JNull', reg=sv, offset='bd2_live')
    b2.call('haxe.ds.ObjectMap.remove', smap, fb2.dyn(0))
    srec = b2.cast(sv, 'dynobj')
    fb2.op('DynGet', dst=bk2, obj=srec, field=cx.s('bk'))
    fb2.op('DynGet', dst=uid2, obj=srec, field=cx.s('uid'))
    fb2.op('DynGet', dst=psid2, obj=srec, field=cx.s('psid'))
    fb2.op('DynGet', dst=pk2, obj=srec, field=cx.s('pk'))
    fb2.op('DynGet', dst=pp2, obj=srec, field=cx.s('pp'))
    fb2.op('DynGet', dst=o2, obj=srec, field=cx.s('o'))
    fb2.op('JAlways', offset='bd2_end')
    fb2.label('bd2_live')
    _snapshot_building(fb2, b2, cx, 0, be2, bk2, uid2, psid2, pk2, pp2, o2)
    fb2.label('bd2_end')
    fb2.end_try(g2)

    tb2 = cost.now(fb2, cx) if timed else None
    _call_orig(fb2, res2, tid2, len(args2))
    tc2 = cost.now(fb2, cx) if timed else None

    g2b = fb2.try_()
    fb2.op('JNull', reg=0, offset='bd2b_end')
    _log_ev(fb2, b2, cx, helpers, 'bdead', [
        ('act', 'destroy'), ('b', be2), ('bk', bk2), ('uid', uid2),
        ('psid', psid2), ('pk', pk2), ('pp', pp2), ('o', o2), ('cause', cause2), ('kl', kl2),
    ])
    fb2.label('bd2b_end')
    fb2.end_try(g2b)

    if timed:
        _acc_two(fb2, b2, cx, 'obs.bdead', ta2, tb2, tc2, cost.now(fb2, cx))
    fb2.label('ret')
    fb2.op('Ret', ret=res2)
    w2 = fb2.build()
    new_ids.add(w2)
    n2 = redirect_all(cx, tid2, w2, new_ids, 'cobs:bdead')
    return {'cobs:bdie': n1, 'cobs:bdead': n2}


# ------------------------------------------------------------------ 4. Occupation gauge transitions

def build_occ(cx, helpers, new_ids, id_list):
    """Hook `ent.comp.SiegeComponent.updateOccupation`: transition-only + bounded-heartbeat `occ` row."""
    tid, args, ret_t, fb, b = _shell(cx, FN_OCC_UPDATE)
    # args: 0=this(SiegeComponent), 1=dt(f64)
    timed = cost.enabled()
    res = fb.reg(ret_t)
    active = _false(fb, cx)
    prev_rec = _nul(fb, cx.t('dynobj'))
    ta = _zero(fb, b, cx, 'f64') if timed else None
    tb = _zero(fb, b, cx, 'f64') if timed else None
    tc = _zero(fb, b, cx, 'f64') if timed else None

    # Fast path: unoccupied & untracked structures skip timing, allocations and post-hook work.
    g1 = fb.try_()
    fb.op('JNull', reg=0, offset='o1_end')
    occ0 = b.field(0, 'occupier')
    cocc = _global_map(fb, b, cx, MAP_OCC)
    pv = b.call('haxe.ds.ObjectMap.get', cocc, fb.dyn(0))
    fb.op('JNull', reg=pv, offset='o1_chk')
    fb.op('Mov', dst=prev_rec, src=b.cast(pv, 'dynobj'))
    fb.label('o1_chk')
    fb.op('JNotNull', reg=occ0, offset='o1_act')
    fb.op('JNull', reg=prev_rec, offset='o1_end')
    fb.label('o1_act')
    fb.op('Bool', dst=active, value=True)
    if timed:
        fb.op('Mov', dst=ta, src=cost.now(fb, cx))
    fb.label('o1_end')
    fb.end_try(g1)

    if timed:
        fb.op('JFalse', cond=active, offset='o_call')
        fb.op('Mov', dst=tb, src=cost.now(fb, cx))
        fb.label('o_call')
    _call_orig(fb, res, tid, len(args))
    fb.op('JFalse', cond=active, offset='ret')
    if timed:
        fb.op('Mov', dst=tc, src=cost.now(fb, cx))

    g2 = fb.try_()
    fb.op('JNull', reg=0, offset='o2_end')
    st_ent = b.field(0, 'entity')
    state = _state(fb, b, cx)
    now = b.field(state, 'time')
    cocc2 = _global_map(fb, b, cx, MAP_OCC)
    occ1 = b.field(0, 'occupier')

    # Case A: occupation just ended (occupier became null)
    fb.op('JNotNull', reg=occ1, offset='o2_live')
    b.call('haxe.ds.ObjectMap.remove', cocc2, fb.dyn(0))
    fb.op('JNull', reg=prev_rec, offset='o2_end')
    ef = _nul(fb, cx.t('String'))
    erk = _nul(fb, cx.t('String'))
    esa = _nul(fb, cx.t('String'))
    fb.op('DynGet', dst=ef, obj=prev_rec, field=cx.s('f'))
    fb.op('DynGet', dst=erk, obj=prev_rec, field=cx.s('rk'))
    fb.op('DynGet', dst=esa, obj=prev_rec, field=cx.s('sa'))
    _log_ev(fb, b, cx, helpers, 'occ', [
        ('s', st_ent), ('f', ef), ('rk', erk), ('sa', esa),
        ('st', fb.string('empty')), ('pwhy', fb.string('ended')),
        ('pr%', b.const('f64', -1)), ('dur', b.const('f64', -1)),
        ('occ', fb.string('[]'), 'list'), ('con', fb.string('[]'), 'list'),
        ('hb', _false(fb, cx)),
    ])
    fb.op('JAlways', offset='o2_end')

    # Case B: actively occupied
    fb.label('o2_live')
    cur_f = _nul(fb, cx.t('String'))
    cur_rk = _nul(fb, cx.t('String'))
    _occupier_info(fb, b, cx, occ1, cur_f, cur_rk)
    cur_t0 = b.field(0, 'occupationStartTime')
    oa = b.field(0, 'occupationAction')
    cur_sa = _nul(fb, cx.t('String'))
    cur_pr = _init_f64(fb, b, cx, -1)
    st_code = _init_i32(fb, b, cx, OCC_EMPTY)
    st_str = fb.reg(cx.t('String'))
    fb.op('Mov', dst=st_str, src=fb.string('empty'))
    pwhy = _nul(fb, cx.t('String'))

    fb.op('JNotNull', reg=oa, offset='o2_act')
    fb.op('Mov', dst=pwhy, src=fb.string('noact'))
    fb.op('JAlways', offset='o2_cmp')

    fb.label('o2_act')
    fb.op('Mov', dst=cur_sa, src=b.field(oa, 'action'))
    fb.op('Mov', dst=cur_pr, src=b.field(oa, 'progress'))
    fb.op('JTrue', cond=b.field(0, 'occupiersInRange'), offset='o2_rng')
    fb.op('Mov', dst=st_code, src=b.const('i32', OCC_DECAY))
    fb.op('Mov', dst=st_str, src=fb.string('decaying'))
    fb.op('JAlways', offset='o2_cmp')

    fb.label('o2_rng')
    fb.op('JFalse', cond=b.field(0, 'contested'), offset='o2_nf')
    fb.op('Mov', dst=st_code, src=b.const('i32', OCC_PAUSED_C))
    fb.op('Mov', dst=st_str, src=fb.string('paused'))
    fb.op('Mov', dst=pwhy, src=fb.string('contested'))
    fb.op('JAlways', offset='o2_cmp')

    fb.label('o2_nf')
    has_nf = _false(fb, cx)
    fb.op('JNull', reg=st_ent, offset='o2_adv')
    ha_fn = cx.fn('ent.Object.hasAttribute')
    ha_args = [a.value for a in cx.code.types[ha_fn.type.value].definition.args]
    ha_null = _nul(fb, ha_args[2])
    st_own = b.call('ent.Entity.get_owner', st_ent)
    fb.op('Call4', dst=has_nf, fun=ha_fn.findex.value, arg0=st_ent, arg1=b.const('i32', ATB_NO_FIGHT), arg2=ha_null, arg3=st_own)
    fb.op('JFalse', cond=has_nf, offset='o2_adv')
    fb.op('Mov', dst=st_code, src=b.const('i32', OCC_PAUSED_NF))
    fb.op('Mov', dst=st_str, src=fb.string('paused'))
    fb.op('Mov', dst=pwhy, src=fb.string('nofight'))
    fb.op('JAlways', offset='o2_cmp')

    fb.label('o2_adv')
    fb.op('Mov', dst=st_code, src=b.const('i32', OCC_ADVANCING))
    fb.op('Mov', dst=st_str, src=fb.string('advancing'))

    # Compare with previous state: detect transition, restart, or bounded heartbeat
    fb.label('o2_cmp')
    emit_st = fb.reg(cx.t('String'))
    fb.op('Mov', dst=emit_st, src=st_str)
    do_emit = _false(fb, cx)
    is_hb = _false(fb, cx)

    fb.op('JNotNull', reg=prev_rec, offset='o2_prev')
    fb.op('Bool', dst=do_emit, value=True)
    fb.op('JAlways', offset='o2_upd')

    fb.label('o2_prev')
    p_st = _init_i32(fb, b, cx, OCC_NONE)
    p_sa = _nul(fb, cx.t('String'))
    p_f = _nul(fb, cx.t('String'))
    p_rk = _nul(fb, cx.t('String'))
    p_t0 = _zero(fb, b, cx, 'f64')
    p_tl = _zero(fb, b, cx, 'f64')
    p_pr = _init_f64(fb, b, cx, -1)
    fb.op('DynGet', dst=p_st, obj=prev_rec, field=cx.s('st'))
    fb.op('DynGet', dst=p_sa, obj=prev_rec, field=cx.s('sa'))
    fb.op('DynGet', dst=p_f, obj=prev_rec, field=cx.s('f'))
    fb.op('DynGet', dst=p_rk, obj=prev_rec, field=cx.s('rk'))
    fb.op('DynGet', dst=p_t0, obj=prev_rec, field=cx.s('t0'))
    fb.op('DynGet', dst=p_tl, obj=prev_rec, field=cx.s('tl'))
    fb.op('DynGet', dst=p_pr, obj=prev_rec, field=cx.s('pr'))

    # Restart checks: new occupationStartTime, action kind switched while active, or progress reset while advancing
    fb.op('JNotEq', a=cur_t0, b=p_t0, offset='o2_rst')
    fb.op('JNull', reg=p_sa, offset='o2_rpr')
    fb.op('JNull', reg=cur_sa, offset='o2_rpr')
    _str_ne(fb, b, cx, cur_sa, p_sa, 'o2_rst')
    fb.label('o2_rpr')
    fb.op('JNotEq', a=st_code, b=b.const('i32', OCC_ADVANCING), offset='o2_chg')
    fb.op('JSLte', a=p_pr, b=b.const('f64', 0.01), offset='o2_chg')
    fb.op('JSLt', a=cur_pr, b=b.const('f64', 0), offset='o2_chg')
    pr_chk = fb.reg(cx.t('f64'))
    fb.op('Add', dst=pr_chk, a=cur_pr, b=b.const('f64', 0.02))
    fb.op('JSLt', a=pr_chk, b=p_pr, offset='o2_rst')
    fb.op('JAlways', offset='o2_chg')

    fb.label('o2_rst')
    fb.op('Mov', dst=emit_st, src=fb.string('restarted'))
    fb.op('Bool', dst=do_emit, value=True)
    fb.op('JAlways', offset='o2_upd')

    fb.label('o2_chg')
    fb.op('JNotEq', a=st_code, b=p_st, offset='o2_em')
    _str_ne(fb, b, cx, cur_sa, p_sa, 'o2_em')
    _str_ne(fb, b, cx, cur_f, p_f, 'o2_em')
    _str_ne(fb, b, cx, cur_rk, p_rk, 'o2_em')
    age = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=age, a=now, b=p_tl)
    fb.op('JSLt', a=age, b=b.const('f64', OCC_HB_T), offset='o2_upd')
    fb.op('Bool', dst=is_hb, value=True)
    fb.label('o2_em')
    fb.op('Bool', dst=do_emit, value=True)

    # Update tracked state in cocc
    fb.label('o2_upd')
    fb.op('JNotNull', reg=prev_rec, offset='o2_wr')
    fb.op('New', dst=prev_rec)
    b.put(prev_rec, 'tl', now)
    b.call('haxe.ds.ObjectMap.set', cocc2, fb.dyn(0), fb.dyn(prev_rec))
    oq = _get_or_init_queue(fb, b, cx, MAP_OCC_Q, state)
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', oq, fb.dyn(0)), offset='o2_wr')
    b.call('hl.types.ArrayObj.push', oq, fb.dyn(0))
    fb.label('o2_wr')
    b.put(prev_rec, 'st', st_code)
    b.put(prev_rec, 'sa', cur_sa)
    b.put(prev_rec, 'f', cur_f)
    b.put(prev_rec, 'rk', cur_rk)
    b.put(prev_rec, 't0', cur_t0)
    b.put(prev_rec, 'pr', cur_pr)
    fb.op('JFalse', cond=do_emit, offset='o2_end')
    b.put(prev_rec, 'tl', now)

    # Compute actual getOccupationActionTime duration and occupier/contender ID lists only when emitting
    cur_dur = _init_f64(fb, b, cx, -1)
    fb.op('JNull', reg=oa, offset='o2_ids')
    act_obj = b.call('ent.comp.SiegeComponent.getOccupationAction', 0)
    fb.op('JNull', reg=act_obj, offset='o2_ids')
    fb.op('Mov', dst=cur_dur, src=b.call('ent.comp.SiegeComponent.getOccupationActionTime', 0, act_obj, occ1))

    fb.label('o2_ids')
    occ_arr = _nul(fb, cx.t('hl.types.ArrayObj'))
    occ_apd = b.field(0, 'occupyingArmies')
    fb.op('JNull', reg=occ_apd, offset='o2_oa')
    occ_raw = b.field(occ_apd, 'array')
    fb.op('JNull', reg=occ_raw, offset='o2_oa')
    fb.op('Mov', dst=occ_arr, src=b.cast(occ_raw, 'hl.types.ArrayObj'))
    fb.label('o2_oa')
    occ_ids = fb.reg(cx.t('String'))
    fb.op('Call1', dst=occ_ids, fun=id_list, arg0=occ_arr)
    con_ids = fb.reg(cx.t('String'))
    fb.op('Call1', dst=con_ids, fun=id_list, arg0=b.field(0, 'occupationContenders'))

    _log_ev(fb, b, cx, helpers, 'occ', [
        ('s', st_ent), ('f', cur_f), ('rk', cur_rk), ('sa', cur_sa),
        ('st', emit_st), ('pwhy', pwhy), ('pr%', cur_pr), ('dur', cur_dur),
        ('occ', occ_ids, 'list'), ('con', con_ids, 'list'), ('hb', is_hb),
    ])
    fb.label('o2_end')
    fb.end_try(g2)

    if timed:
        _acc_two(fb, b, cx, 'obs.occ', ta, tb, tc, cost.now(fb, cx))
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    n = redirect_all(cx, tid, w, new_ids, 'cobs:occ')
    return {'cobs:occ': n}


# ------------------------------------------------------------------ 5. Bounded periodic flush & cleanup

def build_cobs_flush(cx, emit_edmg):
    """aimod_cobs_flush(mil, dt): global periodic flush (every DMG_FLUSH_T s) of idle / aged `cdmg` entries and
    pruning of ended/dead `cocc` entries. Runs in the tick chain right before `sweep`."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    g = fb.try_()
    state = _state(fb, b, cx)
    now = b.field(state, 'time')
    _tick(fb, b, cx, now, DMG_FLUSH_T, 'end')
    _throttle(fb, b, cx, MAP_FLUSH_T, state, DMG_FLUSH_T // 2, 'end')

    # 1) Flush idle / max-window / dead damage records from cdmg via cdmgq
    qmap = _global_map(fb, b, cx, MAP_DMG_Q)
    qv = b.call('haxe.ds.ObjectMap.get', qmap, fb.dyn(state))
    fb.op('JNull', reg=qv, offset='cf_occ')
    qarr = b.cast(qv, 'hl.types.ArrayObj')
    qlen = b.field(qarr, 'length')
    fb.op('JSLte', a=qlen, b=b.const('i32', 0), offset='cf_occ')
    cdmg = _global_map(fb, b, cx, MAP_DMG)
    next_q = _new_array(fb, b, cx)
    emitted = _zero(fb, b, cx, 'i32')
    cap = b.const('i32', DMG_FLUSH_CAP)
    idle_c = b.const('f64', DMG_IDLE_T)
    max_c = b.const('f64', DMG_MAX_T)
    s_idle = fb.string('idle')
    s_win = fb.string('window')
    s_dead = fb.string('death')
    vi = _zero(fb, b, cx, 'i32')
    ri = _zero(fb, b, cx, 'i32')
    rt0, rt1, dt_ = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    b.loop_head('cf_vl')
    fb.op('JSGte', a=vi, b=qlen, offset='cf_vd')
    vel = b.call('hl.types.ArrayObj.getDyn', qarr, vi)
    fb.op('Incr', dst=vi)
    vic = b.as_a(vel, 'ent.Entity', 'cf_vl')
    av = b.call('haxe.ds.ObjectMap.get', cdmg, fb.dyn(vic))
    fb.op('JNull', reg=av, offset='cf_vl')  # already flushed on death / swept
    arr = b.cast(av, 'hl.types.ArrayObj')
    alen = b.field(arr, 'length')
    vdead = b.call('ent.Entity.isDead', vic)
    keep = _new_array(fb, b, cx)
    fb.op('Mov', dst=ri, src=b.const('i32', 0))
    b.loop_head('cf_rl')
    fb.op('JSGte', a=ri, b=alen, offset='cf_rd')
    rel = b.call('hl.types.ArrayObj.getDyn', arr, ri)
    fb.op('Incr', dst=ri)
    fb.op('JNull', reg=rel, offset='cf_rl')
    rec = b.cast(rel, 'dynobj')
    # Check cap before emitting
    fb.op('JSLt', a=emitted, b=cap, offset='cf_chk')
    cost.count(fb, b, cx, 'obs.edmg.cap')
    b.call('hl.types.ArrayObj.push', keep, fb.dyn(rec))
    fb.op('JAlways', offset='cf_rl')
    fb.label('cf_chk')
    fb.op('JFalse', cond=vdead, offset='cf_age')
    fb.op('Call3', dst=void, fun=emit_edmg, arg0=vic, arg1=rec, arg2=s_dead)
    fb.op('Incr', dst=emitted)
    fb.op('JAlways', offset='cf_rl')
    fb.label('cf_age')
    fb.op('DynGet', dst=rt1, obj=rec, field=cx.s('t1'))
    fb.op('Sub', dst=dt_, a=now, b=rt1)
    fb.op('JSLt', a=dt_, b=idle_c, offset='cf_win')
    fb.op('Call3', dst=void, fun=emit_edmg, arg0=vic, arg1=rec, arg2=s_idle)
    fb.op('Incr', dst=emitted)
    fb.op('JAlways', offset='cf_rl')
    fb.label('cf_win')
    fb.op('DynGet', dst=rt0, obj=rec, field=cx.s('t0'))
    fb.op('Sub', dst=dt_, a=now, b=rt0)
    fb.op('JSLt', a=dt_, b=max_c, offset='cf_keep')
    fb.op('Call3', dst=void, fun=emit_edmg, arg0=vic, arg1=rec, arg2=s_win)
    fb.op('Incr', dst=emitted)
    fb.op('JAlways', offset='cf_rl')
    fb.label('cf_keep')
    b.call('hl.types.ArrayObj.push', keep, fb.dyn(rec))
    fb.op('JAlways', offset='cf_rl')

    fb.label('cf_rd')
    fb.op('JSGt', a=b.field(keep, 'length'), b=b.const('i32', 0), offset='cf_rk')
    b.call('haxe.ds.ObjectMap.remove', cdmg, fb.dyn(vic))
    fb.op('JAlways', offset='cf_vl')
    fb.label('cf_rk')
    b.call('haxe.ds.ObjectMap.set', cdmg, fb.dyn(vic), fb.dyn(keep))
    b.call('hl.types.ArrayObj.push', next_q, fb.dyn(vic))
    fb.op('JAlways', offset='cf_vl')

    fb.label('cf_vd')
    b.call('haxe.ds.ObjectMap.set', qmap, fb.dyn(state), fb.dyn(next_q))

    # 2) Prune ended / dead SiegeComponents from cocc via coccq
    fb.label('cf_occ')
    oqmap = _global_map(fb, b, cx, MAP_OCC_Q)
    oqv = b.call('haxe.ds.ObjectMap.get', oqmap, fb.dyn(state))
    fb.op('JNull', reg=oqv, offset='end')
    oqarr = b.cast(oqv, 'hl.types.ArrayObj')
    oqlen = b.field(oqarr, 'length')
    fb.op('JSLte', a=oqlen, b=b.const('i32', 0), offset='end')
    cocc = _global_map(fb, b, cx, MAP_OCC)
    next_oq = _new_array(fb, b, cx)
    oi = _zero(fb, b, cx, 'i32')
    b.loop_head('cf_ol')
    fb.op('JSGte', a=oi, b=oqlen, offset='cf_od')
    oel = b.call('hl.types.ArrayObj.getDyn', oqarr, oi)
    fb.op('Incr', dst=oi)
    sc = b.as_a(oel, 'ent.comp.SiegeComponent', 'cf_ol')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', cocc, fb.dyn(sc)), offset='cf_ol')
    fb.op('JNull', reg=b.field(sc, 'occupier'), offset='cf_odrop')
    se = b.field(sc, 'entity')
    fb.op('JNull', reg=se, offset='cf_odrop')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset='cf_odrop')
    b.call('hl.types.ArrayObj.push', next_oq, fb.dyn(sc))
    fb.op('JAlways', offset='cf_ol')
    fb.label('cf_odrop')
    b.call('haxe.ds.ObjectMap.remove', cocc, fb.dyn(sc))
    fb.op('JAlways', offset='cf_ol')
    fb.label('cf_od')
    b.call('haxe.ds.ObjectMap.set', oqmap, fb.dyn(state), fb.dyn(next_oq))

    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=void)
    return fb.build()


def build_combat_observer(cx, helpers, new_ids, emit_edmg):
    """Install all CF-2 observation-only outcome hooks (transfer, completion, damage, death, building, occupation)."""
    id_list = build_id_list(cx, new_ids)
    rep = {}
    rep.update(build_sown(cx, helpers, new_ids))
    rep.update(build_sdone(cx, helpers, new_ids))
    rep.update(build_edmg(cx, new_ids))
    rep.update(build_edead(cx, helpers, new_ids, emit_edmg))
    rep.update(build_bdead(cx, helpers, new_ids))
    rep.update(build_occ(cx, helpers, new_ids, id_list))
    rep['combat-observer'] = sum(rep.values())
    return rep
