"""Defense keep: our main base's Defense order outlives the engine's own termination while the base is really under attack.

Engine (decompile, match 153731): `checkOrderTerminations`' closure, case Defense, stops the order `Success` when
`!siege.isUnderSiege && siege.besiegers.length <= 0 && siege.occupier == null`. A ring fight at the base (attackers within 80 shooting
at it and at our armies, no occupation range reached) has none of the three, so every Defense of the base ended 0.1-0.5 s after
its start: Fremen's Tabr went 97 -> 92% under Atreides' strike (g5030-5340) with 19 armies standing idle, the five prio-10
Defenses of that match that lasted ~1 s were these. The user: "when my base is attacked by both factions, i must at least wear them
down and re-recruit units to keep fighting; standing still when my base drops substantially or avoiding combat can bring me to a
loss".

`defense-keep`: every `(AIOrder, ActionEndReason) -> Void` stop call of that closure goes through a wrapper (vanilla first, outside
any trap). It skips a `Success` of a Defense order whose defended entity (`AIOrderType.Defense(e)` parameter 0, matching
`checkOrderTerminations` and `checkStructures`; `AIOrder.getTarget` is the `AIEntityGroup` of enemies to fight, never a Structure) is an
active main base of the order's own faction when `bkstate.own_base_siege` holds for the faction (the base taking damage in the current
fight, or at-war armies at its door that its side does not hold: the predicate of "the base needs its fighting power first", AI-POLICY
"Base siege spending", which also sends the spending to re-recruiting). The order then stays: its armies keep the `ArmyFight` on the
attackers' group it was made with (the engine's own order, prio 10, every idle army), and `checkStructures` makes no second one for a
structure that has an order (no 0.5 s churn).
When the predicate falls (the fight is over, the force left or lost) the next tick stops it `Success` as vanilla. A village's Defense
and a quiet base are untouched. Logs `dkeep2` (f, s, oid) once per order per 10 s. Fails to vanilla's stop on any error."""
from rules.common import *  # noqa: F401,F403
from rules.bkstate import own_base_siege
from rules.vgate import gate_site
from rules.orders import _closure

SUCCESS = 0  # ent.ActionEndReason: Success Fail Cancel Override


def build_defense_keep(cx, helpers, new_ids):
    f = _closure(cx)
    order_t, void_t = cx.t('logic.ai.AIOrder'), cx.t('void')
    funs = {g.findex.value: g for g in cx.code.functions}

    def is_stop(op):
        g = funs.get(op.df['fun'].value) if op.op == 'Call2' else None
        if g is None:
            return False
        d = cx.code.types[g.type.value].definition
        return [a.value for a in d.args][:1] == [order_t] and len(d.args) == 2 and d.ret.value == void_t \
            and cx.code.types[d.args[1].value].definition.name.resolve(cx.code) == 'ent.ActionEndReason'

    sites = [op for op in f.ops if is_stop(op)]
    if not sites:
        raise ValueError('defense-keep: no stop call in the termination closure')
    made = {}
    for op in sites:
        fid = op.df['fun'].value
        if fid not in made:
            made[fid] = _defkeep_wrapper(cx, helpers, new_ids, funs[fid], fid)
        gate_site(cx, op, made[fid], new_ids, 0, ('orders', 'controller', 'owner'))  # rules/vgate.py
    return {'defense-keep': len(sites)}


def _defkeep_wrapper(cx, helpers, new_ids, fn, fid):
    fargs = [a.value for a in cx.code.types[fn.type.value].definition.args]
    fb = FB(cx, fargs, cx.t('void'), fun_type=fn.type.value)
    b = B(fb)
    void = fb.reg(cx.t('void'))
    keep = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=keep, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='orig')
    fb.op('JNull', reg=1, offset='orig')
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=1)
    fb.op('JNotEq', a=ix, b=b.const('i32', SUCCESS), offset='orig')
    ot = b.field(0, 'type')
    fb.op('JNull', reg=ot, offset='orig')
    fb.op('EnumIndex', dst=ix, value=ot)
    fb.op('JNotEq', a=ix, b=b.const('i32', DEFENSE), offset='orig')
    fac = b.call('logic.ai.AIOrder.get_faction', 0)
    fb.op('JNull', reg=fac, offset='orig')
    te = fb.reg(cx.t('ent.Entity'))
    fb.op('EnumField', dst=te, value=ot, construct=DEFENSE, field=0)
    fb.op('JNull', reg=te, offset='orig')
    st = b.as_a(te, 'ent.Structure', 'orig')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', st), offset='orig')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', te), b=fac, offset='orig')
    own_base_siege(fb, b, cx, fac, 'dk_hold')
    fb.op('JAlways', offset='orig')
    fb.label('dk_hold')
    fb.op('Bool', dst=keep, value=True)
    _throttle(fb, b, cx, 'dkeep2', 0, 10, 'orig')
    _log_ev(fb, b, cx, helpers, 'dkeep2', [('f', fb.get(fac, 'kind')), ('s', te), ('oid', fb.get(0, '__uid'))])
    fb.label('orig')
    fb.end_try(guard)
    fb.op('JTrue', cond=keep, offset='ret')
    fb.op('Call2', dst=void, fun=fid, arg0=0, arg1=1)
    fb.label('ret')
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    return w
