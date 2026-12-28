"""Battle forecast: one measure of "who wins at this place within the time that
matters", for every decision, instead of each rule's own radius / discount / ratio.

aimod_forecast(fac, place, T, attack, units) -> ratio ours / theirs (theirs 0: FC_NONE). Maps `fco` / `fct` faction ->
our / their side of the last call (logs). `fct_raw` keeps the enemy side before partner credit for coalition sums.
- theirs: hostile armies that can be at `place` within T (aimod_threat, fog-aware, radius T x CONTEST_SPD clamped to
  [LOCAL, FC_MAX_R]: standing within it or moving towards `place`; at a structure we attack that another faction owns
  aimod_dthreat: the owner's rivals, at war with us too, fight beside nobody and count only within LOCAL, match 140258:
  Harkonnen stacks 500 away counted as Atreides' defence of Hay-ur); for a structure owned by another faction at least
  aimod_owner_pw (the owner's armies as we know them, unseen ones at its main base: raids on at-war villages were sized
  on the seen part only); + at-war turret cover at `place` (aimod_cover) + the militia of a structure not ours
  (aimod_militia);
- ours: `units` (an order's armies, in full: committed, on their way) or, null, all our non-harvester armies whose
  travel time (aimod_eta: walking or via our airfields / main base) is <= T (an army on a Military mission only if
  already within RALLY_HERE of `place`), + our
  turret cover (attack: x OWN_COVER_ATK: a battery doesn't follow the fight), + the militia of our own structure,
  x terrain at `place`; against the campaign target's structure their side minus visible armies within LOCAL
  from partners targeting that faction x PARTNER_W (floor PARTNER_FLOOR x their side).
Fails safe: ratio FC_NONE (no decision changes on an error); the maps are cleared to 0 / 0 at entry, so a reader of a
failed call's sides (_fc_sides / _fc_theirs) sees 0, never the previous call's place (review 2026-10-24)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_split
from rules.intel import _ghost, _seen_map
from rules.world import _approaching, _raider_vs, partner_support

FC_MAX_R = 900     # their armies counted within at most this (a long T must not pull in the whole map)
FC_NONE = 1 << 20  # ratio when their side is 0
PARTNER_W = 0.7    # a base-kill partner's army at the leader's structure takes this much off the leader's side (it
                   # fights its own plan, not ours) ...
PARTNER_FLOOR = 0.3  # ... the leader's side never below this share of itself

# Order-linked forecast state (AI-IMPROVEMENT-PLAN §2, diagnostics only):
FC_SEQ = 'fcseq'          # state -> f64 monotonic attempt ID counter (1, 2, 3, ...)
FC_PEND = 'fcpend'        # faction -> pending attempt dynobj (between siege gate, join selection and addOrder)
FC_ORD = 'fcord'          # AIOrder -> bound attempt dynobj (cleared on stop/end and swept by sweep.py)
FC_SACT_ORD = 'fcsao'     # AIOrder -> game time sact fired (once per order, cleared on stop/end and swept)
FC_SDMG_ORD = 'fcsdo'     # AIOrder -> game time sdmg fired (first damage in Action, cleared on stop/end and swept)
FC_SACT_BASE = 'fcsab'    # AIOrder -> dynobj {t0, tl0, ah0, nu0} baseline at sact (cleared on stop/end and swept)
FC_STAGE_GATE = 1         # created at siege.py gate 1d
FC_STAGE_SEL = 2          # selected with non-empty res in join.py


def emit_fc_clear_pending(fb, b, cx, fac):
    """Remove any pending attempt for faction `fac` (safe if fac is null or absent)."""
    sk = _uid('fcpcl')
    fb.op('JNull', reg=fac, offset=sk)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, FC_PEND), fb.dyn(fac))
    fb.label(sk)


def emit_fc_clear_order(fb, b, cx, order):
    """Remove order-keyed forecast diagnostics state when an order stops or ends."""
    sk = _uid('fcocl')
    fb.op('JNull', reg=order, offset=sk)
    for mn in (FC_ORD, FC_SACT_ORD, FC_SDMG_ORD, FC_SACT_BASE):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, mn), fb.dyn(order))
    fb.label(sk)


def emit_fc_next_id(fb, b, cx, state, dst):
    """Allocate the next monotonic attempt ID (f64: 1, 2, 3, ...) into `dst` (keyed by `state`)."""
    sm = _global_map(fb, b, cx, FC_SEQ)
    q = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=q, src=b.const('f64', 0))
    got = b.call('haxe.ds.ObjectMap.get', sm, fb.dyn(state))
    sk = _uid('fcsq')
    fb.op('JNull', reg=got, offset=sk)
    fb.op('SafeCast', dst=q, src=got)
    fb.label(sk)
    fb.op('Add', dst=dst, a=q, b=b.const('f64', 1))
    b.call('haxe.ds.ObjectMap.set', sm, fb.dyn(state), fb.dyn(dst))


def emit_fc_set_pending(fb, b, cx, fac, rec):
    """Store pending attempt dynobj `rec` for faction `fac`."""
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, FC_PEND), fb.dyn(fac), fb.dyn(rec))


def emit_fc_pop_pending(fb, b, cx, fac, dst):
    """Read and immediately remove pending attempt for `fac` into dyn reg `dst` (nested calls see null)."""
    pm = _global_map(fb, b, cx, FC_PEND)
    fb.op('Null', dst=dst)
    sk = _uid('fcpop')
    fb.op('JNull', reg=fac, offset=sk)
    fb.op('Mov', dst=dst, src=b.call('haxe.ds.ObjectMap.get', pm, fb.dyn(fac)))
    b.call('haxe.ds.ObjectMap.remove', pm, fb.dyn(fac))
    fb.label(sk)


def emit_fc_bind_order(fb, b, cx, pending, order, fac, tgt, sa, aid_dst, skip):
    """Bind popped `pending` attempt to returned `order` when stage, ok, actor, target and siegeAction match.
    Sets `aid_dst` (f64) and falls through on bind; jumps to `skip` otherwise (order stays unlinked)."""
    fb.op('JNull', reg=pending, offset=skip)
    fb.op('JNull', reg=order, offset=skip)
    fb.op('JNull', reg=fac, offset=skip)
    fb.op('JNull', reg=tgt, offset=skip)
    fb.op('JNull', reg=sa, offset=skip)
    rec = fb.reg(cx.t('dynobj'))
    fb.op('SafeCast', dst=rec, src=pending)
    fb.op('JNull', reg=rec, offset=skip)
    st_r = fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=st_r, obj=rec, field=cx.s('st'))
    fb.op('JNotEq', a=st_r, b=b.const('i32', FC_STAGE_SEL), offset=skip)
    ok_r = fb.reg(cx.t('bool'))
    fb.op('DynGet', dst=ok_r, obj=rec, field=cx.s('ok'))
    fb.op('JFalse', cond=ok_r, offset=skip)
    rfac = fb.reg(cx.t('ent.Faction'))
    fb.op('DynGet', dst=rfac, obj=rec, field=cx.s('fac'))
    fb.op('JNull', reg=rfac, offset=skip)
    fb.op('JNotEq', a=rfac, b=fac, offset=skip)
    rtgt = fb.reg(cx.t('ent.Entity'))
    fb.op('DynGet', dst=rtgt, obj=rec, field=cx.s('tgt'))
    fb.op('JNull', reg=rtgt, offset=skip)
    fb.op('JNotEq', a=rtgt, b=tgt, offset=skip)
    rsa = fb.reg(cx.t('String'))
    fb.op('DynGet', dst=rsa, obj=rec, field=cx.s('sa'))
    fb.op('JNull', reg=rsa, offset=skip)
    fb.op('JNotEq', a=b.call('String.__compare', sa, fb.dyn(rsa)), b=b.const('i32', 0), offset=skip)
    fb.op('DynGet', dst=aid_dst, obj=rec, field=cx.s('aid'))
    b.put(rec, 'oid', fb.get(order, '__uid'))
    b.put(rec, 'ot', b.field(_state(fb, b, cx), 'time'))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, FC_ORD), fb.dyn(order), fb.dyn(rec))


def emit_fc_order_aid(fb, b, cx, order, dst_dyn):
    """Put boxed i32 attempt ID for `order` into dyn reg `dst_dyn`, or null when unlinked."""
    fb.op('Null', dst=dst_dyn)
    sk = _uid('fcoa')
    fb.op('JNull', reg=order, offset=sk)
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, FC_ORD), fb.dyn(order))
    fb.op('JNull', reg=rv, offset=sk)
    rec = fb.reg(cx.t('dynobj'))
    fb.op('SafeCast', dst=rec, src=rv)
    fb.op('JNull', reg=rec, offset=sk)
    aid_f = fb.reg(cx.t('f64'))
    fb.op('DynGet', dst=aid_f, obj=rec, field=cx.s('aid'))
    fb.op('Mov', dst=dst_dyn, src=fb.dyn(b.to_int(aid_f)))
    fb.label(sk)


def _emit_neutral_threat(fb, b, cx, pw, fac, place, r, t_reg, dst):
    """Neutral village (owner null) threat: max single at-war rival faction's threat within `r` (fog-aware, same
    approaching / OCC_W discounts as aimod_threat) + local raiders targeting `fac` within
    min(LOCAL, max(90.0, T * 4.0)) (speed ~4 raiders). Two rival factions are NOT a single combined defending army
    at a neutral village."""
    u = _uid('nt_')
    loop, done, owned, rlive, olive, ocnt, addf, full = (
        u + s for s in ('l', 'd', 'o', 'rl', 'ol', 'oc', 'af', 'fl')
    )
    zero = b.const('f64', 0)
    r_loc = b.const('f64', LOCAL)
    r_rdr = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=r_rdr, a=t_reg, b=b.const('f64', 4.0))
    fb.op('JSGte', a=r_rdr, b=b.const('f64', 90.0), offset=u + 'rlo')
    fb.op('Mov', dst=r_rdr, src=b.const('f64', 90.0))
    fb.label(u + 'rlo')
    fb.op('JSLte', a=r_rdr, b=r_loc, offset=u + 'rhi')
    fb.op('Mov', dst=r_rdr, src=r_loc)
    fb.label(u + 'rhi')
    horizon = b.const('f64', HORIZON)
    occ_w = _ratio(fb, b, OCC_W)
    busy_r = b.const('f64', BUSY_R)
    rmax, rdr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rmax, src=zero)
    fb.op('Mov', dst=rdr, src=zero)
    fb.op('Mov', dst=dst, src=zero)
    st = _state(fb, b, cx)
    armies = b.field(st, 'armies')
    fb.op('JNull', reg=armies, offset=done)
    alen = b.field(armies, 'length')
    rfm = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('New', dst=rfm)
    v_om = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v_om, fun=cx.fn('haxe.ds.$ObjectMap.__constructor__').findex.value, arg0=rfm)
    mp = _seen_map(fb, b, cx, fac)
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(st, 'time'))
    qx, qy = b.field(place, 'posx'), b.field(place, 'posy')
    ref_t = cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value
    noref = fb.reg(ref_t)
    fb.op('Null', dst=noref)
    lxo = fb.reg(cx.t('ent.Faction'))
    lwar = fb.reg(cx.t('bool'))
    fb.op('Null', dst=lxo)
    fb.op('Bool', dst=lwar, value=False)
    i = fb.reg(cx.t('i32'))
    d, eta, p, cur = (fb.reg(cx.t('f64')) for _ in range(4))
    oe = fb.reg(cx.t('ent.Entity'))
    x = _army_loop(fb, b, armies, alen, i, loop, done, transported=True)
    xo = b.call('ent.Entity.get_owner', x)
    fb.op('JNotNull', reg=xo, offset=owned)
    _raider_vs(fb, b, x, fac, u + 'rv', loop)
    fb.label(u + 'rv')
    gp_r = _ghost(fb, b, cx, fac, mp, now, x, rlive, loop, qx, qy, r_rdr, busy=True)
    fb.op('Add', dst=rdr, a=rdr, b=gp_r)
    fb.op('JAlways', offset=loop)
    fb.label(rlive)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', x, place))
    fb.op('JSGt', a=d, b=r_rdr, offset=loop)
    fb.op('Call1', dst=p, fun=pw, arg0=x)
    fb.op('Add', dst=rdr, a=rdr, b=p)
    fb.op('JAlways', offset=loop)
    fb.label(owned)
    fb.op('JEq', a=xo, b=fac, offset=loop)
    wc, wo = u + 'wc', u + 'wo'
    fb.op('JNotEq', a=xo, b=lxo, offset=wc)
    fb.op('JTrue', cond=lwar, offset=wo)
    fb.op('JAlways', offset=loop)
    fb.label(wc)
    fb.op('Mov', dst=lxo, src=xo)
    fb.op('Mov', dst=lwar, src=b.call('logic.state.State.areAtWar', st, fac, xo))
    fb.op('JFalse', cond=lwar, offset=loop)
    fb.label(wo)
    gp_o = _ghost(fb, b, cx, fac, mp, now, x, olive, loop, qx, qy, r, busy=True)
    fb.op('Mov', dst=p, src=gp_o)
    fb.op('JAlways', offset=addf)
    fb.label(olive)
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', x, place))
    fb.op('JSLte', a=d, b=r, offset=ocnt)
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', x), offset=loop)
    spd = b.call('ent.Unit.getSpeed', x, noref)
    fb.op('JSLte', a=spd, b=zero, offset=loop)
    fb.op('Sub', dst=eta, a=d, b=r)
    fb.op('SDiv', dst=eta, a=eta, b=spd)
    fb.op('JSGt', a=eta, b=horizon, offset=loop)
    _approaching(fb, b, cx, x, place, d, loop)
    fb.label(ocnt)
    fb.op('Call1', dst=p, fun=pw, arg0=x)
    occ = b.field(x, 'occupiedStructure')
    fb.op('JNull', reg=occ, offset=full)
    fb.op('Mov', dst=oe, src=occ)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', oe), b=xo, offset=full)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', oe, place), b=busy_r, offset=full)
    fb.op('Mul', dst=p, a=p, b=occ_w)
    fb.label(full)
    fb.label(addf)
    prev = b.call('haxe.ds.ObjectMap.get', rfm, fb.dyn(xo))
    fb.op('Mov', dst=cur, src=zero)
    fb.op('JNull', reg=prev, offset=u + 'np')
    fb.op('SafeCast', dst=cur, src=prev)
    fb.label(u + 'np')
    fb.op('Add', dst=cur, a=cur, b=p)
    b.call('haxe.ds.ObjectMap.set', rfm, fb.dyn(xo), fb.dyn(cur))
    fb.op('JSLte', a=cur, b=rmax, offset=loop)
    fb.op('Mov', dst=rmax, src=cur)
    fb.op('JAlways', offset=loop)
    fb.label(done)
    fb.op('Add', dst=dst, a=rmax, b=rdr)


def build_forecast(cx, helpers, pw, threat, cover, terrain, eta, militia, mission, owner_pw, dthreat, contest=False):
    """contest=True (aimod_forecast_c, the hunt's contest sizing): a place we contest against its besieger: its own
    militia and its owner's armies are not on their side (they fight the besieger too)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64'), cx.t('bool'), cx.t('hl.types.ArrayObj')],
            cx.t('f64'))
    b = B(fb)
    from rules import cost  # lazy: rules.cost imports the log helpers of rules.common
    t0 = cost.start(fb, cx)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=b.const('f64', FC_NONE))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    zero = b.const('f64', 0)
    for mn in ('fco', 'fco_t', 'fct', 'fct_raw', 'fcp_a', 'fcp_f', 'fcp_c', 'fcp_m', 'fcp_j'):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mn), fb.dyn(0), fb.dyn(zero))
    fb.op('JNull', reg=1, offset='end')
    ours, theirs, q, r, d = (fb.reg(cx.t('f64')) for _ in range(5))
    # their side's parts (maps `fcp_*` for the launch gate's attempt record): armies (threat, owner floor),
    # turret cover, militia
    ta, tc, tm, tfl = (fb.reg(cx.t('f64')) for _ in range(4))  # tfl: what the owner floor added to the armies
    for r_ in (ta, tc, tm, tfl):
        fb.op('Mov', dst=r_, src=zero)
    no_ent = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=no_ent)
    no_arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=no_arr)
    t_true, t_false = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_true, value=True)
    fb.op('Bool', dst=t_false, value=False)
    st = fb.reg(cx.t('ent.Structure'))  # the place as a structure (null for an army / point)
    fb.op('Null', dst=st)
    scl = fb.reg(cx.t('ent.$Structure'))
    fb.op('GetGlobal', dst=scl, **{'global': cx.global_of('ent.$Structure')})
    fb.op('JFalse', cond=b.call('hl.BaseType.check', scl, fb.dyn(1)), offset='nost')
    fb.op('SafeCast', dst=st, src=fb.dyn(1))
    fb.label('nost')
    po = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=po, src=b.call('ent.Entity.get_owner', 1))
    # their side: armies that can be there within T
    fb.op('Mul', dst=r, a=2, b=b.const('f64', CONTEST_SPD))
    fb.op('JSGte', a=r, b=b.const('f64', LOCAL), offset='rlo')
    fb.op('Mov', dst=r, src=b.const('f64', LOCAL))
    fb.label('rlo')
    fb.op('JSLte', a=r, b=b.const('f64', FC_MAX_R), offset='rhi')
    fb.op('Mov', dst=r, src=b.const('f64', FC_MAX_R))
    fb.label('rhi')
    # at a structure we attack that another faction owns: the owner's defenders (its rivals only where they stand, dthreat);
    # anywhere else the plain measure (our own structure, a field hunt, a neutral village, a defended ally)
    pown = fb.reg(cx.t('ent.Faction'))  # the owner whose defence this is; null: the plain measure
    fb.op('Null', dst=pown)
    if not contest:
        fb.op('JFalse', cond=3, offset='plain')
        fb.op('JNull', reg=st, offset='plain')
        fb.op('JNull', reg=po, offset='plain')
        fb.op('JEq', a=po, b=0, offset='plain')
        fb.op('Mov', dst=pown, src=po)
        fb.label('plain')
    fb.op('JNull', reg=pown, offset='thrp')
    fb.op('CallN', dst=theirs, fun=dthreat, args=[0, 1, r, pown, zero])
    fb.op('JAlways', offset='thrd')
    fb.label('thrp')
    # neutral village (st != null, po == null): max single at-war rival within r + raiders within min(LOCAL, max(90, T * 4))
    fb.op('JNull', reg=st, offset='thrp_pl')
    fb.op('JNotNull', reg=po, offset='thrp_pl')
    _emit_neutral_threat(fb, b, cx, pw, 0, 1, r, 2, theirs)
    fb.op('JAlways', offset='thrd')
    fb.label('thrp_pl')
    fb.op('Call3', dst=theirs, fun=threat, arg0=0, arg1=1, arg2=r)
    fb.label('thrd')
    # Both coalition adjustments require a fight against the structure's owner. A contest is against
    # the besieger, and a field hunt has no structure. Resolve the common eligibility check once.
    joint = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=joint, value=False)
    if not contest:
        fb.op('JNull', reg=st, offset='noown')
        fb.op('JNull', reg=po, offset='noown')
        fb.op('JEq', a=po, b=0, offset='noown')
        _bk_split(fb, b, cx, 0, po, 'split', 'nosplit')
        fb.label('split')
        fb.op('Bool', dst=joint, value=True)
        # A main base still draws its whole army home, even when our partners are there.
        fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', st), offset='nosplit')
        fb.op('JNull', reg=pown, offset='sp_p')  # the same measure as above, within BK_SPLIT_R (beyond it the leader's armies are split)
        fb.op('CallN', dst=q, fun=dthreat, args=[0, 1, b.const('f64', BK_SPLIT_R), pown, zero])
        fb.op('JAlways', offset='sp_d')
        fb.label('sp_p')
        fb.op('Call3', dst=q, fun=threat, arg0=0, arg1=1, arg2=b.const('f64', BK_SPLIT_R))
        fb.label('sp_d')
        fb.op('Sub', dst=d, a=theirs, b=q)
        fb.op('JSLte', a=d, b=zero, offset='nosplit')
        fb.op('Mul', dst=d, a=d, b=_ratio(fb, b, BK_SPLIT))
        fb.op('Add', dst=theirs, a=q, b=d)
        fb.label('nosplit')
        # At least the owner's armies as we know them.
        fb.op('Call2', dst=q, fun=owner_pw, arg0=0, arg1=st)
        fb.op('JSLte', a=q, b=theirs, offset='noown')
        fb.op('Sub', dst=tfl, a=q, b=theirs)
        fb.op('Mov', dst=theirs, src=q)
        fb.label('noown')
    fb.op('Mov', dst=ta, src=theirs)
    fb.op('CallN', dst=q, fun=cover, args=[0, 1, no_ent, t_false, no_arr])
    fb.op('Add', dst=theirs, a=theirs, b=q)
    fb.op('Mov', dst=tc, src=q)
    # our turrets (attack: x OWN_COVER_ATK)
    fb.op('CallN', dst=ours, fun=cover, args=[0, 1, no_ent, t_true, no_arr])
    fb.op('JFalse', cond=3, offset='cdef')
    fb.op('Mul', dst=ours, a=ours, b=_ratio(fb, b, OWN_COVER_ATK))
    fb.label('cdef')
    # the place's militia: ours on our structure, theirs elsewhere
    fb.op('JNull', reg=st, offset='nomil')
    fb.op('Call1', dst=q, fun=militia, arg0=st)
    fb.op('JEq', a=po, b=0, offset='milo')
    if contest:  # a contested village's militia fights its besieger, not us
        fb.op('JAlways', offset='nomil')
    fb.op('Add', dst=theirs, a=theirs, b=q)
    fb.op('Mov', dst=tm, src=q)
    fb.op('JAlways', offset='nomil')
    fb.label('milo')
    fb.op('Add', dst=ours, a=ours, b=q)
    fb.label('nomil')
    # committed vs timely: `ours` counts the given units in full (committed), `ours_t` (map `fco_t`) only the armies
    # that reach the place within T, like the units-less call (a Liberate's late armies joined a fight already lost)
    ours_t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ours_t, src=ours)
    # our armies that arrive in time: the given units, else all ours
    j = fb.reg(cx.t('i32'))
    ok = fb.reg(cx.t('bool'))
    ae = fb.reg(cx.t('ent.Entity'))
    arr = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Mov', dst=arr, src=4)
    fb.op('JNotNull', reg=arr, offset='given')
    fb.op('Mov', dst=arr, src=b.cast(fb.get(0, 'armies', 'array'), 'hl.types.ArrayObj'))
    fb.op('JNull', reg=arr, offset='adone')
    a = _army_loop(fb, b, arr, b.field(arr, 'length'), j, 'a', 'adone')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='a')
    fb.op('Mov', dst=ae, src=a)
    fb.op('Call2', dst=ok, fun=mission, arg0=0, arg1=a)
    fb.op('JFalse', cond=ok, offset='tm')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ae, 1), b=b.const('f64', RALLY_HERE), offset='a')
    fb.op('JAlways', offset='tm')
    fb.label('given')
    # an order's own armies count in full wherever they are: they are committed and on their way (the window limits
    # who else can join; Fremen's 8-army Liberate of Ashmon, 447 out, read 0 vs 0 at RAID_FC_T 75 s and was aborted
    # `weak` 2 s after launch, match 2026-10-23 21:3x)
    a2 = _army_loop(fb, b, arr, b.field(arr, 'length'), j, 'g', 'adone')
    fb.op('Mov', dst=ae, src=a2)
    fb.op('Call3', dst=d, fun=eta, arg0=0, arg1=ae, arg2=1)
    fb.op('JSGt', a=d, b=2, offset='late')  # committed, not timely
    fb.op('JAlways', offset='add')
    fb.label('tm')
    fb.op('Call3', dst=d, fun=eta, arg0=0, arg1=ae, arg2=1)
    fb.op('JSGt', a=d, b=2, offset='next')
    fb.label('add')
    aa = b.cast(fb.dyn(ae), 'ent.Army')
    fb.op('Call1', dst=q, fun=pw, arg0=aa)
    fb.op('Add', dst=ours, a=ours, b=q)
    fb.op('Add', dst=ours_t, a=ours_t, b=q)
    fb.op('JAlways', offset='next')
    fb.label('late')
    aa2 = b.cast(fb.dyn(ae), 'ent.Army')
    fb.op('Call1', dst=q, fun=pw, arg0=aa2)
    fb.op('Add', dst=ours, a=ours, b=q)
    fb.label('next')
    fb.op('JNotNull', reg=4, offset='g')
    fb.op('JAlways', offset='a')
    fb.label('adone')
    # base-kill plan, a joint attack: at the leader's structure (armyclaims._bk_split holds), the armies of our partners
    # (factions publicly at war with the leader, not with us) supporting this fight within LOCAL: x PARTNER_W taken
    # off their side, never below PARTNER_FLOOR of it (one place for every reader: the ratio and every sizing through
    # _fc_theirs; user: the coalition should chip at the leader together, not one by one)
    jh = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=jh, src=zero)
    fb.op('JFalse', cond=joint, offset='nojoint')
    jst = _state(fb, b, cx)
    jarr = b.field(jst, 'armies')
    fb.op('JNull', reg=jarr, offset='nojoint')
    jk = fb.reg(cx.t('i32'))
    ja = _army_loop(fb, b, jarr, b.field(jarr, 'length'), jk, 'jl', 'nojoint')
    jo = b.call('ent.Entity.get_owner', ja)
    fb.op('JNull', reg=jo, offset='jl')
    fb.op('JEq', a=jo, b=0, offset='jl')
    fb.op('JEq', a=jo, b=po, offset='jl')
    fb.op('JNotNull', reg=b.field(ja, 'harvestComponent'), offset='jl')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ja, 0), offset='jl')
    jd = b.call('ent.Entity.getDistTo', ja, 1)
    fb.op('JSGt', a=jd, b=b.const('f64', LOCAL), offset='jl')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', jst, 0, jo), offset='jl')  # not a partner of ours
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', jst, jo, po), offset='jl')
    partner_support(fb, b, cx, 0, ja, 1, po, jd, 'jl')
    fb.op('Call1', dst=q, fun=pw, arg0=ja)
    fb.op('Mul', dst=q, a=q, b=_ratio(fb, b, PARTNER_W))
    fb.op('Add', dst=jh, a=jh, b=q)
    fb.op('JAlways', offset='jl')
    fb.label('nojoint')
    # Preserve the enemy side before partner credit for callers that already sum the coalition.
    raw_theirs = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=raw_theirs, src=theirs)
    fb.op('JSLte', a=jh, b=zero, offset='jdone')
    jf = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=jf, a=theirs, b=_ratio(fb, b, PARTNER_FLOOR))
    fb.op('Sub', dst=theirs, a=theirs, b=jh)
    fb.op('JSGte', a=theirs, b=jf, offset='jdone')
    fb.op('Mov', dst=theirs, src=jf)
    fb.label('jdone')
    z = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=z, offset='noterr')
    fb.op('Call2', dst=q, fun=terrain, arg0=0, arg1=z)
    fb.op('Mul', dst=ours, a=ours, b=q)
    fb.op('Mul', dst=ours_t, a=ours_t, b=q)
    fb.label('noterr')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'fco'), fb.dyn(0), fb.dyn(ours))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'fco_t'), fb.dyn(0), fb.dyn(ours_t))
    # Persistent launch recording was removed from this generic query (AI-IMPROVEMENT-PLAN §2):
    # attempts are recorded at siege.py's gate, carried through join.py, and bound to AIOrder in inject.py.
    # the parts of this call's sides per faction (the launch gate's `sfc` row): their armies (ta, after the owner floor's lift
    # tfl: ta - tfl is what the armies measure read), turret cover tc, militia tm, partner credit jh taken off
    for mn, rg in (('fcp_a', ta), ('fcp_f', tfl), ('fcp_c', tc), ('fcp_m', tm), ('fcp_j', jh)):
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mn), fb.dyn(0), fb.dyn(rg))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'fct'), fb.dyn(0), fb.dyn(theirs))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'fct_raw'), fb.dyn(0), fb.dyn(raw_theirs))
    fb.op('JSLte', a=theirs, b=zero, offset='end')
    fb.op('SDiv', dst=res, a=ours, b=theirs)
    fb.label('end')
    fb.end_try(guard)
    cost.stop(fb, b, cx, 'hook.forecast_c' if contest else 'hook.forecast', t0)
    fb.op('Ret', ret=res)
    return fb.build()

