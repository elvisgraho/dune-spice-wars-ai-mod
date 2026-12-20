"""Peaceful annex gate on vanilla's own use (Atreides' PeacefullyAnnex; AI-POLICY "Peaceful annex").

Why: vanilla `ResourceManager.checkPeacefulAnnexation` spends 50 Influence + the full Annex cost from the first refinery
on, on villages within 3 zones, including those bordering our main base that an idle army takes for free (user: "don't
waste peaceful annex early game or on villages that literally touch base"). Our own fallback (siege.py launch gate
step 4) already waited for PANNEX_MIN_VILLAGES; vanilla's path bypassed it.

`pannex-gate`: the single `AbilityManager.canUseAbilityOn` call in checkPeacefulAnnexation goes through a wrapper
(vanilla first): id `PeacefullyAnnex` with `args.struct` failing `_pannex_ok` (villages, Influence, zone hops from our
main base) -> false, so vanilla tries the next candidate or nothing. Logs `pagate` (throttled per village, 60 s).

`pannex-start`: the single `useAbilityOn` call in checkPeacefulAnnexation (the start vanilla makes, whoever the faction)
goes through a wrapper that runs vanilla first and logs `pstart` (f, tgt, au / inf = stocks before, cost = Authority and
ic = Influence the start took, days = PA_DAYS) when a stock dropped. The cost is paid at once (`Structure.capture`, paid
at start), so no later spend is pending: every rule that reads the live Authority already counts it; what it lacked was
a row (choamcouncil 011037: Atreides' Authority 222 -> 28 at g1847, the Marnit annex, ours at g1997, no row)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site
from rules.annex.eligibility import emit_peace_block
from rules.pannexpolicy import _pannex_ok


def build_pannex_gate(cx, helpers, new_ids):
    orig = cx.fn('logic.faction.AbilityManager.canUseAbilityOn')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if len(args) != 5 or ft.ret.value != cx.t('bool') or args[1] != cx.t('String'):
        raise ValueError('pannex-gate: canUseAbilityOn(mgr, id, args, ?, ?) -> Bool expected')
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=res, fun=orig.findex.value, args=[0, 1, 2, 3, 4])  # vanilla, outside any trap
    guard = fb.try_()
    fb.op('JFalse', cond=res, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('PeacefullyAnnex'))), b=b.const('i32', 0),
          offset='end')
    fac = b.field(0, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    s = b.cast(fb.get(2, 'struct'), 'ent.Structure')
    fb.op('JNull', reg=s, offset='end')
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=s)
    emit_peace_block(fb, b, cx, se, 'no', check_owner=False)  # vanilla already ran; block known traits before budget gate
    _pannex_ok(fb, b, cx, fac, se, 'no')
    fb.op('JAlways', offset='end')
    fb.label('no')
    fb.op('Bool', dst=res, value=False)  # too early / next to our base / Influence reserve: armies take it
    _throttle(fb, b, cx, 'pagate', se, 60, 'end')
    _log_ev(fb, b, cx, helpers, 'pagate', [('f', fb.get(fac, 'kind')), ('tgt', se)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    caller = cx.fn('logic.ai.ResourceManager.checkPeacefulAnnexation')
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'pannex-gate: expected 1 canUseAbilityOn call in checkPeacefulAnnexation, found {len(sites)}')
    for op in sites:
        gate_site(cx, op, w, new_ids, 0, ('owner',))  # rules/vgate.py
    return {'pannex-gate': len(sites), 'pannex-start': _build_start_row(cx, helpers, new_ids)}


def _build_start_row(cx, helpers, new_ids):
    from rules.hegfinish import PA_DAYS  # lazy: hegfinish star-imports this chain
    orig = cx.fn('logic.faction.AbilityManager.useAbilityOn')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    if len(args) != 5 or args[1] != cx.t('String'):
        raise ValueError('pannex-start: useAbilityOn(mgr, id, args, ?, ?) expected')
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    f64 = cx.t('f64')
    au0, inf0, au1, inf1 = (fb.reg(f64) for _ in range(4))
    for r in (au0, inf0):
        fb.op('Mov', dst=r, src=b.const('f64', 0))  # a failed read leaves 0: nothing dropped, no row
    guard = fb.try_()
    fac = b.field(0, 'owner')
    fb.op('JNull', reg=fac, offset='e1')
    fb.op('Mov', dst=au0, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('Mov', dst=inf0, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    fb.label('e1')
    fb.end_try(guard)
    res = fb.reg(ft.ret.value)
    fb.op('CallN', dst=res, fun=orig.findex.value, args=[0, 1, 2, 3, 4])  # vanilla, outside any trap
    g2 = fb.try_()
    fb.op('JSLte', a=au0, b=b.const('f64', 0), offset='e2')
    fb.op('JNull', reg=2, offset='e2')
    f2 = b.field(0, 'owner')
    fb.op('JNull', reg=f2, offset='e2')
    s = b.cast(fb.get(2, 'struct'), 'ent.Structure')
    fb.op('JNull', reg=s, offset='e2')
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=s)
    fb.op('Mov', dst=au1, src=b.call('ent.Faction.getResource', f2, b.const('i32', RES_AUTHORITY)))
    fb.op('Mov', dst=inf1, src=b.call('ent.Faction.getResource', f2, b.const('i32', RES_INFLUENCE)))
    cost, ic, pdays = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    fb.op('Sub', dst=cost, a=au0, b=au1)
    fb.op('Sub', dst=ic, a=inf0, b=inf1)
    tot = fb.reg(f64)
    fb.op('Add', dst=tot, a=cost, b=ic)
    fb.op('JSLte', a=tot, b=b.const('f64', 0), offset='e2')  # nothing paid: the use failed
    fb.op('Mov', dst=pdays, src=b.const('f64', PA_DAYS))
    _log_ev(fb, b, cx, helpers, 'pstart', [('f', fb.get(f2, 'kind')), ('tgt', se), ('au', au0), ('inf', inf0),
                                           ('cost', cost), ('ic', ic), ('days', pdays)])
    fb.label('e2')
    fb.end_try(g2)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    caller = cx.fn('logic.ai.ResourceManager.checkPeacefulAnnexation')
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'pannex-start: expected 1 useAbilityOn call in checkPeacefulAnnexation, found {len(sites)}')
    for op in sites:
        op.df['fun'].value = w
    return len(sites)
