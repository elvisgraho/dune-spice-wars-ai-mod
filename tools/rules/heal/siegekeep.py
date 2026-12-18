"""Fight retreat, incoming-force keep of a running siege (`sinc`, stage of heal/retreat.py build_retreat)."""
from rules.common import *  # noqa: F401,F403
from rules.bkcamp.shared import _take
from rules.heal.rcause import rc_note


def _rt_sinc(rc):
    """Judge: a running siege of an at-war village whose side can't hold once the owner's force arrives leaves as one; logs `sinc`."""
    (fb, zforce, b, cx, bal, helpers, raw,) = _take(rc, 'fb zforce b cx bal helpers raw')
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
    sdef = fb.reg(cx.t('bool'))  # attack False: a keep judgement leaves no launch record (forecast.py `sfo` ...)
    fb.op('Bool', dst=sdef, value=False)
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
    # the horizon is what the capture still needs, SIEGE_INC_T at most (release.py's reading: an army that cannot walk in before the
    # occupation ends does not contest it; the forecast's radius is horizon x CONTEST_SPD, at least LOCAL). Killplan 20261218-112940:
    # 9 Fremen Annexes of neutral villages ended `Cancel` by this keep at `fc` 15-70 in the first seconds of the occupation (`apay` why
    # retreat `pr` 3, a 1.5-day Annex = 45 s) while the local fight read `fightb` b 2-8000 against militia; the armies it counted stood
    # 291-330 from Eynun for hundreds of s (the same `aw` coordinates in every row), 60 s x 6 = 360 reached them, 44 s x 6 = 264 does not.
    # No occupation yet (the militia fight) or a stalled one: the whole SIEGE_INC_T
    fb.op('Mov', dst=sT, src=b.const('f64', SIEGE_INC_T))
    snow = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=snow, src=b.field(_state(fb, b, cx), 'time'))
    srem, _spr = _cap_rem(fb, b, cx, sst, snow, 'sin_tk', 'sin_tk')
    fb.op('JSLte', a=srem, b=b.const('f64', 0), offset='sin_tk')
    fb.op('JSGte', a=srem, b=b.const('f64', SIEGE_INC_T), offset='sin_tk')
    fb.op('Mov', dst=sT, src=srem)
    fb.label('sin_tk')
    # the siege's own armies in full (committed), against everything that can be there within that horizon
    fb.op('CallN', dst=sfc, fun=helpers['forecast'], args=[1, sse, sT, sdef, sun])
    fb.op('JSGte', a=sfc, b=_ratio(fb, b, SIEGE_KEEP_BAR), offset='sil')
    fb.op('Mov', dst=bal, src=b.const('f64', 0))
    fb.op('Bool', dst=zforce, value=True)
    b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'rlatch', 1), fb.dyn(0),
           fb.dyn(b.field(_state(fb, b, cx), 'time')))  # the latch: _rt_latch holds this fight at 0 for RETREAT_LATCH_T s
    rc_note(fb, b, cx, 1, 'sinc')  # the `stop` row of the cancel that follows reads it (`rc`, heal/rcause.py)
    _log_ev(fb, b, cx, helpers, 'sinc', [('f', fb.get(1, 'kind')), ('tgt', sst), ('raw%', raw), ('fc%', sfc),
                                         ('n', fb.dyn(b.field(sun, 'length'))), ('x', scx), ('y', scy)])
    fb.label('si_end')
    fb.end_try(g7)
