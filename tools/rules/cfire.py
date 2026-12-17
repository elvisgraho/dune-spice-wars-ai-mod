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
owner, the owners are not at Peace, and the target's zone (or the structure) carries TCeaseFire whose application ends within
CF_WAIT_T s (opzone `_op_left`: the longest application's end - now; no end known reads OPZ_OP_T, a full block). Longer
blocks: vanilla's cancel runs, the armies are free and the planner (annex scoring drops untargetable structures: `untgt`)
picks the best other target; no second owner is created here. A recast while waiting raises `left` past CF_WAIT_T and the next
closure pass cancels. Fails safe: the vanilla cancel on any error.
Row `cfire`: f, oid, sa, tgt, op (the trait), left s, ph, choice (wait: cancel skipped; drop: vanilla cancel runs), why
(short: left <= CF_WAIT_T; long), once per order per CF_LOG_T s.
UNVERIFIED live: what the order's Action does to a blocked target while kept (it may end itself Fail)."""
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
    fields = [('f', fb.get(fac, 'kind')), ('oid', fb.get(0, '__uid')), ('sa', sa), ('tgt', te), ('op', CF_TRAIT),
              ('left', left), ('ph', fb.dyn(b.field(0, 'phase')))]
    # in Action the armies stand at the village with the gauge kept: a full block is cheaper than the 198+ s siege again (134810 g3730:
    # Smugglers' Liberate of Aldalus, 245 s in Action, dropped `long` at left 89 of a fresh 90 s cast)
    wt = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=wt, src=b.const('f64', CF_WAIT_T))
    fb.op('JNotEq', a=b.field(0, 'phase'), b=b.const('i32', ACTION), offset='cf_thr')
    fb.op('Mov', dst=wt, src=b.const('f64', CF_WAIT_ACT))
    fb.label('cf_thr')
    fb.op('JSGt', a=left, b=wt, offset='cf_drop')
    fb.op('Bool', dst=keep, value=True)
    _throttle(fb, b, cx, 'cfirel', 0, CF_LOG_T, 'orig')
    _log_ev(fb, b, cx, helpers, 'cfire', fields + [('choice', 'wait'), ('why', 'short')])
    fb.op('JAlways', offset='orig')
    fb.label('cf_drop')
    _throttle(fb, b, cx, 'cfirel', 0, CF_LOG_T, 'orig')
    _log_ev(fb, b, cx, helpers, 'cfire', fields + [('choice', 'drop'), ('why', 'long')])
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
