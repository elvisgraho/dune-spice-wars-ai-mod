"""Army holds and base-kill target reads for the AI rules: the emergency hold record (EMERG_*), the claim tests every
pick and rally reads (_claimed, _rallying, _campaign_owned, _pick_filter), and the faction's own campaign target
(_bk_target, _bk_partner, _bk_split). Split out of common.py (rule size limit)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers


def _bk_partner(fb, b, cx, fac, e, yes):
    """Jump to `yes` when e is fac's coalition partner: fac's own base-kill target (its own victory decision, rules/victory.py,
    level >= 1) is not e, and e is publicly at war with that target and not at war with fac (the same public reading as the
    pair stance, rules/pairs.py `aimod_pstance`; never e's own plan level or target: another AI's private decision). Partners
    (user: the coalition broke its own truces over border villages). A null e is no partner."""
    no = _uid('bkpn')
    bkt = _bk_target(fb, b, cx, fac, no)
    fb.op('JNull', reg=e, offset=no)
    fb.op('JEq', a=e, b=bkt, offset=no)
    fb.op('JEq', a=e, b=fac, offset=no)
    st = _state(fb, b, cx)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, e, bkt), offset=no)
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, e), offset=no)
    fb.op('JAlways', offset=yes)
    fb.label(no)


def _bk_split(fb, b, cx, fac, owner, yes, no):
    """Jump to `yes` when `owner` (a Faction register) is fac's base-kill target (rules/victory.py, fac's own level >= 1)
    and another faction (not fac, not the target) is publicly at war with it: the army is pulled several ways (BK_SPLIT);
    else to `no`. Only the war status is read, never another faction's plan (its private decision). Used by the siege
    sizing (siege.py), the forecast's their side (forecast.py) and the home need (world.aimod_home)."""
    bkt = _bk_target(fb, b, cx, fac, no)
    fb.op('JNull', reg=owner, offset=no)
    fb.op('JNotEq', a=bkt, b=owner, offset=no)
    pst = _state(fb, b, cx)
    pfs = b.cast(fb.get(pst, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=pfs, offset=no)
    pk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pk, src=b.const('i32', 0))
    lp = _uid('bks')
    b.loop_head(lp)
    fb.op('JSGte', a=pk, b=b.field(pfs, 'length'), offset=no)
    pfx = b.cast(b.call('hl.types.ArrayObj.getDyn', pfs, pk), 'ent.Faction')
    fb.op('Incr', dst=pk)
    fb.op('JNull', reg=pfx, offset=lp)
    fb.op('JEq', a=pfx, b=fac, offset=lp)
    fb.op('JEq', a=pfx, b=owner, offset=lp)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', pst, pfx, owner), offset=lp)
    fb.op('JAlways', offset=yes)


EMERG_UNTIL = 'emu'  # army -> game time its emergency owner holds it until (the one record; readers: _emerg_held)
EMERG_BY = 'emb'     # army -> who holds it (EMERG_ROT / EMERG_OPZ)
EMERG_ROT, EMERG_OPZ = 1, 2
EMERG_P = 1000  # the priority an emergency hold reads as in `_claimed` (above every ask, P_MAINBASE 100 included)  # rules/rotate.py base-kill rotation, rules/opzone.py operation-zone exit


def _emerg_set(fb, b, cx, army, owner, span):
    """An emergency owner takes `army` for `span` s (f64 register; `owner` an EMERG_* int): the army's other commanders
    (vanilla micro, _skip_striking rules, strike's march, every claim / pick) leave it alone until then or `_emerg_clear`.
    One record for every owner: a hold written again replaces the earlier one."""
    until = fb.reg(cx.t('f64'))
    fb.op('Add', dst=until, a=b.field(_state(fb, b, cx), 'time'), b=span)
    ov = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ov, src=b.const('f64', owner))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, EMERG_UNTIL), fb.dyn(army), fb.dyn(until))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, EMERG_BY), fb.dyn(army), fb.dyn(ov))


def _emerg_clear(fb, b, cx, army):
    """The emergency owner lets `army` go."""
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, EMERG_UNTIL), fb.dyn(army))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, EMERG_BY), fb.dyn(army))


def _emerg_held(fb, b, cx, army, ok, end, not_owner=None):
    """The one reader of the emergency record: set bool `ok` and fall through when `army` is held by an emergency owner
    (now before its hold's end); jump to `end` otherwise. not_owner (an EMERG_* int): a hold of that owner doesn't count
    (the owner asking about its own army)."""
    u = _uid('emh')
    uv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, EMERG_UNTIL), fb.dyn(army))
    fb.op('JNull', reg=uv, offset=end)
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=uv)
    fb.op('JSGte', a=b.field(_state(fb, b, cx), 'time'), b=q, offset=end)
    if not_owner is not None:
        bv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, EMERG_BY), fb.dyn(army))
        fb.op('JNull', reg=bv, offset=u)
        fb.op('SafeCast', dst=q, src=bv)
        fb.op('JEq', a=q, b=b.const('f64', not_owner), offset=end)
        fb.label(u)
    fb.op('Bool', dst=ok, value=True)


def _claimed(fb, b, cx, a, prio, t, held, free):
    """Jump to `held` if army a is held by an emergency owner (_emerg_held), is a protected marcher (bkstate `march_member`) and
    prio is under P_RAZE, holds a live claim above register prio at time t, or an equal one owned by a mission (map
    bkstate.CAPTURE_TARGET: a tie keeps the incumbent), else to `free`."""
    from rules import bkstate as bks  # bkstate imports this module
    u = _uid('cl')
    cp, ct = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cp, src=b.const('f64', EMERG_P))  # an emergency owner's hold outranks every claim and ask
    eh = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=eh, value=False)
    _emerg_held(fb, b, cx, a, eh, u + 'ne')
    fb.op('JAlways', offset=held)
    fb.label(u + 'ne')
    # a protected marcher (bkstate `march_member`: admitted to its faction's march on the exact base, in the base's current go)
    # holds at the assault's priority whatever its claim stamp says: the record is the marcher, the claim only its renewal. It
    # keeps every ask under P_RAZE off it (hunts, defense picks, joins, rally, the power forecast's mission test); the main
    # base's P_MAINBASE and an emergency owner still outrank it, and an ask at P_RAZE ties to free (its own renewal)
    bks.march_member(fb, b, cx, a, u + 'mem', u + 'nmem')
    fb.label(u + 'mem')
    fb.op('Mov', dst=cp, src=b.const('f64', P_RAZE))  # what the `claimx` row reports as the held priority
    fb.op('JSGt', a=cp, b=prio, offset=held)
    fb.label(u + 'nmem')
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkp'), fb.dyn(a))
    fb.op('JNull', reg=pv, offset=free)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkt'), fb.dyn(a))
    fb.op('JNull', reg=tv, offset=free)
    fb.op('SafeCast', dst=cp, src=pv)
    fb.op('SafeCast', dst=ct, src=tv)
    fb.op('Sub', dst=ct, a=t, b=ct)
    fb.op('JSGt', a=ct, b=b.const('f64', CLAIM_TTL), offset=free)
    fb.op('JSGt', a=cp, b=prio, offset=held)
    fb.op('JNotEq', a=cp, b=prio, offset=free)
    owner = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAPTURE_TARGET), fb.dyn(a))
    fb.op('JNotNull', reg=owner, offset=held)
    fb.op('JAlways', offset=free)
    return cp


def _bk_target(fb, b, cx, fac, no):
    """The faction's own campaign target (docs/AI-POLICY.md "Campaign target"): the enemy faction register when fac's level is
    >= 1 (disrupt / intervene), else jump to `no`. The target is fac's victory decision (rules/victory.py: map `vtgt`
    faction -> the leader its response is about), never a State-wide reading, so another faction's decision cannot move
    it. A deny, accelerate or lead response is level 0, so a label alone never makes the leader a target. Map `bkv`
    faction -> level (the projection of the response). The exact base is bkstate.camp_base (map `bcb`)."""
    from rules import bkstate as bks  # bkstate imports this module
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkv'), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset=no)
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JSLt', a=li, b=b.const('i32', 1), offset=no)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=tv, offset=no)
    ld = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=ld, src=b.cast(tv, 'ent.Faction'))
    fb.op('JNull', reg=ld, offset=no)
    fb.op('JEq', a=ld, b=fac, offset=no)
    return ld


def _bk_target2(fb, b, cx, fac, no):
    """The faction's SECOND racer (map `vtg2`, rules/victory.py; docs/AI-POLICY.md "Two racers"): the other racer that is not our
    `_bk_target`, while our level is >= 1; else jump to `no`. A war / village-denial target only: the base campaign never reads it."""
    from rules import bkstate as bks  # bkstate imports this module
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkv'), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset=no)
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JSLt', a=li, b=b.const('i32', 1), offset=no)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT2), fb.dyn(fac))
    fb.op('JNull', reg=tv, offset=no)
    ld = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=ld, src=b.cast(tv, 'ent.Faction'))
    fb.op('JNull', reg=ld, offset=no)
    fb.op('JEq', a=ld, b=fac, offset=no)
    return ld


def _rallying(fb, b, cx, a, t, yes, no):
    """Jump to `yes` if army a holds a live rally claim (P_RALLY: walking to a rally point) at time t, else to `no`. A protected
    marcher (bkstate `march_member`) never reads as rallying."""
    from rules import bkstate as bks  # bkstate imports this module
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkp'), fb.dyn(a))
    fb.op('JNull', reg=pv, offset=no)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkt'), fb.dyn(a))
    fb.op('JNull', reg=tv, offset=no)
    cp, ct = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cp, src=pv)
    fb.op('SafeCast', dst=ct, src=tv)
    fb.op('Sub', dst=ct, a=t, b=ct)
    fb.op('JSGt', a=ct, b=b.const('f64', CLAIM_TTL), offset=no)
    fb.op('JNotEq', a=cp, b=b.const('f64', P_RALLY), offset=no)
    # a marcher's claim is the assault's, never a rally walk (its first pass is claimed at P_RALLY before the send is accepted)
    bks.march_member(fb, b, cx, a, no, yes)


def _capture_record(fb, b, cx, a, yes):
    """Jump to `yes` when army a is a running capture's member (map bkstate.CAPTURE_TARGET: the muster's record, ended by `ownrel` or a
    refused claim), else fall through. Its claim is P_RALLY like a rally walker's, but it is the capture's pack, not a gatherer: a rule
    that takes rally walkers for its own task (the hunt's contest) must not take it (match 153731: Atreides' contest of its own Sadram, V 0,
    took 5 of the 13 armies of the Eyno foothold capture at g6010; the power test then failed, `footx` why 5, and the capture never ran)."""
    from rules import bkstate as bks  # bkstate imports this module
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAPTURE_TARGET), fb.dyn(a)), offset=yes)


def _campaign_owned(fb, b, cx, a, t, yes, no):
    """Jump to `yes` if army a belongs to the base-kill campaign at time t, else to `no`: the campaign claimed it (map
    bkstate.CLAIMED: muster, ring march, strike, direct raze; each pass renews it every BC_T s) within CLAIM_TTL s. The one
    definition of "a ring / raze army is the campaign's until its go ends": a rule that moves armies on its own account
    (rally, vanilla micro's Reposition, the fight retreat's Resupply) reads this instead of adding its own exception."""
    from rules import bkstate as bks  # bkstate imports this module
    cv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CLAIMED), fb.dyn(a))
    fb.op('JNull', reg=cv, offset=no)
    ct = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ct, src=cv)
    fb.op('Sub', dst=ct, a=t, b=ct)
    fb.op('JSGt', a=ct, b=b.const('f64', CLAIM_TTL), offset=no)
    fb.op('JAlways', offset=yes)


def _pick_filter(fb, b, cx, helpers, res, ask, tag, keep_lbl):
    """In a pick wrapper: remove from array register `res` every army held above `ask` (an f64 register); log
    `claimx`. Jumps to keep_lbl when done."""
    u = _uid('pf')
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.field(res, 'length'))
    b.loop_head(u)
    fb.op('JSLte', a=i, b=b.const('i32', 0), offset=keep_lbl)
    fb.op('Sub', dst=i, a=i, b=b.const('i32', 1))
    a = b.as_a(b.call('hl.types.ArrayObj.getDyn', res, i), 'ent.Army', u)
    cp = _claimed(fb, b, cx, a, ask, t, u + 'h', u)
    fb.label(u + 'h')
    b.call('hl.types.ArrayObj.remove', res, fb.dyn(a))
    _throttle(fb, b, cx, 'claimx', a, 30, u)
    _log_ev(fb, b, cx, helpers, 'claimx', [('f', fb.get(b.call('ent.Entity.get_owner', a), 'kind')), ('a', a),
                                           ('held', cp), ('ask', ask), ('src', tag)])
    fb.op('JAlways', offset=u)
