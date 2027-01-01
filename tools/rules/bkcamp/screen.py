"""Base-kill campaign: pre-contact route screening (killplan 20261218-082449, strike 2).

The three columns of g1906-1926 left stagings 250+ apart and met three separate standing defender groups (Sha-dud 469k, Burval 471k,
the patrol at (575,720)) about 180 from the ring, 6-26 s before the due, each at parity alone, and lost 1.6M against 0.4M. The ring and the
due are one point and one time; the routes were not screened. This module is the data and the row: each pass of a go, the defender's
villages within BC_SCR_R of the base get their standing power (the forecast's reading: `aimod_threat` of the at-war armies within LOCAL plus
the cover there: turrets, militia, guns) into a fresh map zone -> power x STRIKE_RATIO, kept per FACTION (maps `bcsrb` faction -> that map,
`bcsrv` faction -> zone -> village, `bcsrz` faction -> the member's own go power, `bcsrd` faction -> the ring zone, `SCREEN_T` faction -> the
time; a reading older than travel.py SCR_STALE_T is dropped). travel.py `aimod_route_scr(fac, from, to)` reads them; the plain `aimod_route`
never does. It is a route choice, never a wait or a refusal: `_arrive_gate` takes the screened walk only when the gate passes it and the
plain one otherwise (map `bcsrk` army -> 1 / 0); the ring floor and the due are untouched.

`emit_screen` fills the maps (throttled); `emit_kroute` logs `bcamp` act kroute at a member's send: `nh` hops of the screened route from its
staging to the ring zone, `hmax` the largest standing power among them (`v` its village, `hx` / `hy` the hop), `nb` hops above the column's
own power `pw`, `nw` hops with worm activity."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.bkcamp.shared import BC_T
from rules.camp_state import SCREEN_BASE, SCREEN_T
from rules.bkcamp.gobasis import GO_PW_B

BC_SCR_R = 450   # a defender village this close to the base is read (the three groups stood 250-300 out; the base's own zone is the ring's)
BC_SCR_T = 20    # s: the readings are refreshed this often per member (a standing group moves slowly; threat / cover cost a walk of the armies)
BC_SCR_HOPS = 8  # the `kroute` row follows at most this many hops (a loop bound)


def _fresh_map(fb, b, cx):
    """A new empty haxe.ds.ObjectMap register."""
    r = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('New', dst=r)
    fb.op('Call1', dst=fb.reg(cx.t('void')), fun=cx.fn('haxe.ds.$ObjectMap.__constructor__').findex.value, arg0=r)
    return r


def emit_screen(fb, b, cx, helpers, fac, be, ld, apz, t):
    """Fill this faction's screening maps for the pass (see the module doc): a fresh zone -> power map each refill, so a village that stopped
    standing there leaves with it. Falls through whatever happens."""
    u = _uid('scr')
    done = u + 'd'
    fb.op('JNull', reg=apz, offset=done)
    fb.op('JNull', reg=ld, offset=done)
    # refresh the column's own power every pass (not behind the 20 s village-scan throttle): on pass 1 of a go `GO_PW` has not
    # been posted yet (fall back to `MO_POST`), and pass 2 updates `bcsrz` once `go.py` posts `GO_PW` before departure
    own = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=own, src=b.const('f64', 0))
    # ignore GO_PW posted for a different base or stale (> 2 * BC_T + 1) when switching campaign targets
    gpb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, GO_PW_B), fb.dyn(fac))
    fb.op('JNull', reg=gpb, offset=u + 'gb')
    fb.op('JNotEq', a=gpb, b=fb.dyn(be), offset=u + 'mo')
    fb.label(u + 'gb')
    gpt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_PW_T), fb.dyn(fac))
    fb.op('JNull', reg=gpt, offset=u + 'gt')
    gqa = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=gqa, src=gpt)
    fb.op('Sub', dst=gqa, a=t, b=gqa)
    fb.op('JSGt', a=gqa, b=b.const('f64', 2 * BC_T + 1), offset=u + 'mo')
    fb.label(u + 'gt')
    ov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_PW), fb.dyn(fac))
    fb.op('JNull', reg=ov, offset=u + 'mo')
    fb.op('SafeCast', dst=own, src=ov)
    fb.op('JSGt', a=own, b=b.const('f64', 0), offset=u + 'o')
    fb.label(u + 'mo')
    mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.MO_POST), fb.dyn(fac))
    fb.op('JNull', reg=mv, offset=u + 'o')
    fb.op('SafeCast', dst=own, src=mv)
    fb.label(u + 'o')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'bcsrz'), fb.dyn(fac), fb.dyn(own))
    # A new target or assembly zone needs its own scan immediately, even inside the refresh period.
    for name, val in ((SCREEN_BASE, be), ('bcsrd', apz)):
        old = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name), fb.dyn(fac))
        fb.op('JNotEq', a=old, b=fb.dyn(val), offset=u + 'scan')
    age = _age(fb, b, cx, _global_map(fb, b, cx, SCREEN_T), fac, t, u + 'scan')
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=u + 'scan')
    fb.op('JSLt', a=age, b=b.const('f64', BC_SCR_T), offset=done)
    fb.label(u + 'scan')
    bz = fb.reg(cx.t('ent.Zone'))
    fb.op('Mov', dst=bz, src=b.call('ent.Entity.get_zone', be))
    blk, vmp = _fresh_map(fb, b, cx), _fresh_map(fb, b, cx)
    ne = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=ne)
    na = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=na)
    nf = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=nf, value=False)
    ss = b.cast(fb.get(ld, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset=done)
    si = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=si, src=b.const('i32', 0))
    h, hc, q = (fb.reg(cx.t('f64')) for _ in range(3))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=si, b=b.field(ss, 'length'), offset=u + 'e')
    sst = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, si), 'ent.Structure')
    fb.op('Incr', dst=si)
    fb.op('JNull', reg=sst, offset=u + 'l')
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=sst)
    fb.op('JEq', a=se, b=be, offset=u + 'l')
    fb.op('JFalse', cond=b.call('ent.Structure.isReconnedFaction', sst, fac), offset=u + 'l')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset=u + 'l')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', se, be), b=b.const('f64', BC_SCR_R), offset=u + 'l')
    sz = fb.reg(cx.t('ent.Zone'))
    fb.op('Mov', dst=sz, src=b.call('ent.Entity.get_zone', se))
    fb.op('JNull', reg=sz, offset=u + 'l')
    fb.op('JEq', a=sz, b=bz, offset=u + 'l')  # the base's zone is the ring's end of the walk
    # the forecast's reading of what stands there: at-war armies within LOCAL (fog-limited) plus the cover (turrets, militia, guns)
    fb.op('Call3', dst=h, fun=helpers['threat'], arg0=fac, arg1=se, arg2=b.const('f64', LOCAL))
    fb.op('CallN', dst=hc, fun=helpers['cover'], args=[fac, se, ne, nf, na])
    fb.op('Add', dst=h, a=h, b=hc)
    fb.op('Mul', dst=h, a=h, b=_ratio(fb, b, STRIKE_RATIO))
    ov2 = b.call('haxe.ds.ObjectMap.get', blk, fb.dyn(sz))  # two villages in one zone: the larger reading
    fb.op('JNull', reg=ov2, offset=u + 'w')
    fb.op('SafeCast', dst=q, src=ov2)
    fb.op('JSGte', a=q, b=h, offset=u + 'l')
    fb.label(u + 'w')
    b.call('haxe.ds.ObjectMap.set', blk, fb.dyn(sz), fb.dyn(h))
    b.call('haxe.ds.ObjectMap.set', vmp, fb.dyn(sz), fb.dyn(se))
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'e')
    for name, val in (('bcsrb', blk), ('bcsrv', vmp), ('bcsrd', apz), (SCREEN_BASE, be), (SCREEN_T, t)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, name), fb.dyn(fac), fb.dyn(val))
    fb.label(done)


def emit_kroute(fb, b, cx, helpers, fac, be, stg, apz):
    """Log `bcamp` act kroute: the hops of the screened route from the member's staging structure to the ring zone and the standing power read on them."""
    u = _uid('krt')
    done = u + 'd'
    fb.op('JNull', reg=apz, offset=done)
    fb.op('JNull', reg=stg, offset=done)
    cur = fb.reg(cx.t('ent.Zone'))
    fb.op('Mov', dst=cur, src=b.call('ent.Entity.get_zone', stg))
    fb.op('JNull', reg=cur, offset=done)
    blk = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsrb'), fb.dyn(fac)), 'haxe.ds.ObjectMap')
    fb.op('JNull', reg=blk, offset=done)  # nothing read yet
    vmp = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsrv'), fb.dyn(fac)), 'haxe.ds.ObjectMap')
    fb.op('JNull', reg=vmp, offset=done)
    own = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=own, src=b.const('f64', 0))
    ov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsrz'), fb.dyn(fac))
    fb.op('JNull', reg=ov, offset=u + 'o')
    fb.op('SafeCast', dst=own, src=ov)
    fb.label(u + 'o')
    nh, nb, nw, hmax, hx, hy, hq = (fb.reg(cx.t('f64')) for _ in range(7))
    for r in (nh, nb, nw, hmax, hx, hy):
        fb.op('Mov', dst=r, src=b.const('f64', 0))
    hvv = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=hvv, src=be)  # none read: the base (hmax 0)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    hop = fb.reg(cx.t('ent.Zone'))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=k, b=b.const('i32', BC_SCR_HOPS), offset=u + 'f')
    fb.op('Incr', dst=k)
    fb.op('JEq', a=cur, b=apz, offset=u + 'f')
    fb.op('Call3', dst=hop, fun=helpers['route_scr'], arg0=fac, arg1=cur, arg2=apz)
    fb.op('JNull', reg=hop, offset=u + 'f')
    fb.op('JEq', a=hop, b=apz, offset=u + 'f')
    fb.op('Add', dst=nh, a=nh, b=b.const('f64', 1))
    fb.op('JSLte', a=b.call('ent.Zone.getCurrentWormActivity', hop), b=b.const('f64', 0), offset=u + 'dry')
    fb.op('Add', dst=nw, a=nw, b=b.const('f64', 1))
    fb.label(u + 'dry')
    hv = b.call('haxe.ds.ObjectMap.get', blk, fb.dyn(hop))
    fb.op('JNull', reg=hv, offset=u + 's')
    fb.op('SafeCast', dst=hq, src=hv)
    fb.op('JSLte', a=hq, b=own, offset=u + 'm')
    fb.op('Add', dst=nb, a=nb, b=b.const('f64', 1))
    fb.label(u + 'm')
    fb.op('JSLte', a=hq, b=hmax, offset=u + 's')
    fb.op('Mov', dst=hmax, src=hq)
    hcn = b.call('ent.Zone.getCenter', hop)
    fb.op('JNull', reg=hcn, offset=u + 's')
    fb.op('Mov', dst=hx, src=b.field(hcn, 'x'))
    fb.op('Mov', dst=hy, src=b.field(hcn, 'y'))
    vv = b.cast(b.call('haxe.ds.ObjectMap.get', vmp, fb.dyn(hop)), 'ent.Entity')
    fb.op('JNull', reg=vv, offset=u + 's')
    fb.op('Mov', dst=hvv, src=vv)
    fb.label(u + 's')
    fb.op('Mov', dst=cur, src=hop)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'f')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'kroute'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('nh', nh), ('hmax', hmax), ('v', hvv), ('hx', hx), ('hy', hy), ('nb', nb), ('nw', nw), ('pw', own)])
    fb.label(done)
