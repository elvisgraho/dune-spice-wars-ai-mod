"""Raid launch pass (the `launch pass` of rules/raid.py, split out to keep both files under the size limit; no behavior
change): the candidate scan, force pick, test and the launch of one new raid, emitted into aimod_raid by `build_raid`."""
from rules import bkstate as bks
from rules.bkstate import plan_did
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target, _bk_target2, _claimed
from rules.strat import _has_action, _press_why
from rules.pressmode import PM_ANNEX, PM_LIBERATE, PM_PILLAGE
from rules.pressready import _launch_ready, _press_reach, _camp_live, _np_released
from rules.bkcamp.vstrike import vs_released, vs_yield
from rules.hegsrc import HS_RAID_W, leader_near
from rules.capcontest import _annex_soon, _forecast_capture, _forecast_lands_soon, annex_afford, annex_now, pa_near
from rules.joint import joint_launch
from rules.raidfear import fear_note, fear_pick
from rules.pillagecost import pillage_dear

RAID_FC_T = 75       # s: a raid's forecast window (the walk in and the 2-day pillage)
RAID_FC_T_OWN = 150  # s: ... against an owned village: the owner's whole stack comes to defend it (Liberate of Zay-dak, killplan
                     # 070433: 270k read at the launch, 806k at contact 9 s later: a 640k blob stood 493-542 from the village, just outside
                     # the 450 (RAID_FC_T x CONTEST_SPD) / REACT_R 480 count). The window is the radius of their side (forecast.py:
                     # clamped to FC_MAX_R 900); ours are the order's armies in full whatever the window
RAID_FC_ENTER = 1.2  # forecast entry for a raid (abort ABORT): bolder than ENTER (user: raids on enemies were too
                     # timid); the window already drops armies that can't come in time


def raid_fc_window(fb, b, cx, target):
    """f64 reg = the forecast window of a raid on `target` (entity reg): RAID_FC_T_OWN against a village somebody owns,
    RAID_FC_T for a neutral one. The launch's final gate and the walking abort (raid.py `weak`) read the same window."""
    u = _uid('rfw')
    w = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=w, src=b.const('f64', RAID_FC_T))
    ow = b.call('ent.Entity.get_owner', target)
    fb.op('JNull', reg=ow, offset=u + 'n')
    fb.op('Mov', dst=w, src=b.const('f64', RAID_FC_T_OWN))
    fb.label(u + 'n')
    return w


def _behind(fb, b, cx, state, fac, ve, nbh, skip):
    """Jump to `skip` (counting nbh) when ve lies behind another faction's main base as seen from our main base
    nearest to it: some main base M nearer our base B than ve is, with d(B, M) + d(M, ve) <= d(B, ve) x (1 +
    BEHIND_E) (M on the way: pillaging there means crossing or passing their land; no whole-map pillage tours).
    Not when one of our armies (no harvester) within RAID_R of ve already stands nearer to ve than M: it is past M,
    nothing to cross (user: Smugglers' 11 armies at Run-tar, 50 from Atreides' undefended Annawahad, left it alone:
    Annawahad lay 'behind' Arrakeen as seen from Tuek, match 2026-10-24 late)."""
    bd, d, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    an = fb.reg(cx.t('f64'))  # our nearest army to ve (within RAID_R; else far)
    fb.op('Mov', dst=an, src=b.const('f64', 1 << 30))
    la = _uid('ba')
    aarr, alen = _my_armies(fb, b, fac, la + 'x')
    ai = fb.reg(cx.t('i32'))
    aa = _army_loop(fb, b, aarr, alen, ai, la, la + 'x')
    fb.op('JNotNull', reg=b.field(aa, 'harvestComponent'), offset=la)
    fb.op('Mov', dst=q, src=b.call('ent.Entity.getDistTo', aa, ve))
    fb.op('JSGt', a=q, b=b.const('f64', RAID_R), offset=la)
    fb.op('JSGte', a=q, b=an, offset=la)
    fb.op('Mov', dst=an, src=q)
    fb.op('JAlways', offset=la)
    fb.label(la + 'x')
    be, me = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    k, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    zi = b.const('i32', 0)
    ok, lo, lf, lm = _uid('bok'), _uid('bo'), _uid('bf'), _uid('bm')
    fb.op('Mov', dst=bd, src=b.const('f64', 1 << 30))
    fb.op('Null', dst=be)
    mbs = b.field(fac, 'mainBases')
    fb.op('JNull', reg=mbs, offset=ok)
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(lo)
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset=lo + 'd')
    mb = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=mb, offset=lo)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset=lo)
    fb.op('Mov', dst=me, src=mb)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', ve, me))
    fb.op('JSGte', a=d, b=bd, offset=lo)
    fb.op('Mov', dst=bd, src=d)
    fb.op('Mov', dst=be, src=me)
    fb.op('JAlways', offset=lo)
    fb.label(lo + 'd')
    fb.op('JNull', reg=be, offset=ok)
    lim = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=lim, a=bd, b=_ratio(fb, b, 1 + BEHIND_E))
    facs = b.cast(fb.get(state, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=ok)
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(lf)
    fb.op('JSGte', a=k, b=b.field(facs, 'length'), offset=ok)
    of = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=of, offset=lf)
    fb.op('JEq', a=of, b=fac, offset=lf)
    ombs = b.field(of, 'mainBases')
    fb.op('JNull', reg=ombs, offset=lf)
    fb.op('Mov', dst=j, src=zi)
    b.loop_head(lm)
    fb.op('JSGte', a=j, b=b.field(ombs, 'length'), offset=lf)
    om = b.cast(b.call('hl.types.ArrayObj.getDyn', ombs, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=om, offset=lm)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', om), offset=lm)
    fb.op('Mov', dst=me, src=om)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', be, me))
    fb.op('JSGte', a=d, b=bd, offset=lm)  # not nearer to us than the village: not on the way
    fb.op('Mov', dst=q, src=b.call('ent.Entity.getDistTo', me, ve))
    fb.op('JSLt', a=an, b=q, offset=lm)  # one of our armies is already past M
    fb.op('Add', dst=q, a=q, b=d)
    fb.op('JSGt', a=q, b=lim, offset=lm)
    fb.op('Incr', dst=nbh)
    fb.op('JAlways', offset=skip)
    fb.label(ok)



def raid_launch(b, best_lib, big, cover_at, cx, de, defend, dfs, dy, enter, fac, fb, h, helpers, hh, home_m, homeown, i, idx, j, k, land, lib_s, lim, local, m, militia, mlen, ms, my_armies, neutral, ok, orders, orders_obj, own_t, p, pillage_s, pw, q, r, raid_r, raid_to, raidable, scores, sd, sqr, state, t, t_false, terrain, tf, threat, ve, vlib, y, ye, zero, zi):
    """The launch pass of aimod_raid (rules/raid.py module doc): emitted inline, same labels and registers as before."""
    _tick(fb, b, cx, t, START, 'end')
    # commit gap and defensive posture
    lastmap = _global_map(fb, b, cx, 'raid')
    retrymap = _fac_map(fb, b, cx, 'rlaunch', fac)  # our last launch or failed militia check per village
    # the director's press (rules/strat.py): annex mode = vanilla's siege takes it, never pillaged; pillage / liberate
    # mode = this rule takes it first (its annex-choice exclusion doesn't apply)
    pvd = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spv'), fb.dyn(fac))
    pan = fb.reg(cx.t('bool'))
    fb.op('SafeCast', dst=pan, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spa'), fb.dyn(fac)))
    pm_act = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pm_act, src=zi)
    pm_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spm'), fb.dyn(fac))
    fb.op('JNull', reg=pm_v, offset='pm_n')
    fb.op('SafeCast', dst=pm_act, src=pm_v)
    fb.label('pm_n')
    pref = fb.reg(cx.t('bool'))
    eff = fb.reg(cx.t('f64'))
    last = b.call('haxe.ds.ObjectMap.get', lastmap, fb.dyn(fac))
    lastf = fb.reg(cx.t('f64'))
    fb.op('JNull', reg=last, offset='gapok')
    fb.op('SafeCast', dst=lastf, src=last)
    fb.op('Sub', dst=lastf, a=t, b=lastf)
    _press_why(fb, b, cx, fac, 'gap')
    fb.op('JSLt', a=lastf, b=b.const('f64', RAID_GAP), offset='end')
    fb.label('gapok')
    fb.op('Call1', dst=dfs, fun=defend, arg0=fac)
    _press_why(fb, b, cx, fac, 'def')
    fb.op('JNotNull', reg=dfs, offset='end')
    # ... nor while a Defense order of ours holds armies (vanilla checkStructures: a fight at one of our structures,
    # siege or not): it takes the raid's armies (prio 5 > 1) seconds later, the raid relaunches next pass (Smugglers'
    # Hakhelon raids 49:40 / 51:00, emptied by Ey-bu Defenses 21 s / 3 s after launch, match 2026-10-04 19:14)
    dfo = b.field(b.field(b.field(0, 'controller'), 'aiOrders'), 'orders')
    fb.op('JNull', reg=dfo, offset='dfnok')
    dk, dix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=dk, src=b.field(dfo, 'length'))
    b.loop_head('dfl')
    fb.op('JSLte', a=dk, b=b.const('i32', 0), offset='dfnok')
    fb.op('Sub', dst=dk, a=dk, b=b.const('i32', 1))
    dor = b.as_a(b.call('hl.types.ArrayObj.getDyn', dfo, dk), 'logic.ai.AIOrder', 'dfl')
    fb.op('EnumIndex', dst=dix, value=b.field(dor, 'type'))
    fb.op('JNotEq', a=dix, b=b.const('i32', DEFENSE), offset='dfl')
    dou = b.field(dor, 'units')
    fb.op('JNull', reg=dou, offset='dfl')
    fb.op('JSLte', a=b.field(dou, 'length'), b=b.const('i32', 0), offset='dfl')
    _press_why(fb, b, cx, fac, 'dfn')
    _throttle(fb, b, cx, 'rdfn', fac, RAID_GAP, 'end')
    dnf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=dnf, src=b.field(dou, 'length'))
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', fb.string('refuse')),
                                         ('why', fb.string('dfn')), ('n', dnf)])
    fb.op('JAlways', offset='end')
    fb.label('dfnok')
    # vanilla's Annex fires within seconds (gauge >= RAID_GAUGE) and takes the armies of a raid launched now
    gauges = b.cast(fb.get(0, 'gauges'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=gauges, offset='gaugeok')
    gk = fb.reg(cx.t('String'))
    gv = fb.reg(cx.t('f64'))
    gi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=gi, src=b.const('i32', 0))
    b.loop_head('gl')
    fb.op('JSGte', a=gi, b=b.field(gauges, 'length'), offset='gaugeok')
    gg = b.call('hl.types.ArrayObj.getDyn', gauges, gi)
    fb.op('Incr', dst=gi)
    fb.op('JNull', reg=gg, offset='gl')
    fb.op('DynGet', dst=gk, obj=gg, field=cx.s('kind'))
    fb.op('JNull', reg=gk, offset='gl')
    fb.op('JNotEq', a=b.call('String.__compare', gk, fb.dyn(fb.string('Annexation'))), b=b.const('i32', 0), offset='gl')
    fb.op('DynGet', dst=gv, obj=gg, field=cx.s('value'))
    # ... unless it has stayed that full for RAID_GAUGE_T s (map `rgauge` = since when): its Annex isn't coming
    # (MissingResources / no army / no candidate: Smugglers' gauge sat at 85-99 for 7.5 min, every raid pass held)
    rgm = _global_map(fb, b, cx, 'rgauge')
    fb.op('JSGte', a=gv, b=b.const('f64', RAID_GAUGE), offset='gfull')
    b.call('haxe.ds.ObjectMap.remove', rgm, fb.dyn(fac))
    fb.op('JAlways', offset='gaugeok')
    fb.label('gfull')
    _press_why(fb, b, cx, fac, 'gauge')
    rgv = b.call('haxe.ds.ObjectMap.get', rgm, fb.dyn(fac))
    fb.op('JNotNull', reg=rgv, offset='gseen')
    b.call('haxe.ds.ObjectMap.set', rgm, fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset='end')
    fb.label('gseen')
    fb.op('SafeCast', dst=gv, src=rgv)
    fb.op('Sub', dst=gv, a=t, b=gv)
    fb.op('JSLt', a=gv, b=b.const('f64', RAID_GAUGE_T), offset='end')
    # ... but an Annex failing for lack of armies (map `anea`, rules/annexkeep.build_annex_wait: NotEnoughArmies /
    # ArmyNotStrongEnough / NoAvailableArmy within RAID_ANNEX_FRESH s) is coming once armies are free: no raid takes
    # them, for at most RAID_ANNEX_MAX s of that failure streak (user: Fremen's Zayras Annex found 2-3 free armies
    # 11:03-12:50 while raids on Hamah / Eydah / Larnih held 6-9 each; 11 of 30 raids launched within 30 s of such a
    # failure; then the Annex went to Had-fir with 8 armies walking 338)
    anv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'anea'), fb.dyn(fac))
    fb.op('JNull', reg=anv, offset='gaugeok')
    fb.op('SafeCast', dst=gv, src=anv)
    fb.op('Sub', dst=gv, a=t, b=gv)
    fb.op('JSGt', a=gv, b=b.const('f64', RAID_ANNEX_FRESH), offset='gaugeok')
    an0 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'anea0'), fb.dyn(fac))
    fb.op('JNull', reg=an0, offset='gaugeok')
    fb.op('SafeCast', dst=gv, src=an0)
    fb.op('Sub', dst=gv, a=t, b=gv)
    fb.op('JSGt', a=gv, b=b.const('f64', RAID_ANNEX_MAX), offset='gaugeok')
    _press_why(fb, b, cx, fac, 'await')
    _throttle(fb, b, cx, 'rawait', fac, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'refuse'), ('why', 'annexwait'),
                                         ('st', gv)])
    fb.op('JAlways', offset='end')
    fb.label('gaugeok')
    # director RECOVER (rules/strat.py, posture in map `spost`, set earlier in this tick): only a raid that IS a
    # recovery: every raid army has the village nearer than our land (the pillage refill replaces the walk home)
    # and the win is overwhelming (RAID_TO instead of ENTER)
    rec = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=rec, value=False)
    gate = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=gate, src=enter)
    rp = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spost'), fb.dyn(fac))
    fb.op('JNull', reg=rp, offset='norecover')
    rpi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=rpi, src=rp)
    fb.op('JNotEq', a=rpi, b=b.const('i32', RECOVER_POST), offset='norecover')
    fb.op('Bool', dst=rec, value=True)
    fb.op('Mov', dst=gate, src=raid_to)
    fb.label('norecover')
    on = b.field(orders, 'length')
    structs = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset='end')
    sn = b.field(structs, 'length')
    # vanilla's pillage candidates, every at-war owner's villages included: the desiredStatus gate is lifted for
    # this call only (map `rscan` faction -> now, read by strat_levers' getTargetStatus wrapper, stale next frame)
    scan = _global_map(fb, b, cx, 'rscan')
    b.call('haxe.ds.ObjectMap.set', scan, fb.dyn(fac), fb.dyn(t))
    cands = _new_array(fb, b, cx)
    b.call('logic.ai.$AIMilitary.getSiegeableVillages', cands, pillage_s, fac,
           b.call('$HAI.getDefaultStructureArgs', pillage_s))
    nodyn = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=nodyn)
    b.call('haxe.ds.ObjectMap.set', scan, fb.dyn(fac), nodyn)
    vn = b.field(cands, 'length')
    # shortlisted Liberate press (Stage 2): if Pillage's list omitted `pvd` while `spm` resolved PM_LIBERATE, inject it
    # only when vanilla's Liberate list admits it (`helpers['liblisted']`)
    fb.op('JNull', reg=pvd, offset='libinj_d')
    fb.op('JNotEq', a=pm_act, b=b.const('i32', PM_LIBERATE), offset='libinj_d')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', cands, pvd), offset='libinj_d')
    pvs = b.as_a(pvd, 'ent.Structure', 'libinj_d')
    fb.op('Call2', dst=ok, fun=helpers['liblisted'], arg0=fac, arg1=pvs)
    fb.op('JFalse', cond=ok, offset='libinj_d')
    b.call('hl.types.ArrayObj.push', cands, pvd)
    fb.op('Incr', dst=vn)
    fb.label('libinj_d')
    # vanilla's next Annex choices (as tryAnnexation -> tryAction picks them): never raided
    annex_s = fb.string('Annex')
    aargs = b.call('$HAI.getDefaultStructureArgs', annex_s)
    fb.op('JNotLt', a=b.call('logic.ai.AIMilitary.get_aggressiveness', 0),
          b=b.call('logic.ai.AIMilitary.getActionRequiredAggressivenessByKind', 0, fb.string('Annexation')),
          offset='aggr')
    fb.op('SetField', obj=aargs, field=cx.field(fb.regs[aargs], 'allowEnemy'), src=t_false)
    fb.label('aggr')
    ann = _new_array(fb, b, cx)
    # the Annex scan's reach (map `ascan`, rules/strat.py annex-reach: vanilla's Annex calls get ANNEX_ZONES more):
    # the same list vanilla's tryAction picks from, else a village 2 zones out that it is about to annex gets raided
    ascan = _global_map(fb, b, cx, 'ascan')
    b.call('haxe.ds.ObjectMap.set', ascan, fb.dyn(fac), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    b.call('logic.ai.$AIMilitary.getSiegeableVillages', ann, annex_s, fac, aargs)
    b.call('haxe.ds.ObjectMap.set', ascan, fb.dyn(fac), nodyn)
    choices = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=choices)
    ax = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=ax)
    sfn = cx.fn('logic.ai.$HScoring.structures')
    sc = fb.reg(cx.code.types[sfn.type.value].definition.ret.value)  # the scores, Null on the `noannex` path (annex_afford reads it)
    fb.op('Null', dst=sc)
    fb.op('JSLte', a=b.field(ann, 'length'), b=zi, offset='noannex')
    sat = [a.value for a in cx.code.types[sfn.type.value].definition.args]
    snull = []
    for n in (3, 4, 5):
        rrs = fb.reg(sat[n])
        fb.op('Null', dst=rrs)
        snull.append(rrs)
    fb.op('CallN', dst=sc, fun=scores, args=[ann, fac, annex_s] + snull)
    fb.op('JNull', reg=sc, offset='noannex')
    pmb = cx.fn('lib.$Extensions_pickMapBest_ent_Structure.pickMapBest')
    pat = [a.value for a in cx.code.types[pmb.type.value].definition.args]
    cnt, pnull = fb.reg(pat[1]), fb.reg(pat[2])
    fb.op('Null', dst=pnull)
    fb.op('ToDyn', dst=cnt, src=b.const('i32', RAID_KEEP))
    fb.op('Call3', dst=choices, fun=pmb.findex.value, arg0=sc, arg1=cnt, arg2=pnull)
    fb.op('JNull', reg=choices, offset='noannex')
    fb.op('JSLte', a=b.field(choices, 'length'), b=zi, offset='noannex')
    fb.op('Mov', dst=ax, src=b.cast(b.call('hl.types.ArrayObj.getDyn', choices, zi), 'ent.Entity'))
    fb.label('noannex')
    # Instill Fear (rules/raidfear.py): the neutral village our Annex wants next may be pillaged while Authority is short
    fzt = fb.reg(cx.t('ent.Entity'))
    fzd, fzk, fzo = (fb.reg(cx.t('f64')) for _ in range(3))
    fear_pick(fb, b, cx, fac, ax, fzt, fzd, fzk)
    fb.op('Mov', dst=fzo, src=zero)
    fcsoon = fb.reg(cx.t('bool'))  # ... and its capture lands within CAP_ANNEX_RACE_D days: we cannot Annex it first, a Pillage is the denial
    aaff, fcap = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))  # an Annex choice is paid for; this candidate is a leader forecast capture
    okc = _new_array(fb, b, cx)  # neutral villages we can annex now: affordable and an army reaches them (stuck-blocked ones too)
    annex_afford(fb, b, cx, helpers, fac, ann, sc, aaff, okc)  # aaff: one of them is scored (not stuck)
    aald = fb.reg(cx.t('ent.Faction'))  # the faction our victory response is about (the leader), Null when none
    fb.op('Mov', dst=aald, src=b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac)), 'ent.Faction'))

    need, dmin, dall, mh, ly = (fb.reg(cx.t('f64')) for _ in range(5))
    nr, nready = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    # armies near the village that fail only the supply budget (`ns`) / that the live campaign holds (`nh`): the split of `refuse ready`
    nsup, nhold = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    rej_ns, rej_nh = b.const('i32', 0), b.const('i32', 0)
    best = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=best)
    best_d, best_h, best_sd, best_tf = b.const('f64', 1 << 30), b.const('f64', 0), b.const('f64', 0), \
        b.const('f64', 1)
    best_hh, best_ms = b.const('f64', 0), b.const('f64', 0)
    # nearest refused candidate (logged when nothing launches): why, their armies / turrets / militia, our power
    hq, cq, mq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    rej = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=rej)
    rej_d = b.const('f64', 1 << 30)
    rej_h, rej_c, rej_mi, rej_m, rej_tf, rej_sd, rej_hh, rej_ms = (b.const('f64', 0) for _ in range(8))
    rej_nr, rej_n = b.const('i32', 0), b.const('i32', 0)
    # why the armies near the village are not ready, beyond `ns` / `nh` (independent counts; an army can be in several): `nf` fighting,
    # `nl` under RAID_LIFE, `nk` held by a claim above FREE_P or an emergency owner. Killplan 071904: Harkonnen `refuse ready` n 0 of nr 10
    # with ns 0 nh 0 for ~700 g, and the rows could not say which gate held them
    nfg, nlf, nck = (fb.reg(cx.t('i32')) for _ in range(3))
    rej_nf, rej_nl, rej_nk = (b.const('i32', 0) for _ in range(3))
    rej_why, rej_why_c = fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    why_ready, why_weak, why_home = fb.string('ready'), fb.string('weak'), fb.string('home')
    fb.op('Mov', dst=rej_why, src=why_ready)
    dash_s, sup_s, hold_s = fb.string('-'), fb.string('sup'), fb.string('hold')
    dash_d = fb.dyn(dash_s)
    arw, rej_arw = fb.reg(cx.t('String')), fb.reg(cx.t('String'))
    fb.op('Mov', dst=rej_arw, src=dash_s)
    nbh = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nbh, src=zi)
    # the pressed village's way through this pass (`prw`, logged by the press's drop row): in vanilla's list or not
    fb.op('JNull', reg=pvd, offset='prwd')
    _press_why(fb, b, cx, fac, 'nolist')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', cands, pvd), offset='prin')
    # not listed: getSiegeableVillages (Pillage args: considerOrders) skips a structure one of our own orders targets, so a
    # press that already became an order reads `own`, not `nolist` (REVERSING "getSiegeableVillages")
    pk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pk, src=b.field(orders, 'length'))
    b.loop_head('prk')
    fb.op('JSLte', a=pk, b=zi, offset='prwd')
    fb.op('Sub', dst=pk, a=pk, b=b.const('i32', 1))
    po = b.cast(b.call('hl.types.ArrayObj.getDyn', orders, pk), 'logic.ai.AIOrder')
    fb.op('JNull', reg=po, offset='prk')
    fb.op('JNotEq', a=fb.dyn(b.call('logic.ai.AIOrder.getTarget', po)), b=pvd, offset='prk')
    _press_why(fb, b, cx, fac, 'own')
    fb.op('JAlways', offset='prwd')
    fb.label('prin')
    _press_why(fb, b, cx, fac, 'pre')
    fb.label('prwd')
    # a pressed village counts and takes armies within the press reach (strat `_press_reach`), not RAID_R
    rr, best_rr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best_rr, src=raid_r)
    jqc, jt_true = fb.reg(cx.t('f64')), fb.reg(cx.t('bool'))  # joint press credit (rules/joint.py)
    fb.op('Mov', dst=jqc, src=zero)
    fb.op('Bool', dst=jt_true, value=True)
    jpr = fb.reg(cx.t('bool'))  # a partner presses / walks to this leader village: it ranks first for us too
    jcr = fb.reg(cx.t('bool'))  # the launched village takes the joint credit and records its launch (the press, or any leader village)

    fb.op('Mov', dst=i, src=zi)
    b.loop_head('v')
    fb.op('JSGte', a=i, b=vn, offset='vdone')
    v = b.cast(b.call('hl.types.ArrayObj.getDyn', cands, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=v, offset='v')
    fb.op('Mov', dst=ve, src=v)
    # neutral or at war with us, not a main base, nobody besieging it
    vo = b.call('ent.Entity.get_owner', ve)
    fb.op('JNull', reg=vo, offset='owner_ok')
    fb.op('JEq', a=vo, b=fac, offset='v')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, vo), offset='v')
    fb.label('owner_ok')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', v), offset='v')
    # a member of the coalition village strike (its own fresh `bcvsf` post names V) leaves the leader's other villages to the strike, as the
    # strat press does (bkcamp/vstrike.py `vs_yield`): a new occupation there would take the armies the strike needs at V; a village with an
    # order on it is no candidate, so an occupation under way finishes; neutral villages and other owners are unchanged
    # (the strat press's own pick is the exception: it already passed the press's yield, which lets a village our own power alone beats at
    # BK_PRESS stand; raid is its executor, so the pressed village is no candidate to skip: 125938 Smugglers pressed Tuoin, raid started it
    # at g6940.1 and the press dropped it `vs` 10 s later)
    fb.op('JNull', reg=vo, offset='vs_n')
    fb.op('JNull', reg=pvd, offset='vs_y')
    fb.op('JEq', a=fb.dyn(ve), b=pvd, offset='vs_n')
    fb.label('vs_y')
    vs_yield(fb, b, cx, fac, b.field(state, 'time'), vo, ve, 'v')
    fb.label('vs_n')
    sg = b.field(v, 'siege')
    fb.op('JNull', reg=sg, offset='v')
    fb.op('JNotNull', reg=b.field(sg, 'besiegingFaction'), offset='v')
    # not one our raid left less than RAID_RETRY s ago (aborted, or cancelled at once by vanilla)
    rl = b.call('haxe.ds.ObjectMap.get', retrymap, fb.dyn(ve))
    fb.op('JNull', reg=rl, offset='notrecent')
    fb.op('SafeCast', dst=q, src=rl)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', RAID_RETRY), offset='v')
    fb.label('notrecent')
    # not a village our own Underworld HQ exploits (a pillage devastates our income there)
    fb.op('JTrue', cond=b.call('ent.Structure.hasUWHeadquarters', v, fac), offset='v')
    fb.op('Bool', dst=fcsoon, value=False)
    fb.op('Bool', dst=fcap, value=False)  # set below on the not-pressed path; the pressed one skips it (reach reads it)
    fb.op('Bool', dst=pref, value=False)
    fb.op('JNull', reg=pvd, offset='notpress')
    fb.op('JNotEq', a=fb.dyn(ve), b=pvd, offset='notpress')
    _press_why(fb, b, cx, fac, 'annex')
    fb.op('JTrue', cond=pan, offset='v')  # pressed for Annex: the siege takes it
    fb.op('JEq', a=pm_act, b=b.const('i32', PM_ANNEX), offset='v')
    _press_why(fb, b, cx, fac, 'cand')
    fb.op('Bool', dst=pref, value=True)
    fb.op('JAlways', offset='mbdone')  # pressed for pillage / liberate: no annex-choice / bunker exclusion
    fb.label('notpress')
    # not behind another faction's main base (BEHIND_E): no pillage tours across the map (the director's press
    # target above is its own call)
    _behind(fb, b, cx, state, fac, ve, nbh, 'v')
    # the race (user: a coalition member's stacks go where they stop the leader, not into pillages that only feed its own loot): a
    # member of a base-kill plan (level >= 1, `_bk_target`) pillages a neutral village only when it is a step toward the leader,
    # nearer to one of the leader's villages than our land is (the refill carries the stack on; killplan 20261217-231522: Smugglers
    # pillaged Aldalus g3740, 449 from the nearest Atreides village against 403 from its land, 10 armies for 76 s; a pillage is
    # no denial: it leaves the village owned, REVERSING "Crafts Workshop reading", and Devastated blocks the partners' Annex
    # 20 days). The ranking below (BK_RAID_NEUTRAL) only orders what is left. Logs act=skip why=race
    fb.op('Bool', dst=fcap, value=False)
    fb.op('JNotNull', reg=vo, offset='race_ok')
    rcld = _bk_target(fb, b, cx, fac, 'race_ok')
    bks.plan_voluntary(fb, b, cx, fac, 'rc_real')
    fb.op('JAlways', offset='race_ok')  # voluntary target: never block neutral income raids
    fb.label('rc_real')
    # one of the leader's forecast captures (rules/capcontest.py) is never a race skip: the ranking below sends it nearer (cf4f37e
    # sat after this skip, which refused every one of them: killplan 20261218-000633 Sha-dud / Damwahad / Arn-Al'nit / Zay-dak,
    # 12-32 `skip race` rows each, then Atreides captured them). Any other neutral village while the base campaign is live
    # (muster / go / regroup of a member's campaign) pulls armies the base push needs and denies nothing: Smugglers' Pillages of
    # Sand-fir / Aldalus / Ara-Al'sud / Aranin g2500-3120 (2 of 4 Cancel, `kabort` g3095). Not a step either: a foothold the push
    # will use is held (`foot`) and annexed, never pillaged. With no live campaign (attrition) the step test below stays
    # (091121: any listed slot counts, not only one landing within the published finish `fin` 1-9 d against `c` 5-75 d: 14 race skips of
    # villages that were slots at the time. A neutral village an Atreides leader can Peaceful-Annex near its land, with the finish near,
    # is a denial candidate too, pa_near: Qal-ur, never a slot before g3020, took its +800 at g3450; it sets fcap, the leader-village
    # reach, and still yields to the live campaign's `rcamp` below. At peace with the leader the neutrals are free (released armies);
    # fcap keeps the denial reach there. Annex first when affordable (`ao_ok` below), else Pillage: only spare armies, `_launch_ready`)
    _forecast_capture(fb, b, cx, rcld, ve, 'rc_pn', False)
    fb.op('Bool', dst=fcap, value=True)
    _forecast_lands_soon(fb, b, cx, rcld, ve, 'fcs_n')
    fb.op('Bool', dst=fcsoon, value=True)
    fb.label('fcs_n')
    fb.op('JAlways', offset='race_ok')
    fb.label('rc_pn')
    pa_near(fb, b, cx, rcld, ve, v, fcap)
    _np_released(fb, b, cx, fac, rcld, 'race_ok')  # at peace with the leader (released armies): no race to run, neutrals are free
    fb.label('rc_nfc')
    rcb = fb.reg(cx.t('ent.Entity'))
    _camp_live(fb, b, cx, fac, rcld, 'rc_nl', rcb)
    _throttle(fb, b, cx, 'rrcamp', ve, 60, 'v')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', fb.string('skip')),
                                         ('why', fb.string('rcamp')), ('tgt', ve)])
    fb.op('JAlways', offset='v')
    fb.label('rc_nl')
    rcvs = b.call('ent.Faction.getVillages', rcld)
    fb.op('JNull', reg=rcvs, offset='race_ok')
    rck = fb.reg(cx.t('i32'))
    rcdv, rcdl, rcx = (fb.reg(cx.t('f64')) for _ in range(3))
    rcle = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=rck, src=zi)
    fb.op('Mov', dst=rcdv, src=b.const('f64', 1 << 30))   # the village's nearest leader village
    fb.op('Mov', dst=rcdl, src=b.const('f64', 1 << 30))   # our land's nearest leader village
    b.loop_head('race_l')
    fb.op('JSGte', a=rck, b=b.field(rcvs, 'length'), offset='race_c')
    fb.op('Mov', dst=rcle, src=b.cast(b.call('hl.types.ArrayObj.getDyn', rcvs, rck), 'ent.Entity'))
    fb.op('Incr', dst=rck)
    fb.op('JNull', reg=rcle, offset='race_l')
    fb.op('Mov', dst=rcx, src=b.call('ent.Entity.getDistTo', ve, rcle))
    fb.op('JSGte', a=rcx, b=rcdv, offset='race_m')
    fb.op('Mov', dst=rcdv, src=rcx)
    fb.label('race_m')
    fb.op('Call2', dst=rcx, fun=land, arg0=fac, arg1=rcle)
    fb.op('JSGte', a=rcx, b=rcdl, offset='race_l')
    fb.op('Mov', dst=rcdl, src=rcx)
    fb.op('JAlways', offset='race_l')
    fb.label('race_c')
    fb.op('JSLt', a=rcdv, b=rcdl, offset='race_ok')   # a step toward them: stays
    fb.op('JTrue', cond=fcap, offset='race_ok')       # a village the leader can Peaceful-Annex nearby (pa_near)
    _throttle(fb, b, cx, 'rrace', ve, 60, 'v')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', fb.string('skip')),
                                         ('why', fb.string('race')), ('tgt', ve)])
    fb.op('JAlways', offset='v')
    fb.label('race_ok')
    # an Annex choice is paid for (Authority stock >= its cost): a neutral village that is no forecast capture of the leader (it denies
    # nothing: Pillage leaves it owned by nobody and Devastated 20 d) takes no armies the Annex needs (Harkonnen g1490-1731: 5-6 armies
    # on Qadlulah / Qadwaz with 225-372 Authority banked, Annex c 141-304, `nolaunch` NoAvailableArmy). Fear target and enemy villages stay
    # a neutral village we can annex now (okc, stuck-blocked ones too; capcontest.annex_afford) is never pillaged unless it is the fear
    # target (Instill Fear: no Pillaged +100%) or a leader forecast capture (user: take it, don't pillage it; govlead 065454 Gdak / Qadlulah)
    # ... and not at all where the Annex cannot run now: a village the leader can take (`fcap`: a forecast capture, or one it can
    # Peaceful-Annex near its land, capcontest.pa_near) that is not among our next Annex picks (`choices` / `akeep` below keep those) is
    # pillaged, not held for an Annex that waits behind others or cannot launch (killplan 20261218-112940: `okc` held every neutral village
    # at Authority 500, 710 Fremen / 349 Harkonnen `skip annex`, no Pillage; Atreides Peaceful-Annexed 9 villages worth ~800 Hegemony each,
    # 1800 a special, 5 days each: a Pillage before the start devastates it 20 days, GENERAL "Siege actions")
    fb.op('JTrue', cond=fcsoon, offset='ao_ok')
    fb.op('JTrue', cond=fcap, offset='ao_ok')
    fb.op('JEq', a=ve, b=fzt, offset='ao_ok')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', okc, fb.dyn(ve)), offset='ao_ok')
    _throttle(fb, b, cx, 'raann', ve, 60, 'v')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', fb.string('skip')),
                                         ('why', fb.string('annex')), ('tgt', ve),
                                         ('au', b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))])
    fb.op('JAlways', offset='v')
    fb.label('ao_ok')
    # No blanket hold on every other village while some Annex choice is paid for (was `aa`, b9126b3, 283 of Smugglers' 291 skips in match
    # 140258: 8 pillage starts; enemy Hay-ur at cost 373 against Authority 66-77, neutral Hay-ur at 205 against 48-182). A Pillage takes no
    # Authority (it loots Solari: pillagecost.py) and the armies of a launching Annex are kept by the gauge hold, `annexwait` and the abort
    # why annex above; what a Pillage takes from an Annex is that village's own (Devastated 20 d, the Pillaged +100%): `ao` above and `dn`
    # below keep a village we can pay now, the `choices` hold below the ones we will pay for inside the loot's worth (pillage_dear)
    # not what we annex next
    fb.op('JNull', reg=choices, offset='nochoice')
    fb.op('JFalse', cond=b.call('hl.types.ArrayObj.contains', choices, fb.dyn(ve)), offset='nochoice')
    fb.op('JEq', a=ve, b=fzt, offset='nochoice')  # the fear target is fair game (raidfear.py)
    # ... held only while the Annex is real: an enemy village we can pay for now (annex_now), a neutral one the Pillage would make
    # dearer by more Hegemony than it loots (pillage_dear: Authority stock + production inside the window reaches its cost; Illicit
    # Methods / Instill Fear pay no penalty). Smugglers' enemy Hay-ur, top pick at 373 with Authority 66-77, was held all match
    fb.op('JNull', reg=vo, offset='chn')
    annex_now(fb, b, cx, helpers, fac, v, ve, _annex_soon(fb, b, cx, fac), 'nochoice')
    fb.op('JAlways', offset='v')
    fb.label('chn')
    pillage_dear(fb, b, cx, helpers, fac, v, ve, 'nochoice')
    fb.op('JAlways', offset='v')
    fb.label('nochoice')
    fb.op('JEq', a=ve, b=fzt, offset='akok')
    # ... nor what annex-keep listed as one of our Annex choices within AKEEP_T (a village sliding out of the top 3)
    akt = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'akeep', fac), fb.dyn(ve))
    fb.op('JNull', reg=akt, offset='akok')
    fb.op('SafeCast', dst=q, src=akt)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', AKEEP_T), offset='v')
    fb.label('akok')
    # not a village the Annex value just dropped as a plain lone candidate (map `alonev`): we still annex it once
    # the supply range grows; a pillage would devastate it and double our cost there
    alv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'alonev'), fb.dyn(ve))
    fb.op('JNull', reg=alv, offset='alok')
    fb.op('SafeCast', dst=q, src=alv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', ALONE_HOLD), offset='v')
    fb.label('alok')
    # not a neutral village a base-kill member's foothold / step scan holds as a candidate (map `bcffc`, rules/bkcamp/muster.py): a
    # pillage leaves it Devastated 20 days and no Annex there (killplan 190306: three footholds lost that way, Pm ~0 for 1100 s)
    fcv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_CAND), fb.dyn(ve))
    fb.op('JNull', reg=fcv, offset='fhok')
    fb.op('SafeCast', dst=q, src=fcv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', FOOT_HOLD), offset='fhok')
    vs_released(fb, b, cx, t, vo, ve, 'fhok')  # the strike village with no pack launched on it for a siege plus the walk: the raid (a Liberate) may take it
    _throttle(fb, b, cx, 'rfoot', ve, 60, 'v')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', fb.string('skip')),
                                         ('why', fb.string('foot')), ('tgt', ve)])
    fb.op('JAlways', offset='v')
    fb.label('fhok')
    # not a village on an uncontested deep-desert ring we are closing (aimod_ddclean: Fremen; a pillage would leave it
    # Devastated and double our Annex cost there: Fremen pillaged its own ring village Tsim-tah)
    vz = b.call('ent.Entity.get_zone', ve)
    fb.op('JNull', reg=vz, offset='noring')
    rcl = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=rcl, fun=helpers['ddclean'], arg0=fac, arg1=vz)
    fb.op('JTrue', cond=rcl, offset='v')
    # ... nor any neutral village on the ring of an unowned deep desert next to our land (Fremen / DeepDesert_
    # Surounded_GainControl; the Annex ring reach's test, strat.py), unless an enemy is too close (user): another
    # faction's main base within DD_BASE_R of it, or a hostile army at it (aimod_threat within LOCAL). Fremen pillaged
    # their ring villages Bir-dalus / Hadanim 3x each (match 2026-10-04 20:53)
    fb.op('JNotNull', reg=vo, offset='noring')
    rpk = b.cast(fb.get(fac, 'kind'), 'String')
    fb.op('JNull', reg=rpk, offset='rp_atb')
    fb.op('JEq', a=b.call('String.__compare', rpk, fb.dyn(fb.string('Fremen'))), b=b.const('i32', 0), offset='rp_go')
    fb.label('rp_atb')
    rph = cx.fn('ent.Object.hasAttribute')
    rpt = [a_.value for a_ in cx.code.types[rph.type.value].definition.args]
    rpo, rpr, rpf = fb.reg(rpt[0]), fb.reg(rpt[2]), fb.reg(rpt[3])
    fb.op('Mov', dst=rpo, src=fac)
    fb.op('Null', dst=rpr)
    fb.op('Null', dst=rpf)
    rpb = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=rpb, fun=rph.findex.value, arg0=rpo, arg1=b.const('i32', DD_ATB), arg2=rpr, arg3=rpf)
    fb.op('JFalse', cond=rpb, offset='noring')
    fb.label('rp_go')
    rpn = b.field(vz, 'neighbors')
    fb.op('JNull', reg=rpn, offset='noring')
    rpi, rpj = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rpi, src=b.const('i32', 0))
    b.loop_head('rp_d')
    fb.op('JSGte', a=rpi, b=b.field(rpn, 'length'), offset='noring')
    rdz = b.cast(b.call('hl.types.ArrayObj.getDyn', rpn, rpi), 'ent.Zone')
    fb.op('Incr', dst=rpi)
    fb.op('JNull', reg=rdz, offset='rp_d')
    fb.op('JFalse', cond=b.call('ent.Zone.isDeepDesert', rdz), offset='rp_d')
    fb.op('JNotNull', reg=b.field(rdz, 'owner'), offset='rp_d')
    rdn = b.field(rdz, 'neighbors')
    fb.op('JNull', reg=rdn, offset='rp_d')
    fb.op('Mov', dst=rpj, src=b.const('i32', 0))
    b.loop_head('rp_e')
    fb.op('JSGte', a=rpj, b=b.field(rdn, 'length'), offset='rp_d')
    rmz = b.cast(b.call('hl.types.ArrayObj.getDyn', rdn, rpj), 'ent.Zone')
    fb.op('Incr', dst=rpj)
    fb.op('JNull', reg=rmz, offset='rp_e')
    fb.op('JNotEq', a=b.field(rmz, 'owner'), b=fac, offset='rp_e')
    # on our ring: an enemy too close? (another faction's main base within DD_BASE_R, a hostile army at it)
    rpq = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=rpq, fun=threat, arg0=fac, arg1=ve, arg2=b.const('f64', LOCAL))
    fb.op('JSGt', a=rpq, b=b.const('f64', 0), offset='noring')
    rfs = b.cast(fb.get(_state(fb, b, cx), 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=rfs, offset='rp_keep')
    rk, rm = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rk, src=b.const('i32', 0))
    b.loop_head('rp_f')
    fb.op('JSGte', a=rk, b=b.field(rfs, 'length'), offset='rp_keep')
    rof = b.cast(b.call('hl.types.ArrayObj.getDyn', rfs, rk), 'ent.Faction')
    fb.op('Incr', dst=rk)
    fb.op('JNull', reg=rof, offset='rp_f')
    fb.op('JEq', a=rof, b=fac, offset='rp_f')
    rmbs = b.field(rof, 'mainBases')
    fb.op('JNull', reg=rmbs, offset='rp_f')
    fb.op('Mov', dst=rm, src=b.const('i32', 0))
    b.loop_head('rp_g')
    fb.op('JSGte', a=rm, b=b.field(rmbs, 'length'), offset='rp_f')
    rmb = b.cast(b.call('hl.types.ArrayObj.getDyn', rmbs, rm), 'ent.Entity')
    fb.op('Incr', dst=rm)
    fb.op('JNull', reg=rmb, offset='rp_g')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ve, rmb), b=b.const('f64', DD_BASE_R), offset='noring')
    fb.op('JAlways', offset='rp_g')
    fb.label('rp_keep')
    _throttle(fb, b, cx, 'rring', ve, 60, 'v')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', fb.string('skip')),
                                         ('why', fb.string('ring')), ('tgt', ve)])
    fb.op('JAlways', offset='v')
    fb.label('noring')
    # expansion room (user): while we own fewer than RAID_GROW_N villages, no neutral village within our Annex reach
    # + RAID_GROW_ZONES (vanilla's maxSupplyDistZones + ANNEX_ZONES + 1): a pillage leaves it Devastated 20 days and
    # doubles our Annex cost there (Harkonnen raided its 4 neutral neighbours at 2:30-4:20 and again the moment they
    # recovered, 14:10-16:00, and sat at 1 village); from RAID_GROW_N on, only our Annex choices are kept (above)
    fb.op('JNotNull', reg=vo, offset='grow_ok')
    fb.op('JSGte', a=b.field(b.call('ent.Faction.getVillages', fac), 'length'), b=b.const('i32', RAID_GROW_N),
          offset='grow_ok')
    fb.op('JNull', reg=vz, offset='grow_ok')
    gd = cx.fn('ent.Zone.getDistanceToPlayerTerritory')
    gdt = [x.value for x in cx.code.types[gd.type.value].definition.args]
    gpf, gtr = fb.reg(gdt[1]), fb.reg(gdt[2])
    fb.op('Mov', dst=gpf, src=fac)
    _box_true(fb, cx, gtr)  # considerAirfields is Null<Bool>: box it (a raw Bool there threw in the trap)
    gzd = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=gzd, fun=gd.findex.value, arg0=vz, arg1=gpf, arg2=gtr)
    gmx = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=gmx, src=b.field(0, 'maxSupplyDistZones'))
    fb.op('Add', dst=gmx, a=gmx, b=b.const('i32', ANNEX_ZONES + RAID_GROW_ZONES))
    fb.op('JSLte', a=gzd, b=gmx, offset='v')
    fb.label('grow_ok')
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('mb')
    fb.op('JSGte', a=j, b=sn, offset='mbdone')
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', structs, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=st, offset='mb')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', st), offset='mb')
    fb.op('Mov', dst=de, src=st)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ve, de), b=b.const('f64', BUNKER_R), offset='v')
    fb.op('JAlways', offset='mb')
    fb.label('mbdone')
    # not already one of our Military targets
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('o')
    fb.op('JSGte', a=j, b=on, offset='odone')
    o2 = b.cast(b.call('hl.types.ArrayObj.getDyn', orders, j), 'logic.ai.AIOrder')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=o2, offset='o')
    fb.op('EnumIndex', dst=idx, value=b.field(o2, 'type'))
    fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset='o')
    tt2 = b.field(o2, 'targetType')
    fb.op('JNull', reg=tt2, offset='o')
    fb.op('EnumIndex', dst=idx, value=tt2)
    fb.op('JNotEq', a=idx, b=b.const('i32', T_STRUCT), offset='o')
    fb.op('JEq', a=b.call('logic.ai.AIOrder.getTarget', o2), b=ve, offset='v')
    fb.op('JAlways', offset='o')
    fb.label('odone')
    # DMZ (rules/dmz.py): a border village of an at-war neighbour holding >= DMZ_WAR of them is liberated, not
    # pillaged (a pillage devastates it and doubles our Annex cost there); unaffordable: wait; Liberate not
    # available at all: left alone, unless the director pressed it for pillage
    # ... and any village of the base-kill leader (the strat press not in Annex mode, or a plain candidate: Liberate, never Pillage; a
    # Pillage is no denial and Devastates it for the partners too): Liberate or nothing
    fb.op('Bool', dst=vlib, value=False)
    rlead = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=rlead, value=False)
    fb.op('JFalse', cond=pref, offset='dmz_np')
    fb.op('JEq', a=pm_act, b=b.const('i32', PM_LIBERATE), offset='dmz_lb')
    fb.op('JEq', a=pm_act, b=b.const('i32', PM_PILLAGE), offset='dmz_t2')
    fb.label('dmz_np')
    fb.op('Call2', dst=ok, fun=helpers['dmzv'], arg0=fac, arg1=v)
    fb.op('JTrue', cond=ok, offset='dmz_lb')
    rpl = _bk_target(fb, b, cx, fac, 'dmz_t2')
    bks.plan_voluntary(fb, b, cx, fac, 'dmz_rpl')
    fb.op('JAlways', offset='dmz_t2')  # voluntary target: Pillage stays legal
    fb.label('dmz_rpl')
    fb.op('JEq', a=b.call('ent.Entity.get_owner', ve), b=rpl, offset='dmz_lh')
    fb.label('dmz_t2')
    # ... and of our second racer (`vtg2`, AI-POLICY "Two racers"): a Pillage cuts its Hegemony no more than the leader's
    rp2 = _bk_target2(fb, b, cx, fac, 'dmz_ok')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=rp2, offset='dmz_ok')
    fb.label('dmz_lh')
    fb.op('Bool', dst=rlead, value=True)
    fb.label('dmz_lb')
    _has_action(fb, b, cx, v, fac, 'Liberate', 'dmz_av', 'dmz_no')
    fb.label('dmz_av')
    lcf = cx.fn('ent.comp.SiegeComponent.getOccupationActionCost')
    lcn = fb.reg(cx.code.types[lcf.type.value].definition.args[2].value)
    fb.op('Null', dst=lcn)
    lcost = fb.reg(cx.code.types[lcf.type.value].definition.ret.value)
    fb.op('Call4', dst=lcost, fun=lcf.findex.value, arg0=b.field(v, 'siege'), arg1=lib_s, arg2=lcn, arg3=fac)
    lhf = cx.fn('logic.ai.AIController.hasResources')
    lhn = fb.reg(cx.code.types[lhf.type.value].definition.args[2].value)
    fb.op('Null', dst=lhn)
    fb.op('Call3', dst=ok, fun=lhf.findex.value, arg0=b.field(0, 'controller'), arg1=lcost, arg2=lhn)
    fb.op('JFalse', cond=ok, offset='v')  # can liberate, can't pay yet: wait (never pillage it meanwhile)
    fb.op('Bool', dst=vlib, value=True)
    fb.op('JAlways', offset='dmz_ok')
    fb.label('dmz_no')
    fb.op('JTrue', cond=rlead, offset='v')
    fb.op('JFalse', cond=pref, offset='v')
    fb.op('JEq', a=pm_act, b=b.const('i32', PM_LIBERATE), offset='v')
    fb.label('dmz_ok')
    fb.op('JFalse', cond=pref, offset='pmp_ok')
    fb.op('JTrue', cond=vlib, offset='pmp_ok')
    fb.op('JNotEq', a=pm_act, b=b.const('i32', PM_PILLAGE), offset='pmp_ok')
    _has_action(fb, b, cx, v, fac, 'Pillage', 'pmp_ok', 'v')
    fb.label('pmp_ok')
    # our raid force there (+ our turret cover), with the supply for the raid and the way home; our armies at home
    fb.op('Call2', dst=sd, fun=land, arg0=fac, arg1=ve)
    fb.op('Add', dst=lim, a=sd, b=home_m)
    cover_at(m, ve, True, atk=True)
    fb.op('Mov', dst=ms, src=zero)
    fb.op('Mov', dst=dmin, src=big)
    fb.op('Mov', dst=dall, src=big)
    fb.op('Mov', dst=nr, src=zi)
    fb.op('Mov', dst=nready, src=zi)
    fb.op('Mov', dst=nsup, src=zi)
    fb.op('Mov', dst=nhold, src=zi)
    for r_ in (nfg, nlf, nck):
        fb.op('Mov', dst=r_, src=zi)
    fb.op('Mov', dst=arw, src=dash_s)
    fb.op('Mov', dst=mh, src=zero)
    fb.op('Mov', dst=rr, src=raid_r)
    fb.op('JFalse', cond=pref, offset='rrd')
    _press_reach(fb, b, cx, fac, ve, rr)
    fb.label('rrd')
    # a leader forecast capture is reached like the leader's own village (BK_PRESS_R, BK_ATT_PRESS_R in attrition), not RAID_R: only spare
    # armies count (`_launch_ready` keeps the live campaign's), so the base push loses none (user: the denial must never stop the base
    # attack). killplan 20261218-071904: Yanit g2340-2770 (counted in `vheg` u1-u3 from g2340, 21 days ahead of its Peaceful Annex) had no
    # army within 400 of it: Smugglers 511, Fremen 690, Harkonnen 830 at best, so no raid row ever named it
    fb.op('JFalse', cond=fcap, offset='rrf')
    _press_reach(fb, b, cx, fac, ve, rr, fc=True)
    fb.label('rrf')
    y = _army_loop(fb, b, my_armies, mlen, k, 'y', 'ydone')
    fb.op('Mov', dst=ye, src=y)
    fb.op('Mov', dst=ly, src=big)
    fb.op('JNotNull', reg=b.field(y, 'harvestComponent'), offset='y')
    fb.op('Call2', dst=ly, fun=land, arg0=fac, arg1=ye)
    fb.op('JSGt', a=ly, b=lim, offset='yraid')
    fb.op('Call1', dst=p, fun=pw, arg0=y)
    fb.op('Add', dst=ms, a=ms, b=p)
    fb.label('yraid')
    fb.op('Mov', dst=dy, src=b.call('ent.Entity.getDistTo', y, ve))
    fb.op('JSGt', a=dy, b=rr, offset='y')
    fb.op('Incr', dst=nr)
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', y), offset='ynfg')
    fb.op('Incr', dst=nfg)
    fb.label('ynfg')
    fb.op('JSGte', a=b.call('ent.Entity.get_lifeRatio', y), b=_ratio(fb, b, RAID_LIFE), offset='ynlf')
    fb.op('Incr', dst=nlf)
    fb.label('ynlf')
    _claimed(fb, b, cx, y, b.const('f64', FREE_P), b.field(_state(fb, b, cx), 'time'), 'ynckh', 'yncke')
    fb.label('ynckh')
    fb.op('Incr', dst=nck)
    fb.label('yncke')
    fb.op('JSGte', a=dy, b=dall, offset='yall')
    fb.op('Mov', dst=dall, src=dy)
    fb.label('yall')
    # in a fight: micro holds it (a new order stalls in Regroup and, being a mission, keeps it chasing)
    _launch_ready(fb, b, cx, helpers, y, ve, sd, orders, raidable, 'yfail', 'ysup', 'yhold', long_occ=vlib)  # short raid vs 6-day Liberate supply
    fb.op('JFalse', cond=rec, offset='yrecok')
    fb.op('JSGt', a=dy, b=ly, offset='yfail')  # recovering: the village must be nearer than our land
    fb.label('yrecok')
    fb.op('Call1', dst=p, fun=pw, arg0=y)
    fb.op('Add', dst=m, a=m, b=p)
    fb.op('Incr', dst=nready)
    fb.op('JSGt', a=ly, b=lim, offset='ynh')
    fb.op('Add', dst=mh, a=mh, b=p)  # raid-ready and at home: leaves home if it joins
    fb.label('ynh')
    fb.op('JSGte', a=dy, b=dmin, offset='y')
    fb.op('Mov', dst=dmin, src=dy)
    fb.op('JAlways', offset='y')
    fb.label('yfail')
    fb.op('JNotEq', a=b.call('String.__compare', arw, dash_d), b=zi, offset='y')
    fb.op('CallN', dst=arw, fun=helpers['raidwhy'], args=[y, orders, rec, dy, ly])
    fb.op('JAlways', offset='y')
    fb.label('ysup')
    fb.op('Incr', dst=nsup)
    fb.op('JNotEq', a=b.call('String.__compare', arw, dash_d), b=zi, offset='y')
    fb.op('Mov', dst=arw, src=sup_s)
    fb.op('JAlways', offset='y')
    fb.label('yhold')
    fb.op('Incr', dst=nhold)
    fb.op('JNotEq', a=b.call('String.__compare', arw, dash_d), b=zi, offset='y')
    fb.op('Mov', dst=arw, src=hold_s)
    fb.op('JAlways', offset='y')
    fb.label('ydone')
    fb.op('JSGt', a=nr, b=zi, offset='nrnear')
    fb.op('JFalse', cond=pref, offset='v')  # none of ours near it
    _press_why(fb, b, cx, fac, 'far')
    fb.op('JAlways', offset='v')
    fb.label('nrnear')
    fb.op('Mov', dst=hq, src=zero)
    fb.op('Mov', dst=cq, src=zero)
    fb.op('Mov', dst=mq, src=zero)
    fb.op('Mov', dst=hh, src=zero)
    fb.op('Mov', dst=tf, src=b.const('f64', 1))
    fb.op('Mov', dst=rej_why_c, src=why_ready)
    fb.op('JSGte', a=dmin, b=big, offset='refuse')  # armies near it, none raid-ready (life / supply budget)
    # their side: the forecast's (common._fc_theirs: who can come within REACT_R's walk, the owner's known armies,
    # turrets covering it, its militia; hq logs it whole) + other raiders at it; cq / mq (cover, militia + raiders)
    # also size the local gate below
    _fc_theirs(fb, b, cx, helpers, fac, ve, hq)
    cover_at(cq, ve, False, target=True)
    fb.op('Call1', dst=mq, fun=militia, arg0=v)
    fb.op('Call3', dst=q, fun=neutral, arg0=fac, arg1=ve, arg2=local)  # other raiders at it: counted as militia
    fb.op('Add', dst=mq, a=mq, b=q)
    fb.op('Add', dst=h, a=hq, b=q)
    fb.op('Call2', dst=tf, fun=terrain, arg0=fac, arg1=b.call('ent.Entity.get_zone', ve))
    # gate x what is at the village (armies within LOCAL, turrets, militia, raiders); armies only within REACT_R
    # count at RAID_FAR: they come only with ENTER x our raid (our own contest rule), and if they come the abort pass
    # pulls the pillage out (Smugglers refused Anna-Al'dad for 6 min: Atreides' whole 300k idling in Arrakeen 390
    # away, 329k vs 1.5 x 333k)
    hloc = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=hloc, fun=threat, arg0=fac, arg1=ve, arg2=local)
    fb.op('Add', dst=hloc, a=hloc, b=cq)
    fb.op('Add', dst=hloc, a=hloc, b=mq)
    fb.op('Mul', dst=q, a=hloc, b=gate)
    fb.op('SDiv', dst=q, a=q, b=tf)
    fb.op('Mov', dst=rej_why_c, src=why_weak)
    # joint press (rules/joint.py): the pressed village counts the power of the other plan members pressing it too
    # ... for the leader's villages too, press or not (killplan 052625: Fremen's Rab-Al'mon read weak 389k vs ~640k while Smugglers
    # and Harkonnen refused other leader villages alone): only partners pressing it or already walking to it count (pressing=True)
    fb.op('Bool', dst=jpr, value=False)
    fb.op('JTrue', cond=pref, offset='rj_c')
    fb.op('JFalse', cond=rlead, offset='rj_n')
    fb.label('rj_c')
    fb.op('Call3', dst=jqc, fun=helpers['joint'], arg0=fac, arg1=ve, arg2=jt_true)
    fb.op('Add', dst=m, a=m, b=jqc)
    fb.op('JSLte', a=jqc, b=zero, offset='rj_n')
    fb.op('Bool', dst=jpr, value=True)
    fb.label('rj_n')
    fb.op('JSLt', a=m, b=q, offset='refuse')
    # an at-war village: its owner defends it (not "may come"): the whole side at RAID_OWNED_FAR (was ENTER), not RAID_FAR
    # (Smugglers' Liberate of Fremen's Nunesek 46:40 started at 408k vs 355k, lost 3 armies in 15 s when they came)
    fq = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=fq, src=_ratio(fb, b, RAID_FAR))
    fb.op('JNull', reg=b.call('ent.Entity.get_owner', ve), offset='rf_n')
    # ... at RAID_OWNED_FAR (user: too safe harassing enemies; Fremen skipped Smugglers' Ad-Al'lab at 390k vs
    # 267k armies within REACT_R + 100k turrets + 41k militia, x 1.5 / 0.8 terrain = 765k, and pillaged neutral
    # Sin-Al'in instead, match 2026-10-04 21:1x); what stands at the village still needs ENTER (above)
    fb.op('Mov', dst=fq, src=_ratio(fb, b, RAID_OWNED_FAR))
    fb.label('rf_n')
    fb.op('Mul', dst=q, a=h, b=fq)
    fb.op('SDiv', dst=q, a=q, b=tf)
    fb.op('JSLt', a=m, b=q, offset='refuse')
    # home race: hostile armies nearer our land than the raid must be held by what stays home. The raid takes
    # about RAID_TO x their side (the launch sizing), at most the raid-ready power standing at home (mh); the
    # launch re-checks with the armies actually picked
    # off (user): only an attack on our structures holds raids back (the `defend` gate at the start pass)
    fb.op('Mov', dst=hh, src=zero)
    fb.op('JSLte', a=hh, b=zero, offset='pass')
    fb.op('Mul', dst=need, a=h, b=raid_to)
    fb.op('SDiv', dst=need, a=need, b=tf)
    fb.op('JSLte', a=need, b=mh, offset='take')
    fb.op('Mov', dst=need, src=mh)
    fb.label('take')
    fb.op('Sub', dst=ms, a=ms, b=need)
    fb.op('JSGte', a=ms, b=zero, offset='msok')
    fb.op('Mov', dst=ms, src=zero)
    fb.label('msok')
    fb.op('Mul', dst=q, a=ms, b=own_t)
    fb.op('Mul', dst=r, a=hh, b=enter)
    fb.op('Mov', dst=rej_why_c, src=why_home)
    fb.op('JSLt', a=q, b=r, offset='refuse')
    fb.label('pass')
    fb.op('Mov', dst=eff, src=dmin)  # the pressed village wins over any other candidate
    # urgent base-kill plan (we are a member, level >= 1, the leader's ETA <= BK_URG_ETA): the leader's villages
    # count BK_RAID_LEADER x nearer, neutral ones BK_RAID_NEUTRAL x farther (user 2026-10-24: in attrition Smugglers
    # pillaged neutral Ash-Al'dak / Ayn-wahad while Atreides stood 1 day from winning; bleed the leader instead)
    rul = _bk_target(fb, b, cx, fac, 'ru_d')
    rbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkv'), fb.dyn(fac))
    fb.op('JNull', reg=rbv, offset='ru_d')
    rbi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=rbi, src=rbv)
    fb.op('JSLt', a=rbi, b=b.const('i32', 1), offset='ru_d')
    rbe = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bke'), fb.dyn(rul))
    fb.op('JNull', reg=rbe, offset='ru_d')
    rbq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rbq, src=rbe)
    fb.op('JSGt', a=rbq, b=b.const('f64', BK_URG_ETA), offset='ru_d')
    rvo = b.call('ent.Entity.get_owner', ve)
    fb.op('JNotNull', reg=rvo, offset='ru_own')
    fb.op('Mul', dst=eff, a=eff, b=_ratio(fb, b, BK_RAID_NEUTRAL))
    fb.op('JAlways', offset='ru_d')
    fb.label('ru_own')
    fb.op('JNotEq', a=rvo, b=rul, offset='ru_d')
    fb.op('Mul', dst=eff, a=eff, b=_ratio(fb, b, BK_RAID_LEADER))
    fb.label('ru_d')
    # the same for a village of our second racer (`vtg2`, AI-POLICY "Two racers"), by its own finish: a racer within BK_URG_ETA days of 30k
    ru2 = _bk_target2(fb, b, cx, fac, 'ru2_d')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=ru2, offset='ru2_d')
    rbe2 = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bke'), fb.dyn(ru2))
    fb.op('JNull', reg=rbe2, offset='ru2_d')
    rbq2 = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rbq2, src=rbe2)
    fb.op('JSGt', a=rbq2, b=b.const('f64', BK_URG_ETA), offset='ru2_d')
    fb.op('Mul', dst=eff, a=eff, b=_ratio(fb, b, BK_RAID_LEADER))
    fb.label('ru2_d')
    # the leader's next captures (hegfinish.py `vhu1`-`vhu3` with verdict 1 / 3, the forecast of the villages its Hegemony will land): a
    # neutral one a plan member (level >= 1) can pillage ranks CAP_RAID_W x nearer, at any leader ETA. A Pillage leaves it Devastated =
    # Untargetable 20 days (REVERSING), so the leader cannot siege it meanwhile: the denial a member too weak for the base can still
    # make (killplan 20261217-233212: Atreides took Birnin g2286 and Tab-Al'nun g2412, neutral, 150 from its villages, nobody went)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', ve), offset='cc_d')
    ccl = _bk_target(fb, b, cx, fac, 'cc_d')
    _forecast_capture(fb, b, cx, ccl, ve, 'cc_d', False)
    fb.op('Mul', dst=eff, a=eff, b=_ratio(fb, b, CAP_RAID_W))
    leader_near(fb, b, cx, ccl, 'cc_d')  # the leader holds HS_HEG (rules/hegsrc.py): its slot outranks every other village
    fb.op('Mul', dst=eff, a=eff, b=_ratio(fb, b, HS_RAID_W / CAP_RAID_W))
    fb.label('cc_d')
    # a leader village a partner presses or walks to ranks JOINT_PREF x nearer (the strat pick's shared rank): the members' presses meet
    fb.op('JFalse', cond=jpr, offset='jp_d')
    fb.op('Mul', dst=eff, a=eff, b=_ratio(fb, b, JOINT_PREF))
    fb.label('jp_d')
    fb.op('JFalse', cond=pref, offset='noeff')
    fb.op('Mov', dst=eff, src=zero)
    fb.label('noeff')
    fb.op('JSGte', a=eff, b=best_d, offset='v')
    # the candidate that would become the launch target: a neutral village we can annex now (capcontest.annex_now: cost within the
    # Authority stock + RAID_ANNEX_SOON s of production, an army reaches it) is never pillaged, whether or not vanilla's Annex scan
    # listed or scored it (`okc` above reads that scan: Harkonnen's Sand-fir / Hal-Al'fir, killplan 082449, were dropped by the
    # denial reading, unscored and not stuck, so `okc` was empty). Same exceptions as `ao_ok`: the fear target, a live leader capture,
    # the press. Run only here (per candidate that outranks the best so far), not for every village in the list: it walks a path
    # an enemy village too, when we can pay its Annex now (the leader's stays the denial play; `aa` held every enemy village before)
    fb.op('JNull', reg=vo, offset='dn_n')
    fb.op('JNull', reg=aald, offset='dn_o')
    fb.op('JEq', a=vo, b=aald, offset='dn_ok')
    fb.label('dn_o')
    fb.label('dn_n')
    fb.op('JTrue', cond=pref, offset='dn_ok')
    fb.op('JTrue', cond=fcsoon, offset='dn_ok')
    fb.op('JTrue', cond=fcap, offset='dn_ok')  # a leader capture that is not our next pick (the choices skip above ran): denial, no Annex to protect
    fb.op('JEq', a=ve, b=fzt, offset='dn_ok')
    fb.op('JNull', reg=vo, offset='dn_nn')
    annex_now(fb, b, cx, helpers, fac, v, ve, _annex_soon(fb, b, cx, fac), 'dn_ok')
    fb.op('JAlways', offset='dn_lg')
    fb.label('dn_nn')
    annex_now(fb, b, cx, helpers, fac, v, ve, _annex_soon(fb, b, cx, fac), 'dn_dear')
    fb.label('dn_lg')
    _throttle(fb, b, cx, 'raann', ve, 60, 'v')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', fb.string('skip')),
                                         ('why', fb.string('annex')), ('tgt', ve),
                                         ('au', b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))])
    fb.op('JAlways', offset='v')
    # an Annex payable later is weighed too (rules/pillagecost.py: the Pillaged +100% against the loot, in Hegemony; the same
    # exceptions as above reached here already); a refusal logs why=pillcost
    fb.label('dn_dear')
    pillage_dear(fb, b, cx, helpers, fac, v, ve, 'dn_ok')
    fb.op('JAlways', offset='v')
    fb.label('dn_ok')
    for dst, src in ((best, ve), (best_d, eff), (best_h, h), (best_sd, sd), (best_tf, tf),
                     (best_hh, hh), (best_ms, ms), (best_lib, vlib), (best_rr, rr)):
        fb.op('Mov', dst=dst, src=src)
    fb.op('JAlways', offset='v')
    fb.label('refuse')
    fb.op('JFalse', cond=pref, offset='refpd')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'prw'), fb.dyn(fac), fb.dyn(rej_why_c))
    fb.label('refpd')
    fb.op('JSGte', a=dall, b=rej_d, offset='v')
    for dst, src in ((rej, ve), (rej_d, dall), (rej_h, hq), (rej_c, cq), (rej_mi, mq), (rej_m, m), (rej_tf, tf),
                     (rej_sd, sd), (rej_nr, nr), (rej_n, nready), (rej_ns, nsup), (rej_nh, nhold), (rej_nf, nfg), (rej_nl, nlf), (rej_nk, nck), (rej_why, rej_why_c), (rej_arw, arw), (rej_hh, hh),
                     (rej_ms, ms)):
        fb.op('Mov', dst=dst, src=src)
    fb.op('JAlways', offset='v')
    fb.label('vdone')
    # refused: logged when nothing launches, and when a nearer candidate was refused than the one launched (Fremen
    # next to Hadwaz raided Zay-waz, 262 away, and the reason Hadwaz failed was never logged)
    fb.op('JNull', reg=rej, offset='rlogd')
    fb.op('JNull', reg=best, offset='rlog')
    fb.op('JSGte', a=rej_d, b=best_d, offset='rlogd')
    fb.label('rlog')
    _throttle(fb, b, cx, 'raidx', fac, RAID_GAP, 'rlogd')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'refuse'), ('why', rej_why),
                                         ('tgt', rej), ('H', rej_h), ('C', rej_c), ('Mi', rej_mi), ('M', rej_m),
                                         ('tf%', rej_tf), ('nr', rej_nr), ('n', rej_n), ('ns', rej_ns), ('nh', rej_nh), ('nf', rej_nf), ('nl', rej_nl), ('nk', rej_nk), ('dm', rej_d),
                                         ('sd', rej_sd), ('hh', rej_hh), ('ms', rej_ms), ('ax', ax), ('nc', vn),
                                         ('rec', rec), ('alt', best), ('bh', nbh), ('arw', rej_arw)])
    fb.label('rlogd')
    fb.op('JNotNull', reg=best, offset='launch')
    fb.op('JAlways', offset='end')
    fb.label('launch')
    prs = fb.reg(cx.t('bool'))  # the launched village is the director's press: press -> order lag in the row
    pag = fb.reg(cx.t('f64'))
    fb.op('Bool', dst=prs, value=False)
    fb.op('Mov', dst=pag, src=zero)
    fb.op('JNull', reg=pvd, offset='prld')
    fb.op('JNotEq', a=fb.dyn(best), b=pvd, offset='prld')
    _press_why(fb, b, cx, fac, 'late')
    fb.op('Bool', dst=prs, value=True)
    fb.op('SafeCast', dst=pag, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spt'), fb.dyn(fac)))
    fb.op('Sub', dst=pag, a=t, b=pag)
    fb.label('prld')
    fb.op('Mov', dst=jcr, src=prs)
    jlt = _bk_target(fb, b, cx, fac, 'jcr_d')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', best), b=jlt, offset='jcr_d')
    fb.op('Bool', dst=jcr, value=True)
    fb.label('jcr_d')

    # launch: the nearest raid-ready armies in reach until RAID_TO x their side (at least one)
    fb.op('Mul', dst=need, a=best_h, b=raid_to)
    fb.op('SDiv', dst=need, a=need, b=best_tf)
    cover_at(m, best, True, atk=True)
    fb.op('JFalse', cond=jcr, offset='rl_n')  # the press / a leader village: the other members' power there counts toward the force
    fb.op('Call3', dst=jqc, fun=helpers['joint'], arg0=fac, arg1=best, arg2=jt_true)
    fb.op('Add', dst=m, a=m, b=jqc)
    fb.label('rl_n')
    arr = _new_array(fb, b, cx)
    ny = fb.reg(cx.t('ent.Army'))
    nd = fb.reg(cx.t('f64'))
    b.loop_head('sel')
    fb.op('Null', dst=ny)
    fb.op('Mov', dst=nd, src=big)
    y = _army_loop(fb, b, my_armies, mlen, k, 'g', 'gdone')
    fb.op('JNotNull', reg=b.field(y, 'harvestComponent'), offset='g')
    fb.op('Mov', dst=dy, src=b.call('ent.Entity.getDistTo', y, best))
    fb.op('JSGt', a=dy, b=best_rr, offset='g')
    fb.op('JSGte', a=dy, b=nd, offset='g')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', arr, fb.dyn(y)), offset='g')
    # the first army picked walks (flyers can't occupy; nearest-first would otherwise pick a lone ship every time)
    fb.op('JSGt', a=b.field(arr, 'length'), b=zi, offset='gfly')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', y), offset='g')
    fb.label('gfly')
    _launch_ready(fb, b, cx, helpers, y, best, best_sd, orders, raidable, 'g', long_occ=best_lib)
    fb.op('JFalse', cond=rec, offset='grecok')
    fb.op('Mov', dst=ye, src=y)
    fb.op('Call2', dst=q, fun=land, arg0=fac, arg1=ye)
    fb.op('JSGt', a=dy, b=q, offset='g')  # recovering: the village must be nearer than our land
    fb.label('grecok')
    fb.op('Mov', dst=ny, src=y)
    fb.op('Mov', dst=nd, src=dy)
    fb.op('JAlways', offset='g')
    fb.label('gdone')
    fb.op('JNull', reg=ny, offset='seldone')
    b.call('hl.types.ArrayObj.push', arr, fb.dyn(ny))
    fb.op('Call1', dst=p, fun=pw, arg0=ny)
    fb.op('Add', dst=m, a=m, b=p)
    fb.op('JSLt', a=m, b=need, offset='sel')
    # square law vs its militia (rules/sqlaw.py): keep picking until SQ_MIN
    bst = fb.reg(cx.t('ent.Structure'))
    fb.op('Mov', dst=bst, src=b.cast(fb.dyn(best), 'ent.Structure'))
    sqv = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=sqv, fun=sqr, arg0=arr, arg1=bst)
    sqm = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sqm, src=_ratio(fb, b, SQ_MIN))
    _nbump(fb, b, cx, fac, best, sqm)  # a neutral village whose militia beat us lately: a little more
    fb.op('JSLt', a=sqv, b=sqm, offset='sel')
    fb.label('seldone')
    fb.op('JSLte', a=b.field(arr, 'length'), b=zi, offset='end')
    fb.op('Mov', dst=bst, src=b.cast(fb.dyn(best), 'ent.Structure'))
    fb.op('Call2', dst=sqv, fun=sqr, arg0=arr, arg1=bst)
    fb.op('Mov', dst=sqm, src=_ratio(fb, b, SQ_MIN))
    _nbump(fb, b, cx, fac, best, sqm)
    fb.op('JSGte', a=sqv, b=sqm, offset='sq_ok')
    b.call('haxe.ds.ObjectMap.set', retrymap, fb.dyn(best), fb.dyn(t))  # not this village again for RAID_RETRY
    _throttle(fb, b, cx, 'raidx', fac, RAID_GAP, 'end')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'refuse'), ('why', 'sq'), ('tgt', best),
                                         ('sq%', sqv), ('M', m), ('H', best_h), ('n', b.field(arr, 'length'))])
    fb.op('JAlways', offset='end')
    fb.label('sq_ok')
    # flyers can't occupy (Unit.isFlying: ships, frigates): a pick of flyers only would stand at the village forever
    ga = fb.reg(cx.t('i32'))
    gi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ga, src=zi)
    gy = _army_loop(fb, b, arr, b.field(arr, 'length'), gi, 'gnd', 'gnddone')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', gy), offset='gnd')
    fb.op('Incr', dst=ga)
    fb.label('gnddone')
    fb.op('JSGt', a=ga, b=zi, offset='gndok')
    _throttle(fb, b, cx, 'raidx', fac, RAID_GAP, 'end')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'refuse'), ('why', 'air'), ('tgt', best),
                                         ('n', b.field(arr, 'length'))])
    fb.op('JAlways', offset='end')
    fb.label('gndok')
    # home race with the armies actually picked (the candidate test estimated them)
    fb.op('JSLte', a=best_hh, b=zero, offset='homeok')
    fb.op('Add', dst=lim, a=best_sd, b=home_m)
    fb.op('Call3', dst=best_ms, fun=homeown, arg0=fac, arg1=lim, arg2=arr)
    fb.op('Mul', dst=q, a=best_ms, b=own_t)
    fb.op('Mul', dst=r, a=best_hh, b=enter)
    fb.op('JSGte', a=q, b=r, offset='homeok')
    _throttle(fb, b, cx, 'raidx', fac, RAID_GAP, 'end')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'refuse'), ('why', 'home'),
                                         ('tgt', best), ('H', best_h), ('M', m), ('n', b.field(arr, 'length')),
                                         ('dm', best_d), ('sd', best_sd), ('hh', best_hh), ('ms', best_ms),
                                         ('ax', ax), ('nc', vn)])
    fb.op('JAlways', offset='end')
    fb.label('homeok')
    # the press: partners whose press on this village launched earlier are due there later than ours would be: wait so
    # the members arrive together (rules/joint.py aimod_jsync; the wait ends when their due time comes)
    fb.op('JFalse', cond=jcr, offset='syncok')
    jhold = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=jhold, fun=helpers['jsync'], arg0=fac, arg1=best, arg2=arr)
    fb.op('JSLte', a=jhold, b=zero, offset='syncok')
    _throttle(fb, b, cx, 'raidx', fac, RAID_GAP, 'end')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'refuse'), ('why', 'sync'), ('tgt', best),
                                         ('dly', jhold), ('n', b.field(arr, 'length'))])
    fb.op('JAlways', offset='end')
    fb.label('syncok')
    # the battle forecast with the armies picked (rules/forecast.py): what can be at the
    # village within RAID_FC_T (the walk and the pillage) at full weight, against them; the walking abort below uses
    # the same measure at ABORT. The candidate test above stays a cheap filter
    fbe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=fbe, src=best)
    rfc = fb.reg(cx.t('f64'))
    t_atk = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_atk, value=True)
    fb.op('CallN', dst=rfc, fun=helpers['forecast'], args=[fac, fbe, raid_fc_window(fb, b, cx, fbe), t_atk, arr])
    fb.op('JFalse', cond=jcr, offset='rjf_n')  # the press / a leader village: the forecast's our side + the other members' power there
    fb.op('Call3', dst=jqc, fun=helpers['joint'], arg0=fac, arg1=fbe, arg2=jt_true)
    fb.op('JSLte', a=jqc, b=zero, offset='rjf_n')
    jfo, jft = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _fc_sides(fb, b, cx, fac, jfo, jft, 'rjf_n')
    fb.op('JSLte', a=jft, b=zero, offset='rjf_n')
    fb.op('Add', dst=jfo, a=jfo, b=jqc)
    fb.op('SDiv', dst=rfc, a=jfo, b=jft)
    fb.label('rjf_n')
    fb.op('JSGte', a=rfc, b=_ratio(fb, b, RAID_FC_ENTER), offset='fcok')
    _throttle(fb, b, cx, 'raidx', fac, RAID_GAP, 'end')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'refuse'), ('why', 'fc'), ('tgt', best),
                                         ('fc%', rfc), ('M', m), ('n', b.field(arr, 'length'))])
    fb.op('JAlways', offset='end')
    fb.label('fcok')
    # task board (rules/board.py, shadow)
    _bd = fb.reg(cx.t('bool'))
    _bk = fb.reg(cx.t('String'))
    fb.op('Mov', dst=_bk, src=fb.string('raid'))
    _bT = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=_bT, src=b.const('f64', 0))
    _ba = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Mov', dst=_ba, src=arr)
    _bq = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=_bq, value=True)
    _be = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=_be, src=fbe)
    fb.op('CallN', dst=_bd, fun=helpers['board'], args=[fac, _bk, _be, rfc, _bT, _ba, _bq])
    fb.op('JTrue', cond=_bd, offset='bd_go')  # yields to a better task (live kinds only)
    _throttle(fb, b, cx, 'raidx', fac, RAID_GAP, 'end')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'refuse'), ('why', 'board'), ('tgt', best),
                                         ('fc%', rfc), ('n', b.field(arr, 'length'))])
    fb.op('JAlways', offset='end')
    fb.label('bd_go')
    add = cx.fn('logic.ai.AIOrders.addOrder')
    at = [a.value for a in cx.code.types[add.type.value].definition.args]
    kind = fb.reg(cx.t('logic.ai.AIOrderType'))
    fb.op('MakeEnum', dst=kind, construct=MILITARY, args=[])
    mm, om = _new_array(fb, b, cx), _new_array(fb, b, cx)  # no missions (vanilla iterates these arrays)
    nulls = []
    for n in (9, 10):  # data, onComplete (null-checked by addOrder's completion closure)
        rrn = fb.reg(at[n])
        fb.op('Null', dst=rrn)
        nulls.append(rrn)
    res = fb.reg(cx.t('logic.ai.AIOrder'))
    sact = fb.reg(cx.t('String'))
    fb.op('Mov', dst=sact, src=pillage_s)
    fb.op('JFalse', cond=best_lib, offset='sact')
    fb.op('Mov', dst=sact, src=lib_s)  # DMZ: Liberate (aiPrio 1, as Pillage)
    fb.label('sact')
    fb.op('CallN', dst=res, fun=helpers.get('addOrder', add.findex.value),
          args=[orders_obj, kind, b.const('i32', 1), arr, best, fb.string('ArmySiege'), sact,
                mm, om] + nulls)
    fb.op('Bool', dst=ok, value=False)
    fb.op('JNull', reg=res, offset='fail')
    fb.op('Bool', dst=ok, value=True)
    fear_note(fb, b, cx, fac, best, fzt, fzk, fzo)
    b.call('haxe.ds.ObjectMap.set', lastmap, fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', retrymap, fb.dyn(best), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rord'), fb.dyn(res), fb.dyn(t))  # ours: `weak` applies
    fb.op('JFalse', cond=prs, offset='jl_n')
    _press_why(fb, b, cx, fac, 'start')
    fb.label('jl_n')
    fb.op('JFalse', cond=jcr, offset='fail')
    joint_launch(fb, b, cx, fac, best, arr, pw)  # where, when and with what power this launch is due, for the partners' jsync / credit
    fb.label('fail')
    rhw = fb.reg(cx.t('f64'))  # the target's Hegemony weight (rules/vheg.py; the press pick ranks by it, raid's own order does not)
    fb.op('Mov', dst=rhw, src=zero)
    fb.op('Call1', dst=rhw, fun=helpers['vheg'], arg0=b.cast(best, 'ent.Structure'))
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', 'start'), ('tgt', best), ('H', best_h),
                                         ('M', m), ('n', b.field(arr, 'length')), ('dm', best_d),
                                         ('sd', best_sd), ('hh', best_hh), ('ms', best_ms), ('ax', ax),
                                         ('nc', vn), ('ok', ok), ('rec', rec), ('bh', nbh), ('lib', best_lib),
                                         ('pr', prs), ('pa', pag), ('fz', fzo), ('fd', fzd), ('hw', rhw), ('aa', aaff),
                                         ('an', b.field(ann, 'length')), ('ak', b.field(okc, 'length'))])
