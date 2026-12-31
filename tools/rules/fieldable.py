"""The armies a siege order can take (`aimod_field`), read by the launch gate's forecast (siege.emit_fc_ratio: gate 1d, the Annex pick's
power drop, capture mode) as its `units`, so our side is the pool the order really draws on, not every army that could walk there.

aimod_field(fac, s, T, kind) -> ArrayObj of fac's armies in the pool of a `kind` siege order on s that are there within T (aimod_eta):
- the pool is the engine's own idle list: `AIUnits.getUnits` with `HAI.getDefaultUnitQueryArgs(kind)` (the call tryArmyAction makes;
  REVERSING "getUnits"): alive, controllable, life MIN_LIFE where it has safe regen, supply MIN_SUPPLY where it has supply, and not in an
  order whose priority is >= the action's `aiPrio` (Annex 3, Pillage / Liberate 1, Raze 4) or in a Military order in Action at a
  besieged structure. An army in a lower-priority order (a Resupply, prio 0) is free, and the siege takes it. Called raw: none of
  the pick's wrappers' rows are written. As in the pick, a nearby neutral Annex can also use recent winners with
  the supply for the walk and fight (objectivechain.chain_annex_pool);
- then what the siege pick wrapper (heal/picks.py `_pick_life_wrapper`, tag siege) removes: life under PICK_LIFE, an
  army held by a task claim above SIEGE_P, a harvester; and an army in a fight (killplan 061533: micro owns it, it can't march);
- its walk passes vanilla's siege supply check (aimod_vsupd, the one siege-join and the raid launch ask).
The pick has no distance limit (pickUnits takes the idle list in order until its balance is met), so the pool is every such army in
time, not those near the village. The gate stores it (map `sfp`) with its bar (`sfb`) when it passes, and the siege-join's step 2b adds
from it, nearest first, until the order's side reaches the bar: the order fields what the gate judged. Match 140258, Smugglers' Liberate of Hay-ur: the
gate read ours 765k (every army that could walk there in the window, fc 186) and the order took 11 armies worth 353k vs 411k.
Null on any error (the forecast then counts every army in time, as before)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.annex.supplyblock import get_vsup_1hop
from rules.armyclaims import _claimed
from rules import bkstate as bks
from rules.travel import SHUTTLE_MIN, SHUTTLE_SOLARI
from rules.objectivechain import chain_annex_pool

AIRLIFT_WALK_MAX = 250  # safe final walk range from a live owned landing airfield / Main Base to target `s`


def _sub_map(fb, b, cx, parent, key):
    """ObjectMap register = `parent[key]` (created on first use)."""
    u = _uid('fsm')
    om_t = cx.t('haxe.ds.ObjectMap')
    r = fb.reg(om_t)
    cur = b.call('haxe.ds.ObjectMap.get', parent, fb.dyn(key))
    fb.op('JNull', reg=cur, offset=u + 'n')
    fb.op('Mov', dst=r, src=b.cast(cur, 'haxe.ds.ObjectMap'))
    fb.op('JAlways', offset=u + 'h')
    fb.label(u + 'n')
    fb.op('New', dst=r)
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=cx.fn('haxe.ds.$ObjectMap.__constructor__').findex.value, arg0=r)
    b.call('haxe.ds.ObjectMap.set', parent, fb.dyn(key), fb.dyn(r))
    fb.label(u + 'h')
    return r


def build_field(cx, helpers, new_ids=None):
    """aimod_field(fac, s, T, kind) -> ArrayObj of fac's siege-pool armies able to reach s within T and pass `vsupd`
    (with `get_vsup_1hop` 1-hop/own-zone fallback and airlift fallback).
    Zero-cache fast paths:
    - straight walk <= T skips `helpers['eta']` (since `eta = min(walk, shuttle) <= walk`); walk > T and dist < SHUTTLE_MIN skips army;
    - `maxSupply <= 0` skips `helpers['vsupd']` (since `vcore` returns true immediately for supply-less armies).
    Single-tick `vsupd` cache ownership:
    - owner/writer: `build_field` (map `fvsp`)
    - key: `State -> f64` tick stamp, plus `fac -> s -> army -> dynobj{x, y, sx, sy, su, ms, sn, ow, sd, wf, wn, ws, ok}`
    - perspective: strictly per `(fac, s, army)`; never caches `AIUnits.getUnits`, claims, `kind`, or horizon `T`
    - validity: cleared via `ObjectMap.clear` on every new `state.time`, and even within one tick re-validated against
      army/target position, army supply/maxSupply, target owner, faction structure count, `sdfree`, `wfree`, `wfreen`, `wslot`
    - release: `ObjectMap.clear(fvsp)` on every tick advance (registered in GLOBALS for `sweep.py`)."""
    gu = cx.fn('logic.ai.AIUnits.getUnits')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64'), cx.t('String')], cx.t('hl.types.ArrayObj'))
    b = B(fb)
    from rules import cost  # lazy: rules.cost imports the log helpers of rules.common
    v1hop = get_vsup_1hop(cx, helpers, helpers['land'], new_ids) if 'land' in helpers else helpers.get('_vsup_1hop')
    t0 = cost.start(fb, cx)
    res = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=res)
    guard = fb.try_()
    for r_ in (0, 1, 3):
        fb.op('JNull', reg=r_, offset='end')
    ctl = b.field(0, 'aiController')
    fb.op('JNull', reg=ctl, offset='end')
    aiu = b.field(ctl, 'aiUnits')
    fb.op('JNull', reg=aiu, offset='end')
    qa = b.call('$HAI.getDefaultUnitQueryArgs', 3)  # the pick's own query for this kind
    idle = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Call2', dst=idle, fun=gu.findex.value, arg0=aiu, arg1=qa)
    fb.op('JNull', reg=idle, offset='end')
    chain_annex_pool(fb, b, cx, helpers, 0, aiu, 3, 1, idle)
    out = _new_array(fb, b, cx)
    st = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(st, 'time'))
    fvsp = _global_map(fb, b, cx, 'fvsp')
    fsv = b.call('haxe.ds.ObjectMap.get', fvsp, fb.dyn(st))
    fb.op('JNull', reg=fsv, offset='fvrst')
    fst = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=fst, src=fsv)
    fb.op('JEq', a=fst, b=t, offset='fvok')
    fb.label('fvrst')
    b.call('haxe.ds.ObjectMap.clear', fvsp)
    b.call('haxe.ds.ObjectMap.set', fvsp, fb.dyn(st), fb.dyn(t))
    fb.label('fvok')
    smap = _sub_map(fb, b, cx, _sub_map(fb, b, cx, fvsp, 0), 1)
    # Loop-invariant vsupd dependencies of (fac, s) for within-tick validation
    sx_, sy_ = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sx_, src=b.field(1, 'posx'))
    fb.op('Mov', dst=sy_, src=b.field(1, 'posy'))
    s_ow = fb.dyn(b.call('ent.Entity.get_owner', 1))
    sn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=sn, src=b.const('i32', -1))
    sa_ = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=sa_, offset='snok')
    fb.op('Mov', dst=sn, src=b.field(sa_, 'length'))
    fb.label('snok')
    sd_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_FREE), fb.dyn(0))
    wf_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfree'), fb.dyn(0))
    wn_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfreen'), fb.dyn(0))
    ws_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wslot'), fb.dyn(1))
    # Loop-invariant airlift capability for `(fac, s)`: Solari >= SHUTTLE_SOLARI, >= 2 live owned airfields (Main Bases
    # included via getAirfields), and nearest live owned landing airfield `af_dst` within AIRLIFT_WALK_MAX of `s`
    afs = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=afs)
    af_dst = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=af_dst)
    af_src = fb.reg(cx.t('ent.Entity'))
    dst_d, src_d, afd = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=dst_d, src=b.const('f64', 1 << 30))
    air_ok, afi, afn = (fb.reg(cx.t('i32')) for _ in range(3))
    fb.op('Mov', dst=air_ok, src=b.const('i32', 0))
    fb.op('JSLt', a=b.call('ent.Faction.getResource', 0, b.const('i32', RES_SOLARI)),
          b=b.const('f64', SHUTTLE_SOLARI), offset='af_done')
    ga_ = cx.fn('ent.Faction.getAirfields')
    gat = [a_.value for a_ in cx.code.types[ga_.type.value].definition.args]
    gnul = fb.reg(gat[1])
    fb.op('Null', dst=gnul)
    afs0 = fb.reg(cx.code.types[ga_.type.value].definition.ret.value)
    fb.op('Call2', dst=afs0, fun=ga_.findex.value, arg0=0, arg1=gnul)
    fb.op('JNull', reg=afs0, offset='af_done')
    fb.op('Mov', dst=afs, src=b.call('hl.types.ArrayObj.copy', b.cast(fb.dyn(afs0), 'hl.types.ArrayObj')))
    fb.op('Mov', dst=afi, src=b.const('i32', 0))
    fb.op('Mov', dst=afn, src=b.const('i32', 0))
    b.loop_head('af_l')
    fb.op('JSGte', a=afi, b=b.field(afs, 'length'), offset='af_ld')
    afe = b.cast(b.call('hl.types.ArrayObj.getDyn', afs, afi), 'ent.Entity')
    fb.op('Incr', dst=afi)
    fb.op('JNull', reg=afe, offset='af_l')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', afe), offset='af_l')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', afe), b=0, offset='af_l')
    fb.op('Incr', dst=afn)
    fb.op('Mov', dst=afd, src=b.call('ent.Entity.getDistTo', afe, 1))
    fb.op('JSGte', a=afd, b=dst_d, offset='af_l')
    fb.op('Mov', dst=dst_d, src=afd)
    fb.op('Mov', dst=af_dst, src=afe)
    fb.op('JAlways', offset='af_l')
    fb.label('af_ld')
    fb.op('JSLt', a=afn, b=b.const('i32', 2), offset='af_done')
    fb.op('JNull', reg=af_dst, offset='af_done')
    fb.op('JSGt', a=dst_d, b=b.const('f64', AIRLIFT_WALK_MAX), offset='af_done')
    fb.op('Mov', dst=air_ok, src=b.const('i32', 1))
    fb.label('af_done')
    ad_ = fb.dyn(af_dst)
    spd, shmin, zero = b.const('f64', CONTEST_SPD), b.const('f64', SHUTTLE_MIN), b.const('f64', 0)
    one_i, zero_i = b.const('i32', 1), b.const('i32', 0)
    j = fb.reg(cx.t('i32'))
    ae = fb.reg(cx.t('ent.Entity'))
    ok = fb.reg(cx.t('bool'))
    d, raw_d, ms, ax, ay, su, tmpf = (fb.reg(cx.t('f64')) for _ in range(7))
    tmpi = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, idle, b.field(idle, 'length'), j, 'a', 'ret')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='a')
    fb.op('Mov', dst=ae, src=a)
    # an army in a fight is no part of it: micro / strike / flee own it and it can't march (killplan 061533: Fremen's Annex of Kul-Al'nin
    # lost 3 fighting joiners to Flee / ArmyFight, cancelled in Regroup; the siege-join leaves such an army out too)
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='a')
    # the pick wrapper's own removals: worn, and held by a task claim above a siege
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ae), b=_ratio(fb, b, PICK_LIFE), offset='a')
    _claimed(fb, b, cx, a, b.const('f64', SIEGE_P), t, 'a', 'cfree')
    fb.label('cfree')
    # aimod_eta = min(walk, shuttle) <= walk: when straight walk <= T, arrival is guaranteed without airfield queries;
    # when walk > T and dist < SHUTTLE_MIN, aimod_eta returns walk > T with no shuttle possible.
    fb.op('Mov', dst=raw_d, src=b.call('ent.Entity.getDistTo', ae, 1))
    fb.op('SDiv', dst=d, a=raw_d, b=spd)
    fb.op('JSLte', a=d, b=2, offset='eta_ok')
    fb.op('JSLt', a=raw_d, b=shmin, offset='a')
    fb.op('Call3', dst=d, fun=helpers['eta'], arg0=0, arg1=ae, arg2=1)
    fb.op('JSGt', a=d, b=2, offset='a')
    fb.label('eta_ok')
    # aimod_vsupc returns true immediately for armies without supply (maxSupply <= 0)
    fb.op('Mov', dst=ms, src=b.call('ent.Army.get_maxSupply', a))
    fb.op('JSLte', a=ms, b=zero, offset='sup_ok')
    fb.op('Mov', dst=ax, src=b.field(ae, 'posx'))
    fb.op('Mov', dst=ay, src=b.field(ae, 'posy'))
    fb.op('Mov', dst=su, src=b.call('ent.Army.get_supply', a))
    rec = b.call('haxe.ds.ObjectMap.get', smap, fb.dyn(a))
    fb.op('JNull', reg=rec, offset='vmiss')
    for fk, cur_f in (('x', ax), ('y', ay), ('sx', sx_), ('sy', sy_), ('su', su), ('ms', ms)):
        gv = fb.get(rec, fk)
        fb.op('JNull', reg=gv, offset='vmiss')
        fb.op('SafeCast', dst=tmpf, src=gv)
        fb.op('JNotEq', a=tmpf, b=cur_f, offset='vmiss')
    for ik, cur_i in (('sn', sn), ('ai', air_ok)):
        gv = fb.get(rec, ik)
        fb.op('JNull', reg=gv, offset='vmiss')
        fb.op('SafeCast', dst=tmpi, src=gv)
        fb.op('JNotEq', a=tmpi, b=cur_i, offset='vmiss')
    for dk, cur_d in (('ow', s_ow), ('sd', sd_), ('wf', wf_), ('wn', wn_), ('ws', ws_), ('ad', ad_)):
        fb.op('JNotEq', a=fb.get(rec, dk), b=cur_d, offset='vmiss')
    gv = fb.get(rec, 'ok')
    fb.op('JNull', reg=gv, offset='vmiss')
    fb.op('SafeCast', dst=tmpi, src=gv)
    fb.op('JEq', a=tmpi, b=zero_i, offset='a')
    fb.op('JAlways', offset='sup_ok')
    fb.label('vmiss')
    fb.op('Call3', dst=ok, fun=helpers['vsupd'], arg0=0, arg1=a, arg2=1)
    if v1hop is not None:
        fb.op('JTrue', cond=ok, offset='vdone')
        fb.op('Call3', dst=ok, fun=v1hop, arg0=0, arg1=a, arg2=1)
    # Airlift fallback: when straight foot-walk vsupd fails, allow armies that can reach another live owned airfield
    # `af_src != af_dst` within vsupd and airlift into `af_dst` (within AIRLIFT_WALK_MAX of `s` and strictly closer)
    fb.op('JTrue', cond=ok, offset='vdone')
    fb.op('JEq', a=air_ok, b=zero_i, offset='vdone')
    fb.op('JSGte', a=dst_d, b=raw_d, offset='vdone')
    fb.op('Null', dst=af_src)
    fb.op('Mov', dst=src_d, src=raw_d)
    fb.op('Mov', dst=afi, src=zero_i)
    b.loop_head('afs_l')
    fb.op('JSGte', a=afi, b=b.field(afs, 'length'), offset='afs_ld')
    afe2 = b.cast(b.call('hl.types.ArrayObj.getDyn', afs, afi), 'ent.Entity')
    fb.op('Incr', dst=afi)
    fb.op('JNull', reg=afe2, offset='afs_l')
    fb.op('JEq', a=afe2, b=af_dst, offset='afs_l')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', afe2), offset='afs_l')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', afe2), b=0, offset='afs_l')
    fb.op('Mov', dst=afd, src=b.call('ent.Entity.getDistTo', ae, afe2))
    fb.op('JSGte', a=afd, b=src_d, offset='afs_l')
    fb.op('Mov', dst=src_d, src=afd)
    fb.op('Mov', dst=af_src, src=afe2)
    fb.op('JAlways', offset='afs_l')
    fb.label('afs_ld')
    fb.op('JNull', reg=af_src, offset='vdone')
    fb.op('Call3', dst=ok, fun=helpers['vsupd'], arg0=0, arg1=a, arg2=af_src)
    fb.label('vdone')
    nr = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=nr)
    b.put(nr, 'x', ax)
    b.put(nr, 'y', ay)
    b.put(nr, 'sx', sx_)
    b.put(nr, 'sy', sy_)
    b.put(nr, 'su', su)
    b.put(nr, 'ms', ms)
    b.put(nr, 'sn', sn)
    b.put(nr, 'ai', air_ok)
    b.put(nr, 'ow', s_ow)
    b.put(nr, 'sd', sd_)
    b.put(nr, 'wf', wf_)
    b.put(nr, 'wn', wn_)
    b.put(nr, 'ws', ws_)
    b.put(nr, 'ad', ad_)
    fb.op('Mov', dst=tmpi, src=zero_i)
    fb.op('JFalse', cond=ok, offset='vset')
    fb.op('Mov', dst=tmpi, src=one_i)
    fb.label('vset')
    b.put(nr, 'ok', tmpi)
    b.call('haxe.ds.ObjectMap.set', smap, fb.dyn(a), fb.dyn(nr))
    fb.op('JFalse', cond=ok, offset='a')
    fb.label('sup_ok')
    b.call('hl.types.ArrayObj.push', out, fb.dyn(a))
    fb.op('JAlways', offset='a')
    fb.label('ret')
    fb.op('Mov', dst=res, src=out)
    fb.label('end')
    fb.end_try(guard)
    cost.stop(fb, b, cx, 'hook.field', t0)
    fb.op('Ret', ret=res)
    return fb.build()
