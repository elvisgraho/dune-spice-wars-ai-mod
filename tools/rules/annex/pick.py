"""What an Annex gauge fire may draw (docs/AI-POLICY.md "Annex pick"): two emitters for the end of valuation.py's top-3 swap,
reached only when an affordable candidate exists (the best itself, or the one the swap walked to).

`drop_unaffordable`: vanilla's `tryAction` takes `pickMapBest(scores, valueCache[877])` (Insane 2 ... Easy 5) and then a
weighted random `pickWeight` over that top, and ends `MissingResources` (gauge x0.85, Authority reserved for the dearer village)
when the draw is unaffordable. The swap only reordered: the unaffordable best stayed in the map at 0.99 x the pick's score, a
coin flip. Killplan 043714 (Smugglers g2806): Damwahad (cost 175, 36) affordable at Authority 211, Aldalus (410, 34) drawn,
`MissingResources` 199, and the next fire ~220 g later (the gauge fills at Authority production / the average cost of the top 3).
Every scored candidate that cannot be paid now leaves the map while another can (the pressed village and a leading
external goal stay). A Hegemony focus that yielded to the swap must also yield in the weighted draw.

`wake_gauge`: a fire that ended `MissingResources` (map `amiss` faction -> time, set by rules/annexkeep.py's onActionEnd
wrapper, cleared by any other Annexation end) leaves the Authority to arrive and waits for the gauge to fill again from x0.85:
Smugglers g2578 was 7.6 short of Damwahad, affordable ~20 g later, and the next fire came at g2806. The first scan after that
with a payable candidate lifts the Annexation gauge to GAUGE_FIRE once (the flag is cleared at once, so a launch that fails for
armies waits for the gauge as before, no re-lift). Log `alift` (f, au, gv the gauge before, n scored candidates)."""
from rules.common import (B, FB, GAUGE_FIRE, RES_AUTHORITY, _army_loop, _fac_map, _global_map,
                          _has_trait, _log_ev, _my_armies, _ratio, _state, _throttle, _uid)

NEA_MIN_IDLE = 2        # sidle[fac] >= 2 so NoAvailableArmy / early game never trips
NEA_HOARD_COMBAT = 4    # living combat armies floor when Authority >= NEA_WAKE_AU relaxes sidle < NEA_MIN_IDLE
NEA_FAIL_N = 2          # consecutive NotEnoughArmies / ArmyNotStrongEnough Annex fails in NEA_FAIL_WIN before demotion
NEA_FAIL_WIN = 180.0    # s: window for consecutive NEA Annex failures (gauge cycles ~40-55 s apart)
NEA_DEMOTE_T = 75.0     # s: initial temporary demotion duration
NEA_DEMOTE_MAX = 180.0  # s: max temporary demotion duration on repeated failure
NEA_WAKE_AU = 250.0     # Authority floor to wake Annexation gauge when a demoted target yields to an alternative
NEA_WAKE_THROTTLE = 30  # s: per-faction throttle on NEA fallback gauge wake (`anwk`)


def _cached_fid(cx, helpers, key):
    if helpers is not None and key in helpers:
        return helpers[key]
    cache = getattr(cx, '_nea_fids', None)
    return cache.get(key) if cache is not None else None


def _store_fid(cx, helpers, key, fid):
    if helpers is not None:
        helpers[key] = fid
    cache = getattr(cx, '_nea_fids', None)
    if cache is None:
        cache = {}
        cx._nea_fids = cache
    cache[key] = fid


def build_nea_fail(cx):
    """Cached HL helper `aimod_nea_fail(fac, tgt, kind) -> void` (called from `siege.py` `rec_none`):
    Tracks consecutive per-faction Annex `NotEnoughArmies` / `ArmyNotStrongEnough` failures (`afnc`/`afnt`) on an
    affordable target when `sidle[fac] >= NEA_MIN_IDLE` (or `Authority >= NEA_WAKE_AU` with >= `NEA_HOARD_COMBAT`
    living combat armies); after `NEA_FAIL_N` within `NEA_FAIL_WIN`, temporarily demotes `tgt` in `afnd[fac][tgt]`
    (`NEA_DEMOTE_T`, doubling up to `NEA_DEMOTE_MAX` via `afnb`) and logs `aneadem`."""
    helpers = getattr(cx, 'helpers', None)
    cached = _cached_fid(cx, helpers, '_nea_fail')
    if cached is not None:
        return cached
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('String')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    zi = b.const('i32', 0)
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=zi, offset='end')
    aev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'aend'), fb.dyn(0))
    fb.op('JNull', reg=aev, offset='end')
    aes = b.cast(aev, 'String')
    fb.op('JEq', a=b.call('String.__compare', aes, fb.dyn(fb.string('NotEnoughArmies'))), b=zi, offset='aend_ok')
    fb.op('JNotEq', a=b.call('String.__compare', aes, fb.dyn(fb.string('ArmyNotStrongEnough'))), b=zi, offset='end')
    fb.label('aend_ok')
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sidle'), fb.dyn(0))
    fb.op('JNull', reg=sv, offset='end')
    idle = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=idle, src=sv)
    fb.op('JSGte', a=idle, b=b.const('i32', NEA_MIN_IDLE), offset='idle_ok')
    # Hoarded Authority + standing combat force: demote unreachable/claim-stripped Annex target even when sidle < 2
    fb.op('JSLt', a=b.call('ent.Faction.getResource', 0, b.const('i32', RES_AUTHORITY)),
          b=b.const('f64', NEA_WAKE_AU), offset='end')
    carr, clen = _my_armies(fb, b, 0, 'end')
    ci, ccnt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ccnt, src=zi)
    ca = _army_loop(fb, b, carr, clen, ci, 'cl_l', 'cl_d')
    fb.op('JNotNull', reg=b.field(ca, 'harvestComponent'), offset='cl_l')
    _has_trait(fb, b, cx, ca, 'Assassin_Trait', 'cl_l')
    fb.op('Incr', dst=ccnt)
    fb.op('JSGte', a=ccnt, b=b.const('i32', NEA_HOARD_COMBAT), offset='idle_ok')
    fb.op('JAlways', offset='cl_l')
    fb.label('cl_d')
    fb.op('JAlways', offset='end')
    fb.label('idle_ok')
    st = b.as_a(1, 'ent.Structure', 'end')
    sg = b.field(st, 'siege')
    fb.op('JNull', reg=sg, offset='end')
    ocf = cx.fn('ent.comp.SiegeComponent.getOccupationActionCost')
    ocd = cx.code.types[ocf.type.value].definition
    ocn = fb.reg(ocd.args[2].value)
    fb.op('Null', dst=ocn)
    cost = fb.reg(ocd.ret.value)
    fb.op('Call4', dst=cost, fun=ocf.findex.value, arg0=sg, arg1=2, arg2=ocn, arg3=0)
    fb.op('JNull', reg=cost, offset='end')
    ctl = b.field(0, 'aiController')
    fb.op('JNull', reg=ctl, offset='end')
    miss = b.call('logic.ai.AIController.getMissingResources', ctl, cost, fb.dyn(b.const('i32', 3)))
    fb.op('JNull', reg=miss, offset='aff_ok')
    fb.op('JSGt', a=b.field(miss, 'length'), b=zi, offset='end')
    fb.label('aff_ok')
    fcm = _fac_map(fb, b, cx, 'afnc', 0)
    ftm = _fac_map(fb, b, cx, 'afnt', 0)
    fdm = _fac_map(fb, b, cx, 'afnd', 0)
    fbm = _fac_map(fb, b, cx, 'afnb', 0)
    now, dt, cnt, dur, dl = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('Mov', dst=cnt, src=b.const('f64', 1))
    tv = b.call('haxe.ds.ObjectMap.get', ftm, fb.dyn(1))
    fb.op('JNull', reg=tv, offset='fnew')
    fb.op('SafeCast', dst=dt, src=tv)
    fb.op('Sub', dst=dt, a=now, b=dt)
    fb.op('JSGt', a=dt, b=b.const('f64', NEA_FAIL_WIN), offset='fnew')
    cv = b.call('haxe.ds.ObjectMap.get', fcm, fb.dyn(1))
    fb.op('JNull', reg=cv, offset='fnew')
    fb.op('SafeCast', dst=cnt, src=cv)
    fb.op('Add', dst=cnt, a=cnt, b=b.const('f64', 1))
    fb.op('JAlways', offset='fcnt')
    fb.label('fnew')
    b.call('haxe.ds.ObjectMap.set', ftm, fb.dyn(1), fb.dyn(now))
    fb.label('fcnt')
    b.call('haxe.ds.ObjectMap.set', fcm, fb.dyn(1), fb.dyn(cnt))
    fb.op('JSLt', a=cnt, b=b.const('f64', NEA_FAIL_N), offset='end')
    fb.op('Mov', dst=dur, src=b.const('f64', NEA_DEMOTE_T))
    dv = b.call('haxe.ds.ObjectMap.get', fdm, fb.dyn(1))
    fb.op('JNull', reg=dv, offset='dset')
    fb.op('SafeCast', dst=dt, src=dv)
    fb.op('Sub', dst=dt, a=now, b=dt)
    fb.op('JSGt', a=dt, b=b.const('f64', NEA_FAIL_WIN), offset='dset')
    bv = b.call('haxe.ds.ObjectMap.get', fbm, fb.dyn(1))
    fb.op('JNull', reg=bv, offset='ddbl')
    fb.op('SafeCast', dst=dur, src=bv)
    fb.label('ddbl')
    fb.op('Add', dst=dur, a=dur, b=dur)
    fb.op('JSLte', a=dur, b=b.const('f64', NEA_DEMOTE_MAX), offset='dset')
    fb.op('Mov', dst=dur, src=b.const('f64', NEA_DEMOTE_MAX))
    fb.label('dset')
    b.call('haxe.ds.ObjectMap.set', fbm, fb.dyn(1), fb.dyn(dur))
    fb.op('Add', dst=dl, a=now, b=dur)
    b.call('haxe.ds.ObjectMap.set', fdm, fb.dyn(1), fb.dyn(dl))
    b.call('haxe.ds.ObjectMap.remove', fcm, fb.dyn(1))
    b.call('haxe.ds.ObjectMap.remove', ftm, fb.dyn(1))
    if helpers is not None and 'log' in helpers and 'ent' in helpers:
        au = b.call('ent.Faction.getResource', 0, b.const('i32', RES_AUTHORITY))
        _log_ev(fb, b, cx, helpers, 'aneadem', [('f', fb.get(0, 'kind')), ('tgt', 1), ('idle', idle),
                                                ('au', au), ('dur', dur)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    _store_fid(cx, helpers, '_nea_fail', fid)
    return fid


def build_nea_clear(cx):
    """Cached HL helper `aimod_nea_clear(fac, tgt) -> void` (called from `siege.py` `rec_ok`):
    Clears `tgt` from `afnc[fac]`, `afnt[fac]`, `afnd[fac]`, and `afnb[fac]` once an order is created."""
    helpers = getattr(cx, 'helpers', None)
    cached = _cached_fid(cx, helpers, '_nea_clear')
    if cached is not None:
        return cached
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    for name in ('afnc', 'afnt', 'afnd', 'afnb'):
        skip = _uid('nc')
        cur = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, name), fb.dyn(0))
        fb.op('JNull', reg=cur, offset=skip)
        b.call('haxe.ds.ObjectMap.remove', b.cast(cur, 'haxe.ds.ObjectMap'), fb.dyn(1))
        fb.label(skip)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    _store_fid(cx, helpers, '_nea_clear', fid)
    return fid


def build_nea_filter(cx, helpers):
    """Cached HL helper `aimod_nea_filter(list, fac, res, prs, gld) -> bool`:
    Runs right after `drop_unaffordable` when every scored candidate in `res` is affordable. Removes targets with
    `afnd[fac][se] > now` (sparing `prs` and external high goals `gld` with `rev > 0`; own focus `rev == 0` yields)
    only while at least one non-demoted positive-scored alternative exists in `res`. When >= 1 entry is removed and
    `Authority >= NEA_WAKE_AU` (throttled 30s via `anwk[fac]`), lifts the Annexation gauge to `GAUGE_FIRE`."""
    if helpers is None:
        helpers = getattr(cx, 'helpers', None)
    cached = _cached_fid(cx, helpers, '_nea_filter')
    if cached is not None:
        return cached
    orig = cx.fn('logic.ai.$HScoring.structures')
    ft = cx.code.types[orig.type.value].definition
    fb = FB(cx, [ft.args[0].value, ft.args[1].value, ft.ret.value, cx.t('dyn'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    ret = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ret, value=False)
    guard = fb.try_()
    for r_ in (0, 1, 2):
        fb.op('JNull', reg=r_, offset='end')
    dmv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'afnd'), fb.dyn(1))
    fb.op('JNull', reg=dmv, offset='end')
    dm = b.cast(dmv, 'haxe.ds.ObjectMap')
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    n = b.field(0, 'length')
    fb.op('JSLte', a=n, b=zi, offset='end')
    now = b.field(_state(fb, b, cx), 'time')
    i, alt_cnt, dem_cnt, rem = (fb.reg(cx.t('i32')) for _ in range(4))
    se = fb.reg(cx.t('ent.Entity'))
    sc, dl = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=i, src=zi)
    fb.op('Mov', dst=alt_cnt, src=zi)
    fb.op('Mov', dst=dem_cnt, src=zi)
    b.loop_head('p1')
    fb.op('JSGte', a=i, b=n, offset='p1_done')
    s1 = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s1, offset='p1')
    fb.op('Mov', dst=se, src=s1)
    sv1 = b.call('haxe.ds.ObjectMap.get', 2, fb.dyn(se))
    fb.op('JNull', reg=sv1, offset='p1')
    fb.op('SafeCast', dst=sc, src=sv1)
    fb.op('JSLte', a=sc, b=zero, offset='p1')
    dv1 = b.call('haxe.ds.ObjectMap.get', dm, fb.dyn(se))
    fb.op('JNull', reg=dv1, offset='p1_alt')
    fb.op('SafeCast', dst=dl, src=dv1)
    fb.op('JSLte', a=dl, b=now, offset='p1_alt')
    fb.op('Incr', dst=dem_cnt)
    fb.op('JAlways', offset='p1')
    fb.label('p1_alt')
    fb.op('Incr', dst=alt_cnt)
    fb.op('JAlways', offset='p1')
    fb.label('p1_done')
    fb.op('JSLte', a=dem_cnt, b=zi, offset='end')
    fb.op('JSLte', a=alt_cnt, b=zi, offset='end')
    fb.op('Mov', dst=i, src=zi)
    fb.op('Mov', dst=rem, src=zi)
    b.loop_head('p2')
    fb.op('JSGte', a=i, b=n, offset='p2_done')
    s2 = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s2, offset='p2')
    fb.op('Mov', dst=se, src=s2)
    sv2 = b.call('haxe.ds.ObjectMap.get', 2, fb.dyn(se))
    fb.op('JNull', reg=sv2, offset='p2')
    fb.op('SafeCast', dst=sc, src=sv2)
    fb.op('JSLte', a=sc, b=zero, offset='p2')
    fb.op('JEq', a=fb.dyn(se), b=3, offset='p2')
    fb.op('JEq', a=se, b=4, offset='p2')  # caller passes only an external high goal
    dv2 = b.call('haxe.ds.ObjectMap.get', dm, fb.dyn(se))
    fb.op('JNull', reg=dv2, offset='p2')
    fb.op('SafeCast', dst=dl, src=dv2)
    fb.op('JSLte', a=dl, b=now, offset='p2')
    b.call('haxe.ds.ObjectMap.remove', 2, fb.dyn(se))
    fb.op('Incr', dst=rem)
    fb.op('JAlways', offset='p2')
    fb.label('p2_done')
    fb.op('JSLte', a=rem, b=zi, offset='end')
    fb.op('Bool', dst=ret, value=True)
    au = b.call('ent.Faction.getResource', 1, b.const('i32', RES_AUTHORITY))
    fb.op('JSLt', a=au, b=b.const('f64', NEA_WAKE_AU), offset='end')
    ctl = b.field(1, 'aiController')
    fb.op('JNull', reg=ctl, offset='end')
    mil = b.field(ctl, 'aiMilitary')
    fb.op('JNull', reg=mil, offset='end')
    gauges = b.cast(fb.get(mil, 'gauges'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=gauges, offset='end')
    fire = b.const('f64', GAUGE_FIRE)
    j = fb.reg(cx.t('i32'))
    gk = fb.reg(cx.t('String'))
    gv = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('gl')
    fb.op('JSGte', a=j, b=b.field(gauges, 'length'), offset='end')
    g = b.call('hl.types.ArrayObj.getDyn', gauges, j)
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=g, offset='gl')
    fb.op('DynGet', dst=gk, obj=g, field=cx.s('kind'))
    fb.op('JNull', reg=gk, offset='gl')
    fb.op('JNotEq', a=b.call('String.__compare', gk, fb.dyn(fb.string('Annexation'))), b=zi, offset='gl')
    fb.op('DynGet', dst=gv, obj=g, field=cx.s('value'))
    fb.op('JSGte', a=gv, b=fire, offset='end')
    _throttle(fb, b, cx, 'anwk', 1, NEA_WAKE_THROTTLE, 'end')
    fb.op('DynSet', obj=g, field=cx.s('value'), src=fire)
    if helpers is not None and 'log' in helpers and 'ent' in helpers:
        _log_ev(fb, b, cx, helpers, 'alift', [('f', fb.get(1, 'kind')), ('au', au), ('gv', gv), ('n', n)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=ret)
    fid = fb.build()
    _store_fid(cx, helpers, '_nea_filter', fid)
    return fid


def promote_swap(fb, b, cx, scores, first, second, pick, score):
    """Keep the original order in the Annex-keep ranking behind the chosen affordable village.

    Only change scores after every hold has released. The actual launch draw also removes unpayable entries.
    """
    done = _uid('aprom')
    adjusted = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=adjusted, a=score, b=_ratio(fb, b, 0.99))
    b.call('haxe.ds.ObjectMap.set', scores, fb.dyn(first), fb.dyn(adjusted))
    fb.op('JEq', a=pick, b=second, offset=done)
    fb.op('Mul', dst=adjusted, a=score, b=_ratio(fb, b, 0.98))
    b.call('haxe.ds.ObjectMap.set', scores, fb.dyn(second), fb.dyn(adjusted))
    fb.label(done)


def drop_unaffordable(fb, b, cx, fac, n, res, i, se, prs, gld, affordable):
    """Remove from `res` every candidate of list reg 0 (length n) whose Annex cost is not payable now (`affordable(st, no)`:
    falls through when payable, else jumps to `no`), except the pressed village and external high goal. Share those
    exceptions with the army availability filter. Autonomous holds have already been judged in valuation."""
    external = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=external)
    if gld is not None:
        ready = _uid('apg')
        fb.op('JNull', reg=gld, offset=ready)
        fx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'goalfx'), fb.dyn(fac))
        fb.op('JNull', reg=fx, offset=ready)
        rev = fb.reg(cx.t('i32'))
        fb.op('DynGet', dst=rev, obj=fx, field=cx.s('rev'))
        fb.op('JSLte', a=rev, b=b.const('i32', 0), offset=ready)
        fb.op('Mov', dst=external, src=gld)
        fb.label(ready)
    head, no, done = _uid('apd'), _uid('apm'), _uid('apx')
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=i, b=n, offset=done)
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset=head)
    fb.op('Mov', dst=se, src=s)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', res, fb.dyn(se)), offset=head)
    fb.op('JEq', a=fb.dyn(se), b=prs, offset=head)
    fb.op('JEq', a=se, b=external, offset=head)
    affordable(se, no)
    fb.op('JAlways', offset=head)
    fb.label(no)
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(se))
    fb.op('JAlways', offset=head)
    fb.label(done)
    nf = build_nea_filter(cx, getattr(cx, 'helpers', None))
    fb.op('CallN', dst=fb.reg(cx.t('bool')), fun=nf, args=[0, fac, res, prs, external])


def wake_gauge(fb, b, cx, helpers, fac, n, *, chain_target=None):
    """Wake a payable Annexation after MissingResources or for a nearby winning force."""
    done, head = _uid('awd'), _uid('awl')
    amiss = _global_map(fb, b, cx, 'amiss')
    if chain_target is None:
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', amiss, fb.dyn(fac)), offset=done)
    b.call('haxe.ds.ObjectMap.remove', amiss, fb.dyn(fac))
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset=done)
    mil = b.field(ctl, 'aiMilitary')
    fb.op('JNull', reg=mil, offset=done)
    gauges = b.cast(fb.get(mil, 'gauges'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=gauges, offset=done)
    zi = b.const('i32', 0)
    fire = b.const('f64', GAUGE_FIRE)
    j = fb.reg(cx.t('i32'))
    gk = fb.reg(cx.t('String'))
    gv = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=j, src=zi)
    b.loop_head(head)
    fb.op('JSGte', a=j, b=b.field(gauges, 'length'), offset=done)
    g = b.call('hl.types.ArrayObj.getDyn', gauges, j)
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=g, offset=head)
    fb.op('DynGet', dst=gk, obj=g, field=cx.s('kind'))
    fb.op('JNull', reg=gk, offset=head)
    fb.op('JNotEq', a=b.call('String.__compare', gk, fb.dyn(fb.string('Annexation'))), b=zi, offset=head)
    fb.op('DynGet', dst=gv, obj=g, field=cx.s('value'))
    fb.op('JSGte', a=gv, b=fire, offset=done)  # full already: the fire is coming
    fb.op('DynSet', obj=g, field=cx.s('value'), src=fire)
    _log_ev(fb, b, cx, helpers, 'alift', [('f', fb.get(fac, 'kind')),
                                          ('au', b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))),
                                          ('gv', gv), ('n', n)] +
            ([('chain', chain_target)] if chain_target is not None else []))
    fb.label(done)
