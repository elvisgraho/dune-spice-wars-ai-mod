"""Faction loadouts, mission ownership and operation purchase scores.

Loadouts are held at peace too. Unknown factions use the default loadout; missions
added by other mods stay under vanilla control. Shared by buying and Supply Drop.
"""
from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403
from rules.opsbrain.kinds import GENERIC_WANTS
from rules.opsbrain.slots import _assassination


WANTS = {
    'Atreides': [('MCeaseFire', None), ('MSupplyDrop', None), ('MScavengerTeam', None), ('MDecoyThumper', None),
                 ('MGearSabotage', None)],
    'Harkonnen': [('MSleeperAgents', None), ('MCombatDrugs', None), ('MScavengerTeam', None), ('MDecoyThumper', None),
                  ('MSupplyDrop', None), ('MGearSabotage', None), ('MToxicVapors', None)],
    'Smugglers': [('MSmugglingOperation', None), ('MSupplyDrop', None), ('MCommunicationJamming', None),
                  ('MScavengerTeam', None), ('MPoisonReserves', None), ('MGearSabotage', None)],
    'Fremen': [('MDecoyThumper', None), ('MSandCloak', None), ('MSupplyDrop', None), ('MAwakePeople', None),
               ('MGearSabotage', None)],
    'Corrino': [('MSupplyDrop', None), ('MGearSabotage', None), ('MInterdictionZone', None), ('MEMPBomb', 'war'),
                ('MScavengerTeam', None)],
    'Ecaz': [('MSupplyDrop', None), ('MScavengerTeam', None), ('MGearSabotage', None), ('MEMPBomb', 'war')],
    'Vernius': [('MSupplyDrop', None), ('MScavengerTeam', None), ('MGearSabotage', None), ('MEMPBomb', 'war')],
}


OPS_VANILLA = ('CellSearch', 'InfiltrationCells', 'Assassination', 'MMaraudersRaid')  # + prefix CB_


WAR3 = ('Atreides', 'Harkonnen', 'Fremen')


WANTS_DEFAULT = GENERIC_WANTS  # rules/opsbrain/kinds.py: the loadout of a kind no entry names


OPS_MISSIONS = tuple(r['id'] for r in game_rows('mission'))


def _ops_mission(fb, b, mid, yes):
    """Jump to `yes` when mission id `mid` (String reg) is in the vanilla data (else modded: vanilla's)."""
    for m in OPS_MISSIONS:
        fb.op('JEq', a=b.call('String.__compare', mid, fb.dyn(fb.string(m))), b=b.const('i32', 0), offset=yes)


def _wants_for(fb, b, cx, fac, state, emit):
    """For the faction's kind, call emit(mid) inside the code path where that want's condition holds."""
    kind = b.cast(fb.get(fac, 'kind'), 'String')
    done = _uid('wf')
    facs = b.cast(fb.get(state, 'factions', 'array'), 'hl.types.ArrayObj')
    war, war3 = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=war, value=False)
    fb.op('Bool', dst=war3, value=False)
    fb.op('JNull', reg=facs, offset=done + 'wd')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(done + 'w')
    fb.op('JSGte', a=k, b=b.field(facs, 'length'), offset=done + 'wd')
    f = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=f, offset=done + 'w')
    fb.op('JEq', a=f, b=fac, offset=done + 'w')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, f), offset=done + 'w')
    fb.op('Bool', dst=war, value=True)
    fk = b.cast(fb.get(f, 'kind'), 'String')
    for w3 in WAR3:
        fb.op('JNotEq', a=b.call('String.__compare', fk, fb.dyn(fb.string(w3))), b=b.const('i32', 0),
              offset=done + 'n' + w3)
        fb.op('Bool', dst=war3, value=True)
        fb.label(done + 'n' + w3)
    fb.op('JAlways', offset=done + 'w')
    fb.label(done + 'wd')
    fb.op('JNull', reg=kind, offset=done)
    for fk_, wants in list(WANTS.items()) + [(None, WANTS_DEFAULT)]:
        nxt = done + 'k' + str(fk_)
        if fk_ is not None:  # None: the default loadout, reached by a faction no entry matched (modded)
            fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string(fk_))), b=b.const('i32', 0),
                  offset=nxt)
        for rank, (mid, cond) in enumerate(wants):
            skip = done + 'c' + str(fk_) + mid
            if cond == 'war':
                fb.op('JFalse', cond=war, offset=skip)
            elif cond == 'war3':
                fb.op('JFalse', cond=war3, offset=skip)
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
    wv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sdwant'), fb.dyn(fac))
    fb.op('JNull', reg=wv, offset=sdw)
    wq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=wq, src=wv)
    fb.op('Sub', dst=wq, a=b.field(state, 'time'), b=wq)
    fb.op('JSGt', a=wq, b=b.const('f64', SD_WANT_T), offset=sdw)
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
