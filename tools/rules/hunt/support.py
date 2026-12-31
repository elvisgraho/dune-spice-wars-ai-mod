"""Shared hunt emitters: event logs, enemy-base proximity and contest arrival checks."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.hegfinish import _village_value
from rules.hegvalue import RES_HEGEMONY, VH_VILLAGE, _heg_val
from rules.travel import SHUTTLE_MIN

HUNT_FC_T = 30  # s: a running hunt is judged on what can join its fight within this (forecast window)


def target_member(fb, b, cx, state, fac, rival, anchor, army, skip, *, village=None, primary=None):
    """Return distance for a visible local enemy in the chosen faction or raid."""
    local = _uid('hlocal')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', army, fac), offset=skip)
    owner = b.call('ent.Entity.get_owner', army)
    fb.op('JNotEq', a=owner, b=rival, offset=skip)
    if primary is not None or village is not None:
        fb.op('JNotNull', reg=owner, offset=local + 'owned')
        raid = b.field(army, 'raid')
        fb.op('JNull', reg=raid, offset=skip)
        if primary is not None:
            # Owner null is shared by every revolt and raid on the map.
            fb.op('JNotEq', a=raid, b=b.field(primary, 'raid'), offset=skip)
        else:
            # A contest needs a participant in this siege, including before occupation begins.
            fb.op('JEq', a=raid, b=b.field(village, 'rebellingRaid'), offset=local)
            fb.op('JEq', a=b.field(army, 'occupiedStructure'), b=village, offset=local)
            fb.op('JNotEq', a=b.field(raid, 'target'), b=anchor, offset=skip)
        fb.op('JAlways', offset=local)
        fb.label(local + 'owned')
    else:
        fb.op('JNull', reg=owner, offset=skip)
    fb.op('JEq', a=owner, b=fac, offset=skip)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, owner), offset=skip)
    fb.label(local)
    distance = b.call('ent.Entity.getDistTo', army, anchor)
    fb.op('JSGt', a=distance, b=b.const('f64', LOCAL), offset=skip)
    return distance


def find_target(fb, b, cx, state, fac, rival, anchor, pw=None, *, village=None):
    """Engage walks to the first group member. Prefer the closest armed target.

    A running chase only needs proof that a replacement target exists (pw omitted).
    """
    loop = _uid('hprey')
    armies = b.field(state, 'armies')
    chosen = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=chosen)
    if pw is not None:
        nearest = b.const('f64', 1 << 30)
    army = _army_loop(fb, b, armies, b.field(armies, 'length'), fb.reg(cx.t('i32')), loop, loop + 'done')
    distance = target_member(fb, b, cx, state, fac, rival, anchor, army, loop, village=village)
    if pw is not None:
        power = fb.reg(cx.t('f64'))
        fb.op('Call1', dst=power, fun=pw, arg0=army)
        fb.op('JSGt', a=power, b=b.const('f64', 0), offset=loop + 'armed')
        fb.op('Add', dst=distance, a=distance, b=b.const('f64', 1 << 20))
        fb.label(loop + 'armed')
        fb.op('JSGte', a=distance, b=nearest, offset=loop)
        fb.op('Mov', dst=nearest, src=distance)
    fb.op('Mov', dst=chosen, src=army)
    if pw is not None:
        fb.op('JAlways', offset=loop)
    fb.label(loop + 'done')
    return chosen


def advancing_occupation(fb, b, village, no):
    """Fall through only when the contest needs units inside the occupation ring."""
    siege = b.field(village, 'siege')
    fb.op('JNull', reg=siege, offset=no)
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.isOccupationContested', siege), offset=no)
    progress = b.call('ent.comp.SiegeComponent.getOccupationActionProgress', siege)
    fb.op('JSLte', a=progress, b=b.const('f64', 0), offset=no)


def _log_hunt(fb, b, cx, helpers, fac, act, why, tgt, h, m, extra):
    assert fb.regs[tgt] in (cx.t('ent.Entity'), cx.t('ent.Army'), cx.t('ent.Structure')), 'hunt tgt is an entity'
    _log_ev(fb, b, cx, helpers, 'hunt', [('f', fb.get(fac, 'kind')), ('act', act), *([('why', why)] if why else []),
                                         ('tgt', tgt), ('H', h), ('M', m), *extra.items(),
                                         ('x', b.field(tgt, 'posx')), ('y', b.field(tgt, 'posy'))])



def _near_base(fb, b, cx, state, fac, e, mbr, wr):
    """mbr = the active main base of a faction at war with fac nearest to entity e within BASE_KEEP (else null),
    wr = its proximity 1 - d / BASE_KEEP (0..1)."""
    k, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    me, d = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('f64'))
    zi = b.const('i32', 0)
    lf, lm, ok = _uid('nbf'), _uid('nbm'), _uid('nbok')
    fb.op('Null', dst=mbr)
    fb.op('Mov', dst=wr, src=b.const('f64', 0))
    facs = b.cast(fb.get(state, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=ok)
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(lf)
    fb.op('JSGte', a=k, b=b.field(facs, 'length'), offset=ok)
    of = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=of, offset=lf)
    fb.op('JEq', a=of, b=fac, offset=lf)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, of), offset=lf)
    mbs = b.field(of, 'mainBases')
    fb.op('JNull', reg=mbs, offset=lf)
    fb.op('Mov', dst=j, src=zi)
    b.loop_head(lm)
    fb.op('JSGte', a=j, b=b.field(mbs, 'length'), offset=lf)
    mb = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=mb, offset=lm)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset=lm)
    fb.op('Mov', dst=me, src=mb)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', e, me))
    fb.op('SDiv', dst=d, a=d, b=b.const('f64', BASE_KEEP))
    fb.op('Sub', dst=d, a=b.const('f64', 1), b=d)
    fb.op('JSLte', a=d, b=wr, offset=lm)
    fb.op('Mov', dst=wr, src=d)
    fb.op('Mov', dst=mbr, src=me)
    fb.op('JAlways', offset=lm)
    fb.label(ok)



def skip_active_contest(fb, b, cx, orders, conmap, village, skip):
    """The emergency scan may run during HUNT_GAP. Only live orders count as dispatched."""
    loop = _uid('hactive')
    idx = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=idx, src=b.const('i32', 0))
    b.loop_head(loop)
    fb.op('JSGte', a=idx, b=b.field(orders, 'length'), offset=loop + 'done')
    order = b.call('hl.types.ArrayObj.getDyn', orders, idx)
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=order, offset=loop)
    target = b.call('haxe.ds.ObjectMap.get', conmap, order)
    fb.op('JNull', reg=target, offset=loop)
    fb.op('JEq', a=b.cast(target, 'ent.Structure'), b=village, offset=skip)
    fb.op('JAlways', offset=loop)
    fb.label(loop + 'done')


def winning_annex(fb, b, cx, state, village, rival):
    """After aimod_sieged, flag a visible enemy Annex worth enough to win immediately."""
    done = _uid('hwin')
    win = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=win, value=False)
    fb.op('JNull', reg=rival, offset=done)
    _occupation_matches(fb, b, rival, b.field(village, 'siege'), fb.string('Annex'), done)
    routes = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.ROUTES_RAW), state, done, typ='i32')
    fb.op('And', dst=routes, a=routes, b=b.const('i32', 1))
    fb.op('JEq', a=routes, b=b.const('i32', 0), offset=done)
    value = _heg_val(fb, b, cx, rival, 'ControlledRegions', VH_VILLAGE)
    score = _village_value(fb, b, cx, village, value)
    fb.op('Add', dst=score, a=score, b=b.call('ent.Faction.getResource', rival, b.const('i32', RES_HEGEMONY)))
    fb.op('JSLt', a=score, b=b.const('f64', bks.H_WIN), offset=done)
    fb.op('Bool', dst=win, value=True)
    fb.label(done)
    return win


def contest_window(fb, b, cx, fac, village, t, remaining, limit, can_ride):
    """Read the route and occupation clock once per candidate. A stalled siege has no arrival cutoff."""
    done = _uid('hwindow')
    fb.op('Bool', dst=can_ride, value=False)
    _ride_free(fb, b, cx, fac, t, done + 'clock')
    _ride_reach(fb, b, cx, fac, village, done + 'clock')
    fb.op('Bool', dst=can_ride, value=True)
    fb.label(done + 'clock')
    fb.op('Mov', dst=remaining, src=b.const('f64', -1))
    fb.op('Mov', dst=limit, src=b.const('f64', 1 << 30))
    left, _ = _cap_rem(fb, b, cx, village, t, done)
    fb.op('Mov', dst=remaining, src=left)
    fb.op('Add', dst=limit, a=left, b=b.const('f64', CONTEST_SLACK))
    fb.label(done)


def contest_walk(fb, b, can_ride, distance):
    """Remove the ridden leg from the walk for both supply and arrival estimates."""
    done = _uid('hwalk')
    fb.op('JFalse', cond=can_ride, offset=done)
    fb.op('JSLt', a=distance, b=b.const('f64', RIDE_MIN), offset=done)
    fb.op('Sub', dst=distance, a=distance, b=b.const('f64', RIDE_LEG))
    fb.op('JSGte', a=distance, b=b.const('f64', 0), offset=done)
    fb.op('Mov', dst=distance, src=b.const('f64', 0))
    fb.label(done)


def contest_eta(fb, b, cx, fac, army, anchor, d, can_ride, eta_fn):
    """Earliest arrival of this responder by walking, shuttle or an available worm ride."""
    u = _uid('heta')
    eta, walk, ride = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('SDiv', dst=eta, a=d, b=b.const('f64', CONTEST_SPD))
    fb.op('JSLt', a=d, b=b.const('f64', SHUTTLE_MIN), offset=u + 'worm')
    fb.op('Call3', dst=eta, fun=eta_fn, arg0=fac, arg1=army, arg2=anchor)
    fb.label(u + 'worm')
    fb.op('Mov', dst=walk, src=d)
    contest_walk(fb, b, can_ride, walk)
    fb.op('JEq', a=walk, b=d, offset=u)
    fb.op('Sub', dst=ride, a=d, b=walk)
    fb.op('SDiv', dst=ride, a=ride, b=b.const('f64', RIDE_SPD))
    fb.op('SDiv', dst=walk, a=walk, b=b.const('f64', CONTEST_SPD))
    fb.op('Add', dst=ride, a=ride, b=walk)
    fb.op('Add', dst=ride, a=ride, b=b.const('f64', RIDE_OVER))
    fb.op('JSGte', a=ride, b=eta, offset=u)
    fb.op('Mov', dst=eta, src=ride)
    fb.label(u)
    return eta
