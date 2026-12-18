"""Underworld HQs (Smugglers; AI-POLICY §5a "Underworld HQs"): how many, where, and which extensions.

The failure (user match notes): vanilla `AIController.checkUWHeadquarters` installs a new HQ whenever at most one of
ours has no extension, with no cap, so Smugglers sank all Authority into HQs (escalating cost 5, 10, 15, ...). Its
village score (`HScoring.headquarterStructures`) has no faction spread and no recapture risk. Regular extensions have
no case in `getBuildingStructureScore`: base + cdb aiWeights, so Whisperers Lair went onto villages with no Intel and
host-gain extensions were built.

- **Cap** (`uhq-cap`, wrapper of the regularUpdate -> checkUWHeadquarters call): no new HQ while ours (kind
  UWHeadquarters, not major ones) >= max(UHQ_MIN, UHQ_PER_VILLAGE x our villages). Built ones stay. Log `uhqcap`.
- **Placement** (`uhq-place`, wrapper of the headquarterStructures call): one HQ in every faction first (while a
  candidate's owner hosts none of ours, candidates of covered owners are dropped); score = (vanilla + UHQ_PLACE_W x the
  best production-extension gain there) x (1 + UHQ_MB_W x closeness to the owner's main base within UHQ_MB_R). Vanilla
  still picks among its top 2 at random by weight. Log `uhqp` (throttled).
- **Extensions** (`uhq-ext`, wrapper under turret-steer on the scoring closure's getBuildingStructureScore call): a pair
  on a regular HQ of ours scores aimod_uhqval(host village, k, faction): UHQ_EXT table (Harvesters' Union flat UHQ_HU; a
  production extension UHQ_EXT_BASE + its gain from the host's current production, only once the host produces a
  listed resource at its minimum); anything
  else NaN (dropped: the slot waits until the village produces something worth taking). Vanilla NaN (not buildable)
  stays NaN; a pair on a full HQ (no empty slot) is NaN too: vanilla scores pairs without slots, picks among its top 2
  only, and a full HQ's Harvesters' Union pair at UHQ_HU failed every pick and starved the village buildings. Log
  `uhqx` once per HQ per 60 s (the first scored pair of the HQ, so it shows the leading extension, not every one scored: 125938
  Smugglers logged Water Thieves 8 times and built it 5 times). The water extension (Water Thieves, 30% of the host's water) has
  a second score while the faction's reach is short (`reachwater.reach_need`: a fresh max supply lack of a walk it priced, any
  size): UHQ_EXT_BASE + the host's water x share x UHQ_REACH_WATER_W, at most the water the lack asks for (lack / MS_PER_WATER),
  with no minimum host production; the higher of the two stands. Effect (125938, data `WaterSmugglers` `UH_OutpostProdRatio` 0.3):
  Smugglers' first Water Thieves (g4902, Fremen host Damnun) took net water 37.9 -> 43.4, so one extension is +3 to +6 water
  (15-30 max supply at MS_PER_WATER 5) against a lack of 180-370: it is the third lever behind Guerrilla Tactics (+15) and Recycling
  Vats (+10, +1 per Dew Collector: 43.4 -> 57.3 at g5123), not a fix of its own.
- **Pay** (`aimod_uhqpay(v, f)`): what an HQ of ours in village v pays: its best production-extension gain per day (Solari-equivalent
  income). Logged only (`uhqp` pay, `uhqres` pay, the placement's `mx`): it no longer lifts anything. It counted Solari while Solari
  sat at 5-20k, and an HQ's zone is not no-drain ground (docs/strategy/Smugglers.md).
- **Weigh** (cap wrapper): an install's Authority (UHQ_AUTH x (n + 1), face) is weighed against the Annex it delays. That Annex is
  the foothold pick's (the dearer of the denial reading `bkstate.denial_need` and the chain reading `chain_need`, posted while the pick
  waits for free armies too; fresh readings; killplan 134810: Authority 63 -> 116 against the cost, then an HQ took 40-50 five times),
  else the cheapest neutral candidate of the last Annex scoring (`acmin`, any age: the reading stands until a scoring replaces or
  removes it). None: nothing to delay, the install passes. The install passes when the Authority left after it still covers that cost,
  or when its Hegemony per Authority, days left x UHQ_HEG_DAY / its Authority, reaches the Annex's, a village (`ControlledRegions`
  of the running map, +600..800) / the Annex's Authority. Days left = the earliest finish any faction forecasts (`vhfin0`). A blocked
  install logs `uhqhold` (foothold reading: n, left, need) or `uhqres` (cheapest Annex: n, au, left, cmin) with days / vhq / van;
  every pass that can install logs `uhqpass` (`why` 1 no Annex reading, 2 the Annex stays payable, 3 the install wins; n, au, left,
  cref, days, vhq, van; Authority >= half the face cost, 10 s throttle).
  Replaced (killplan 20261218-091121, 19 HQs for ~875 Authority): the age gate on `acmin` (UHQ_RES_T 120 s, the baseline commit
  9c4f928) and the stone's 300 s (UHQ_LV_T, c387c04): Smugglers wrote no Annex scoring row between g810 and g2530, so the reserve was
  off while six installs took 255 Authority (g1317-1324) and three more went through by g2395; the soft / near gates
  (UHQ_SOFT_PER_VILLAGE / UHQ_NEAR_AU, 9c4f928): a costly Annex lowers the Annex's value per Authority, which now does that job; the pay
  lift (3cd5420): Solari-equivalent income against Authority.
Fails safe: every wrapper runs vanilla on error (trap), and the score wrappers keep vanilla's value."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.hegfinish import _heg_val, VH_VILLAGE
from rules.reachwater import reach_need


def _nan(fb, b, cx):
    r = fb.reg(cx.t('f64'))
    z = b.const('f64', 0)
    fb.op('SDiv', dst=r, a=z, b=z)
    return r


def _is_kind(fb, b, s, kind, no):
    """Jump to `no` unless structure s has kind `kind` (a dyn String register built once, outside loops: a string
    per iteration allocates)."""
    k = b.field(s, 'kind')
    fb.op('JNull', reg=k, offset=no)
    fb.op('JNotEq', a=b.call('String.__compare', k, kind), b=b.const('i32', 0), offset=no)


def _gain(fb, b, cx, v, spec, out, ok):
    """out = sum over spec of max(0, v's production of the resource) x share x weight; ok = some resource reaches
    its minimum production."""
    gp = cx.fn('ent.Structure.getResourceProduction')
    gpa = [a.value for a in cx.code.types[gp.type.value].definition.args]
    fb.op('Mov', dst=out, src=b.const('f64', 0))
    fb.op('Bool', dst=ok, value=False)
    zero = b.const('f64', 0)
    for res, share, w, lo in spec:
        nul = []
        for t_ in gpa[2:]:
            r_ = fb.reg(t_)
            fb.op('Null', dst=r_)
            nul.append(r_)
        p = fb.reg(cx.t('f64'))
        fb.op('CallN', dst=p, fun=gp.findex.value, args=[v, b.const('i32', res)] + nul)
        skip = _uid('gneg')
        fb.op('JSLte', a=p, b=zero, offset=skip)  # NaN fails too
        low = _uid('glow')
        fb.op('JSLt', a=p, b=_ratio(fb, b, lo), offset=low)
        fb.op('Bool', dst=ok, value=True)
        fb.label(low)
        fb.op('Mul', dst=p, a=p, b=_ratio(fb, b, share * w))
        fb.op('Add', dst=out, a=out, b=p)
        fb.label(skip)


def _reach_water(fb, b, cx, v, fac, spec, res):
    """The supply-bound score of a water extension (spec has a RES_WATER line): while faction register `fac` reads a max supply lack
    (rules/reachwater.py `reach_need`, any size), the extension is worth the water it adds to the host's water, weighted
    UHQ_REACH_WATER_W (not the table's 3), at most the water the lack asks for (lack / MS_PER_WATER), no minimum host production:
    res (f64) is raised to UHQ_EXT_BASE + that when it is NaN or lower. Falls through to the caller's `end` label otherwise
    (killplan 20261218-125938: Smugglers' Water Thieves, 30% of the host's water, stood unbuilt to g4902 behind the 9-water
    floor; the first one added +5.5 water at a Fremen host while the lack stood 180-370)."""
    need, g, ok = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('bool'))
    reach_need(fb, b, cx, fac, need, 'end')
    (_, share, w, _), = [s_ for s_ in spec if s_[0] == RES_WATER]
    _gain(fb, b, cx, v, [(RES_WATER, share, UHQ_REACH_WATER_W, 0)], g, ok)
    fb.op('JFalse', cond=ok, offset='end')
    cap, fit = fb.reg(cx.t('f64')), _uid('rwc')
    fb.op('Mul', dst=cap, a=need, b=_ratio(fb, b, UHQ_REACH_WATER_W / MS_PER_WATER))
    fb.op('JSLte', a=g, b=cap, offset=fit)
    fb.op('Mov', dst=g, src=cap)
    fb.label(fit)
    fb.op('Add', dst=g, a=g, b=b.const('f64', UHQ_EXT_BASE))
    fb.op('JSGte', a=res, b=g, offset='end')   # NaN res (the table's floor) fails the test
    fb.op('Mov', dst=res, src=g)


def build_uhq_value(cx):
    """aimod_uhqval(v: village, k: extension id, fac: Faction) -> f64 score of extension k on a regular HQ in v (NaN = don't)."""
    fb = FB(cx, [cx.t('ent.Structure'), cx.t('String'), cx.t('ent.Faction')], cx.t('f64'))
    b = B(fb)
    res = _nan(fb, b, cx)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    g = fb.reg(cx.t('f64'))
    ok = fb.reg(cx.t('bool'))
    for ext, spec in UHQ_EXT.items():
        nxt = _uid('ext')
        fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string(ext))), b=b.const('i32', 0), offset=nxt)
        if isinstance(spec, (int, float)):
            fb.op('Mov', dst=res, src=b.const('f64', spec))
        else:
            wat = any(s_[0] == RES_WATER for s_ in spec)
            low = _uid('extl')
            _gain(fb, b, cx, 0, spec, g, ok)
            fb.op('JFalse', cond=ok, offset=low if wat else 'end')
            fb.op('Add', dst=res, a=g, b=b.const('f64', UHQ_EXT_BASE))
            if wat:
                fb.label(low)
                fb.op('JNull', reg=2, offset='end')
                _reach_water(fb, b, cx, 0, 2, spec, res)
        fb.op('JAlways', offset='end')
        fb.label(nxt)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def build_uhq_best_gain(cx):
    """aimod_uhqgain(v) -> the best gain at village v among production extensions it qualifies for (0 if none)."""
    fb = FB(cx, [cx.t('ent.Structure')], cx.t('f64'))
    b = B(fb)
    best = b.const('f64', 0)
    fb.op('JNull', reg=0, offset='end')
    g = fb.reg(cx.t('f64'))
    ok = fb.reg(cx.t('bool'))
    for spec in UHQ_EXT.values():
        if isinstance(spec, (int, float)):
            continue
        _gain(fb, b, cx, 0, spec, g, ok)
        lo = _uid('gb')
        fb.op('JFalse', cond=ok, offset=lo)
        fb.op('JSLte', a=g, b=best, offset=lo)
        fb.op('Mov', dst=best, src=g)
        fb.label(lo)
    fb.label('end')
    fb.op('Ret', ret=best)
    return fb.build()


def build_uhq_pay(cx, gain):
    """aimod_uhqpay(v: village, fac: Faction) -> f64 what an HQ of ours in v pays (0: one stands there already, or nothing
    to gain): the best production-extension gain there (income, Solari-equivalent / day)."""
    fb = FB(cx, [cx.t('ent.Structure'), cx.t('ent.Faction')], cx.t('f64'))
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=b.const('f64', 0))
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JTrue', cond=b.call('ent.Structure.hasUWHeadquarters', 0, 1), offset='end')
    fb.op('Call1', dst=res, fun=gain, arg0=0)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def _pay_scan(fb, b, cx, fac, pay, best):
    """best (f64) = the highest aimod_uhqpay of any other faction's village for faction fac."""
    fb.op('Mov', dst=best, src=b.const('f64', 0))
    done, lf, lv = _uid('psd'), _uid('psf'), _uid('psv')
    facs = b.cast(fb.get(_state(fb, b, cx), 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=done)
    fi, vi = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fi, src=b.const('i32', 0))
    p = fb.reg(cx.t('f64'))
    b.loop_head(lf)
    fb.op('JSGte', a=fi, b=b.field(facs, 'length'), offset=done)
    of = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, fi), 'ent.Faction')
    fb.op('Incr', dst=fi)
    fb.op('JNull', reg=of, offset=lf)
    fb.op('JEq', a=of, b=fac, offset=lf)
    vs = b.call('ent.Faction.getVillages', of)
    fb.op('JNull', reg=vs, offset=lf)
    fb.op('Mov', dst=vi, src=b.const('i32', 0))
    b.loop_head(lv)
    fb.op('JSGte', a=vi, b=b.field(vs, 'length'), offset=lf)
    v = b.cast(b.call('hl.types.ArrayObj.getDyn', vs, vi), 'ent.Structure')
    fb.op('Incr', dst=vi)
    fb.op('JNull', reg=v, offset=lv)
    fb.op('Call2', dst=p, fun=pay, arg0=v, arg1=fac)
    fb.op('JSLte', a=p, b=best, offset=lv)
    fb.op('Mov', dst=best, src=p)
    fb.op('JAlways', offset=lv)
    fb.label(done)


def _days_left(fb, b, cx, out):
    """out (f64) = days to the earliest Hegemony finish any faction forecasts (map `vhfin0`, rules/hegfinish.py; the game ends
    when one reaches the win line). No forecast yet (every faction ETA_MAX): UHQ_DAYS_UNKNOWN less the days played; never < 0."""
    emax, zero = b.const('f64', bks.ETA_MAX), b.const('f64', 0)
    best, f = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best, src=emax)
    done, lf, known, fin, pos = (_uid(x) for x in ('dld', 'dlf', 'dlk', 'dln', 'dlz'))
    vm = _global_map(fb, b, cx, 'vhfin0')
    facs = b.cast(fb.get(_state(fb, b, cx), 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=done)
    fi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fi, src=b.const('i32', 0))
    b.loop_head(lf)
    fb.op('JSGte', a=fi, b=b.field(facs, 'length'), offset=done)
    of = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, fi), 'ent.Faction')
    fb.op('Incr', dst=fi)
    fb.op('JNull', reg=of, offset=lf)
    v = b.call('haxe.ds.ObjectMap.get', vm, fb.dyn(of))
    fb.op('JNull', reg=v, offset=lf)
    fb.op('SafeCast', dst=f, src=v)
    fb.op('JSGte', a=f, b=emax, offset=lf)  # no finish forecast for that faction
    fb.op('JSGte', a=f, b=best, offset=lf)
    fb.op('Mov', dst=best, src=f)
    fb.op('JAlways', offset=lf)
    fb.label(done)
    fb.op('JSLt', a=best, b=emax, offset=known)
    fb.op('Mov', dst=out, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('SDiv', dst=out, a=out, b=b.const('f64', bks.DAY))
    fb.op('Sub', dst=out, a=b.const('f64', UHQ_DAYS_UNKNOWN), b=out)
    fb.op('JAlways', offset=fin)
    fb.label(known)
    fb.op('Mov', dst=out, src=best)
    fb.label(fin)
    fb.op('JSGte', a=out, b=zero, offset=pos)
    fb.op('Mov', dst=out, src=zero)
    fb.label(pos)


def _count_hqs(fb, b, cx, fac, n, no):
    """n = our regular UWHeadquarters count."""
    uwk = fb.dyn(fb.string('UWHeadquarters'))
    structs = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset=no)
    ln = b.field(structs, 'length')
    i = b.const('i32', 0)
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    loop, done = _uid('hq'), _uid('hqd')
    b.loop_head(loop)
    fb.op('JSGte', a=i, b=ln, offset=done)
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', structs, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset=loop)
    _is_kind(fb, b, s, uwk, loop)
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset=loop)
    fb.label(done)


def build_uhq_cap(cx, helpers, pay, new_ids):
    """Wrapper of AIController.regularUpdate's checkUWHeadquarters call (see module doc)."""
    orig = cx.fn('logic.ai.AIController.checkUWHeadquarters')
    ft = cx.code.types[orig.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    void = fb.reg(cx.t('void'))
    stop = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=stop, value=False)
    guard = fb.try_()
    fac = b.field(0, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    n = fb.reg(cx.t('i32'))
    _count_hqs(fb, b, cx, fac, n, 'end')
    cap = fb.reg(cx.t('i32'))
    fb.op('Mul', dst=cap, a=b.field(b.call('ent.Faction.getVillages', fac), 'length'), b=b.const('i32', UHQ_PER_VILLAGE))
    fb.op('JSGte', a=cap, b=b.const('i32', UHQ_MIN), offset='capok')
    fb.op('Mov', dst=cap, src=b.const('i32', UHQ_MIN))
    fb.label('capok')
    fb.op('JSGte', a=n, b=cap, offset='capped0')
    # Smugglers only: regularUpdate calls checkUWHeadquarters for every AI faction (vanilla returns at once without the
    # Smugglers-only ability); the old reserve skipped that call and logged `uhqres` n 0 for Atreides / Fremen / Harkonnen
    ukd = b.field(fac, 'kind')
    fb.op('JNull', reg=ukd, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', ukd, fb.dyn(fb.string('Smugglers'))), b=b.const('i32', 0),
          offset='end')
    # Weigh (module doc): the Annex this install delays is the foothold pick's (the dearer of the denial reading and the chain
    # reading, bkstate) or else the cheapest neutral candidate's (annex.py `acmin`, the last scoring's: no age gate)
    zero = b.const('f64', 0)
    au, cost, left, cref, days, vhq, van = (fb.reg(cx.t('f64')) for _ in range(7))
    for r_ in (cref, days, vhq, van):
        fb.op('Mov', dst=r_, src=zero)
    why, src = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=src, src=b.const('i32', 0))
    nf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=nf, src=n)
    fb.op('Add', dst=cost, a=nf, b=b.const('f64', 1))
    fb.op('Mul', dst=cost, a=cost, b=b.const('f64', UHQ_AUTH))
    fb.op('Call2', dst=au, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=fac, arg1=b.const('i32', RES_AUTHORITY))
    fb.op('Sub', dst=left, a=au, b=cost)  # Authority left after the install
    hnd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hnd, src=b.const('f64', 0))
    hdn = bks.denial_need(fb, b, cx, fac, 'hn1')
    fb.op('Mov', dst=hnd, src=hdn)
    fb.label('hn1')
    hcn = bks.chain_need(fb, b, cx, fac, 'hn2')
    fb.op('JSGte', a=hnd, b=hcn, offset='hn2')
    fb.op('Mov', dst=hnd, src=hcn)
    fb.label('hn2')
    fb.op('JSLte', a=hnd, b=zero, offset='nofoot')
    fb.op('Mov', dst=cref, src=hnd)
    fb.op('Mov', dst=src, src=b.const('i32', 1))
    fb.op('JAlways', offset='haveref')
    fb.label('nofoot')
    cmv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acmin'), fb.dyn(fac))
    fb.op('JNull', reg=cmv, offset='pfree')  # no neutral candidate: no Annex to delay
    fb.op('SafeCast', dst=cref, src=cmv)
    fb.op('Mov', dst=src, src=b.const('i32', 2))
    fb.label('haveref')
    fb.op('JSGte', a=left, b=cref, offset='pafford')  # the Annex stays payable: nothing is delayed
    _days_left(fb, b, cx, days)
    vv = _heg_val(fb, b, cx, fac, 'ControlledRegions', VH_VILLAGE)
    # Hegemony per Authority: the install yields days left x UHQ_HEG_DAY for its Authority, the Annex a village for its own
    fb.op('Mul', dst=vhq, a=days, b=b.const('f64', UHQ_HEG_DAY))
    fb.op('SDiv', dst=vhq, a=vhq, b=cost)
    fb.op('SDiv', dst=van, a=vv, b=cref)
    fb.op('JSGte', a=vhq, b=van, offset='pwins')
    fb.op('Bool', dst=stop, value=True)
    fb.op('JNotEq', a=src, b=b.const('i32', 1), offset='bres')
    _throttle(fb, b, cx, 'uhqhold', fac, 120, 'end')
    _log_ev(fb, b, cx, helpers, 'uhqhold', [('f', fb.get(fac, 'kind')), ('n', nf), ('left', left), ('need', cref),
                                            ('days', days), ('vhq', vhq), ('van', van)])
    fb.op('JAlways', offset='end')
    fb.label('bres')
    _throttle(fb, b, cx, 'uhqres', fac, 120, 'end')
    best = fb.reg(cx.t('f64'))
    _pay_scan(fb, b, cx, fac, pay, best)  # logged only: the Solari-equivalent income of the best host
    _log_ev(fb, b, cx, helpers, 'uhqres', [('f', fb.get(fac, 'kind')), ('n', nf), ('au', au), ('left', left), ('cmin', cref),
                                           ('days', days), ('vhq', vhq), ('van', van), ('pay', best)])
    fb.op('JAlways', offset='end')
    # the exits that let an install through: `why` 1 no Annex reading, 2 Authority still covers the Annex, 3 the install wins
    fb.label('pfree')
    fb.op('Mov', dst=why, src=b.const('i32', 1))
    fb.op('JAlways', offset='plog')
    fb.label('pafford')
    fb.op('Mov', dst=why, src=b.const('i32', 2))
    fb.op('JAlways', offset='plog')
    fb.label('pwins')
    fb.op('Mov', dst=why, src=b.const('i32', 3))
    fb.label('plog')  # only a pass that can install (Authority at least half the face cost: the developments cut it to ~0.68)
    half = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=half, a=cost, b=b.const('f64', 0.5))
    fb.op('JSLt', a=au, b=half, offset='end')
    _throttle(fb, b, cx, 'uhqpass', fac, 10, 'end')
    _log_ev(fb, b, cx, helpers, 'uhqpass', [('f', fb.get(fac, 'kind')), ('n', nf), ('why', why), ('au', au),
                                            ('left', left), ('cref', cref), ('days', days), ('vhq', vhq), ('van', van)])
    fb.op('JAlways', offset='end')
    fb.label('capped0')  # the cap binds (Smugglers: only they hold HQs)
    fb.label('capped')
    fb.op('Bool', dst=stop, value=True)
    _throttle(fb, b, cx, 'uhqcap', fac, 120, 'end')
    nf, cf = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=nf, src=n)
    fb.op('ToSFloat', dst=cf, src=cap)
    _log_ev(fb, b, cx, helpers, 'uhqcap', [('f', fb.get(fac, 'kind')), ('n', nf), ('cap', cf)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('JTrue', cond=stop, offset='ret')
    fb.op('Call1', dst=void, fun=orig.findex.value, arg0=0)
    fb.label('ret')
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    _redirect(cx, 'logic.ai.AIController.checkUWHeadquarters', ['logic.ai.AIController.regularUpdate'], w, new_ids, 0, ('owner',))
    return {'uhq-cap': 1}


def build_uhq_place(cx, helpers, gain, pay, new_ids):
    """Wrapper of checkUWHeadquarters' headquarterStructures(villages, f) call (see module doc)."""
    orig = cx.fn('logic.ai.$HScoring.headquarterStructures')
    ft = cx.code.types[orig.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Call2', dst=res, fun=orig.findex.value, arg0=0, arg1=1)  # vanilla scores, outside the trap
    guard = fb.try_()
    fb.op('JNull', reg=res, offset='end')
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    structs = b.cast(fb.get(1, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset='end')
    sn = b.field(structs, 'length')
    cn = b.field(0, 'length')
    i, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    any_new, cov = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=any_new, value=False)
    nnew, nkept = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=nnew, src=b.const('f64', 0))
    fb.op('Mov', dst=nkept, src=b.const('f64', 0))
    v = fb.reg(cx.t('ent.Structure'))
    own = fb.reg(cx.t('ent.Faction'))
    uwk = fb.dyn(fb.string('UWHeadquarters'))

    def covered(tag):
        """cov = one of our regular HQs stands in a village owned by `own`."""
        fb.op('Bool', dst=cov, value=False)
        fb.op('Mov', dst=j, src=b.const('i32', 0))
        b.loop_head(f'{tag}c')
        fb.op('JSGte', a=j, b=sn, offset=f'{tag}cd')
        s = b.cast(b.call('hl.types.ArrayObj.getDyn', structs, j), 'ent.Structure')
        fb.op('Incr', dst=j)
        fb.op('JNull', reg=s, offset=f'{tag}c')
        _is_kind(fb, b, s, uwk, f'{tag}c')
        host = b.field(b.cast(fb.dyn(s), 'ent.Headquarter'), 'structHost')
        fb.op('JNull', reg=host, offset=f'{tag}c')
        fb.op('JNotEq', a=b.call('ent.Entity.get_owner', host), b=own, offset=f'{tag}c')
        fb.op('Bool', dst=cov, value=True)
        fb.label(f'{tag}cd')

    def candidate(tag, skip):
        """v = candidate i (i advanced), own = its owner; jump to `skip` when unusable."""
        fb.op('Mov', dst=v, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure'))
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=v, offset=skip)
        fb.op('Mov', dst=own, src=b.cast(b.call('ent.Entity.get_owner', v), 'ent.Faction'))
        fb.op('JNull', reg=own, offset=skip)

    # pass 0: the best pay among the candidates (aimod_uhqpay), logged only: the cap wrapper weighs an install by Hegemony, not by pay
    zf = b.const('f64', 0)
    mx, pv = (fb.reg(cx.t('f64')) for _ in range(2))
    fb.op('Mov', dst=mx, src=zf)
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('p0')
    fb.op('JSGte', a=i, b=cn, offset='p0d')
    candidate('z', 'p0')
    fb.op('Call2', dst=pv, fun=pay, arg0=v, arg1=1)
    fb.op('JSLte', a=pv, b=mx, offset='p0')
    fb.op('Mov', dst=mx, src=pv)
    fb.op('JAlways', offset='p0')
    fb.label('p0d')
    # pass 1: does any candidate's owner host none of our HQs yet?
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('p1')
    fb.op('JSGte', a=i, b=cn, offset='p1d')
    candidate('a', 'p1')
    covered('a')
    fb.op('JTrue', cond=cov, offset='p1')
    fb.op('Bool', dst=any_new, value=True)
    fb.label('p1d')
    # pass 2: drop covered owners' villages while a new faction is available; re-score the rest
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    sc, d, md, f_ = (fb.reg(cx.t('f64')) for _ in range(4))
    b.loop_head('p2')
    fb.op('JSGte', a=i, b=cn, offset='end_log')
    candidate('b', 'p2')
    scv = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(v))
    fb.op('JNull', reg=scv, offset='p2')
    fb.op('SafeCast', dst=sc, src=scv)
    fb.op('JFalse', cond=any_new, offset='keep')
    covered('b')
    fb.op('JFalse', cond=cov, offset='newf')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(v))
    fb.op('JAlways', offset='p2')
    fb.label('newf')
    fb.op('Add', dst=nnew, a=nnew, b=b.const('f64', 1))
    fb.label('keep')
    fb.op('Add', dst=nkept, a=nkept, b=b.const('f64', 1))
    gv = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=gv, fun=gain, arg0=v)
    fb.op('Mul', dst=gv, a=gv, b=_ratio(fb, b, UHQ_PLACE_W))
    fb.op('Add', dst=sc, a=sc, b=gv)
    # closeness to the owner's nearest main base
    fb.op('Mov', dst=md, src=b.const('f64', 1 << 30))
    bases = b.field(own, 'mainBases')
    fb.op('JNull', reg=bases, offset='mbd')
    bn = b.field(bases, 'length')
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head('mb')
    fb.op('JSGte', a=j, b=bn, offset='mbd')
    me = b.cast(b.call('hl.types.ArrayObj.getDyn', bases, j), 'ent.Entity')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=me, offset='mb')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', me, v))
    fb.op('JSGte', a=d, b=md, offset='mb')
    fb.op('Mov', dst=md, src=d)
    fb.op('JAlways', offset='mb')
    fb.label('mbd')
    r = b.const('f64', UHQ_MB_R)
    fb.op('JSGte', a=md, b=r, offset='set')
    fb.op('SDiv', dst=f_, a=md, b=r)
    fb.op('Sub', dst=f_, a=b.const('f64', 1), b=f_)
    fb.op('Mul', dst=f_, a=f_, b=_ratio(fb, b, UHQ_MB_W))
    fb.op('Add', dst=f_, a=f_, b=b.const('f64', 1))
    fb.op('Mul', dst=sc, a=sc, b=f_)
    fb.label('set')
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(v), fb.dyn(sc))
    fb.op('JAlways', offset='p2')
    fb.label('end_log')
    _throttle(fb, b, cx, 'uhqp', 1, 60, 'end')
    nc = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=nc, src=cn)
    _log_ev(fb, b, cx, helpers, 'uhqp', [('f', fb.get(1, 'kind')), ('cand', nc), ('kept', nkept), ('newf', nnew),
                                          ('pay', mx)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    _redirect(cx, 'logic.ai.$HScoring.headquarterStructures', ['logic.ai.AIController.checkUWHeadquarters'], w, new_ids, 1, ())
    return {'uhq-place': 1}


def build_uhq_ext(cx, helpers, val, new_ids):
    """Score wrapper for getBuildingStructureScore (pair {s, k}, f, context, noStocks); returns its function id for
    turret-steer to call instead of vanilla (see module doc)."""
    orig = cx.fn('logic.ai.$HScoring.getBuildingStructureScore')
    ft = cx.code.types[orig.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Call4', dst=res, fun=orig.findex.value, arg0=0, arg1=1, arg2=2, arg3=3)  # vanilla, outside the trap
    guard = fb.try_()
    fb.op('JSGte', a=res, b=b.const('f64', -(1 << 30)), offset='real')  # NaN = not buildable: keep it
    fb.op('JAlways', offset='end')
    fb.label('real')
    fb.op('JNull', reg=1, offset='end')
    so = fb.get(0, 's')
    fb.op('JNull', reg=so, offset='end')
    s = b.cast(so, 'ent.Structure')
    fb.op('JNull', reg=s, offset='end')
    _is_kind(fb, b, s, fb.dyn(fb.string('UWHeadquarters')), 'end')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', s), b=1, offset='end')
    hq = b.cast(fb.dyn(s), 'ent.Headquarter')
    host = b.field(hq, 'structHost')
    fb.op('JNull', reg=host, offset='end')
    # full HQ (extensions built or under way fill every slot): NaN, vanilla drops the pair. Vanilla scores pairs
    # without slots and builds only one of its top 2 (Insane): a full HQ's pair at UHQ_HU stayed on top for 30 min,
    # failed every pick (its replace step re-scores in vanilla terms: nothing to swap) and starved the village
    # buildings (Smugglers at the Plascrete cap, Harvesters' Union pairs on Tallon / Sharekh 01:49-33:06)
    occ = cx.fn('ent.Headquarter.getOccupiedOutpostSlots')
    onull = fb.reg(cx.code.types[occ.type.value].definition.args[1].value)
    fb.op('Null', dst=onull)
    used = fb.reg(cx.t('i32'))
    fb.op('Call2', dst=used, fun=occ.findex.value, arg0=hq, arg1=onull)
    fb.op('JSLt', a=used, b=b.call('ent.Headquarter.getTotalOutpostSlots', hq), offset='free')
    fb.op('Mov', dst=res, src=_nan(fb, b, cx))
    fb.op('JAlways', offset='end')
    fb.label('free')
    k = fb.get(0, 'k')
    fb.op('JNull', reg=k, offset='end')
    ks = b.cast(k, 'String')
    v0 = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=v0, src=res)
    fb.op('Call3', dst=res, fun=val, arg0=host, arg1=ks, arg2=1)   # arg2: the faction (reg 1, our HQ's owner): its reach reading
    # log only an extension we'd build (NaN = skip): the first pair scored was always a skipped Bootleg Market, so the
    # per-HQ throttle hid every Harvesters' Union / production pick
    fb.op('JSGte', a=res, b=b.const('f64', -(1 << 30)), offset='lg')
    fb.op('JAlways', offset='end')
    fb.label('lg')
    _throttle(fb, b, cx, 'uhqx', s, 60, 'end')
    _log_ev(fb, b, cx, helpers, 'uhqx', [('f', fb.get(1, 'kind')), ('s', host), ('k', ks), ('sc', res), ('van', v0)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return w
