"""Leader capture contest (raid.py): which neutral villages the base-kill leader is about to capture, and whether a member's
Pillage of a neutral village may skip the race rule. Split out of raid.py (rule size limit) so the race skip and the ranking
read one test."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.hegfinish import VH_STAT, VH_UIDS


def _forecast_capture(fb, b, cx, ld, ve, no):
    """Fall through when village ve (Entity register) is one of leader `ld`'s counted forecast captures (hegfinish.py `vhu1`-`vhu3`
    uid with verdict `vhs` 1 saves days or 3 counted; 2 = lands after its finish, not a contest); else jump to `no`."""
    yes = _uid('fcy')
    ccid = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ccid, src=b.cast(fb.get(ve, '__uid'), 'i32'))
    for ck in range(3):
        nx = _uid('ccs')
        ccs = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_STAT[ck]), fb.dyn(ld))
        fb.op('JNull', reg=ccs, offset=nx)
        ccq = fb.reg(cx.t('i32'))
        fb.op('SafeCast', dst=ccq, src=ccs)
        fb.op('JEq', a=ccq, b=b.const('i32', 2), offset=nx)
        ccu = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_UIDS[ck]), fb.dyn(ld))
        fb.op('JNull', reg=ccu, offset=nx)
        ccw = fb.reg(cx.t('i32'))
        fb.op('SafeCast', dst=ccw, src=ccu)
        fb.op('JNotEq', a=ccw, b=ccid, offset=nx)
        fb.op('JAlways', offset=yes)
        fb.label(nx)
    fb.op('JAlways', offset=no)
    fb.label(yes)


def annex_afford(fb, b, cx, fac, ranked, sc, aff):
    """aff (bool register) = a neutral village of `ranked` (ArrayObj of Structure: raid.py, every candidate of vanilla's Annex scan;
    `sc` = the target scores, may be Null) that is still ours to annex costs no more than the Authority stock plus RAID_ANNEX_SOON s
    of its net production. Ours to annex = a score above 0 (0 = vanilla's invalid target), or no score because the Annex scoring
    dropped it as stuck (map `afu` > now: its launches kept ending without an order, a block of FAIL_BLOCK s and more): a stuck
    village is still wanted, only blocked a while. Harkonnen (au 350-445) pillaged the stuck neutrals Gdak (g840) and Qadlulah (g1050)
    before Instill Fear: no score, so `aa` was false and the pillage doubled their cost for 90 days (annexed d150 / d155; govlead
    065454). Harkonnen banked 225-372 Authority g1440-2074 (Annex c 141-304) and Pillaged
    the neutral Qadlulah / Qadwaz with 5-6 armies meanwhile (killplan 20261218-003120); Fremen's Sand-fir Pillage (10 armies, g2190,
    `aa` 0) ran while Ulval (c 87, au 94-101) was affordable and Kul (c 139, 47 short, the focus) was 47 s of Authority away
    (choamcouncil 20261218-011037): the old test read the top RAID_KEEP choices only, which the focus and its hold can fill. A
    neutral Pillage that denies the leader nothing may not take the stack an affordable or imminent Annex needs (raid.py skip
    why=annex)."""
    u = _uid('aaf')
    zero = b.const('f64', 0)
    fb.op('Bool', dst=aff, value=False)
    fb.op('JNull', reg=ranked, offset=u + 'x')
    fb.op('JNull', reg=sc, offset=u + 'x')
    prod = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=prod, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSGte', a=prod, b=zero, offset=u + 'p')
    fb.op('Mov', dst=prod, src=zero)
    fb.label(u + 'p')
    soon = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=soon, a=prod, b=b.const('f64', RAID_ANNEX_SOON))
    fb.op('Add', dst=soon, a=soon, b=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=i, b=b.field(ranked, 'length'), offset=u + 'x')
    c = b.cast(b.call('hl.types.ArrayObj.getDyn', ranked, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=c, offset=u + 'l')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', c), offset=u + 'l')
    sv = b.call('haxe.ds.ObjectMap.get', sc, fb.dyn(c))
    fb.op('JNotNull', reg=sv, offset=u + 's')
    stk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'afu'), fb.dyn(c))  # unscored: only a stuck block counts
    fb.op('JNull', reg=stk, offset=u + 'l')
    sf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sf, src=stk)
    fb.op('JSGte', a=b.field(_state(fb, b, cx), 'time'), b=sf, offset=u + 'l')
    fb.op('JAlways', offset=u + 'k')
    fb.label(u + 's')
    fb.op('SafeCast', dst=sf, src=sv)
    fb.op('JSLte', a=sf, b=zero, offset=u + 'l')
    fb.label(u + 'k')
    cost = _annex_cost(fb, b, cx, c, fac)
    fb.op('JSLte', a=cost, b=zero, offset=u + 'l')
    fb.op('JSLt', a=soon, b=cost, offset=u + 'l')
    fb.op('Bool', dst=aff, value=True)
    fb.label(u + 'x')
