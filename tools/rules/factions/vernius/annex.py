"""Vernius Annex valuation helpers (Nodal Network tree shaping + Bronso chain bonus)."""
from rules.common import _uid
from rules.factions.common import is_faction, jump_unless_councillor

NODAL_EXTEND_BONUS = 25.0  # Valid Nodal Network extension (`conn_adj == 1` or DeepDesert proxy): can host NeuralNode
NODAL_CONFLICT_PEN = 25.0  # `conn_adj >= 2` (`TooManyNeuralNodesNearby`): cannot host NeuralNode (-50% production)
NODAL_DISCONN_PEN = 18.0   # `conn_adj == 0` with no DeepDesert proxy: disconnected (-50% production)
NODAL_MIN_SCORE = 1.0      # Floor after penalty so high-value Spice/Special multipliers stay positive
BRONSO_CHAIN_ADD = 18.0    # Extra Bronso bonus on valid single-neighbor chain extension (-20% Authority + Airfield)


def emit_vernius_annex_bonus(fb, b, cx, fac, z, sc):
    """Vernius Nodal Network valuation: reward clean tree extensions (`tot == 1` or DeepDesert proxy) with
    `+NODAL_EXTEND_BONUS` (+`BRONSO_CHAIN_ADD` with Bronso), and penalize `TooManyNeuralNodesNearby` (`tot >= 2`,
    `-NODAL_CONFLICT_PEN`) and disconnected zones (`tot == 0` without proxy, `-NODAL_DISCONN_PEN`)."""
    u = _uid('vnd')
    done, ext, brn, disc, conf, clmp = u + 'd', u + 'e', u + 'b', u + 'z', u + 'c', u + 'm'
    is_faction(fb, b, cx, fac, 'Vernius', done)
    fb.op('JNull', reg=z, offset=done)
    ng = b.call('ent.Faction.get_neuralGrid', fac)
    fb.op('JNull', reg=ng, offset=done)
    fb.op('JFalse', cond=b.call('logic.faction.NeuralGrid.isEnabled', ng), offset=done)
    cnt = b.call('logic.faction.NeuralGrid.getAdjacentNeuralNodeCount', ng, z)
    inprog = b.call('logic.faction.NeuralGrid.getInProgressNeuralNodeNearby', ng, z)
    tot = fb.reg(cx.t('i32'))
    fb.op('Add', dst=tot, a=cnt, b=inprog)
    i1 = b.const('i32', 1)
    fb.op('JEq', a=tot, b=i1, offset=ext)
    fb.op('JSGt', a=tot, b=i1, offset=conf)
    # tot == 0: connectable if a DeepDesert proxy bridges to the NeuralGrid (SequentialThinking)
    proxy = b.call('logic.faction.NeuralGrid.findFirstConnectableProxy', ng, z)
    fb.op('JNull', reg=proxy, offset=disc)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', NODAL_EXTEND_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(ext)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', NODAL_EXTEND_BONUS))
    jump_unless_councillor(fb, b, cx, fac, 'bronso', done)
    fb.label(brn)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', BRONSO_CHAIN_ADD))
    fb.op('JAlways', offset=done)
    fb.label(disc)
    fb.op('Sub', dst=sc, a=sc, b=b.const('f64', NODAL_DISCONN_PEN))
    fb.op('JAlways', offset=clmp)
    fb.label(conf)
    fb.op('Sub', dst=sc, a=sc, b=b.const('f64', NODAL_CONFLICT_PEN))
    fb.label(clmp)
    mn = b.const('f64', NODAL_MIN_SCORE)
    fb.op('JSGte', a=sc, b=mn, offset=done)
    fb.op('Mov', dst=sc, src=mn)
    fb.label(done)


def hook_post_topology(ctx):
    """Annex valuation hook (`post_topology` stage): Vernius Nodal Network & Bronso chain valuation."""
    emit_vernius_annex_bonus(ctx.fb, ctx.b, ctx.cx, ctx.fac, ctx.z, ctx.sc)
