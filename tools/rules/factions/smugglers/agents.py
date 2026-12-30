"""Smugglers agent-assignment helpers (Bannerjee / intelbroker: +15 Solari/d & +1 Influence/d per rival Infiltration level)."""
from rules.common import _uid
from rules.factions.common import has_councillor

IB_SCORE_MUL = 100  # multiplier over AG_W: beats Pass-2 surplus IChoam/ICounterIntel (1x), yields to opening/war/asn/bk (>= 1000x)


def emit_intelbroker_agent_boost(fb, b, cx, st, fac, spm, res, top, gaf, gaf_r, tnul, guild_tgt, ag_w):
    """When `fac` has `intelbroker` and core floors (`IField >= 1`, `IChoam >= 1`, `ISpaceGuild >= guild_tgt`)
    are met, prefer `IFaction` over surplus `IChoam`/`ICounterIntel` whenever an alive non-eliminated rival
    has an open `IFaction` slot."""
    u = _uid('ib')
    done, chk_c, chk_g, lp = u + 'd', u + 'c', u + 'g', u + 'l'
    is_ib = fb.reg(cx.t('bool'))
    has_councillor(fb, b, cx, fac, 'intelbroker', is_ib)
    fb.op('JFalse', cond=is_ib, offset=done)
    fb.op('JNull', reg=spm, offset=done)
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('IFaction')), offset=done)
    slot = fb.reg(gaf_r)
    # Core floor 1: IField >= 1
    fb.op('Call2', dst=slot, fun=gaf.findex.value, arg0=fb.string('IField'), arg1=tnul)
    fb.op('JSLt', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, slot),
          b=b.const('i32', 1), offset=done)
    # Core floor 2: IChoam >= 1 (when IChoam has slots)
    fb.op('Call2', dst=slot, fun=gaf.findex.value, arg0=fb.string('IChoam'), arg1=tnul)
    fb.op('JSLte', a=b.call('logic.faction.SpyManager.getNbSlots', spm, slot), b=b.const('i32', 0), offset=chk_c)
    fb.op('JSLt', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, slot),
          b=b.const('i32', 1), offset=done)
    fb.label(chk_c)
    # Core floor 3: ISpaceGuild >= guild_tgt (when ISpaceGuild has slots)
    fb.op('Call2', dst=slot, fun=gaf.findex.value, arg0=fb.string('ISpaceGuild'), arg1=tnul)
    fb.op('JSLte', a=b.call('logic.faction.SpyManager.getNbSlots', spm, slot), b=b.const('i32', 0), offset=chk_g)
    fb.op('JSLt', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, slot),
          b=guild_tgt, offset=done)
    fb.label(chk_g)
    # Require at least one alive non-eliminated rival with room in IFaction
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset=done)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=b.field(fs, 'length'), offset=done)
    rf = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, i), 'ent.Faction')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=rf, offset=lp)
    fb.op('JEq', a=rf, b=fac, offset=lp)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', rf), offset=lp)
    fb.op('Call2', dst=slot, fun=gaf.findex.value, arg0=fb.string('IFaction'), arg1=rf)
    fb.op('JSGte', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, slot),
          b=b.call('logic.faction.SpyManager.getNbSlots', spm, slot), offset=lp)
    b.call('haxe.ds.StringMap.set', res, fb.string('IFaction'), fb.dyn(b.const('f64', ag_w * IB_SCORE_MUL)))
    fb.op('Mov', dst=top, src=fb.string('IFaction+ib'))
    fb.label(done)
