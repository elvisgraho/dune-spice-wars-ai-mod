"""Council Influence discipline, split from rules/council.py (the 1,300-line rule limit). Four emitters, each called once by
council.py (docs/AI-POLICY.md "Council steering"):

- `emit_watch` (estimate pass, `_objective`): the reserve of a faction with no council objective of its own while another
  faction is publicly eligible for the Governor charter (`CN_FINISH` holds an entry only for an eligible faction): the
  usable votes of the strongest such rival less our vote income, never above the stock. Published in CN_RESERVE only
  (no CN_OBJ entry: the faction's ballot logic is unchanged); the `cnobj` row says `watch`.
- `emit_outbid` (estimate pass, `_objective`): a `deny` objective answers the Governor charter's agenda slot by investing
  in the strongest other eligible charter (`investOnCharter`, the click a human makes) when that costs less than the
  reserve the ballot would need. Row `cnact` act `block`.
- `emit_lost_drop` (placeVotes wrapper, `cv_trim`): vanilla's paid ballots that cannot win any more are removed. Row `cnact`
  act `lost`.
- `emit_surplus_cut` (same place, before the `lost` drop): a paid ballot on the side that already wins by more than the opposition
  can still add is cut to the margin that keeps it safe (`cut`); one that falls short of it by an affordable step is raised
  to it when no faction that can still commit may answer (`topup`). Both read a faction that has placed a ballot but not
  committed by that ballot (`_pending`), since `build_council_commit` keeps every AI ballot open until the end of the phase."""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.ballotviews import _choice_text, _faction_list, _null_arg, _open_votes, _pick_choice, _same_choice
from rules.councilgate import emit_seat_unbeatable
from rules.councilpledge import emit_pledge_cap_clamp, emit_pledge_skip

LM = 'logic.state.LandsraadManager.'
CR = 'logic.state.CouncilResolution.'
CN_TIE_VOTES = 9  # Landsraad_MinorHouses_MaxTieBreaker_Votes: a tie adds up to this many random minor-house votes
CN_SI_MIN_SHARES = 30       # CHOAM shares at or above which SaleIncentive's -20 Solari/share fine is guarded
CN_SI_FINE_PER_SHARE = 20   # data trait Res_SaleIncentive (TRes_OnCouncilOpening_PerTRes2_Flat): -20 Solari per CHOAMShare
CN_SI_SOL_RATIO = 0.6       # fine >= sol * 0.6 triggers bankruptcy protection
CN_SI_SOL_FLOOR = 400       # ... or sol - fine < 400
CN_WR_MIN_VILS = 5          # controlled villages at or above which WaterRegulation (-1 Auth/day/village x 20d) is opposed
CN_WR_AUP_MIN = 5.0         # net Authority/day below which any controlled village triggers WaterRegulation opposition
CN_WR_INF_PER_VIL = 40.0    # max extra Influence willing to spend per controlled village to block WaterRegulation (2 Inf/Auth)
CN_WR_PINCH_INF = 120.0     # extra Influence budget added when net Authority/day < CN_WR_AUP_MIN
# CDB-derived (`resolution` + `trait` sheets, `data.effective.cdb`): bonus resolutions granting Main Base health regen
# (`Entity_HealthRegenPerDay_Flat`) or armor (`Entity_Armor_Flat`). Only `SpacingGuildRessources` matches
# (`Res_SpacingGuildRessources` -> `MainBase_GainTTrait: Res_SpacingGuildRessources_MainBase`: +10 armor, +5% HP/day for 600s).
CN_BASE_REGEN_RES = ('SpacingGuildRessources',)


def emit_watch(fb, b, cx, x, lm, facs, nf, rsv, tag, rival=None):
    """f64 register `rsv` = the Influence faction `x` keeps for a Governor vote it has no objective for yet, and String
    register `tag` = `watch` when that is above 0 (else unchanged). Publishes / removes CN_RESERVE[x]. The side to beat is
    the strongest other faction that is publicly eligible now (an entry in CN_FINISH, the estimate pass's own public map):
    its usable votes (`getFactionSpendableVotes`) less our vote income, as the `deny` reserve is sized. A faction with
    no main base casts nothing. Faction register `rival` (when given, null before) = that strongest rival."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    resm, fin = _global_map(fb, b, cx, CN_RESERVE), _global_map(fb, b, cx, CN_FINISH)
    opp, ut, stock = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    oi = fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    lp, dn, within, nope, fin_ = (_uid(p) for p in ('cnwl', 'cnwd', 'cnww', 'cnwn', 'cnwf'))
    fb.op('Mov', dst=opp, src=zero)
    fb.op('Mov', dst=oi, src=zi)
    nulu = _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)
    b.loop_head(lp)
    fb.op('JSGte', a=oi, b=nf, offset=dn)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, oi), 'ent.Faction'))
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=y, offset=lp)
    fb.op('JEq', a=y, b=x, offset=lp)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=lp)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', fin, fb.dyn(y)), offset=lp)  # not publicly eligible
    fb.op('ToSFloat', dst=ut, src=b.call(LM + 'getFactionSpendableVotes', lm, y, nulu))
    fb.op('JSLte', a=ut, b=opp, offset=lp)
    fb.op('Mov', dst=opp, src=ut)
    if rival is not None:
        fb.op('Mov', dst=rival, src=y)
    fb.op('JAlways', offset=lp)
    fb.label(dn)
    fb.op('Mov', dst=rsv, src=zero)
    fb.op('JSLte', a=opp, b=zero, offset=nope)
    fb.op('Sub', dst=rsv, a=opp, b=b.call('ent.Faction.getCachedResNetProd', x, b.const('i32', CN_RES_VOTE)))
    fb.op('JSLte', a=rsv, b=zero, offset=nope)
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('JSLte', a=rsv, b=stock, offset=within)  # never reserve more than the stock
    fb.op('Mov', dst=rsv, src=stock)
    fb.label(within)
    fb.op('JSLte', a=rsv, b=zero, offset=nope)
    b.call('haxe.ds.ObjectMap.set', resm, fb.dyn(x), fb.dyn(rsv))
    fb.op('Mov', dst=tag, src=fb.string('watch'))
    fb.op('JAlways', offset=fin_)
    fb.label(nope)
    fb.op('Mov', dst=rsv, src=zero)
    b.call('haxe.ds.ObjectMap.remove', resm, fb.dyn(x))
    fb.label(fin_)


def emit_reach(fb, b, cx, x, inc, nx, cost, facs, nf, dst, rich=None):
    """f64 register `dst` = the score the deniers together can still add to the best other charter before the investment
    deadline. A click scores `getInvestmentIncrement` = `s` x ceil(days left) (`s` = inc / ceil(days)), so each pass (CN_T =
    one game day, one click per faction) is worth one day less; the engine refuses a click within a day of the opening, so
    `ceil(days) - 1` passes are left. A denier is counted when it is `x` or publishes a `deny` objective with a reserve above
    `cost` (the ballot-sized reserve beats the clicks: its own `emit_outbid` gate), and clicks `min(passes, floor(stock /
    CN_INV_COST))` times: s x (c x m - c (c - 1) / 2), m = ceil(days). The stock is the whole Influence: the clicks replace
    the ballot the reserve was kept for. A faction with no objective but a `watch` reserve above `cost` counts too (it blocks
    the same way, `emit_outbid`). `rich` (i32 register, when given) is set to 1 when a counted denier other than `x` holds
    more Influence than `x`: the richest pays the clicks (C8: the poorest blocked alone while the rich sat out)."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, zero = b.const('i32', 0), b.const('f64', 0)
    objm, resm = _global_map(fb, b, cx, CN_OBJ), _global_map(fb, b, cx, CN_RESERVE)
    infx = fb.reg(f64)
    fb.op('Mov', dst=infx, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    m, sy, pp, c, t, sf, rs = (fb.reg(f64) for _ in range(7))
    oi = fb.reg(i32)
    y = fb.reg(cx.t('ent.Faction'))
    ov = fb.reg(cx.t('String'))
    lp, dn, ok, within = (_uid(p) for p in ('cnrl', 'cnrd', 'cnrk', 'cnrw'))
    fb.op('Mov', dst=dst, src=zero)
    fb.op('Add', dst=m, a=nx, b=b.const('f64', 0.9997))
    fb.op('ToSFloat', dst=m, src=b.to_int(m))  # ceil(days left): the engine takes ceil(days - 0.0002)
    fb.op('JSLt', a=m, b=b.const('f64', 2), offset=dn)  # no pass with more than a day left
    fb.op('ToSFloat', dst=sy, src=inc)
    fb.op('SDiv', dst=sy, a=sy, b=m)
    fb.op('Sub', dst=pp, a=m, b=b.const('f64', 1))
    fb.op('Mov', dst=oi, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=oi, b=nf, offset=dn)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, oi), 'ent.Faction'))
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=y, offset=lp)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=lp)
    fb.op('JEq', a=y, b=x, offset=ok)
    v = b.call('haxe.ds.ObjectMap.get', objm, fb.dyn(y))
    wch = _uid('cnrv')
    fb.op('JNull', reg=v, offset=wch)  # no objective: a watcher counts by its reserve
    fb.op('Mov', dst=ov, src=b.cast(v, 'String'))
    fb.op('JNotEq', a=b.call('String.__compare', ov, fb.dyn(fb.string('deny'))), b=zi, offset=lp)
    fb.label(wch)
    r = b.call('haxe.ds.ObjectMap.get', resm, fb.dyn(y))
    fb.op('JNull', reg=r, offset=lp)
    fb.op('SafeCast', dst=rs, src=r)
    fb.op('JSGte', a=cost, b=rs, offset=lp)
    if rich is not None:
        fb.op('JSGte', a=infx, b=b.call('ent.Faction.getResource', y, b.const('i32', RES_INFLUENCE)), offset=ok)
        fb.op('Mov', dst=rich, src=b.const('i32', 1))
    fb.label(ok)
    fb.op('SDiv', dst=c, a=b.call('ent.Faction.getResource', y, b.const('i32', RES_INFLUENCE)), b=b.const('f64', CN_INV_COST))
    fb.op('ToSFloat', dst=c, src=b.to_int(c))
    fb.op('JSLte', a=c, b=pp, offset=within)
    fb.op('Mov', dst=c, src=pp)
    fb.label(within)
    fb.op('Mul', dst=t, a=c, b=m)
    fb.op('Sub', dst=sf, a=c, b=b.const('f64', 1))
    fb.op('Mul', dst=sf, a=sf, b=c)
    fb.op('SDiv', dst=sf, a=sf, b=b.const('f64', 2))
    fb.op('Sub', dst=t, a=t, b=sf)
    fb.op('Mul', dst=t, a=t, b=sy)
    fb.op('Add', dst=dst, a=dst, b=t)
    fb.op('JAlways', offset=lp)
    fb.label(dn)


def emit_pursuer_reach(fb, b, cx, lm, tgf, nx, dst):
    """f64 register `dst` = the score the leader `tgf` (the faction the deny is about: public) can still add to its Governor
    charter at its last pass before the lock. The pursuer answers a blocker's click in the same pass with as many clicks as
    its stock pays (`_objective`'s investment loop), so only the stock limits it, and the last pass is the one that counts:
    its click scores `getInvestmentIncrement` / ceil(days left) x 2 (ceil 2 = the last day the engine takes a click) and it
    makes floor(Influence / CN_INV_COST) of them; 0 with no pass left. (Before this a pursuer clicked once a pass and the
    reach was one click a pass: govlead 023737 C1 lost 56-58 with 1220 Influence idle.)"""
    f64 = cx.t('f64')
    zero = b.const('f64', 0)
    m, sy, c = (fb.reg(f64) for _ in range(3))
    dn = _uid('cnpd')
    fb.op('Mov', dst=dst, src=zero)
    fb.op('Add', dst=m, a=nx, b=b.const('f64', 0.9997))
    fb.op('ToSFloat', dst=m, src=b.to_int(m))
    fb.op('JSLt', a=m, b=b.const('f64', 2), offset=dn)
    fb.op('ToSFloat', dst=sy, src=b.call(LM + 'getInvestmentIncrement', lm, tgf))
    fb.op('SDiv', dst=sy, a=sy, b=m)
    fb.op('SDiv', dst=c, a=b.call('ent.Faction.getResource', tgf, b.const('i32', RES_INFLUENCE)), b=b.const('f64', CN_INV_COST))
    fb.op('ToSFloat', dst=c, src=b.to_int(c))
    fb.op('Mul', dst=dst, a=c, b=sy)
    fb.op('Mul', dst=dst, a=dst, b=b.const('f64', 2))
    fb.label(dn)


def emit_outbid(fb, b, cx, helpers, x, lm, obj, gk, csk, rsv, nx, facs, nf, tgf):
    """The cheaper deny. While `obj` is `deny` (a faction with no objective but a `watch` reserve passes `deny` too once the
    Governor charter's banked score is at least CN_CHARTER_MIN and a rival is publicly eligible) and the leader `tgf` (the
    deny's public target, the strongest eligible rival for a watcher) is publicly eligible (a CN_FINISH entry: with nobody
    eligible there is no slot to deny), invest in the strongest other eligible charter (id `csk`; String, null when the
    estimate found none) until its score is above the Governor charter's at the lock: `chooseNextCharter` takes the highest
    score and a tie goes to the charter with the earlier `firstInvestmentTime` (REVERSING; not the earlier clicker, so a
    tie is not relied on). The Governor charter's score is its score now (read now, so a click of another denier in the
    same pass counts) plus what `tgf` can still add at its last pass (`emit_pursuer_reach`: it answers within the pass with
    every click its stock pays); below CN_CHARTER_MIN that sum must still reach it. Each click costs CN_INV_COST and adds
    `getInvestmentIncrement` (ceil of the days left, scaled by the issuer's attributes). Done only when the clicks to the
    target cost less than the ballot's own reserve `rsv` (what denying at the council would take), the deniers together can
    still reach the target before the investment deadline (`emit_reach`: the yield falls by one day's worth each pass; pivot4
    C6: Fremen and Smugglers reached 349 of 464, ~205 Influence for nothing) and no richer denier can click instead (the
    richest pays, C8). While `tgf` already holds the Governor charter, only when the deniers' usable votes less the clicks beat
    its own (`emit_seat_unbeatable`). One click per estimate pass (the engine refuses one in a council or near the opening)."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi = b.const('i32', 0)
    done = _uid('cnbd')
    inc, need, er, sc2, sc, cs = (fb.reg(i32) for _ in range(6))
    fneed, finc, cost, inf0, inf1 = (fb.reg(f64) for _ in range(5))
    fb.op('Mov', dst=er, src=zi)
    fb.op('Mov', dst=sc2, src=zi)
    isw = _uid('cnbw')
    fb.op('JEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('deny'))), b=zi, offset=isw)
    fb.op('JNotEq', a=b.call('String.__compare', obj, fb.dyn(fb.string('watch'))), b=zi, offset=done)
    fb.label(isw)
    fb.op('JNull', reg=csk, offset=done)
    # nobody who can take the Governor: no slot to deny (govlead 023737 g601: three factions paid 30 Influence with every
    # faction `inel`); `tgf` is the faction the deny is about (public), eligible when CN_FINISH holds an entry for it
    fb.op('JNull', reg=tgf, offset=done)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CN_FINISH), fb.dyn(tgf)), offset=done)
    fb.op('Mov', dst=sc, src=b.call(LM + 'getCharterPriority', lm, gk))
    fb.op('Mov', dst=cs, src=b.call(LM + 'getCharterPriority', lm, csk))
    # the pursuer answers in the same pass with every click its stock pays, so the lead the block must hold at the lock is
    # what the leader `tgf` can still add at its last pass (`emit_pursuer_reach`), not 1 (govlead 023737 C9: 252 against 251,
    # Fremen clicked 253 at the last pass). Below the minimum the charter is not chosen at all, but the leader keeps clicking:
    # judged on the score it can still reach before the lock (govlead 012646: Harkonnen reached 52 at g481, four days
    # before the council, when the coalition's reach was 27 against 53)
    okmin = _uid('cnbm')
    fpr, fsc = fb.reg(f64), fb.reg(f64)
    emit_pursuer_reach(fb, b, cx, lm, tgf, nx, fpr)
    fb.op('JSGte', a=sc, b=b.const('i32', CN_CHARTER_MIN), offset=okmin)
    fb.op('ToSFloat', dst=fsc, src=sc)
    fb.op('Add', dst=fsc, a=fsc, b=fpr)
    fb.op('JSLt', a=fsc, b=b.const('f64', CN_CHARTER_MIN), offset=done)
    fb.label(okmin)
    fb.op('Mov', dst=inc, src=b.call(LM + 'getInvestmentIncrement', lm, x))
    fb.op('JSLte', a=inc, b=zi, offset=done)
    fb.op('ToSFloat', dst=fneed, src=sc)
    fb.op('Add', dst=fneed, a=fneed, b=fpr)
    fb.op('ToSFloat', dst=finc, src=cs)
    fb.op('Sub', dst=fneed, a=fneed, b=finc)
    fb.op('Add', dst=fneed, a=fneed, b=b.const('f64', 1))  # strictly above the Governor charter's score at its best
    fb.op('JSLte', a=fneed, b=b.const('f64', 0), offset=done)  # already ahead of everything the pursuer can add
    fb.op('Add', dst=fneed, a=fneed, b=b.const('f64', 0.9997))
    fb.op('Mov', dst=need, src=b.to_int(fneed))  # ceil: the pursuer's reach is fractional
    fb.op('ToSFloat', dst=fneed, src=need)
    fb.op('ToSFloat', dst=finc, src=inc)
    fb.op('Add', dst=fneed, a=fneed, b=finc)
    fb.op('Sub', dst=fneed, a=fneed, b=b.const('f64', 1))
    fb.op('SDiv', dst=fneed, a=fneed, b=finc)  # clicks = ceil(need / inc)
    fb.op('ToSFloat', dst=cost, src=b.to_int(fneed))
    fb.op('Mul', dst=cost, a=cost, b=b.const('f64', CN_INV_COST))
    fb.op('JSGte', a=cost, b=rsv, offset=done)  # the ballot is not dearer than the clicks
    # the leader already sits on the Governor charter: the clicks only put LossOfRights on the agenda, worth it when its ballot
    # can be won (rules/councilgate.py; govopen 073058: 19 clicks, ~190 Influence, 517 votes against 896)
    emit_seat_unbeatable(fb, b, cx, lm, x, gk, tgf, facs, nf, cost, done)
    fb.op('Mov', dst=inf0, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    reach, rich = fb.reg(f64), fb.reg(i32)
    fb.op('Mov', dst=rich, src=zi)
    emit_reach(fb, b, cx, x, inc, nx, cost, facs, nf, reach, rich)
    fb.op('ToSFloat', dst=finc, src=need)
    fb.op('JSLt', a=reach, b=finc, offset=done)  # the coalition's Influence does not reach the target before the lock
    # the richest denier pays: a poorer one waits while a richer one can click (C8: Harkonnen, 150 Influence, made 14 clicks
    # while Atreides 818 and Smugglers 488 sat out)
    fb.op('JNotEq', a=rich, b=zi, offset=done)
    fb.op('JTrue', cond=b.call(LM + 'isInCouncil', lm), offset=done)
    fb.op('JFalse', cond=b.call(LM + 'canInvestOnCharter', lm, x, csk), offset=done)
    fb.op('EnumIndex', dst=er, value=b.call(LM + 'investOnCharter', lm, x, csk))
    fb.op('Mov', dst=inf1, src=b.call('ent.Faction.getResource', x, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=sc2, src=b.call(LM + 'getCharterPriority', lm, csk))
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(x, 'kind')), ('act', 'block'), ('r', csk), ('n', sc2), ('want', sc), ('inf', inf0),
             ('inf2', inf1), ('obj', obj), ('cs', cs), ('tg', cost), ('cap', reach), ('res', er)])
    fb.label(done)


def _pending(fb, b, cx, lm, facs, nf, fac, r, nl3, dst, pend, mine_c=None):
    """`dst` (i32) += what the factions that have not committed may still put on any one choice of resolution register `r`,
    `pend` (i32) += 1 for each of them that can still commit (`hasAction`). A faction whose first call of this council ran
    (marker CN_VOTED, set by our placeVotes wrapper, the test `councilpool` uses: vanilla re-places the same ballot every
    tick and our own rules only trim it, so it is its final one but for a late move) adds CN_TENT_MARGIN at most, the ballot
    itself being read on the open tally, also when it placed nothing (a human with a placed ballot too) (govlead 023737 C3: Fremen's 0 ballot counted as its
    974 bank, so Harkonnen kept 1040 for a 6-vote opposition and Atreides never cut 970 on WarOfAssassins); one that has not
    run yet adds all it may still cast (`getFactionVotesLeft`). Before the commit deferral (`build_council_commit`) every
    uncommitted faction counted whole, which kept an early voter's ballot whole.
    `mine_c` (choice register, when given): a faction whose placed ballot backs another choice than `mine_c` adds nothing to
    `dst` (its votes are on the other side of the open tally and `_answer` bounds what it may still add there; govlead
    054923 C2: Harkonnen's placed 1430 against our 1367 was credited to our side, so `lost` judged 1367 + 30 winnable),
    but still counts in `pend`."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    y = fb.reg(cx.t('ent.Faction'))
    iy, left, cast = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    nwc, pv = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    yl, yd, kp, sk, cnt = (_uid(p) for p in ('pnl', 'pnd', 'pnk', 'pnq', 'pnc'))
    vmg = _global_map(fb, b, cx, CN_VOTED)
    fb.op('ToSFloat', dst=nwc, src=b.call(LM + 'get_currentCouncilNumber', lm))
    fb.op('Mov', dst=iy, src=zi)
    b.loop_head(yl)
    fb.op('JSGte', a=iy, b=nf, offset=yd)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, iy), 'ent.Faction'))
    fb.op('Incr', dst=iy)
    fb.op('JNull', reg=y, offset=yl)
    fb.op('JEq', a=y, b=fac, offset=yl)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=yl)
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, y), offset=yl)
    if mine_c is not None:
        oth = _uid('pno')
        fb.op('Mov', dst=cast, src=b.call(CR + 'getPlayerVotes', r, y))
        fb.op('JSLte', a=cast, b=zi, offset=cnt)  # no ballot: it may still join us
        det = b.call(CR + 'getPlayerVoteDetails', r, y)
        fb.op('JNull', reg=det, offset=cnt)
        fb.op('JSLte', a=b.field(det, 'length'), b=zi, offset=cnt)
        e0 = b.call('hl.types.ArrayObj.getDyn', det, zi)
        fb.op('JNull', reg=e0, offset=cnt)
        o0 = fb.get(e0, 'voteOption')
        fb.op('JNull', reg=o0, offset=cnt)
        _same_choice(fb, b, cx, b.cast(o0, 'EResolutionChoice'), mine_c, oth)
        fb.op('JAlways', offset=cnt)  # backs our choice
        fb.label(oth)
        fb.op('JAlways', offset=sk)  # backs another choice: not on our side
        fb.label(cnt)
    fb.op('Mov', dst=left, src=b.call(LM + 'getFactionVotesLeft', lm, r, y, nl3))
    mg = _uid('pnm')
    fb.op('JSGt', a=b.call(LM + 'getFactionTotalPlacedVotes', lm, y), b=zi, offset=mg)  # a placed ballot (a human's too)
    _map_val(fb, b, cx, vmg, y, kp, dst=pv)  # no marker: its first call has not run, all it may cast counts
    fb.op('JSLt', a=pv, b=nwc, offset=kp)
    fb.label(mg)
    fb.op('JSLte', a=left, b=b.const('i32', CN_TENT_MARGIN), offset=kp)
    fb.op('Mov', dst=left, src=b.const('i32', CN_TENT_MARGIN))
    fb.label(kp)
    fb.op('Add', dst=dst, a=dst, b=left)
    fb.label(sk)
    fb.op('JFalse', cond=b.call(LM + 'hasAction', lm, y), offset=yl)
    fb.op('Incr', dst=pend)
    fb.op('JAlways', offset=yl)
    fb.label(yd)


def _answer(fb, b, cx, lm, facs, nf, fac, r, mine_c, dst, start, fd):
    """`dst` (i32) = what the factions that can still commit and already back another choice than register `mine_c` of
    resolution register `r` may still add there: each can raise its ballot to the usable votes it has (`getFactionSpendableVotes`
    less what it cast on `r`), and a faction that can win by it does (a surplus cut answers the opposition to the vote,
    govlead 033747 C5). Only a faction that commits after us counts (an AI faction whose turn in the commit order,
    `_turn_of`, is before ours has committed by our last call, its ballot is on the open tally; a human has no turn), and
    one that has placed its ballot this council may move CN_TENT_MARGIN at most, as in `_pending` (govlead 050737: a
    placed rival's whole bank counted as its answer). A faction without a ballot there is not counted (`_pending` counts
    it on our side)."""
    i32 = cx.t('i32')
    zi = b.const('i32', 0)
    y = fb.reg(cx.t('ent.Faction'))
    iy, cast, add = fb.reg(i32), fb.reg(i32), fb.reg(i32)
    yl, yd, nx, hm, mg, kp = (_uid(p) for p in ('ansl', 'ansd', 'ansx', 'ansh', 'ansm', 'ansk'))
    nulu = _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)
    dd, nwc, pv = fb.reg(i32), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    vmg = _global_map(fb, b, cx, CN_VOTED)
    fb.op('ToSFloat', dst=nwc, src=b.call(LM + 'get_currentCouncilNumber', lm))
    fb.op('Mov', dst=dst, src=zi)
    fb.op('Mov', dst=iy, src=zi)
    b.loop_head(yl)
    fb.op('JSGte', a=iy, b=nf, offset=yd)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, iy), 'ent.Faction'))
    fb.op('Incr', dst=iy)
    fb.op('JNull', reg=y, offset=yl)
    fb.op('JEq', a=y, b=fac, offset=yl)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', y), offset=yl)
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, y), offset=yl)
    fb.op('JFalse', cond=b.call(LM + 'hasAction', lm, y), offset=yl)
    fb.op('JFalse', cond=b.field(y, 'isAI'), offset=hm)  # a human may act at any time
    _turn_dist(fb, b, iy, start, nf, dd)
    fb.op('JSLt', a=dd, b=fd, offset=yl)  # commits before us: its ballot is final on the open tally by our last call
    fb.label(hm)
    fb.op('Mov', dst=cast, src=b.call(CR + 'getPlayerVotes', r, y))
    fb.op('JSLte', a=cast, b=zi, offset=yl)  # no ballot there
    det = b.call(CR + 'getPlayerVoteDetails', r, y)
    fb.op('JNull', reg=det, offset=yl)
    fb.op('JSLte', a=b.field(det, 'length'), b=zi, offset=yl)
    e0 = b.call('hl.types.ArrayObj.getDyn', det, zi)
    fb.op('JNull', reg=e0, offset=yl)
    o0 = fb.get(e0, 'voteOption')
    fb.op('JNull', reg=o0, offset=yl)
    _same_choice(fb, b, cx, b.cast(o0, 'EResolutionChoice'), mine_c, nx)
    fb.op('JAlways', offset=yl)  # backs our choice
    fb.label(nx)
    fb.op('Sub', dst=add, a=b.call(LM + 'getFactionSpendableVotes', lm, y, nulu), b=cast)
    fb.op('JSLte', a=add, b=zi, offset=yl)
    fb.op('JSGt', a=b.call(LM + 'getFactionTotalPlacedVotes', lm, y), b=zi, offset=mg)  # a placed ballot (a human's too)
    _map_val(fb, b, cx, vmg, y, kp, dst=pv)  # no marker: its first call has not run, all it may cast counts
    fb.op('JSLt', a=pv, b=nwc, offset=kp)
    fb.label(mg)
    fb.op('JSLte', a=add, b=b.const('i32', CN_TENT_MARGIN), offset=kp)
    fb.op('Mov', dst=add, src=b.const('i32', CN_TENT_MARGIN))
    fb.label(kp)
    fb.op('Add', dst=dst, a=dst, b=add)
    fb.op('JAlways', offset=yl)
    fb.label(yd)


def _turn_dist(fb, b, iy, start, nf, dst):
    """i32 `dst` = the distance of the faction at list index `iy` - 1 (`iy` already stepped past it) from list index
    `start`, cyclic: its place in the commit order of `build_council_commit` (smaller commits first)."""
    ok = _uid('tdo')
    fb.op('Sub', dst=dst, a=iy, b=start)
    fb.op('Sub', dst=dst, a=dst, b=b.const('i32', 1))
    fb.op('JSGte', a=dst, b=b.const('i32', 0), offset=ok)
    fb.op('Add', dst=dst, a=dst, b=nf)
    fb.label(ok)


def _turn_of(fb, b, cx, lm, facs, nf, fac, start, fd):
    """i32 `start` = the council number mod the faction count (where the commit order of `build_council_commit` begins),
    `fd` = `fac`'s distance from it (`_turn_dist`)."""
    zi = b.const('i32', 0)
    sl, sd, fl, fe, fn = (_uid(p) for p in ('tos', 'tod', 'tof', 'toe', 'ton'))
    y, iy = fb.reg(cx.t('ent.Faction')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=start, src=b.call(LM + 'get_currentCouncilNumber', lm))
    fb.op('Mov', dst=fd, src=zi)
    fb.op('JSLte', a=nf, b=zi, offset=fe)
    b.loop_head(sl)
    fb.op('JSLt', a=start, b=nf, offset=sd)
    fb.op('Sub', dst=start, a=start, b=nf)
    fb.op('JAlways', offset=sl)
    fb.label(sd)
    fb.op('Mov', dst=iy, src=zi)
    b.loop_head(fl)
    fb.op('JSGte', a=iy, b=nf, offset=fe)
    fb.op('Mov', dst=y, src=b.cast(b.call('hl.types.ArrayObj.getDyn', facs, iy), 'ent.Faction'))
    fb.op('Incr', dst=iy)
    fb.op('JEq', a=y, b=fac, offset=fn)
    fb.op('JAlways', offset=fl)
    fb.label(fn)
    _turn_dist(fb, b, iy, start, nf, fd)
    fb.label(fe)


def _first_choice(fb, b, r, fac, zi, dst, skip):
    """Read the first ballot entry's `voteOption` from `getPlayerVoteDetails(r, fac)` into choice register `dst`, jumping
    to `skip` when the details list, first entry, or `voteOption` is absent/empty."""
    det = b.call(CR + 'getPlayerVoteDetails', r, fac)
    fb.op('JNull', reg=det, offset=skip)
    fb.op('JSLte', a=b.field(det, 'length'), b=zi, offset=skip)
    e0 = b.call('hl.types.ArrayObj.getDyn', det, zi)
    fb.op('JNull', reg=e0, offset=skip)
    o0 = fb.get(e0, 'voteOption')
    fb.op('JNull', reg=o0, offset=skip)
    fb.op('Mov', dst=dst, src=b.cast(o0, 'EResolutionChoice'))


def emit_lost_drop(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, end):
    """Each resolution of the agenda (`arr`, `np_` entries) where `fac` holds votes (vanilla's ballot: one choice) and the
    open ballot already decides against it is zeroed, so the Influence those votes would cost stays. Decided: the votes
    on our choice (every holder, minor houses included) plus everything the factions that have not committed may still
    cast there (`_pending`: `getFactionVotesLeft`, all of it on our side, or CN_TENT_MARGIN for a faction whose ballot is placed) plus the tie-breaker's CN_TIE_VOTES is below the best other
    choice, and (`_answer`) our choice plus what we can still raise (`getFactionSpendableVotes` less the ballot) is not below the
    best other choice plus what the uncommitted factions backing it can still raise (the room credit counts only when no faction can still commit, a faction on another choice adds nothing to our side: govlead 054923 C2); that second test applies only to a ballot
    that does not lead the open ballot and costs Influence (d810fe1 overturned by govlead 042317, lines 26527 / 37128). Only readable public votes enter. Jumps to `end` when done; row `cnact` act `lost` per ballot dropped."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    facs, nf = _faction_list(fb, b, st, end)
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    r, mine_c, c = fb.reg(crt), fb.reg(ect), fb.reg(ect)
    j, k, ours, best, cv, pot, mine, pi0, pnd, free = (fb.reg(i32) for _ in range(10))
    stock = fb.reg(f64)
    ans, room, start, fd = (fb.reg(i32) for _ in range(4))
    _turn_of(fb, b, cx, lm, facs, nf, fac, start, fd)
    nl3 = _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    nulu = _null_arg(fb, cx, LM + 'getFactionSpendableVotes', 2)
    lp, ck, cd, diff, dr, rk, rk2, rk3 = (
        _uid(p) for p in ('cldr', 'cldk', 'cldd', 'cldf', 'cldx', 'cldy', 'cldz', 'cldw'))
    fb.op('Mov', dst=j, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=j, b=np_, offset=end)
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset=lp)
    emit_pledge_skip(fb, b, cx, fac, lm, r, lp)
    fb.op('Mov', dst=mine, src=b.call(CR + 'getPlayerVotes', r, fac))
    fb.op('JSLte', a=mine, b=zi, offset=lp)
    _first_choice(fb, b, r, fac, zi, mine_c, lp)  # our ballot: its choice is the first (only) entry
    # drop losing ballots cleanly to per-resolution free votes, freeing pooled standing CouncilVotes too
    fb.op('Mov', dst=free, src=b.call(CR + 'getFreeVotes', r, fac))
    fb.op('JSLte', a=mine, b=free, offset=lp)
    _open_votes(fb, b, cx, r, facs, nf, mine_c, ours)
    # the best other choice on the open ballot
    ca = b.cast(fb.get(r, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca, offset=lp)
    fb.op('Mov', dst=best, src=zi)
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(ck)
    fb.op('JSGte', a=k, b=b.field(ca, 'length'), offset=cd)
    fb.op('Mov', dst=c, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, k), 'EResolutionChoice'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset=ck)
    _same_choice(fb, b, cx, c, mine_c, diff)
    fb.op('JAlways', offset=ck)  # our own choice
    fb.label(diff)
    _open_votes(fb, b, cx, r, facs, nf, c, cv)
    fb.op('JSLte', a=cv, b=best, offset=ck)
    fb.op('Mov', dst=best, src=cv)
    fb.op('JAlways', offset=ck)
    fb.label(cd)
    # everything the factions that have not committed may still add to our choice
    fb.op('Mov', dst=pot, src=zi)
    fb.op('Mov', dst=pnd, src=zi)  # `_pending` adds to it
    _pending(fb, b, cx, lm, facs, nf, fac, r, nl3, pot, pnd, mine_c)
    fb.op('Add', dst=pot, a=pot, b=ours)
    fb.op('Add', dst=pot, a=pot, b=b.const('i32', CN_TIE_VOTES))
    fb.op('JSLt', a=pot, b=best, offset=dr)  # cannot win whatever it adds
    # ... and not beaten by the answer of a faction that already backs another choice: the richer rival raises its ballot
    # to what it can pay (govlead 033747 C5: Smugglers kept 230 / 160 against Fremen's placed 280 / 270 with Fremen's 1215
    # Influence unspent; Fremen cut to 270 as the last mover and won, 390 paid for nothing)
    # the answer of a later mover is feared by a leading ballot too (govlead 050737 C8: Fremen kept a leading 410 paid, the
    # last movers cut to a margin above it and won 482 v 453); 042317's drops were the rivals' whole banks, now bounded
    _answer(fb, b, cx, lm, facs, nf, fac, r, mine_c, ans, start, fd)
    fb.op('Sub', dst=room, a=b.call(LM + 'getFactionSpendableVotes', lm, fac, nulu), b=mine)
    fb.op('JSGte', a=room, b=zi, offset=rk)
    fb.op('Mov', dst=room, src=zi)
    fb.label(rk)
    # only what `topup` can raise counts: nothing else puts votes on the ballot (govlead 050737 C8: the whole bank as room
    # kept a paid 410 that lost by 29)
    fb.op('JSLte', a=room, b=b.const('i32', CN_TOPUP_MAX), offset=rk2)
    fb.op('Mov', dst=room, src=b.const('i32', CN_TOPUP_MAX))
    fb.label(rk2)
    # `topup` raises a ballot only while no faction can still commit (`pnd` 0), so with a later committer the ballot cannot
    # be raised past what it is: no room credit (govlead 054923 C2: Atreides 1367 v 1433, 60 of room credited, Harkonnen the
    # last committer cut to 1390 and won; the answer of a later committer is the whole of what it can bring)
    fb.op('JSLte', a=pnd, b=zi, offset=rk3)
    fb.op('Mov', dst=room, src=zi)
    fb.label(rk3)
    fb.op('Add', dst=room, a=room, b=pot)
    fb.op('Add', dst=ans, a=ans, b=best)
    fb.op('JSGte', a=room, b=ans, offset=lp)  # still winnable
    fb.label(dr)
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    fb.op('Mov', dst=pi0, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    b.call('logic.ai.Politics.setVotes', 0, r, mine_c, free)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'lost'), ('r', b.cast(fb.get(r, 'kind'), 'String')), ('n', mine),
             ('want', best), ('inf', stock), ('inf2', pi0), ('obj', obj), ('res', one), ('ld', pot), ('sd', ours), ('pnd', pnd)])
    fb.op('JAlways', offset=lp)


def _trim_step(fb, b, dst, mine, fr, skip, is_f64, hi, lo, tmp=None):
    """Set `dst = max(fr, mine - ceil10(hi - lo))`; jump to `skip` if `dst >= mine` (nothing to trim)."""
    if is_f64:
        fb.op('Sub', dst=tmp, a=hi, b=lo)
        fb.op('Add', dst=tmp, a=tmp, b=b.const('f64', CN_VOTE_STEP - 0.0001))
        fb.op('SDiv', dst=tmp, a=tmp, b=b.const('f64', CN_VOTE_STEP))
        fb.op('Mul', dst=dst, a=b.to_int(tmp), b=b.const('i32', CN_VOTE_STEP))
    else:
        fb.op('Sub', dst=dst, a=hi, b=lo)
        fb.op('Add', dst=dst, a=dst, b=b.const('i32', CN_VOTE_STEP - 1))
        fb.op('SDiv', dst=dst, a=dst, b=b.const('i32', CN_VOTE_STEP))
        fb.op('Mul', dst=dst, a=dst, b=b.const('i32', CN_VOTE_STEP))
    fb.op('Sub', dst=dst, a=mine, b=dst)
    lbl = _uid('trfr')
    fb.op('JSGte', a=dst, b=fr, offset=lbl)
    fb.op('Mov', dst=dst, src=fr)
    fb.label(lbl)
    fb.op('JSGte', a=dst, b=mine, offset=skip)


def emit_shed(fb, b, cx, helpers, fac, st, lm, arr, np_, tr, obj, fit, goal, lead):
    """Zero vanilla's paid ballots on the agenda's other resolutions (not `tr`, the objective's) only as far as `goal` asks,
    the ones that are not leading the open ballot first (their choice's votes, every holder, not above the best other
    choice's), then the leading ones: a ballot that is winning a charter is the last to go. Before 2026-12-18 every one went
    first (6137e0c, `build_council_vote` "room"); pivot4 C6 dropped Atreides' CHOAMNegotiations ballot (100 paid votes,
    leading 131 vs 55) for a Governor ballot of income votes alone, with 253 Influence unspent.
    fit False: `goal` (i32) = the votes the target ballot still needs beyond `getFactionVotesLeft`; stops once the engine
    leaves that room. fit True: `goal` (f64) = the Influence the placed votes may cost (`getFactionPlacedInfluence`); stops
    once they cost no more. Row `cnact` act `zero` (`fl` room / fit) per ballot dropped.
    `lead` (i32) gates the second pass, the leading ballots (a winning charter is given up only for a vote the deny must
    carry itself; govlead 042317 C9: Atreides zeroed a leading 1300 TaxNegociations ballot for a 550 pooled Governor share
    that the others' caps (3268 vs a reach of 1626) carried anyway, and the charter fell 39 vs 30). fit False: the votes the
    leading ballots must still free (`getFactionVotesLeft` reaching it ends the pass, 0 skips it); fit True: the pass runs
    only when `lead` is 0 (no pooled share). The second pass also spares every leading charter ballot (`HResolutions.isCharter`)
    when the objective's ballot `tr` is no charter: what a ballot wins ranks charter over none, so the Governor ballot is
    never zeroed to fund a Diplomatic Congresses ballot (125938 C12 g7206: Atreides' winning DuneGovernor 870 v 688 zeroed
    for a 20-vote ballot, refines 7dbb60a). The caller clamps the ballot to the room left."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi = b.const('i32', 0)
    end = _uid('shde')
    facs, nf = _faction_list(fb, b, st, end)
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    r, mine_c, c = fb.reg(crt), fb.reg(ect), fb.reg(ect)
    j, k, ours, best, cv, mine, fr, lv = (fb.reg(i32) for _ in range(8))
    pif = fb.reg(f64)
    nulv = _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    for p in (0, 1):
        lp, ck, cd, diff, pe = (_uid(s) for s in ('shl', 'shk', 'shd', 'shf', 'shp'))
        fb.op('Mov', dst=j, src=zi)
        if p == 1 and fit:
            fb.op('JSGt', a=lead, b=zi, offset=end)
        if p == 1:
            tkd = b.cast(fb.get(tr, 'kind'), 'String')
        b.loop_head(lp)
        if fit:
            fb.op('ToSFloat', dst=pif, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
            fb.op('JSLte', a=pif, b=goal, offset=end)
        else:
            tgt = lead if p == 1 else goal
            fb.op('Mov', dst=lv, src=b.call(LM + 'getFactionVotesLeft', lm, tr, fac, nulv))
            fb.op('JSGte', a=lv, b=tgt, offset=end)
        fb.op('JSGte', a=j, b=np_, offset=pe)
        fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
        fb.op('Incr', dst=j)
        fb.op('JNull', reg=r, offset=lp)
        fb.op('JEq', a=r, b=tr, offset=lp)
        emit_pledge_skip(fb, b, cx, fac, lm, r, lp)
        if p == 0:  # pass 1 spares every charter ballot (leading or not) so non-charters shed first
            fb.op('JTrue', cond=b.call('$HResolutions.isCharter', b.cast(fb.get(r, 'kind'), 'String')), offset=lp)
        else:  # pass 2: charters outrank non-charters; only a charter or victory-stop (LossOfRights / CHOAMDilution) may shed one
            shok = _uid('shok')
            fb.op('JFalse', cond=b.call('$HResolutions.isCharter', b.cast(fb.get(r, 'kind'), 'String')), offset=shok)
            fb.op('JNull', reg=tkd, offset=lp)
            fb.op('JTrue', cond=b.call('$HResolutions.isCharter', tkd), offset=shok)
            fb.op('JEq', a=b.call('String.__compare', tkd, fb.dyn(fb.string('LossOfRights'))), b=zi, offset=shok)
            fb.op('JNotEq', a=b.call('String.__compare', tkd, fb.dyn(fb.string('CHOAMDilution'))), b=zi, offset=lp)
            fb.label(shok)
        fb.op('Mov', dst=mine, src=b.call(CR + 'getPlayerVotes', r, fac))
        fb.op('Mov', dst=fr, src=b.call(CR + 'getFreeVotes', r, fac))
        fb.op('JSLte', a=mine, b=fr, offset=lp)  # nothing paid there
        _first_choice(fb, b, r, fac, zi, mine_c, lp)
        if p == 0:  # the first pass leaves a ballot that leads the open ballot
            _open_votes(fb, b, cx, r, facs, nf, mine_c, ours)
            ca = b.cast(fb.get(r, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
            fb.op('JNull', reg=ca, offset=lp)
            fb.op('Mov', dst=best, src=zi)
            fb.op('Mov', dst=k, src=zi)
            b.loop_head(ck)
            fb.op('JSGte', a=k, b=b.field(ca, 'length'), offset=cd)
            fb.op('Mov', dst=c, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, k), 'EResolutionChoice'))
            fb.op('Incr', dst=k)
            fb.op('JNull', reg=c, offset=ck)
            _same_choice(fb, b, cx, c, mine_c, diff)
            fb.op('JAlways', offset=ck)
            fb.label(diff)
            _open_votes(fb, b, cx, r, facs, nf, c, cv)
            fb.op('JSLte', a=cv, b=best, offset=ck)
            fb.op('Mov', dst=best, src=cv)
            fb.op('JAlways', offset=ck)
            fb.label(cd)
            fb.op('JSGt', a=ours, b=best, offset=lp)
        # trim only the excess above `goal` / room needed, keeping free votes intact
        _trim_step(fb, b, cv, mine, fr, lp, fit, pif if fit else tgt, goal if fit else lv, pif)
        b.call('logic.ai.Politics.setVotes', 0, r, mine_c, cv)
        _log_ev(fb, b, cx, helpers, 'cnact',
                [('f', fb.get(fac, 'kind')), ('act', 'zero'), ('r', b.cast(fb.get(r, 'kind'), 'String')), ('n', mine),
                 ('inf', b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE))), ('obj', obj),
                 ('fl', 'fit' if fit else 'room'), ('res', b.const('i32', 1))])
        fb.op('JAlways', offset=lp)
        fb.label(pe)
    fb.label(end)


def emit_surplus_cut(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, rsv, skip1, skip2, end):
    """Each yes / no resolution of the agenda (`arr`, `np_` entries; not the resolutions in registers `skip1` / `skip2`, the
    faction votes, whose compiled tally is scaled per candidate) where `fac` holds paid votes (vanilla's ballot, one choice;
    vanilla paid them because the choice mattered, interest > 1). The opposition's reach = the best other choice's votes now
    (every holder) + what each faction that has not committed may still add there (`_pending`) + CN_TIE_VOTES +
    CN_CUT_MARGIN; the safe ballot is the smallest step above `reach + 1 - (our side without our own paid votes)`.
    Above it the ballot is cut to it, or to the free votes (0 when none): Influence is charged once at the close for every
    vote beyond the income and a ballot can be replaced until the faction commits (docs/REVERSING.md "Vote timing and the
    open ballot"), so a vote past the margin only costs. Below it, `topup`: only when no other faction can still commit
    (`pnd` 0: nobody can answer), the raise is at most CN_TOPUP_MAX votes and `getFactionVotesLeft`, and the Influence the
    placed votes then cost is within the stock less `rsv` (f64, the reserve), else the ballot is put back; a gap beyond
    that is left to the `lost` drop. Jumps to `end` when done; rows `cnact` act `cut` / `topup` (`n` the ballot before,
    `want` after, `ld` the reach, `sd` the side's votes without ours, `cap` the best other choice's votes; `topup` `res` 0 =
    undone)."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi = b.const('i32', 0)
    facs, nf = _faction_list(fb, b, st, end)
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    r, mine_c, c = fb.reg(crt), fb.reg(ect), fb.reg(ect)
    j, k, ours, best, cv, reach, mine, base, need, keep, free, pnd, dl = (fb.reg(i32) for _ in range(13))
    q, q2, stock = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    nl3 = _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    lp, ck, cd, diff, pos, kp, kf, up, tk = (
        _uid(p) for p in ('scur', 'scuk', 'scud', 'scuf', 'scup', 'scux', 'scuv', 'scut', 'scuo'))
    fb.op('Mov', dst=j, src=zi)
    b.loop_head(lp)
    fb.op('JSGte', a=j, b=np_, offset=end)
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset=lp)
    fb.op('JEq', a=r, b=skip1, offset=lp)
    fb.op('JEq', a=r, b=skip2, offset=lp)
    emit_pledge_skip(fb, b, cx, fac, lm, r, lp)
    fb.op('Mov', dst=mine, src=b.call(CR + 'getPlayerVotes', r, fac))
    fb.op('Mov', dst=free, src=b.call(CR + 'getFreeVotes', r, fac))
    fb.op('JSLte', a=mine, b=free, offset=lp)  # nothing paid there
    _first_choice(fb, b, r, fac, zi, mine_c, lp)
    _open_votes(fb, b, cx, r, facs, nf, mine_c, ours)
    ca = b.cast(fb.get(r, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca, offset=lp)
    fb.op('Mov', dst=best, src=zi)
    fb.op('Mov', dst=k, src=zi)
    b.loop_head(ck)
    fb.op('JSGte', a=k, b=b.field(ca, 'length'), offset=cd)
    fb.op('Mov', dst=c, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, k), 'EResolutionChoice'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset=ck)
    _same_choice(fb, b, cx, c, mine_c, diff)
    fb.op('JAlways', offset=ck)  # our own choice
    fb.label(diff)
    _open_votes(fb, b, cx, r, facs, nf, c, cv)
    fb.op('JSLte', a=cv, b=best, offset=ck)
    fb.op('Mov', dst=best, src=cv)
    fb.op('JAlways', offset=ck)
    fb.label(cd)
    # reach = best other + everything the factions that have not committed may still cast + the tie-breaker + the margin
    fb.op('Mov', dst=reach, src=best)
    fb.op('Mov', dst=pnd, src=zi)  # `_pending` adds to it
    _pending(fb, b, cx, lm, facs, nf, fac, r, nl3, reach, pnd)
    fb.op('Add', dst=reach, a=reach, b=b.const('i32', CN_TIE_VOTES + CN_CUT_MARGIN))
    # the side without our own ballot; the smallest step that still beats the reach (a ballot is never below the free votes)
    fb.op('Sub', dst=base, a=ours, b=mine)
    fb.op('Sub', dst=need, a=reach, b=base)
    fb.op('Incr', dst=need)
    fb.op('Mov', dst=keep, src=zi)
    fb.op('JSLte', a=need, b=zi, offset=pos)
    fb.op('ToSFloat', dst=q, src=need)
    fb.op('Add', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP))
    fb.op('Mul', dst=keep, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
    fb.label(pos)
    fb.op('JSGte', a=keep, b=free, offset=kp)
    fb.op('Mov', dst=keep, src=free)
    fb.label(kp)
    fb.op('JSGt', a=keep, b=mine, offset=up)  # short of the reach: the top-up below
    fb.op('JSGte', a=keep, b=mine, offset=lp)  # nothing to cut
    # free standing CouncilVotes cost 0 Influence: never cut when placed Influence <= 0, and clamp cut to paid votes
    fb.op('Mov', dst=dl, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('JSLte', a=dl, b=zi, offset=lp)
    fb.op('Add', dst=dl, a=dl, b=b.const('i32', CN_VOTE_STEP - 1))
    fb.op('SDiv', dst=dl, a=dl, b=b.const('i32', CN_VOTE_STEP))
    fb.op('Mul', dst=dl, a=dl, b=b.const('i32', CN_VOTE_STEP))
    fb.op('Sub', dst=dl, a=mine, b=dl)
    fb.op('JSLte', a=dl, b=keep, offset=kf)
    fb.op('Mov', dst=keep, src=dl)
    fb.label(kf)
    fb.op('JSGte', a=keep, b=mine, offset=lp)
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    b.call('logic.ai.Politics.setVotes', 0, r, mine_c, keep)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'cut'), ('r', b.cast(fb.get(r, 'kind'), 'String')), ('n', mine),
             ('want', keep), ('cap', best), ('ld', reach), ('sd', base), ('inf', stock),
             ('inf2', b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp)), ('obj', obj), ('res', b.const('i32', 1))])
    fb.op('JAlways', offset=lp)
    # the top-up: the ballot is short of the reach, and no faction that can still commit may answer it (the last to commit
    # reads a final field). Raised to the step that beats the reach when that costs at most CN_TOPUP_MAX votes, fits the
    # votes the engine still takes and the Influence above the reserve; else left as it is (`lost` drops it when it cannot win)
    fb.label(up)
    from rules.councilsmart import emit_is_tier0
    topup_ok = _uid('scu0')
    emit_is_tier0(fb, b, cx, r, None, fac, lp, topup_ok)
    fb.label(topup_ok)
    fb.op('JSGt', a=pnd, b=zi, offset=lp)
    fb.op('Sub', dst=dl, a=keep, b=mine)
    fb.op('JSGt', a=dl, b=b.const('i32', CN_TOPUP_MAX), offset=lp)
    fb.op('JSGt', a=dl, b=b.call(LM + 'getFactionVotesLeft', lm, r, fac, nl3), offset=lp)
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    pb = fb.reg(f64)
    fb.op('ToSFloat', dst=pb, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    b.call('logic.ai.Politics.setVotes', 0, r, mine_c, keep)
    fb.op('ToSFloat', dst=q, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('Sub', dst=q2, a=stock, b=rsv)
    emit_pledge_cap_clamp(fb, b, cx, fac, lm, q2)
    ok = fb.reg(i32)
    fb.op('Mov', dst=ok, src=b.const('i32', 1))
    fb.op('JSLte', a=q, b=q2, offset=tk)
    fb.op('JSLte', a=q, b=pb, offset=tk)  # the raise costs no Influence (income votes): the reserve is not touched
    b.call('logic.ai.Politics.setVotes', 0, r, mine_c, mine)  # the stock cannot pay it beyond the reserve: undone
    fb.op('Mov', dst=ok, src=zi)
    fb.label(tk)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'topup'), ('r', b.cast(fb.get(r, 'kind'), 'String')), ('n', mine),
             ('want', keep), ('cap', best), ('ld', reach), ('sd', base), ('inf', stock),
             ('inf2', b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp)), ('obj', obj), ('res', ok)])
    fb.op('JAlways', offset=lp)


def _emit_defend_ballot(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr, facs, nf,
                        r, def_ch, prev_ch, prev_mine, mine_def, opp_votes, def_votes,
                        done_lbl, act_ok, act_skip, fl_shed, r_log, ch_log,
                        spare_si=False, best_other_def=None, max_add_inf=None):
    """Shared ballot-defense engine for `emit_sale_incentive_guard` and `emit_base_regen_guard`.
    Defends `def_ch` on resolution `r` against `opp_votes + _answer(def_ch)` (+ `CN_TIE_VOTES` for `want_safe`, falling back
    to `want_min` without the tie cushion). Sheds non-objective, non-pledged ballots (`r2 != r`, `r2 != tr`, non-charters first;
    sparing `SaleIncentive` when `spare_si`) if needed for vote room or `inf_reserve` / pledge cap, rolling back to
    `(prev_ch, prev_mine)` if unaffordable. Always exits via `done_lbl`."""
    from rules.councilobj import inf_reserve
    f64, i32, string = cx.t('f64'), cx.t('i32'), cx.t('String')
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    ans, start, fd = (fb.reg(i32) for _ in range(3))
    _turn_of(fb, b, cx, lm, facs, nf, fac, start, fd)
    _answer(fb, b, cx, lm, facs, nf, fac, r, def_ch, ans, start, fd)
    opp_min, opp_safe, base, need_s, need_m, want_s, want_m, want, free, avail, now = (fb.reg(i32) for _ in range(11))
    fb.op('Add', dst=opp_min, a=opp_votes, b=ans)
    fb.op('Add', dst=opp_safe, a=opp_min, b=b.const('i32', CN_TIE_VOTES))
    fb.op('JSGt', a=def_votes, b=opp_safe, offset=done_lbl)
    if best_other_def is not None:
        fb.op('JSGt', a=best_other_def, b=opp_safe, offset=done_lbl)
    fb.op('Sub', dst=base, a=def_votes, b=mine_def)
    fb.op('Sub', dst=need_s, a=opp_safe, b=base)
    fb.op('Incr', dst=need_s)
    fb.op('JSLte', a=need_s, b=zi, offset=done_lbl)
    q, q2, pb, lim_inf, stock, rsv, over, othf = (fb.reg(f64) for _ in range(8))
    fb.op('Mov', dst=free, src=b.call(CR + 'getFreeVotes', r, fac))

    def _step_up(need_r, dst_r):
        fb.op('ToSFloat', dst=q, src=need_r)
        fb.op('Add', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP - 1))
        fb.op('SDiv', dst=q, a=q, b=b.const('f64', CN_VOTE_STEP))
        fb.op('Mul', dst=dst_r, a=b.to_int(q), b=b.const('i32', CN_VOTE_STEP))
        gf = _uid('sgfr')
        fb.op('JSGte', a=dst_r, b=free, offset=gf)
        fb.op('Mov', dst=dst_r, src=free)
        fb.label(gf)

    _step_up(need_s, want_s)
    fb.op('JSLte', a=want_s, b=mine_def, offset=done_lbl)
    fb.op('Sub', dst=need_m, a=opp_min, b=base)
    fb.op('Incr', dst=need_m)
    fb.op('Mov', dst=want_m, src=zi)
    wm_dn = _uid('sgwm')
    fb.op('JSLte', a=need_m, b=zi, offset=wm_dn)
    _step_up(need_m, want_m)
    fb.label(wm_dn)
    nl3 = _null_arg(fb, cx, LM + 'getFactionVotesLeft', 3)
    nulp = _null_arg(fb, cx, LM + 'getFactionPlacedInfluence', 2)
    fb.op('Add', dst=avail, a=prev_mine, b=b.call(LM + 'getFactionVotesLeft', lm, r, fac, nl3))
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE)))
    inf_reserve(fb, b, cx, fac, rsv)
    fb.op('ToSFloat', dst=pb, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('Sub', dst=q2, a=stock, b=rsv)
    fb.op('Mov', dst=lim_inf, src=q2)
    lpb = _uid('sglp')
    fb.op('JSGte', a=lim_inf, b=pb, offset=lpb)
    fb.op('Mov', dst=lim_inf, src=pb)
    fb.label(lpb)
    if max_add_inf is not None:
        wcap = fb.reg(f64)
        fb.op('Add', dst=wcap, a=pb, b=max_add_inf)
        lwc = _uid('sglw')
        fb.op('JSLte', a=lim_inf, b=wcap, offset=lwc)
        fb.op('Mov', dst=lim_inf, src=wcap)
        fb.label(lwc)
    emit_pledge_cap_clamp(fb, b, cx, fac, lm, lim_inf)
    oth, max_av, sh_goal, k, m2, fr2, avail_inf, drop = (fb.reg(i32) for _ in range(8))
    r2, c2 = fb.reg(crt), fb.reg(ect)
    skip_why = fb.reg(string)
    fb.op('Mov', dst=skip_why, src=fb.string('-'))

    def _skip_shed(r2_reg, lbl):
        fb.op('JNull', reg=r2_reg, offset=lbl)
        fb.op('JEq', a=r2_reg, b=r, offset=lbl)
        if tr is not None:
            fb.op('JEq', a=r2_reg, b=tr, offset=lbl)
        if spare_si:
            fb.op('JEq', a=b.call('String.__compare', b.cast(fb.get(r2_reg, 'kind'), 'String'),
                                  fb.dyn(fb.string('SaleIncentive'))), b=zi, offset=lbl)
        emit_pledge_skip(fb, b, cx, fac, lm, r2_reg, lbl)

    def _sum_sheddable(dst_oth):
        slp, sdn = _uid('sgol'), _uid('sgod')
        fb.op('Mov', dst=dst_oth, src=zi)
        fb.op('Mov', dst=k, src=zi)
        b.loop_head(slp)
        fb.op('JSGte', a=k, b=np_, offset=sdn)
        fb.op('Mov', dst=r2, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, k), 'logic.state.CouncilResolution'))
        fb.op('Incr', dst=k)
        _skip_shed(r2, slp)
        fb.op('Mov', dst=m2, src=b.call(CR + 'getPlayerVotes', r2, fac))
        fb.op('Mov', dst=fr2, src=b.call(CR + 'getFreeVotes', r2, fac))
        fb.op('JSLte', a=m2, b=fr2, offset=slp)
        fb.op('Sub', dst=m2, a=m2, b=fr2)
        fb.op('Add', dst=dst_oth, a=dst_oth, b=m2)
        fb.op('JAlways', offset=slp)
        fb.label(sdn)

    def _shed_non_obj(is_inf):
        sdn = _uid('sgsd')
        for p in (0, 1):
            slp, spe = _uid('sgsl'), _uid('sgsp')
            fb.op('Mov', dst=k, src=zi)
            b.loop_head(slp)
            if is_inf:
                fb.op('ToSFloat', dst=q, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
                fb.op('JSLte', a=q, b=lim_inf, offset=sdn)
                fb.op('JSLte', a=q, b=b.const('f64', 0), offset=sdn)
            else:
                fb.op('Add', dst=avail, a=prev_mine, b=b.call(LM + 'getFactionVotesLeft', lm, r, fac, nl3))
                fb.op('JSGte', a=avail, b=sh_goal, offset=sdn)
            fb.op('JSGte', a=k, b=np_, offset=spe)
            fb.op('Mov', dst=r2, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, k), 'logic.state.CouncilResolution'))
            fb.op('Incr', dst=k)
            _skip_shed(r2, slp)
            if p == 0:
                fb.op('JTrue', cond=b.call('$HResolutions.isCharter', b.cast(fb.get(r2, 'kind'), 'String')), offset=slp)
            fb.op('Mov', dst=m2, src=b.call(CR + 'getPlayerVotes', r2, fac))
            fb.op('Mov', dst=fr2, src=b.call(CR + 'getFreeVotes', r2, fac))
            fb.op('JSLte', a=m2, b=fr2, offset=slp)
            _first_choice(fb, b, r2, fac, zi, c2, slp)
            _trim_step(fb, b, drop, m2, fr2, slp, is_inf, q if is_inf else sh_goal, lim_inf if is_inf else avail, over)
            b.call('logic.ai.Politics.setVotes', 0, r2, c2, drop)
            _log_ev(fb, b, cx, helpers, 'cnact',
                    [('f', fb.get(fac, 'kind')), ('act', 'zero'), ('r', b.cast(fb.get(r2, 'kind'), 'String')),
                     ('n', m2), ('inf', stock), ('obj', obj), ('fl', fl_shed), ('res', one)])
            fb.op('JAlways', offset=slp)
            fb.label(spe)
        fb.label(sdn)

    pick_w, sh_go, try_set, ok_set, log_skip, no_fb, chk_m = (
        _uid(s) for s in ('sgpw', 'sgsg', 'sgts', 'sgok', 'sgsk', 'sgfb', 'sgcm'))
    # Reclaim non-objective ballots when `want_safe > avail` and shedding can reach `want_safe` (or `want_min`) within lim_inf
    fb.op('JSLte', a=want_s, b=avail, offset=pick_w)
    fb.op('Mov', dst=avail_inf, src=avail)
    fb.op('Sub', dst=q, a=stock, b=lim_inf)
    fb.op('JSLte', a=q, b=b.const('f64', 0), offset=no_fb)
    fb.op('Sub', dst=avail_inf, a=avail_inf, b=b.to_int(q))
    fb.label(no_fb)
    _sum_sheddable(oth)
    fb.op('JSLte', a=oth, b=zi, offset=pick_w)
    fb.op('Add', dst=max_av, a=avail, b=oth)
    fb.op('Add', dst=m2, a=avail_inf, b=oth)
    fb.op('Mov', dst=sh_goal, src=want_s)
    fb.op('JSLt', a=max_av, b=want_s, offset=chk_m)
    fb.op('JSGte', a=m2, b=want_s, offset=sh_go)
    fb.label(chk_m)
    fb.op('JSGte', a=avail, b=want_m, offset=pick_w)  # already cover want_min and shedding cannot reach want_safe
    fb.op('JSLte', a=want_m, b=mine_def, offset=pick_w)
    fb.op('JSLt', a=max_av, b=want_m, offset=pick_w)  # genuinely hopeless even after shedding: spare other ballots
    fb.op('JSLt', a=m2, b=want_m, offset=pick_w)      # over lim_inf even after shedding: spare other ballots
    fb.op('Mov', dst=sh_goal, src=want_m)
    fb.label(sh_go)
    _shed_non_obj(False)
    fb.label(pick_w)
    fb.op('Mov', dst=want, src=want_s)
    fb.op('JSLte', a=want_s, b=avail, offset=try_set)
    # Fall back to want_min (without +CN_TIE_VOTES) when want_safe still exceeds avail
    fb.op('JSLte', a=want_m, b=mine_def, offset=done_lbl)  # already beating opp_min without extra votes
    fb.op('Mov', dst=want, src=want_m)
    fb.op('JSLte', a=want_m, b=avail, offset=try_set)
    fb.op('Mov', dst=skip_why, src=fb.string('room'))
    fb.op('JAlways', offset=log_skip)
    # Attempt placement (at most 2 passes: want_safe, then want_min fallback if clipped by engine or Influence cap)
    b.loop_head(try_set)
    b.call('logic.ai.Politics.setVotes', 0, r, def_ch, want)
    fb.op('Mov', dst=now, src=b.call(CR + 'getPlayerVotes', r, fac))
    set_ok, eng_fail = _uid('sgso'), _uid('sgef')
    fb.op('JSGte', a=now, b=want, offset=set_ok)
    fb.op('JSLte', a=want, b=want_m, offset=eng_fail)
    fb.op('JSLte', a=want_m, b=mine_def, offset=done_lbl)
    fb.op('JSGt', a=want_m, b=avail, offset=eng_fail)
    fb.op('Mov', dst=want, src=want_m)
    fb.op('JAlways', offset=try_set)
    fb.label(eng_fail)
    fb.op('Mov', dst=skip_why, src=fb.string('engine'))
    fb.op('JAlways', offset=log_skip)
    fb.label(set_ok)
    fb.op('ToSFloat', dst=q, src=b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp))
    fb.op('JSLte', a=q, b=lim_inf, offset=ok_set)
    inf_sh, wm_rb, inf_fail = _uid('sgis'), _uid('sgrb'), _uid('sgif')
    fb.op('JSLte', a=want, b=want_m, offset=inf_sh)
    fb.op('JSLte', a=want_m, b=mine_def, offset=wm_rb)
    fb.op('Mov', dst=want, src=want_m)
    fb.op('JAlways', offset=try_set)
    fb.label(wm_rb)
    b.call('logic.ai.Politics.setVotes', 0, r, prev_ch, prev_mine)
    fb.op('JAlways', offset=done_lbl)
    # Already at want_min and over lim_inf: shed remaining non-objective ballots if they can close the Influence gap
    fb.label(inf_sh)
    _sum_sheddable(oth)
    fb.op('JSLte', a=oth, b=zi, offset=inf_fail)
    fb.op('Sub', dst=over, a=q, b=lim_inf)
    fb.op('ToSFloat', dst=othf, src=oth)
    fb.op('JSGt', a=over, b=othf, offset=inf_fail)
    _shed_non_obj(True)
    fb.op('JSLte', a=q, b=lim_inf, offset=ok_set)
    fb.label(inf_fail)
    b.call('logic.ai.Politics.setVotes', 0, r, prev_ch, prev_mine)
    fb.op('Mov', dst=skip_why, src=fb.string('inf'))
    fb.op('JAlways', offset=log_skip)
    fb.label(ok_set)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', act_ok), ('r', r_log), ('n', mine_def), ('want', want),
             ('cap', opp_votes), ('ld', opp_safe), ('sd', base), ('lv', avail), ('inf', stock),
             ('inf2', b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp)), ('obj', obj), ('ch', ch_log), ('res', one)])
    fb.op('JAlways', offset=done_lbl)
    fb.label(log_skip)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', act_skip), ('r', r_log), ('n', mine_def), ('want', want),
             ('cap', opp_votes), ('ld', opp_min), ('sd', base), ('lv', avail), ('lim', b.to_int(lim_inf)),
             ('inf', stock), ('inf2', b.call(LM + 'getFactionPlacedInfluence', lm, fac, nulp)),
             ('fl', skip_why), ('obj', obj), ('ch', ch_log), ('res', zi)])
    fb.op('JAlways', offset=done_lbl)


def emit_sale_incentive_guard(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr=None):
    """Self-harm & bankruptcy guard for `SaleIncentive` (data trait `Res_SaleIncentive`: `TRes_OnCouncilOpening_PerTRes2_Flat`
    = -20 Solari per CHOAMShare at next council opening; Match #7 c6 g3601 passed `yes` 282-153 after `lost` dropped Corrino's
    70 `no` votes despite 186 usable votes, fining Corrino 112 x 20 = -2,240 Solari at c7 opening g4201.37 -> -836.8 Solari
    and Atreides 352 x 20 = -7,040 Solari -> -4,821 Solari; Match #8 c8 g4801 aborted with 0 votes when `want_safe = 140 >
    avail = 134` despite `want_min = 130 <= 134` and 10 non-objective votes on `AgendaContracts`).
    When `fac` holds >= CN_SI_MIN_SHARES (30) CHOAM shares and `fine = shares * 20` satisfies `fine >= sol * 0.6` or
    `sol - fine < 400`, and `SaleIncentive` is on the agenda as a yes/no vote (and not LLM-pledged):
    1. Unconditionally zero any ballot `fac` placed on `yes` (never self-nuke Solari).
    2. Compute `want_safe` (beating `yes_open + _answer(yes) + CN_TIE_VOTES`) and `want_min` (beating `yes_open + _answer(yes)`
       without the tie-breaker cushion). When `want_safe > avail`, shed non-objective, non-pledged ballots (`r2 != tr`,
       non-charters first) if that can reach `want_safe` (or `want_min` when `avail < want_min`). Place `want_safe`, falling
       back to `want_min` (and shedding remaining non-objective ballots for Influence cap if needed) before surrendering.
       Row `cnact` act `noharm` on placement, `zero` (`fl=noharm`) on shed, `noharm_skip` when genuinely unaffordable."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    end = _uid('sge')
    g = fb.try_()
    shares = fb.reg(f64)
    fb.op('Mov', dst=shares, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SHARE)))
    fb.op('JSLt', a=shares, b=b.const('f64', CN_SI_MIN_SHARES), offset=end)
    sol, fine, lims, rem = (fb.reg(f64) for _ in range(4))
    fb.op('Mov', dst=sol, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)))
    fb.op('Mul', dst=fine, a=shares, b=b.const('f64', CN_SI_FINE_PER_SHARE))
    fb.op('Mul', dst=lims, a=sol, b=b.const('f64', CN_SI_SOL_RATIO))
    dng = _uid('sgd')
    fb.op('JSGte', a=fine, b=lims, offset=dng)
    fb.op('Sub', dst=rem, a=sol, b=fine)
    fb.op('JSGte', a=rem, b=b.const('f64', CN_SI_SOL_FLOOR), offset=end)
    fb.label(dng)
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    r = fb.reg(crt)
    j = fb.reg(i32)
    fb.op('Mov', dst=j, src=zi)
    lp = _uid('sgl')
    b.loop_head(lp)
    fb.op('JSGte', a=j, b=np_, offset=end)
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fb.get(r, 'kind'), 'String'), fb.dyn(fb.string('SaleIncentive'))),
          b=zi, offset=lp)
    emit_pledge_skip(fb, b, cx, fac, lm, r, end)
    ych, nch, mc = fb.reg(ect), fb.reg(ect), fb.reg(ect)
    fb.op('Null', dst=ych)
    fb.op('Null', dst=nch)
    fkd = fb.dyn(fb.string(''))
    _pick_choice(fb, b, cx, r, 'yes', fkd, ych)
    _pick_choice(fb, b, cx, r, 'no', fkd, nch)
    fb.op('JNull', reg=ych, offset=end)
    fb.op('JNull', reg=nch, offset=end)
    mine, mine_no = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=mine, src=b.call(CR + 'getPlayerVotes', r, fac))
    fb.op('Mov', dst=mine_no, src=zi)
    nyes, chkno = _uid('sgy'), _uid('sgn')
    fb.op('JSLte', a=mine, b=zi, offset=chkno)
    _first_choice(fb, b, r, fac, zi, mc, chkno)
    _same_choice(fb, b, cx, mc, ych, nyes)
    # Part 1: never cast votes for `yes` on SaleIncentive when the fine threatens Solari bankruptcy
    b.call('logic.ai.Politics.setVotes', 0, r, ych, zi)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'noharm'), ('r', 'SaleIncentive'), ('n', mine), ('want', zi),
             ('inf', b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE))), ('obj', obj),
             ('ch', 'yes'), ('res', one)])
    fb.op('JAlways', offset=chkno)
    fb.label(nyes)
    _same_choice(fb, b, cx, mc, nch, chkno)
    fb.op('Mov', dst=mine_no, src=mine)
    fb.label(chkno)
    # Part 2: actively defend `no` when `yes` threatens to pass (shedding non-objective ballots and dropping CN_TIE_VOTES before surrendering)
    facs, nf = _faction_list(fb, b, st, end)
    yv, nv = fb.reg(i32), fb.reg(i32)
    _open_votes(fb, b, cx, r, facs, nf, ych, yv)
    _open_votes(fb, b, cx, r, facs, nf, nch, nv)
    _emit_defend_ballot(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr, facs, nf,
                        r, nch, nch, mine_no, mine_no, yv, nv,
                        end, 'noharm', 'noharm_skip', 'noharm', 'SaleIncentive', 'no')
    fb.label(end)
    fb.end_try(g)
    _emit_water_regulation_guard(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr)


def _emit_water_regulation_guard(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr=None):
    """Self-harm & Authority-pinch guard for `WaterRegulation` (data trait `Res_WaterRegulation`:
    `TRes_ProdPerVillageOwned_Flat` = -1 Authority/day per controlled village for 20 days / 600 s).
    Match #25 C12 g7203: `WaterRegulation` passed `yes` (222 vs 63) with Corrino pledging 0 votes despite
    holding 7 villages and low Authority production, causing a -128 Au bleed during base-kill foothold saving.
    Triggers for any modded AI faction owning >= 1 village when controlled villages >= CN_WR_MIN_VILS (5) OR
    net Authority/day < CN_WR_AUP_MIN (5.0).
    1. Unconditionally zero any ballot `fac` placed on `yes`.
    2. Actively defend `no` via `_emit_defend_ballot` (sparing `tr` and `SaleIncentive`, respecting `inf_reserve`
       and pledge cap, with incremental Influence capped at `vlen * CN_WR_INF_PER_VIL + (CN_WR_PINCH_INF if pinched)`).
       Row `cnact` act `wreg` / `wreg_skip` (and `noharm` when zeroing a `yes` ballot)."""
    f64, i32 = cx.t('f64'), cx.t('i32')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    end = _uid('wre')
    g = fb.try_()
    vs = b.call('ent.Faction.getVillages', fac)
    fb.op('JNull', reg=vs, offset=end)
    vlen = fb.reg(i32)
    fb.op('Mov', dst=vlen, src=b.field(vs, 'length'))
    fb.op('JSLte', a=vlen, b=zi, offset=end)
    aup, max_add = fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=aup, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('ToSFloat', dst=max_add, src=vlen)
    fb.op('Mul', dst=max_add, a=max_add, b=b.const('f64', CN_WR_INF_PER_VIL))
    pinch, go = _uid('wrp'), _uid('wrg')
    fb.op('JSLt', a=aup, b=b.const('f64', CN_WR_AUP_MIN), offset=pinch)
    fb.op('JSLt', a=vlen, b=b.const('i32', CN_WR_MIN_VILS), offset=end)
    fb.op('JAlways', offset=go)
    fb.label(pinch)
    fb.op('Add', dst=max_add, a=max_add, b=b.const('f64', CN_WR_PINCH_INF))
    fb.label(go)
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    r = fb.reg(crt)
    j = fb.reg(i32)
    fb.op('Mov', dst=j, src=zi)
    lp = _uid('wrl')
    b.loop_head(lp)
    fb.op('JSGte', a=j, b=np_, offset=end)
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset=lp)
    fb.op('JNotEq', a=b.call('String.__compare', b.cast(fb.get(r, 'kind'), 'String'), fb.dyn(fb.string('WaterRegulation'))),
          b=zi, offset=lp)
    emit_pledge_skip(fb, b, cx, fac, lm, r, end)
    ych, nch, mc = fb.reg(ect), fb.reg(ect), fb.reg(ect)
    fb.op('Null', dst=ych)
    fb.op('Null', dst=nch)
    fkd = fb.dyn(fb.string(''))
    _pick_choice(fb, b, cx, r, 'yes', fkd, ych)
    _pick_choice(fb, b, cx, r, 'no', fkd, nch)
    fb.op('JNull', reg=ych, offset=end)
    fb.op('JNull', reg=nch, offset=end)
    mine, mine_no = fb.reg(i32), fb.reg(i32)
    fb.op('Mov', dst=mine, src=b.call(CR + 'getPlayerVotes', r, fac))
    fb.op('Mov', dst=mine_no, src=zi)
    nyes, chkno = _uid('wry'), _uid('wrn')
    fb.op('JSLte', a=mine, b=zi, offset=chkno)
    _first_choice(fb, b, r, fac, zi, mc, chkno)
    _same_choice(fb, b, cx, mc, ych, nyes)
    # Part 1: never cast votes for `yes` on WaterRegulation when it bleeds our Authority
    b.call('logic.ai.Politics.setVotes', 0, r, ych, zi)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'noharm'), ('r', 'WaterRegulation'), ('n', mine), ('want', zi),
             ('inf', b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE))), ('obj', obj),
             ('ch', 'yes'), ('res', one)])
    fb.op('JAlways', offset=chkno)
    fb.label(nyes)
    _same_choice(fb, b, cx, mc, nch, chkno)
    fb.op('Mov', dst=mine_no, src=mine)
    fb.label(chkno)
    # Part 2: actively defend `no` when `yes` threatens to pass (sparing tr and SaleIncentive)
    facs, nf = _faction_list(fb, b, st, end)
    yv, nv = fb.reg(i32), fb.reg(i32)
    _open_votes(fb, b, cx, r, facs, nf, ych, yv)
    _open_votes(fb, b, cx, r, facs, nf, nch, nv)
    _emit_defend_ballot(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr, facs, nf,
                        r, nch, nch, mine_no, mine_no, yv, nv,
                        end, 'wreg', 'wreg_skip', 'wreg', 'WaterRegulation', 'no',
                        spare_si=True, max_add_inf=max_add)
    fb.label(end)
    fb.end_try(g)


def emit_base_regen_guard(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr=None):
    """Deny `SpacingGuildRessources` (and any CDB-derived Main Base armor/regen resolution in `CN_BASE_REGEN_RES`) to our
    active level-2 `bkill` target (`bks.V_TGT[fac]`, `bks.PLAN_LEVEL[fac] >= 2`). Match #20 C12 g7202.58 / C16 g9603.86:
    Smugglers (Corrino's active level-2 bkill target at 81% HP) won `SpacingGuildRessources` uncontested (`17 vs 0`, `8 vs 1`),
    healing `Tuek` `81% -> 100%` (+7,389 HP) and freezing Corrino's 785k army in `kwindow` for 565s while Corrino held 100
    unused CouncilVote income (`pl=0`).
    `SpacingGuildRessources` (`target=Faction`, `eligibilityConds`: `Me_MainBases_TotalHealthRatio <= 0.99`) only lists
    factions with damaged main bases; when `tgt` is the sole eligible candidate the engine offers `RCSupport(false)` (`no`),
    and when 2+ factions are eligible it offers other `RCFaction` candidates.
    1. Unconditionally zero any ballot `fac` placed on `RCFaction(tgt)`.
    2. Pick our counter-choice in priority order: `RCFaction(fac)` (ourselves, if eligible) -> `RCSupport(false)` (`no`, when
       `tgt` is sole eligible candidate) -> non-target `RCFaction(other)` with the highest open votes.
    3. Skip if `tgt` has 0 open votes and already committed, or if any non-target choice already safely beats `tgt`. Otherwise
       defend our counter-choice via `_emit_defend_ballot` (respecting `inf_reserve`, pledge cap, and sparing `tr` and
       `SaleIncentive`). Row `cnact` act `bregen` / `bregen_skip`."""
    i32, string = cx.t('i32'), cx.t('String')
    crt, ect = cx.t('logic.state.CouncilResolution'), cx.t('EResolutionChoice')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    end = _uid('bre')
    g = fb.try_()
    bks.plan_level_below(fb, b, cx, fac, 2, end)
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.V_TGT), fb.dyn(fac))
    fb.op('JNull', reg=tv, offset=end)
    tgt = b.cast(tv, 'ent.Faction')
    fb.op('JEq', a=tgt, b=fac, offset=end)
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', tgt), offset=end)
    facs, nf = _faction_list(fb, b, st, end)
    fkd = fb.dyn(b.cast(fb.get(fac, 'kind'), 'String'))
    tkd = fb.dyn(b.cast(fb.get(tgt, 'kind'), 'String'))
    mb = cx.code.types[ect].definition
    fi = [c_.name.resolve(cx.code) for c_ in mb.constructs].index('RCFaction')
    r = fb.reg(crt)
    kd, chs = fb.reg(string), fb.reg(string)
    tch, def_ch, mc, prev_ch, best_oth, c = (fb.reg(ect) for _ in range(6))
    j, k, nc, ix = (fb.reg(i32) for _ in range(4))
    mine, prev_mine, mine_def, tv_open, dv_open, best_nt, best_ov, cv = (fb.reg(i32) for _ in range(8))
    fb.op('Mov', dst=j, src=zi)
    lp = _uid('brl')
    b.loop_head(lp)
    fb.op('JSGte', a=j, b=np_, offset=end)
    fb.op('Mov', dst=r, src=b.cast(b.call('hl.types.ArrayObj.getDyn', arr, j), 'logic.state.CouncilResolution'))
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=r, offset=lp)
    fb.op('Mov', dst=kd, src=b.cast(fb.get(r, 'kind'), 'String'))
    hit = _uid('brh')
    for res_name in CN_BASE_REGEN_RES:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(res_name))), b=zi, offset=hit)
    fb.op('JAlways', offset=lp)
    fb.label(hit)
    emit_pledge_skip(fb, b, cx, fac, lm, r, lp)
    fb.op('Null', dst=tch)
    _pick_choice(fb, b, cx, r, 'self', tkd, tch)
    fb.op('JNull', reg=tch, offset=lp)  # target is not a candidate on `r`
    # Part 1: zero any ballot `fac` placed on `RCFaction(tgt)`; record any non-target ballot for rollback / room math
    fb.op('Mov', dst=mine, src=b.call(CR + 'getPlayerVotes', r, fac))
    fb.op('Mov', dst=prev_mine, src=zi)
    fb.op('Mov', dst=mine_def, src=zi)
    fb.op('Null', dst=prev_ch)
    not_tgt, p1_dn = _uid('brnt'), _uid('brp1')
    fb.op('JSLte', a=mine, b=zi, offset=p1_dn)
    _first_choice(fb, b, r, fac, zi, mc, p1_dn)
    _same_choice(fb, b, cx, mc, tch, not_tgt)
    b.call('logic.ai.Politics.setVotes', 0, r, tch, zi)
    _log_ev(fb, b, cx, helpers, 'cnact',
            [('f', fb.get(fac, 'kind')), ('act', 'bregen'), ('r', kd), ('n', mine), ('want', zi),
             ('inf', b.call('ent.Faction.getResource', fac, b.const('i32', RES_INFLUENCE))), ('obj', obj),
             ('ch', fb.get(tgt, 'kind')), ('res', one)])
    fb.op('JAlways', offset=p1_dn)
    fb.label(not_tgt)
    fb.op('Mov', dst=prev_ch, src=mc)
    fb.op('Mov', dst=prev_mine, src=mine)
    fb.label(p1_dn)
    # Part 2: pick counter-choice: self -> no -> best non-target RCFaction; also measure `best_nt` across all non-target choices
    fb.op('Null', dst=def_ch)
    _pick_choice(fb, b, cx, r, 'self', fkd, def_ch)
    has_def = _uid('brhd')
    fb.op('JNotNull', reg=def_ch, offset=has_def)
    _pick_choice(fb, b, cx, r, 'no', fkd, def_ch)
    fb.label(has_def)
    ca = b.cast(fb.get(r, 'possibleChoices', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ca, offset=lp)
    fb.op('Mov', dst=nc, src=b.field(ca, 'length'))
    fb.op('Mov', dst=best_nt, src=zi)
    fb.op('Mov', dst=best_ov, src=b.const('i32', -1))
    fb.op('Null', dst=best_oth)
    fb.op('Mov', dst=k, src=zi)
    cl, cd, cdiff = _uid('brcl'), _uid('brcd'), _uid('brcf')
    b.loop_head(cl)
    fb.op('JSGte', a=k, b=nc, offset=cd)
    fb.op('Mov', dst=c, src=b.cast(b.call('hl.types.ArrayObj.getDyn', ca, k), 'EResolutionChoice'))
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=c, offset=cl)
    _same_choice(fb, b, cx, c, tch, cdiff)
    fb.op('JAlways', offset=cl)
    fb.label(cdiff)
    _open_votes(fb, b, cx, r, facs, nf, c, cv)
    cmax = _uid('brcm')
    fb.op('JSLte', a=cv, b=best_nt, offset=cmax)
    fb.op('Mov', dst=best_nt, src=cv)
    fb.label(cmax)
    fb.op('EnumIndex', dst=ix, value=c)
    fb.op('JNotEq', a=ix, b=b.const('i32', fi), offset=cl)
    fb.op('JSLte', a=cv, b=best_ov, offset=cl)
    fb.op('Mov', dst=best_ov, src=cv)
    fb.op('Mov', dst=best_oth, src=c)
    fb.op('JAlways', offset=cl)
    fb.label(cd)
    use_oth = _uid('bruo')
    fb.op('JNotNull', reg=def_ch, offset=use_oth)
    fb.op('Mov', dst=def_ch, src=best_oth)
    fb.label(use_oth)
    fb.op('JNull', reg=def_ch, offset=lp)
    pc_ok, md_dn = _uid('brpc'), _uid('brmd')
    fb.op('JNotNull', reg=prev_ch, offset=pc_ok)
    fb.op('Mov', dst=prev_ch, src=def_ch)
    fb.op('JAlways', offset=md_dn)
    fb.label(pc_ok)
    _same_choice(fb, b, cx, prev_ch, def_ch, md_dn)
    fb.op('Mov', dst=mine_def, src=prev_mine)
    fb.label(md_dn)
    _open_votes(fb, b, cx, r, facs, nf, tch, tv_open)
    tv_pos = _uid('brtp')
    fb.op('JSGt', a=tv_open, b=zi, offset=tv_pos)
    fb.op('JTrue', cond=b.call(LM + 'hasCommited', lm, tgt), offset=lp)  # 0 votes on committed target: nothing to beat
    fb.label(tv_pos)
    _open_votes(fb, b, cx, r, facs, nf, def_ch, dv_open)
    _choice_text(fb, b, cx, def_ch, chs)
    _emit_defend_ballot(fb, b, cx, helpers, fac, st, lm, arr, np_, obj, tr, facs, nf,
                        r, def_ch, prev_ch, prev_mine, mine_def, tv_open, dv_open,
                        lp, 'bregen', 'bregen_skip', 'bregen', kd, chs,
                        spare_si=True, best_other_def=best_nt)
    fb.label(end)
    fb.end_try(g)
