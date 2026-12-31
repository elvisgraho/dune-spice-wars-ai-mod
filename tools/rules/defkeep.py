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
active main base of the order's own faction when `bkstate.base_under_pressure` holds for that base (the base taking damage in the current
fight, or at-war armies at its door that its side does not hold: the predicate of "the base needs its fighting power first", AI-POLICY
"Base siege spending", which also sends the spending to re-recruiting). The order then stays: its armies keep the `ArmyFight` on the
attackers' group it was made with (the engine's own order, prio 10, every idle army), and `checkStructures` makes no second one for a
structure that has an order (no 0.5 s churn).
When the predicate falls (the fight is over, the force left or lost) the next tick stops it `Success` as vanilla. A village's Defense
and a quiet base are untouched. Logs `dkeep2` (f, s, oid) once per order per 10 s. Fails to vanilla's stop on any error."""
from rules.common import *  # noqa: F401,F403
from rules.bkstate import base_under_pressure
from rules.vgate import gate_site
from rules.orders import _closure, _order_stop_check

SUCCESS = 0  # ent.ActionEndReason: Success Fail Cancel Override
MB_ATTACK_HP = 0.95         # Main Base lifeRatio below which it is considered actively damaged / under attack
ZOMBIE_DEF_MAX_U = 3        # Defense(MainBase) in Action with <= this many units may be a stuck zombie order
ZOMBIE_DEF_MIN_ARMIES = 6   # faction must have >= this many live non-harvester combat armies (and > 2 * order units)
ZOMBIE_DEF_HOLD_T = 10.0    # s: order must remain tiny in Action this long before rally cancels it (no fresh-order cancel)
ZOMBIE_DEF_COOL = 20.0      # s: minimum cooldown per Main Base between zombie Defense cancellations (no cancel loop)


def active_mb_attacked(fb, b, cx, st, yes, no):
    """Jump to `yes` when `st` (ent.Structure) is an active Main Base that is actively under attack
    (`siege.isUnderAttack()`) or damaged (`lifeRatio < MB_ATTACK_HP`); else jump to `no`."""
    fb.op('JNull', reg=st, offset=no)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', st), offset=no)
    me = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=me, src=st)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', me), b=b.const('f64', MB_ATTACK_HP), offset=yes)
    sg = b.field(st, 'siege')
    fb.op('JNull', reg=sg, offset=no)
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.isUnderAttack', sg), offset=yes)
    fb.op('JAlways', offset=no)


def is_zombie_mb_defense(fb, b, cx, fac, order, st, yes, no):
    """Jump to `yes` when `order` is a tiny zombie `Defense` in Action (`ph >= ACTION`, `1..ZOMBIE_DEF_MAX_U` units)
    on an active Main Base `st` that is actively under attack/damaged while `fac` has significantly more live
    non-harvester combat armies (`>= ZOMBIE_DEF_MIN_ARMIES` and `> 2 * units.length`); else jump to `no`."""
    u = _uid('zmb')
    fb.op('JNull', reg=order, offset=no)
    fb.op('JNull', reg=fac, offset=no)
    fb.op('JSLt', a=b.field(order, 'phase'), b=b.const('i32', ACTION), offset=no)
    ou = b.field(order, 'units')
    fb.op('JNull', reg=ou, offset=no)
    on = b.field(ou, 'length')
    fb.op('JSLte', a=on, b=b.const('i32', 0), offset=no)
    fb.op('JSGt', a=on, b=b.const('i32', ZOMBIE_DEF_MAX_U), offset=no)
    active_mb_attacked(fb, b, cx, st, u + 'att', no)
    fb.label(u + 'att')
    armies, mlen = _my_armies(fb, b, fac, no)
    k, tot, dbl = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=tot, src=b.const('i32', 0))
    a = _army_loop(fb, b, armies, mlen, k, u + 'al', u + 'ad')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u + 'al')
    fb.op('Incr', dst=tot)
    fb.op('JAlways', offset=u + 'al')
    fb.label(u + 'ad')
    fb.op('JSLt', a=tot, b=b.const('i32', ZOMBIE_DEF_MIN_ARMIES), offset=no)
    fb.op('Add', dst=dbl, a=on, b=on)
    fb.op('JSGte', a=dbl, b=tot, offset=no)
    fb.op('JAlways', offset=yes)


def build_defense_keep(cx, helpers, new_ids):
    f = _closure(cx)
    funs = {g.findex.value: g for g in cx.code.functions}
    is_stop = _order_stop_check(cx, funs)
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
    base_under_pressure(fb, b, cx, helpers, fac, te, 'dk_hold', 'orig')
    fb.label('dk_hold')
    is_zombie_mb_defense(fb, b, cx, fac, 0, st, 'orig', 'dk_keep')
    fb.label('dk_keep')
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
