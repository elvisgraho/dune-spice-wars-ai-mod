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
Success), while armies that leave lose it. Waiting costs `left` idle seconds; releasing them costs the gauge (progress x the
action's length CAP_DAYS_OWNED x CAP_DAY) plus the walk to the nearest village that is not ours, not at Peace with us and not under
Cease Fire, there and back (distance / CONTEST_SPD). Wait (`gauge`) unless `left` exceeds that sum: then the cancel runs (`pivot`),
the armies are free and the planner (annex scoring drops untargetable structures: `untgt`) picks the best other target; no second
owner is created here. No such village: wait (`noalt`). A recast while waiting raises `left` and the next closure pass re-reads.
Fails safe: the vanilla cancel on any error.
Row `cfire`: f, oid, sa, tgt, op (the trait), left s, ph, pr% (the occupation progress, Action only), walk s (one way, Action
only), choice (wait: cancel skipped; drop: vanilla cancel runs), why (short / long / gauge / pivot / noalt), once per order per CF_LOG_T s.
UNVERIFIED live: what the order's Action does to a blocked target while kept (it may end itself Fail); that the planner pivots."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.opzone import _op_left
from rules.orders import _closure
from rules.vgate import gate_site

CF_SITE = 6   # the closure's cancel call "target can't be attacked": the index counts EVERY (AIOrder, ActionEndReason) call
#               of the closure (Success / Fail ones too), so it is the `tcan` w of the live rows: 6 = cba 0 (30 of 30 Liberate
#               rows 2026-12-17), 5 peace, 7 besieged by another. Site 4 is a Basic order's Success call: the wrapper hooked
#               there never saw a Cease Fire cancel (every `cfire` check was inert before this)
CF_TRAIT = 'TCeaseFire'


def build_cfire(cx, helpers, new_ids):
    """Wrapper on the closure's cancel call number CF_SITE (see module doc)."""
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
    ix = fb.reg(cx.t('i32'))
    now, left = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    hid = fb.reg(cx.t('String'))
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
    fb.op('JTrue', cond=b.call('ent.Entity.canBeAttacked', te, fac), offset='orig')  # attackable: another cancel's reason
    own = b.call('ent.Entity.get_owner', te)
    fb.op('JNull', reg=own, offset='cf_np')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtPeace', _state(fb, b, cx), fac, own), offset='orig')  # peace: vanilla's
    fb.label('cf_np')
    z = b.call('ent.Entity.get_zone', te)
    fb.op('Mov', dst=hid, src=fb.string(CF_TRAIT))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('JNull', reg=z, offset='cf_st')
    _has_trait(fb, b, cx, z, CF_TRAIT, 'cf_z')
    fb.label('cf_st')
    _has_trait(fb, b, cx, te, CF_TRAIT, 'cf_t')
    fb.op('JAlways', offset='orig')  # blocked by something else (Devastated, Sanctuary, ...): vanilla's cancel
    fb.label('cf_z')
    _op_left(fb, b, cx, z, hid, now, left)
    fb.op('JAlways', offset='cf_d')
    fb.label('cf_t')
    _op_left(fb, b, cx, te, hid, now, left)
    fb.label('cf_d')
    pr, walk, dmin, dq, need = (fb.reg(cx.t('f64')) for _ in range(5))
    have = fb.reg(cx.t('bool'))
    for r in (pr, walk):
        fb.op('Mov', dst=r, src=b.const('f64', 0))
    fields = [('f', fb.get(fac, 'kind')), ('oid', fb.get(0, '__uid')), ('sa', sa), ('tgt', te), ('op', CF_TRAIT),
              ('left', left), ('ph', fb.dyn(b.field(0, 'phase'))), ('pr%', pr), ('walk', walk)]

    def verdict(choice, why):
        _throttle(fb, b, cx, 'cfirel', 0, CF_LOG_T, 'orig')
        _log_ev(fb, b, cx, helpers, 'cfire', fields + [('choice', choice), ('why', why)])
        fb.op('JAlways', offset='orig')

    fb.op('JEq', a=b.field(0, 'phase'), b=b.const('i32', ACTION), offset='cf_act')
    # on the march or regrouping nothing is at risk: a short tail is waited out, a longer block frees the armies
    fb.op('JSGt', a=left, b=b.const('f64', CF_WAIT_T), offset='cf_long')
    fb.op('Bool', dst=keep, value=True)
    verdict('wait', 'short')
    fb.label('cf_long')
    verdict('drop', 'long')
    # in Action the armies stand at the village and the occupation gauge pauses and keeps its progress under the block (live 091121
    # g3240-3300: `pr` 43 flat for 60 s, then 51 -> 85 -> Success), while one that walks away decays. Waiting costs `left` idle
    # seconds; releasing the armies to another village costs the gauge (progress x the action's length) and the walk there and back
    # (the planner picks the target after the cancel; the walk is to the nearest village that is neither ours, at Peace with us nor
    # under Cease Fire). Wait unless the block outlasts that
    fb.label('cf_act')
    st = b.as_a(te, 'ent.Structure', 'cf_pr')
    sg = b.field(st, 'siege')
    fb.op('JNull', reg=sg, offset='cf_pr')
    fb.op('Mov', dst=pr, src=b.call('ent.comp.SiegeComponent.getOccupationActionProgress', sg))
    fb.label('cf_pr')
    fb.op('Bool', dst=have, value=False)
    fb.op('Mov', dst=dmin, src=b.const('f64', 0))  # read only once `have` is set; written here so every path has it (bcheck)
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
    fb.op('JEq', a=ve, b=te, offset='cf_vl')
    wo = b.call('ent.Entity.get_owner', ve)
    fb.op('JEq', a=wo, b=fac, offset='cf_vl')
    fb.op('JNull', reg=wo, offset='cf_vp')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtPeace', _state(fb, b, cx), fac, wo), offset='cf_vl')
    fb.label('cf_vp')
    wz = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=wz, offset='cf_vs')
    _has_trait(fb, b, cx, wz, CF_TRAIT, 'cf_vl')
    fb.label('cf_vs')
    _has_trait(fb, b, cx, ve, CF_TRAIT, 'cf_vl')
    fb.op('Mov', dst=dq, src=b.call('ent.Entity.getDistTo', te, ve))
    fb.op('JFalse', cond=have, offset='cf_vn')
    fb.op('JSGte', a=dq, b=dmin, offset='cf_vl')
    fb.label('cf_vn')
    fb.op('Mov', dst=dmin, src=dq)
    fb.op('Bool', dst=have, value=True)
    fb.op('JAlways', offset='cf_vl')
    fb.label('cf_av')
    fb.op('Bool', dst=keep, value=True)
    fb.op('JFalse', cond=have, offset='cf_noalt')
    fb.op('SDiv', dst=walk, a=dmin, b=b.const('f64', CONTEST_SPD))
    fb.op('Mul', dst=need, a=pr, b=b.const('f64', CAP_DAYS_OWNED * CAP_DAY))
    fb.op('Add', dst=need, a=need, b=walk)
    fb.op('Add', dst=need, a=need, b=walk)
    fb.op('JSGt', a=left, b=need, offset='cf_pivot')
    verdict('wait', 'gauge')
    fb.label('cf_noalt')
    verdict('wait', 'noalt')
    fb.label('cf_pivot')
    fb.op('Bool', dst=keep, value=False)
    verdict('drop', 'pivot')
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
