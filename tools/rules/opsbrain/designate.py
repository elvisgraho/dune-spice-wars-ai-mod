"""The one coalition member that prepares the base-kill kit (Landsraad 2 agents, Defense Breaches / Administrative
Burden purchases), chosen from public facts only.

A member's plan level, held operations and agent levels are its own private state (AI-POLICY: a rival's plan is never
read). So "never stacked" is decided by a rule every member evaluates the same way from what any player sees: of the
factions publicly at war with the leader, the first in the state's faction order prepares it. Each member checks only
itself against that list, so the members agree without reading one another.
"""
from rules.common import *  # noqa: F401,F403


def first_at_war(fb, b, cx, state, fac, bkl, no):
    """Fall through when `fac` is the first faction (state order, the leader excluded) publicly at war with leader
    `bkl`; jump to `no` when `fac` is not at war with it or an earlier faction is. Reads State.factions and areAtWar
    only."""
    u = _uid('fw')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, bkl), offset=no)
    fs = b.cast(fb.get(state, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset=no)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(u)
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset=u + 'd')
    f = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=f, offset=u)
    fb.op('JEq', a=f, b=fac, offset=u + 'd')  # reached ourselves: no earlier at-war faction
    fb.op('JEq', a=f, b=bkl, offset=u)
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', state, f, bkl), offset=no)
    fb.op('JAlways', offset=u)
    fb.label(u + 'd')
