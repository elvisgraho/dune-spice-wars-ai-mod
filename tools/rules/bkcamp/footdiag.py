"""Village assault diagnostics for siege state, reinforcement decisions and coalition reports."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.bkcamp.shared import *  # noqa: F401,F403


def _sample_village(fb, b, cx, fac, village, flag, name, done):
    """Keep separate 30-second samples for each side of the decision, per faction and village."""
    other, log = _uid('sample_other'), _uid('sample_log')
    fb.op('JFalse', cond=flag, offset=other)
    _fac_throttle(fb, b, cx, name + '_yes', fac, village, 30, done)
    fb.op('JAlways', offset=log)
    fb.label(other)
    _fac_throttle(fb, b, cx, name + '_no', fac, village, 30, done)
    fb.label(log)


def emit_pack_decision(fb, b, cx, helpers, fac, objective, village, advance, why, local, ready, enroute,
                       seen, posted, threat, tested, need):
    """Log the actual comparison, including the support sources before deduplication."""
    done = _uid('pack_logged')
    _sample_village(fb, b, cx, fac, village, advance, 'bcpack', done)
    _log_ev(fb, b, cx, helpers, 'bcamp', [
        ('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'pack'),
        ('tf', bks.tgt_kind(fb, b, cx, objective)), ('tgt', village), ('advance', advance), ('why', why),
        ('local', local), ('ready', ready), ('enroute', enroute), ('seen', seen), ('posted', posted),
        ('H', threat), ('tested', tested), ('need', need)])
    fb.label(done)


def emit_strike_post(fb, b, cx, helpers, fac, village, go, arrived, sent, arr_power, sent_power, held):
    """Use the exact contributors and totals written to VS_ARR and VS_SENT, including zero posts."""
    done = _uid('post_logged')
    _sample_village(fb, b, cx, fac, village, go, 'bcvspost', done)
    _log_ev(fb, b, cx, helpers, 'bcamp', [
        ('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'vspost'),
        ('tf', bks.tgt_kind(fb, b, cx, village)), ('tgt', village), ('go', go),
        ('narr', fb.dyn(arrived)), ('arr', arr_power), ('nsent', fb.dyn(sent)), ('sent', sent_power),
        ('held', fb.dyn(b.field(held, 'length')))])
    fb.label(done)


def emit_footsg(fb, b, cx, helpers, fac, ffv, be, my, mlen, via):
    """Emits the row; jumps to the muster's `ff_d` when the capture village is null or has no siege."""
    # `footsg` (diagnostic, same cadence): the capture's siege as the engine holds it, and what our armies near the village do. Smugglers'
    # 10 armies stood 7-9 from Za-iel for 365 s (killplan 161849 g1090-1455: ArmySiege re-sent every pass, idle each time, no fight, no
    # occupation) and the village life never showed; `vl` village life, `oc` occupied, `bs` its besieger, `n` our armies within BC_DR_AT,
    # `ni` of them without an action, `nf` fighting; `dd` village isDead, `nt` isNeutralised (life 0 and no militia), `us` isUnderSiege,
    # `ba` canBeAttacked(us): the engine's ArmySiege ends at once (idle) on a dead / unattackable / occupied target (REVERSING `ArmySiege ends`).
    # `su` / `sm` (aligned with n: supply / max supply of each of those armies, what the stack arrives with) and `via` (BC_VIL_ARR, what the
    # muster's village gate `_village_leg` judged the walk against, priced at SUP_U 0.35; the engine's own price runs ~0.75 per unit, killplan
    # 153731): the next match decides from them whether that price sends stacks in short
    fb.op('JNull', reg=ffv, offset='ff_d')
    sgs = b.field(b.cast(fb.dyn(ffv), 'ent.Structure'), 'siege')
    fb.op('JNull', reg=sgs, offset='ff_d')
    sgo = fb.reg(cx.t('bool'))
    fb.op('Mov', dst=sgo, src=b.call('ent.comp.SiegeComponent.isOccupied', sgs))
    sgb = fb.reg(cx.t('String'))
    fb.op('Mov', dst=sgb, src=fb.string('-'))
    sgf = b.field(sgs, 'besiegingFaction')
    fb.op('JNull', reg=sgf, offset='sg_bd')
    fb.op('Mov', dst=sgb, src=fb.get(sgf, 'kind'))
    fb.label('sg_bd')
    sgn, sgi, sgx = (fb.reg(cx.t('i32')) for _ in range(3))
    for r_ in (sgn, sgi, sgx):
        fb.op('Mov', dst=r_, src=b.const('i32', 0))
    sgj = fb.reg(cx.t('i32'))
    sgu, sgm = _new_array(fb, b, cx), _new_array(fb, b, cx)
    sga = _army_loop(fb, b, my, mlen, sgj, 'sgl', 'sgld')
    fb.op('JNotNull', reg=b.field(sga, 'harvestComponent'), offset='sgl')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', sga, ffv), b=b.const('f64', BC_DR_AT), offset='sgl')
    fb.op('Incr', dst=sgn)
    b.call('hl.types.ArrayObj.push', sgu, fb.dyn(b.call('ent.Army.get_supply', sga)))
    b.call('hl.types.ArrayObj.push', sgm, fb.dyn(b.call('ent.Army.get_maxSupply', sga)))
    fb.op('JNotNull', reg=b.call('ent.Entity.getActionDesc', sga), offset='sg_f')
    fb.op('Incr', dst=sgi)
    fb.label('sg_f')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', sga), offset='sgl')
    fb.op('Incr', dst=sgx)
    fb.op('JAlways', offset='sgl')
    fb.label('sgld')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footsg'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ffv),
                                          ('vl%', b.call('ent.Entity.get_lifeRatio', ffv)), ('oc', sgo), ('bs', sgb), ('n', fb.dyn(sgn)),
                                          ('ni', fb.dyn(sgi)), ('nf', fb.dyn(sgx)), ('dd', b.call('ent.Entity.isDead', ffv)),
                                          ('nt', b.call('ent.Structure.isNeutralised', b.cast(fb.dyn(ffv), 'ent.Structure'))),
                                          ('us', b.field(sgs, 'isUnderSiege')), ('ba', b.call('ent.Entity.canBeAttacked', ffv, fac)),
                                          ('su', sgu), ('sm', sgm), ('via', b.const('f64', via))])
