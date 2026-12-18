"""The post-seat `block` gate, split from rules/councilsteer.py (docs/AI-POLICY.md "Council steering", "Governor race").
`emit_seat_unbeatable`: while the leader a deny is about already SITS on the Governor charter, a `block` click on another
charter is not about the slot of the Governor's own renewal: the engine adds a `LossOfRights` proposal to the agenda when the
chosen charter is not the Governor's (REVERSING "Agenda"), and a block is how the deniers get it there. The clicks are only
worth their Influence when that ballot can be won: the deniers' usable votes together, less what the clicks cost, must beat the
holder's usable votes + the tie-breaker. Govopen 073058: Atreides / Smugglers / Fremen paid ~190 Influence in 19 `block`
clicks on CouncilSpeaker / CouncilEye after Harkonnen's seat; at C2 LossOfRights was on the agenda (the clicks worked) but
they held 185 + 185 + 147 against Harkonnen's 896, every ballot was `lost` and trimmed to nothing, the holder won 83-56."""
from rules.common import *  # noqa: F401,F403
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
