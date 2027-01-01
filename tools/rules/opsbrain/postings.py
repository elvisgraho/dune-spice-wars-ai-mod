"""Preserve productive rival assignments across Spying's two automatic reshuffles.

The periodic reroll unassigns everyone. The per-tick target sweep then tries to
move every other rival's agent and unassigns them on failure. Only those two
call sites yield here. Slot loss, capture, explicit transfers and human orders
remain engine-owned.
"""
from rules.common import B, FB
from rules.opsbrain.missions import _assassination
from rules.vgate import gate_site


def skip_ended_rival(fb, b, cx, rival, skip):
    ended = cx.fn('ent.Faction.hasGameEnded')
    opt = fb.reg(cx.code.types[ended.type.value].definition.args[1].value)
    fb.op('Null', dst=opt)
    fb.op('JTrue', cond=b.call('ent.Faction.hasGameEnded', rival, opt), offset=skip)


def _guard_post(cx, new_ids, caller, method):
    original = cx.fn('logic.faction.Agent.' + method)
    sites = [op for op in cx.fn('logic.ai.Spying.' + caller).ops
             if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == original.findex.value]
    if len(sites) != 1:
        raise ValueError(f'{caller}: expected one Agent.{method} call, found {len(sites)}')

    ft = cx.code.types[original.type.value].definition
    fb = FB(cx, [a.value for a in ft.args], ft.ret.value, fun_type=original.type.value)
    b = B(fb)
    result = fb.reg(ft.ret.value)
    keep = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=keep, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='done')
    rival = b.call('logic.faction.Agent.getAssignedFaction', 0)
    fb.op('JNull', reg=rival, offset='done')
    fac = b.call('logic.faction.Agent.get_factionOwner', 0)
    fb.op('JNull', reg=fac, offset='done')
    fb.op('JFalse', cond=b.field(fac, 'isAI'), offset='done')
    fb.op('JEq', a=fac, b=rival, offset='done')
    skip_ended_rival(fb, b, cx, rival, 'done')
    if method == 'assign':
        # A detected assassination needs the defensive reroll to fill Counter-Intel.
        _assassination(fb, b, fac, 'keep')
        fb.op('JAlways', offset='done')
        fb.label('keep')
    fb.op('Bool', dst=keep, value=True)
    fb.label('done')
    fb.end_try(guard)
    fb.op('JFalse', cond=keep, offset='vanilla')
    if method == 'assign':
        # rerollAgentAssignments ignores the return value. No assignment took place.
        names = [c.name.resolve(cx.code) for c in cx.code.types[ft.ret.value].definition.constructs]
        fb.op('MakeEnum', dst=result, construct=names.index('Invalid'), args=[])
    else:
        fb.op('Bool', dst=result, value=False)
    fb.op('Ret', ret=result)
    fb.label('vanilla')
    fb.op('CallN', dst=result, fun=original.findex.value, args=list(range(len(ft.args))))
    fb.op('Ret', ret=result)
    wrapper = fb.build()
    new_ids.add(wrapper)
    gate_site(cx, sites[0], wrapper, new_ids, 0, ('owner',))


def build_post_guards(cx, new_ids):
    _guard_post(cx, new_ids, 'rerollAgentAssignments', 'assign')
    _guard_post(cx, new_ids, 'checkAgentAssignments', 'isAssignedOnFaction')
    return 2
