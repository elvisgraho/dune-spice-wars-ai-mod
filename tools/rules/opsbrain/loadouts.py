"""Faction loadouts, mission ownership and operation purchase scores.

Loadouts are held at peace too. Unknown factions use the default loadout; missions
added by other mods stay under vanilla control. Shared by buying and Supply Drop.
"""
from rules import bkstate as bks
from rules.budget import CF_INTEL
from rules.common import (
    B, BK_OPS, FB, OPS_W, OPS_W_STEP, RES_INTEL, SD_WANT_T, _age, _army_loop, _global_map,
    _my_armies, _state, _uid, game_rows,
)
from rules.factions.espionage import WANTS
from rules.opsbrain.designate import kit_land_target, land_level
from rules.opsbrain.kinds import GENERIC_WANTS
from rules.opsbrain.missions import _assassination, mission_present
from rules.opsbrain.postings import skip_ended_rival
from rules.world import _is_assassin


CF_SIEGE_ETA_S = 60.0  # s (2 days): under own_base_siege, only block defensive ops for Cease Fire when reachable this soon


OPS_VANILLA = ('CellSearch', 'InfiltrationCells', 'Assassination', 'MMaraudersRaid')  # + prefix CB_

BASEDEF_BUY_OPS = (
    'MCeaseFire', 'MCommunicationJamming', 'MHiddenBackdoor', 'MEMPBomb', 'MSandCloak',
    'MPoisonReserves', 'MCombatDrugs', 'MToxicVapors', 'MInterdictionZone', 'MSleeperAgents',
)


WANTS_DEFAULT = GENERIC_WANTS  # rules/opsbrain/kinds.py: the loadout of a kind no entry names


OPS_MISSIONS = tuple(r['id'] for r in game_rows('mission'))


def _ops_mission(fb, b, mid, yes):
    """Jump to `yes` when mission id `mid` (String reg) is in the vanilla data (else modded: vanilla's)."""
    for m in OPS_MISSIONS:
        fb.op('JEq', a=b.call('String.__compare', mid, fb.dyn(fb.string(m))), b=b.const('i32', 0), offset=yes)


def _build_base_mech_threat(cx):
    """True when a visible at-war hostile mechanical combat unit is within SIEGE_NEAR_R of an owned active Main Base."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('logic.state.State')], cx.t('bool'))
    b = B(fb)
    fac, state = 0, 1
    found = b.var_bool(False)
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='done')
    fb.op('JNull', reg=state, offset='done')
    bases = b.field(fac, 'mainBases')
    fb.op('JNull', reg=bases, offset='done')
    sarr = b.field(state, 'armies')
    fb.op('JNull', reg=sarr, offset='done')
    bi = b.var_i32(0)
    aj = fb.reg(cx.t('i32'))
    se = fb.reg(cx.t('ent.Entity'))
    ae = fb.reg(cx.t('ent.Entity'))
    b.loop_head('base')
    fb.op('JSGte', a=bi, b=b.field(bases, 'length'), offset='done')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', bases, bi), 'ent.Structure')
    fb.op('Incr', dst=bi)
    fb.op('JNull', reg=s, offset='base')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', s), offset='base')
    fb.op('Mov', dst=se, src=s)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', se), offset='base')
    a = _army_loop(fb, b, sarr, b.field(sarr, 'length'), aj, 'army', 'base')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='army')
    fb.op('JFalse', cond=b.call('ent.Unit.isMechanical', a), offset='army')
    ao = b.call('ent.Entity.get_owner', a)
    fb.op('JNull', reg=ao, offset='army')
    fb.op('JEq', a=ao, b=fac, offset='army')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, ao), offset='army')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', a, fac), offset='army')
    fb.op('Mov', dst=ae, src=a)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ae, se), b=b.const('f64', bks.SIEGE_NEAR_R), offset='army')
    fb.op('Bool', dst=found, value=True)
    fb.label('done')
    fb.end_try(guard)
    fb.op('Ret', ret=found)
    return fb.build()


def base_defense_flags(fb, b, cx, fac, state, *, capacity=None):
    """Read home danger once per pass. Only look for mechanical attackers during a siege."""
    u = _uid('bdf')
    siege, mech = b.var_bool(), b.var_bool()
    if capacity is not None:
        used, slots = capacity
        fb.op('JSLt', a=used, b=slots, offset=u)
    bks.own_base_siege(fb, b, cx, fac, u + 'yes')
    fb.op('JAlways', offset=u)
    fb.label(u + 'yes')
    fb.op('Bool', dst=siege, value=True)
    fb.op('Call2', dst=mech, fun=cx.emit_once('op_base_mech_threat', _build_base_mech_threat), arg0=fac, arg1=state)
    fb.label(u)
    return siege, mech


def _build_defense_op(cx):
    """Match the missions receiving the home-defense score, including EMP's target requirement."""
    fb = FB(cx, [cx.t('String'), cx.t('bool')], cx.t('bool'))
    b = B(fb)
    for mid in BASEDEF_BUY_OPS:
        fb.op('JEq', a=b.call('String.__compare', 0, fb.dyn(fb.string(mid))), b=b.const('i32', 0),
              offset='mech' if mid in ('MEMPBomb', 'MHiddenBackdoor') else 'yes')
    fb.op('Ret', ret=b.var_bool(False))
    fb.label('mech')
    fb.op('Ret', ret=1)
    fb.label('yes')
    fb.op('Ret', ret=b.var_bool(True))
    return fb.build()


def keep_defense(fb, cx, flags, mid, keep):
    """Skip an offensive spending restriction for a home-defense candidate."""
    siege, mech = flags
    done = _uid('bdk')
    fb.op('JFalse', cond=siege, offset=done)
    ok = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=ok, fun=cx.emit_once('op_defense', _build_defense_op), arg0=mid, arg1=mech)
    fb.op('JTrue', cond=ok, offset=keep)
    fb.label(done)


def _at_war(fb, b, cx, fac, state):
    """A war relation can outlive a defeated rival. Stop at the first live opponent."""
    loop, done = _uid('ww'), _uid('wwd')
    war = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=war, value=False)
    facs = b.cast(fb.get(state, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset=done)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(loop)
    fb.op('JSGte', a=k, b=b.field(facs, 'length'), offset=done)
    rival = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=rival, offset=loop)
    fb.op('JEq', a=rival, b=fac, offset=loop)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, rival), offset=loop)
    skip_ended_rival(fb, b, cx, rival, loop)
    fb.op('Bool', dst=war, value=True)
    fb.label(done)
    return war


def require_drop_recipient(fb, b, cx, fac, skip):
    """A mech-only roster cannot use a drop. Match the campaign foothold supply scan."""
    loop = _uid('sdr')
    armies, n = _my_armies(fb, b, fac, skip)
    a = _army_loop(fb, b, armies, n, fb.reg(cx.t('i32')), loop, skip)
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=loop)
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', a), offset=loop)
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset=loop)
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', a), offset=loop)
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', a), b=b.const('f64', 0), offset=loop)
    _is_assassin(fb, b, cx, a, loop)


def _require_annex_request(fb, b, cx, fac, state, skip):
    age = _age(fb, b, cx, _global_map(fb, b, cx, 'sdwant'), fac, b.field(state, 'time'), skip)
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=skip)
    fb.op('JSGt', a=age, b=b.const('f64', SD_WANT_T), offset=skip)


def _wants_for(fb, b, cx, fac, state, emit, *, in_siege=None):
    """Filter offers at purchase time. Scoring only ranks missions in the filtered map."""
    kind = b.cast(fb.get(fac, 'kind'), 'String')
    done = _uid('wf')
    fb.op('JNull', reg=kind, offset=done)
    for fk_, wants in list(WANTS.items()) + [(None, WANTS_DEFAULT)]:
        nxt = done + 'k' + str(fk_)
        if fk_ is not None:  # None: the default loadout, reached by a faction no entry matched (modded)
            fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string(fk_))), b=b.const('i32', 0),
                  offset=nxt)
        war = None
        for rank, (mid, cond) in enumerate(wants):
            skip = done + 'c' + str(fk_) + mid
            if cond in ('war', 'field_war'):
                if war is None:
                    war = _at_war(fb, b, cx, fac, state)
                fb.op('JFalse', cond=war, offset=skip)
                if cond == 'field_war' and in_siege is not None:
                    # The Ixian Core already tethers its defenders.
                    fb.op('JTrue', cond=in_siege, offset=skip)
            elif cond == 'supply':
                if in_siege is None:
                    # The campaign and Annex scores below already cover every requested drop.
                    continue
                annex, check = _uid('sda'), _uid('sdc')
                bks.plan_level_below(fb, b, cx, fac, 2, annex)
                fb.op('JAlways', offset=check)
                fb.label(annex)
                fb.op('JTrue', cond=in_siege, offset=skip)
                _require_annex_request(fb, b, cx, fac, state, skip)
                fb.label(check)
                require_drop_recipient(fb, b, cx, fac, skip)
            elif cond is not None:
                raise ValueError(f'Unknown loadout condition {cond!r} for {fk_}.{mid}')
            emit(mid, rank)
            fb.label(skip)
        fb.op('JAlways', offset=done)
        fb.label(nxt)
    fb.label(done)


def ops_scores(fb, b, cx, res, fac):
    """In the spyingMissions wrapper (sdrop-buy): a wanted op present in the score map scores OPS_W - rank x
    OPS_W_STEP (vanilla data weights are mostly 0: the pick was random among ties)."""
    state = _state(fb, b, cx)

    def emit(mid, rank):
        sk = _uid('sc')
        fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string(mid)), offset=sk)
        b.call('haxe.ds.StringMap.set', res, fb.string(mid), fb.dyn(b.const('f64', OPS_W - rank * OPS_W_STEP)))
        fb.label(sk)
    _wants_for(fb, b, cx, fac, state, emit)
    # an assassination against us is detected and no Cell Search is started or held (it is a candidate only then): the
    # slot the arbiter (slots.py) frees goes to it, strictly above every want, the campaign's Supply Drop (+2), sdwant
    # Supply Drop (+3), InfiltrationCells (+4), and Assassination (+5) (observed: data weight 40, below rank <= 3 wants)
    csk = _uid('scs')
    _assassination(fb, b, fac, csk)
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('CellSearch')), offset=csk)
    b.call('haxe.ds.StringMap.set', res, fb.string('CellSearch'), fb.dyn(b.const('f64', OPS_W + 6 * OPS_W_STEP)))
    fb.label(csk)
    # offered only in a base-kill plan (opsbuy): Defense Breaches above every want, Administrative Burden below them
    # (user: used rarely, once the enemy army is wiped)
    # a plan member at level >= 2 buys a Supply Drop before anything (the campaign drop at the strike point: no
    # member held one at go time in 3 matches)
    sdl = _uid('sdl')
    bks.plan_level_below(fb, b, cx, fac, 2, sdl)
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('MSupplyDrop')), offset=sdl)
    b.call('haxe.ds.StringMap.set', res, fb.string('MSupplyDrop'), fb.dyn(b.const('f64', OPS_W + 2 * OPS_W_STEP)))
    fb.label(sdl)
    # a racer taken as the assassination target (asnrace.py): vanilla scores its Infiltration Cells and Assassination only for a
    # Statecraft AI (data aiWeights), so another type would never pick them over a want; here the cells go first, the start
    # above everything but the assassination answer (Cell Search). Both are candidates only for the engine's own target.
    asx = _uid('asx')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(fac)), offset=asx)
    for mid, k_ in (('InfiltrationCells', 4), ('Assassination', 5)):
        sk2 = _uid('asy')
        fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string(mid)), offset=sk2)
        b.call('haxe.ds.StringMap.set', res, fb.string(mid), fb.dyn(b.const('f64', OPS_W + k_ * OPS_W_STEP)))
        fb.label(sk2)
    fb.label(asx)

    # a payable Annex that no army reaches (annex/dropwant.py stamps map `sdwant` while it drops one, a faction without the
    # Peaceful Annexation): the Supply Drop is what lifts the walk, so it goes first for SD_WANT_T (Harkonnen ranks it fifth and
    # bought Combat Drugs / Scavenger Team with its 100 Intel while Pelesek sat out of reach at Authority 500, 153731)
    sdw = _uid('sdw')
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('MSupplyDrop')), offset=sdw)
    _require_annex_request(fb, b, cx, fac, state, sdw)
    b.call('haxe.ds.StringMap.set', res, fb.string('MSupplyDrop'), fb.dyn(b.const('f64', OPS_W + 3 * OPS_W_STEP)))
    fb.label(sdw)
    for mid, sc in (('MDefenseSabotage', OPS_W + OPS_W_STEP), ('MAdministrativeBurden', 10)):
        sk = _uid('scb')
        fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string(mid)), offset=sk)
        b.call('haxe.ds.StringMap.set', res, fb.string(mid), fb.dyn(b.const('f64', sc)))
        fb.label(sk)
    # Surplus combat op offered by buying.py for factions without it in WANTS (e.g. MEMPBomb at >= 300 Intel): ensure
    # positive weight above vanilla's 0-weight ties while staying below primary faction wants.
    semp = _uid('sce')
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('MEMPBomb')), offset=semp)
    ev = b.call('haxe.ds.StringMap.get', res, fb.string('MEMPBomb'))
    fb.op('JNull', reg=ev, offset=semp + 's')
    evf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=evf, src=ev)
    fb.op('JSGt', a=evf, b=b.const('f64', 0), offset=semp)
    fb.label(semp + 's')
    b.call('haxe.ds.StringMap.set', res, fb.string('MEMPBomb'), fb.dyn(b.const('f64', OPS_W - 4 * OPS_W_STEP)))
    fb.label(semp)
    # Under active own-Main-Base siege, prioritize defensive ops above offensive/utility wants (below CellSearch/Assassination).
    # Gate MEMPBomb's siege boost on a visible mechanical threat near an owned Main Base so infantry-only sieges
    # prioritize usable ops (MInterdictionZone, MSandCloak, MCommunicationJamming, MPoisonReserves, MCombatDrugs, MToxicVapors).
    bdsc = _uid('bds')
    siege, bd_mech = base_defense_flags(fb, b, cx, fac, state)
    fb.op('JFalse', cond=siege, offset=bdsc)
    for rank, mid in enumerate(BASEDEF_BUY_OPS):
        skd = _uid('bdo')
        if mid in ('MEMPBomb', 'MHiddenBackdoor'):
            fb.op('JFalse', cond=bd_mech, offset=skd)
        fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string(mid)), offset=skd)
        sc = OPS_W + 5.5 * OPS_W_STEP if mid == 'MCeaseFire' else OPS_W + 3.5 * OPS_W_STEP - rank * 0.1
        b.call('haxe.ds.StringMap.set', res, fb.string(mid), fb.dyn(b.const('f64', sc)))
        fb.label(skd)
    fb.label(bdsc)


def emit_top_want_save(fb, b, cx, fac, state, res, dids, top, lvl2, k_ph1, in_siege, post_keep):
    """Protect the selected house's first choice only while it is actually on offer.

    Defense, victory, active-race cells and urgent Supply Drops retain priority.
    """
    u = _uid('tws')
    end = u + 'end'
    fb.op('JNull', reg=top, offset=end)
    fb.op('JTrue', cond=in_siege, offset=end)
    twm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=twm, offset=end)
    twi = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=twi, src=b.const('f64', 0))
    twj = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=twj, src=b.const('i32', 0))
    b.loop_head(u + 'q')
    fb.op('JSGte', a=twj, b=b.field(res, 'length'), offset=u + 'qd')
    elt = b.call('hl.types.ArrayObj.getDyn', res, twj)
    fb.op('Incr', dst=twj)
    fb.op('JNull', reg=elt, offset=u + 'q')
    inft = fb.get(elt, 'inf')
    fb.op('JNull', reg=inft, offset=u + 'q')
    idt = b.cast(fb.get(inft, 'id'), 'String')
    fb.op('JNull', reg=idt, offset=u + 'q')
    fb.op('JNotEq', a=b.call('String.__compare', idt, fb.dyn(top)), b=b.const('i32', 0), offset=u + 'q')
    ctq = b.call('logic.faction.MissionManager.getMissionCost', twm, inft,
                 b.cast(fb.get(elt, 'targetFaction'), 'ent.Faction'))
    fb.op('JNull', reg=ctq, offset=u + 'q')
    tqi = b.call('$HTools.getResAmount', fb.string('Intel'), ctq)
    fb.op('JSLte', a=tqi, b=b.const('f64', 0), offset=u + 'q')
    fb.op('JSLte', a=twi, b=b.const('f64', 0), offset=u + 's')
    fb.op('JSGte', a=tqi, b=twi, offset=u + 'q')
    fb.label(u + 's')
    fb.op('Mov', dst=twi, src=tqi)
    fb.op('JAlways', offset=u + 'q')
    fb.label(u + 'qd')
    fb.op('JSLte', a=twi, b=b.const('f64', 0), offset=end)
    post_keep(twi)
    tw_int = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL))
    twas = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(fac))
    tw_sd = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=tw_sd, value=False)
    fb.op('JTrue', cond=lvl2, offset=u + 'sdy')
    fb.op('JTrue', cond=k_ph1, offset=u + 'sdy')
    _require_annex_request(fb, b, cx, fac, state, u + 'sdd')
    fb.label(u + 'sdy')
    fb.op('Bool', dst=tw_sd, value=True)
    fb.label(u + 'sdd')
    twn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=twn, src=b.field(res, 'length'))
    b.loop_head(u + 'd')
    fb.op('JSLte', a=twn, b=b.const('i32', 0), offset=end)
    fb.op('Sub', dst=twn, a=twn, b=b.const('i32', 1))
    etd = b.call('hl.types.ArrayObj.getDyn', res, twn)
    fb.op('JNull', reg=etd, offset=u + 'd')
    iddt = b.cast(fb.get(etd, 'inf', 'id'), 'String')
    fb.op('JNull', reg=iddt, offset=u + 'd')
    fb.op('JEq', a=b.call('String.__compare', iddt, fb.dyn(top)), b=b.const('i32', 0), offset=u + 'd')
    for keepid in ('Assassination', 'CellSearch', 'MCeaseFire') + BK_OPS:
        fb.op('JEq', a=b.call('String.__compare', iddt, fb.dyn(fb.string(keepid))), b=b.const('i32', 0), offset=u + 'd')
    fb.op('JNull', reg=twas, offset=u + 'ic')
    fb.op('JEq', a=b.call('String.__compare', iddt, fb.dyn(fb.string('InfiltrationCells'))), b=b.const('i32', 0), offset=u + 'd')
    fb.label(u + 'ic')
    fb.op('JFalse', cond=tw_sd, offset=u + 'x')
    fb.op('JEq', a=b.call('String.__compare', iddt, fb.dyn(fb.string('MSupplyDrop'))), b=b.const('i32', 0), offset=u + 'd')
    fb.label(u + 'x')
    ctd = b.call('logic.faction.MissionManager.getMissionCost', twm, fb.get(etd, 'inf'),
                 b.cast(fb.get(etd, 'targetFaction'), 'ent.Faction'))
    fb.op('JNull', reg=ctd, offset=u + 'd')
    tci = b.call('$HTools.getResAmount', fb.string('Intel'), ctd)
    fb.op('JSLte', a=tci, b=b.const('f64', 0), offset=u + 'd')
    tleft = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=tleft, a=tw_int, b=tci)
    fb.op('JSGte', a=tleft, b=twi, offset=u + 'd')
    b.call('hl.types.ArrayObj.splice', res, twn, b.const('i32', 1))
    b.call('hl.types.ArrayObj.push', dids, fb.dyn(iddt))
    fb.op('JAlways', offset=u + 'd')
    fb.label(end)


def emit_cf_reserve(fb, b, cx, fac, res, dids, k_ph1, knm, in_siege, post_keep, land_agents_fn):
    """Atreides Cease Fire Intel reserve (CF_INTEL) when MCeaseFire is unheld and unlocked (or actively climbing at peace).

    Never freezes Intel while MCeaseFire is locked and not climbing (ILandsraad < 2 without >= 2 agents), or while
    locked under own_base_siege. Under own_base_siege when unlocked but unaffordable (> CF_SIEGE_ETA_S away), keeps
    defensive ops (BASEDEF_BUY_OPS, MGearSabotage, MSupplyDrop) buyable instead of dropping all candidates to [].
    """
    u = _uid('cfr')
    end = u + 'end'
    cfk = b.cast(fb.get(fac, 'kind'), 'String')
    fb.op('JNull', reg=cfk, offset=end)
    fb.op('JNotEq', a=b.call('String.__compare', cfk, fb.dyn(fb.string('Atreides'))), b=b.const('i32', 0), offset=end)
    cmm = b.call('ent.Faction.get_missionManager', fac)
    fb.op('JNull', reg=cmm, offset=end)
    mission_present(fb, b, cx, cmm, 'MCeaseFire', end)
    ll = land_level(fb, b, cx, fac)
    need = kit_land_target(fb, b, cx, fac)
    fb.op('JSGte', a=ll, b=need, offset=u + 'go')
    fb.op('JTrue', cond=in_siege, offset=end)
    fb.op('JSLt', a=ll, b=b.const('i32', 1), offset=end)
    fb.op('JSLt', a=land_agents_fn(), b=need, offset=end)
    fb.label(u + 'go')
    cf_int = b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL))
    post_keep(b.const('f64', CF_INTEL))
    cgk = b.call('haxe.ds.ObjectMap.get', knm, fb.dyn(fac))
    fb.op('JNotNull', reg=cgk, offset=u + 'np')
    cgp = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=cgp, a=b.const('f64', CF_INTEL), b=cf_int)
    fb.op('JSLte', a=cgp, b=b.const('f64', 0), offset=u + 'np')
    b.call('haxe.ds.ObjectMap.set', knm, fb.dyn(fac), fb.dyn(cgp))
    fb.label(u + 'np')
    # Under own_base_siege, allow defensive ops if Cease Fire is not reachable within CF_SIEGE_ETA_S.
    def_free = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=def_free, value=False)
    fb.op('JFalse', cond=in_siege, offset=u + 'df')
    fb.op('JSGte', a=cf_int, b=b.const('f64', CF_INTEL), offset=u + 'df')
    cf_ip = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_INTEL))
    fb.op('JSLte', a=cf_ip, b=b.const('f64', 0), offset=u + 'dy')
    cf_proj = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=cf_proj, a=cf_ip, b=b.const('f64', CF_SIEGE_ETA_S / bks.KIT_DAY_S))
    fb.op('Add', dst=cf_proj, a=cf_int, b=cf_proj)
    fb.op('JSGte', a=cf_proj, b=b.const('f64', CF_INTEL), offset=u + 'df')
    fb.label(u + 'dy')
    fb.op('Bool', dst=def_free, value=True)
    fb.label(u + 'df')
    cn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cn, src=b.field(res, 'length'))
    b.loop_head(u + 'd')
    fb.op('JSLte', a=cn, b=b.const('i32', 0), offset=end)
    fb.op('Sub', dst=cn, a=cn, b=b.const('i32', 1))
    ecd = b.call('hl.types.ArrayObj.getDyn', res, cn)
    fb.op('JNull', reg=ecd, offset=u + 'd')
    idc = b.cast(fb.get(ecd, 'inf', 'id'), 'String')
    fb.op('JNull', reg=idc, offset=u + 'd')
    for keepid in ('MCeaseFire', 'CellSearch') + BK_OPS:
        fb.op('JEq', a=b.call('String.__compare', idc, fb.dyn(fb.string(keepid))), b=b.const('i32', 0), offset=u + 'd')
    fb.op('JFalse', cond=def_free, offset=u + 'ndf')
    for keepid in BASEDEF_BUY_OPS + ('MGearSabotage', 'MSupplyDrop'):
        fb.op('JEq', a=b.call('String.__compare', idc, fb.dyn(fb.string(keepid))), b=b.const('i32', 0), offset=u + 'd')
    fb.label(u + 'ndf')
    for keepid in ('Assassination', 'InfiltrationCells'):
        nk = _uid('crk')
        fb.op('JNotEq', a=b.call('String.__compare', idc, fb.dyn(fb.string(keepid))), b=b.const('i32', 0), offset=nk)
        fb.op('JTrue', cond=in_siege, offset=u + 'x')
        fb.op('JAlways', offset=u + 'd')
        fb.label(nk)
    fb.op('JNotEq', a=b.call('String.__compare', idc, fb.dyn(fb.string('MSupplyDrop'))), b=b.const('i32', 0),
          offset=u + 'x')
    fb.op('JTrue', cond=k_ph1, offset=u + 'd')
    bks.plan_level_below(fb, b, cx, fac, 2, u + 'x')
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'x')
    ckc = b.call('logic.faction.MissionManager.getMissionCost', cmm, fb.get(ecd, 'inf'),
                 b.cast(fb.get(ecd, 'targetFaction'), 'ent.Faction'))
    fb.op('JNull', reg=ckc, offset=u + 'd')
    kcc = b.call('$HTools.getResAmount', fb.string('Intel'), ckc)
    fb.op('JSLte', a=kcc, b=b.const('f64', 0), offset=u + 'd')
    kl2 = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=kl2, a=cf_int, b=kcc)
    fb.op('JSGte', a=kl2, b=b.const('f64', CF_INTEL), offset=u + 'd')
    b.call('hl.types.ArrayObj.splice', res, cn, b.const('i32', 1))
    b.call('hl.types.ArrayObj.push', dids, fb.dyn(idc))
    fb.op('JAlways', offset=u + 'd')
    fb.label(end)
