"""The post-seat `block` gate, split from rules/councilsteer.py (docs/AI-POLICY.md "Council steering", "Governor race").
`emit_seat_unbeatable`: while the leader a deny is about already SITS on the Governor charter, a `block` click on another
charter is not about the slot of the Governor's own renewal: the engine adds a `LossOfRights` proposal to the agenda when the
chosen charter is not the Governor's (REVERSING "Agenda"), and a block is how the deniers get it there. The clicks are only
worth their Influence when that ballot can be won: the deniers' usable votes together, less what the clicks cost, must beat the
holder's usable votes + the tie-breaker. Govopen 073058: Atreides / Smugglers / Fremen paid ~190 Influence in 19 `block`
clicks on CouncilSpeaker / CouncilEye after Harkonnen's seat; at C2 LossOfRights was on the agenda (the clicks worked) but
they held 185 + 185 + 147 against Harkonnen's 896, every ballot was `lost` and trimmed to nothing, the holder won 83-56."""
from rules.common import *  # noqa: F401,F403
RULE_LOG_GROUP = 'councilgate'
from rules.ballotviews import _null_arg

LM = 'logic.state.LandsraadManager.'
RM = 'logic.state.ResolutionManager.'
CN_TIE = 9  # Landsraad_MinorHouses_MaxTieBreaker_Votes (the same number as councilsteer.CN_TIE_VOTES)


def emit_seat_unbeatable(fb, b, cx, lm, x, gk, tgf, facs, nf, cost, done):
    """Jumps to `done` when `tgf` (Faction register, the deny's public target) holds the Governor charter `gk` (String) and the
    other factions' usable votes (`getFactionSpendableVotes`: income + Influence, every living faction but `tgf` casts on
    LossOfRights as vanilla's interest 4 for `yes` says; an ally's backing of the holder is not modelled) less `cost` (f64
    register, the clicks `x` would pay: its Influence is its votes) do not beat `tgf`'s usable votes + CN_TIE + 1. Falls
    through otherwise, and when nobody holds the charter or another faction does (the race for the seat, not the tenure)."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    nulu = _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset=done)
    res = b.field(st, 'resolutions')
    fb.op('JNull', reg=res, offset=done)
    own = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=own, src=b.call(RM + 'getCharterOwner', res, gk))
    nseat = _uid('cnsn')
    fb.op('JNull', reg=own, offset=nseat)
    seat = _uid('cnss')
    fb.op('JEq', a=own, b=tgf, offset=seat)
    fb.op('JAlways', offset=nseat)
    fb.label(seat)
    pool, ut = fb.reg(f64), fb.reg(f64)
    oi = fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    lp, dn = (_uid(p) for p in ('cnsl', 'cnsd'))
    fb.op('Mov', dst=pool, src=zero)
    fb.op('Mov', dst=oi, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=oi, b=nf, offset=dn)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, oi), 'ent.Faction'))
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=y, offset=lp)
    fb.op('JEq', a=y, b=tgf, offset=lp)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=lp)  # eliminated: casts nothing
    fb.op('ToSFloat', dst=ut, src=b.call(LM + 'getFactionSpendableVotes', lm, y, nulu))
    fb.op('Add', dst=pool, a=pool, b=ut)
    fb.op('JAlways', offset=lp)
    fb.label(dn)
    fb.op('Sub', dst=pool, a=pool, b=cost)
    fb.op('ToSFloat', dst=ut, src=b.call(LM + 'getFactionSpendableVotes', lm, tgf, nulu))
    fb.op('Add', dst=ut, a=ut, b=b.const('f64', CN_TIE + 1))
    fb.op('JSGte', a=ut, b=pool, offset=done)  # the holder's ballot cannot be beaten: the clicks buy nothing
    fb.label(nseat)


def emit_deny_gov_target(fb, b, cx, lm, x, obj, gk, csk, tgf, facs, nf, tgt_c, need_out, ovr_out, done):
    """When `obj == 'deny'` and enemy `tgf` already holds `DuneGovernor` (`gk`), override `emit_outbid`'s charter target:
    1. If `tgf` also holds `CouncilSpeaker` and `canInvestOnCharter(x, 'CouncilSpeaker')`, target `'CouncilSpeaker'`
       to strip their `LossOfRights` reroll.
    2. Otherwise, if the coalition cannot beat `tgf` on `LossOfRights` (`pool <= tgf_votes + CN_TIE + 1`) and
       `canInvestOnCharter(x, gk)`, target `DuneGovernor` (`gk`) itself to force a revote / reset the 30-day timer.
    3. Otherwise leave `tgt_c` = `csk` and `ovr_out` = 0 (existing `csk` behavior).
    When priority 1 or 2 applies, sets `ovr_out = 1` and `need_out = max(CN_CHARTER_MIN, rival_top + 1) - cur`
    (jumping to `done` if `need_out <= 0`, i.e. the chosen target is already winning the next ballot slot)."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, one, zero = b.const('i32', 0), b.const('i32', 1), b.const('f64', 0)
    ret, chk_p2 = _uid('cndr'), _uid('cnd2')
    fb.op('JNotEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('deny'))), b=zi, offset=ret)
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset=ret)
    res = b.field(st, 'resolutions')
    fb.op('JNull', reg=res, offset=ret)
    own = b.call(RM + 'getCharterOwner', res, gk)
    fb.op('JNull', reg=own, offset=ret)
    fb.op('JNotEq', a=own, b=tgf, offset=ret)
    tval, cur, alt = (fb.reg(i32) for _ in range(3))
    # Priority 1: enemy Governor also holds CouncilSpeaker -> revote CouncilSpeaker to strip LossOfRights reroll
    sown = b.call(RM + 'getCharterOwner', res, fb.string('CouncilSpeaker'))
    fb.op('JNull', reg=sown, offset=chk_p2)
    fb.op('JNotEq', a=sown, b=tgf, offset=chk_p2)
    fb.op('JFalse', cond=b.call(LM + 'canInvestOnCharter', lm, x, fb.string('CouncilSpeaker')), offset=chk_p2)
    fb.op('Mov', dst=tgt_c, src=fb.string('CouncilSpeaker'))
    fb.op('Mov', dst=ovr_out, src=one)
    fb.op('Mov', dst=tval, src=b.const('i32', CN_CHARTER_MIN))
    fb.op('Add', dst=alt, a=b.call(LM + 'getCharterPriority', lm, gk), b=one)
    p1g, p1c = _uid('cn1g'), _uid('cn1c')
    fb.op('JSLte', a=alt, b=tval, offset=p1g)
    fb.op('Mov', dst=tval, src=alt)
    fb.label(p1g)
    fb.op('JNull', reg=csk, offset=p1c)
    fb.op('JEq', a=b.call('String.__compare', csk, fb.dyn(fb.string('CouncilSpeaker'))), b=zi, offset=p1c)
    fb.op('Add', dst=alt, a=b.call(LM + 'getCharterPriority', lm, csk), b=one)
    fb.op('JSLte', a=alt, b=tval, offset=p1c)
    fb.op('Mov', dst=tval, src=alt)
    fb.label(p1c)
    fb.op('Mov', dst=cur, src=b.call(LM + 'getCharterPriority', lm, tgt_c))
    fb.op('Sub', dst=need_out, a=tval, b=cur)
    fb.op('JSLte', a=need_out, b=zi, offset=done)
    fb.op('JAlways', offset=ret)
    # Priority 2: LossOfRights coalition gate fails -> revote DuneGovernor to reset 30-day timer / steal it
    fb.label(chk_p2)
    fb.op('JFalse', cond=b.call(LM + 'canInvestOnCharter', lm, x, gk), offset=ret)
    nulu = _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)
    pool, ut = fb.reg(f64), fb.reg(f64)
    oi = fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    lp, dn = _uid('cn2l'), _uid('cn2d')
    fb.op('Mov', dst=pool, src=zero)
    fb.op('Mov', dst=oi, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=oi, b=nf, offset=dn)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, oi), 'ent.Faction'))
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=y, offset=lp)
    fb.op('JEq', a=y, b=tgf, offset=lp)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=lp)
    fb.op('ToSFloat', dst=ut, src=b.call(LM + 'getFactionSpendableVotes', lm, y, nulu))
    fb.op('Add', dst=pool, a=pool, b=ut)
    fb.op('JAlways', offset=lp)
    fb.label(dn)
    fb.op('ToSFloat', dst=ut, src=b.call(LM + 'getFactionSpendableVotes', lm, tgf, nulu))
    fb.op('Add', dst=ut, a=ut, b=b.const('f64', CN_TIE + 1))
    fb.op('JSLt', a=ut, b=pool, offset=ret)  # coalition CAN win LossOfRights -> fall back to csk (Priority 3)
    fb.op('Mov', dst=tgt_c, src=gk)
    fb.op('Mov', dst=ovr_out, src=one)
    fb.op('Mov', dst=tval, src=b.const('i32', CN_CHARTER_MIN))
    p2c = _uid('cn2c')
    fb.op('JNull', reg=csk, offset=p2c)
    fb.op('Add', dst=alt, a=b.call(LM + 'getCharterPriority', lm, csk), b=one)
    fb.op('JSLte', a=alt, b=tval, offset=p2c)
    fb.op('Mov', dst=tval, src=alt)
    fb.label(p2c)
    fb.op('Mov', dst=cur, src=b.call(LM + 'getCharterPriority', lm, gk))
    fb.op('Sub', dst=need_out, a=tval, b=cur)
    fb.op('JSLte', a=need_out, b=zi, offset=done)
    fb.label(ret)
