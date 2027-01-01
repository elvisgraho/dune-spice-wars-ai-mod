"""Vernius Annex valuation helpers (Nodal Network tree shaping, Bronso chain bonus, 1st Geothermal/Volcano hold)."""
from rules.common import _uid
from rules.factions.common import emit_geo_priority_hold, is_faction, jump_unless_councillor

NODAL_EXTEND_BONUS = 25.0  # Valid Nodal Network extension (`conn_adj == 1` or DeepDesert proxy): can host NeuralNode
NODAL_CONFLICT_PEN = 25.0  # `conn_adj >= 2` (`TooManyNeuralNodesNearby`): cannot host NeuralNode (-50% production)
NODAL_DISCONN_PEN = 18.0   # `conn_adj == 0` with no DeepDesert proxy: disconnected (-50% production)
NODAL_MIN_SCORE = 1.0      # Floor after penalty so high-value Spice/Special multipliers stay positive
BRONSO_CHAIN_ADD = 18.0    # Extra Bronso bonus on valid single-neighbor chain extension (-20% Authority + Airfield)
NEUTRAL_SPICE_UNLOCK_BONUS = 25.0  # Clean Nodal Network extension bordering an untapped neutral Spice zone
VERNIUS_GEO_WAIT_K = 3.0   # aswap hold: wait for a needed 1st GeothermalEnergy/R_Volcano t1 while c1 <= this * c2


def emit_vernius_annex_bonus(fb, b, cx, fac, z, sc, is_geo=None, need_geo=None):
    """Vernius Nodal Network valuation: reward clean tree extensions (`tot == 1` or DeepDesert proxy) with
    `+NODAL_EXTEND_BONUS` (+`BRONSO_CHAIN_ADD` with Bronso, +`NEUTRAL_SPICE_UNLOCK_BONUS` when bordering an
    untapped discovered neutral Spice zone), and penalize `TooManyNeuralNodesNearby` (`tot >= 2`,
    `-NODAL_CONFLICT_PEN`) and disconnected zones (`tot == 0` without proxy, `-NODAL_DISCONN_PEN`; skipped
    for a needed 1st GeothermalEnergy / R_Volcano village)."""
    u = _uid('vnd')
    done, ext, brn, sp_chk, sp_lp, disc, conf, clmp = (
        u + 'd', u + 'e', u + 'b', u + 's', u + 'l', u + 'z', u + 'c', u + 'm',
    )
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
    fb.op('JAlways', offset=sp_chk)
    fb.label(ext)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', NODAL_EXTEND_BONUS))
    jump_unless_councillor(fb, b, cx, fac, 'bronso', sp_chk)
    fb.label(brn)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', BRONSO_CHAIN_ADD))
    # Clean non-Spice extension bordering an untapped discovered neutral Spice zone: unlocks free harvesting
    fb.label(sp_chk)
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', z), offset=done)
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset=done)
    idx = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=idx, src=b.const('i32', 0))
    b.loop_head(sp_lp)
    fb.op('JSGte', a=idx, b=b.field(nb, 'length'), offset=done)
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', nb, idx), 'ent.Zone')
    fb.op('Incr', dst=idx)
    fb.op('JNull', reg=nz, offset=sp_lp)
    fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', nz, fb.dyn(fac)), offset=sp_lp)
    fb.op('JNotNull', reg=b.field(nz, 'owner'), offset=sp_lp)
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', nz), offset=sp_lp)
    fb.op('JTrue', cond=b.call('ent.Zone.isOnNeuralGrid', nz), offset=sp_lp)
    fb.op('JTrue', cond=b.call('logic.faction.NeuralGrid.hasConnectedZoneNearby', ng, nz), offset=sp_lp)
    fb.op('Add', dst=sc, a=sc, b=b.const('f64', NEUTRAL_SPICE_UNLOCK_BONUS))
    fb.op('JAlways', offset=done)
    fb.label(disc)
    if is_geo is not None and need_geo is not None:
        pen_disc = _uid('vgd')
        fb.op('JFalse', cond=is_geo, offset=pen_disc)
        fb.op('JTrue', cond=need_geo, offset=done)
        fb.label(pen_disc)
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
    emit_vernius_annex_bonus(ctx.fb, ctx.b, ctx.cx, ctx.fac, ctx.z, ctx.sc,
                             is_geo=ctx.is_geo, need_geo=ctx.need_geo)


def hook_priority_holds(ctx):
    """Annex valuation hook (`priority_holds` stage): hold Vernius's needed 1st GeothermalEnergy / R_Volcano annex."""
    sk = _uid('vph')
    is_faction(ctx.fb, ctx.b, ctx.cx, ctx.fac, 'Vernius', sk)
    emit_geo_priority_hold(
        ctx.fb, ctx.b, ctx.cx, ctx.fac, ctx.exempt, ctx.nsp, ctx.need_geo,
        ctx.t1, ctx.pick, ctx.cost_of, ctx.zero, ctx.sc2c, ctx.stand_lbl, VERNIUS_GEO_WAIT_K,
    )
    ctx.fb.label(sk)
