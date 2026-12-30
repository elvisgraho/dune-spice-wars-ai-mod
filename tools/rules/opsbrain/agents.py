"""Agent assignment scores for each faction's loadout infiltration requirements.

Category ranks preserve free slots, the opening Authority preference and vanilla
scores for categories outside the faction's table.
"""
from rules import bkstate as bks
from rules.common import *  # noqa: F401,F403
from rules.armyclaims import _bk_target
from rules.factions.smugglers.agents import emit_intelbroker_agent_boost
from rules.factions.vernius.agents import emit_tessia_agent_target
from rules.opsbrain.designate import kit_preparer, land_level
from rules.opsbrain.asnrace import ASN_FAC_AGENTS, ASN_OTHER_CATS
from rules.opsbrain.kinds import GENERIC_AGENT_CATS
from rules.opsbrain.loadouts import WANTS
from rules.opsbrain.slots import _assassination
from rules.vgate import gate_site


AGENT_CATS = {
    'Atreides': ['ILandsraad', 'ISpaceGuild', 'IChoam', 'IField', 'ICounterIntel'],
    'Harkonnen': ['IField', 'IChoam', 'ISpaceGuild', 'ICounterIntel'],
    'Smugglers': ['ISpaceGuild', 'IChoam', 'IField', 'ICounterIntel'],
    'Fremen': ['IField', 'ISpaceGuild', 'IChoam', 'ICounterIntel'],
    'Corrino': ['IChoam', 'ISpaceGuild', 'IField', 'ICounterIntel'],
    'Ecaz': ['ISpaceGuild', 'IField', 'ICounterIntel'],
    'Vernius': ['ISpaceGuild', 'IField', 'ICounterIntel'],
}  # ICounterIntel last: every faction sat at level 0 there (match 00:25), Atreides needed 7 Cell Searches in 10 min


AG_W = 10000   # score of the first wanted category with a free slot (vanilla's weights are far below)


AG_OPEN = 1000   # ... times this for the 2nd opening / low-Authority IField pick (when Authority bank < AG_AUTH_AU_CAP)


AG_CHOAM = 1200  # ... times this for 1st IChoam agent (once total agents >= 3 & IField >= 1: unlocks Solari/MScavengerTeam/Assassination req before 2nd IField)


AG_FIELD1 = 1500  # ... times this for 1st IField agent (Authority + MGearSabotage; above IChoam 1 & 2nd IField, below Guild/War/Asn/Landsraad)


AG_GUILD = 2000  # ... times this for a level >= 2 base-kill member's Spacing Guild 1 (MSupplyDrop; Guild 2 once >= AG_GUILD2_MIN_AG agents)


AG_CHOAM_FACS = tuple(fk for fk, cs in AGENT_CATS.items() if 'IChoam' in cs)


AG_WAR_INT = 5000  # ... times this for War IFaction (+3/+5 Intel/day) when bkv >= 2, Landsraad/Guild met, Intel < AG_WAR_INT_CAP


AG_WAR_INT_N = 2   # War IFaction agents targeted for Intel income (+6/+10 Intel/day) before spare agents fill CHOAM


AG_WAR_INT_CAP = 500.0  # stop boosting War IFaction once Intel reaches Defense Breaches' 500-Intel threshold


AG_ASN = 10000   # ... times this for the Faction category of an assassination target (above opening Field, Guild and War Intel, below the kit's Landsraad)


AG_BK = 100000   # ... times this for the base-kill Landsraad pick (a tier above the opening pick; AG_W x AG_BK must fit an i32 constant)


AG_CI = 200000   # ... times this for Counter-Intel while an enemy assassination against us is detected (above ILandsraad+bk; AG_W x AG_CI = 2e9 fits signed i32)


AG_AUTH_N = 2       # Arrakis (IField, +1.2 Authority/d base, +1.56 w/ Admin Hall) target while opening or Authority prod is low
AG_AUTH_LATE_N = 1  # ... drops to 1 once Authority prod & bank are healthy (keeps MGearSabotage unlocked)
AG_AUTH_CAP = 120.0
AG_AUTH_T = 1500.0
AG_AUTH_NET_LO = 6.5   # below this net Authority/day (while au < AG_AUTH_AU_CAP), keep AG_AUTH_N (2) agents on IField
AG_AUTH_NET_HI = 7.5   # below this net Authority/day while Authority bank < AG_AUTH_AU_HI, keep AG_AUTH_N on IField
AG_AUTH_AU_HI = 200.0  # Authority bank threshold paired with AG_AUTH_NET_HI
AG_AUTH_AU_CAP = 260.0  # Authority bank ceiling: at >= 260 Authority, 1 IField agent is enough (don't steal IChoam/Guild/IFaction)


def _need_field_auth(fb, b, fac, no):
    """Fall through when `fac` has low Authority prod (`au < 260` and (`aup < 6.5`, or `au < 200` and `aup < 7.5`)); else jump to `no`."""
    yes = _uid('nfa')
    au = b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))
    fb.op('JSGte', a=au, b=b.const('f64', AG_AUTH_AU_CAP), offset=no)
    aup = b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY))
    fb.op('JSLt', a=aup, b=b.const('f64', AG_AUTH_NET_LO), offset=yes)
    fb.op('JSGte', a=aup, b=b.const('f64', AG_AUTH_NET_HI), offset=no)
    fb.op('JSGte', a=au, b=b.const('f64', AG_AUTH_AU_HI), offset=no)
    fb.label(yes)


def _partner_has_land_or_kit(fb, b, cx, st, fac, bkl, yes):
    """Jump to `yes` when `fac` is at war with `bkl` AND another war partner against `bkl` already holds a fresh
    `LAND_L2` or `KIT_BREACH` post (so `fac` does not need to force `ILandsraad` L2 itself). Falls through when
    pre-war (`!areAtWar`) or when no other war partner has `ILandsraad` L2 / `MDefenseSabotage` ready (`kp == 0`)."""
    u = _uid('plk')
    done = u + 'd'
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, bkl), offset=done)
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset=done)
    t = b.field(st, 'time')
    q = fb.reg(cx.t('f64'))
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(u)
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset=done)
    pf = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=pf, offset=u)
    fb.op('JEq', a=pf, b=fac, offset=u)
    fb.op('JEq', a=pf, b=bkl, offset=u)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, pf, bkl), offset=u)
    for mp_name in (bks.LAND_L2, bks.KIT_BREACH):
        nx = _uid('plm')
        pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mp_name), fb.dyn(pf))
        fb.op('JNull', reg=pv, offset=nx)
        fb.op('SafeCast', dst=q, src=pv)
        fb.op('Sub', dst=q, a=t, b=q)
        fb.op('JSLte', a=q, b=b.const('f64', bks.PREP_FRESH), offset=yes)
        fb.label(nx)
    fb.op('JAlways', offset=u)
    fb.label(done)


def _land_target(fb, b, cx, st, fac, no):
    """ent.Faction reg: active level >= 2 base-kill target, else valid remembered front (`bks.PREV_TGT`) during wave
    recovery; jumps to `no` when neither holds."""
    u = _uid('lkt')
    bkl = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=bkl)
    blv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=blv, offset=u + 'pf')
    bli = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=bli, src=blv)
    fb.op('JSLt', a=bli, b=b.const('i32', 2), offset=u + 'pf')
    fb.op('Mov', dst=bkl, src=_bk_target(fb, b, cx, fac, u + 'pf'))
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'pf')
    pf_b = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=pf_b)
    pf_hp = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=pf_hp, src=b.const('f64', 1))
    bks.valid_prev_front(fb, b, cx, st, fac, b.field(st, 'time'), bkl, pf_b, pf_hp, no)
    fb.label(u + 'ok')
    return bkl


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
    gaf = cx.fn('$HSpying.getAssignmentFromInfiltration')
    gaf_a = [a_.value for a_ in cx.code.types[gaf.type.value].definition.args]
    gaf_r = cx.code.types[gaf.type.value].definition.ret.value
    tnul = fb.reg(gaf_a[1])
    fb.op('Null', dst=tnul)
    asg = fb.reg(gaf_r)
    spm = b.call('ent.Faction.get_spyManager', 1)

    def steer(cats, fk=None):
        # Pass 1: breadth-first level 1 across non-ICounterIntel categories (Atreides keeps ILandsraad at 2 for Cease Fire)
        for cat in cats:
            if cat == 'ICounterIntel':
                continue
            sk = _uid('ag1')
            fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string(cat)), offset=sk)
            fb.op('JNotNull', reg=top, offset=sk)
            fb.op('JNull', reg=spm, offset=sk)
            fb.op('Call2', dst=asg, fun=gaf.findex.value, arg0=fb.string(cat), arg1=tnul)
            min_n = AG_LAND_N if (fk == 'Atreides' and cat == 'ILandsraad') else 1
            fb.op('JSGte', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, asg),
                  b=b.const('i32', min_n), offset=sk)
            b.call('haxe.ds.StringMap.set', res, fb.string(cat), fb.dyn(b.const('f64', AG_W)))
            fb.op('Mov', dst=top, src=fb.string(cat))
            fb.label(sk)
        # Pass 2: fill remaining free slots in rank order
        for cat in cats:
            sk = _uid('ag2')
            fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string(cat)), offset=sk)
            fb.op('JNotNull', reg=top, offset=sk)  # a lower rank keeps vanilla's weight until the ones above it are full
            b.call('haxe.ds.StringMap.set', res, fb.string(cat), fb.dyn(b.const('f64', AG_W)))
            fb.op('Mov', dst=top, src=fb.string(cat))
            fb.label(sk)

    for fk, cats in AGENT_CATS.items():
        nxt = 'k' + fk
        fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string(fk))), b=b.const('i32', 0), offset=nxt)
        steer(cats, fk)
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
    # survival: while an enemy assassination against us is detected, Counter-Intel takes highest priority
    # over campaign/opening/assassination-race boosts so rerolls and new agents fill ICounterIntel slots first
    _assassination(fb, b, 1, 'ci_d')
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('ICounterIntel')), offset='ci_d')
    b.call('haxe.ds.StringMap.set', res, fb.string('ICounterIntel'), fb.dyn(b.const('f64', AG_W * AG_CI)))
    fb.op('Mov', dst=top, src=fb.string('ICounterIntel+def'))
    fb.op('JAlways', offset='agl')
    fb.label('ci_d')
    # priority boosts emitted in ascending score order (IFaction+ib < IField+open2 < IChoam+open < IField+open1 < ISpaceGuild+bk < IFaction+war < IFaction+asn < ILandsraad+bk)
    # so `top` always records the true highest-scoring boosted category without lower tiers overwriting higher ones
    st = _state(fb, b, cx)
    # 0. Smugglers intelbroker: once core floors (IField >= 1, IChoam >= 1, ISpaceGuild >= _guild_target) are met,
    # prefer IFaction over surplus IChoam/ICounterIntel while an alive non-eliminated rival has room
    ib_gn = _guild_target(fb, b, cx, 1, spm, kind)
    emit_intelbroker_agent_boost(fb, b, cx, st, 1, spm, res, top, gaf, gaf_r, tnul, ib_gn, AG_W)
    # 1a. opening / low-Authority 2nd IField agent (AG_OPEN): while Authority prod is low (au < 260 & low prod) or early opening (au < 120 & time < 1500)
    nf = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nf, src=b.const('i32', 0))
    fb.op('JNull', reg=spm, offset='open_d')
    fb.op('Call2', dst=asg, fun=gaf.findex.value, arg0=fb.string('IField'), arg1=tnul)
    fb.op('Mov', dst=nf, src=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, asg))
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('IField')), offset='open_d')
    open_n = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=open_n, src=b.const('i32', AG_AUTH_N))
    _need_field_auth(fb, b, 1, 'open_chk')
    fb.op('JAlways', offset='open_n')
    fb.label('open_chk')
    fb.op('JSGte', a=b.call('ent.Faction.getResource', 1, b.const('i32', RES_AUTHORITY)),
          b=b.const('f64', AG_AUTH_CAP), offset='open_1')
    fb.op('JSLt', a=b.field(st, 'time'), b=b.const('f64', AG_AUTH_T), offset='open_n')
    fb.label('open_1')
    fb.op('Mov', dst=open_n, src=b.const('i32', AG_AUTH_LATE_N))
    fb.label('open_n')
    fb.op('JSGte', a=nf, b=open_n, offset='open_d')
    b.call('haxe.ds.StringMap.set', res, fb.string('IField'), fb.dyn(b.const('f64', AG_W * AG_OPEN)))
    fb.op('Mov', dst=top, src=fb.string('IField+open'))
    fb.label('open_d')
    # 1b. 1st IChoam agent (AG_CHOAM, above 2nd IField): once total agents >= 3 and IField >= 1, CHOAM-loadout factions
    # staff IChoam level 1 before stacking a 2nd IField agent (Atreides keeps Landsraad >= 2 first).
    fb.op('JNull', reg=spm, offset='cho_d')
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('IChoam')), offset='cho_d')
    fb.op('JSLt', a=nf, b=b.const('i32', 1), offset='cho_d')
    fb.op('JSLt', a=b.call('logic.faction.SpyManager.getCurrentAgentsNb', spm), b=b.const('i32', 3), offset='cho_d')
    cho_ok = _uid('cho')
    for cf in AG_CHOAM_FACS:
        fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(fb.string(cf))), b=b.const('i32', 0), offset=cho_ok)
    fb.op('JAlways', offset='cho_d')
    fb.label(cho_ok)
    fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Atreides'))), b=b.const('i32', 0), offset='cho_at')
    fb.op('Call2', dst=asg, fun=gaf.findex.value, arg0=fb.string('ILandsraad'), arg1=tnul)
    fb.op('JSLt', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, asg),
          b=b.const('i32', AG_LAND_N), offset='cho_d')
    fb.label('cho_at')
    fb.op('Call2', dst=asg, fun=gaf.findex.value, arg0=fb.string('IChoam'), arg1=tnul)
    fb.op('JSGte', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, asg),
          b=b.const('i32', 1), offset='cho_d')
    b.call('haxe.ds.StringMap.set', res, fb.string('IChoam'), fb.dyn(b.const('f64', AG_W * AG_CHOAM)))
    fb.op('Mov', dst=top, src=fb.string('IChoam+open'))
    fb.label('cho_d')
    # 1c. 1st IField agent (AG_FIELD1, above IChoam 1 & 2nd IField): keeps Authority & MGearSabotage unlocked
    fb.op('JNull', reg=spm, offset='f1_d')
    fb.op('JSGte', a=nf, b=b.const('i32', 1), offset='f1_d')
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('IField')), offset='f1_d')
    b.call('haxe.ds.StringMap.set', res, fb.string('IField'), fb.dyn(b.const('f64', AG_W * AG_FIELD1)))
    fb.op('Mov', dst=top, src=fb.string('IField+open'))
    fb.label('f1_d')
    # 2. base-kill Spacing Guild (MSupplyDrop needs ISpaceGuild 1; Guild-2 op factions in AG_GUILD2_FACS take 2 once >= AG_GUILD2_MIN_AG agents):
    # above opening Field/CHOAM, below IFaction+war / IFaction+asn / ILandsraad+bk
    bg_li = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=bg_li, src=b.const('i32', 0))
    bg_kv = _global_map(fb, b, cx, bks.PLAN_LEVEL)
    bg_lv = b.call('haxe.ds.ObjectMap.get', bg_kv, fb.dyn(1))
    fb.op('JNull', reg=bg_lv, offset='bkg_d')
    fb.op('SafeCast', dst=bg_li, src=bg_lv)
    fb.op('JSLt', a=bg_li, b=b.const('i32', 2), offset='bkg_d')
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('ISpaceGuild')), offset='bkg_d')
    bg_sp = b.call('ent.Faction.get_spyManager', 1)
    fb.op('JNull', reg=bg_sp, offset='bkg_d')
    bg_as = fb.reg(gaf_r)
    fb.op('Call2', dst=bg_as, fun=gaf.findex.value, arg0=fb.string('ISpaceGuild'), arg1=tnul)
    bg_n = _guild_target(fb, b, cx, 1, bg_sp, kind)
    fb.op('JSGte', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', bg_sp, bg_as),
          b=bg_n, offset='bkg_d')
    b.call('haxe.ds.StringMap.set', res, fb.string('ISpaceGuild'), fb.dyn(b.const('f64', AG_W * AG_GUILD)))
    fb.op('Mov', dst=top, src=fb.string('ISpaceGuild+bk'))
    fb.label('bkg_d')
    # 2b. War IFaction Intel farming (+3/+5 Intel/day per agent): when bkv >= 2, no active assassination on us,
    # ILandsraad >= land_n, ISpaceGuild >= _guild_target, IField >= 1, IChoam >= 1 (for CHOAM-loadout factions),
    # Intel < AG_WAR_INT_CAP, and at war with a rival, steer up to AG_WAR_INT_N agents onto IFaction so base-kill
    # members fund 500-Intel MDefenseSabotage without starving IField or IChoam to 0.
    land_n = emit_tessia_agent_target(fb, b, cx, 1, AG_LAND_N)
    fb.op('JSLt', a=bg_li, b=b.const('i32', 2), offset='wi_d')
    _assassination(fb, b, 1, 'wi_na')
    fb.op('JAlways', offset='wi_d')
    fb.label('wi_na')
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('IFaction')), offset='wi_d')
    fb.op('JSGte', a=b.call('ent.Faction.getResource', 1, b.const('i32', RES_INTEL)),
          b=b.const('f64', AG_WAR_INT_CAP), offset='wi_d')
    wi_sp = b.call('ent.Faction.get_spyManager', 1)
    fb.op('JNull', reg=wi_sp, offset='wi_d')
    fb.op('JSLt', a=nf, b=b.const('i32', 1), offset='wi_d')
    wi_la = fb.reg(gaf_r)
    fb.op('Call2', dst=wi_la, fun=gaf.findex.value, arg0=fb.string('ILandsraad'), arg1=tnul)
    fb.op('JSLt', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', wi_sp, wi_la),
          b=land_n, offset='wi_d')
    wi_ga = fb.reg(gaf_r)
    fb.op('Call2', dst=wi_ga, fun=gaf.findex.value, arg0=fb.string('ISpaceGuild'), arg1=tnul)
    wi_gn = _guild_target(fb, b, cx, 1, wi_sp, kind)
    fb.op('JSLt', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', wi_sp, wi_ga),
          b=wi_gn, offset='wi_d')
    wi_co = _uid('wico')
    for cf in AG_CHOAM_FACS:
        fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(fb.string(cf))), b=b.const('i32', 0), offset=wi_co + 'c')
    fb.op('JAlways', offset=wi_co)
    fb.label(wi_co + 'c')
    fb.op('Call2', dst=asg, fun=gaf.findex.value, arg0=fb.string('IChoam'), arg1=tnul)
    fb.op('JSLte', a=b.call('logic.faction.SpyManager.getNbSlots', wi_sp, asg), b=b.const('i32', 0), offset=wi_co)
    fb.op('JSLt', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', wi_sp, asg),
          b=b.const('i32', 1), offset='wi_d')
    fb.label(wi_co)
    wi_fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=wi_fs, offset='wi_d')
    wi_war = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=wi_war, value=False)
    wi_cnt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=wi_cnt, src=b.const('i32', 0))
    wi_fa = fb.reg(gaf_r)
    wi_i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=wi_i, src=b.const('i32', 0))
    b.loop_head('wi_l')
    fb.op('JSGte', a=wi_i, b=b.field(wi_fs, 'length'), offset='wi_ld')
    wi_f = b.cast(b.call('hl.types.ArrayObj.getDyn', wi_fs, wi_i), 'ent.Faction')
    fb.op('Incr', dst=wi_i)
    fb.op('JNull', reg=wi_f, offset='wi_l')
    fb.op('JEq', a=wi_f, b=1, offset='wi_l')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 1, wi_f), offset='wi_l')
    fb.op('Bool', dst=wi_war, value=True)
    fb.op('Call2', dst=wi_fa, fun=gaf.findex.value, arg0=fb.string('IFaction'), arg1=wi_f)
    fb.op('Add', dst=wi_cnt, a=wi_cnt, b=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', wi_sp, wi_fa))
    fb.op('JAlways', offset='wi_l')
    fb.label('wi_ld')
    fb.op('JFalse', cond=wi_war, offset='wi_d')
    fb.op('JSGte', a=wi_cnt, b=b.const('i32', AG_WAR_INT_N), offset='wi_d')
    b.call('haxe.ds.StringMap.set', res, fb.string('IFaction'), fb.dyn(b.const('f64', AG_W * AG_WAR_INT)))
    fb.op('Mov', dst=top, src=fb.string('IFaction+war'))
    fb.label('wi_d')
    # 3. assassination of a racer (asnrace.py, map ASN_TARGET): the Faction category on the target gets the next agents until
    # it holds ASN_FAC_AGENTS (level 3, `Assassination` needs it; the agents there also produce Intel per day). Above the
    # loadout ranks, opening Field, and Guild, below the kit's Landsraad; Atreides keeps its Cease Fire agents (AG_LAND_N on
    # Landsraad) first. Once IFaction holds >= 1 agent, any category in ASN_OTHER_CATS currently at 0 assigned agents is also
    # boosted to AG_W * AG_ASN so all 5 Assassination requirements fill instead of starving level-1 slots.
    ar_t = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(1)), 'ent.Faction')
    fb.op('JNull', reg=ar_t, offset='ar_d')
    ar_spm = b.call('ent.Faction.get_spyManager', 1)
    fb.op('JNull', reg=ar_spm, offset='ar_d')
    ar_fa = fb.reg(gaf_r)
    fb.op('Call2', dst=ar_fa, fun=gaf.findex.value, arg0=fb.string('IFaction'), arg1=ar_t)
    ar_fn = b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', ar_spm, ar_fa)
    ar_n = emit_tessia_agent_target(fb, b, cx, 1, ASN_FAC_AGENTS)
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('IFaction')), offset='ar_oth')
    fb.op('JSGte', a=ar_fn, b=ar_n, offset='ar_oth')
    fb.op('JSGte', a=ar_fn, b=b.call('logic.faction.SpyManager.getNbSlots', ar_spm, ar_fa), offset='ar_oth')  # wait for InfiltrationCells to open slots 2-3 on target instead of dumping agents on wrong rivals
    ar_k = b.cast(fb.get(1, 'kind'), 'String')
    fb.op('JNull', reg=ar_k, offset='ar_go')
    fb.op('JNotEq', a=b.call('String.__compare', ar_k, fb.dyn(fb.string('Atreides'))), b=b.const('i32', 0), offset='ar_go')
    ar_la = fb.reg(gaf_r)
    fb.op('Call2', dst=ar_la, fun=gaf.findex.value, arg0=fb.string('ILandsraad'), arg1=tnul)
    fb.op('JSLt', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', ar_spm, ar_la),
          b=b.const('i32', AG_LAND_N), offset='ar_oth')
    fb.label('ar_go')
    b.call('haxe.ds.StringMap.set', res, fb.string('IFaction'), fb.dyn(b.const('f64', AG_W * AG_ASN)))
    fb.op('Mov', dst=top, src=fb.string('IFaction+asn'))
    fb.label('ar_oth')
    fb.op('JSLt', a=ar_fn, b=b.const('i32', 1), offset='ar_d')
    ar_oa = fb.reg(gaf_r)
    for cat, req_lvl in ASN_OTHER_CATS:
        os = _uid('aro')
        fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string(cat)), offset=os)
        fb.op('Call2', dst=ar_oa, fun=gaf.findex.value, arg0=fb.string(cat), arg1=tnul)
        fb.op('JSGte', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', ar_spm, ar_oa),
              b=b.const('i32', req_lvl), offset=os)
        b.call('haxe.ds.StringMap.set', res, fb.string(cat), fb.dyn(b.const('f64', AG_W * AG_ASN)))
        fb.op('Mov', dst=top, src=fb.string(cat + '+asn'))
        fb.label(os)
    fb.label('ar_d')
    # 4. base-kill Landsraad kit preparer & L2 retention during disrupt/intervene (highest priority below Counter-Intel
    # survival; stays active across wave-recovery dips via bks.PREV_TGT AND protects an already-earned ILandsraad l>=2
    # while PLAN_LEVEL >= 1 so temporary intervene -> disrupt -> intervene dips never decay ILandsraad 2 -> 0)
    bkwhy = fb.reg(cx.t('String'))
    fb.op('Mov', dst=bkwhy, src=fb.string('have'))
    bkl_keep = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=bkl_keep, value=False)
    bkl = fb.reg(cx.t('ent.Faction'))
    fb.op('Null', dst=bkl)
    fb.op('JSLt', a=bg_li, b=b.const('i32', 1), offset='bkl_t')
    fb.op('JSLt', a=land_level(fb, b, cx, 1), b=land_n, offset='bkl_t')
    fb.op('Bool', dst=bkl_keep, value=True)
    fb.op('JAlways', offset='bkl_sp')
    fb.label('bkl_t')
    fb.op('Mov', dst=bkl, src=_land_target(fb, b, cx, st, 1, 'agl'))
    fb.label('bkl_sp')
    basg = fb.reg(gaf_r)
    fb.op('Call2', dst=basg, fun=gaf.findex.value, arg0=fb.string('ILandsraad'), arg1=tnul)
    bspm = b.call('ent.Faction.get_spyManager', 1)
    fb.op('JNull', reg=bspm, offset='agl')
    bmy = b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', bspm, basg)
    fb.op('JSGte', a=bmy, b=land_n, offset='bkl_x')  # ours already (check before `noslot`!)
    fb.op('Mov', dst=bkwhy, src=fb.string('noslot'))
    fb.op('JFalse', cond=b.call('haxe.ds.StringMap.exists', res, fb.string('ILandsraad')), offset='bkl_x')
    fb.op('JTrue', cond=bkl_keep, offset='bkl_go')
    fb.op('Mov', dst=bkwhy, src=fb.string('notme'))
    kit_preparer(fb, b, cx, st, 1, bkl, 'bkl_fb')
    fb.op('JAlways', offset='bkl_go')
    fb.label('bkl_fb')
    _partner_has_land_or_kit(fb, b, cx, st, 1, bkl, 'bkl_x')
    fb.label('bkl_go')
    b.call('haxe.ds.StringMap.set', res, fb.string('ILandsraad'), fb.dyn(b.const('f64', AG_W * AG_BK)))
    fb.op('Mov', dst=top, src=fb.string('ILandsraad+bk'))
    _throttle(fb, b, cx, 'bkland', 1, 60, 'agl')
    _log_ev(fb, b, cx, helpers, 'bkland', [('f', fb.get(1, 'kind')), ('lvl', fb.dyn(bmy))])
    fb.op('JAlways', offset='agl')
    fb.label('bkl_x')
    _throttle(fb, b, cx, 'bklandx', 1, 120, 'agl')
    _log_ev(fb, b, cx, helpers, 'bklandx', [('f', fb.get(1, 'kind')), ('why', bkwhy)])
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
    lan_n = fb.reg(cx.t('i32'))  # agents on Landsraad right now (before this agent is placed): the trace of one re-pick pass
    fb.op('Mov', dst=lan_n, src=b.const('i32', 0))
    lan_t = fb.reg(gaf_a[1])
    fb.op('Null', dst=lan_t)
    lan_a = fb.reg(cx.code.types[gaf.type.value].definition.ret.value)
    fb.op('Call2', dst=lan_a, fun=gaf.findex.value, arg0=fb.string('ILandsraad'), arg1=lan_t)
    fb.op('Mov', dst=lan_n, src=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', agsp, lan_a))
    _log_ev(fb, b, cx, helpers, 'opag', [('f', fb.get(1, 'kind')), ('top', top),
                                         ('ag', fb.dyn(b.call('logic.faction.SpyManager.getCurrentAgentsNb', agsp))),
                                         ('la', fb.dyn(lan_n))])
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




AG_LAND_N = 2   # agents the loadout wants on Landsraad (Cease Fire and Defense Breaches need level 2 = 2 agents there)


AG_GUILD_N = 1  # agents a level >= 2 base-kill member needs on Spacing Guild (MSupplyDrop requires Guild 1)


AG_GUILD2_N = 2  # agents a level >= 2 base-kill member with a Guild-2 loadout op needs on Spacing Guild
AG_GUILD2_MIN_AG = 6  # minimum total agents before boosting Spacing Guild to 2 (keeps IField 1 & IChoam 1 staffed at 4-5 agents)


_GUILD2_OPS = frozenset(
    r['id'] for r in game_rows('mission')
    if any(q.get('category') == 'ISpaceGuild' and q.get('level', 0) >= 2 for q in r.get('requiredLevels', []))
)
AG_GUILD2_FACS = tuple(
    fk for fk, ws in WANTS.items()
    if any(mid in _GUILD2_OPS for mid, _ in ws)
)  # data-derived from WANTS + mission.requiredLevels (e.g. Smugglers MSmugglingOperation, Harkonnen MToxicVapors)


def _guild_target(fb, b, cx, fac, spm, kind):
    """i32 reg: AG_GUILD2_N for factions whose WANTS include a Spacing Guild >= 2 op once total agents >= AG_GUILD2_MIN_AG, else AG_GUILD_N (reduced by Tessia, min 1)."""
    tgt = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=tgt, src=b.const('i32', AG_GUILD_N))
    done = _uid('g2d')
    fb.op('JNull', reg=kind, offset=done)
    fb.op('JNull', reg=spm, offset=done)
    fb.op('JSLt', a=b.call('logic.faction.SpyManager.getCurrentAgentsNb', spm), b=b.const('i32', AG_GUILD2_MIN_AG), offset=done)
    for fk in AG_GUILD2_FACS:
        sk = _uid('g2')
        fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string(fk))), b=b.const('i32', 0), offset=sk)
        fb.op('Mov', dst=tgt, src=b.const('i32', AG_GUILD2_N))
        fb.op('JAlways', offset=done)
        fb.label(sk)
    fb.label(done)
    return emit_tessia_agent_target(fb, b, cx, fac, tgt)


AG_DONORS = [('ICounterIntel', 0), ('IField', AG_AUTH_N), ('IChoam', 1), ('ISpaceGuild', 1), ('IField', AG_AUTH_LATE_N)]   # (category, agents it keeps), first donor first: drains excess Field > 2, CHOAM > 1, Guild > 1 before dropping Field 2 -> 1 as last resort for Landsraad L2


AG_GUILD_DONORS = [('ICounterIntel', 0), ('IField', AG_AUTH_N), ('IChoam', 1), ('IField', 1)]   # donors for Spacing Guild 1 (drains excess Field > 2 and CHOAM > 1 first, then Field down to 1 so MGearSabotage stays unlocked; never takes Landsraad)


AG_ASN_DONORS = [('ICounterIntel', 0), ('IField', AG_AUTH_N), ('IChoam', 1), ('ISpaceGuild', 1), ('IField', AG_AUTH_LATE_N)]   # donors to fill newly opened IFaction slots on ASN_TARGET (never touches ILandsraad; keeps all ASN_OTHER_CATS >= 1)


AG_FIELD_DONORS = [('ICounterIntel', 0), ('IChoam', 1), ('ISpaceGuild', 2)]   # donors when Authority prod is low (au < AG_AUTH_AU_CAP) and IField < 2: never touches ILandsraad, IFaction, ISpaceGuild <= 2, or IChoam <= 1


AG_LAND_HARD_DONORS = [('IChoam', 0), ('IField', 0)]  # last-resort donors for base-kill ILandsraad L2 when all gentle donors sit at floor 1 and !is_asn (never touches ISpaceGuild <= 1 so MSupplyDrop stays online)


def _emit_faction_donor(fb, b, cx, helpers, fac, spm, gaf, gaf_r, nb_on, target, have, flags, is_asn, allow_asn=False):
    """Pull one agent from an IFaction slot onto `target`, logging `agmove`. Skips `ASN_TARGET` unless `allow_asn`
    is True (and always skips the active `assassinationTarget` while `is_asn` is True)."""
    u = _uid('kfd')
    done = u + 'd'
    fs = b.cast(fb.get(_state(fb, b, cx), 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset=done)
    asn_t = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(fac)), 'ent.Faction')
    cur_t = b.field(0, 'assassinationTarget')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(u)
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset=done)
    f = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=f, offset=u)
    fb.op('JEq', a=f, b=fac, offset=u)
    if not allow_asn:
        na = u + 'a'
        fb.op('JNull', reg=asn_t, offset=na)
        fb.op('JEq', a=f, b=asn_t, offset=u)
        fb.label(na)
    nb = u + 'b'
    fb.op('JFalse', cond=is_asn, offset=nb)
    fb.op('JNull', reg=cur_t, offset=nb)
    fb.op('JEq', a=f, b=cur_t, offset=u)
    fb.label(nb)
    dn = fb.reg(gaf_r)
    fb.op('Call2', dst=dn, fun=gaf.findex.value, arg0=fb.string('IFaction'), arg1=f)
    fb.op('JSLte', a=b.call(nb_on, spm, dn), b=b.const('i32', 0), offset=u)
    ag = b.call('logic.ai.Spying.getRandomAgentInAssignment', 0, fb.string('IFaction'), f)
    fb.op('JNull', reg=ag, offset=u)
    b.call('logic.faction.Agent.assign', ag, target, *flags)
    now = b.call(nb_on, spm, target)
    fb.op('JSLte', a=now, b=have, offset=u)
    _log_ev(fb, b, cx, helpers, 'agmove', [('f', fb.get(fac, 'kind')), ('src', 'IFaction'), ('n', fb.dyn(now))])
    fb.op('JAlways', offset='end')
    fb.label(done)


def build_agent_kick(cx, helpers, new_ids):
    """agent-kick: Spying.checkAgentAssignments (the call in regularUpdate) -> wrapper that moves one agent onto Landsraad.
    Vanilla moves a placed agent only in `rerollAgentAssignments` (every AI_Spying_RerollAgents_Cooldown_Days = 300 s on
    Hard / Insane), which unassigns all of them and re-picks one per call. Killplan 040226: 11 forced rerolls (the first
    design of this wrapper) re-ran that pass and none raised Atreides' Landsraad above 1 agent, though the re-pick order
    (agent-steer rows `opag`) put Landsraad first; the decompile (getRawLevelCap = sum of the category's agents' attribute
    1256, level = its rounded value) leaves only the agent count on the category to change. So the wrapper does it: when
    the faction wants Landsraad (Atreides always, for Cease Fire; any other faction while it is the base-kill kit
    preparer, designate.kit_preparer) and fewer than min(AG_LAND_N, slots) agents are on it, the first donor category in
    AG_DONORS that keeps more agents than its floor gives one (`Spying.getRandomAgentInAssignment`, then `Agent.assign`
    with every flag null, exactly the AI's own call; Agent_AssignCooldown is 0). The level follows the agent count, so
    it is held even through the 300 s reroll: the reroll unassigns and re-picks inside one call, and the level only
    walks toward its target per tick (getInfiltrationIncrease), so a restored count never shows as a dip. Row `opag`'s
    `la` is read inside that pass, before each pick: 0 on the first rows is the unassign, not the held state (050737:
    la 0 -> 2 in every pass, ophold level Landsraad >= 2 from g308 to the end, Cease Fire held). Row `agmove` (f, src, n: agents on Landsraad
    after) per move; nothing logs when no donor can give. A vanilla faction (VANILLA_FACTIONS) reaches vanilla."""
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
    spm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=spm, offset='end')
    is_asn = b.call('logic.faction.SpyManager.isAssassinating', spm)
    gaf = cx.fn('$HSpying.getAssignmentFromInfiltration')
    gaf_a = [a_.value for a_ in cx.code.types[gaf.type.value].definition.args]
    gaf_r = cx.code.types[gaf.type.value].definition.ret.value
    tn = fb.reg(gaf_a[1])
    fb.op('Null', dst=tn)
    nb_slots = 'logic.faction.SpyManager.getNbSlots'
    nb_on = 'logic.faction.SpyManager.getNbAgentsAssignedOnSlot'
    nofac = fb.reg(cx.code.types[cx.fn('logic.ai.Spying.getRandomAgentInAssignment').type.value].definition.args[2].value)
    fb.op('Null', dst=nofac)
    asg_fn = cx.fn('logic.faction.Agent.assign')
    flags = []  # assign's five optional flags, all null as in the AI's own calls
    for t_ in [a_.value for a_ in cx.code.types[asg_fn.type.value].definition.args][2:]:
        r_ = fb.reg(t_)
        fb.op('Null', dst=r_)
        flags.append(r_)
    land_n = emit_tessia_agent_target(fb, b, cx, fac, AG_LAND_N)
    # Atreides always wants Landsraad 2 (Cease Fire, AGENT_CATS rank 0); another faction only as the kit preparer (own plan
    # level >= 2 or valid remembered front bks.PREV_TGT during wave recovery, designate.kit_preparer); non-preparer level >= 2
    # members still fall through to `gchk` for Spacing Guild 1 (MSupplyDrop)
    nat = _uid('kna')
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fb.get(fac, 'kind'), 'String'), fb.dyn(fb.string('Atreides'))),
          b=b.const('i32', 0), offset=nat)
    fb.op('JAlways', offset='lchk')
    fb.label(nat)
    kst = _state(fb, b, cx)
    # Protect already-earned ILandsraad l>=2 during active leader disrupt/intervene (PLAN_LEVEL >= 1)
    kl_keep = _uid('klk')
    bks.plan_level_below(fb, b, cx, fac, 1, kl_keep)
    fb.op('JSGte', a=land_level(fb, b, cx, fac), b=land_n, offset='lchk')
    fb.label(kl_keep)
    bkl = _land_target(fb, b, cx, kst, fac, 'achk')
    kit_preparer(fb, b, cx, kst, fac, bkl, 'lk_fb')
    fb.op('JAlways', offset='lchk')
    fb.label('lk_fb')
    _partner_has_land_or_kit(fb, b, cx, kst, fac, bkl, 'gchk')
    fb.label('lchk')
    land = fb.reg(gaf_r)
    fb.op('Call2', dst=land, fun=gaf.findex.value, arg0=fb.string('ILandsraad'), arg1=tn)
    want = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=want, src=b.call(nb_slots, spm, land))
    fb.op('JSLte', a=want, b=b.const('i32', 0), offset='gchk')  # no Landsraad slot
    w2 = _uid('kw')
    fb.op('JSLte', a=want, b=land_n, offset=w2)
    fb.op('Mov', dst=want, src=land_n)
    fb.label(w2)
    have = b.call(nb_on, spm, land)
    fb.op('JSGte', a=have, b=want, offset='gchk')  # the level's target follows the agent count (the level itself climbs ~1 per 150-300 s): enough already
    for cat, floor in AG_DONORS:
        nx = _uid('kd')
        if cat == 'ICounterIntel':
            ci_ok = _uid('kci')
            _assassination(fb, b, fac, ci_ok)
            fb.op('JAlways', offset=nx)
            fb.label(ci_ok)
        dn = fb.reg(gaf_r)
        fb.op('Call2', dst=dn, fun=gaf.findex.value, arg0=fb.string(cat), arg1=tn)
        cur_n = b.call(nb_on, spm, dn)
        fb.op('JSLte', a=cur_n, b=b.const('i32', floor), offset=nx)  # it keeps its floor
        if floor < 1:  # while assassinating, never pull any donor category below 1 agent
            fl_ok = _uid('kfl')
            fb.op('JFalse', cond=is_asn, offset=fl_ok)
            fb.op('JSLte', a=cur_n, b=b.const('i32', 1), offset=nx)
            fb.label(fl_ok)
        ag = b.call('logic.ai.Spying.getRandomAgentInAssignment', 0, fb.string(cat), nofac)
        fb.op('JNull', reg=ag, offset=nx)
        b.call('logic.faction.Agent.assign', ag, land, *flags)
        now = b.call(nb_on, spm, land)
        fb.op('JSLte', a=now, b=have, offset=nx)  # the engine refused: the next donor
        _log_ev(fb, b, cx, helpers, 'agmove', [('f', fb.get(fac, 'kind')), ('src', cat), ('n', fb.dyn(now))])
        fb.op('JAlways', offset='end')
        fb.label(nx)
        if cat == 'ICounterIntel':
            _emit_faction_donor(fb, b, cx, helpers, fac, spm, gaf, gaf_r, nb_on, land, have, flags, is_asn)
    # Last-resort base-kill ILandsraad L2 pull (breaks Match #46 4/5-agent `noslot` lockout when all gentle donors
    # sit at floor 1): gated on PLAN_LEVEL >= 2 so Atreides at PLAN_LEVEL < 2 never drains IChoam/IField for Cease Fire;
    # pulls from IChoam (1->0), speculative IFaction(ASN_TARGET), or IField (1->0) while !is_asn, keeping ISpaceGuild >= 1.
    fb.op('JTrue', cond=is_asn, offset='gchk')
    bks.plan_level_below(fb, b, cx, fac, 2, 'gchk')
    fb.op('JSLt', a=b.call('logic.faction.SpyManager.getCurrentAgentsNb', spm), b=b.const('i32', 2), offset='gchk')
    for cat, floor in AG_LAND_HARD_DONORS:
        nx = _uid('kdh')
        dn = fb.reg(gaf_r)
        fb.op('Call2', dst=dn, fun=gaf.findex.value, arg0=fb.string(cat), arg1=tn)
        cur_n = b.call(nb_on, spm, dn)
        fb.op('JSLte', a=cur_n, b=b.const('i32', floor), offset=nx)
        ag = b.call('logic.ai.Spying.getRandomAgentInAssignment', 0, fb.string(cat), nofac)
        fb.op('JNull', reg=ag, offset=nx)
        b.call('logic.faction.Agent.assign', ag, land, *flags)
        now = b.call(nb_on, spm, land)
        fb.op('JSLte', a=now, b=have, offset=nx)
        _log_ev(fb, b, cx, helpers, 'agmove', [('f', fb.get(fac, 'kind')), ('src', cat), ('n', fb.dyn(now))])
        fb.op('JAlways', offset='end')
        fb.label(nx)
        if cat == 'IChoam':
            _emit_faction_donor(fb, b, cx, helpers, fac, spm, gaf, gaf_r, nb_on, land, have, flags, is_asn, allow_asn=True)
    # Spacing Guild for any level >= 2 base-kill campaign member (1 for MSupplyDrop; 2 for AG_GUILD2_FACS Guild-2 ops):
    # once Landsraad is satisfied (or not wanted), move one excess agent onto ISpaceGuild until it holds min(slots, target)
    fb.label('gchk')
    glv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=glv, offset='achk')
    gli = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=gli, src=glv)
    fb.op('JSLt', a=gli, b=b.const('i32', 2), offset='achk')
    guild = fb.reg(gaf_r)
    fb.op('Call2', dst=guild, fun=gaf.findex.value, arg0=fb.string('ISpaceGuild'), arg1=tn)
    gwant = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=gwant, src=b.call(nb_slots, spm, guild))
    fb.op('JSLte', a=gwant, b=b.const('i32', 0), offset='achk')
    gtgt = _guild_target(fb, b, cx, fac, spm, b.cast(fb.get(fac, 'kind'), 'String'))
    gw2 = _uid('kgw')
    fb.op('JSLte', a=gwant, b=gtgt, offset=gw2)
    fb.op('Mov', dst=gwant, src=gtgt)
    fb.label(gw2)
    ghave = b.call(nb_on, spm, guild)
    fb.op('JSGte', a=ghave, b=gwant, offset='achk')
    for cat, floor in AG_GUILD_DONORS:
        nx = _uid('kgd')
        if cat == 'ICounterIntel':
            ci_ok = _uid('kgci')
            _assassination(fb, b, fac, ci_ok)
            fb.op('JAlways', offset=nx)
            fb.label(ci_ok)
        dn = fb.reg(gaf_r)
        fb.op('Call2', dst=dn, fun=gaf.findex.value, arg0=fb.string(cat), arg1=tn)
        cur_n = b.call(nb_on, spm, dn)
        fb.op('JSLte', a=cur_n, b=b.const('i32', floor), offset=nx)
        if floor < 1:  # while assassinating, never pull any donor category below 1 agent
            fl_ok = _uid('kgfl')
            fb.op('JFalse', cond=is_asn, offset=fl_ok)
            fb.op('JSLte', a=cur_n, b=b.const('i32', 1), offset=nx)
            fb.label(fl_ok)
        ag = b.call('logic.ai.Spying.getRandomAgentInAssignment', 0, fb.string(cat), nofac)
        fb.op('JNull', reg=ag, offset=nx)
        b.call('logic.faction.Agent.assign', ag, guild, *flags)
        gnow = b.call(nb_on, spm, guild)
        fb.op('JSLte', a=gnow, b=ghave, offset=nx)
        _log_ev(fb, b, cx, helpers, 'agmove', [('f', fb.get(fac, 'kind')), ('src', cat), ('n', fb.dyn(gnow))])
        fb.op('JAlways', offset='end')
        fb.label(nx)
        if cat == 'ICounterIntel':
            _emit_faction_donor(fb, b, cx, helpers, fac, spm, gaf, gaf_r, nb_on, guild, ghave, flags, is_asn)
    # Assassination race IFaction slot fill: once InfiltrationCells opens slots 2-3 on ASN_TARGET, immediately move
    # a spare agent into IFaction(ASN_TARGET) without waiting up to 600 s for vanilla's reroll (never touches ILandsraad).
    fb.label('achk')
    atgt = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ASN_TARGET), fb.dyn(fac)), 'ent.Faction')
    fb.op('JNull', reg=atgt, offset='fchk')
    aslot = fb.reg(gaf_r)
    fb.op('Call2', dst=aslot, fun=gaf.findex.value, arg0=fb.string('IFaction'), arg1=atgt)
    awant = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=awant, src=b.call(nb_slots, spm, aslot))
    fb.op('JSLte', a=awant, b=b.const('i32', 0), offset='fchk')
    asn_n = emit_tessia_agent_target(fb, b, cx, fac, ASN_FAC_AGENTS)
    aw2 = _uid('kaw')
    fb.op('JSLte', a=awant, b=asn_n, offset=aw2)
    fb.op('Mov', dst=awant, src=asn_n)
    fb.label(aw2)
    ahave = b.call(nb_on, spm, aslot)
    fb.op('JSGte', a=ahave, b=awant, offset='fchk')
    for cat, floor in AG_ASN_DONORS:
        nx = _uid('kad')
        if cat == 'ICounterIntel':
            ci_ok = _uid('kaci')
            _assassination(fb, b, fac, ci_ok)
            fb.op('JAlways', offset=nx)
            fb.label(ci_ok)
        dn = fb.reg(gaf_r)
        fb.op('Call2', dst=dn, fun=gaf.findex.value, arg0=fb.string(cat), arg1=tn)
        cur_n = b.call(nb_on, spm, dn)
        fb.op('JSLte', a=cur_n, b=b.const('i32', floor), offset=nx)
        if floor < 1:
            fl_ok = _uid('kafl')
            fb.op('JFalse', cond=is_asn, offset=fl_ok)
            fb.op('JSLte', a=cur_n, b=b.const('i32', 1), offset=nx)
            fb.label(fl_ok)
        ag = b.call('logic.ai.Spying.getRandomAgentInAssignment', 0, fb.string(cat), nofac)
        fb.op('JNull', reg=ag, offset=nx)
        b.call('logic.faction.Agent.assign', ag, aslot, *flags)
        anow = b.call(nb_on, spm, aslot)
        fb.op('JSLte', a=anow, b=ahave, offset=nx)
        _log_ev(fb, b, cx, helpers, 'agmove', [('f', fb.get(fac, 'kind')), ('src', cat), ('n', fb.dyn(anow))])
        fb.op('JAlways', offset='end')
        fb.label(nx)
        if cat == 'ICounterIntel':
            _emit_faction_donor(fb, b, cx, helpers, fac, spm, gaf, gaf_r, nb_on, aslot, ahave, flags, is_asn)
    # Arrakis (IField) Authority recovery: when Authority prod is low (aup < 6.5, or au < 200 & aup < 7.5) and
    # IField holds < min(slots, AG_AUTH_N), pull an agent from ICounterIntel / IChoam / excess ISpaceGuild (> 2)
    # without waiting up to 300s for vanilla's reroll (never touches ILandsraad, IFaction, or Guild <= 2).
    fb.label('fchk')
    _need_field_auth(fb, b, fac, 'end')
    fld = fb.reg(gaf_r)
    fb.op('Call2', dst=fld, fun=gaf.findex.value, arg0=fb.string('IField'), arg1=tn)
    fwant = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fwant, src=b.call(nb_slots, spm, fld))
    fb.op('JSLte', a=fwant, b=b.const('i32', 0), offset='end')
    fw2 = _uid('kfw')
    fb.op('JSLte', a=fwant, b=b.const('i32', AG_AUTH_N), offset=fw2)
    fb.op('Mov', dst=fwant, src=b.const('i32', AG_AUTH_N))
    fb.label(fw2)
    fhave = b.call(nb_on, spm, fld)
    fb.op('JSGte', a=fhave, b=fwant, offset='end')
    for cat, floor in AG_FIELD_DONORS:
        nx = _uid('kfd2')
        if cat == 'ICounterIntel':
            ci_ok = _uid('kfci')
            _assassination(fb, b, fac, ci_ok)
            fb.op('JAlways', offset=nx)
            fb.label(ci_ok)
        dn = fb.reg(gaf_r)
        fb.op('Call2', dst=dn, fun=gaf.findex.value, arg0=fb.string(cat), arg1=tn)
        cur_n = b.call(nb_on, spm, dn)
        fb.op('JSLte', a=cur_n, b=b.const('i32', floor), offset=nx)
        if floor < 1:  # while assassinating, never pull any donor category below 1 agent
            fl_ok = _uid('kffl')
            fb.op('JFalse', cond=is_asn, offset=fl_ok)
            fb.op('JSLte', a=cur_n, b=b.const('i32', 1), offset=nx)
            fb.label(fl_ok)
        ag = b.call('logic.ai.Spying.getRandomAgentInAssignment', 0, fb.string(cat), nofac)
        fb.op('JNull', reg=ag, offset=nx)
        b.call('logic.faction.Agent.assign', ag, fld, *flags)
        fnow = b.call(nb_on, spm, fld)
        fb.op('JSLte', a=fnow, b=fhave, offset=nx)
        _log_ev(fb, b, cx, helpers, 'agmove', [('f', fb.get(fac, 'kind')), ('src', cat), ('n', fb.dyn(fnow))])
        fb.op('JAlways', offset='end')
        fb.label(nx)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Call1', dst=void, fun=orig.findex.value, arg0=0)  # vanilla, outside any trap
    fb.op('Ret', ret=void)
    w = fb.build()
    new_ids.add(w)
    _redirect(cx, 'logic.ai.Spying.checkAgentAssignments', ['logic.ai.Spying.regularUpdate'], w, new_ids, arg=0, path=('@ai',))
    return 1
