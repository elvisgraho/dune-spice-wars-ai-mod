"""Strand: idle armies left on hostile land walk home (AI-POLICY §5a goal 1: armies never starve outside our land).

Vanilla has a gap: `checkPatrols` takes only idle armies at 100% life AND supply, and `checkUnits` sends Resupply only
below 90%. An idle army at 90-99% supply in a neutral or enemy zone gets no order and stands there draining supply
(3 full-health Fremen stood ~55 s next to Harkonnen's Dal-Al'tar after auto-fighting a raider, while a Harkonnen hunt
on them gathered).

Every START s per faction, after hunt and raid (they claim armies first): each of our armies in no order at all
(strand variant of aimod_free: any life / supply, a Patrol order counts as busy, never a harvester), not fighting,
with `Army.isInHostileZone` gets a vanilla-style Patrol (prio 0, "Move") to the nearest structure on our land, keyed
like safe-heal: aimod_unsafe level 1 (contested) costs DETOUR, level 2 (overwhelming) is skipped. Not when the army is
within AT_HOME_R of it (the Patrol would end at once: re-issue loop); there, an army still losing supply
(outside the structure's supply radius, in the neighbouring zone) is moved straight into its safe position instead
(once per STRAND_NEAR_T s; logged near=move). Patrol armies stay free
for hunts, raids and sieges; once home the army is off hostile land, so it is never re-issued (no loop).
Logs `strand` (a army, s target, d distance). Fails safe: in a trap, nothing issued on error."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.armyclaims import _campaign_owned, _pick_filter
from rules.bkcamp.vleg import P0_STAGE_MAP, P0_STAGE_TTL
from rules.vgate import gate_site
from rules.commands import _move_to


def _nearest_home(fb, b, cx, helpers, fac, a, ae, near, nd, no, u, strict=False):
    """The walk target of rsguard and leash: near (ent.Entity reg) = our structure nearest army a (ae: the same army
    as an ent.Entity reg), nd = its distance; jump to `no` when we own none. Skips one with no free cell beside it for the army (common._slot_test).
    Also skips one aimod_unsafe rates overwhelming and counts a contested one DETOUR farther, as the
    strand scan does (helpers['unsafe'], set by build_strand). strict: a contested one is skipped too (only a safe one
    is a candidate; rotate: a wave army at 35 % life that walks into a contested village dies there). u = unique label prefix."""
    unsafe = helpers.get('unsafe')
    ss = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset=no)
    fb.op('Null', dst=near)
    fb.op('Mov', dst=nd, src=b.const('f64', 1 << 30))
    si, sd = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    if unsafe is not None:
        bk, key, lvl = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
        fb.op('Mov', dst=bk, src=b.const('f64', 1 << 30))
        nf, t_false = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('bool'))
        fb.op('Null', dst=nf)  # ownerless structure: judged for the army's owner
        fb.op('Bool', dst=t_false, value=False)
    b.loop_head(u + 's')
    fb.op('JSGte', a=si, b=b.field(ss, 'length'), offset=u + 'sd')
    if unsafe is None:
        se = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, si), 'ent.Entity')
    else:
        st = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, si), 'ent.Structure')
        se = fb.reg(cx.t('ent.Entity'))
    fb.op('Incr', dst=si)
    if unsafe is None:
        fb.op('JNull', reg=se, offset=u + 's')
    else:
        fb.op('JNull', reg=st, offset=u + 's')
        fb.op('Mov', dst=se, src=st)
    fb.op('Mov', dst=sd, src=b.call('ent.Entity.getDistTo', ae, se))
    if unsafe is None:
        fb.op('JSGte', a=sd, b=nd, offset=u + 's')
    else:
        fb.op('Mul', dst=key, a=sd, b=sd)
        fb.op('Call4', dst=lvl, fun=unsafe, arg0=st, arg1=a, arg2=t_false, arg3=nf)
        fb.op('JSGt', a=lvl, b=b.const('i32', 0 if strict else 1), offset=u + 's')  # overwhelming (strict: contested too): never walk into it
        fb.op('JSLte', a=lvl, b=b.const('i32', 0), offset=u + 'f')
        fb.op('Add', dst=key, a=key, b=b.const('f64', DETOUR * DETOUR))
        fb.label(u + 'f')
        fb.op('JSGte', a=key, b=bk, offset=u + 's')
        fb.op('Mov', dst=bk, src=key)
    # only a candidate that would win is tested: no free cell beside it for this army (common._slot_test) means its
    # Move order is cancelled in Waiting (InvalidMoveSlots), so it isn't where the army walks to
    sns = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sns, value=False)
    # findPositions runs on an AIOrders (AIOrders.get_pathGrid = get_aiOwner().pathGrid), and the caller's reg 0 is not
    # one in the fight retreat's rotate (a Warzone: `trap` retreat.build_retreat `Null access .pathGrid` x7 / x3,
    # 2026-12-17): the faction's own. A faction without an AI controller has no slot search to ask: no verdict, taken
    sctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=sctl, offset=u + 'nt')
    saio = b.field(sctl, 'aiOrders')
    fb.op('JNull', reg=saio, offset=u + 'nt')
    _slot_test(fb, b, cx, b.field(a, 'posx'), b.field(a, 'posy'), se, sns, saio)
    fb.label(u + 'nt')
    fb.op('JTrue', cond=sns, offset=u + 's')
    fb.op('Mov', dst=nd, src=sd)
    fb.op('Mov', dst=near, src=se)
    fb.op('JAlways', offset=u + 's')
    fb.label(u + 'sd')
    fb.op('JNull', reg=near, offset=no)


def build_strand(cx, helpers, idle, unsafe):
    """aimod_strand(mil, dt) (see module doc)."""
    helpers['unsafe'] = unsafe  # for _nearest_home (rsguard, leash: built after this)
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = b.field(_state(fb, b, cx), 'time')
    _tick(fb, b, cx, t, START, 'end')
    orders_obj = b.field(ctrl, 'aiOrders')
    orders = b.field(orders_obj, 'orders')
    fb.op('JNull', reg=orders, offset='end')
    structs = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset='end')
    sn = b.field(structs, 'length')
    my_armies, mlen = _my_armies(fb, b, fac, 'end')
    zi = b.const('i32', 0)
    detour2, big = b.const('f64', DETOUR * DETOUR), b.const('f64', 1 << 30)
    t_false = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_false, value=False)
    i, k, lvl = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    ok = fb.reg(cx.t('bool'))
    key, bk, d, bd = (fb.reg(cx.t('f64')) for _ in range(4))
    best = fb.reg(cx.t('ent.Structure'))
    add = cx.fn('logic.ai.AIOrders.addOrder')
    at = [a.value for a in cx.code.types[add.type.value].definition.args]

    a = _army_loop(fb, b, my_armies, mlen, i, 'army', 'end')
    fb.op('Call2', dst=ok, fun=idle, arg0=a, arg1=orders)
    fb.op('JFalse', cond=ok, offset='army')
    # a base-kill campaign army (armyclaims._campaign_owned, CLAIM_TTL) stays: a Raze cancelled in Waiting left Smugglers'
    # 15 armies orderless next to Arrakeen and this walked them home over the sand (user 2026-10-24: they stepped into
    # the deep desert, froze and retreated)
    _campaign_owned(fb, b, cx, a, t, 'army', 'nobc')
    fb.label('nobc')
    # near our open Extraction Network (rules/opsbrain.py `exn` / `exnt`, EXN_R): the circle takes it home
    sxv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'exn'), fb.dyn(fac))
    fb.op('JNull', reg=sxv, offset='noexn')
    sxq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sxq, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'exnt'), fb.dyn(fac)))
    fb.op('JSLte', a=sxq, b=t, offset='noexn')
    sxe = b.cast(sxv, 'ent.Entity')
    fb.op('JNull', reg=sxe, offset='noexn')
    sae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=sae, src=a)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', sae, sxe), b=b.const('f64', 300), offset='army')
    fb.label('noexn')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', a), offset='army')
    fb.op('JFalse', cond=b.call('ent.Army.isInHostileZone', a), offset='army')
    # nearest structure on our land, safe-heal penalties
    fb.op('Null', dst=best)
    fb.op('Mov', dst=bk, src=big)
    fb.op('Mov', dst=k, src=zi)
    b.loop_head('st')
    fb.op('JSGte', a=k, b=sn, offset='stdone')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', structs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=s, offset='st')
    z = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=z, offset='st')
    fb.op('JNotEq', a=b.field(z, 'owner'), b=fac, offset='st')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', a, s))
    fb.op('Mul', dst=key, a=d, b=d)
    nf = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=nf)  # ownerless structure: judged for the army's owner
    fb.op('Call4', dst=lvl, fun=unsafe, arg0=s, arg1=a, arg2=t_false, arg3=nf)
    fb.op('JSGt', a=lvl, b=b.const('i32', 1), offset='st')  # overwhelming: never walk into it
    fb.op('JSLte', a=lvl, b=zi, offset='safe')
    fb.op('Add', dst=key, a=key, b=detour2)
    fb.label('safe')
    fb.op('JSGte', a=key, b=bk, offset='st')
    # a winning candidate with no free cell beside it for this army (common._slot_test) would have its order cancelled
    # in Waiting (InvalidMoveSlots): skipped
    sns = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sns, value=False)
    sde = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=sde, src=s)
    _slot_test(fb, b, cx, b.field(a, 'posx'), b.field(a, 'posy'), sde, sns, orders_obj)
    fb.op('JTrue', cond=sns, offset='st')
    fb.op('Mov', dst=bk, src=key)
    fb.op('Mov', dst=bd, src=d)
    fb.op('Mov', dst=best, src=s)
    fb.op('JAlways', offset='st')
    fb.label('stdone')
    fb.op('JNull', reg=best, offset='army')
    # already next to it (a zone border runs close to our village): a Patrol there ends at once and was re-issued
    # every scan. Its supply radius doesn't always cover the spot: Smugglers' 3 pillage armies stood 15-30 from
    # Allon on Devastated Sandnun losing supply (264 -> 230) for 25+ s; Atreides' A_Elite 19 from Ara-dud. So an army
    # there still losing supply is moved straight into the structure's safe position (our zone: no longer stranded,
    # no loop), at most once per STRAND_NEAR_T s
    fb.op('JSGt', a=bd, b=b.const('f64', AT_HOME_R), offset='patrol')
    fb.op('JFalse', cond=b.call('ent.Army.isLosingSupply', a), offset='army')
    _throttle(fb, b, cx, 'strandn', a, STRAND_NEAR_T, 'army')
    gsp = cx.fn('ent.Entity.getSafePosition')
    sp_args = [fb.reg(x.value) for x in cx.code.types[gsp.type.value].definition.args[1:]]
    for r_ in sp_args:
        fb.op('Null', dst=r_)
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=best)
    pt = b.call('ent.Entity.getSafePosition', se, *sp_args)
    fb.op('JNull', reg=pt, offset='army')
    px, py = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=px, src=b.field(pt, 'x'))
    fb.op('Mov', dst=py, src=b.field(pt, 'y'))
    mok = _move_to(fb, b, cx, a, px, py, fac)
    _log_ev(fb, b, cx, helpers, 'strand', [('f', fb.get(fac, 'kind')), ('a', a), ('s', se), ('d', bd), ('ok', mok),
                                           ('near', 'move')])
    fb.op('JAlways', offset='army')
    fb.label('patrol')
    # vanilla checkPatrols order: Patrol(village), prio 0, "Move", no missions
    arr = _new_array(fb, b, cx)
    b.call('hl.types.ArrayObj.push', arr, fb.dyn(a))
    kind = fb.reg(cx.t('logic.ai.AIOrderType'))
    fb.op('MakeEnum', dst=kind, construct=PATROL, args=[best])
    tgt = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=tgt, src=best)
    nulls = []
    for n in (6, 7, 8, 9, 10):  # sa, mm, om, data, onComplete
        r = fb.reg(at[n])
        fb.op('Null', dst=r)
        nulls.append(r)
    res = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('CallN', dst=res, fun=helpers.get('addOrder', add.findex.value),
          args=[orders_obj, kind, zi, arr, tgt, fb.string('Move')] + nulls)
    fb.op('Bool', dst=ok, value=False)
    fb.op('JNull', reg=res, offset='lg')
    fb.op('Bool', dst=ok, value=True)
    fb.label('lg')
    _log_ev(fb, b, cx, helpers, 'strand', [('f', fb.get(fac, 'kind')), ('a', a), ('s', tgt), ('d', bd), ('ok', ok)])
    fb.op('JAlways', offset='army')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def build_patrol_gate(cx, helpers, hsafe, own, pw, new_ids):
    """Patrol gate: vanilla `checkPatrols` walks idle 100% armies to its best border village with no threat check.
    Harkonnen sent 4 armies (247k) to patrol Ara-Al'wan, 25 from the Fremen stack (450k+) pillaging Aeg-waz: they
    walked into it and were ground down (fight balance 0.07 -> 0, 31:30-33:10). The per-border call site (not the
    main-base one) goes through this wrapper: a Patrol is dropped when the hostile power at its village (undiscounted
    threat within SAFE_R, the heal / strand safety measure: armies rest there) exceeds OWN_T x (our armies there +
    the whole patrol group): the group couldn't hold it. A group that would win still reinforces a threatened border.
    Also dropped (why noaf): a remote village (airfield-steer's measure) with no Airfield of ours at it or within
    AF_SPACING while every army of the group is REMOTE_D or more away (not for AF_NONE factions): the walk crosses the
    map; its Airfield goes up first, then the patrol shuttles.
    First, armies already within PATROL_AT of the village leave the group (they are there; at a crater village vanilla
    re-sent the one on the rim every 8-10 s into the unreachable centre); an empty group isn't sent (why there).
    Claimed armies (a live claim above P_IDLE: a campaign muster / approach, a rally walk) leave the group first,
    at both call sites (the main-base one too: patrol-home). Dropped: the armies stay idle where they are (free for rally, hunts, sieges). Logs `patrol` (s, a first army,
    n armies, h, m, why threat / noaf) once per village per 30 s. Fails safe: in a trap, vanilla's order on error."""
    orig = cx.fn('logic.ai.AIOrders.addOrder')
    ids = {orig.findex.value, helpers.get('addOrder')}
    cp = cx.fn('logic.ai.AIMilitary.checkPatrols')
    sites = [op for op in cp.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value in ids]
    if len(sites) != 2:
        raise ValueError(f'patrol-gate: expected 2 addOrder calls in checkPatrols, found {len(sites)}')
    site = sites[1]  # the per-border loop (the first one sends everyone to the main base when no border exists)
    callee = site.df['fun'].value
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Null', dst=res)
    skip = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=skip, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=1, offset='end')
    idx = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=idx, value=1)
    fb.op('JNotEq', a=idx, b=b.const('i32', PATROL), offset='end')
    fb.op('JNull', reg=3, offset='end')
    fb.op('JNull', reg=4, offset='end')
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    # claimed armies (rules/tasks.py: a campaign muster / approach, a rally walk, ...) leave the group: a patrol asks
    # P_IDLE (user 2026-10-24: Smugglers hesitated, couldn't run with their army: checkPatrols re-sent the
    # approaching campaign armies home every 15-30 s)
    pga = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pga, src=b.const('f64', P_IDLE))
    _pick_filter(fb, b, cx, helpers, 3, pga, 'patrol', 'pg_cl')
    fb.label('pg_cl')
    fb.op('JSGt', a=b.field(3, 'length'), b=b.const('i32', 0), offset='pg_some')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='end')
    fb.label('pg_some')
    # Phase-0 forward-staged armies (bkcamp/vleg.py `p0stg`, P0_STAGE_TTL): exclude from vanilla checkPatrols so
    # forward-staged armies stay parked at Base #2 / forward hub instead of being shuttled back East to Base #1
    # (bkcamp, hunt, Defense, Annex, Resupply are unaffected because no P_RALLY claim is held)
    p0gw = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=p0gw, **{'global': cx.global_of('$Game')})
    fb.op('JNull', reg=p0gw, offset='p0s_d')
    p0gi = b.field(p0gw, 'inst')
    fb.op('JNull', reg=p0gi, offset='p0s_d')
    p0gs = b.field(p0gi, 'state')
    fb.op('JNull', reg=p0gs, offset='p0s_d')
    p0t = b.field(p0gs, 'time')
    p0m = _global_map(fb, b, cx, P0_STAGE_MAP)
    p0k = fb.reg(cx.t('i32'))
    p0q = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=p0k, src=b.field(3, 'length'))
    b.loop_head('p0s')
    fb.op('JSLte', a=p0k, b=b.const('i32', 0), offset='p0s_d')
    fb.op('Sub', dst=p0k, a=p0k, b=b.const('i32', 1))
    p0a = b.as_a(b.call('hl.types.ArrayObj.getDyn', 3, p0k), 'ent.Army', 'p0s')
    p0v = b.call('haxe.ds.ObjectMap.get', p0m, fb.dyn(p0a))
    fb.op('JNull', reg=p0v, offset='p0s')
    fb.op('SafeCast', dst=p0q, src=p0v)
    fb.op('Sub', dst=p0q, a=p0t, b=p0q)
    fb.op('JSLt', a=p0q, b=b.const('f64', 0), offset='p0s')
    fb.op('JSGt', a=p0q, b=b.const('f64', P0_STAGE_TTL), offset='p0s')
    b.call('hl.types.ArrayObj.splice', 3, p0k, b.const('i32', 1))
    fb.op('JAlways', offset='p0s')
    fb.label('p0s_d')
    fb.op('JSGt', a=b.field(3, 'length'), b=b.const('i32', 0), offset='p0s_go')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='end')
    fb.label('p0s_go')
    # Active assassination (`ASN_TARGET[fac]` set or `SpyManager.isAssassinating()`): exclude Assassin units
    # (`Assassin_Trait` or kind Assassin / Assassin_Resolution / Assassin_Conquest) from `checkPatrols` so idle
    # pre-trained Assassins stay ready instead of being dragged into patrols.
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(fac)), offset='asn_chk')
    aspm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=aspm, offset='asn_go')
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinating', aspm), offset='asn_go')
    fb.label('asn_chk')
    ak = fb.reg(cx.t('i32'))
    azi = b.const('i32', 0)
    fb.op('Mov', dst=ak, src=b.field(3, 'length'))
    b.loop_head('asn_l')
    fb.op('JSLte', a=ak, b=azi, offset='asn_d')
    fb.op('Sub', dst=ak, a=ak, b=b.const('i32', 1))
    aa = b.as_a(b.call('hl.types.ArrayObj.getDyn', 3, ak), 'ent.Army', 'asn_l')
    _has_trait(fb, b, cx, aa, 'Assassin_Trait', 'asn_rm')
    akd = b.field(aa, 'kind')
    fb.op('JNull', reg=akd, offset='asn_l')
    for nm in ('Assassin', 'Assassin_Resolution', 'Assassin_Conquest'):
        fb.op('JEq', a=b.call('String.__compare', akd, fb.dyn(fb.string(nm))), b=azi, offset='asn_rm')
    fb.op('JAlways', offset='asn_l')
    fb.label('asn_rm')
    b.call('hl.types.ArrayObj.splice', 3, ak, b.const('i32', 1))
    fb.op('JAlways', offset='asn_l')
    fb.label('asn_d')
    fb.op('JSGt', a=b.field(3, 'length'), b=azi, offset='asn_go')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='end')
    fb.label('asn_go')
    # already there: an army within PATROL_AT of the village is patrolling it; it leaves the group (user: Aeg-Al'nin
    # sits in a crater, its centre unreachable; one Atreides army on the rim 56 away got a Patrol there every 8-10 s
    # all match, each a fresh move into the crater). A group left empty isn't sent (log `patrol` why there)
    pk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pk, src=b.field(3, 'length'))
    b.loop_head('pat')
    fb.op('JSLte', a=pk, b=b.const('i32', 0), offset='pat_d')
    fb.op('Sub', dst=pk, a=pk, b=b.const('i32', 1))
    pae = b.as_a(b.call('hl.types.ArrayObj.getDyn', 3, pk), 'ent.Entity', 'pat')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', pae, 4), b=b.const('f64', PATROL_AT), offset='pat')
    b.call('hl.types.ArrayObj.splice', 3, pk, b.const('i32', 1))
    fb.op('JAlways', offset='pat')
    fb.label('pat_d')
    fb.op('JSGt', a=b.field(3, 'length'), b=b.const('i32', 0), offset='pat_go')
    fb.op('Bool', dst=skip, value=True)
    _throttle(fb, b, cx, 'patrol', 4, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'patrol', [('f', fb.get(fac, 'kind')), ('s', 4), ('why', 'there')])
    fb.op('JAlways', offset='end')
    fb.label('pat_go')
    n = b.field(3, 'length')
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset='end')
    h, m, p = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    a0 = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=a0)
    s = b.cast(4, 'ent.Structure')
    why = fb.reg(cx.t('String'))
    fb.op('Mov', dst=why, src=fb.string('threat'))
    # a remote village (airfield-steer's measure) with no Airfield of ours at or near it, the group still REMOTE_D
    # away: no walk across the map (Atreides sent 5 armies from Grim-in to Marmah, 525 over sand, right after its
    # peaceful annex: taken by an Annex on the way, worm-eaten); airfield-steer builds its Airfield first, then the
    # patrol shuttles. Not for factions without Airfields (AF_NONE)
    fkd = b.field(fac, 'kind')
    fb.op('JNull', reg=fkd, offset='pthr')
    for nm in AF_NONE:
        fb.op('JEq', a=b.call('String.__compare', fkd, fb.dyn(fb.string(nm))), b=b.const('i32', 0), offset='pthr')
    fb.op('JNull', reg=s, offset='pthr')
    sz = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=sz, offset='pthr')
    _af_remote(fb, b, cx, s, sz, fac, 'prem', 'pthr', 'pthr')
    fb.label('prem')
    ka = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ka, src=b.const('i32', 0))
    b.loop_head('pnr')
    fb.op('JSGte', a=ka, b=b.field(3, 'length'), offset='pfar')
    pa = b.cast(b.call('hl.types.ArrayObj.getDyn', 3, ka), 'ent.Army')
    fb.op('Incr', dst=ka)
    fb.op('JNull', reg=pa, offset='pnr')
    fb.op('JSLt', a=b.call('ent.Entity.getDistTo', pa, 4), b=b.const('f64', REMOTE_D), offset='pthr')  # near already
    fb.op('JAlways', offset='pnr')
    fb.label('pfar')
    gk = cx.fn('logic.Upgrades.getKind')
    gkn = []
    for t_ in [a.value for a in cx.code.types[gk.type.value].definition.args][2:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        gkn.append(r_)
    ku = fb.reg(cx.code.types[gk.type.value].definition.ret.value)
    airfield = fb.string('Airfield')
    sup = b.field(s, 'upgrades')
    fb.op('JNull', reg=sup, offset='pthr')
    fb.op('CallN', dst=ku, fun=gk.findex.value, args=[sup, airfield] + gkn)
    fb.op('JNotNull', reg=ku, offset='pthr')  # its own Airfield (built or going up)
    fb.op('JTrue', cond=_af_spaced(fb, b, cx, s, 4, fac, airfield, gk, gkn, ku), offset='pthr')  # one nearby
    fb.op('Mov', dst=why, src=fb.string('noaf'))
    fb.op('Mov', dst=h, src=b.const('f64', 0))
    fb.op('Mov', dst=m, src=b.const('f64', 0))
    fb.op('JAlways', offset='pdrop')
    fb.label('pthr')
    rr = b.const('f64', SAFE_R)
    fb.op('Call3', dst=h, fun=hsafe, arg0=fac, arg1=4, arg2=rr)
    fb.op('JSLte', a=h, b=b.const('f64', 0), offset='end')
    na = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=na)
    fb.op('CallN', dst=m, fun=own, args=[fac, 4, rr, na])
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('grp')
    fb.op('JSGte', a=k, b=n, offset='grpd')
    a = b.cast(b.call('hl.types.ArrayObj.getDyn', 3, k), 'ent.Army')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=a, offset='grp')
    fb.op('Mov', dst=a0, src=a)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', a, 4), b=rr, offset='grp')  # already counted in own
    fb.op('Call1', dst=p, fun=pw, arg0=a)
    fb.op('Add', dst=m, a=m, b=p)
    fb.op('JAlways', offset='grp')
    fb.label('grpd')
    fb.op('Mul', dst=p, a=m, b=_ratio(fb, b, OWN_T))
    fb.op('JSLte', a=h, b=p, offset='end')
    fb.label('pdrop')
    fb.op('Bool', dst=skip, value=True)
    _throttle(fb, b, cx, 'patrol', s, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'patrol', [('f', fb.get(fac, 'kind')), ('s', s), ('a', a0), ('n', n), ('h', h),
                                           ('m', m), ('why', why)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('JTrue', cond=skip, offset='ret')
    fb.op('CallN', dst=res, fun=callee, args=list(range(len(args))))
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    # the other call (every idle army home to the main base when no border is scored): claimed armies stay out of it
    # too (Smugglers' 13 / 9 / 2 approaching campaign armies got a Patrol to Tuek every 15-30 s, match 2026-10-24 23:2x)
    site0 = sites[0]
    callee0 = site0.df['fun'].value
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res0 = fb.reg(ft.ret.value)
    fb.op('Null', dst=res0)
    skip0 = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=skip0, value=False)
    g0 = fb.try_()
    # never sent at all (user 2026-10-24: Smugglers' idle armies, 8-15 at a time, walked home to Tuek 7 x in 4 min
    # between raids that took them back out: a commute, not a defense): idle armies on our land stay where they are;
    # `strand` brings armies out of hostile zones to our nearest structure; per-border patrols (the other call) stay
    fb.op('Bool', dst=skip0, value=True)
    hfac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=hfac, offset='h_end')
    _throttle(fb, b, cx, 'patrolh', hfac, 60, 'h_end')
    _log_ev(fb, b, cx, helpers, 'patrol', [('f', fb.get(hfac, 'kind')), ('why', 'home'), ('n', b.field(3, 'length'))])
    fb.label('h_end')
    fb.end_try(g0)
    fb.op('JTrue', cond=skip0, offset='h_ret')
    fb.op('CallN', dst=res0, fun=callee0, args=list(range(len(args))))
    fb.label('h_ret')
    fb.op('Ret', ret=res0)
    w0 = fb.build()
    new_ids.add(w0)
    gate_site(cx, site0, w0, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    return {'patrol-gate': 1, 'patrol-home': 1}
