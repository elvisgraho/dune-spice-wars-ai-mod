"""Agent assignment scores for each faction's loadout infiltration requirements.

Category ranks preserve free slots, the opening Authority preference and vanilla
scores for categories outside the faction's table.
"""
from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403
from rules.armyclaims import _bk_target
from rules.opsbrain.designate import kit_preparer, land_level
from rules.opsbrain.kinds import GENERIC_AGENT_CATS
from rules.vgate import gate_site


AGENT_CATS = {
    'Atreides': ['ILandsraad', 'ISpaceGuild', 'IChoam', 'IField', 'ICounterIntel'],
    'Harkonnen': ['IField', 'IChoam', 'ISpaceGuild', 'ICounterIntel'],
    'Smugglers': ['ISpaceGuild', 'IChoam', 'IField', 'ICounterIntel'],
    'Fremen': ['IField', 'ISpaceGuild', 'IChoam', 'ICounterIntel'],
    'Corrino': ['ISpaceGuild', 'ICounterIntel'], 'Ecaz': ['ISpaceGuild', 'ICounterIntel'],
    'Vernius': ['ISpaceGuild', 'ICounterIntel'],
}  # ICounterIntel last: every faction sat at level 0 there (match 00:25), Atreides needed 7 Cell Searches in 10 min


AG_W = 10000   # score of the first wanted category with a free slot (vanilla's weights are far below)


AG_OPEN = 1000   # ... times this for the opening Authority (IField) pick, which goes before the loadout's first category


AG_BK = 100000   # ... times this for the base-kill Landsraad pick (a tier above the opening pick; AG_W x AG_BK must fit an i32 constant)


AG_AUTH_N = 2   # opening: Arrakis (IField, +1 Authority per agent) first until it holds this many agents (user)


def build_agent_steer(cx, helpers, new_ids):
    """agent-steer: Spying.checkAgentAssignments' HScoring.agentAssignments call -> wrapper: vanilla's category
    scores, then the first category of the faction's AGENT_CATS still offered (it has a free slot) scores AG_W, so
    agents fill the infiltrations the loadout ops need (Cease Fire: Landsraad 2, Sleeper Agent: Field 2, Extraction
    Network: Spacing Guild 2, Communication Jamming / Awaken the People: CHOAM 2) in rank order; the later ranks keep
    vanilla's weights and move up as each category fills. `pickMapWeight` picks by weight among the top scores, so a
    linear AG_W - rank x step (the first build) gave the first rank only ~1/4 of the picks: killplan 030945 Atreides'
    5 agents re-picked at the g2101 reroll put one on Landsraad, its level (agent count rounded: getRawLevelCap) fell
    2 -> 1, Cease Fire (Landsraad 2) was refunded and never castable on the razed base. Counter-Intel and faction slots
    follow by vanilla's weights."""
    orig = cx.fn('logic.ai.$HScoring.agentAssignments')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Call2', dst=res, fun=orig.findex.value, arg0=0, arg1=1)  # vanilla, outside any trap
    guard = fb.try_()
    fb.op('JNull', reg=res, offset='end')
    fb.op('JNull', reg=1, offset='end')
    kind = b.cast(fb.get(1, 'kind'), 'String')
    fb.op('JNull', reg=kind, offset='end')
    top = fb.reg(cx.t('String'))  # the category our ranking put first among those with a free slot (row `opag`)
    fb.op('Null', dst=top)

    def steer(cats):
        for cat in cats:
            sk = _uid('ag')
            fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string(cat)), offset=sk)
            fb.op('JNotNull', reg=top, offset=sk)  # a lower rank keeps vanilla's weight until the ones above it are full
            b.call('haxe.ds.StringMap.set', res, fb.string(cat), fb.dyn(b.const('f64', AG_W)))
            fb.op('Mov', dst=top, src=fb.string(cat))
            fb.label(sk)

    for fk, cats in AGENT_CATS.items():
        nxt = 'k' + fk
        fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string(fk))), b=b.const('i32', 0), offset=nxt)
        steer(cats)
        fb.op('JAlways', offset='auth')
        fb.label(nxt)
    steer(GENERIC_AGENT_CATS)  # a kind no entry names (modded): the generic list (rules/opsbrain/kinds.py)
    # base-kill Landsraad (common.BK_OPS: Defense Breaches needs Landsraad 2, which no member reached in 7 late
    # matches): the member that prepares the kit (rules/opsbrain/designate.py: the first faction publicly at war with
    # the leader) pushes Landsraad above every category until it holds level 2; no other member does, and no member
    # reads another's agents or plan (private)
    # (diagnostic 2026-10-25: no `bkland` row in any raze match; `bklandx` (f, why) says which gate stopped a member
    # at level >= 2, once per 120 s: noslot = vanilla offered no Landsraad slot, have = ours already, notme = another
    # faction at war with the leader prepares the kit, or we are not at war with it)
    fb.label('auth')
    bgaf = cx.fn('$HSpying.getAssignmentFromInfiltration')
    bgaf_a = [a_.value for a_ in cx.code.types[bgaf.type.value].definition.args]
    bgcl = cx.fn('logic.faction.SpyManager.getCurrentLevel')
    bgcl_a = [a_.value for a_ in cx.code.types[bgcl.type.value].definition.args]
    btn, brn = fb.reg(bgaf_a[1]), fb.reg(bgcl_a[2])
    fb.op('Null', dst=btn)
    fb.op('Null', dst=brn)
    bkwhy = fb.reg(cx.t('String'))
    fb.op('Mov', dst=bkwhy, src=fb.string('noslot'))
    bkl = _bk_target(fb, b, cx, 1, 'bkl_d')
    bkv = _global_map(fb, b, cx, bks.PLAN_LEVEL)
    blv = b.call('haxe.ds.ObjectMap.get', bkv, fb.dyn(1))  # our own level
    fb.op('JNull', reg=blv, offset='bkl_d')
    bli = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=bli, src=blv)
    fb.op('JSLt', a=bli, b=b.const('i32', 2), offset='bkl_d')
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('ILandsraad')), offset='bkl_x')
    basg = fb.reg(cx.code.types[bgaf.type.value].definition.ret.value)
    fb.op('Call2', dst=basg, fun=bgaf.findex.value, arg0=fb.string('ILandsraad'), arg1=btn)
    bspm = b.call('ent.Faction.get_spyManager', 1)
    fb.op('JNull', reg=bspm, offset='bkl_d')
    bmy = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=bmy, fun=bgcl.findex.value, arg0=bspm, arg1=basg, arg2=brn)
    fb.op('Mov', dst=bkwhy, src=fb.string('have'))
    fb.op('JSGte', a=bmy, b=b.const('i32', 2), offset='bkl_x')  # ours already
    fb.op('Mov', dst=bkwhy, src=fb.string('notme'))
    kit_preparer(fb, b, cx, _state(fb, b, cx), 1, bkl, 'bkl_x')
    b.call('haxe.ds.StringMap.set', res, fb.string('ILandsraad'), fb.dyn(b.const('f64', AG_W * AG_BK)))
    fb.op('Mov', dst=top, src=fb.string('ILandsraad+bk'))
    _throttle(fb, b, cx, 'bkland', 1, 60, 'bkl_d')
    _log_ev(fb, b, cx, helpers, 'bkland', [('f', fb.get(1, 'kind')), ('lvl', fb.dyn(bmy))])
    fb.op('JAlways', offset='bkl_d')
    fb.label('bkl_x')
    _throttle(fb, b, cx, 'bklandx', 1, 120, 'bkl_d')
    _log_ev(fb, b, cx, helpers, 'bklandx', [('f', fb.get(1, 'kind')), ('why', bkwhy)])
    fb.label('bkl_d')
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('IField')), offset='agl')
    gaf = cx.fn('$HSpying.getAssignmentFromInfiltration')
    gaf_a = [a_.value for a_ in cx.code.types[gaf.type.value].definition.args]
    tnul = fb.reg(gaf_a[1])
    fb.op('Null', dst=tnul)
    asg = fb.reg(cx.code.types[gaf.type.value].definition.ret.value)
    fb.op('Call2', dst=asg, fun=gaf.findex.value, arg0=fb.string('IField'), arg1=tnul)
    spm = b.call('ent.Faction.get_spyManager', 1)
    fb.op('JNull', reg=spm, offset='agl')
    nf = b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, asg)
    fb.op('JSGte', a=nf, b=b.const('i32', AG_AUTH_N), offset='agl')
    b.call('haxe.ds.StringMap.set', res, fb.string('IField'), fb.dyn(b.const('f64', AG_W * AG_OPEN)))
    fb.op('Mov', dst=top, src=fb.string('IField+open'))
    # row `opag` per change of the top category (the pick among the offered ones stays vanilla's weighted random)
    fb.label('agl')
    fb.op('JNotNull', reg=top, offset='agl_t')
    fb.op('Mov', dst=top, src=fb.string('-'))
    fb.label('agl_t')
    agm = _global_map(fb, b, cx, 'opagt')
    agp = b.call('haxe.ds.ObjectMap.get', agm, fb.dyn(1))
    fb.op('JNull', reg=agp, offset='agl_l')
    fb.op('JEq', a=b.call('String.__compare', b.cast(agp, 'String'), fb.dyn(top)), b=b.const('i32', 0), offset='end')
    fb.label('agl_l')
    b.call('haxe.ds.ObjectMap.set', agm, fb.dyn(1), fb.dyn(top))
    agsp = b.call('ent.Faction.get_spyManager', 1)
    fb.op('JNull', reg=agsp, offset='end')
    _log_ev(fb, b, cx, helpers, 'opag', [('f', fb.get(1, 'kind')), ('top', top),
                                         ('ag', fb.dyn(b.call('logic.faction.SpyManager.getCurrentAgentsNb', agsp)))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    caller = cx.fn('logic.ai.Spying.checkAgentAssignments')
    sites = [op for op in caller.ops if op.op.startswith('Call') and op.df.get('fun') is not None
             and op.df['fun'].value == orig.findex.value]
    if len(sites) != 1:
        raise ValueError(f'agent-steer: expected 1 agentAssignments call in checkAgentAssignments, found {len(sites)}')
    gate_site(cx, sites[0], w, new_ids, 1, ())  # rules/vgate.py
    return {'agent-steer': 1, 'agent-kick': build_agent_kick(cx, helpers, new_ids)}


AG_KICK_T = 120   # s between two kicks of one faction (a reroll puts a Landsraad agent in at once, so a second needs a reason)


def build_agent_kick(cx, helpers, new_ids):
    """agent-kick: Spying.checkAgentAssignments (the call in regularUpdate) -> wrapper. Vanilla moves a placed agent only in
    `rerollAgentAssignments`: when `rerollAgentsTime` passes (AI_Spying_RerollAgents_Cooldown_Days 20 = 600 s on Medium) it
    unassigns every agent and the checks re-pick them one by one, through agent-steer (docs/REVERSING.md "Agent
    assignment"). The kit preparer (designate.kit_preparer; own plan level >= 2) and Atreides (Cease Fire, Landsraad 2)
    whose Landsraad is below level 2 (level = agents on the category rounded, getRawLevelCap) and could hold more after a
    reroll (a free slot and an agent beyond the AG_AUTH_N the opening Field pick takes first; none unassigned), would wait out that cooldown (151125 Harkonnen: plan level 2 g1200-1600, reroll
    g1802, Landsraad 2 g1906). The wrapper sets `rerollAgentsTime` to 0, so the call that follows is the vanilla reroll and
    agent-steer puts the first re-picked agent on Landsraad. Reassigning costs nothing (Agent_AssignCooldown 0). Row
    `agkick` (f, lvl) at most every AG_KICK_T s per faction. A vanilla faction (VANILLA_FACTIONS) reaches vanilla."""
    from rules.common import _redirect
    orig = cx.fn('logic.ai.Spying.checkAgentAssignments')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(0, 'f')
    fb.op('JNull', reg=fac, offset='end')
    # Atreides always wants Landsraad 2 (Cease Fire, AGENT_CATS rank 0), not only as a base-kill kit preparer; its
    # reroll puts the opening IField pick (AG_OPEN tier) ahead of Landsraad, so `rsv` agents of the re-pick go to Field
    # first; the kit preparer's Landsraad pick (AG_BK tier) goes first, rsv 0
    rsv = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rsv, src=b.const('i32', 0))
    nat = _uid('kna')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fb.get(fac, 'kind'), 'String'), fb.dyn(fb.string('Atreides'))),
          b=b.const('i32', 0), offset=nat)
    fb.op('Mov', dst=rsv, src=b.const('i32', AG_AUTH_N))
    fb.op('JAlways', offset='lchk')
    fb.label(nat)
    blv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=blv, offset='end')
    bli = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=bli, src=blv)
    fb.op('JSLt', a=bli, b=b.const('i32', 2), offset='end')
    bkl = _bk_target(fb, b, cx, fac, 'end')
    kit_preparer(fb, b, cx, _state(fb, b, cx), fac, bkl, 'end')
    fb.label('lchk')
    lv = land_level(fb, b, cx, fac)
    fb.op('JSGte', a=lv, b=b.const('i32', 2), offset='end')
    gaf = cx.fn('$HSpying.getAssignmentFromInfiltration')
    gaf_a = [a_.value for a_ in cx.code.types[gaf.type.value].definition.args]
    tn = fb.reg(gaf_a[1])
    fb.op('Null', dst=tn)
    asg = fb.reg(cx.code.types[gaf.type.value].definition.ret.value)
    fb.op('Call2', dst=asg, fun=gaf.findex.value, arg0=fb.string('ILandsraad'), arg1=tn)
    spm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=spm, offset='end')
    fb.op('JSLte', a=b.call('logic.faction.SpyManager.getNbSlots', spm, asg), b=b.const('i32', 0), offset='end')
    # a reroll must be able to raise Landsraad: its count after one is min(slots, agents - rsv); no kick when that is not
    # above the agents it holds (a lone agent on a 1-slot Landsraad, or the rest absorbed by the Field-open picks)
    cap = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cap, src=b.call('logic.faction.SpyManager.getNbSlots', spm, asg))
    tot = fb.reg(cx.t('i32'))
    fb.op('Call1', dst=tot, fun=cx.fn('logic.faction.SpyManager.getCurrentAgentsNb').findex.value, arg0=spm)
    fb.op('Sub', dst=tot, a=tot, b=rsv)
    kb = _uid('knc')
    fb.op('JSLte', a=cap, b=tot, offset=kb)
    fb.op('Mov', dst=cap, src=tot)
    fb.label(kb)
    fb.op('JSGte', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, asg), b=cap, offset='end')
    free = b.cast(b.call('logic.faction.SpyManager.getAgentsUnassigned', spm), 'hl.types.ArrayObj')
    fb.op('JNull', reg=free, offset='end')
    fb.op('JSGt', a=b.field(free, 'length'), b=b.const('i32', 0), offset='end')  # a free agent: agent-steer places it
    _throttle(fb, b, cx, 'agkick', fac, AG_KICK_T, 'end')
    fb.op('SetField', obj=0, field=cx.field(args[0], 'rerollAgentsTime'), src=b.const('f64', 0))
    _log_ev(fb, b, cx, helpers, 'agkick', [('f', fb.get(fac, 'kind')), ('lvl', fb.dyn(lv))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Call1', dst=void, fun=orig.findex.value, arg0=0)  # vanilla, outside any trap
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    _redirect(cx, 'logic.ai.Spying.checkAgentAssignments', ['logic.ai.Spying.regularUpdate'], w, new_ids, arg=0, path=('@ai',))
    return 1
