"""Target-specific assassination forecast shared by selection and operation purchases.

The dataclasses group HashLink registers at patch time. Gather production and
difficulty once per decision, quote each rival separately, and do only arithmetic
inside the tactical purchase loop.
"""
import math
from dataclasses import dataclass

from rules import bkstate as bks
from rules.common import RES_INTEL, RES_SOLARI, _army_loop, _has_trait, _my_armies, _uid, game_rows
from rules.factions.vernius.agents import mission_staffing
from rules.game_data import const_index
from rules.opsbrain.missions import jump_if_paid


def _const(cid):
    return next(r['value'] for r in game_rows('constant') if r['id'] == cid)


_ASN = next(r for r in game_rows('mission') if r['id'] == 'Assassination')
_CELLS = next(r for r in game_rows('mission') if r['id'] == 'InfiltrationCells')
_FAC = next(r for r in game_rows('infiltration') if r['id'] == 'IFaction')
ASN_FAC_AGENTS = next(q['level'] for q in _ASN['requiredLevels'] if q['category'] == 'IFaction')
ASN_OTHER_CATS = tuple((q['category'], q['level']) for q in _ASN['requiredLevels'] if q['category'] != 'IFaction')
ASN_START_INTEL = sum(q['qty'] for q in _ASN['cost'] if q['res'] == 'Intel')    # paid when the Assassination mission is bought
ASN_START_SOLARI = sum(q['qty'] for q in _ASN['cost'] if q['res'] == 'Solari')  # paid when the Assassination mission is bought
ASN_CELLS_INTEL = sum(q['qty'] for q in _CELLS['cost'] if q['res'] == 'Intel')  # paid when the InfiltrationCells mission is bought
INTEL_PER_AGENT = next(q['qty'] for q in _FAC['productionPerAgent'] if q['res'] == 'Intel')  # per day
# `SpyManager.getAssassinationSpeedProgress` = days x Const.valueCache[490] (Assassination_Progress_Per_Agent, 1) x the agents on the
# target x `assassination.factor`; `updateAssassinationFactor` multiplies the factor each tick by exp(Assassination_Progress_Per_CounterAgent
# (-0.065) x the target's counter-intel agents x days): the exposure time per counter-intel agent (the engine's own
# `getAssassinationEstimatedTime` reads the same). It is not a cap: an assassin sent into one of the target's villages
# (`OnAssassinSentEnemyVillage`) calls `resetFactorAssassination` (factor 1), which vanilla's `checkAssassins` does whenever
# the factor is under AI_Assassination_Factor_SendAssassin (needs one of our cells in the target's zones; alert
# "AssassinationFactorReset": the defender must find and remove the remaining cells). The cap is valueCache[492]
# (Assassination_Score_Required, 50); the index of a constant is its row index in the data. Over a decay cycle from 1 to
# the resend threshold t the mean factor is (1 - t) / ln(1 / t), whatever the counter-intel count (unseen: NbAgents is only
# the total); the lowest threshold of the table (Easy) is the slowest case.
_THRS = sorted({v['val'] for r in game_rows('constant') if r['id'] == 'AI_Assassination_Factor_SendAssassin' for v in r['values']})


def _run_days(thr):
    """Days of a run at the resend threshold `thr`: the cap / (per-agent rate x agents x the mean factor of a decay cycle)."""
    return _const('Assassination_Score_Required') / (_const('Assassination_Progress_Per_Agent') * ASN_FAC_AGENTS
                                                      * ((1 - thr) / math.log(1 / thr)))


ASN_RUN_D = _run_days(_THRS[0])   # the slowest case, used only when the live difficulty cannot be read
ASN_RATE_K = ASN_FAC_AGENTS * _const('Assassination_Progress_Per_Agent') / _const('Assassination_Score_Required')   # share of the cap per day at factor 1, 3 agents
ASN_LEAD_D = 10    # days: immediate reroll on pick + cells placed + agent-kick into newly opened IFaction slots + assassin walk
ASN_SOL_RATE_MIN = 25.0  # Allow for short spice-tax or harvester-recall dips.


def other_requirements(fb, b, cx, fac):
    """Group identical levels so the councillor check runs once for all level-one prerequisites."""
    levels = {}
    for _, level in ASN_OTHER_CATS:
        if level not in levels:
            levels[level] = mission_staffing(fb, b, cx, fac, b.const('i32', level), keep_producer=False)
    return [(cat, levels[level]) for cat, level in ASN_OTHER_CATS]


@dataclass(frozen=True)
class Setup:
    mm: int
    spm: int
    staff: int


@dataclass(frozen=True)
class Forecast(Setup):
    duration: int
    wait: int
    intel: int
    solari: int
    intel_rate: int
    solari_rate: int


@dataclass(frozen=True)
class TargetBudget:
    slots: int
    paid: int
    intel: int
    solari: int


def emit_deescalation_active(fb, b, cx, st, active_lbl):
    """Jump to `active_lbl` when Landsraad resolution `Deescalation` passed `yes` in the last closed council
    (`LandsraadManager.getLastCouncilResolutions`, which cancels active assassinations and blocks launching new
    `Assassination` ops for the 20-day / 600 s cycle); else fall through."""
    u = _uid('deac')
    done = u + 'd'
    fb.op('JNull', reg=st, offset=done)
    lm = b.field(st, 'landsraad')
    fb.op('JNull', reg=lm, offset=done)
    lr = b.call('logic.state.LandsraadManager.getLastCouncilResolutions', lm)
    fb.op('JNull', reg=lr, offset=done)
    nr = b.field(lr, 'length')
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    mb = cx.code.types[cx.t('EResolutionChoice')].definition
    si = [k.name.resolve(cx.code) for k in mb.constructs].index('RCSupport')
    j, wi = fb.reg(i32), fb.reg(i32)
    tb = fb.reg(mb.constructs[si].params[0].value)
    r = fb.reg(cx.t('logic.state.CouncilResolution'))
    fb.op('Mov', dst=j, src=zi)
    b.loop_head(u)
    fb.op('JSGte', a=j, b=nr, offset=done)
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', lr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset=u)
    kd = fb.get(r, 'kind')
    fb.op('JNull', reg=kd, offset=u)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(kd, 'String'), fb.dyn(fb.string('Deescalation'))),
          b=zi, offset=u)
    cva = b.cast(fb.get(r, 'compiledVotes', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=cva, offset=u)
    fb.op('JSLte', a=b.field(cva, 'length'), b=zi, offset=u)
    e0 = b.call('hl.types.ArrayObj.getDyn', cva, zi)
    fb.op('JNull', reg=e0, offset=u)
    fb.op('JSLte', a=b.call('$HResolutions.getVoteTotal', e0), b=zi, offset=u)
    ch = fb.get(e0, 'choice')
    fb.op('JNull', reg=ch, offset=u)
    ec = b.cast(ch, 'EResolutionChoice')
    fb.op('EnumIndex', dst=wi, value=ec)
    fb.op('JNotEq', a=wi, b=b.const('i32', si), offset=u)
    fb.op('EnumField', dst=tb, value=ec, construct=si, field=0)
    fb.op('JTrue', cond=tb, offset=active_lbl)
    fb.op('JAlways', offset=u)
    fb.label(done)


def _run_days_reg(fb, b, cx, f, staff):
    run = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=run, src=b.const('f64', ASN_RUN_D))
    d = _uid('anr')
    c = fb.reg(cx.t('$Const'))
    fb.op('GetGlobal', dst=c, **{'global': cx.global_of('$Const')})
    cache = b.field(c, 'fValuesCache')
    fb.op('JNull', reg=cache, offset=d)
    row = b.cast(b.call('hl.types.ArrayObj.getDyn', cache, b.const('i32', const_index('AI_Assassination_Factor_SendAssassin'))),
                 'hl.types.ArrayBytes_Float')
    fb.op('JNull', reg=row, offset=d)
    v = b.call('hl.types.ArrayBytes_Float.getDyn', row, b.call('ent.Faction.get_aiDifficulty', f))
    fb.op('JNull', reg=v, offset=d)
    t = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=t, src=v)
    for k, thr in enumerate(_THRS):
        if k < len(_THRS) - 1:
            nx = _uid('anrn')
            fb.op('JSGte', a=t, b=b.const('f64', (thr + _THRS[k + 1]) / 2), offset=nx)
            fb.op('Mov', dst=run, src=b.const('f64', _run_days(thr)))
            fb.op('JAlways', offset=d)
            fb.label(nx)
        else:
            fb.op('Mov', dst=run, src=b.const('f64', _run_days(thr)))
    fb.label(d)
    count = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=count, src=staff)
    fb.op('Mul', dst=run, a=run, b=b.const('f64', ASN_FAC_AGENTS))
    fb.op('SDiv', dst=run, a=run, b=count)
    fb.op('Add', dst=run, a=run, b=b.const('f64', ASN_LEAD_D))
    return run


def _council_wait(fb, b, cx, de_st):
    wait = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=wait, src=b.const('f64', 0))
    de_act, de_dn = _uid('andec'), _uid('anded')
    emit_deescalation_active(fb, b, cx, de_st, de_act)
    fb.op('JAlways', offset=de_dn)
    fb.label(de_act)
    de_lm = b.field(de_st, 'landsraad')
    fb.op('JNull', reg=de_lm, offset=de_dn)
    fb.op('JTrue', cond=b.call('logic.state.LandsraadManager.isInCouncil', de_lm), offset=de_dn)
    de_rem = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=de_rem, a=b.call('logic.state.LandsraadManager.getRemainingStateTime', de_lm),
          b=b.const('f64', bks.DAY))
    fb.op('JSLte', a=de_rem, b=wait, offset=de_dn)
    fb.op('Mov', dst=wait, src=de_rem)
    fb.label(de_dn)
    return wait


def setup(fb, b, cx, fac):
    """Inputs for pricing the remaining operations without computing a deadline."""
    return Setup(
        b.call('ent.Faction.get_missionManager', fac), b.call('ent.Faction.get_spyManager', fac),
        mission_staffing(fb, b, cx, fac, b.const('i32', ASN_FAC_AGENTS)),
    )


def forecast(fb, b, cx, fac, state):
    base = setup(fb, b, cx, fac)
    staff = base.staff
    income = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=income, src=staff)
    fb.op('Mul', dst=income, a=income, b=b.const('f64', INTEL_PER_AGENT))

    def rate(res, floor):
        value = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', res))
        done = _uid('anrate')
        fb.op('JSGte', a=value, b=floor, offset=done)
        fb.op('Mov', dst=value, src=floor)
        fb.label(done)
        return value

    return Forecast(
        base.mm, base.spm, staff,
        _run_days_reg(fb, b, cx, fac, staff), _council_wait(fb, b, cx, state),
        b.call('ent.Faction.getResource', fac, b.const('i32', RES_INTEL)),
        b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)),
        rate(RES_INTEL, income), rate(RES_SOLARI, b.const('f64', ASN_SOL_RATE_MIN)),
    )


def _quote(fb, b, cx, mm, target, mid, base_intel, base_sol):
    """Ask the engine even when the offer is locked. Fall back to the data price."""
    intel, sol = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=intel, src=b.const('f64', base_intel))
    fb.op('Mov', dst=sol, src=b.const('f64', base_sol))
    u = _uid('aq')
    fb.op('JNull', reg=mm, offset=u)
    name = fb.string(mid)
    data = fb.reg(cx.t('$Data'))
    fb.op('GetGlobal', dst=data, **{'global': cx.global_of('$Data')})
    inf = b.call('haxe.ds.StringMap.get', b.field(b.field(data, 'mission'), 'byId'), name)
    fb.op('JNull', reg=inf, offset=u)
    quote = b.call('logic.faction.MissionManager.getMissionCost', mm, inf, target)
    fb.op('JNull', reg=quote, offset=u)
    for dst, res in ((intel, 'Intel'), (sol, 'Solari')):
        fb.op('Mov', dst=dst, src=b.call('$HTools.getResAmount', fb.string(res), quote))
    fb.label(u)
    return intel, sol


_ASSASSIN = next(r for r in game_rows('unit') if r['id'] == 'Assassin')
_RECRUIT_INTEL = sum(c['qty'] for c in _ASSASSIN['costs']['recruit'] if c['res'] == 'Intel')
_NEGOTIATION = next(r for r in game_rows('development') if r['id'] == 'NegotiationTactics')
_DISCOUNT = next(a['val'] for a in _NEGOTIATION['attributes']
                 if a['ref'] == 'TUnit_ImportCost_MRatio' and a['target'].get('unit') == 'Assassin')


def recruit_intel(fb, b, cx, fac, skip):
    """Intel for one missing Assassin. Skip if locked, already living (even in transit), or queued."""
    u = _uid('arec')
    dev = b.call('ent.Faction.get_developments', fac)
    fb.op('JNull', reg=dev, offset=skip)
    fb.op('JTrue', cond=b.call('logic.faction.Developments.has', dev, fb.string('SpyingLogistic')), offset=u + 'army')
    fb.op('JFalse', cond=b.call('logic.faction.Developments.has', dev, fb.string('PhysicalWiring')), offset=skip)
    fb.label(u + 'army')
    arr, length = _my_armies(fb, b, fac, u + 'queue')
    army = _army_loop(fb, b, arr, length, fb.reg(cx.t('i32')), u, u + 'queue', transported=True)
    _has_trait(fb, b, cx, army, 'Assassin_Trait', skip)
    fb.op('JAlways', offset=u)
    fb.label(u + 'queue')
    mb = b.call('ent.Faction.get_mainBase', fac)
    fb.op('JNull', reg=mb, offset=skip)
    queued = b.call('ent.Structure.getRecruiting', mb, fb.string('Assassin'))
    fb.op('JNull', reg=queued, offset=u + 'price')
    fb.op('JSGt', a=b.field(queued, 'length'), b=b.const('i32', 0), offset=skip)
    fb.label(u + 'price')
    price = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=price, src=b.const('f64', _RECRUIT_INTEL))
    fb.op('JFalse', cond=b.call('logic.faction.Developments.has', dev, fb.string('NegotiationTactics')), offset=u + 'done')
    fb.op('Mov', dst=price, src=b.const('f64', _RECRUIT_INTEL * _DISCOUNT))
    fb.label(u + 'done')
    return price


def launch_quote(fb, b, cx, mm, target):
    return _quote(fb, b, cx, mm, target, 'Assassination', ASN_START_INTEL, ASN_START_SOLARI)


def target_budget(fb, b, cx, plan, target, cells):
    assignment = b.call('$HSpying.getAssignmentFromInfiltration', fb.string('IFaction'), target)
    slots = b.call('logic.faction.SpyManager.getNbSlots', plan.spm, assignment)
    paid = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=paid, value=False)
    u = _uid('abud')
    jump_if_paid(fb, b, plan.mm, target, 'Assassination', u + 'paid')
    intel, sol = launch_quote(fb, b, cx, plan.mm, target)
    # Live slots already include planted cells and other bonuses. We still need
    # a village for the assassin even when the slots alone cover staffing.
    missing = fb.reg(cx.t('i32'))
    fb.op('Sub', dst=missing, a=plan.staff, b=slots)
    fb.op('JSGt', a=missing, b=b.const('i32', 0), offset=u + 'c')
    fb.op('JSGt', a=cells, b=b.const('i32', 0), offset=u)
    fb.op('Mov', dst=missing, src=b.const('i32', 1))
    fb.label(u + 'c')
    jump_if_paid(fb, b, plan.mm, target, 'InfiltrationCells', u + 'credit')
    fb.op('JAlways', offset=u + 'quote')
    fb.label(u + 'credit')
    fb.op('Decr', dst=missing)
    fb.op('JSLte', a=missing, b=b.const('i32', 0), offset=u)
    fb.label(u + 'quote')
    ci, cs = _quote(fb, b, cx, plan.mm, target, 'InfiltrationCells', ASN_CELLS_INTEL, 0)
    count = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=count, src=missing)
    for cost, unit in ((intel, ci), (sol, cs)):
        fb.op('Mul', dst=unit, a=unit, b=count)
        fb.op('Add', dst=cost, a=cost, b=unit)
    fb.op('JAlways', offset=u)
    fb.label(u + 'paid')
    fb.op('Bool', dst=paid, value=True)
    fb.op('Mov', dst=intel, src=b.const('f64', 0))
    fb.op('Mov', dst=sol, src=b.const('f64', 0))
    fb.label(u)
    return TargetBudget(slots, paid, intel, sol)


def emit_need(fb, b, cx, plan, budget, need, extra_intel=None, extra_solari=None):
    """Saving both resources and waiting for Deescalation happen concurrently."""
    fb.op('Mov', dst=need, src=plan.wait)
    gap = fb.reg(cx.t('f64'))
    for cost, stock, rate, extra in (
        (budget.intel, plan.intel, plan.intel_rate, extra_intel),
        (budget.solari, plan.solari, plan.solari_rate, extra_solari),
    ):
        ok = _uid('ang')
        fb.op('Sub', dst=gap, a=cost, b=stock)
        if extra is not None:
            fb.op('Add', dst=gap, a=gap, b=extra)
        fb.op('SDiv', dst=gap, a=gap, b=rate)
        fb.op('JSLte', a=gap, b=need, offset=ok)
        fb.op('Mov', dst=need, src=gap)
        fb.label(ok)
    fb.op('Add', dst=need, a=need, b=plan.duration)
