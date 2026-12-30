"""Political (Dune Governorship) pursuit lane helper (`aimod_gov_lane`).

Determines whether a faction should actively pursue Political victory (charter investment,
Standing pact ceiling, Landsraad agent staffing, and relaxed Governor forecast vote wall):
- Political victory enabled (`ROUTES_RAW & 4 != 0`, defaulting to 7 before first bkill tick),
- Landsraad-eligible house (`ent.Faction.hasAccessToLandsraad` and not `'Smugglers'`), and
- At least one of:
  1. Political-only victory (`ROUTES_RAW == 4`),
  2. Political councillor (`'mohiam'`, `'garon'`, or `'ibbo'`), or
  3. Organic mid-game fit: `Standing >= 300` and owns at least 1 Landsraad charter.

Cached as a single compiled HL helper in `helpers['gov_lane']` so callers emit only 1 `Call1` op.
Fails safe: returns `0` in a trap or on null inputs."""
from rules import bkstate as bks
from rules.common import B, FB, CN_RES_STANDING, _global_map, _state, _uid
from rules.factions.common import jump_if_councillor

GOV_LANE_STANDING = 300.0
GOV_LANE_COUNCILLORS = ('mohiam', 'garon', 'ibbo')
_RM = 'logic.state.ResolutionManager.'


def emit_gov_lane(fb, b, cx, fac, dst):
    """Set `i32` register `dst` to `1` if `fac` should actively pursue Political victory, else `0`.
    Initializes `dst` to `0` on all paths."""
    u = _uid('gl_')
    done, ret1, rr_ok, ch_lp = u + 'd', u + '1', u + 'r', u + 'l'
    i32 = cx.t('i32')
    zi, one, four = b.const('i32', 0), b.const('i32', 1), b.const('i32', 4)
    fb.op('Mov', dst=dst, src=zi)
    fb.op('JNull', reg=fac, offset=done)
    # Must be a Landsraad-eligible house (non-Fremen, non-Smugglers).
    fb.op('JFalse', cond=b.call('ent.Faction.hasAccessToLandsraad', fac), offset=done)
    fk = b.cast(fb.get(fac, 'kind'), 'String')
    fb.op('JNull', reg=fk, offset=done)
    fb.op('JEq', a=b.call('String.__compare', fk, fb.dyn(fb.string('Smugglers'))), b=zi, offset=done)
    # Must have Political victory enabled (`ROUTES_RAW & 4 != 0`).
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset=done)
    rraw, rbit = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=rraw, src=b.const('i32', 7))
    rrv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTES_RAW), fb.dyn(st))
    fb.op('JNull', reg=rrv, offset=rr_ok)
    fb.op('SafeCast', dst=rraw, src=rrv)
    fb.label(rr_ok)
    fb.op('And', dst=rbit, a=rraw, b=four)
    fb.op('JEq', a=rbit, b=zi, offset=done)
    # 1. Political-only victory (`ROUTES_RAW == 4`).
    fb.op('JEq', a=rraw, b=four, offset=ret1)
    # 2. Political councillor (`mohiam`, `garon`, or `ibbo`).
    for key in GOV_LANE_COUNCILLORS:
        jump_if_councillor(fb, b, cx, fac, key, ret1)
    # 3. Organic mid-game fit: Standing >= 300 AND charterCount >= 1.
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', CN_RES_STANDING)),
          b=b.const('f64', GOV_LANE_STANDING), offset=done)
    resm = b.field(st, 'resolutions')
    fb.op('JNull', reg=resm, offset=done)
    av = b.call(_RM + 'getAvailableCharters', resm)
    fb.op('JNull', reg=av, offset=done)
    ci = fb.reg(i32)
    cn = b.field(av, 'length')
    fb.op('Mov', dst=ci, src=zi)
    b.loop_head(ch_lp)
    fb.op('JSGte', a=ci, b=cn, offset=done)
    ce = b.call('hl.types.ArrayObj.getDyn', av, ci)
    fb.op('Incr', dst=ci)
    fb.op('JNull', reg=ce, offset=ch_lp)
    cid = fb.get(ce, 'id')
    fb.op('JNull', reg=cid, offset=ch_lp)
    fb.op('JEq', a=b.call(_RM + 'getCharterOwner', resm, b.cast(cid, 'String')), b=fac, offset=ret1)
    fb.op('JAlways', offset=ch_lp)
    fb.label(ret1)
    fb.op('Mov', dst=dst, src=one)
    fb.label(done)


def _build_gov_lane(cx):
    """aimod_gov_lane(fac: ent.Faction) -> i32: cached HL wrapper around `emit_gov_lane`."""
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('i32'))
    b = B(fb)
    res = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=res, src=b.const('i32', 0))
    guard = fb.try_()
    emit_gov_lane(fb, b, cx, 0, res)
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def gov_lane(fb, b, cx, helpers, fac, dst, new_ids=None):
    """Set `i32` register `dst` to `1` if `fac` should actively pursue Political victory, else `0`.
    Caches the compiled HL helper in `helpers['gov_lane']` when `helpers` is available, else inlines."""
    if helpers is not None:
        key = 'gov_lane'
        if key not in helpers:
            helpers[key] = _build_gov_lane(cx)
        if new_ids is not None:
            new_ids.add(helpers[key])
        fb.op('Call1', dst=dst, fun=helpers[key], arg0=fac)
        return dst
    emit_gov_lane(fb, b, cx, fac, dst)
    return dst
