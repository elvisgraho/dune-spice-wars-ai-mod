"""The Council Speaker's reroll of `LossOfRights` (docs/REVERSING.md "LossOfRights and its cancel"; 125938 C10).

Vanilla `Politics.checkSpeaker` (SpeakerReview, once per AI update until it commits; decompiled 2026-12-18): when
`HResolutions.canReroll(f, null)` and `LandsraadManager.speakerRerollRemainingForFaction(f)` > 0, it rerolls the
`LossOfRights` proposal only when `f` holds the GOVERNOR charter, then rerolls proposals picked by the faction's `aiType`
rows (`yesMeTypes` / `noOtherTypes` / `avoidTypes`, empty for LossOfRights). A Speaker that holds other charters but not the
Governor never rerolls it, although the resolution revokes every active charter at the start of the council (its effect
`Charters_LoseAllActive`): Atreides held the seat and the Speaker, Judge, Eye and Water Seller Union charters at C10 (g6004)
and LossOfRights stayed on the agenda (a 750-vote ballot against three factions without a charter, unwinnable).

`build_council_speaker` wraps `Politics.checkSpeaker`: before the original, an AI faction of ours (not a VANILLA_FACTIONS one)
that holds any charter of `getAvailableCharters` (the value LossOfRights takes from it: every charter it holds, with their
2000 Solari and 20 Standing first elections already paid, the Governor prerequisite and each charter's trait) and has a
reroll left rerolls the LossOfRights proposal through the engine's own `LandsraadManager.rerollResolution(res, f, null)`
(the call vanilla's `checkSpeaker` makes; the engine refuses a charter, the Governor's resolution or a committed faction).
Holding no charter, LossOfRights costs the faction nothing and it is left on the agenda (it may help the faction). The
vanilla body then runs unchanged, so the Governor holder's own reroll finds none left or none to do. Row `cnact` act `reroll`
(`r` LossOfRights, `n` the charters held, `res` the engine's EReason index: 1 = Success)."""
from rules.common import *  # noqa: F401,F403
RULE_LOG_GROUP = 'councilspk'
from rules.wrappers import _shell, _call_orig, _nul
from rules.ballotviews import _null_arg
from rules.vgate import vanilla_gate

LM = 'logic.state.LandsraadManager.'
RM = 'logic.state.ResolutionManager.'
SPEAKER = 'logic.ai.Politics.checkSpeaker'


def build_council_speaker(cx, helpers, new_ids):
    """Wrapper of `Politics.checkSpeaker` (module doc). Returns (original id, wrapper id)."""
    tid, args, ret_t, fb, b = _shell(cx, SPEAKER)
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    res = fb.reg(ret_t)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='sp_end')
    fa = b.as_a(b.call('logic.ai.AIModule.get_aiOwner', 0), 'ent.Faction', 'sp_end')
    fb.op('JNull', reg=fa, offset='sp_end')
    vanilla_gate(fb, b, fa, 'sp_end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='sp_end')
    lm = b.field(st, 'landsraad')
    fb.op('JNull', reg=lm, offset='sp_end')
    resm = b.field(st, 'resolutions')
    fb.op('JNull', reg=resm, offset='sp_end')
    # a reroll the engine allows: the attribute test and the count left (what vanilla's own body reads first)
    fb.op('JFalse', cond=b.call('$HResolutions.canReroll', fa, _nul(fb, cx.t('String'))), offset='sp_end')
    left = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=left, src=b.call(LM + 'speakerRerollRemainingForFaction', lm, fa))
    fb.op('JSLte', a=left, b=b.const('f64', 0), offset='sp_end')
    # the charters it holds: what LossOfRights takes
    av = b.call(RM + 'getAvailableCharters', resm)
    fb.op('JNull', reg=av, offset='sp_end')
    held, i = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=held, src=zi)
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('sp_cl')
    fb.op('JSGte', a=i, b=b.field(av, 'length'), offset='sp_cd')
    e = b.call('hl.types.ArrayObj.getDyn', av, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset='sp_cl')
    eid = fb.get(e, 'id')
    fb.op('JNull', reg=eid, offset='sp_cl')
    fb.op('JNotEq', a=b.call(RM + 'getCharterOwner', resm, b.cast(eid, 'String')), b=fa, offset='sp_cl')
    fb.op('Incr', dst=held)
    fb.op('JAlways', offset='sp_cl')
    fb.label('sp_cd')
    fb.op('JSLte', a=held, b=zi, offset='sp_end')
    # the LossOfRights proposal
    arr = b.cast(fb.get(lm, 'data', 'resolutionProposals', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset='sp_end')
    r, j = fb.reg(cx.t('logic.state.CouncilResolution')), fb.reg(i32)
    fb.op('Mov', dst=j, src=zi)
    b.loop_head('sp_pl')
    fb.op('JSGte', a=j, b=b.field(arr, 'length'), offset='sp_end')
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset='sp_pl')
    kind = b.cast(fb.get(r, 'kind'), 'String')
    fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('LossOfRights'))), b=zi, offset='sp_pl')
    er = fb.reg(i32)
    fb.op('EnumIndex', dst=er, value=b.call(LM + 'rerollResolution', lm, r, fa, _null_arg(fb, cx, LM + 'rerollResolution', 3)))
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fa, 'kind')), ('act', 'reroll'), ('r', 'LossOfRights'), ('n', held), ('res', er)])
    fb.label('sp_end')
    fb.end_try(g)
    _call_orig(fb, res, tid, len(args))
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    return tid, w


def build_council_speaker_observer(cx, helpers, new_ids):
    """Build the `checkSpeaker` wrapper and point its call site (`Politics.checkAction`, SpeakerReview) at it."""
    from rules.council.vote import _redirect
    tid, w = build_council_speaker(cx, helpers, new_ids)
    return {'council-speaker': _redirect(cx, tid, w, SPEAKER)}
