"""Research outer wrapper (`build_research_steer`) and `rdev`/`rsteer`/`rdec` observers.

`build_research_steer` wraps the single `HScoring.developments` call inside
`AIController.startDevelopment` (gated via `gate_site` so `VANILLA_FACTIONS` keep vanilla's map).
It dispatches sequentially to three shallow sibling HL helpers (`aimod_rprod` -> `aimod_rdef` ->
`aimod_rsel`, each returning before the next runs so every frame stays well below `FRAME_BUDGET`),
then logs `rsteer` on pick/why/req changes and sparse `rdec` when the decision sequence advances
or winner changes.

`build_research_start`, `build_research_done`, `build_research_cut`, and `build_research_obs` are
preserved verbatim from legacy `rules/research.py` (exact names required by `campaign_probe.py:118`
and exact `rdev` row schemas).
"""
from rules.build import redirect_all
from rules.common import B, FB, _global_map, _log_ev, _map_val, _state, _throttle, _uid
from rules.research.state import (
    RR_DEC_AN,
    RR_DEC_AO,
    RR_DEC_DL,
    RR_DEC_DLSRC,
    RR_DEC_ETA,
    RR_DEC_EV,
    RR_DEC_N,
    RR_DEC_SIG,
    RR_DEC_USE,
    RR_DEC_WG,
    RR_DEC_WHY,
    RR_DEC_WN,
    RR_DEC_WO,
    RR_LOG,
    RR_PICK,
    RR_SEQ,
    RR_SERVED,
)
from rules.vgate import gate_site
from rules.wrappers import _call_orig, _shell


def _read_str(fb, b, cx, map_name, fac, default='-'):
    """Read String from global ObjectMap `map_name[fac]`, falling back to `default` when absent."""
    r = fb.reg(cx.t('String'))
    fb.op('Mov', dst=r, src=fb.string(default))
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, map_name), fb.dyn(fac))
    miss = _uid('rds')
    fb.op('JNull', reg=v, offset=miss)
    fb.op('Mov', dst=r, src=b.cast(v, 'String'))
    fb.label(miss)
    return r


def _read_f64(fb, b, cx, map_name, fac, default=0):
    """Read f64 from global ObjectMap `map_name[fac]`, falling back to `default` when absent."""
    r = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=r, src=b.const('f64', default))
    miss = _uid('rdf')
    _map_val(fb, b, cx, _global_map(fb, b, cx, map_name), fac, miss, dst=r)
    fb.label(miss)
    return r


def _cat(b, parts, sep):
    """Concatenate non-empty sequence of String registers `parts` joined by String register `sep`."""
    out = parts[0]
    for p in parts[1:]:
        out = b.call('$String.__add__', out, sep)
        out = b.call('$String.__add__', out, p)
    return out


def build_research_steer(cx, helpers, new_ids):
    """rsteer outer wrapper on the HScoring.developments call in AIController.startDevelopment.

    Calls the 3 sibling HL helpers sequentially (`aimod_rprod` -> `aimod_rdef` -> `aimod_rsel`),
    preserves the exact `rsteer` log schema, emits sparse `rdec` attribution rows, and installs
    the `rdev` observers (`build_research_obs`).
    """
    from rules.research.defend import build_research_defend
    from rules.research.producers import build_research_producers
    from rules.research.select import build_research_selector

    f_prod = build_research_producers(cx, helpers, new_ids)
    f_def = build_research_defend(cx, helpers, new_ids)
    f_sel = build_research_selector(cx, helpers, new_ids)
    for fid in (f_prod, f_def, f_sel):
        new_ids.add(fid)

    hs = cx.fn('logic.ai.$HScoring.developments')
    sd = cx.fn('logic.ai.AIController.startDevelopment')
    sites = [op for op in sd.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == hs.findex.value]
    if len(sites) != 1:
        raise ValueError(f'rsteer: expected 1 HScoring.developments call in startDevelopment, found {len(sites)}')
    ft = cx.code.types[hs.type.value].definition
    fb = FB(cx, [x.value for x in ft.args], ft.ret.value, fun_type=hs.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('CallN', dst=res, fun=hs.findex.value, args=[0, 1, 2, 3])  # vanilla, outside the trap
    guard = fb.try_()
    fb.op('JNull', reg=res, offset='end')
    fb.op('JNull', reg=1, offset='end')
    dvl = b.call('ent.Faction.get_developments', 1)
    fb.op('JNull', reg=dvl, offset='end')
    now = b.field(_state(fb, b, cx), 'time')
    void = fb.reg(cx.t('void'))

    # Shallow depth-2 sequential calls: each helper returns before the next runs.
    fb.op('Call4', dst=void, fun=f_prod, arg0=1, arg1=res, arg2=dvl, arg3=now)
    fb.op('Call4', dst=void, fun=f_def, arg0=1, arg1=res, arg2=dvl, arg3=now)
    fb.op('Call4', dst=void, fun=f_sel, arg0=1, arg1=res, arg2=dvl, arg3=now)

    # Read selector decision outputs & attribution fields.
    fkind = fb.get(1, 'kind')
    sep = fb.string('|')
    fd = fb.dyn(1)
    pick = _read_str(fb, b, cx, RR_PICK, 1, '-')
    why = _read_str(fb, b, cx, RR_DEC_WHY, 1, 'none')
    req = _read_f64(fb, b, cx, RR_SERVED, 1, 0)
    n_left = _read_f64(fb, b, cx, RR_DEC_N, 1, 0)
    eta = _read_f64(fb, b, cx, RR_DEC_ETA, 1, 0)
    dl = _read_f64(fb, b, cx, RR_DEC_DL, 1, 0)

    # Emit `rsteer` on (pick, why, req) change, preserving exact legacy row schema.
    reqs = b.call('$Std.string', fb.dyn(b.to_int(req)))
    rsig = _cat(b, (pick, why, reqs), sep)
    rlast = _read_str(fb, b, cx, RR_LOG, 1, '-|none|0')
    rskip = _uid('rsk')
    fb.op('JEq', a=b.call('String.__compare', rsig, fb.dyn(rlast)), b=b.const('i32', 0), offset=rskip)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, RR_LOG), fd, fb.dyn(rsig))
    _log_ev(fb, b, cx, helpers, 'rsteer', [
        ('f', fkind), ('why', fb.dyn(why)), ('pick', fb.dyn(pick)),
        ('req', req), ('n', n_left), ('eta%', eta), ('dl%', dl),
    ])
    fb.label(rskip)

    # Emit sparse `rdec` when pick sequence advances or decision/winner changes.
    seq = _read_f64(fb, b, cx, RR_SEQ, 1, 0)
    w_next = _read_str(fb, b, cx, RR_DEC_WN, 1, '-')
    w_goal = _read_str(fb, b, cx, RR_DEC_WG, 1, '-')
    w_own = _read_str(fb, b, cx, RR_DEC_WO, 1, '-')
    alt_next = _read_str(fb, b, cx, RR_DEC_AN, 1, '-')
    alt_own = _read_str(fb, b, cx, RR_DEC_AO, 1, '-')
    ev = _read_f64(fb, b, cx, RR_DEC_EV, 1, 0)
    use_d = _read_f64(fb, b, cx, RR_DEC_USE, 1, 0)
    dlsrc = _read_str(fb, b, cx, RR_DEC_DLSRC, 1, '-')

    seqs = b.call('$Std.string', fb.dyn(b.to_int(seq)))
    dsig = _cat(b, (seqs, w_next, w_goal, w_own, alt_next, alt_own, why), sep)
    dlast = _read_str(fb, b, cx, RR_DEC_SIG, 1, '')
    dskip = _uid('dsk')
    fb.op('JEq', a=b.call('String.__compare', dsig, fb.dyn(dlast)), b=b.const('i32', 0), offset=dskip)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, RR_DEC_SIG), fd, fb.dyn(dsig))
    _log_ev(fb, b, cx, helpers, 'rdec', [
        ('seq', seq), ('f', fkind),
        ('w_next', fb.dyn(w_next)), ('w_goal', fb.dyn(w_goal)), ('w_own', fb.dyn(w_own)),
        ('alt_next', fb.dyn(alt_next)), ('alt_own', fb.dyn(alt_own)),
        ('ev', ev), ('eta%', eta), ('use%', use_d),
        ('dlsrc', fb.dyn(dlsrc)), ('why', fb.dyn(why)),
    ])
    fb.label(dskip)

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    wf = fb.build()
    gate_site(cx, sites[0], wf, new_ids, 1, ())  # rules/vgate.py: a VANILLA_FACTIONS faction keeps vanilla's map
    new_ids.add(wf)
    return {'rsteer': 1, **build_research_ignite(cx, helpers, new_ids), **build_research_obs(cx, helpers, new_ids)}


def build_research_ignite(cx, helpers, new_ids):
    """Day-1 research ignition on AIController.checkDevelopments in AIController.regularUpdate.

    Vanilla only calls `AIController.startDevelopment` from `checkAlerts` when a `DevelopmentWaiting` alert
    is present, which the engine does not post until after Village #1 is annexed (wasting 67-374 s of 5 kn/d
    at game start across all 7 factions). When `Developments.canStartNewResearch` is true, invoke
    `AIController.startDevelopment` with a fresh non-null `logic.faction.Alert` (`startDevelopment` only
    checks `arg1 != null` at op 0 and never reads fields on it), running the full `rsteer` pipeline at g=1.
    Gated via `gate_site` on `owner` so `VANILLA_FACTIONS` keep vanilla timing.
    """
    cd = cx.fn('logic.ai.AIController.checkDevelopments')
    ru = cx.fn('logic.ai.AIController.regularUpdate')
    sites = [op for op in ru.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == cd.findex.value]
    if len(sites) != 1:
        raise ValueError(f'rignite: expected 1 checkDevelopments call in regularUpdate, found {len(sites)}')
    sd = cx.fn('logic.ai.AIController.startDevelopment')
    sd_ft = cx.code.types[sd.type.value].definition
    ft = cx.code.types[cd.type.value].definition
    fb = FB(cx, [x.value for x in ft.args], ft.ret.value, fun_type=cd.type.value)
    b = B(fb)
    void = fb.reg(ft.ret.value)
    fb.op('Call1', dst=void, fun=cd.findex.value, arg0=0)  # vanilla checkDevelopments outside the trap
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fac = b.field(0, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    dvl = b.call('ent.Faction.get_developments', fac)
    fb.op('JNull', reg=dvl, offset='end')
    fb.op('JFalse', cond=b.call('logic.faction.Developments.canStartNewResearch', dvl), offset='end')
    _throttle(fb, b, cx, 'rign_t', fac, 5, 'end')
    alert = fb.reg(sd_ft.args[1].value)
    fb.op('New', dst=alert)
    sd_ret = fb.reg(sd_ft.ret.value)
    fb.op('Call2', dst=sd_ret, fun=sd.findex.value, arg0=0, arg1=alert)
    _log_ev(fb, b, cx, helpers, 'rignite', [('f', fb.get(fac, 'kind'))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    wf = fb.build()
    gate_site(cx, sites[0], wf, new_ids, 0, ('owner',))
    new_ids.add(wf)
    return {'rignite': 1}


# ---- `rdev`: the engine's own research start / completion / patent cut (observer only; nothing reads it back)

DEV_START = 'logic.faction.Developments.doStartResearch'
DEV_DONE = 'logic.faction.Developments.doAcquireDevelopment'
DEV_PATENT = 'logic.faction.Developments.onNewPatent'


def _rdev_pick(fb, b, cx, fac):
    """(pk, req) Dyn registers: the faction's last rsteer pick id ('-': none, vanilla's own choice; null: rsteer never
    ran for it) and the owner mask it served, as `rsteer` stored them at that pick."""
    return (b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, RR_PICK), fb.dyn(fac)),
            b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, RR_SERVED), fb.dyn(fac)))


def build_research_start(cx, helpers, new_ids):
    """Wrapper of Developments.doStartResearch(dev): vanilla first, then `rdev` act start (f, dev, q the queue left, pk /
    req the last rsteer pick and the owners it served, cost the Knowledge it needs now, dur% its days at today's net
    speed). Every faction, the vanilla ones too (no decision here)."""
    tid, args, ret_t, fb, b = _shell(cx, DEV_START)
    res = fb.reg(ret_t)
    _call_orig(fb, res, tid, len(args))
    guard = fb.try_()
    fac = b.field(0, 'owner')
    pk, req = _rdev_pick(fb, b, cx, fac)
    cost = b.call('logic.faction.Developments.getDevelopmentCostById', 0, 1)
    dur = b.call('logic.faction.Developments.getDevelopmentDuration', 0, 1)
    _log_ev(fb, b, cx, helpers, 'rdev', [('f', fb.get(fac, 'kind')), ('dev', 1), ('act', 'start'),
                                         ('q', fb.get(0, 'researchQueue', 'array', 'length')), ('pk', pk), ('req', req),
                                         ('cost', cost), ('dur%', dur)])
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_research_done(cx, helpers, new_ids):
    """Wrapper of Developments.doAcquireDevelopment(dev, ?): vanilla first, then `rdev` act done when the development was
    really added (f, dev, q the queue left, pk / req as at the start, st% the faction's total researched steps after it,
    the S of the cost formula). The same wrapper sees every grant path (queue, progress, patents)."""
    tid, args, ret_t, fb, b = _shell(cx, DEV_DONE)
    res = fb.reg(ret_t)
    _call_orig(fb, res, tid, len(args))
    guard = fb.try_()
    fb.op('JNull', reg=res, offset='end')   # addDevelopment refused it: nothing was acquired
    fb.op('JNull', reg=1, offset='end')
    fac = b.field(0, 'owner')
    pk, req = _rdev_pick(fb, b, cx, fac)
    steps = b.call('logic.faction.Developments.get_totalResearchedSteps', 0)
    _log_ev(fb, b, cx, helpers, 'rdev', [('f', fb.get(fac, 'kind')), ('dev', b.field(1, 'kind')), ('act', 'done'),
                                         ('q', fb.get(0, 'researchQueue', 'array', 'length')), ('pk', pk), ('req', req),
                                         ('st%', steps)])
    fb.label('end')
    fb.end_try(guard)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_research_cut(cx, helpers, new_ids):
    """Wrapper of Developments.onNewPatent(k, f): the one way a rival interrupts a faction's research (vanilla: the
    patented development is the one being researched -> `cancelResearch`, progress is lost, alert ResearchingPatented;
    queued -> `removeFromQueue`, alert InQueuePatented). Nothing else cancels an AI's research (it never cancels itself).
    The state is read BEFORE vanilla runs (afterwards the research is gone), the row is written after it: `rdev` act cut
    (f the interrupted faction, dev the patented development, by the patenting faction, hit 1 researching / 2 queued,
    prog% the researched development's progress x100 at the cut (0 for a queued one), q the queue length left, pk / req
    the last rsteer pick and owners). Observer only; a cut that hits nothing writes no row."""
    tid, args, ret_t, fb, b = _shell(cx, DEV_PATENT)
    res = fb.reg(ret_t)
    hit, pg = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hit, src=b.const('i32', 0))
    fb.op('Mov', dst=pg, src=b.const('f64', 0))
    dev = fb.reg(cx.t('String'))
    fb.op('Null', dst=dev)
    g1 = fb.try_()
    fb.op('JNull', reg=0, offset='pend')
    fb.op('JNull', reg=1, offset='pend')
    fb.op('Mov', dst=dev, src=b.call('logic.faction.Developments.getDevReplacement', 0, 1))
    fb.op('JNull', reg=dev, offset='pend')
    cur = b.call('logic.faction.Developments.getResearched', 0)
    fb.op('JNull', reg=cur, offset='pqueue')
    ck = b.field(cur, 'kind')
    fb.op('JNull', reg=ck, offset='pqueue')
    fb.op('JNotEq', a=b.call('String.__compare', ck, fb.dyn(dev)), b=b.const('i32', 0), offset='pqueue')
    fb.op('Mov', dst=hit, src=b.const('i32', 1))
    fb.op('Mov', dst=pg, src=b.call('logic.faction.Development.get_progress', cur))
    fb.op('JAlways', offset='pend')
    fb.label('pqueue')
    fb.op('JFalse', cond=b.call('logic.faction.Developments.isQueued', 0, dev), offset='pend')
    fb.op('Mov', dst=hit, src=b.const('i32', 2))
    fb.label('pend')
    fb.end_try(g1)
    _call_orig(fb, res, tid, len(args))
    g2 = fb.try_()
    fb.op('JEq', a=hit, b=b.const('i32', 0), offset='lend')
    fb.op('JNull', reg=2, offset='lend')
    fac = b.field(0, 'owner')
    fb.op('JNull', reg=fac, offset='lend')
    hf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=hf, src=hit)
    pk, req = _rdev_pick(fb, b, cx, fac)
    _log_ev(fb, b, cx, helpers, 'rdev', [('f', fb.get(fac, 'kind')), ('dev', dev), ('act', 'cut'), ('by', fb.get(2, 'kind')),
                                         ('hit', hf), ('prog%', pg),
                                         ('q', fb.get(0, 'researchQueue', 'array', 'length')), ('pk', pk), ('req', req)])
    fb.label('lend')
    fb.end_try(g2)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_research_obs(cx, helpers, new_ids):
    """Build both `rdev` wrappers and point every direct call site of the two engine functions at them."""
    from inject import _sites   # local: inject imports the rules
    out = {}
    for tid, w in (build_research_start(cx, helpers, new_ids), build_research_done(cx, helpers, new_ids)):
        n = 0
        for refs in _sites(cx.code, tid, new_ids).values():
            for ref in refs:
                ref.value = w
                n += 1
        if not n:
            raise ValueError(f'rdev: no direct call site of function {tid}')
        out[f'rdev:{tid}'] = n
    tid, w = build_research_cut(cx, helpers, new_ids)
    out['rdev:cut'] = redirect_all(cx, tid, w, new_ids, 'rdev cut')
    return out


__all__ = [
    'DEV_START', 'DEV_DONE', 'DEV_PATENT',
    '_rdev_pick',
    'build_research_steer',
    'build_research_start', 'build_research_done', 'build_research_cut', 'build_research_obs',
]
