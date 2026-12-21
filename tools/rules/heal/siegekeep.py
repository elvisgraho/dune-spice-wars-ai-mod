"""Fight retreat, incoming-force keep of a running siege (`sinc`, stage of heal/retreat.py build_retreat)."""
from rules.common import *  # noqa: F401,F403
from rules.common import _take
from rules.heal.rcause import rc_note


def _rt_sinc(rc):
    """Judge: a running siege of an at-war village whose side can't hold once the owner's force arrives leaves as one; logs `sinc`."""
    from rules.armyclaims import _emerg_held
    from rules.micro import flee_owned
    (fb, zforce, b, cx, bal, helpers, raw, mission, short,) = _take(rc, 'fb zforce b cx bal helpers raw mission short')
    # incoming force (govlead 065454, g1070-1410: Fremen's 11-army Liberate of Tuo-Al'mah read local b 6-88, the warzone raw
    # 100 / adj 900-5800 (village militia only), until Atreides' home blob (12 armies, 528k) walked in from 235 away: 7 armies
    # fled one by one, 13 -> 5 Fremen, the order cancelled with 3 left). The warzone sees only who stands in it. A Military
    # siege order of ours in Action on an at-war village (not a main base / sietch: their own rules) within SITE_WZ_R of the
    # fight, one of its armies within BK_BAL_NEAR, is judged by the battle forecast (rules/forecast.py) over SIEGE_INC_T: its
    # own armies in full vs the owner's armies that can come (seen, remembered, or assumed at its main base), turrets and
    # militia. Below SIEGE_KEEP_BAR the fight reads 0 and the latch holds it (every army of the siege leaves in the same
    # ticks, vanilla's retreat then cancels the order: no piecemeal flight into the arriving stack); above it the siege
    # stays, however the local balance reads. The launch gate (siege.py 1d) judges the same measure over the whole window
    # at SIEGE_FC_ENTER, so a siege that passed it is not cut by this one unless the other side grew. Logs `sinc`
    g7 = fb.try_()
    fb.op('JTrue', cond=zforce, offset='si_end')
    fb.op('JSLte', a=bal, b=b.const('f64', 0), offset='si_end')
    sctl = b.field(1, 'aiController')
    fb.op('JNull', reg=sctl, offset='si_end')
    sords = b.field(b.field(sctl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=sords, offset='si_end')
    sc = b.call('logic.state.Warzone.get_centroid', 0)
    fb.op('JNull', reg=sc, offset='si_end')
    scx, scy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=scx, src=b.field(sc, 'x'))
    fb.op('Mov', dst=scy, src=b.field(sc, 'y'))
    sk, sx = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    sdx, sdy, sfc = (fb.reg(cx.t('f64')) for _ in range(3))
    sse = fb.reg(cx.t('ent.Entity'))
    sT = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sT, src=b.const('f64', SIEGE_INC_T))
    sdef = fb.reg(cx.t('bool'))  # attack True: forecast uses dthreat (rival_local=True) so third-party rivals don't count as owner's defenders
    fb.op('Bool', dst=sdef, value=True)
    sadd, si2, si3 = (fb.reg(cx.t('i32')) for _ in range(3))
    srad, sf_age = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    sae = fb.reg(cx.t('ent.Entity'))
    sfo = fb.reg(cx.t('logic.ai.AIOrder'))
    sok = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=sk, src=b.field(sords, 'length'))
    b.loop_head('sil')
    fb.op('JSLte', a=sk, b=b.const('i32', 0), offset='si_end')
    fb.op('Sub', dst=sk, a=sk, b=b.const('i32', 1))
    so = b.as_a(b.call('hl.types.ArrayObj.getDyn', sords, sk), 'logic.ai.AIOrder', 'sil')
    fb.op('JNotEq', a=b.field(so, 'phase'), b=b.const('i32', ACTION), offset='sil')
    fb.op('EnumIndex', dst=sx, value=b.field(so, 'type'))
    fb.op('JNotEq', a=sx, b=b.const('i32', MILITARY), offset='sil')
    stt = b.field(so, 'targetType')
    fb.op('JNull', reg=stt, offset='sil')
    fb.op('EnumIndex', dst=sx, value=stt)
    fb.op('JNotEq', a=sx, b=b.const('i32', T_STRUCT), offset='sil')
    sst = b.as_a(b.call('logic.ai.AIOrder.getTarget', so), 'ent.Structure', 'sil')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', sst), offset='sil')
    _strong_site(fb, b, sst, 'sil')
    sow = b.call('ent.Entity.get_owner', sst)
    # a neutral village is judged too (killplan 20261218-082449: Fremen's Annex of Ulval, neutral until Atreides took it at
    # g435, fell to b 0.04 at g380 against an Atreides army that stood there, lost the first army g406; `sinc` skipped it as
    # "no owner's armies to come" and first fired g436 when the owner flag flipped: fc 12). The forecast counts any at-war
    # army that can be there, so the rival annexing it is on their side without being its owner.
    fb.op('JNull', reg=sow, offset='sin_nw')
    fb.op('JEq', a=sow, b=1, offset='sil')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 1, sow), offset='sil')
    fb.label('sin_nw')
    fb.op('Mov', dst=sse, src=sst)
    fb.op('Sub', dst=sdx, a=b.field(sse, 'posx'), b=scx)
    fb.op('Sub', dst=sdy, a=b.field(sse, 'posy'), b=scy)
    fb.op('Mul', dst=sdx, a=sdx, b=sdx)
    fb.op('Mul', dst=sdy, a=sdy, b=sdy)
    fb.op('Add', dst=sdx, a=sdx, b=sdy)
    fb.op('JSGt', a=sdx, b=b.const('f64', SITE_WZ_R * SITE_WZ_R), offset='sil')
    sun = b.field(so, 'units')
    fb.op('JNull', reg=sun, offset='sil')
    su = _army_loop(fb, b, sun, b.field(sun, 'length'), sx, 'siu', 'sil')
    fb.op('Sub', dst=sdx, a=b.field(su, 'posx'), b=scx)
    fb.op('Sub', dst=sdy, a=b.field(su, 'posy'), b=scy)
    fb.op('Mul', dst=sdx, a=sdx, b=sdx)
    fb.op('Mul', dst=sdy, a=sdy, b=sdy)
    fb.op('Add', dst=sdx, a=sdx, b=sdy)
    fb.op('JSGt', a=sdx, b=b.const('f64', BK_BAL_NEAR * BK_BAL_NEAR), offset='siu')
    _throttle(fb, b, cx, 'sinc', so, SINC_T, 'sil')
    # the horizon is what the capture still needs, SIEGE_INC_T at most (HORIZON for a neutral village: a freshly cleared
    # neutral only needs ~15-45 s, so an at-war enemy 300+ u away must not cancel it at pr == 0; forecast clamps to LOCAL).
    fb.op('Mov', dst=sT, src=b.const('f64', SIEGE_INC_T))
    fb.op('JNotNull', reg=sow, offset='sin_nt')
    fb.op('Mov', dst=sT, src=b.const('f64', HORIZON))
    # Neutral village (`sow == null`) with raw >= 1.0: only run `sinc` when a visible hostile combat army
    # (at-war owner or neutral raider targeting us) is within SINC_NEUT_R (blocks ghost / 200-380u false aborts).
    fb.op('JSLt', a=raw, b=b.const('f64', 1), offset='sin_nt')
    snst = _state(fb, b, cx)
    snar = b.field(snst, 'armies')
    fb.op('JNull', reg=snar, offset='sil')
    snk = fb.reg(cx.t('i32'))
    sna = _army_loop(fb, b, snar, b.field(snar, 'length'), snk, 'snl', 'sil')
    fb.op('JNotNull', reg=b.field(sna, 'harvestComponent'), offset='snl')
    sno = b.call('ent.Entity.get_owner', sna)
    fb.op('JNotNull', reg=sno, offset='sn_ow')
    snrd = b.field(sna, 'raid')
    fb.op('JNull', reg=snrd, offset='snl')
    fb.op('JNotEq', a=b.field(snrd, 'targetFaction'), b=1, offset='snl')
    fb.op('JAlways', offset='sn_vis')
    fb.label('sn_ow')
    fb.op('JEq', a=sno, b=1, offset='snl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', snst, 1, sno), offset='snl')
    fb.label('sn_vis')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', sna, 1), offset='snl')
    fb.op('Mov', dst=sae, src=sna)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', sae, sse), b=b.const('f64', SINC_NEUT_R), offset='snl')
    fb.label('sin_nt')
    snow = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=snow, src=b.field(_state(fb, b, cx), 'time'))
    srem, _ = _cap_rem(fb, b, cx, sst, snow, 'sin_tk', 'sin_tk')
    fb.op('JSLte', a=srem, b=b.const('f64', 0), offset='sin_tk')
    fb.op('JSGte', a=srem, b=sT, offset='sin_tk')
    fb.op('Mov', dst=sT, src=srem)
    fb.label('sin_tk')
    # When locally crushing enemy units (raw >= SINC_WIN_RAW, strictly above vanilla's 1.0 no-enemy sentinel),
    # relax keep bar to SINC_WIN_BAR so winning sieges finish unless genuinely overwhelmed.
    sbar = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sbar, src=_ratio(fb, b, SIEGE_KEEP_BAR))
    fb.op('JSLt', a=raw, b=b.const('f64', SINC_WIN_RAW), offset='sin_bk')
    fb.op('Mov', dst=sbar, src=_ratio(fb, b, SINC_WIN_BAR))
    fb.label('sin_bk')
    # the siege's own armies in full (committed), against everything that can be there within that horizon
    fb.op('CallN', dst=sfc, fun=helpers['forecast'], args=[1, sse, sT, sdef, sun])
    fb.op('JSGte', a=sfc, b=sbar, offset='sil')
    # Before latching a warzone retreat on an Action-phase siege (including pr == 0 right as/after militia dies), check
    # whether nearby uncommitted/free friendly armies (standing within warzone contact range FLEE_R and able to arrive
    # within sT, not committed to another mission or non-Patrol order, not fleeing/worm-held/dying/short) can immediately
    # support; deduplicate IDs against sun.
    fb.op('Mov', dst=sadd, src=b.const('i32', 0))
    smy, smlen = _my_armies(fb, b, 1, 'sin_fail')
    sall = _new_array(fb, b, cx)
    su2 = _army_loop(fb, b, sun, b.field(sun, 'length'), si2, 'sio', 'siod')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', sall, fb.dyn(su2)), offset='sio')
    b.call('hl.types.ArrayObj.push', sall, fb.dyn(su2))
    fb.op('JAlways', offset='sio')
    fb.label('siod')
    fb.op('Mul', dst=srad, a=sT, b=b.const('f64', CONTEST_SPD))
    fb.op('JSGte', a=srad, b=b.const('f64', 35), offset='sir_lo')
    fb.op('Mov', dst=srad, src=b.const('f64', 35))
    fb.label('sir_lo')
    fb.op('JSLte', a=srad, b=b.const('f64', FLEE_R), offset='sir_hi')
    fb.op('Mov', dst=srad, src=b.const('f64', FLEE_R))
    fb.label('sir_hi')
    sa2 = _army_loop(fb, b, smy, smlen, si3, 'sif', 'sifd')
    fb.op('JNotNull', reg=b.field(sa2, 'harvestComponent'), offset='sif')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', sall, fb.dyn(sa2)), offset='sif')
    fb.op('Mov', dst=sae, src=sa2)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', sae, sse), b=srad, offset='sif')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', sae), b=_ratio(fb, b, PICK_LIFE), offset='sif')
    fb.op('Call2', dst=sok, fun=short, arg0=1, arg1=sa2)
    fb.op('JTrue', cond=sok, offset='sif')
    flee_owned(fb, b, cx, sa2, snow, 'sif_nf')
    fb.op('JAlways', offset='sif')
    fb.label('sif_nf')
    _age(fb, b, cx, _global_map(fb, b, cx, 'fled'), sa2, snow, 'sif_nfd', dst=sf_age)
    fb.op('JSLt', a=sf_age, b=b.const('f64', RLOCK_FLEE_T), offset='sif')
    fb.label('sif_nfd')
    _age(fb, b, cx, _global_map(fb, b, cx, 'wfled'), sa2, snow, 'sif_nwf', dst=sf_age)
    fb.op('JSLt', a=sf_age, b=b.const('f64', WORM_HOLD), offset='sif')
    fb.label('sif_nwf')
    fb.op('Bool', dst=sok, value=False)
    _emerg_held(fb, b, cx, sa2, sok, 'sif_ne')
    fb.op('JAlways', offset='sif')
    fb.label('sif_ne')
    fb.op('Call2', dst=sok, fun=mission, arg0=1, arg1=sa2)
    fb.op('JTrue', cond=sok, offset='sif')
    _order_of(fb, b, cx, 1, sa2, sfo, 'sif_add')
    fb.op('EnumIndex', dst=sx, value=b.field(sfo, 'type'))
    fb.op('JNotEq', a=sx, b=b.const('i32', PATROL), offset='sif')
    fb.label('sif_add')
    b.call('hl.types.ArrayObj.push', sall, fb.dyn(sa2))
    fb.op('Incr', dst=sadd)
    fb.op('JAlways', offset='sif')
    fb.label('sifd')
    fb.op('JSLte', a=sadd, b=b.const('i32', 0), offset='sin_fail')
    fb.op('CallN', dst=sfc, fun=helpers['forecast'], args=[1, sse, sT, sdef, sall])
    fb.op('JSGte', a=sfc, b=sbar, offset='sil')
    fb.label('sin_fail')
    fb.op('Mov', dst=bal, src=b.const('f64', 0))
    fb.op('Bool', dst=zforce, value=True)
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'rlatch', 1), fb.dyn(0),
           fb.dyn(b.field(_state(fb, b, cx), 'time')))  # the latch: _rt_latch holds this fight at 0 for RETREAT_LATCH_T s
    rc_note(fb, b, cx, 1, 'sinc')  # the `stop` row of the cancel that follows reads it (`rc`, heal/rcause.py)
    _log_ev(fb, b, cx, helpers, 'sinc', [('f', fb.get(1, 'kind')), ('tgt', sst), ('raw%', raw), ('fc%', sfc),
                                         ('n', fb.dyn(b.field(sun, 'length'))), ('add', fb.dyn(sadd)),
                                         ('x', scx), ('y', scy)])
    fb.label('si_end')
    fb.end_try(g7)
