"""Cease Fire reaction (`cfire`): a siege order whose target went untargetable under Cease Fire waits the block out when it
is short, else vanilla's cancel releases the armies.

Why: Cease Fire (Atreides only, data `mission` MCeaseFire -> ability CeaseFire, 3 days = 90 s, zone trait `TCeaseFire`,
attribute NoFight) makes every structure in the zone fail Entity.canBeAttacked. checkOrderTerminations' closure then cancels
every siege order on it at once (the cancel site `tcan` calls w 6), whatever the phase or how long the siege ran: in 7 of 7
logged casts on a target of a running order (2026-12-16 logs: Fremen / Smugglers Liberate, one Fremen Annex 194 s old in
Action) the order ended `Cancel` in the cast's second. A siege standing in range keeps its capture gauge (it pauses under the
block) while one that walks away decays; the armies come back with a new order a minute later (march, regroup, Waiting
again).

Rule: wrapper on that one cancel call (site CF_SITE of the closure's cancel calls, after term-cancel's wrapper). The cancel is
skipped, the order kept, when the order is a siege order cancelled with reason Cancel, the target is not attackable by the
owner, the owners are not at Peace, and the target's zone (or the structure) carries TCeaseFire. `left` = opzone `_op_left` (the
longest application's end - now; no end known reads OPZ_OP_T, a full block). Not in Action (marching, regrouping): nothing is
kept at the village, a tail of at most CF_WAIT_T s is waited out (`short`), a longer block lets vanilla's cancel run (`long`).
In Action the gauge pauses under the block and keeps its progress (live 20261218-091121 g3240-3300: `pr` 43 flat 60 s, then
Success), while armies that leave lose it. The choice is the time to the next capture. Staying = `left` + the gauge's remainder ((1 - progress) x CAP_DAYS_OWNED x CAP_DAY);
leaving = the best alternative's finish = the walk (distance / CONTEST_SPD) + its own capture length (neutral CAP_DAYS_NEUTRAL, owned
CAP_DAYS_OWNED), the kept gauge lost and not come back to. Only a village our armies could take is an alternative: not ours, not at
Peace with us, not under Cease Fire, and its forecast over the Annex window (rules/siege.py, 1d) at SIEGE_FC_ENTER or better (20261218-125938
g7460: Fremen at Lardah `pr` 30, `left` 85; the nearest village O-waz stood at fc 0.96 and the launch gate refuses it, so the old
nearest-village walk priced a pivot nothing would take). Wait (`gauge`) unless staying takes longer than the alternative: then the cancel
runs (`pivot`), the armies are free and the planner picks the target; no second owner is created here. No such village: wait (`noalt`).
Refines aac24b5 (fixed full block -> gauge at risk vs walk): that compared `left` with progress x length + the walk TWICE (a return to the
gauge nobody makes) and priced any village; same shape, the alternative is now a capture the gate lets go and the walk counts once. Log
`stay` / `alt` (s) are the two finishes. A recast while waiting raises `left` and the next closure pass re-reads.
Fails safe: the vanilla cancel on any error.
The decision is ONE function, `aimod_cfdec` (`build_cfdec`), read by two callers: the order wrapper above (src `order`) and the campaign's
foothold capture (src `camp`, `aimod_cfocc`, muster.py after `footsg`). The foothold siege is `bkcamp` ArmySiege + `startOccupationAction`, not
an AIOrder, so the wrapper never saw it (killplan 20261218-100309, Fremen on Arn-Al'nit g2780-3020: two casts at `pr` 66 / 73, 15 armies idle,
0 `cfire` rows). Engine (AI-POLICY 246, REVERSING `Occupation contest`): `SiegeComponent.updateOccupation` adds progress only while the
village lacks attribute 626 and is not contested, and the progress falls (a whole gauge in one day, 30 s) only while NO army of ours is within
`Siege_Occupation_Distance` (20) of it. So under a waited block one army in range keeps the whole gauge: `aimod_cfocc` returns 1 and the muster
leaves every army beyond the CF_KEEP_N nearest (`aimod_cfspare`) unclaimed and unsent: vanilla's planner may use it (another village,
Resupply) and the muster claims it again once the block lifts. A drop
verdict (`long` / `pivot`) ends the pick as `footalt` does (maps `bcfan`, `bcffv`) so every army is free and the next pick is another village.
Row `cfire`: f, src (order / camp), oid (order uid, null for camp), tgt, op (the trait), left s, ph (the order's phase, 0 for camp), pr% (the
occupation progress, Action only), walk s (one way, Action only), choice (wait: cancel skipped / the stack keeps its gauge; drop: vanilla cancel
runs / the pick ends), why (short / long / gauge / pivot / noalt), once per target per CF_LOG_T s.
UNVERIFIED live: what the order's Action does to a blocked target while kept (it may end itself Fail); that the planner pivots."""
from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.opzone import _op_left
from rules.orders import _closure
from rules.siegeforecast import siege_window, SIEGE_FC_ENTER
from rules.vgate import gate_site

CF_SITE = 6   # the closure's cancel call "target can't be attacked": the index counts EVERY (AIOrder, ActionEndReason) call
#               of the closure (Success / Fail ones too), so it is the `tcan` w of the live rows: 6 = cba 0 (30 of 30 Liberate
#               rows 2026-12-17), 5 peace, 7 besieged by another. Site 4 is a Basic order's Success call: the wrapper hooked
#               there never saw a Cease Fire cancel (every `cfire` check was inert before this)
CF_TRAIT = 'TCeaseFire'


V_SHORT, V_GAUGE, V_NOALT, V_LONG, V_PIVOT = 1, 2, 3, 4, 5  # `aimod_cfdec` verdicts (0: not blocked by Cease Fire); 1-3 wait, 4-5 drop


def build_cfdec(cx, helpers):
    """aimod_cfdec(fac, te, act, src, oid, ph) -> i32: the ONE Cease Fire decision, read by the order wrapper (`build_cfire`, src
    `order`) and by the campaign's foothold capture (`aimod_cfocc`, src `camp`). `te` is the siege's target, `act` = the occupation
    gauge is ours and running (an order in Action; the campaign's village with our occupation action). 0 = `te` is not blocked by a
    Cease Fire we are at war with (the caller does what it always did); 1 `short` / 2 `gauge` / 3 `noalt` = wait; 4 `long` /
    5 `pivot` = drop (the armies are freed and the planner picks another target). Logs the `cfire` row (see the module doc;
    `src`, `oid` the order's uid or null, `ph` the order's phase or 0) once per target per CF_LOG_T s. Fails safe: 0 on any error."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('bool'), cx.t('String'), cx.t('dyn'), cx.t('i32')], cx.t('i32'))
    b = B(fb)
    res = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=res, src=b.const('i32', 0))
    now, left = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    hid = fb.reg(cx.t('String'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JTrue', cond=b.call('ent.Entity.canBeAttacked', 1, 0), offset='end')  # attackable: another cancel's reason
    own = b.call('ent.Entity.get_owner', 1)
    fb.op('JNull', reg=own, offset='cf_np')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtPeace', _state(fb, b, cx), 0, own), offset='end')  # peace: vanilla's
    fb.label('cf_np')
    z = b.call('ent.Entity.get_zone', 1)
    fb.op('Mov', dst=hid, src=fb.string(CF_TRAIT))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('JNull', reg=z, offset='cf_st')
    _has_trait(fb, b, cx, z, CF_TRAIT, 'cf_z')
    fb.label('cf_st')
    _has_trait(fb, b, cx, 1, CF_TRAIT, 'cf_t')
    fb.op('JAlways', offset='end')  # blocked by something else (Devastated, Sanctuary, ...): vanilla's cancel
    fb.label('cf_z')
    _op_left(fb, b, cx, z, hid, now, left)
    fb.op('JAlways', offset='cf_d')
    fb.label('cf_t')
    _op_left(fb, b, cx, 1, hid, now, left)
    fb.label('cf_d')
    pr, walk, altt, dq, ct, stay, galt, fcv = (fb.reg(cx.t('f64')) for _ in range(8))
    have = fb.reg(cx.t('bool'))
    for r in (pr, walk, stay, altt):
        fb.op('Mov', dst=r, src=b.const('f64', 0))
    fields = [('f', fb.get(0, 'kind')), ('src', 3), ('oid', 4), ('tgt', 1), ('op', CF_TRAIT),
              ('left', left), ('ph', fb.dyn(5)), ('pr%', pr), ('walk', walk), ('stay', stay), ('alt', altt)]

    def verdict(code, choice, why):
        fb.op('Mov', dst=res, src=b.const('i32', code))
        _throttle(fb, b, cx, 'cfirel', 1, CF_LOG_T, 'end')
        _log_ev(fb, b, cx, helpers, 'cfire', fields + [('choice', choice), ('why', why)])
        fb.op('JAlways', offset='end')

    fb.op('JTrue', cond=2, offset='cf_act')
    # on the march or regrouping nothing is at risk: a short tail is waited out, a longer block frees the armies
    fb.op('JSGt', a=left, b=b.const('f64', CF_WAIT_T), offset='cf_long')
    verdict(V_SHORT, 'wait', 'short')
    fb.label('cf_long')
    verdict(V_LONG, 'drop', 'long')
    # in Action the armies stand at the village and the occupation gauge pauses and keeps its progress under the block (live 091121
    # g3240-3300: `pr` 43 flat for 60 s, then 51 -> 85 -> Success), while one that walks away decays. Waiting costs `left` idle
    # seconds; releasing the armies to another village costs the gauge (progress x the action's length) and the walk there and back
    # (the planner picks the target after the cancel; the walk is to the nearest village that is neither ours, at Peace with us nor
    # under Cease Fire). Wait unless the block outlasts that
    fb.label('cf_act')
    st = b.as_a(1, 'ent.Structure', 'cf_pr')
    sg = b.field(st, 'siege')
    fb.op('JNull', reg=sg, offset='cf_pr')
    fb.op('Mov', dst=pr, src=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', sg))
    fb.label('cf_pr')
    fb.op('Bool', dst=have, value=False)
    fb.op('Mov', dst=altt, src=b.const('f64', 0))  # read only once `have` is set; written here so every path has it (bcheck)
    fcw, fct, fcn = fb.reg(cx.t('f64')), fb.reg(cx.t('bool')), fb.reg(cx.t('hl.types.ArrayObj')),
    fb.op('Mov', dst=fcw, src=b.const('f64', siege_window('Annex')))
    fb.op('Bool', dst=fct, value=True)
    fb.op('Null', dst=fcn)
    vl = b.field(_state(fb, b, cx), 'villages')
    fb.op('JNull', reg=vl, offset='cf_av')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    ve = fb.reg(cx.t('ent.Entity'))
    b.loop_head('cf_vl')
    fb.op('JSGte', a=k, b=b.field(vl, 'length'), offset='cf_av')
    w = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=w, offset='cf_vl')
    fb.op('Mov', dst=ve, src=w)
    fb.op('JEq', a=ve, b=1, offset='cf_vl')
    wo = b.call('ent.Entity.get_owner', ve)
    fb.op('JEq', a=wo, b=0, offset='cf_vl')
    fb.op('Mov', dst=galt, src=b.const('f64', CAP_DAYS_OWNED * CAP_DAY))  # the alternative's own capture length: a neutral village is short
    fb.op('JNotNull', reg=wo, offset='cf_vh')
    fb.op('Mov', dst=galt, src=b.const('f64', CAP_DAYS_NEUTRAL * CAP_DAY))
    fb.op('JAlways', offset='cf_vp')
    fb.label('cf_vh')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtPeace', _state(fb, b, cx), 0, wo), offset='cf_vl')
    fb.label('cf_vp')
    wz = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=wz, offset='cf_vs')
    _has_trait(fb, b, cx, wz, CF_TRAIT, 'cf_vl')
    fb.label('cf_vs')
    _has_trait(fb, b, cx, ve, CF_TRAIT, 'cf_vl')
    # the alternative's finish: the walk from the siege's village + its own capture. Only a village our armies could take
    # counts (the launch gate's forecast over the same window: rules/siege.py 1d, SIEGE_FC_ENTER), judged only for one that beats
    # the best so far; 20261218-125938 g7460: the nearest village, O-waz, stood at fc 0.96 and no gate lets an order go there
    fb.op('Mov', dst=dq, src=b.call('ent.Entity.getDistTo', 1, ve))
    fb.op('SDiv', dst=ct, a=dq, b=b.const('f64', CONTEST_SPD))
    fb.op('Add', dst=ct, a=ct, b=galt)
    fb.op('JFalse', cond=have, offset='cf_vn')
    fb.op('JSGte', a=ct, b=altt, offset='cf_vl')
    fb.label('cf_vn')
    fb.op('CallN', dst=fcv, fun=helpers['forecast'], args=[0, ve, fcw, fct, fcn])
    fb.op('JSLt', a=fcv, b=_ratio(fb, b, SIEGE_FC_ENTER), offset='cf_vl')
    fb.op('Mov', dst=altt, src=ct)
    fb.op('SDiv', dst=walk, a=dq, b=b.const('f64', CONTEST_SPD))
    fb.op('Bool', dst=have, value=True)
    fb.op('JAlways', offset='cf_vl')
    fb.label('cf_av')
    fb.op('JFalse', cond=have, offset='cf_noalt')
    # the time to the next capture: staying = the block's rest + what the gauge still lacks; leaving = the alternative's finish
    # (the kept gauge is lost, the armies do not come back to it). The gauge in hand is worth `pr` x the action's length
    fb.op('Sub', dst=stay, a=b.const('f64', 1), b=pr)
    fb.op('Mul', dst=stay, a=stay, b=b.const('f64', CAP_DAYS_OWNED * CAP_DAY))
    fb.op('Add', dst=stay, a=stay, b=left)
    fb.op('JSGt', a=stay, b=altt, offset='cf_pivot')
    verdict(V_GAUGE, 'wait', 'gauge')
    fb.label('cf_noalt')
    verdict(V_NOALT, 'wait', 'noalt')
    fb.label('cf_pivot')
    verdict(V_PIVOT, 'drop', 'pivot')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_cfocc(cx, helpers):
    """aimod_cfocc(fac, v) -> i32: the campaign's foothold capture of village `v` under a Cease Fire, once per pass (muster.py, after
    `footsg`). The capture is `bkcamp` ArmySiege + `startOccupationAction`, not an AIOrder, so the order wrapper never saw it
    (killplan 20261218-100309: Fremen on Arn-Al'nit, 15 armies idle `ni` 13-15 for ~350 s under two casts, 0 `cfire` rows). The decision
    is `aimod_cfdec`'s, `act` = our own occupation action runs on `v`. 0: no block, nothing changes; 1: waited (`short` / `gauge` /
    `noalt`): the pass leaves every army beyond the CF_KEEP_N nearest unclaimed (`aimod_cfspare`) so vanilla's planner may use it
    (another village, Resupply) while the gauge stays paused; the muster claims them again once the block lifts; 2: dropped (`long` /
    `pivot`): the pick (`bcfan`, the village claim `bcffv`) ends as `footalt` ends it and every claim lapses, the next pick is another
    village. Fails safe: 0."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity')], cx.t('i32'))
    b = B(fb)
    res = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=res, src=b.const('i32', 0))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    act = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=act, value=False)
    st = b.as_a(1, 'ent.Structure', 'co_c')
    sg = b.field(st, 'siege')
    fb.op('JNull', reg=sg, offset='co_c')
    fb.op('JNull', reg=b.field(sg, 'occupationAction'), offset='co_c')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=0, offset='co_c')
    fb.op('Bool', dst=act, value=True)
    fb.label('co_c')
    nd = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=nd)
    v = fb.reg(cx.t('i32'))
    fb.op('CallN', dst=v, fun=helpers['cfdec'], args=[0, 1, act, fb.string('camp'), nd, b.const('i32', 0)])
    fb.op('JEq', a=v, b=b.const('i32', 0), offset='end')
    fb.op('JSGt', a=v, b=b.const('i32', V_NOALT), offset='co_drop')
    fb.op('Mov', dst=res, src=b.const('i32', 1))
    fb.op('JAlways', offset='end')
    fb.label('co_drop')
    fb.op('Mov', dst=res, src=b.const('i32', 2))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(0))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.FOOT_CLAIM), fb.dyn(1))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_cfspare(cx, helpers):
    """aimod_cfspare(fac, army, v) -> bool: true when `army` is beyond the CF_KEEP_N nearest of our armies to village `v` and one of
    them stands within the occupation range CF_OCC_R (`Siege_Occupation_Distance`), so the gauge keeps its progress without it
    (`SiegeComponent.updateOccupation`: progress falls only with no army of ours in range). False otherwise (also on any error)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    for r in (0, 1, 2):
        fb.op('JNull', reg=r, offset='end')
    da = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=da, src=b.call('ent.Entity.getDistTo', 1, 2))
    near, dmin = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=near, src=b.const('i32', 0))
    fb.op('Mov', dst=dmin, src=b.const('f64', 1 << 30))
    my, mlen = _my_armies(fb, b, 0, 'end')
    j = fb.reg(cx.t('i32'))
    a = _army_loop(fb, b, my, mlen, j, 'cs_l', 'cs_d')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='cs_l')
    dq = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dq, src=b.call('ent.Entity.getDistTo', a, 2))
    fb.op('JSGte', a=dq, b=dmin, offset='cs_m')
    fb.op('Mov', dst=dmin, src=dq)
    fb.label('cs_m')
    fb.op('JSGte', a=dq, b=da, offset='cs_l')
    fb.op('Incr', dst=near)
    fb.op('JAlways', offset='cs_l')
    fb.label('cs_d')
    fb.op('JSLt', a=near, b=b.const('i32', CF_KEEP_N), offset='end')
    fb.op('JSGt', a=dmin, b=b.const('f64', CF_OCC_R), offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_cfire(cx, helpers, new_ids):
    """Wrapper on the closure's cancel call number CF_SITE (see module doc): a siege order cancelled with reason Cancel is kept when
    `aimod_cfdec` (the shared decision) waits."""
    f = _closure(cx)
    order_t, void_t = cx.t('logic.ai.AIOrder'), cx.t('void')
    funs = {g.findex.value: g for g in cx.code.functions}

    def is_cancel(op):
        g = funs.get(op.df['fun'].value) if op.op == 'Call2' else None
        if g is None:
            return False
        d = cx.code.types[g.type.value].definition
        return [a.value for a in d.args][:1] == [order_t] and len(d.args) == 2 and d.ret.value == void_t \
            and cx.code.types[d.args[1].value].definition.name.resolve(cx.code) == 'ent.ActionEndReason'

    sites = [op for op in f.ops if is_cancel(op)]
    if len(sites) <= CF_SITE:
        raise ValueError(f'cfire: expected more than {CF_SITE} cancel calls in the order closure, found {len(sites)}')
    site = sites[CF_SITE]
    fid = site.df['fun'].value
    fn = funs[fid]
    fargs = [a.value for a in cx.code.types[fn.type.value].definition.args]
    fb = FB(cx, fargs, void_t, fun_type=fn.type.value)
    b = B(fb)
    void = fb.reg(void_t)
    keep = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=keep, value=False)
    ix, v = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    act = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=act, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='orig')
    fb.op('JNull', reg=1, offset='orig')
    fb.op('EnumIndex', dst=ix, value=1)
    fb.op('JNotEq', a=ix, b=b.const('i32', CANCEL), offset='orig')
    sa = b.cast(fb.get(0, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset='orig')  # a siege order only
    fac = b.call('logic.ai.AIOrder.get_faction', 0)
    fb.op('JNull', reg=fac, offset='orig')
    te = b.call('logic.ai.AIOrder.getTarget', 0)
    fb.op('JNull', reg=te, offset='orig')
    fb.op('JNotEq', a=b.field(0, 'phase'), b=b.const('i32', ACTION), offset='cf_nact')
    fb.op('Bool', dst=act, value=True)
    fb.label('cf_nact')
    fb.op('CallN', dst=v, fun=helpers['cfdec'], args=[fac, te, act, fb.string('order'), fb.get(0, '__uid'), b.field(0, 'phase')])
    fb.op('JSLt', a=v, b=b.const('i32', V_SHORT), offset='orig')
    fb.op('JSGt', a=v, b=b.const('i32', V_NOALT), offset='orig')
    fb.op('Bool', dst=keep, value=True)
    fb.label('orig')
    fb.end_try(guard)
    fb.op('JTrue', cond=keep, offset='ret')
    fb.op('Call2', dst=void, fun=fid, arg0=0, arg1=1)
    fb.label('ret')
    fb.op('Ret', ret=void)
    w = fb.build()
    gate_site(cx, site, w, new_ids, 0, ('orders', 'controller', 'owner'))  # rules/vgate.py
    new_ids.add(w)
    return {'cfire': 1}
