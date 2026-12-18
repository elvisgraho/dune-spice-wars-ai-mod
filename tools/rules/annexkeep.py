"""Annex bookkeeping hooks split out of rules/raid.py (size limit): `annex-keep` (the next Annex choices kept from raid's
candidates and vanilla's Pillage gauge, map `akeep`) and `annex-wait` (Annexation failing for lack of armies, maps
`anea` / `anea0`, read by raid's gauge hold)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.vgate import gate_site


def build_annex_keep(cx, helpers, scores):
    """aimod_annex_keep(mil, dt): every START s per faction, its next Annex choices as vanilla's tryAction would pick
    them (getSiegeableVillages "Annex" with tryAnnexation's aggressiveness gate and the annex-reach marker `ascan`,
    our target scores, pickMapBest top RAID_KEEP) go into map `akeep` (faction -> village -> time): for AKEEP_T s
    they are no raid candidate and no target of vanilla's Pillage gauge (siege.build_scoring). Its own tick rule,
    not raid's launch pass: that one exits early for minutes (raid gap, defending, Annex gauge full) and the
    protection lapsed while vanilla's gauge kept pillaging (Smugglers' top choices Arslulah x3, Ya-lab). Per faction:
    two factions eyeing one village each keep it. Fails safe: in a trap."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    t = b.field(_state(fb, b, cx), 'time')
    _tick(fb, b, cx, t, START, 'end')
    zi = b.const('i32', 0)
    t_false = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=t_false, value=False)
    annex_s = fb.string('Annex')
    aargs = b.call('$HAI.getDefaultStructureArgs', annex_s)
    fb.op('JNotLt', a=b.call('logic.ai.AIMilitary.get_aggressiveness', 0),
          b=b.call('logic.ai.AIMilitary.getActionRequiredAggressivenessByKind', 0, fb.string('Annexation')),
          offset='aggr')
    fb.op('SetField', obj=aargs, field=cx.field(fb.regs[aargs], 'allowEnemy'), src=t_false)
    fb.label('aggr')
    ann = _new_array(fb, b, cx)
    nodyn = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=nodyn)
    ascan = _global_map(fb, b, cx, 'ascan')
    b.call('haxe.ds.ObjectMap.set', ascan, fb.dyn(fac), fb.dyn(t))
    g2 = fb.try_()  # the marker must not outlive a throwing scan
    b.call('logic.ai.$AIMilitary.getSiegeableVillages', ann, annex_s, fac, aargs)
    fb.end_try(g2)
    b.call('haxe.ds.ObjectMap.set', ascan, fb.dyn(fac), nodyn)
    keep = _fac_map(fb, b, cx, 'akeep', fac)
    # a kept village that left the Annex scan (taken by another faction we can't annex, devastated, out of reach)
    # is no choice any more: protecting it AKEEP_T longer blocked the raid on it (Fremen annexed Smugglers' choice
    # Tabdalus at 18:03 under Smugglers' 365k; no raid until 21:20, by then Fremen's 557k and a turret were back)
    vs = b.field(_state(fb, b, cx), 'villages')
    fb.op('JNull', reg=vs, offset='kpdone')
    vi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=vi, src=zi)
    b.loop_head('kprune')
    fb.op('JSGte', a=vi, b=b.field(vs, 'length'), offset='kpdone')
    vv = b.call('hl.types.ArrayObj.getDyn', vs, vi)
    fb.op('Incr', dst=vi)
    fb.op('JNull', reg=vv, offset='kprune')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', ann, vv), offset='kprune')
    b.call('haxe.ds.ObjectMap.remove', keep, vv)
    fb.op('JAlways', offset='kprune')
    fb.label('kpdone')
    fb.op('JSLte', a=b.field(ann, 'length'), b=zi, offset='end')
    sfn = cx.fn('logic.ai.$HScoring.structures')
    sat = [a.value for a in cx.code.types[sfn.type.value].definition.args]
    snull = []
    for n in (3, 4, 5):
        rr = fb.reg(sat[n])
        fb.op('Null', dst=rr)
        snull.append(rr)
    sc = fb.reg(cx.code.types[sfn.type.value].definition.ret.value)
    # a ranking, not a draw: marker `akrank` tells the Annex value (rules/annex/valuation.py) to keep the candidates that cannot
    # be paid now, or the village we want most would leave `akeep` (and be raided / pillaged) while a lesser one is payable
    akrank = _global_map(fb, b, cx, 'akrank')
    b.call('haxe.ds.ObjectMap.set', akrank, fb.dyn(fac), fb.dyn(t))
    fb.op('Null', dst=sc)  # stays null when the scores call throws
    g3 = fb.try_()
    fb.op('CallN', dst=sc, fun=scores, args=[ann, fac, annex_s] + snull)
    fb.end_try(g3)
    b.call('haxe.ds.ObjectMap.set', akrank, fb.dyn(fac), nodyn)
    fb.op('JNull', reg=sc, offset='end')
    pmb = cx.fn('lib.$Extensions_pickMapBest_ent_Structure.pickMapBest')
    pat = [a.value for a in cx.code.types[pmb.type.value].definition.args]
    cnt, pnull = fb.reg(pat[1]), fb.reg(pat[2])
    fb.op('ToDyn', dst=cnt, src=b.const('i32', RAID_KEEP))
    fb.op('Null', dst=pnull)
    choices = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Call3', dst=choices, fun=pmb.findex.value, arg0=sc, arg1=cnt, arg2=pnull)
    fb.op('JNull', reg=choices, offset='end')
    ki = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ki, src=zi)
    b.loop_head('akl')
    fb.op('JSGte', a=ki, b=b.field(choices, 'length'), offset='end')
    kc = b.call('hl.types.ArrayObj.getDyn', choices, ki)
    fb.op('Incr', dst=ki)
    fb.op('JNull', reg=kc, offset='akl')
    b.call('haxe.ds.ObjectMap.set', keep, kc, fb.dyn(t))
    fb.op('JAlways', offset='akl')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=fb.reg(cx.t('void')))
    return fb.build()


def build_annex_wait(cx, helpers, new_ids):
    """Annex waiting for armies: every call of AIMilitary.onActionEnd (vanilla's, ours, the ai-log trace) -> wrapper.
    k "Annexation" ending NotEnoughArmies / ArmyNotStrongEnough / NoAvailableArmy -> map `anea` faction -> now (and
    `anea0` -> start of that failure streak, kept until a Success); Success -> both cleared. Read by raid's gauge
    hold; MissingResources -> map `amiss` faction -> now, any other end clears it (rules/annex/pick.py wake_gauge). Then the
    original. In a trap. Returns the number of redirected call sites."""
    orig = cx.fn('logic.ai.AIMilitary.onActionEnd')
    args = [a.value for a in cx.code.types[orig.type.value].definition.args]
    fb = FB(cx, args, cx.t('void'), fun_type=orig.type.value)
    b = B(fb)
    void = fb.reg(cx.t('void'))
    names = [c.name.resolve(cx.code) for c in cx.code.types[args[2]].definition.constructs]
    g = fb.try_()
    fb.op('JNull', reg=1, offset='orig')
    fb.op('JNull', reg=2, offset='orig')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('Annexation'))), b=b.const('i32', 0),
          offset='orig')
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='orig')
    ri = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ri, value=2)
    am, a0 = _global_map(fb, b, cx, 'anea'), _global_map(fb, b, cx, 'anea0')
    # a fire that ended MissingResources arms map `amiss` (faction -> time): the first scan with a payable candidate lifts the
    # gauge once (rules/annex/pick.py wake_gauge); any other Annexation end disarms it
    amiss = _global_map(fb, b, cx, 'amiss')
    fb.op('JNotEq', a=ri, b=b.const('i32', names.index('MissingResources')), offset='amx')
    b.call('haxe.ds.ObjectMap.set', amiss, fb.dyn(fac), fb.dyn(b.field(_state(fb, b, cx), 'time')))
    fb.op('JAlways', offset='orig')
    fb.label('amx')
    b.call('haxe.ds.ObjectMap.remove', amiss, fb.dyn(fac))
    fb.op('JEq', a=ri, b=b.const('i32', names.index('Success')), offset='clr')
    for nm in ('NotEnoughArmies', 'ArmyNotStrongEnough', 'NoAvailableArmy'):
        fb.op('JEq', a=ri, b=b.const('i32', names.index(nm)), offset='rec')
    fb.op('JAlways', offset='orig')
    fb.label('rec')
    now = b.field(_state(fb, b, cx), 'time')
    b.call('haxe.ds.ObjectMap.set', am, fb.dyn(fac), fb.dyn(now))
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', a0, fb.dyn(fac)), offset='orig')
    b.call('haxe.ds.ObjectMap.set', a0, fb.dyn(fac), fb.dyn(now))
    fb.op('JAlways', offset='orig')
    fb.label('clr')
    b.call('haxe.ds.ObjectMap.remove', am, fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', a0, fb.dyn(fac))
    fb.label('orig')
    fb.end_try(g)
    fb.op('Call4', dst=void, fun=orig.findex.value, arg0=0, arg1=1, arg2=2, arg3=3)
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    n = 0
    for f in cx.code.functions:
        if f.findex.value == w:
            continue
        for op in f.ops:
            if op.op.startswith('Call') and op.df.get('fun') is not None and op.df['fun'].value == orig.findex.value:
                gate_site(cx, op, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
                n += 1
    if n == 0:
        raise ValueError('annex-wait: no onActionEnd call sites')
    return n
