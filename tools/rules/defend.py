"""Defend target (AI-POLICY §3): aimod_defend, the one village of ours (or home-ring neutral) a besieging faction or
renegade takeover makes us group up for, and the renegade check it reads. Split out of world.py (rule size limit)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_split, _claimed, _bk_target
from rules.intel import _ghost, _seen_map, _known_rec, _rec_get


def _renegades_at(fb, b, cx, s, yes):
    """Jump to `yes` when a renegade drop army (owner null, raid kind Renegade_Drop: vanilla Raids.regularUpdate
    spawnRaid("Renegade_Drop", null, village)) is within RENEGADE_R of s: its Takeover (siege action InstallHub)
    turns the village into a RenegadeBase for good, unlike a raider's pillage."""
    armies = b.field(_state(fb, b, cx), 'armies')
    k = fb.reg(cx.t('i32'))
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=s)
    no = _uid('rgn')
    fb.op('JNull', reg=armies, offset=no)
    x = _army_loop(fb, b, armies, b.field(armies, 'length'), k, no + 'l', no)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', x), offset=no + 'l')
    rd = b.field(x, 'raid')
    fb.op('JNull', reg=rd, offset=no + 'l')
    rk = b.field(rd, 'kind')
    fb.op('JNull', reg=rk, offset=no + 'l')
    fb.op('JNotEq', a=b.call('String.__compare', fb.dyn(rk), fb.dyn(fb.string('Renegade_Drop'))), b=b.const('i32', 0),
          offset=no + 'l')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, se), b=b.const('f64', RENEGADE_R), offset=no + 'l')
    fb.op('JAlways', offset=yes)
    fb.label(no)


def build_defend(cx, sieged, helpers, threat, neutral, own, cover, terrain):
    """aimod_defend(fac) -> one of fac's villages or main bases besieged by an at-war faction, else a neutral village
    within HOME_RING_R of one of fac's active main bases besieged / occupied by one (our home ring: a player groups
    up to stop it; Harkonnen annexed Gurlab while Smugglers annexed Zadak 177 from Carthag), else null. Renegades
    taking a village over count like a faction (_renegades_at); other raider sieges are the contest hunt's.
    Hopeless ones are skipped (never while an order of ours defending it / aimed within GATHER_R of it has an army in
    transit, e.g. a worm ride: those read 0): the battle forecast at it (defend, DEF_FC_T: our side, who arrives in time,
    our cover, its militia, x terrain) below DEF_HOPE_IN x (their side + other raiders) there, left at DEF_HOPE_OUT (map `dhl` structure -> when last hopeless, 30 s, log `dhope`): a lost
    cause must not freeze every offensive (Atreides at Adnih / Tuonah vs 600-900k Fremen sat 4.5 min doing nothing).
    A running Pillage of ours is skipped (user: only captures recall our attacks). Several: the highest stake wins
    (a capture over a siege not yet occupying, then the nearest to our active main base).
    The bar is scaled by the village's stake (aimod_stake: 1 for a plain village, 0.5 for a special-region one, by its
    Hegemony weight): Atreides conceded Aldalus (1800 Hegemony) to 16 Smugglers armies at forecast 0.88 (g3080) and lost
    the race to 30k with it.
    Non-null = defensive posture: no new offensives (vanilla siege actions, chases) until it is resolved."""
    st_t = cx.t('ent.Structure')
    fb = FB(cx, [cx.t('ent.Faction')], st_t)
    b = B(fb)
    res = fb.reg(st_t)
    fb.op('Null', dst=res)
    fb.op('JNull', reg=0, offset='end')
    he, hn = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    hh, hm, hq, hl = (fb.reg(cx.t('f64')) for _ in range(4))
    hx = fb.reg(cx.t('ent.Army'))
    fb.op('Null', dst=hx)
    fb.op('Null', dst=hn)
    hf, ht, harr = fb.reg(cx.t('bool')), fb.reg(cx.t('bool')), fb.reg(cx.t('hl.types.ArrayObj'))
    hop = fb.reg(cx.t('bool'))
    hsk = fb.reg(cx.t('f64'))  # the village's stake factor (aimod_stake): scales every bar below
    fb.op('Bool', dst=hf, value=False)
    fb.op('Bool', dst=ht, value=True)
    fb.op('Null', dst=harr)
    dhl = _global_map(fb, b, cx, 'dhl')

    def hopeless(s, skip):
        """Jump to `skip` when the defense of s is hopeless (hysteresis in map `dhl`) or the rally conceded it (map
        `rlygu` within RALLY_COOL); a main base never. The power sums run in a trap (callers like the spacing
        wrapper run inside vanilla calls): on error s counts as defended."""
        fb.op('Mov', dst=he, src=s)
        mbk, gok, lin, lout, lend = (_uid(n) for n in ('hmb', 'hgu', 'hpi', 'hpo', 'hpe'))
        fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', b.cast(fb.dyn(he), 'ent.Structure')), offset=mbk)
        gu = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rlygu'), fb.dyn(he))
        fb.op('JNull', reg=gu, offset=gok)
        fb.op('SafeCast', dst=hq, src=gu)
        fb.op('Sub', dst=hq, a=b.field(_state(fb, b, cx), 'time'), b=hq)
        fb.op('JSLt', a=hq, b=b.const('f64', RALLY_COOL), offset=skip)
        fb.label(gok)
        fb.op('Bool', dst=hop, value=False)
        g = fb.try_()
        fb.op('Mov', dst=hsk, src=b.const('f64', 1))
        fb.op('Call1', dst=hsk, fun=helpers['stake'], arg0=b.cast(fb.dyn(he), 'ent.Structure'))
        # reinforcements in transit (worm ride, shuttle: _army_loop skips them, they read 0 power): an order of ours
        # defending s, or aimed within GATHER_R of it, with an army in transit -> not hopeless while they ride (Fremen
        # at Sandmur: 4 armies on a worm to its Defense, judged hopeless at 107k vs 277k, the Defense stopped mid-ride
        # by dstop, and an Annex of Burtar took the 2 armies left that would have followed)
        tro = b.field(b.field(b.field(0, 'aiController'), 'aiOrders'), 'orders')
        tdone, tol, tul = _uid('htd'), _uid('hto'), _uid('htu')
        fb.op('JNull', reg=tro, offset=tdone)
        tk, tj, tix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
        tte = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=tk, src=b.field(tro, 'length'))
        b.loop_head(tol)
        fb.op('JSLte', a=tk, b=b.const('i32', 0), offset=tdone)
        fb.op('Sub', dst=tk, a=tk, b=b.const('i32', 1))
        to_ = b.as_a(b.call('hl.types.ArrayObj.getDyn', tro, tk), 'logic.ai.AIOrder', tol)
        tun = b.field(to_, 'units')
        fb.op('JNull', reg=tun, offset=tol)
        tot = b.field(to_, 'type')
        fb.op('EnumIndex', dst=tix, value=tot)
        tnd, tchk = _uid('htn'), _uid('htc')
        fb.op('JNotEq', a=tix, b=b.const('i32', DEFENSE), offset=tnd)
        fb.op('EnumField', dst=tte, value=tot, construct=DEFENSE, field=0)
        fb.op('JEq', a=tte, b=he, offset=tchk)
        fb.label(tnd)
        fb.op('Mov', dst=tte, src=b.call('logic.ai.AIOrder.getTarget', to_))
        fb.op('JNull', reg=tte, offset=tol)
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', tte, he), b=b.const('f64', GATHER_R), offset=tol)
        fb.label(tchk)
        fb.op('Mov', dst=tj, src=b.const('i32', 0))
        b.loop_head(tul)
        fb.op('JSGte', a=tj, b=b.field(tun, 'length'), offset=tol)
        tu = b.cast(b.call('hl.types.ArrayObj.getDyn', tun, tj), 'ent.Army')
        fb.op('Incr', dst=tj)
        fb.op('JNull', reg=tu, offset=tul)
        fb.op('JTrue', cond=b.call('ent.Entity.isTransported', tu), offset=lout)
        fb.op('JAlways', offset=tul)
        fb.label(tdone)
        # both sides from the battle forecast at s (defend, DEF_FC_T: the Defense gate's measure, heal.py dgate; review
        # 2026-10-24: Harkonnen's 9-army Defense of Wal-ras went at forecast 1.27 and this test, on its own measure (ours
        # within GATHER_R vs theirs within LOCAL), stopped it 6 s later at 0.58) + other raiders at it
        hfc = fb.reg(cx.t('f64'))
        fb.op('CallN', dst=hfc, fun=helpers['forecast'], args=[0, he, b.const('f64', DEF_FC_T), hf, harr])
        _fc_sides(fb, b, cx, 0, hm, hh, lout)  # no forecast: counts as defended
        fb.op('Call3', dst=hq, fun=neutral, arg0=0, arg1=he, arg2=b.const('f64', LOCAL))
        fb.op('Add', dst=hh, a=hh, b=hq)
        fb.op('Mul', dst=hl, a=hsk, b=_ratio(fb, b, DEF_HOPE_IN))
        # committed by the rally within RALLY_COOL: hold the plan down to DEF_HOPE_COMMIT (policy §1.5)
        cmv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rlyc'), fb.dyn(he))
        cmn = _uid('cmn')
        fb.op('JNull', reg=cmv, offset=cmn)
        fb.op('SafeCast', dst=hq, src=cmv)
        fb.op('Sub', dst=hq, a=b.field(_state(fb, b, cx), 'time'), b=hq)
        fb.op('JSGt', a=hq, b=b.const('f64', RALLY_COOL), offset=cmn)
        fb.op('Mul', dst=hl, a=hsk, b=_ratio(fb, b, DEF_HOPE_COMMIT))
        fb.label(cmn)
        dv = b.call('haxe.ds.ObjectMap.get', dhl, fb.dyn(he))  # hopeless at this time, kept while re-judged
        fb.op('JNull', reg=dv, offset=lin)
        fb.op('SafeCast', dst=hq, src=dv)
        fb.op('Sub', dst=hq, a=b.field(_state(fb, b, cx), 'time'), b=hq)
        fb.op('JSGt', a=hq, b=b.const('f64', 30), offset=lin)  # stale (an old siege): fresh judgment
        # the hysteresis band scales the bar in force (OUT / IN x it): a flat OUT replaced the commit's lower bar, so a
        # defense the rally had just committed to (M / H 0.7-1.2) was judged hopeless again and conceded (`dhope` rows
        # right after `rally` commit rows in 8 matches, e.g. M/H 1.01, 0.92, 0.74 11-75 s after one commit)
        fb.op('Mul', dst=hl, a=hl, b=_ratio(fb, b, DEF_HOPE_OUT / DEF_HOPE_IN))
        fb.label(lin)
        fb.op('Mul', dst=hl, a=hl, b=hh)
        fb.op('JSGte', a=hm, b=hl, offset=lout)
        fb.op('Bool', dst=hop, value=True)
        b.call('haxe.ds.ObjectMap.set', dhl, fb.dyn(he), fb.dyn(b.field(_state(fb, b, cx), 'time')))
        fb.op('JAlways', offset=lend)
        fb.label(lout)
        b.call('haxe.ds.ObjectMap.remove', dhl, fb.dyn(he))
        fb.label(lend)
        fb.end_try(g)
        fb.op('JFalse', cond=hop, offset=mbk)
        _throttle(fb, b, cx, 'dhope', he, 10, skip)
        _log_ev(fb, b, cx, helpers, 'dhope', [('f', fb.get(0, 'kind')), ('s', he), ('H', hh), ('M', hm)])
        fb.op('JAlways', offset=skip)
        fb.label(mbk)
    ok = fb.reg(cx.t('bool'))
    i = fb.reg(cx.t('i32'))
    villages = b.field(_state(fb, b, cx), 'villages')
    bases = b.field(0, 'mainBases')
    kq, kb, kd, kbest = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=kbest, src=b.const('f64', -(1 << 30)))
    kj = fb.reg(cx.t('i32'))
    ke, kme = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    for name, arr in (('v', villages), ('b', bases)):
        done = f'{name}done'
        fb.op('JNull', reg=arr, offset=done)
        n = b.field(arr, 'length')
        fb.op('Mov', dst=i, src=b.const('i32', 0))
        b.loop_head(name)
        fb.op('JSGte', a=i, b=n, offset=done)
        s = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'ent.Structure')
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=s, offset=name)
        fb.op('JNotEq', a=b.call('ent.Entity.get_owner', s), b=0, offset=name)
        fb.op('Call2', dst=ok, fun=sieged, arg0=0, arg1=s)
        fb.op('JFalse', cond=ok, offset=name)
        # a raider-only siege (no faction) is the contest hunt's, not a reason for a defensive posture, unless
        # renegades are taking the village over (a permanent loss, like a capture)
        sgd = b.field(s, 'siege')
        fb.op('JNotNull', reg=b.field(sgd, 'besiegingFaction'), offset=f'{name}f')
        fb.op('JNotNull', reg=b.call('ent.comp.SiegeComponent.getOccupierFaction', sgd), offset=f'{name}f')
        _renegades_at(fb, b, cx, s, f'{name}f')
        fb.op('JAlways', offset=name)
        fb.label(f'{name}f')
        # a pillage under way is no reason to recall our attacks / liberations (user: the distinction is pillaging vs
        # liberating; a pillage costs 20 days of production, a capture the village): not defended by posture
        _pillaging(fb, b, cx, s, name)
        hopeless(s, name)
        # stake: a capture (Annex / Liberate / Takeover, or a siege whose occupation hasn't started) over a pillage,
        # then the nearest to our active main base (user: Atreides defended Sharas' pillage while Fremen annexed
        # Grim-in next to Arrakeen)
        fb.op('Mov', dst=kq, src=b.const('f64', 1 << 20))
        _pillaging(fb, b, cx, s, f'{name}p')
        fb.op('Mov', dst=kq, src=b.const('f64', 1 << 21))
        fb.label(f'{name}p')
        fb.op('Mov', dst=ke, src=s)
        fb.op('Mov', dst=kb, src=b.const('f64', 1 << 19))
        fb.op('JNull', reg=bases, offset=f'{name}bd')
        fb.op('Mov', dst=kj, src=b.const('i32', 0))
        b.loop_head(f'{name}bl')
        fb.op('JSGte', a=kj, b=b.field(bases, 'length'), offset=f'{name}bd')
        kmb = b.cast(b.call('hl.types.ArrayObj.getDyn', bases, kj), 'ent.Structure')
        fb.op('Incr', dst=kj)
        fb.op('JNull', reg=kmb, offset=f'{name}bl')
        fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', kmb), offset=f'{name}bl')
        fb.op('Mov', dst=kme, src=kmb)
        fb.op('Mov', dst=kd, src=b.call('ent.Entity.getDistTo', ke, kme))
        fb.op('JSGte', a=kd, b=kb, offset=f'{name}bl')
        fb.op('Mov', dst=kb, src=kd)
        fb.op('JAlways', offset=f'{name}bl')
        fb.label(f'{name}bd')
        fb.op('Sub', dst=kq, a=kq, b=kb)
        fb.op('JSLte', a=kq, b=kbest, offset=name)
        fb.op('Mov', dst=kbest, src=kq)
        fb.op('Mov', dst=res, src=s)
        fb.op('JAlways', offset=name)
        fb.label(done)
    fb.op('JNotNull', reg=res, offset='end')
    # home ring: a neutral village next to one of our active main bases under an at-war faction's siege
    fb.op('JNull', reg=villages, offset='hdone')
    fb.op('JNull', reg=bases, offset='hdone')
    j = fb.reg(cx.t('i32'))
    se, me = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('h')
    fb.op('JSGte', a=i, b=b.field(villages, 'length'), offset='hdone')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', villages, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset='h')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', s), offset='h')
    fb.op('Call2', dst=ok, fun=sieged, arg0=0, arg1=s)
    fb.op('JFalse', cond=ok, offset='h')
    sgd = b.field(s, 'siege')
    fb.op('JNotNull', reg=b.field(sgd, 'besiegingFaction'), offset='hf')
    fb.op('JNotNull', reg=b.call('ent.comp.SiegeComponent.getOccupierFaction', sgd), offset='hf')
    _renegades_at(fb, b, cx, s, 'hf')  # renegade Takeover: ours to stop (Haykus 244 from Tabr)
    fb.op('JAlways', offset='h')  # other raiders: hunt's
    fb.label('hf')
    fb.op('Mov', dst=se, src=s)
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head('hb')
    fb.op('JSGte', a=j, b=b.field(bases, 'length'), offset='h')
    mb = b.cast(b.call('hl.types.ArrayObj.getDyn', bases, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=mb, offset='hb')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset='hb')
    fb.op('Mov', dst=me, src=mb)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', se, me), b=b.const('f64', HOME_RING_R), offset='hb')
    hopeless(se, 'h')
    fb.op('Mov', dst=res, src=s)
    fb.op('JAlways', offset='end')
    fb.label('hdone')
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()
