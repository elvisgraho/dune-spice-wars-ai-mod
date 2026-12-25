"""Leader capture contest (raid.py): which neutral villages the base-kill leader is about to capture, and whether a member's
Pillage of a neutral village may skip the race rule. Split out of raid.py (rule size limit) so the race skip and the ranking
read one test."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.annex.supplyblock import get_vsup_1hop
from rules.deploybase import DEPLOY_AU, DEPLOY_AU_FOLLOW, DEPLOY_RES_MAP
from rules.hegfinish import VH_CAPS, VH_LIVE, VH_UIDS, _peace_ok
from rules.quirks import _emit_mb_adj_hops


def public_slot_uid(fb, b, cx, ld, ck, dst, gated=True):
    """dst (i32 register) = `__uid` of leader `ld`'s ck-th PUBLIC forecast slot (hegfinish.py `vhu*p`, the picture every other faction
    reads: occupations running + guess slots, never the leader's own orders) while that capture counts, else -1. It counts when its
    public landing (`vhc*p`) is within the published finish (`bkdh`) + CAP_PUB_SLACK_D days; a landing or finish not known counts. The
    leader's OWN verdict (`vhs`, against its own finish `fr`) is not read: killplan 20261218-082449 `fr` 3-5 d against the published
    `fin` 10-22 d, so the own verdict dropped slots the public finish still counts. `gated` False: the landing is not tested, any listed slot
    counts (raid's race skip: killplan 20261218-091121 `fin` 1-9 d with the slots' `c` 5-75 d, 14 race skips of villages that were slots
    at the time; the finish estimate is another rule's, the denial must not hang on it)."""
    u = _uid('pfs')
    fb.op('Mov', dst=dst, src=b.const('i32', -1))
    ccu = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_UIDS[ck] + 'p'), fb.dyn(ld))
    fb.op('JNull', reg=ccu, offset=u + 'x')
    if not gated:
        fb.op('JAlways', offset=u + 'k')
    ccl = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_CAPS[ck] + 'p'), fb.dyn(ld))
    fb.op('JNull', reg=ccl, offset=u + 'k')
    ccd = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_HEG), fb.dyn(ld))
    fb.op('JNull', reg=ccd, offset=u + 'k')
    cct, lim = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cct, src=ccl)
    fb.op('Sub', dst=cct, a=cct, b=b.field(_state(fb, b, cx), 'time'))
    fb.op('SafeCast', dst=lim, src=ccd)
    fb.op('Add', dst=lim, a=lim, b=b.const('f64', CAP_PUB_SLACK_D))
    fb.op('Mul', dst=lim, a=lim, b=b.const('f64', CAP_DAY))
    fb.op('JSGt', a=cct, b=lim, offset=u + 'x')  # lands after the published finish: not a contest
    fb.label(u + 'k')
    fb.op('SafeCast', dst=dst, src=ccu)
    fb.label(u + 'x')


def _forecast_capture(fb, b, cx, ld, ve, no, gated=True):
    """Fall through when village ve (Entity register) is one of leader `ld`'s counted PUBLIC forecast captures (`public_slot_uid`); else
    jump to `no`."""
    yes = _uid('fcy')
    ccid = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ccid, src=b.cast(fb.get(ve, '__uid'), 'i32'))
    ccw = fb.reg(cx.t('i32'))
    for ck in range(3):
        nx = _uid('ccs')
        public_slot_uid(fb, b, cx, ld, ck, ccw, gated)
        fb.op('JNotEq', a=ccw, b=ccid, offset=nx)
        fb.op('JAlways', offset=yes)
        fb.label(nx)
    fb.op('JAlways', offset=no)
    fb.label(yes)


def pa_near(fb, b, cx, ld, ve, v, dst):
    """dst (bool register) = village v (Structure register, ve = the same as Entity) is a neutral village leader `ld` can take by a Peaceful
    Annexation (no army, 5 d, hegfinish `_peace_ok`: holder, not Devastated, its own gate) within CAP_PA_NEAR_R of one of its villages, while
    its published finish (`bkdh`) is within CAP_PA_FIN_D days (absent: counts). The leader's 3 public slots list the villages that land
    soonest, vanilla's `checkPeacefulAnnexation` picks by Annex score within 3 zones: killplan 20261218-091121 Atreides' Qal-ur (290 from
    Yanit, never a slot before g3020) and Rabnah took 1.8k of its last 3.2k. A Pillage (Devastated 20 d = the rest of a match) blocks it."""
    u = _uid('pan')
    fb.op('Bool', dst=dst, value=False)
    ccd = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_HEG), fb.dyn(ld))
    fb.op('JNull', reg=ccd, offset=u + 'f')
    lim = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=lim, src=ccd)
    fb.op('JSGt', a=lim, b=b.const('f64', CAP_PA_FIN_D), offset=u + 'x')
    fb.label(u + 'f')
    _peace_ok(fb, b, cx, ld, v, u + 'x', pub=True)
    vs = b.call('ent.Faction.getVillages', ld)
    fb.op('JNull', reg=vs, offset=u + 'x')
    k = fb.reg(cx.t('i32'))
    le = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=k, b=b.field(vs, 'length'), offset=u + 'x')
    fb.op('Mov', dst=le, src=b.cast(b.call('hl.types.ArrayObj.getDyn', vs, k), 'ent.Entity'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=le, offset=u + 'l')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ve, le), b=b.const('f64', CAP_PA_NEAR_R), offset=u + 'l')
    fb.op('Bool', dst=dst, value=True)
    fb.label(u + 'x')


def _forecast_lands_soon(fb, b, cx, ld, ve, no):
    """After `_forecast_capture` passed: fall through when the leader's capture of ve lands within CAP_ANNEX_RACE_D days (hegfinish.py
    public `vhc*p` landing time, AI-POLICY Victory planner PUBLIC; a time already past counts) - our Annex (1.5 d on the spot, plus the walk) cannot beat it, so a Pillage
    (0.5 d, Devastated 20 d aborts its Peaceful Annex) is the denial left; else jump to `no` (we Annex it: the village turns ours and
    leaves the Peaceful Annex, which only takes a neutral village, REVERSING). Only a capture the leader EXECUTES (public live flag
    `vhl*p`: its Annex order / occupation is running there) can land that soon; a guess slot jumps to `no` (killplan 20261218-082449:
    Atreides' Sand-fir c2 2 d g2710 and Hal-Al'fir c2 3 d g3010 with `lq` 0 and no Atreides Annex order in g2500-3500; Harkonnen
    pillaged both, the Annex came g3407). No landing time known for a live slot: falls through (pillage stays)."""
    yes = _uid('fls')
    ccid = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ccid, src=b.cast(fb.get(ve, '__uid'), 'i32'))
    now = b.field(_state(fb, b, cx), 'time')
    for ck in range(3):
        nx = _uid('fln')
        ccu = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_UIDS[ck] + 'p'), fb.dyn(ld))
        fb.op('JNull', reg=ccu, offset=nx)
        ccw = fb.reg(cx.t('i32'))
        fb.op('SafeCast', dst=ccw, src=ccu)
        fb.op('JNotEq', a=ccw, b=ccid, offset=nx)
        # a slot nobody executes (`vhl*p` absent: no Annex order / occupation of the leader there) is a guess: the faction still has to
        # pick it, gather and walk (hegfinish VH_GUESS_LAG 6 d, one order per VH_ORDER_GAP 10.7 d), so its landing is no race for our Annex
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_LIVE[ck] + 'p'), fb.dyn(ld)), offset=no)
        ccl = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_CAPS[ck] + 'p'), fb.dyn(ld))  # the PUBLIC landing (`vhc*p`): `vhc*` is the leader's own orders, intel
        fb.op('JNull', reg=ccl, offset=yes)
        cct = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=cct, src=ccl)
        fb.op('Sub', dst=cct, a=cct, b=now)
        fb.op('JSLte', a=cct, b=b.const('f64', CAP_ANNEX_RACE_D * CAP_DAY), offset=yes)
        fb.op('JAlways', offset=no)
        fb.label(nx)
    fb.label(yes)


def _annex_soon(fb, b, cx, fac):
    """f64 register: the Authority fac can pay within RAID_ANNEX_SOON s (stock net of prio->3 vanilla reservations and any
    active DeployMainBase Authority reserve in `dbres`, plus that long of its non-negative net production, a per-DAY figure
    x s / CAP_DAY; agrees with annex/valuation.py's getMissingResources(cost, prio=3) and avoids Annex/Pillage deadlock when
    Base #2's 100 Au reserve is held)."""
    zero = b.const('f64', 0)
    u = _uid('aso')
    prod = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=prod, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSGte', a=prod, b=zero, offset=u)
    fb.op('Mov', dst=prod, src=zero)
    fb.label(u)
    avail = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=avail, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    rv = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rv, src=zero)
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset=u + 'nr')
    rm = b.field(ctl, 'resourceManager')
    fb.op('JNull', reg=rm, offset=u + 'nr')
    fb.op('Mov', dst=rv, src=b.call('logic.ai.ResourceManager.getReservedResources', rm, fb.string('Authority'),
                                    b.const('i32', 3)))
    fb.op('JSLte', a=rv, b=zero, offset=u + 'nr')
    fb.op('Sub', dst=avail, a=avail, b=rv)
    fb.label(u + 'nr')
    # Active DeployMainBase save (`dbres`) protects DEPLOY_AU_FOLLOW (230 = 100 drop + 130 1-hop follow-up) Authority:
    # deduct any uncovered portion beyond `rv` so `annex_now` returns False and allows far neutral Pillage while saving.
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, DEPLOY_RES_MAP), fb.dyn(fac)),
          offset=u + 'nd')
    dep_au = b.const('f64', DEPLOY_AU_FOLLOW)
    fb.op('JSGte', a=rv, b=dep_au, offset=u + 'nd')
    rem_dep = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rem_dep, src=dep_au)
    fb.op('JSLte', a=rv, b=zero, offset=u + 'dr')
    fb.op('Sub', dst=rem_dep, a=dep_au, b=rv)
    fb.label(u + 'dr')
    fb.op('Sub', dst=avail, a=avail, b=rem_dep)
    fb.label(u + 'nd')
    soon = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=soon, a=prod, b=b.const('f64', RAID_ANNEX_SOON / CAP_DAY))  # getCachedResNetProd is per DAY (econ `aun` 7 = 7.1 / day of stock): s / CAP_DAY days
    fb.op('Add', dst=soon, a=soon, b=avail)
    return soon


def annex_budgets(fb, b, cx, fac):
    """Return the immediate Annex budget and the higher limit for protecting future neutral expansion."""
    u = _uid('abg')
    soon = _annex_soon(fb, b, cx, fac)
    # 1-hop Main-Base and discovered Spice neutral Pillage protection only deducts DEPLOY_AU (100), not the 130 follow-up
    # cushion, so Corrino never scorches its own 1-hop ring or Spice fields while saving for Base #2.
    soon_p = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=soon_p, src=soon)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, DEPLOY_RES_MAP), fb.dyn(fac)),
          offset=u + 'np')
    fb.op('Add', dst=soon_p, a=soon_p, b=b.const('f64', DEPLOY_AU_FOLLOW - DEPLOY_AU))
    fb.label(u + 'np')
    soon2 = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=soon2, a=soon_p, b=b.const('f64', 2))
    return soon, soon2


def annex_now(fb, b, cx, helpers, fac, c, ce, soon, no, *, neutral_limit=None, new_ids=None):
    """Falls through when fac can annex village c (Structure register; ce = the same as Entity) now: its cost is above 0 and no more
    than `soon` (_annex_soon), and an army of ours reaches it (aimod_vsupd or get_vsup_1hop, the supply check `areach` uses, a Supply Drop credited);
    else jumps to `no`. Neutral Pillage checks also protect reachable 1-hop and discovered Spice villages up to
    `neutral_limit`. Return the cost register so only an affordable Annex can set the global raid skip."""
    u = _uid('anw')
    zero = b.const('f64', 0)
    j = fb.reg(cx.t('i32'))
    rok = fb.reg(cx.t('bool'))
    v1hop = get_vsup_1hop(cx, helpers, helpers['land'], new_ids) if 'land' in helpers else helpers.get('_vsup_1hop')
    cost = _annex_cost(fb, b, cx, c, fac)
    fb.op('JSLte', a=cost, b=zero, offset=no)
    if neutral_limit is None:
        fb.op('JSLt', a=soon, b=cost, offset=no)
    else:
        fb.op('JSGte', a=soon, b=cost, offset=u + 'reach')
        fb.op('JSGt', a=cost, b=neutral_limit, offset=no)
        gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
        gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
        fb.op('Null', dst=gnull)
        hops = fb.reg(cx.t('i32'))
        cz = b.call('ent.Entity.get_zone', ce)
        fb.op('JNull', reg=cz, offset=no)
        fb.op('Call3', dst=hops, fun=gdb.findex.value, arg0=cz, arg1=fac, arg2=gnull)
        _emit_mb_adj_hops(fb, b, cx, fac, cz, hops)
        fb.op('JEq', a=hops, b=b.const('i32', 1), offset=u + 'reach')
        fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', cz, fb.dyn(fac)), offset=no)
        fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', cz), offset=no)
        fb.label(u + 'reach')

    # an army that passes the supply check reaches it (the check `areach` runs: non-harvester armies, Supply Drop credited)
    arr, alen = _my_armies(fb, b, fac, no)
    fb.op('Bool', dst=rok, value=False)
    ay = _army_loop(fb, b, arr, alen, j, u + 'a', u + 'd')
    fb.op('JNotNull', reg=b.field(ay, 'harvestComponent'), offset=u + 'a')
    fb.op('Call3', dst=rok, fun=helpers['vsupd'], arg0=fac, arg1=ay, arg2=ce)
    if v1hop is not None:
        fb.op('JTrue', cond=rok, offset=u + 'd')
        fb.op('Call3', dst=rok, fun=v1hop, arg0=fac, arg1=ay, arg2=ce)
    fb.op('JFalse', cond=rok, offset=u + 'a')
    fb.label(u + 'd')
    fb.op('JFalse', cond=rok, offset=no)
    return cost


def annex_afford(fb, b, cx, helpers, fac, ranked, sc, aff, okc, soon, limit, *, new_ids=None):
    """Fills okc (ArrayObj of Structure, new and empty from the caller) with the neutral villages of `ranked` (raid.py: every
    candidate of vanilla's Annex scan) protected from Pillage: payable now or inside the neutral expansion limit, with projected
    production, and an army of ours reaches it (aimod_vsupd, the supply check `areach` uses, a Supply Drop credited). A candidate
    has a score above 0 (0 = vanilla's invalid target), or none because the Annex scoring dropped it as stuck (map `afu` > now: its
    launches kept ending without an order): a stuck village is still ours to annex, only blocked a while. aff (bool) = a candidate
    WITH a score is payable now and in okc: the global raid skip (why annex) reads it, so a stuck or unreachable village switches off no raid on
    others (govlead 065454: Fremen's Fadak, 403 at Authority 500, no army in reach, held 606 skips against 2 raid starts).
    Harkonnen (au 350-445) pillaged the stuck neutrals Gdak (g840) and Qadlulah (g1050) before Instill Fear: unscored, so `aa` was
    false and the pillage doubled their cost for 90 days (annexed d150 / d155): okc keeps a neutral Pillage off them (raid.py)."""
    u = _uid('aaf')
    zero = b.const('f64', 0)
    fb.op('Bool', dst=aff, value=False)
    fb.op('JNull', reg=ranked, offset=u + 'x')
    fb.op('JNull', reg=sc, offset=u + 'x')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    scored = fb.reg(cx.t('bool'))
    sf = fb.reg(cx.t('f64'))
    ce = fb.reg(cx.t('ent.Entity'))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=i, b=b.field(ranked, 'length'), offset=u + 'x')
    c = b.cast(b.call('hl.types.ArrayObj.getDyn', ranked, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=c, offset=u + 'l')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', c), offset=u + 'l')
    fb.op('Mov', dst=ce, src=c)
    sv = b.call('haxe.ds.ObjectMap.get', sc, fb.dyn(c))
    fb.op('JNotNull', reg=sv, offset=u + 's')
    stk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'afu'), fb.dyn(c))  # unscored: only a stuck block counts
    fb.op('JNull', reg=stk, offset=u + 'l')
    fb.op('SafeCast', dst=sf, src=stk)
    fb.op('JSGte', a=b.field(_state(fb, b, cx), 'time'), b=sf, offset=u + 'l')
    fb.op('Bool', dst=scored, value=False)
    fb.op('JAlways', offset=u + 'k')
    fb.label(u + 's')
    fb.op('SafeCast', dst=sf, src=sv)
    fb.op('JSLte', a=sf, b=zero, offset=u + 'l')
    fb.op('Bool', dst=scored, value=True)
    fb.label(u + 'k')
    cost = annex_now(fb, b, cx, helpers, fac, c, ce, soon, u + 'l', neutral_limit=limit, new_ids=new_ids)
    b.call('hl.types.ArrayObj.push', okc, fb.dyn(c))
    # A protected future Annex blocks only this target. It cannot switch off raids elsewhere.
    fb.op('JSGt', a=cost, b=soon, offset=u + 'l')
    fb.op('JFalse', cond=scored, offset=u + 'l')
    fb.op('Bool', dst=aff, value=True)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'x')
