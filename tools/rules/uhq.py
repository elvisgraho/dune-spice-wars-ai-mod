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
  on a regular HQ of ours scores aimod_uhqval(host village, k): UHQ_EXT table (Harvesters' Union flat UHQ_HU; a
  production extension UHQ_EXT_BASE + its gain from the host's current production, only once the host produces a
  listed resource at its minimum); anything
  else NaN (dropped: the slot waits until the village produces something worth taking). Vanilla NaN (not buildable)
  stays NaN; a pair on a full HQ (no empty slot) is NaN too: vanilla scores pairs without slots, picks among its top 2
  only, and a full HQ's Harvesters' Union pair at UHQ_HU failed every pick and starved the village buildings. Log
  `uhqx` once per HQ per 60 s.
- **Pay** (`aimod_uhqpay(v, f)`, read by the cap wrapper and the placement): what an HQ of ours in village v pays: its best
  production-extension gain per day (income) + UHQ_LEAD_PAY when v belongs to the base-kill target (`_bk_target`) within
  UHQ_LEAD_R of its main base and none of the target's villages there hosts an HQ of ours yet (a foothold: its zone is
  no-drain ground for the campaign's staging), **only for a faction that holds attribute 1320** (`Region_HasUWHQ_AlliedTerritory`,
  the engine's own condition for an HQ zone in `alliedZones`): no trait or development of the data grants it (killplan 134810: HQs
  at 107-326 from Arrakeen from game second 1110 on, nearest no-drain ground 780), so the lead pay is inert until one does.
  The cap and the Annex reserve exist to keep filler HQs from eating the
  Authority; when either binds, a scan of every other faction's villages lets the install through if one pays (a foothold
  passes both; income passes the reserve at gain >= UHQ_PAY_PER_AU x the install's Authority) and the placement keeps only
  paying hosts then (flag map `uhqpf`, UHQ_PAY_FRESH). A foothold candidate also wins the placement whenever one is
  offered, reserve or not. Logs: `uhqres` pay / floor, `uhqp` pay / thr.
- **Foothold hold** (cap wrapper): while the campaign's foothold Annex is bound by Authority (a fresh denial reading, `bkstate.denial_need`:
  the cost of the cheapest refused candidate or of the running capture), no install that leaves less Authority than that cost. The
  reading used to steer only the Annex scoring; income HQs (pay >= floor) took the Authority first (killplan 134810: Authority
  63 -> 116 against the cost, then an HQ took 40-50, five times). Log `uhqhold` (n, left, need).
Fails safe: every wrapper runs vanilla on error (trap), and the score wrappers keep vanilla's value."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks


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


def build_uhq_value(cx):
    """aimod_uhqval(v: village, k: extension id) -> f64 score of extension k on a regular HQ in v (NaN = don't)."""
    fb = FB(cx, [cx.t('ent.Structure'), cx.t('String')], cx.t('f64'))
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
            _gain(fb, b, cx, 0, spec, g, ok)
            fb.op('JFalse', cond=ok, offset='end')
            fb.op('Add', dst=res, a=g, b=b.const('f64', UHQ_EXT_BASE))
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


def _base_dist(fb, b, cx, own, v, md):
    """md (f64) = distance from structure v to faction own's nearest main base (1 << 30 without one)."""
    fb.op('Mov', dst=md, src=b.const('f64', 1 << 30))
    bases = b.field(own, 'mainBases')
    done, loop = _uid('bdd'), _uid('bdl')
    fb.op('JNull', reg=bases, offset=done)
    j = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head(loop)
    fb.op('JSGte', a=j, b=b.field(bases, 'length'), offset=done)
    me = b.cast(b.call('hl.types.ArrayObj.getDyn', bases, j), 'ent.Entity')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=me, offset=loop)
    d = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', me, v))
    fb.op('JSGte', a=d, b=md, offset=loop)
    fb.op('Mov', dst=md, src=d)
    fb.op('JAlways', offset=loop)
    fb.label(done)


def build_uhq_pay(cx, gain):
    """aimod_uhqpay(v: village, fac: Faction) -> f64 what an HQ of ours in v pays (0: one stands there already, or nothing
    to gain): the best production-extension gain there (income, Solari-equivalent / day) + UHQ_LEAD_PAY when v belongs
    to the faction our base-kill plan targets (`_bk_target`: the leader we project force against) and lies within
    UHQ_LEAD_R of its main base: the zone is no-drain ground the campaign stages on (a foothold)."""
    fb = FB(cx, [cx.t('ent.Structure'), cx.t('ent.Faction')], cx.t('f64'))
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=b.const('f64', 0))
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JTrue', cond=b.call('ent.Structure.hasUWHeadquarters', 0, 1), offset='end')
    fb.op('Call1', dst=res, fun=gain, arg0=0)
    # the lead pay is for a zone that really is no-drain ground: the faction holds attribute 1320 (Faction.computeCacheData)
    has = cx.fn('ent.Object.hasAttribute')
    hat = [a_.value for a_ in cx.code.types[has.type.value].definition.args]
    hobj, href, hfac = fb.reg(hat[0]), fb.reg(hat[2]), fb.reg(hat[3])
    fb.op('Mov', dst=hobj, src=1)
    fb.op('Null', dst=href)
    fb.op('Null', dst=hfac)
    hres = fb.reg(cx.t('bool'))
    fb.op('Call4', dst=hres, fun=has.findex.value, arg0=hobj, arg1=b.const('i32', UHQ_ZONE_ATB), arg2=href, arg3=hfac)
    fb.op('JFalse', cond=hres, offset='end')
    ld = _bk_target(fb, b, cx, 1, 'end')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', 0), b=ld, offset='end')
    md = fb.reg(cx.t('f64'))
    _base_dist(fb, b, cx, ld, 0, md)
    fb.op('JSGt', a=md, b=b.const('f64', UHQ_LEAD_R), offset='end')
    # one foothold is enough: none of its villages near the base hosts an HQ of ours yet
    lvs = b.call('ent.Faction.getVillages', ld)
    fb.op('JNull', reg=lvs, offset='lead')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('fh')
    fb.op('JSGte', a=k, b=b.field(lvs, 'length'), offset='lead')
    w = b.cast(b.call('hl.types.ArrayObj.getDyn', lvs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=w, offset='fh')
    fb.op('JFalse', cond=b.call('ent.Structure.hasUWHeadquarters', w, 1), offset='fh')
    _base_dist(fb, b, cx, ld, w, md)
    fb.op('JSGt', a=md, b=b.const('f64', UHQ_LEAD_R), offset='fh')
    fb.op('JAlways', offset='end')
    fb.label('lead')
    fb.op('Add', dst=res, a=res, b=b.const('f64', UHQ_LEAD_PAY))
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


def _pay_floor(fb, b, cx, n, out):
    """out (f64) = the income an HQ must pay per day to be worth its Authority: UHQ_PAY_PER_AU x its Authority cost
    (UHQ_AUTH x (n + 1) for n HQs of ours)."""
    fb.op('ToSFloat', dst=out, src=n)
    fb.op('Add', dst=out, a=out, b=b.const('f64', 1))
    fb.op('Mul', dst=out, a=out, b=b.const('f64', UHQ_AUTH * UHQ_PAY_PER_AU))


def _flag_pay(fb, b, cx, fac):
    """Mark that the cap wrapper let this install through on its pay (read by the placement within UHQ_PAY_FRESH)."""
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'uhqpf'), fb.dyn(fac), fb.dyn(now))


def _count_hqs(fb, b, cx, fac, n, no):
    """n = our regular UWHeadquarters count."""
    uwk = fb.dyn(fb.string('UWHeadquarters'))
    structs = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset=no)
    ln = b.field(structs, 'length')
    i = b.const('i32', 0)
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    loop, done, skip = _uid('hq'), _uid('hqd'), _uid('hqs')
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
    best = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=best, src=b.const('f64', 0))
    fb.op('JSGte', a=n, b=cap, offset='capped0')
    # Annex reserve: the next HQ costs UHQ_AUTH x (HQs + 1) Authority; no install that leaves less than our cheapest
    # Annex candidate (annex.py `acmin`, scored within UHQ_RES_T), but only while we hold >= UHQ_SOFT_PER_VILLAGE x
    # villages HQs or the Annex is near (Authority + UHQ_NEAR_AU >= its cost). Smugglers held 11 HQs (cap 18 at 6 villages) and
    # sat at 35-94 Authority for 13 min with a 123-cost Annex queued. No candidate scored lately: no reserve
    # Smugglers only: regularUpdate calls checkUWHeadquarters for every AI faction (vanilla returns at once without
    # the Smugglers-only ability); the reserve skipped that call and logged `uhqres` n 0 for Atreides / Fremen /
    # Harkonnen 22 times in one match
    ukd = b.field(fac, 'kind')
    fb.op('JNull', reg=ukd, offset='end')
    fb.op('JNotEq', a=b.call('String.__compare', ukd, fb.dyn(fb.string('Smugglers'))), b=b.const('i32', 0),
          offset='end')
    # foothold hold (module doc): a fresh denial reading wants Authority for the campaign's foothold Annex; an HQ that leaves
    # less than its cost waits (the reading lapses when the capture is made, or when saving no longer fits the time left)
    hnd = bks.denial_need(fb, b, cx, fac, 'nohold')
    hau, hcs, hnn = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Call2', dst=hau, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=fac, arg1=b.const('i32', RES_AUTHORITY))
    fb.op('ToSFloat', dst=hnn, src=n)
    fb.op('Add', dst=hcs, a=hnn, b=b.const('f64', 1))
    fb.op('Mul', dst=hcs, a=hcs, b=b.const('f64', UHQ_AUTH))
    fb.op('Sub', dst=hau, a=hau, b=hcs)  # Authority left after the install
    fb.op('JSGte', a=hau, b=hnd, offset='nohold')
    fb.op('Bool', dst=stop, value=True)
    _throttle(fb, b, cx, 'uhqhold', fac, 120, 'end')
    _log_ev(fb, b, cx, helpers, 'uhqhold', [('f', fb.get(fac, 'kind')), ('n', hnn), ('left', hau), ('need', hnd)])
    fb.op('JAlways', offset='end')
    fb.label('nohold')
    cmv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acmin'), fb.dyn(fac))
    fb.op('JNull', reg=cmv, offset='end')
    cmt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acmt'), fb.dyn(fac))
    fb.op('JNull', reg=cmt, offset='end')
    cmf, age, au, nxt = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('SafeCast', dst=age, src=cmt)
    fb.op('Sub', dst=age, a=b.field(_state(fb, b, cx), 'time'), b=age)
    fb.op('JSGt', a=age, b=b.const('f64', UHQ_RES_T), offset='end')
    fb.op('SafeCast', dst=cmf, src=cmv)
    fb.op('Call2', dst=au, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=fac, arg1=b.const('i32', 6))
    fb.op('ToSFloat', dst=nxt, src=n)
    fb.op('Add', dst=nxt, a=nxt, b=b.const('f64', 1))
    fb.op('Mul', dst=nxt, a=nxt, b=b.const('f64', UHQ_AUTH))
    fb.op('Sub', dst=nxt, a=au, b=nxt)  # Authority left after the install
    fb.op('JSGte', a=nxt, b=cmf, offset='end')
    # looser below the soft count: the reserve holds only while the Annex is near (Authority within UHQ_NEAR_AU of it).
    # HQs stuck at 7 for 40 min (8:00-50:00) while the cheapest Annex rose 123 -> 500 and took 10-20 min to save for;
    # an HQ costs 40-55. Past UHQ_SOFT_PER_VILLAGE x villages: strict (more HQs need more villages first)
    soft = fb.reg(cx.t('i32'))
    fb.op('Mul', dst=soft, a=b.field(b.call('ent.Faction.getVillages', fac), 'length'),
          b=b.const('i32', UHQ_SOFT_PER_VILLAGE))
    fb.op('JSGte', a=n, b=soft, offset='strict')
    near = fb.reg(cx.t('f64'))
    fb.op('Add', dst=near, a=au, b=b.const('f64', UHQ_NEAR_AU))
    fb.op('JSLt', a=near, b=cmf, offset='end')  # the Annex is far off: build
    def pay_lift(tag):
        # the cap or the reserve binds: an HQ that pays still goes. A foothold in the base-kill target's land (pay >=
        # UHQ_LEAD_PAY) passes both; an income HQ passes the reserve (not the cap) when its gain / day reaches
        # UHQ_PAY_PER_AU x its Authority cost (aimod_uhqpay); the placement then keeps only paying hosts (flag `uhqpf`)
        _pay_scan(fb, b, cx, fac, pay, best)
        fb.op('JSLt', a=best, b=b.const('f64', UHQ_LEAD_PAY), offset=tag + 'nl')
        _flag_pay(fb, b, cx, fac)
        fb.op('JAlways', offset='end')
        fb.label(tag + 'nl')

    fb.label('strict')  # the reserve binds: au, nxt, cmf are set on every path here
    pay_lift('rs')
    flr = fb.reg(cx.t('f64'))
    _pay_floor(fb, b, cx, n, flr)
    fb.op('JSLt', a=best, b=flr, offset='bind')
    _flag_pay(fb, b, cx, fac)
    fb.op('JAlways', offset='end')
    fb.label('bind')
    fb.op('Bool', dst=stop, value=True)
    _throttle(fb, b, cx, 'uhqres', fac, 120, 'end')
    nf2 = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=nf2, src=n)
    _log_ev(fb, b, cx, helpers, 'uhqres', [('f', fb.get(fac, 'kind')), ('n', nf2), ('au', au), ('left', nxt),
                                           ('cmin', cmf), ('pay', best), ('floor', flr)])
    fb.op('JAlways', offset='end')
    fb.label('capped0')  # the cap binds (Smugglers: only they hold HQs); only a foothold lifts it
    pay_lift('cp')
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

    # pass 0: the best pay among the candidates (aimod_uhqpay) and the pay a candidate needs to stay: a foothold in the
    # base-kill target's land (pay >= UHQ_LEAD_PAY) whenever a candidate is one; else, when the cap wrapper let this
    # install through on its pay (flag `uhqpf`, within UHQ_PAY_FRESH), the income floor of this install. Never drops all
    # (the best candidate meets it): vanilla gets a non-empty map
    zf = b.const('f64', 0)
    mx, thr, pv, fl = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=mx, src=zf)
    fb.op('Mov', dst=thr, src=zf)
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('p0')
    fb.op('JSGte', a=i, b=cn, offset='p0d')
    candidate('z', 'p0')
    fb.op('Call2', dst=pv, fun=pay, arg0=v, arg1=1)
    fb.op('JSLte', a=pv, b=mx, offset='p0')
    fb.op('Mov', dst=mx, src=pv)
    fb.op('JAlways', offset='p0')
    fb.label('p0d')
    fb.op('JSLt', a=mx, b=b.const('f64', UHQ_LEAD_PAY), offset='nolead')
    fb.op('Mov', dst=thr, src=b.const('f64', UHQ_LEAD_PAY))
    fb.op('JAlways', offset='thd')
    fb.label('nolead')
    flv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'uhqpf'), fb.dyn(1))
    fb.op('JNull', reg=flv, offset='thd')
    fb.op('SafeCast', dst=fl, src=flv)
    fb.op('Sub', dst=fl, a=b.field(_state(fb, b, cx), 'time'), b=fl)
    fb.op('JSGt', a=fl, b=b.const('f64', UHQ_PAY_FRESH), offset='thd')
    nhq = fb.reg(cx.t('i32'))
    _count_hqs(fb, b, cx, 1, nhq, 'thd')
    _pay_floor(fb, b, cx, nhq, fl)
    fb.op('JSLt', a=mx, b=fl, offset='thd')
    fb.op('Mov', dst=thr, src=fl)
    fb.label('thd')
    # pass 1: does any candidate's owner host none of our HQs yet?
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('p1')
    fb.op('JSGte', a=i, b=cn, offset='p1d')
    candidate('a', 'p1')
    covered('a')
    fb.op('JTrue', cond=cov, offset='p1')
    fb.op('Bool', dst=any_new, value=True)
    fb.label('p1d')
    fb.op('JSLte', a=thr, b=zf, offset='thok')  # a pay filter is on: it replaces the one-per-faction spread
    fb.op('Bool', dst=any_new, value=False)
    fb.label('thok')
    # pass 2: drop covered owners' villages while a new faction is available; re-score the rest
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    sc, d, md, f_ = (fb.reg(cx.t('f64')) for _ in range(4))
    b.loop_head('p2')
    fb.op('JSGte', a=i, b=cn, offset='end_log')
    candidate('b', 'p2')
    scv = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(v))
    fb.op('JNull', reg=scv, offset='p2')
    fb.op('SafeCast', dst=sc, src=scv)
    fb.op('JSLte', a=thr, b=zf, offset='paid')
    fb.op('Call2', dst=pv, fun=pay, arg0=v, arg1=1)
    fb.op('JSGte', a=pv, b=thr, offset='paid')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(v))
    fb.op('JAlways', offset='p2')
    fb.label('paid')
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
                                          ('pay', mx), ('thr', thr)])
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
    fb.op('Call2', dst=res, fun=val, arg0=host, arg1=ks)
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
