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


def annex_afford(fb, b, cx, fac, choices, aff):
    """aff (bool register) = one of our Annex `choices` (ArrayObj of Structure, may be Null: raid.py, vanilla's top RAID_KEEP) is a
    neutral village whose Annex cost the Authority stock already pays. Harkonnen banked 225-372 Authority g1440-2074 (Annex c 141-304)
    and Pillaged the neutral Qadlulah / Qadwaz with 5-6 armies meanwhile (killplan 20261218-003120): a neutral Pillage that
    denies the leader nothing may not take the stack an affordable Annex needs (raid.py skip why=annex)."""
    u = _uid('aaf')
    zero = b.const('f64', 0)
    fb.op('Bool', dst=aff, value=False)
    fb.op('JNull', reg=choices, offset=u + 'x')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=i, b=b.field(choices, 'length'), offset=u + 'x')
    c = b.cast(b.call('hl.types.ArrayObj.getDyn', choices, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=c, offset=u + 'l')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', c), offset=u + 'l')
    cost = _annex_cost(fb, b, cx, c, fac)
    fb.op('JSLte', a=cost, b=zero, offset=u + 'l')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)), b=cost, offset=u + 'l')
    fb.op('Bool', dst=aff, value=True)
    fb.label(u + 'x')
