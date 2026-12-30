"""Council objective helpers (split out of rules/council.py, no behavior change): the Influence reserve reader
`inf_reserve`, the per-faction objective `_objective`, the Governor finish loader `gov_finish`, `_governor_kind` and the
small map / string helpers the council builders share (docs/AI-POLICY.md "Council steering")."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.ballotviews import _assess, _choice_faction, _faction_list, _choice_text, _null_arg, _same_choice, _tally, _judge_congress  # noqa: F401
from rules.wrappers import _nul
from rules.councilsteer import emit_watch, emit_outbid, CN_TIE_VOTES
from rules.councilinv import CN_DIL_RIVAL, emit_surplus_invest, emit_skip_own_charter, emit_choam_neg_contest  # noqa: F401
from rules.govlane import gov_lane
from rules.vgate import vanilla_gate

LM = 'logic.state.LandsraadManager.'
RM = 'logic.state.ResolutionManager.'
CN_HOLD_THREAT_MIN = 20  # rival investment on DuneGovernor / CouncilSpeaker that triggers sitting-Governor decoy defense


def _has_agenda_res(fb, b, cx, lm, kind_lit, no_lbl):
    """Fall through only when a council is currently open (`isInCouncil`) and `kind_lit` is on its agenda
    (`resolutionProposals`); otherwise jump to `no_lbl`. Keeps `dilute` from freezing non-dilution councils."""
    u = _uid('cnag')
    fb.op('JFalse', cond=b.call(LM + 'isInCouncil', lm), offset=no_lbl)
    arr = b.cast(fb.get(lm, 'data', 'resolutionProposals', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=no_lbl)
    n = b.field(arr, 'length')
    ai = fb.reg(cx.t('i32'))
    zi = b.const('i32', 0)
    fb.op('Mov', dst=ai, src=zi)
    b.loop_head(u + 'l')
    fb.op('JSGte', a=ai, b=n, offset=no_lbl)
    ar = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, ai), 'logic.state.CouncilResolution')
    fb.op('Incr', dst=ai)
    fb.op('JNull', reg=ar, offset=u + 'l')
    ak = fb.get(ar, 'kind')
    fb.op('JNull', reg=ak, offset=u + 'l')
    fb.op('JEq', a=b.call('String.__compare', b.cast(ak, 'String'), fb.dyn(fb.string(kind_lit))), b=zi, offset=u + 'y')
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'y')


def _clamp_sub(fb, b, dst, a, sub_b):
    """f64 `dst` = max(0.0, `a` - `sub_b`). Prevents negative Influence allowances from zeroing free standing votes."""
    zf = b.const('f64', 0)
    ok = _uid('csb')
    fb.op('Sub', dst=dst, a=a, b=sub_b)
    fb.op('JSGte', a=dst, b=zf, offset=ok)
    fb.op('Mov', dst=dst, src=zf)
    fb.label(ok)


def emit_post_vote_jump(fb, b, cng, want, obj, cap_lbl, trim_lbl):
    """Exit `cv_go`: a real objective ballot (`cng == 0` or `want > 0`) goes to `cap_lbl`; a no-op `cng` pass (`want <= 0`,
    e.g. DiplomaticCongresses already decided) restores `obj = 'none'` and falls through to `trim_lbl` so `cut`/`topup`/`lead`
    still run for the last voter."""
    zi = b.const('i32', 0)
    fb.op('JEq', a=cng, b=zi, offset=cap_lbl)
    fb.op('JSGt', a=want, b=zi, offset=cap_lbl)
    fb.op('Mov', dst=obj, src=fb.string('none'))
    fb.op('JAlways', offset=trim_lbl)


CN_WAR_CAP_SHARE = 0.85  # cap share ceiling when combining CN_RESERVE + WAR_RESERVE


def inf_reserve(fb, b, cx, fac, dst, objective=True):
    """f64 register `dst` = the Influence faction `fac` must keep for its council objective (CN_RESERVE), the war on
    the leader its plan names (WAR_RESERVE), and the pact on the attacker of its besieged main base (BREAK_RESERVE),
    0 when it has none. When both CN_RESERVE > 0 and WAR_RESERVE > 0 (and `objective=True`), combines them additively
    as `min(CN_RESERVE + WAR_RESERVE, CN_WAR_CAP_SHARE * inf_cap)` (falling back to `max` when `inf_cap <= 0`), then
    keeps BREAK_RESERVE in the outer `max`. The one reader other Influence spenders call."""
    zf = b.const('f64', 0)
    fb.op('Mov', dst=dst, src=zf)
    done = _uid('cnrs')
    if objective:  # False: the chests alone (the objective's reserve has no use this council)
        _map_val(fb, b, cx, _global_map(fb, b, cx, CN_RESERVE), fac, done, dst=dst)
    fb.label(done)
    # the war chest (WAR_RESERVE): the quote of the war on the leader our plan names, until it is declared.
    # When both CN_RESERVE > 0 and WAR_RESERVE > 0, reserve min(CN_RESERVE + WAR_RESERVE, 0.85 * inf_cap) so council
    # votes preserve the war-declaration chest (falling back to max if inf_cap <= 0 or either reserve is 0).
    war, wdone = fb.reg(cx.t('f64')), _uid('cnrw')
    _map_val(fb, b, cx, _global_map(fb, b, cx, WAR_RESERVE), fac, wdone, dst=war)
    if objective:
        wmax = _uid('cnwm')
        fb.op('JSLte', a=war, b=zf, offset=wdone)
        fb.op('JSLte', a=dst, b=zf, offset=wmax)
        mxi = b.call('ent.Faction.getMaxResStock', fac, fb.string('Influence'))
        fb.op('JNull', reg=mxi, offset=wmax)
        cap = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=cap, src=mxi)
        fb.op('JSLte', a=cap, b=zf, offset=wmax)
        fb.op('Mul', dst=cap, a=cap, b=_ratio(fb, b, CN_WAR_CAP_SHARE))
        fb.op('Add', dst=dst, a=dst, b=war)
        fb.op('JSLte', a=dst, b=cap, offset=wdone)
        fb.op('Mov', dst=dst, src=cap)
        fb.op('JAlways', offset=wdone)
        fb.label(wmax)
        fb.op('JSLte', a=war, b=dst, offset=wdone)
        fb.op('Mov', dst=dst, src=war)
    else:
        fb.op('JSLte', a=war, b=dst, offset=wdone)
        fb.op('Mov', dst=dst, src=war)
    fb.label(wdone)
    # the break chest (BREAK_RESERVE): a besieged main base keeps the price of the pact on its cheapest attacker (rules/peace.py)
    brk, bdone = fb.reg(cx.t('f64')), _uid('cnrb')
    _map_val(fb, b, cx, _global_map(fb, b, cx, BREAK_RESERVE), fac, bdone, dst=brk)
    fb.op('JSLte', a=brk, b=dst, offset=bdone)
    fb.op('Mov', dst=dst, src=brk)
    fb.label(bdone)
    return dst


def _pair_map(fb, b, cx, name, fac):
    """ObjectMap key -> value for faction `fac` under global map `name` (created when missing). Lives here because
    rules/pairs.py imports this module (and re-exports it for dmz / strat / peace)."""
    outer = _global_map(fb, b, cx, name)
    got = b.call('haxe.ds.ObjectMap.get', outer, fb.dyn(fac))
    inner = fb.reg(cx.t('haxe.ds.ObjectMap'))
    have, done = _uid('pmh'), _uid('pmd')
    fb.op('JNotNull', reg=got, offset=have)
    fb.op('New', dst=inner)
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=cx.fn('haxe.ds.$ObjectMap.__constructor__').findex.value, arg0=inner)
    b.call('haxe.ds.ObjectMap.set', outer, fb.dyn(fac), fb.dyn(inner))
    fb.op('JAlways', offset=done)
    fb.label(have)
    fb.op('Mov', dst=inner, src=b.cast(got, 'haxe.ds.ObjectMap'))
    fb.label(done)
    return inner


def _mstr(fb, b, m, key, dst, missing):
    """dst (String register) = map `m`[key]; jump to `missing` when absent."""
    v = b.call('haxe.ds.ObjectMap.get', m, fb.dyn(key))
    fb.op('JNull', reg=v, offset=missing)
    fb.op('Mov', dst=dst, src=b.cast(v, 'String'))


def _ne(fb, b, s, lit, skip):
    """Jump to `skip` unless String register `s` equals the literal `lit`."""
    fb.op('JNotEq', a=b.call('String.__compare', s, fb.dyn(fb.string(lit))), b=b.const('i32', 0), offset=skip)


def skip_unwinnable_governor(fb, b, cx, x, lm, facs, nf, skip, helpers=None):
    """Public forecast for an eligible challenger, before any faction invests. Assume a prospective
    leader faces all living rivals. Conditioning on the current leader would make the forecast
    oscillate as the candidate gains and loses the lead (govlead 054923).
    When `gov_lane == 1`, relax the vote wall to `max_rival + 0.5 * sum_other_rivals` (`0.5 * (opp + mxo)`)
    instead of `sum_all_rivals + 20` so a Political-pursuing house is not permanently locked out."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    lp, dn, nc, gl_n, gl_d = (_uid(p) for p in ('cnhl', 'cnhd', 'cnhc', 'cnhg', 'cnhf'))
    opp, mxo, ut, inf0, cv, per = (fb.reg(f64) for _ in range(6))
    oi, gl = fb.reg(i32), fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    nulu = _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)
    fb.op('Mov', dst=opp, src=zero)
    fb.op('Mov', dst=mxo, src=zero)
    fb.op('Mov', dst=oi, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=oi, b=nf, offset=dn)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, oi), 'ent.Faction'))
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=y, offset=lp)
    fb.op('JEq', a=y, b=x, offset=lp)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=lp)  # eliminated: casts nothing
    fb.op('ToSFloat', dst=ut, src=b.call(LM + 'getFactionSpendableVotes', lm, y, nulu))
    fb.op('Add', dst=opp, a=opp, b=ut)
    fb.op('JSLte', a=ut, b=mxo, offset=lp)
    fb.op('Mov', dst=mxo, src=ut)
    fb.op('JAlways', offset=lp)
    fb.label(dn)
    fb.op('Mov', dst=inf0, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=per, src=inf0)  # the best stock: the cap when known and above the stock, else the stock
    mxi = b.call('ent.Faction.getMaxResStock', x, fb.string('Influence'))
    fb.op('JNull', reg=mxi, offset=nc)
    fb.op('SafeCast', dst=cv, src=mxi)
    fb.op('JSLte', a=cv, b=inf0, offset=nc)
    fb.op('Mov', dst=per, src=cv)
    fb.label(nc)
    fb.op('Add', dst=per, a=per, b=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', CN_RES_VOTE)))
    gov_lane(fb, b, cx, helpers, x, gl)
    fb.op('JEq', a=gl, b=zi, offset=gl_n)
    fb.op('Add', dst=opp, a=opp, b=mxo)
    fb.op('Mul', dst=opp, a=opp, b=_ratio(fb, b, 0.5))
    fb.op('JAlways', offset=gl_d)
    fb.label(gl_n)
    fb.op('Add', dst=opp, a=opp, b=b.const('f64', CN_TIE_VOTES + CN_PURSUE_MARGIN + 1))
    fb.label(gl_d)
    fb.op('JSLt', a=per, b=opp, offset=skip)


def _emit_gov_wall(fb, b, cx, helpers, x, opp, mxo, dst):
    """f64 register `dst` = opposition vote wall for faction `x`. When `gov_lane == 1`, relax to
    `0.5 * (opp + mxo)` (`max_rival + 0.5 * sum_other_rivals`) instead of `opp + CN_TIE_VOTES + CN_PURSUE_MARGIN + 1`."""
    zi = b.const('i32', 0)
    gl = fb.reg(cx.t('i32'))
    gl_n, gl_d = _uid('cngn'), _uid('cngd')
    gov_lane(fb, b, cx, helpers, x, gl)
    fb.op('JEq', a=gl, b=zi, offset=gl_n)
    fb.op('Add', dst=dst, a=opp, b=mxo)
    fb.op('Mul', dst=dst, a=dst, b=_ratio(fb, b, 0.5))
    fb.op('JAlways', offset=gl_d)
    fb.label(gl_n)
    fb.op('Add', dst=dst, a=opp, b=b.const('f64', CN_TIE_VOTES + CN_PURSUE_MARGIN + 1))
    fb.label(gl_d)


def emit_hold_decoy(fb, b, cx, helpers, x, lm, obj, gk, floor):
    """Sitting-Governor (`obj == 'hold'`) defensive charter investment: when `DuneGovernor` or (if `x` holds
    `CouncilSpeaker`) `CouncilSpeaker` is the top-invested charter or has rival investment (`>= CN_HOLD_THREAT_MIN`),
    spend surplus Influence strictly above `floor` (`inf_reserve`, preserving `LossOfRights` NO votes) on the
    highest-already-invested safe eligible decoy charter to push it to `max(CN_CHARTER_MIN, threat + 1)` and bump
    `DuneGovernor` / `CouncilSpeaker` off the next Landsraad ballot."""
    f64, i32, string = cx.t('f64'), cx.t('i32'), cx.t('String')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    done = _uid('cnhd')
    _ne(fb, b, obj, 'hold', done)
    fb.op('JTrue', cond=b.call(LM + 'isInCouncil', lm), offset=done)
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset=done)
    res = b.field(st, 'resolutions')
    fb.op('JNull', reg=res, offset=done)
    av = b.call(RM + 'getAvailableCharters', res)
    fb.op('JNull', reg=av, offset=done)
    threat, ssc, owns_spk, bsc, i, n, tgt, er, sc2 = (fb.reg(i32) for _ in range(9))
    inf0, inf1, avail = (fb.reg(f64) for _ in range(3))
    dk = _nul(fb, string)
    fb.op('Mov', dst=threat, src=b.call(LM + 'getCharterPriority', lm, gk))
    fb.op('Mov', dst=owns_spk, src=zi)
    fb.op('Mov', dst=bsc, src=b.const('i32', -1))
    fb.op('Mov', dst=er, src=zi)
    fb.op('Mov', dst=sc2, src=zi)
    spk_no = _uid('cnhs')
    sown = b.call(RM + 'getCharterOwner', res, fb.string('CouncilSpeaker'))
    fb.op('JNull', reg=sown, offset=spk_no)
    fb.op('JNotEq', a=sown, b=x, offset=spk_no)
    fb.op('Mov', dst=owns_spk, src=one)
    fb.op('Mov', dst=ssc, src=b.call(LM + 'getCharterPriority', lm, fb.string('CouncilSpeaker')))
    fb.op('JSLte', a=ssc, b=threat, offset=spk_no)
    fb.op('Mov', dst=threat, src=ssc)
    fb.label(spk_no)
    fb.op('JSLte', a=threat, b=zi, offset=done)  # nobody invested on DuneGovernor or owned CouncilSpeaker
    # Find the highest-already-invested safe eligible decoy charter (not DuneGovernor, not owned CouncilSpeaker)
    lp, dn, sk_sp, pick = (_uid(p) for p in ('cndl', 'cndn', 'cnds', 'cndp'))
    fb.op('Mov', dst=i, src=zi)
    fb.op('Mov', dst=n, src=b.field(av, 'length'))
    b.loop_head(lp)
    fb.op('JSGte', a=i, b=n, offset=dn)
    e = b.call('hl.types.ArrayObj.getDyn', av, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=lp)
    eid = fb.get(e, 'id')
    fb.op('JNull', reg=eid, offset=lp)
    cid = b.cast(eid, 'String')
    fb.op('JEq', a=b.call('String.__compare', cid, fb.dyn(gk)), b=zi, offset=lp)
    fb.op('JEq', a=owns_spk, b=zi, offset=sk_sp)
    fb.op('JEq', a=b.call('String.__compare', cid, fb.dyn(fb.string('CouncilSpeaker'))), b=zi, offset=lp)
    fb.label(sk_sp)
    fb.op('JFalse', cond=b.call(LM + 'isCharterEligible', lm, e), offset=lp)
    fb.op('JFalse', cond=b.call(LM + 'canInvestOnCharter', lm, x, cid), offset=lp)
    ps = b.call(LM + 'getCharterPriority', lm, cid)
    fb.op('JNull', reg=dk, offset=pick)
    fb.op('JSLte', a=ps, b=bsc, offset=lp)
    fb.label(pick)
    fb.op('Mov', dst=bsc, src=ps)
    fb.op('Mov', dst=dk, src=cid)
    fb.op('JAlways', offset=lp)
    fb.label(dn)
    fb.op('JNull', reg=dk, offset=done)
    # Trigger only when threatened: threat >= CN_HOLD_THREAT_MIN or threat is currently >= best decoy
    th_ok = _uid('cndt')
    fb.op('JSGte', a=threat, b=b.const('i32', CN_HOLD_THREAT_MIN), offset=th_ok)
    fb.op('JSLt', a=threat, b=bsc, offset=done)
    fb.label(th_ok)
    fb.op('Add', dst=tgt, a=threat, b=one)
    tg_ok = _uid('cndg')
    fb.op('JSGte', a=tgt, b=b.const('i32', CN_CHARTER_MIN), offset=tg_ok)
    fb.op('Mov', dst=tgt, src=b.const('i32', CN_CHARTER_MIN))
    fb.label(tg_ok)
    clk = _uid('cndc')
    b.loop_head(clk)
    fb.op('Mov', dst=sc2, src=b.call(LM + 'getCharterPriority', lm, dk))
    fb.op('JSGte', a=sc2, b=tgt, offset=done)
    fb.op('Mov', dst=inf0, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('Sub', dst=avail, a=inf0, b=floor)
    fb.op('JSLt', a=avail, b=b.const('f64', CN_INV_COST), offset=done)  # keep CN_RESERVE / LossOfRights NO votes intact
    fb.op('JFalse', cond=b.call(LM + 'canInvestOnCharter', lm, x, dk), offset=done)
    fb.op('EnumIndex', dst=er, value=b.call(LM + 'investOnCharter', lm, x, dk))
    fb.op('Mov', dst=inf1, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=sc2, src=b.call(LM + 'getCharterPriority', lm, dk))
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(x, 'kind')), ('act', 'decoy'), ('r', dk), ('n', sc2), ('want', tgt),
             ('inf', inf0), ('inf2', inf1), ('obj', obj), ('cs', threat), ('tg', floor), ('res', er)])
    fb.op('JSGte', a=inf1, b=inf0, offset=done)
    fb.op('JAlways', offset=clk)
    fb.label(done)


def emit_objectives(fb, b, cx, helpers, limits, sc, rdy, nx, lm, gk, cs, csk, facs, nf):
    """Choose objectives only after every candidate's forecast is current. Keep the raw
    eligibility flag for cnobj even when the candidate falls short on votes."""
    i, hold, el = (fb.reg(cx.t('i32')) for _ in range(3))
    zi, one = b.const('i32', 0), b.const('i32', 1)
    lim = fb.reg(cx.t('String'))
    fb.op('Mov', dst=i, src=zi)
    b.loop_head('cn_obj')
    fb.op('JSGte', a=i, b=nf, offset='end')
    x = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, i), 'ent.Faction')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=x, offset='cn_obj')
    _mstr(fb, b, limits, x, lim, 'cn_obj')  # eliminated factions have no reading
    fb.op('Mov', dst=hold, src=zi)
    fb.op('Mov', dst=el, src=zi)
    for kind in ('off', 'inel'):
        fb.op('JEq', a=b.call('String.__compare', lim, fb.dyn(fb.string(kind))), b=zi, offset='cn_decide')
    fb.op('Mov', dst=el, src=one)
    _ne(fb, b, lim, 'hold', 'cn_decide')
    fb.op('Mov', dst=hold, src=one)
    fb.label('cn_decide')
    _objective(fb, b, cx, helpers, x, hold, el, sc, rdy, nx, lm, gk, cs, csk, facs, nf)
    fb.op('JAlways', offset='cn_obj')


def _objective(fb, b, cx, helpers, x, hold, el, sc, rdy, nx, lm, gk, cs, csk, facs, nf):
    """Faction register `x`'s council objective, its Influence reserve and the charter investment (docs/AI-POLICY.md
    council paragraph), emitted in the estimate pass after the faction's `cnest` row. Only an AI of ours (a human buys by
    hand, a VANILLA_FACTIONS faction keeps vanilla) has one. From victory.py's response (`vobj`, `vtgt`) and the route
    map `bkrt`: deny, intervene or disrupt against a Governor threat -> `deny`; against a CHOAM leader while our own CHOAM
    share is under CN_DIL_OWN and our route is not CHOAM -> `dilute` (the CHOAMDilution vote); lead / accelerate with our own route the Governor
    -> `hold` (we sit on the charter) or `pursue` (eligible, not yet governor); also with no leader (response `none`) while
    our own best route is the Governor and we are eligible. Publishes CN_OBJ / CN_RESERVE (absent when
    none), a `cnobj` row on a change, and while `pursue` and the charter is not the next council's one investment click per
    pass (`LandsraadManager.investOnCharter`, the call a human's click makes; the engine refuses it in a council, near the
    opening, without Influence, ineligible: its EReason is the row's `res`). The slot goes to the highest eligible
    score (`chooseNextCharter`), so the target is max(minimum, cs + 1), cs = the best score among the other charters
    (`cs`, read by the estimate pass; it only grows at a council's end, so it is fixed for the wait). The clicks to
    the target cost CN_INV_COST each: when the Influence stock does not pay them all, the charter cannot make the
    agenda and the Influence is held (no click, no click or vote reserve; `cnobj` obj `pursue/wait`), re-read every
    pass; the same hold, with the contest-sized reserve kept, when the usable votes left after the clicks fall short of the
    opposition's reach + tie-breaker + CN_PURSUE_MARGIN + 1 (a council it cannot win is not bought, 033747). A tie is not modelled (target cs + 1: one extra click at worst).

    The reserve (CN_RESERVE, row `rsv`) is sized by the contest: the usable votes (`getFactionSpendableVotes`, the engine's
    own floor(vote income + Influence)) of the side we must beat, less our own vote income, plus the clicks the charter still
    needs, never above our stock. The side: `deny` / `dilute` -> the leader the response is about (one faction); `pursue` /
    `hold` -> the SUM of the factions publicly at war with us, all the others while we are the State's public leader
    (public facts only: another faction's own objective `cnobj` is its private plan and is never read; they are not known to
    vote one choice together, so this is the worst case of the open opposition, not a forecast of who denies). `build_council_vote` enforces it on vanilla's ballot.
    A `pursue` / `hold` reserve that no stock can win keeps nothing (rsv 0; the pursue is `pursue/wait`, no click): the
    Influence cap (`getMaxResStock`) + the vote income must beat the reach + tie-breaker + CN_PURSUE_MARGIN + 1 (govlead 042317:
    rsv 1500 = the cap against Fremen 1750 alone, income lost, a winning ballot trimmed). Below the cap, a bank the cap would
    make enough is kept. `deny` / `dilute` are unchanged.
    No objective of its own (`clear`): `emit_watch` keeps the reserve against a rival publicly eligible for the Governor (row obj `watch`, no CN_OBJ entry);
    `deny` also calls `emit_outbid` (the cheaper deny: out-invest the Governor charter on the best other charter)."""
    f64, i32, string = cx.t('f64'), cx.t('i32'), cx.t('String')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    zero, onef = b.const('f64', 0), b.const('f64', 1)
    objm, resm, olast = (_global_map(fb, b, cx, n) for n in (CN_OBJ, CN_RESERVE, 'cnol'))
    vobj, vtgt, bkrt = (_global_map(fb, b, cx, n) for n in (bks.V_RESP, bks.V_TGT, bks.ROUTE_NAME))
    clear, own, setd, okr, pch, noinv, perok, skipi, pubd, logit, norow, idone, tgok, afok, tagd, off = (
        _uid(p) for p in ('cnoc', 'cnow', 'cnos', 'cnok', 'cnop', 'cnoi', 'cnoe', 'cnoj', 'cnou', 'cnoa', 'cnob', 'cnod',
                          'cnog', 'cnof', 'cnot', 'cnox'))
    obj, rs, xr, tag = fb.reg(string), fb.reg(string), fb.reg(string), fb.reg(string)
    rsv, rem, per, cv, tgt, inf0, inf1, cv2 = (fb.reg(f64) for _ in range(8))
    wnok = _uid('cnow2')
    afd = fb.reg(i32)
    fb.op('Mov', dst=afd, src=one)
    tgf = _nul(fb, cx.t('ent.Faction'))  # the leader we deny (set on the deny / dilute path only)
    fb.op('Mov', dst=tag, src=fb.string('none'))
    for r64 in (tgt, rem, per, cv, inf0, inf1, cv2):  # every register is written on every path before it is read
        fb.op('Mov', dst=r64, src=zero)
    er, sc2 = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=er, src=zi)
    fb.op('Mov', dst=sc2, src=zi)
    fb.op('Mov', dst=obj, src=fb.string('none'))
    fb.op('Mov', dst=rs, src=fb.string('none'))
    fb.op('Mov', dst=xr, src=fb.string('none'))
    fb.op('Mov', dst=rsv, src=zero)
    fb.op('JNull', reg=b.field(x, 'aiController'), offset=off)  # a human / a VANILLA_FACTIONS faction: nothing at all
    vanilla_gate(fb, b, x, off)
    chk_dil, check_choam, counter = _uid('cnodp'), _uid('cnoid'), _uid('cnoig')
    _mstr(fb, b, vobj, x, rs, chk_dil)
    _mstr(fb, b, bkrt, x, xr, chk_dil)
    lrt = fb.reg(string)
    # A military response still needs a ballot against a Governor or CHOAM threat.
    for response in ('deny', 'intervene'):
        fb.op('JEq', a=b.call('String.__compare', rs, fb.dyn(fb.string(response))), b=zi, offset=counter)
    _ne(fb, b, rs, 'disrupt', own)
    fb.label(counter)
    tv = b.call('haxe.ds.ObjectMap.get', vtgt, fb.dyn(x))
    fb.op('JNull', reg=tv, offset=chk_dil)
    tg = b.cast(tv, 'ent.Faction')
    fb.op('JEq', a=tg, b=x, offset=chk_dil)
    fb.op('Mov', dst=tgf, src=tg)
    _mstr(fb, b, bkrt, tg, lrt, chk_dil)
    _ne(fb, b, lrt, 'gov', check_choam)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CN_FINISH), fb.dyn(tg)), offset=chk_dil)
    fb.op('Mov', dst=obj, src=fb.string('deny'))
    fb.op('JAlways', offset=setd)
    fb.label(check_choam)
    # a CHOAM leader: the CHOAMDilution resolution takes 20% of every player's own shares (REVERSING "CHOAM market"), so
    # only a faction with a small stake that is not on the CHOAM route itself votes it (objective `dilute`), and ONLY
    # when CHOAMDilution is actually on the current council agenda (never reserve Influence across non-dilution councils)
    _ne(fb, b, lrt, 'choam', chk_dil)
    _has_agenda_res(fb, b, cx, lm, 'CHOAMDilution', clear)
    _ne(fb, b, xr, 'choam', 'cnodk')
    fb.op('JAlways', offset=clear)
    fb.label('cnodk')
    dst_ = _state(fb, b, cx)
    fb.op('JNull', reg=dst_, offset=clear)
    dmk = b.field(dst_, 'choamMarket')
    fb.op('JNull', reg=dmk, offset=clear)
    fb.op('JSGte', a=b.call('logic.state.ChoamMarket.getFactionSharesRatio', dmk, x), b=_ratio(fb, b, CN_DIL_OWN),
          offset=clear)
    fb.op('Mov', dst=obj, src=fb.string('dilute'))
    fb.op('JAlways', offset=setd)
    fb.label(own)
    _ne(fb, b, xr, 'gov', chk_dil)
    for lit in ('lead', 'none'):  # `none`: no leader yet, the faction's own best route is the Governor (its own opportunity)
        fb.op('JEq', a=b.call('String.__compare', rs, fb.dyn(fb.string(lit))), b=zi, offset=okr)
    _ne(fb, b, rs, 'accelerate', chk_dil)
    fb.label(okr)
    fb.op('JSLt', a=hold, b=one, offset=pch)
    fb.op('Mov', dst=obj, src=fb.string('hold'))
    fb.op('JAlways', offset=setd)
    fb.label(pch)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CN_FINISH), fb.dyn(x)), offset=chk_dil)
    fb.op('Mov', dst=obj, src=fb.string('pursue'))
    fb.op('JAlways', offset=setd)
    # proactive CHOAM dilution: when no Governor/leader-CHOAM objective fired and CHOAMDilution IS on the active council
    # agenda, any living rival holding >= CN_DIL_RIVAL (18%) CHOAM shares and strictly more than ours triggers `dilute`
    # (unless we are on CHOAM route or >= CN_DIL_OWN). When CHOAMDilution is absent, fall through to `clear` so normal
    # ballots, leader ballots, and surplus investing stay active (councilinv.py also handles CHOAMDilution live at cv_cap).
    fb.label(chk_dil)
    fb.op('Null', dst=tgf)
    _has_agenda_res(fb, b, cx, lm, 'CHOAMDilution', clear)
    _ne(fb, b, xr, 'choam', 'cnodx')
    fb.op('JAlways', offset=clear)
    fb.label('cnodx')
    dst2 = _state(fb, b, cx)
    fb.op('JNull', reg=dst2, offset=clear)
    dmk2 = b.field(dst2, 'choamMarket')
    fb.op('JNull', reg=dmk2, offset=clear)
    osh, rsh, bsh = (fb.reg(f64) for _ in range(3))
    fb.op('Mov', dst=osh, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', dmk2, x))
    fb.op('JSGte', a=osh, b=_ratio(fb, b, CN_DIL_OWN), offset=clear)
    fb.op('Mov', dst=bsh, src=zero)
    di = fb.reg(i32)
    dy = fb.reg(cx.t('ent.Faction'))
    dlp, ddn = _uid('cndl'), _uid('cndd')
    fb.op('Mov', dst=di, src=zi)
    b.loop_head(dlp)
    fb.op('JSGte', a=di, b=nf, offset=ddn)
    fb.op('Mov', dst=dy, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, di), 'ent.Faction'))
    fb.op('Incr', dst=di)
    fb.op('JNull', reg=dy, offset=dlp)
    fb.op('JEq', a=dy, b=x, offset=dlp)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', dy), offset=dlp)
    fb.op('Mov', dst=rsh, src=b.call('logic.state.ChoamMarket.getFactionSharesRatio', dmk2, dy))
    fb.op('JSLte', a=rsh, b=bsh, offset=dlp)
    fb.op('Mov', dst=bsh, src=rsh)
    fb.op('Mov', dst=tgf, src=dy)
    fb.op('JAlways', offset=dlp)
    fb.label(ddn)
    fb.op('JNull', reg=tgf, offset=clear)
    fb.op('JSLt', a=bsh, b=_ratio(fb, b, CN_DIL_RIVAL), offset=clear)
    fb.op('JSLte', a=bsh, b=osh, offset=clear)
    fb.op('Mov', dst=obj, src=fb.string('dilute'))
    fb.label(setd)
    # ---- the reserve: the usable votes of the side we must beat, less our own vote income, plus the clicks the charter needs
    opp, mxo, ut, wall = (fb.reg(f64) for _ in range(4))
    oi = fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=opp, src=zero)
    fb.op('Mov', dst=mxo, src=zero)
    fb.op('Mov', dst=wall, src=zero)
    fb.op('Mov', dst=oi, src=zi)
    nulu = _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)
    # pursue / hold: the opposition is read from public facts, never from another faction's own objective (`cnobj` is that
    # faction's private plan): the factions publicly at war with us, and every other faction while we are the public
    # leader (the State-wide `bkl`, one reading for all: the faction the race is about is the one the others deny)
    stp = _state(fb, b, cx)
    isl = fb.reg(i32)
    fb.op('Mov', dst=isl, src=zi)
    fb.op('JNull', reg=stp, offset='cnyd')
    lcn = b.cast(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkl'), fb.dyn(stp)), 'ent.Faction')
    fb.op('JNotEq', a=lcn, b=x, offset='cnyl0')
    fb.op('Mov', dst=isl, src=one)
    fb.label('cnyl0')
    b.loop_head('cnyl')
    fb.op('JSGte', a=oi, b=nf, offset='cnyd')
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, oi), 'ent.Faction'))
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=y, offset='cnyl')
    fb.op('JEq', a=y, b=x, offset='cnyl')
    # an eliminated faction keeps its Influence (State.losePlayer clears no resource) but casts nothing: no opposing votes
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset='cnyl')
    fb.op('JNull', reg=tgf, offset='cnyo')
    fb.op('JNotEq', a=y, b=tgf, offset='cnyl')
    fb.op('JAlways', offset='cnyu')
    fb.label('cnyo')
    fb.op('JNotEq', a=isl, b=zi, offset='cnyu')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', stp, x, y), offset='cnyl')
    fb.label('cnyu')
    fb.op('ToSFloat', dst=ut, src=b.call(LM + 'getFactionSpendableVotes', lm, y, nulu))
    fb.op('Add', dst=opp, a=opp, b=ut)
    fb.op('JSLte', a=ut, b=mxo, offset='cnyl')
    fb.op('Mov', dst=mxo, src=ut)
    fb.op('JAlways', offset='cnyl')
    fb.label('cnyd')
    fb.op('Sub', dst=rsv, a=opp, b=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', CN_RES_VOTE)))
    fb.op('JSGte', a=rsv, b=zero, offset=noinv)
    fb.op('Mov', dst=rsv, src=zero)
    fb.label(noinv)
    # a reserve that can never win keeps nothing (govlead 042317: Harkonnen's rsv sat at its 1500 cap from C5 to C9 against
    # Fremen 1750 alone: income lost, a leading ballot trimmed to the free votes and lost 148 vs 151, no click). pursue / hold:
    # the best the bank can be is the Influence cap (`getMaxResStock`) + the vote income; if that does not beat the side's reach
    # by what the ballot asks (tie-breaker + CN_PURSUE_MARGIN + 1), no stock ever wins this contest: reserve 0 (the Influence
    # is free for ballots it can win, other spenders' floors) and no click (it only buys the charter of a lost council). Below
    # the cap with the cap enough, the bank is kept: it is still being saved up
    hlchk = _uid('cnoh')
    fb.op('JEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('pursue'))), b=zi, offset=hlchk)
    _ne(fb, b, obj, 'hold', 'cnohok')
    fb.label(hlchk)
    fb.op('Mov', dst=inf0, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=cv2, src=inf0)  # the best stock: the cap when known and above the stock, else the stock
    mxi = b.call('ent.Faction.getMaxResStock', x, fb.string('Influence'))
    fb.op('JNull', reg=mxi, offset='cnohnc')
    fb.op('SafeCast', dst=cv, src=mxi)
    fb.op('JSLte', a=cv, b=inf0, offset='cnohnc')
    fb.op('Mov', dst=cv2, src=cv)
    fb.label('cnohnc')
    fb.op('Add', dst=per, a=cv2, b=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', CN_RES_VOTE)))
    _emit_gov_wall(fb, b, cx, helpers, x, opp, mxo, wall)
    fb.op('JSGte', a=per, b=wall, offset='cnohok')
    fb.op('Mov', dst=rsv, src=zero)
    _ne(fb, b, obj, 'pursue', skipi)  # hold keeps its tag; a hopeless pursue is `pursue/wait` with rsv 0
    fb.op('Mov', dst=afd, src=zi)
    fb.op('JAlways', offset=skipi)
    fb.label('cnohok')
    _ne(fb, b, obj, 'pursue', skipi)
    fb.op('JSGte', a=rdy, b=one, offset=skipi)
    fb.op('Mov', dst=tgt, src=b.const('f64', CN_CHARTER_MIN))  # the score to reach: beat the best other charter
    fb.op('ToSFloat', dst=rem, src=cs)
    fb.op('Add', dst=rem, a=rem, b=onef)
    fb.op('JSLte', a=rem, b=tgt, offset=tgok)
    fb.op('Mov', dst=tgt, src=rem)
    fb.label(tgok)
    fb.op('ToSFloat', dst=rem, src=sc)
    fb.op('Sub', dst=rem, a=tgt, b=rem)
    fb.op('JSLte', a=rem, b=zero, offset=skipi)
    fb.op('ToSFloat', dst=per, src=b.call(LM + 'getInvestmentIncrement', lm, x))  # engine click yield (includes Mohaim 2x)
    fb.op('JSGte', a=per, b=onef, offset=perok)
    fb.op('Mov', dst=per, src=onef)
    fb.label(perok)
    fb.op('Add', dst=rem, a=rem, b=per)
    fb.op('Sub', dst=rem, a=rem, b=onef)
    fb.op('SDiv', dst=rem, a=rem, b=per)
    fb.op('ToSFloat', dst=cv, src=b.to_int(rem))
    fb.op('Mul', dst=cv, a=cv, b=b.const('f64', CN_INV_COST))
    fb.op('Mov', dst=inf0, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('JSGte', a=inf0, b=cv, offset=afok)
    fb.op('Mov', dst=afd, src=zi)  # the stock does not pay the clicks: the charter cannot make the agenda, hold the Influence
    fb.op('Mov', dst=rsv, src=zero)
    fb.op('JAlways', offset=skipi)
    fb.label(afok)
    # the clicks are paid win or lose: the faction's usable votes after them must beat the side's reach by what the Governor
    # ballot asks (`emit_pursue_ask`: the tie-breaker + CN_PURSUE_MARGIN + 1), or the charter would be bought for a council
    # that cannot be won (govlead 033747: Fremen ~210 in clicks over three lost races). Held, not spent: the contest-sized
    # reserve stays (the stock is the bank of the next council), no click
    fb.op('ToSFloat', dst=cv2, src=b.call(LM + 'getFactionSpendableVotes', lm, x, nulu))
    fb.op('Sub', dst=cv2, a=cv2, b=cv)
    fb.op('JSGte', a=cv2, b=wall, offset=wnok)
    fb.op('Mov', dst=afd, src=zi)
    fb.op('JAlways', offset=skipi)
    fb.label(wnok)
    fb.op('Add', dst=rsv, a=rsv, b=cv)
    fb.label(skipi)
    fb.op('Mov', dst=inf0, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('JSLte', a=rsv, b=inf0, offset='cnrc')  # never reserve more than the stock
    fb.op('Mov', dst=rsv, src=inf0)
    fb.label('cnrc')
    fb.op('Mov', dst=tag, src=obj)  # the row's objective: pursue without the Influence for it is `pursue/wait`
    fb.op('JNotEq', a=afd, b=zi, offset=tagd)
    fb.op('Mov', dst=tag, src=fb.string('pursue/wait'))
    fb.label(tagd)
    b.call('haxe.ds.ObjectMap.set', objm, fb.dyn(x), fb.dyn(obj))
    b.call('haxe.ds.ObjectMap.set', resm, fb.dyn(x), fb.dyn(rsv))
    fb.op('JAlways', offset=pubd)
    # no objective of its own: no CN_OBJ entry, but a rival publicly eligible for the Governor keeps its reserve (`watch`)
    fb.label(clear)
    b.call('haxe.ds.ObjectMap.remove', objm, fb.dyn(x))
    fb.op('Null', dst=tgf)  # the watcher's own rival (emit_watch sets it), not a deny target of the path that fell through
    emit_watch(fb, b, cx, x, lm, facs, nf, rsv, tag, tgf)
    # a rival is publicly eligible and the Governor charter's banked score is at the minimum: the slot is judged now, not
    # when the victory plan names a deny (govlead 023737 C7: Fremen eligible at g3998, the deny only at g4119)
    fb.op('JSLt', a=sc, b=b.const('i32', CN_CHARTER_MIN), offset=pubd)
    fb.op('JNull', reg=tgf, offset=pubd)
    fb.op('JSLte', a=rsv, b=zero, offset=pubd)
    fb.op('Mov', dst=obj, src=fb.string('watch'))
    fb.op('JAlways', offset=pubd)
    fb.label(off)
    b.call('haxe.ds.ObjectMap.remove', objm, fb.dyn(x))
    b.call('haxe.ds.ObjectMap.remove', resm, fb.dyn(x))
    fb.label(pubd)
    # ---- a row when the objective changed (first sighting included)
    v = b.call('haxe.ds.ObjectMap.get', olast, fb.dyn(x))
    last = fb.reg(string)
    fb.op('JNull', reg=v, offset=logit)
    fb.op('Mov', dst=last, src=b.cast(v, 'String'))
    fb.op('JEq', a=b.call('String.__compare', last, fb.dyn(tag)), b=zi, offset=norow)
    fb.label(logit)
    b.call('haxe.ds.ObjectMap.set', olast, fb.dyn(x), fb.dyn(tag))
    _log_ev(fb, b, cx, helpers, 'cnobj',
            [('f', fb.get(x, 'kind')), ('obj', tag), ('rs', rs), ('rsv', rsv), ('sc', sc), ('cs', cs), ('tg', tgt),
             ('rdy', rdy), ('el', el), ('hold', hold)])
    fb.label(norow)
    # ---- the investment clicks: as many as the target needs, in one pass. The charter's yield falls a day's worth with every
    # pass (a click scores ceil(days left)) and a blocker answers each click, so a pursuer that clicks once a pass pays more
    # for less and loses the last answer (govlead 023737 C1: one click a pass, 56-58 lost with 1220 Influence idle). It
    # stops at the target (max(minimum, best other + 1)), when the engine refuses or nothing was paid.
    _ne(fb, b, obj, 'pursue', idone)
    fb.op('JSGte', a=rdy, b=one, offset=idone)
    fb.op('JSLt', a=afd, b=one, offset=idone)  # the stock does not pay the clicks to the target: held
    fb.op('JTrue', cond=b.call(LM + 'isInCouncil', lm), offset=idone)
    clk = _uid('cnoq')
    b.loop_head(clk)
    fb.op('Mov', dst=sc2, src=b.call(LM + 'getCharterPriority', lm, gk))
    fb.op('ToSFloat', dst=rem, src=sc2)
    fb.op('JSGte', a=rem, b=tgt, offset=idone)  # at the target
    fb.op('JFalse', cond=b.call(LM + 'canInvestOnCharter', lm, x, gk), offset=idone)
    fb.op('Mov', dst=inf0, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('EnumIndex', dst=er, value=b.call(LM + 'investOnCharter', lm, x, gk))
    fb.op('Mov', dst=inf1, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=sc2, src=b.call(LM + 'getCharterPriority', lm, gk))
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(x, 'kind')), ('act', 'invest'), ('r', gk), ('n', sc2), ('want', b.to_int(tgt)),
             ('inf', inf0), ('inf2', inf1), ('obj', obj), ('cs', cs), ('tg', tgt), ('res', er)])
    fb.op('JSGte', a=inf1, b=inf0, offset=idone)  # nothing was paid: the engine refused
    fb.op('JAlways', offset=clk)
    fb.label(idone)
    floor = inf_reserve(fb, b, cx, x, fb.reg(f64))
    # ---- hold: sitting Governor bumps DuneGovernor / owned CouncilSpeaker off the next ballot using surplus above reserve
    emit_hold_decoy(fb, b, cx, helpers, x, lm, obj, gk, floor)
    # ---- deny: keep the Governor charter off the next agenda by out-investing it, when that is cheaper than the ballot
    emit_outbid(fb, b, cx, helpers, x, lm, obj, gk, csk, rsv, nx, facs, nf, tgf)
    # ---- the surplus: Influence above every plan's reserve buys the best charter the faction can win and use onto the agenda
    emit_surplus_invest(fb, b, cx, helpers, x, lm, obj, gk, facs, nf, floor)


def gov_finish(fb, b, cx, fac, dst, missing):
    """f64 register `dst` = faction `fac`'s days to its earliest Governor win (CN_FINISH); jump to `missing` when the
    estimate is absent (not eligible, victory off, no main base, this pass not run yet)."""
    return _map_val(fb, b, cx, _global_map(fb, b, cx, CN_FINISH), fac, missing, dst=dst)


def _governor_kind(fb, b, cx, end):
    """(ginst, gk): the Game instance and the Governor charter's id String (`Game.getGovernorKind`); jump to `end`
    when the game is not up."""
    gm = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gm, **{'global': cx.global_of('$Game')})
    ginst = b.field(gm, 'inst')
    fb.op('JNull', reg=ginst, offset=end)
    return ginst, b.call('Game.getGovernorKind', ginst)
