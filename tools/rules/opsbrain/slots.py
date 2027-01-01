"""The one operation-slot arbiter of the casting pass, and the survival observation next to it.

Every request for a free operation slot goes through `_slot_arbiter`, which scans the faction's started and held
missions once and then answers the requests in priority order, one cancellation per request:
  1. release (`why end`): no assassination against us is detected and a Cell Search sits held (complete, unused):
     cancel it, the slot is free again.
  2. assassination response (`why det`): an assassination against us is detected, no Cell Search is started or held and
     every slot is full: cancel one held op so vanilla's checkMissions buys the Cell Search (vanilla owns the purchase
     and the launch; loadouts.py `ops_scores` ranks it above every want while it is wanted). While it is pending (no
     Cell Search yet, whether or not a slot is free) no other request may touch the slots.
  3. campaign (`why bkdrop`): a base-kill member (plan level >= 2) with a buyable Supply Drop, none started or held and every slot
     full cancels one held op so vanilla buys the drop (the members' slots were full of other ops: match 2026-10-24).
  4. kit (`why kitdrop`): the member that prepares the kit (designate.kit_preparer, Landsraad 2, Intel and Solari covering the
     engine's quote of Defense Breaches) with no Defense Breaches started or held and every slot full cancels one held op
     so vanilla buys it (killplan 165117: Harkonnen at Landsraad 2 from g1820 held 5 of 5 slots, Decoy Thumper / Supply Drop /
     Scavenger Team / Combat Drugs, `opbuy` offered Defense Breaches every 120 s, the go waited its 600 s kit wait out and
     the kit started at g2152, 60 s after a slot freed by itself).
The victim is the newest held op outside `KEEP_BK` and active home defense. The assassination response falls back to the
newest held op of any kind when every held one is protected. Vapors and the casting triggers never request a slot: they
cast what is held, and the arbiter runs before them, so a cancelled op is out of their `lst`.

A cancellation counts only once verified: the complete-mission list is read again and the cancelled mission must be
gone from it (the engine cancels by id and target, so an identical twin can go instead). `lst` is replaced by that
fresh copy either way. Verified: row `opcell` (f, why, drop, n slots used, sl slots, det detections, fb 1 = a protected op was taken because every
held one was protected, sol). Not verified: row
`opcfail` (the same plus er, the EReason index of the refusal).

Row `opsurv` is the survival state, one row per change of the faction's mask or detection count (bys / pcs = every attacker's kind and progress x100, ci = our
counter-intel agents): m / p = new / previous mask (1 an
assassination against us is detected, 2 a Cell Search is started, 4 a Cell Search is held), det detections, by the
first detecting faction's kind, pc its progress x100 (over 100 we lose), n / sl slots used / total, sol Solari. With the
vanilla launches (`opvan`) the rows tell detected -> searched -> cleared; a match lost to the assassination ends after
the last row.
"""
from rules import bkstate as bks
from rules.armyclaims import _bk_target
from rules.common import (
    B, BK_OPS, BKD_T, FB, RES_INTEL, RES_SOLARI, SURV_T, _global_map, _log_ev, _new_array, _state, _throttle, _uid,
)
from rules.factions.common import is_faction
from rules.opsbrain.designate import kit_due, kit_preparer
from rules.opsbrain.loadouts import base_defense_flags, keep_defense, require_drop_recipient
from rules.opsbrain.missions import _assassination

KEEP_BK = ('MSupplyDrop', 'CellSearch', 'MCeaseFire', 'MGearSabotage', 'MOrbitalStrike', 'MInterdictionZone',
           'MCombatDrugs', 'MSleeperAgents') + BK_OPS  # never the victim of the campaign requests (Defense Sabotage is half the kit)


def _not_id(fb, b, mi, mid, no):
    """Jump to `no` unless mission id `mi` is `mid`."""
    fb.op('JNotEq', a=b.call('String.__compare', mi, fb.dyn(fb.string(mid))), b=b.const('i32', 0), offset=no)


def _scan(fb, b, cx, fac, mm, lst, slots):
    """One pass over the started missions and the held (complete, unused) ones: n slots used, cs_s / cs_h a Cell Search
    started / held (cs_m the held one), sd a Supply Drop started or held, kt Defense Breaches started or held, low the
    newest held op, lbk the newest expendable op. Returns (n, cs_s, cs_h, cs_m, sd, kt, low, lbk)."""
    i32, mt = cx.t('i32'), cx.t('logic.faction.Mission')
    n, cs_s, cs_h, sd, kt, i = (fb.reg(i32) for _ in range(6))
    for r in (n, cs_s, cs_h, sd, kt):
        fb.op('Mov', dst=r, src=b.const('i32', 0))
    cs_m, low, lbk = fb.reg(mt), fb.reg(mt), fb.reg(mt)
    for r in (cs_m, low, lbk):
        fb.op('Null', dst=r)
    gsm = cx.fn('logic.faction.MissionManager.getStartedMissions')
    snull = fb.reg(cx.code.types[gsm.type.value].definition.args[1].value)
    fb.op('Null', dst=snull)
    started = b.call('hl.types.ArrayObj.copy', b.call('logic.faction.MissionManager.getStartedMissions', mm, snull))
    for k_, arr in enumerate((started, lst)):
        u = f'sa{k_}'
        fb.op('JNull', reg=arr, offset=u + 'd')
        if k_:
            # Only a full inventory can trigger eviction. Include used entries in this
            # cheap upper bound, then count actual unused ones in the loop below.
            capacity = fb.reg(i32)
            fb.op('Add', dst=capacity, a=n, b=b.field(arr, 'length'))
            defense = base_defense_flags(fb, b, cx, fac, _state(fb, b, cx), capacity=(capacity, slots))
        fb.op('Mov', dst=i, src=b.const('i32', 0))
        b.loop_head(u)
        fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset=u + 'd')
        m = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'logic.faction.Mission')
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=m, offset=u)
        mi = b.field(m, 'id')
        fb.op('JNull', reg=mi, offset=u)
        if k_ == 1:
            fb.op('JTrue', cond=b.field(m, 'hasBeenUsed'), offset=u)
        fb.op('Incr', dst=n)
        _not_id(fb, b, mi, 'CellSearch', u + 'a')
        fb.op('Mov', dst=cs_h if k_ else cs_s, src=b.const('i32', 1))
        if k_:
            fb.op('Mov', dst=cs_m, src=m)
        fb.label(u + 'a')
        _not_id(fb, b, mi, 'MSupplyDrop', u + 'b')
        fb.op('Mov', dst=sd, src=b.const('i32', 1))
        fb.label(u + 'b')
        _not_id(fb, b, mi, 'MDefenseSabotage', u + 'e')
        fb.op('Mov', dst=kt, src=b.const('i32', 1))
        fb.label(u + 'e')
        if k_:
            fb.op('Mov', dst=low, src=m)  # the newest held op: cheapest to lose
            for kid in KEEP_BK:
                fb.op('JEq', a=b.call('String.__compare', mi, fb.dyn(fb.string(kid))), b=b.const('i32', 0),
                      offset=u + 'c')
            keep_defense(fb, cx, defense, mi, u + 'c')
            fb.op('Mov', dst=lbk, src=m)
            fb.label(u + 'c')
        fb.op('JAlways', offset=u)
        fb.label(u + 'd')
    return n, cs_s, cs_h, cs_m, sd, kt, low, lbk


def _surv_row(fb, b, cx, helpers, fac, mm, det, ndet, cs_s, cs_h, n, sl):
    """Row `opsurv` when the faction's survival mask (see the module doc) differs from the one last logged."""
    mask, prev = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=mask, src=b.const('i32', 0))
    for reg, bit, u in ((ndet, 1, 'sv1'), (cs_s, 2, 'sv2'), (cs_h, 4, 'sv3')):
        fb.op('JSLte', a=reg, b=b.const('i32', 0), offset=u)
        fb.op('Add', dst=mask, a=mask, b=b.const('i32', bit))
        fb.label(u)
    mp = _global_map(fb, b, cx, 'opsurv')
    pv = b.call('haxe.ds.ObjectMap.get', mp, fb.dyn(fac))
    fb.op('Mov', dst=prev, src=b.const('i32', 0))
    fb.op('JNull', reg=pv, offset='sv4')
    fb.op('SafeCast', dst=prev, src=pv)
    fb.label('sv4')
    mpn = _global_map(fb, b, cx, 'opsurvn')  # detections at the last row: a second attacker changes no mask bit
    pvn, prevn = b.call('haxe.ds.ObjectMap.get', mpn, fb.dyn(fac)), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=prevn, src=b.const('i32', 0))
    fb.op('JNull', reg=pvn, offset='sv6')
    fb.op('SafeCast', dst=prevn, src=pvn)
    fb.label('sv6')
    fb.op('JNotEq', a=prev, b=mask, offset='sv_chg')
    fb.op('JEq', a=prevn, b=ndet, offset='sv_end')
    fb.label('sv_chg')
    b.call('haxe.ds.ObjectMap.set', mp, fb.dyn(fac), fb.dyn(mask))
    b.call('haxe.ds.ObjectMap.set', mpn, fb.dyn(fac), fb.dyn(ndet))
    att, pcr = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('f64'))
    fb.op('Null', dst=att)
    fb.op('Mov', dst=pcr, src=b.const('f64', 0))
    fb.op('JSLte', a=ndet, b=b.const('i32', 0), offset='sv5')
    fb.op('SafeCast', dst=att, src=b.call('hl.types.ArrayObj.getDyn', det, b.const('i32', 0)))
    fb.op('JNull', reg=att, offset='sv5')
    spm = b.call('ent.Faction.get_spyManager', att)
    fb.op('JNull', reg=spm, offset='sv5')
    fb.op('Mov', dst=pcr, src=b.call('logic.faction.SpyManager.getAssassinationPercent', spm, fac))
    fb.label('sv5')
    # every attacker apart: kinds and progress x100 in the order of the engine's detection list (by / pc = the first)
    bys, pcs = _new_array(fb, b, cx), _new_array(fb, b, cx)
    j = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    fb.op('JNull', reg=det, offset='sv9')
    b.loop_head('sv7')
    fb.op('JSGte', a=j, b=ndet, offset='sv9')
    ai = fb.reg(cx.t('ent.Faction'))
    fb.op('SafeCast', dst=ai, src=b.call('hl.types.ArrayObj.getDyn', det, j))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=ai, offset='sv7')
    b.call('hl.types.ArrayObj.push', bys, fb.get(ai, 'kind'))
    asp = b.call('ent.Faction.get_spyManager', ai)
    fb.op('JNull', reg=asp, offset='sv7')
    px = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=px, a=b.call('logic.faction.SpyManager.getAssassinationPercent', asp, fac), b=b.const('f64', 100))
    b.call('hl.types.ArrayObj.push', pcs, fb.dyn(b.to_int(px)))
    fb.op('JAlways', offset='sv7')
    fb.label('sv9')
    osp = b.call('ent.Faction.get_spyManager', fac)  # our counter-intelligence agents: the engine's detection lever
    nci = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nci, src=b.const('i32', 0))
    fb.op('JNull', reg=osp, offset='sv10')
    fb.op('Mov', dst=nci, src=b.call('logic.faction.SpyManager.getNbCounterIntelAgents', osp))
    fb.label('sv10')
    cq = fb.reg(cx.t('f64'))  # Cell Search's Solari quote (-1: not offered): the arbiter cancels a held op only when sol covers it
    _cs_quote(fb, b, cx, mm, cq)
    _log_ev(fb, b, cx, helpers, 'opsurv', [
        ('f', fb.get(fac, 'kind')), ('p', fb.dyn(prev)), ('m', fb.dyn(mask)), ('det', fb.dyn(ndet)),
        ('by', fb.get(att, 'kind')), ('pc%', pcr), ('bys', bys), ('pcs', pcs), ('ci', fb.dyn(nci)),
        ('n', fb.dyn(n)), ('sl', fb.dyn(sl)), ('cq', cq),
        ('sol', b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)))])
    fb.label('sv_end')


def _cancel(fb, b, cx, helpers, fac, mm, lst, m, why, n, sl, ndet, done, fbk):
    """Cancel held mission m for request `why`, verify it is gone (module doc), `lst` = the engine's list afterwards;
    n is one lower when verified. Falls through to `done`."""
    u = _uid('sac')
    cm = cx.fn('logic.faction.MissionManager.cancelMission')
    ca = [a.value for a in cx.code.types[cm.type.value].definition.args]
    tf = fb.reg(ca[2])
    fb.op('Mov', dst=tf, src=b.field(m, 'targetFaction'))
    wa = fb.reg(ca[3])
    fb.op('Bool', dst=wa, value=False)
    mid = b.field(m, 'id')
    r = fb.reg(cx.code.types[cm.type.value].definition.ret.value)
    fb.op('Call4', dst=r, fun=cm.findex.value, arg0=mm, arg1=mid, arg2=tf, arg3=wa)
    er = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=er, value=r)
    gcm = cx.fn('logic.faction.MissionManager.getCompleteMissions')
    fnull = fb.reg(cx.code.types[gcm.type.value].definition.args[1].value)
    fb.op('Null', dst=fnull)
    raw = b.call('logic.faction.MissionManager.getCompleteMissions', mm, fnull)  # one shared static array: copied at once
    fb.op('JNull', reg=raw, offset=u + 'f')
    fresh = b.call('hl.types.ArrayObj.copy', raw)
    fb.op('Mov', dst=lst, src=fresh)
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', fresh, fb.dyn(m)), offset=u + 'f')
    fb.op('Sub', dst=n, a=n, b=b.const('i32', 1))
    _log_ev(fb, b, cx, helpers, 'opcell', [('f', fb.get(fac, 'kind')), ('why', why), ('drop', mid),
                                           ('n', fb.dyn(n)), ('sl', fb.dyn(sl)), ('det', fb.dyn(ndet)),
                                           ('fb', fb.dyn(fbk)), ('sol', b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)))])
    fb.op('JAlways', offset=done)
    fb.label(u + 'f')
    _log_ev(fb, b, cx, helpers, 'opcfail', [('f', fb.get(fac, 'kind')), ('why', why), ('drop', mid), ('er', fb.dyn(er)),
                                            ('n', fb.dyn(n)), ('sl', fb.dyn(sl)), ('det', fb.dyn(ndet)),
                                            ('fb', fb.dyn(fbk)), ('sol', b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)))])


def _cs_quote(fb, b, cx, mm, q):
    """q (f64 reg) = the engine's Solari quote of Cell Search for this faction (`MissionManager.getMissionCost` of its
    available-missions entry: the data 200 with the faction's modifiers), -1 when Cell Search is not in the list. Falls
    through. cancelMission refunds nothing for a held op (decompiled doCancelMission / removeMission), so a held op is
    worth cancelling for the search only when the search can then be bought."""
    u = _uid('csq')
    fb.op('Mov', dst=q, src=b.const('f64', -1))
    avm = b.call('logic.faction.MissionManager.getAvailableMissions', mm)
    fb.op('JNull', reg=avm, offset=u + 'd')
    avc = b.call('hl.types.ArrayObj.copy', avm)  # the engine's mission arrays are shared statics
    j = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head(u)
    fb.op('JSGte', a=j, b=b.field(avc, 'length'), offset=u + 'd')
    el = b.call('hl.types.ArrayObj.getDyn', avc, j)
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=el, offset=u)
    inf = fb.get(el, 'inf')
    fb.op('JNull', reg=inf, offset=u)
    mid = b.cast(fb.get(inf, 'id'), 'String')
    fb.op('JNull', reg=mid, offset=u)
    _not_id(fb, b, mid, 'CellSearch', u)
    cost = b.call('logic.faction.MissionManager.getMissionCost', mm, inf, b.cast(fb.get(el, 'targetFaction'), 'ent.Faction'))
    fb.op('JNull', reg=cost, offset=u + 'd')
    fb.op('Mov', dst=q, src=b.call('$HTools.getResAmount', fb.string('Solari'), cost))
    fb.label(u + 'd')


def _campaign_buyable(fb, b, cx, mm, fac, mission, no, *, planning=False):
    """Check the faction's mission list and actual quote. Planning can anticipate campaign Guild staffing,
    but a cancellation must wait until the replacement is unlocked."""
    u = _uid('kq')
    if mission == 'MSupplyDrop':
        # A Vernius campaign must not budget for or evict an op for a drop the buyer will refuse.
        is_faction(fb, b, cx, fac, 'Vernius', u + 'price')
        require_drop_recipient(fb, b, cx, fac, no)
        fb.label(u + 'price')
    avm = b.call('logic.faction.MissionManager.getAvailableMissions', mm)
    fb.op('JNull', reg=avm, offset=no)
    avc = b.call('hl.types.ArrayObj.copy', avm)  # the engine's mission arrays are shared statics
    j = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head(u)
    fb.op('JSGte', a=j, b=b.field(avc, 'length'), offset=no)
    el = b.call('hl.types.ArrayObj.getDyn', avc, j)
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=el, offset=u)
    inf = fb.get(el, 'inf')
    fb.op('JNull', reg=inf, offset=u)
    mid = b.cast(fb.get(inf, 'id'), 'String')
    fb.op('JNull', reg=mid, offset=u)
    _not_id(fb, b, mid, mission, u)
    tf = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=tf, src=b.cast(fb.get(el, 'targetFaction'), 'ent.Faction'))
    if not planning:
        fb.op('JTrue', cond=b.call('logic.faction.MissionManager.isMissionLocked', mm, inf, tf), offset=no)
    cost = b.call('logic.faction.MissionManager.getMissionCost', mm, inf, tf)
    fb.op('JNull', reg=cost, offset=no)
    for name, rid in (('Solari', RES_SOLARI), ('Intel', RES_INTEL)):
        # A negative balance in a resource the operation does not spend is irrelevant.
        charge = b.call('$HTools.getResAmount', fb.string(name), cost)
        fb.op('JSLte', a=charge, b=b.const('f64', 0), offset=u + name)
        fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', rid)), b=charge, offset=no)
        fb.label(u + name)


def build_drop_budget(cx):
    """Can a prospective level-two campaign fund a drop without displacing protected operations?
    Use the arbiter's inventory and priorities, without cancelling anything or posting a demand."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('bool')], cx.t('bool'))
    b = B(fb)
    fac, retry = 0, 1
    ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ok, value=False)
    mm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=mm, offset='done')
    sl = b.call('logic.faction.MissionManager.getOperationNbSlots', mm)
    fb.op('JSLte', a=sl, b=b.const('i32', 0), offset='done')
    gcm = cx.fn('logic.faction.MissionManager.getCompleteMissions')
    null = fb.reg(cx.code.types[gcm.type.value].definition.args[1].value)
    fb.op('Null', dst=null)
    complete = b.call('logic.faction.MissionManager.getCompleteMissions', mm, null)
    fb.op('JNull', reg=complete, offset='done')
    # The next mission query inside _scan overwrites the engine's shared result array.
    held = b.call('hl.types.ArrayObj.copy', complete)
    n, cs_s, cs_h, _, sd, _, _, expendable = _scan(fb, b, cx, fac, mm, held, sl)
    fb.op('JSGt', a=sd, b=b.const('i32', 0), offset='yes')
    _assassination(fb, b, fac, 'capacity')
    fb.op('JSGt', a=cs_s, b=b.const('i32', 0), offset='capacity')
    fb.op('JSLte', a=cs_h, b=b.const('i32', 0), offset='done')
    fb.label('capacity')
    fb.op('JSLt', a=n, b=sl, offset='price')
    fb.op('JNull', reg=expendable, offset='done')
    fb.op('JTrue', cond=retry, offset='price')
    bks.plan_level_below(fb, b, cx, fac, 2, 'done')
    fb.label('price')
    _campaign_buyable(fb, b, cx, mm, fac, 'MSupplyDrop', 'done', planning=True)
    fb.label('yes')
    fb.op('Bool', dst=ok, value=True)
    fb.label('done')
    fb.op('Ret', ret=ok)
    return fb.build()


def _slot_arbiter(fb, b, cx, helpers, fac, mm, lst):
    """The arbiter (module doc). `lst` is the casting pass's copy of the held missions: replaced after a cancellation."""
    g = fb.try_()
    fb.label('sa_start')
    det = b.cast(fb.get(fac, 'stateData', 'assassinationDetected', 'array'), 'hl.types.ArrayObj')
    ndet = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ndet, src=b.const('i32', 0))
    fb.op('JNull', reg=det, offset='sa_nd')
    fb.op('Mov', dst=ndet, src=b.field(det, 'length'))
    fb.label('sa_nd')
    sl = b.call('logic.faction.MissionManager.getOperationNbSlots', mm)
    n, cs_s, cs_h, cs_m, sd, kt, low, lbk = _scan(fb, b, cx, fac, mm, lst, sl)
    nofb, fbk = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))  # fbk 1: the response took a protected op (every held one was)
    fb.op('Mov', dst=nofb, src=b.const('i32', 0))
    fb.op('Mov', dst=fbk, src=b.const('i32', 0))
    _surv_row(fb, b, cx, helpers, fac, mm, det, ndet, cs_s, cs_h, n, sl)
    # 1 release: no assassination detected, a Cell Search held
    fb.op('JSGt', a=ndet, b=b.const('i32', 0), offset='sa_det')
    fb.op('JSLte', a=cs_h, b=b.const('i32', 0), offset='sa_det')
    _throttle(fb, b, cx, 'opcell', fac, SURV_T, 'sa_det')
    _cancel(fb, b, cx, helpers, fac, mm, lst, cs_m, 'end', n, sl, ndet, 'sa_det', nofb)
    # 2 assassination response; while it is pending (no Cell Search yet) nothing else takes a slot
    fb.label('sa_det')
    fb.op('JSLte', a=ndet, b=b.const('i32', 0), offset='sa_bk')
    fb.op('JSGt', a=cs_s, b=b.const('i32', 0), offset='sa_bk')
    fb.op('JSGt', a=cs_h, b=b.const('i32', 0), offset='sa_bk')
    fb.op('JSLt', a=n, b=sl, offset='sa_end')  # a slot is free: vanilla buys the search into it
    victim = fb.reg(cx.t('logic.faction.Mission'))
    fb.op('Mov', dst=victim, src=lbk)
    fb.op('JNotNull', reg=victim, offset='sa_v')
    fb.op('Mov', dst=victim, src=low)
    fb.op('Mov', dst=fbk, src=b.const('i32', 1))
    fb.label('sa_v')
    fb.op('JNull', reg=victim, offset='sa_end')
    csq = fb.reg(cx.t('f64'))  # no cancel for a search Solari can't cover: the held op would be lost for nothing (opsurv `cq`)
    _cs_quote(fb, b, cx, mm, csq)
    fb.op('JSLt', a=csq, b=b.const('f64', 0), offset='sa_end')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)), b=csq, offset='sa_end')
    _throttle(fb, b, cx, 'opcell', fac, SURV_T, 'sa_end')
    _cancel(fb, b, cx, helpers, fac, mm, lst, victim, 'det', n, sl, ndet, 'sa_end', fbk)
    fb.op('JAlways', offset='sa_end')
    # 3 campaign: a base-kill member without a Supply Drop
    fb.label('sa_bk')
    bks.plan_level_below(fb, b, cx, fac, 2, 'sa_end')
    fb.op('JSGt', a=sd, b=b.const('i32', 0), offset='sa_kit')
    fb.op('JSLt', a=n, b=sl, offset='sa_kit')
    fb.op('JNull', reg=lbk, offset='sa_kit')
    _campaign_buyable(fb, b, cx, mm, fac, 'MSupplyDrop', 'sa_kit')
    _throttle(fb, b, cx, 'opbkd', fac, BKD_T, 'sa_kit')
    _cancel(fb, b, cx, helpers, fac, mm, lst, lbk, 'bkdrop', n, sl, ndet, 'sa_end', nofb)
    fb.op('JAlways', offset='sa_end')  # one cancellation per pass
    # 4 kit: the member that prepares it, Defense Breaches neither started nor held
    fb.label('sa_kit')
    fb.op('JSGt', a=kt, b=b.const('i32', 0), offset='sa_end')
    fb.op('JSLt', a=n, b=sl, offset='sa_end')  # a slot is free: vanilla buys it (loadouts.py ranks it first)
    fb.op('JNull', reg=lbk, offset='sa_end')
    kst = _state(fb, b, cx)
    kld = _bk_target(fb, b, cx, fac, 'sa_end')
    kpv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.LAND_L2), fb.dyn(fac))  # this member's own Landsraad 2 post
    fb.op('JNull', reg=kpv, offset='sa_end')
    kq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=kq, src=kpv)
    fb.op('Sub', dst=kq, a=b.field(kst, 'time'), b=kq)
    fb.op('JSGt', a=kq, b=b.const('f64', bks.PREP_FRESH), offset='sa_end')
    kit_preparer(fb, b, cx, kst, fac, kld, 'sa_end')
    kit_due(fb, b, cx, kst, fac, kld, 'sa_end')  # the kit is offered only when the strike is due (buying.py): no slot for it before
    _campaign_buyable(fb, b, cx, mm, fac, 'MDefenseSabotage', 'sa_end')
    _throttle(fb, b, cx, 'opkit', fac, BKD_T, 'sa_end')
    _cancel(fb, b, cx, helpers, fac, mm, lst, lbk, 'kitdrop', n, sl, ndet, 'sa_end', nofb)
    fb.label('sa_end')
    fb.end_try(g)
