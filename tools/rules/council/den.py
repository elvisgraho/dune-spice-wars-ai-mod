"""What the other side can still bring to a leader ballot (split from rules/councillead.py; docs/AI-POLICY.md "Leader ballot";
match 20261218-164535, Atreides the public leader from g4220).

Two readers the leader ballot sizes its margin with, both public engine reads:

`emit_defence` (the target's reach): an uncommitted faction can still put its whole spendable bank on one resolution: its
`getFactionSpendableVotes` less the votes it already has there (`lost` / `cut` trim a ballot at the last mover, so the tentative
ballot a trailer reads is the target's floor, not its ceiling: 164535 c9 Atreides showed 583 votes on CouncilJudge and cut to 93
once the trailers' ballots had gone). The old reach read `getFactionVotesLeft`, which is ~0 after vanilla placed the whole bank
(`lv` 0-2 in every 164535 `lead` row of Atreides), and none at all on a Malus vote.

`emit_pool_room` (the coalition's reach): trailers pool without a message (each reads the ballot already open), so the first one
to move cannot cover a margin on its own. A faction that has not committed adds what it could pay above its public idle line
(the keep share of its Influence cap less a cycle's income, as the leader ballot's own line without the private `inf_reserve`)
plus its free votes, never above its `getFactionVotesLeft` on that resolution. Credit only: it makes a ballot that the others
can finish worth casting, it never removes one."""
from rules.common import *  # noqa: F401,F403
RULE_LOG_GROUP = 'councilden'
from rules.ballotviews import _null_arg

LM = 'logic.state.LandsraadManager.'
CR = 'logic.state.CouncilResolution.'


def emit_defence(fb, b, cx, lm, tr, x, dst):
    """`dst` (i32) += what faction `x` can still put on resolution `tr` when it has not committed: its spendable votes less its
    votes there (module doc). `x` is not null."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    skip = _uid('cdf')
    d = fb.reg(i32)
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, x), offset=skip)
    fb.op('Mov', dst=d, src=b.call(LM + 'getFactionSpendableVotes', lm, x, _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)))
    fb.op('Sub', dst=d, a=d, b=b.call(CR + 'getPlayerVotes', tr, x))
    fb.op('JSLte', a=d, b=zi, offset=skip)
    fb.op('Add', dst=dst, a=dst, b=d)
    fb.label(skip)


def emit_pool_room(fb, b, cx, lm, facs, nf, fac, tr, e1, e2, dst):
    """`dst` (i32) = the votes the factions other than `fac`, `e1` and `e2` (the target side, null allowed) that have not committed
    could still put on resolution `tr` from above their public idle line (module doc)."""
    from rules.council.pay import emit_inf_cap
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi = b.const('i32', 0)
    zf = b.const('f64', 0)
    y = fb.reg(cx.t('ent.Faction'))
    iy, room, left = (fb.reg(i32) for _ in range(3))
    av, line, net = (fb.reg(f64) for _ in range(3))
    nl3 = _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)
    yl, yd, ng, rp, kp = (_uid(p) for p in ('cpl', 'cpd', 'cpn', 'cpr', 'cpk'))
    fb.op('Mov', dst=dst, src=zi)
    fb.op('Mov', dst=iy, src=zi)
    b.loop_head(yl)
    fb.op('JSGte', a=iy, b=nf, offset=yd)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, iy), 'ent.Faction'))
    fb.op('Incr', dst=iy)
    fb.op('JNull', reg=y, offset=yl)
    fb.op('JEq', a=y, b=fac, offset=yl)
    fb.op('JEq', a=y, b=e1, offset=yl)
    fb.op('JEq', a=y, b=e2, offset=yl)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=yl)
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, y), offset=yl)
    cap = emit_inf_cap(fb, b, cx, y)
    fb.op('Mov', dst=net, src=b.call('ent.Faction.getCachedResNetProd', y, b.const('i32', RES_INFLUENCE)))
    fb.op('JSGte', a=net, b=zf, offset=ng)
    fb.op('Mov', dst=net, src=zf)
    fb.label(ng)
    fb.op('Mul', dst=net, a=net, b=b.const('f64', CN_CYCLE_DAYS))
    fb.op('Mul', dst=line, a=cap, b=b.const('f64', CN_SURPLUS_KEEP))
    fb.op('Sub', dst=line, a=line, b=net)
    fb.op('Sub', dst=av, a=b.call('ent.Faction.getResource', y, b.const('i32', RES_INFLUENCE)), b=line)
    fb.op('JSGte', a=av, b=zf, offset=rp)
    fb.op('Mov', dst=av, src=zf)
    fb.label(rp)
    fb.op('Add', dst=room, a=b.to_int(av), b=b.call(CR + 'getFreeVotes', tr, y))
    fb.op('Mov', dst=left, src=b.call(LM + 'getFactionVotesLeft', lm, tr, y, nl3))
    fb.op('JSLte', a=room, b=left, offset=kp)
    fb.op('Mov', dst=room, src=left)
    fb.label(kp)
    fb.op('JSLte', a=room, b=zi, offset=yl)
    fb.op('Add', dst=dst, a=dst, b=room)
    fb.op('JAlways', offset=yl)
    fb.label(yd)
