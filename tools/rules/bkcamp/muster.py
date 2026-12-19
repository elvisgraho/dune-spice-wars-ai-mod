"""Base-kill campaign section: muster / regroup / attrition (partner foothold backing, our foothold / stepping-stone
capture as one pack, the staging walk)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_partner
from rules import bkstate as bks
from rules.commands import _do_on, _move_to, _treason_target
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.bkcamp.phase import BC_KS_KIT_WAIT
from rules.bkcamp.capkeep import owned_member, siege_ours
from rules.denwait import post_ready_set, post_ready_no
from rules.bkcamp.footdiag import emit_footsg
from rules.bkcamp.vstrike import vs_back, vs_held, vs_if, vs_l2, vs_launch, vs_need, vs_open, vs_power, vs_rank, vs_shift, vs_skip_check, vs_turret, vs_wait_check, vs_walk, vs_xthrottle

FF_MIN = 90          # foothold capture: villages this far from the base at least (its guns: 80) ...
BC_FF_GATHER_D = 180  # ... its armies gather this far from the village on our staging's side ...
# (a stepping stone: any village nearer the base than our staging that the stack can walk to; BC_STEP_GAIN 150 gone)
BC_VIL_ARR = 30 * SUP_DRAIN_S + SUP_RESERVE  # supply an army must still hold on reaching a village it will besiege: ~30 s of drain (the
                     # militia fight until the occupation range is entered, where the drain stops: `isInHostileZone` false in `isInOccupationRange`)
                     # + the reserve (50 + 17 = 67). Not BC_DEP_SUP x max: that share is for the base fight, with no drain stop
BC_STEP_KEY = 4000   # (pick order: every foothold before any step)
BC_REACH_KEY = 8000  # (pick order: after every candidate whose capture puts the base in the march's reach; above any key)
BC_THIRD_KEY = 16000  # (pick order: a third party's village (at war with us, not the leader's) after every neutral / leader candidate)
FF_AUTH = 150        # ... with this much Authority (an Annex costs it) ...
FF_CLAIM_T = 60      # ... not claimed by another member within this many s ...
BC_ATT_R = 900       # attrition: our capture takes free armies within this of the village ...
BC_ATT_K = 2.0       # ... until their power reaches this x the capture's H (threat + militia)
BC_FF_R = 250        # ... our free muster power >= BC_FF_K x (at-war armies within BC_FF_R of it + BC_FF_MIL)
BC_FF_K = 1.5
BC_FF_MIL = 150000
BC_PINX_T = 30       # the pinx row (why the pin lost) at most this often per faction


def parse_campaign_target(raw):
    """Scenario `campaignTarget` -> {faction kind: village placeName}. Raises ValueError."""
    if not isinstance(raw, dict) or not raw:
        raise ValueError(f'campaignTarget must be {{"<Faction>": "<village>"}}, got {raw!r}')
    for faction, village in raw.items():
        if not all(isinstance(x, str) and x for x in (faction, village)):
            raise ValueError(f'campaignTarget entries must be non-empty strings, got {faction!r}: {village!r}')
    return dict(raw)


UNTARGET_IDS = ('FreedforAll', 'Freed', 'Taxed', 'NukeDevastated')  # village traits with attribute Untargetable (data `trait`), all type 1 / 2
                                                                     # applications; Devastated is skipped before the scan; Ecaz Sanctuary is not here


def _untarget_left(fb, b, cx, obj, now, left):
    """left (f64 reg) = seconds until the longest temporary application of an UNTARGET_IDS trait on `obj` ends
    (`TraitsManager.getAppEndTime`: startTime + duration, null when the application is not temporary); -1 when there is none, so a
    village made untargetable by a permanent status (or by something this list does not know) reads -1. Falls through."""
    head, fin, done, hit = _uid('ulh'), _uid('ulf'), _uid('uld'), _uid('ulx')
    fb.op('Mov', dst=left, src=b.const('f64', -1))
    tm = b.call('ent.Object.get_traits', obj)
    fb.op('JNull', reg=tm, offset=done)
    arr = b.cast(fb.get(tm, 'applications', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=done)
    i = fb.reg(cx.t('i32'))
    best, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    fb.op('Mov', dst=best, src=b.const('f64', -1))
    b.loop_head(head)
    fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset=fin)
    app = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'logic.Application')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=app, offset=head)
    aid = b.field(app, 'id')
    fb.op('JNull', reg=aid, offset=head)
    for tid in UNTARGET_IDS:
        fb.op('JEq', a=b.call('String.__compare', aid, fb.dyn(fb.string(tid))), b=b.const('i32', 0), offset=hit)
    fb.op('JAlways', offset=head)
    fb.label(hit)
    fb.op('JNull', reg=b.field(app, 'style'), offset=head)
    et = b.call('logic.TraitsManager.getAppEndTime', tm, app)
    fb.op('JNull', reg=et, offset=head)
    fb.op('SafeCast', dst=q, src=et)
    fb.op('Sub', dst=q, a=q, b=now)
    fb.op('JSLte', a=q, b=best, offset=head)
    fb.op('Mov', dst=best, src=q)
    fb.op('JAlways', offset=head)
    fb.label(fin)
    fb.op('JSLt', a=best, b=b.const('f64', 0), offset=done)
    fb.op('Mov', dst=left, src=best)
    fb.label(done)


def _emit_pin_name(fb, b, cx, fac, pinned):
    """String register: this faction's pinned village name (`campaignTarget`), null when it has none."""
    pn = fb.reg(cx.t('String'))
    fb.op('Null', dst=pn)
    fkd = b.field(fac, 'kind')
    for i, (faction, village) in enumerate(pinned.items()):
        fb.op('JNull', reg=fkd, offset=f'ffpn{i}')
        fb.op('JNotEq', a=b.call('String.__compare', fkd, fb.dyn(fb.string(faction))), b=b.const('i32', 0),
              offset=f'ffpn{i}')
        fb.op('Mov', dst=pn, src=fb.string(village))
        fb.label(f'ffpn{i}')
    return pn


def _emit_pinx(fb, b, cx, helpers, fac, be, ffv, ffpa, ffpk, ffpw, pxa, pxb):
    """Diagnostic `bcamp` act pinx (no behavior): the pin exists but the foothold pick ended without it; `why` names the
    gate that rejected it (auth: FF_AUTH, cost: Annex cost > Authority, claim: another member's, power: the muster
    power test, other: neutral / deep desert / siege / occupier / Devastated / no candidate list). The pin skips the
    distance gates, so there is no dist reason. Once per BC_PINX_T per faction."""
    fb.op('JFalse', cond=ffpa, offset='ff_px')
    fb.op('JTrue', cond=ffpk, offset='ff_px')
    _throttle(fb, b, cx, 'bcffx', fac, BC_PINX_T, 'ff_px')
    head = [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'pinx'), ('tf', bks.tgt_kind(fb, b, cx, be))]
    for code, why, extra in ((1, 'auth', [('au', pxa)]), (2, 'cost', [('au', pxa), ('cost', pxb)]),
                             (3, 'claim', []), (4, 'power', [('P', pxa), ('need', pxb)]), (0, 'other', [])):
        fb.op('JNotEq', a=ffpw, b=b.const('i32', code), offset=f'ff_px{code}')
        _log_ev(fb, b, cx, helpers, 'bcamp', head + [('why', why)] + extra + [('tgt', ffv)])
        fb.op('JAlways', offset='ff_px')
        fb.label(f'ff_px{code}')
    fb.label('ff_px')


def _emit_pin_alive(fb, b, cx, st, fac, pn, alive):
    """`alive` (bool register) = the pinned village exists and isn't ours yet. It decides whether the pin overrides the
    foothold gates; the candidate scan below still holds the village to the usual eligibility checks."""
    fb.op('Bool', dst=alive, value=False)
    fb.op('JNull', reg=pn, offset='ffpa_d')
    pvl = b.field(st, 'villages')
    fb.op('JNull', reg=pvl, offset='ffpa_d')
    pk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pk, src=b.const('i32', 0))
    pe = fb.reg(cx.t('ent.Entity'))
    b.loop_head('ffpa_l')
    fb.op('JSGte', a=pk, b=b.field(pvl, 'length'), offset='ffpa_d')
    ps = b.cast(b.call('hl.types.ArrayObj.getDyn', pvl, pk), 'ent.Structure')
    fb.op('Incr', dst=pk)
    fb.op('JNull', reg=ps, offset='ffpa_l')
    pnm = b.field(ps, 'placeName')
    fb.op('JNull', reg=pnm, offset='ffpa_l')
    fb.op('JNotEq', a=b.call('String.__compare', pnm, fb.dyn(pn)), b=b.const('i32', 0), offset='ffpa_l')
    fb.op('Mov', dst=pe, src=ps)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', pe), b=fac, offset='ffpa_d')
    fb.op('Bool', dst=alive, value=True)
    fb.label('ffpa_d')


def _village_leg(fb, b, cx, helpers, fac, x, tgt, sup, short, walker=None):
    """Jump to `short` when the walk of `x` (an Entity register: an army, or our staging structure for the pick) to the village `tgt`
    leaves it under BC_VIL_ARR of supply `sup` (an f64 register); falls through otherwise. The one test of "this army can walk to that
    village", read by the claim loop's gate, the capture's power test (`_ff_power`), the pack's count and the pick's reach: they could
    not disagree (killplan 20261218-043714: the pick's reach read 450 from staging, the stack's 150 max supply walks 237, so Tuo-Al'mah /
    Za-iel were picked, the pack formed `footgo` x3 and no army could walk to it). Off our land the leg is the whole route to the village,
    from our land the village's own distance to our no-drain ground when that is shorter, scaled by the route's detour (`_detour`).
    `walker` (bool register, claim loop only): the go is out and `x` is already off our land (more than BC_STAGE_AT from it) on the way to
    the village: it is not refused while the route on is no longer than the way back to our land (a refusal sends it home with the same
    drain over a longer way, and the pack splits: killplan 20261218-082449 Harkonnen -> Rabnah `footgo` g2770 sent 10, `mskip` `gs` 7 `n` 0 at g2800)."""
    u = _uid('vleg')
    leg, lnd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Call3', dst=leg, fun=helpers['rlenw'], arg0=x, arg1=tgt, arg2=b.const('f64', 0))
    fb.op('Call2', dst=lnd, fun=helpers['ndland'], arg0=fac, arg1=x)
    fw, bk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # the route on / the way back to our land (read by `walker` below)
    fb.op('Mov', dst=fw, src=leg)
    fb.op('Mov', dst=bk, src=lnd)
    fb.op('JSGt', a=lnd, b=b.const('f64', BC_STAGE_AT), offset=u + 'l')  # already off our land: the whole route is walked off it
    fb.op('Call2', dst=lnd, fun=helpers['ndland'], arg0=fac, arg1=tgt)
    # the village's distance to our land is a straight line; the army walks the route over it too (`_detour`, as `_arrive_gate`)
    fb.op('Mul', dst=lnd, a=lnd, b=_detour(fb, b, cx, x, tgt, leg))
    fb.op('JSLte', a=leg, b=lnd, offset=u + 'l')
    fb.op('Mov', dst=leg, src=lnd)
    fb.label(u + 'l')
    fb.op('Mul', dst=leg, a=leg, b=_ratio(fb, b, SUP_U))
    fb.op('Sub', dst=leg, a=sup, b=leg)
    if walker is None:
        fb.op('JSLt', a=leg, b=b.const('f64', BC_VIL_ARR), offset=short)
        return
    fb.op('JSGte', a=leg, b=b.const('f64', BC_VIL_ARR), offset=u + 'k')
    fb.op('JFalse', cond=walker, offset=short)
    fb.op('JSLte', a=bk, b=b.const('f64', BC_STAGE_AT), offset=short)  # on our land: no walk off it to keep
    fb.op('JSGt', a=fw, b=bk, offset=short)  # the way back is shorter: refused
    fb.label(u + 'k')


def _emit_muster(c):
    """Muster / regroup / attrition: partner foothold backing, our own foothold / stepping-stone capture (as one
    pack), the staging walk. A scenario `campaignTarget` {faction: village} pins that faction's capture to the village
    (see the foothold capture below); without it nothing here is emitted."""
    (_ours_claimed, _route_move, add, at, att, b, bcmc, be, cfh, cpm, ctrl, cx, fac, fb, ffcap, ffneed, ffsp, free, helpers,
     j, ld, lo, mlen, my, n, ok, orders, ph, pw, relo, relq, spo, spq, st, stg, t, vs2, vsm, zero,) = _take(c, '_ours_claimed _route_move add at att b bcmc be cfh cpm ctrl cx fac fb ffcap ffneed ffsp free helpers j ld lo '
        'mlen my n ok orders ph pw relo relq spo spq st stg t vs2 vsm zero')
    fb.label('mu_start')  # (also a go member with no campaign armies: it musters / takes its foothold or step)
    # muster / regroup: free armies to our staging structure (found above)
    # a foothold siege (user 2026-10-24: try to take a foothold near the base): a leader village within BC_FOOT_NEAR of
    # B besieged / occupied by another plan member: our muster armies back it there instead of staging (they shoot
    # what comes; the leader's army near its base kept single Annexes from holding)
    fsv = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=fsv)
    ocap = fb.reg(cx.t('bool'))  # our own capture runs (below)
    fb.op('Bool', dst=ocap, value=False)
    # our own capture runs (map `bcfan` village, our claim on it fresh within FF_CLAIM_T, not ours yet): no switch to
    # a partner's foothold (match 65: Fremen walked to Grimwan for its capture, to Smugglers' Annagah, back to Grimwan:
    # user "walking, then dragged back")
    oce = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=oce)
    ocv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(fac))
    fb.op('JNull', reg=ocv, offset='fs_srch')
    fb.op('SafeCast', dst=oce, src=ocv)
    fb.op('JNull', reg=oce, offset='fs_srch')
    fb.op('JEq', a=b.call('ent.Entity.get_owner', oce), b=fac, offset='fs_srch')  # taken: done
    occ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_CLAIM), fb.dyn(oce))
    fb.op('JNull', reg=occ, offset='fs_srch')
    fb.op('JNotEq', a=b.cast(occ, 'ent.Faction'), b=fac, offset='fs_srch')
    ocq2 = _age(fb, b, cx, _global_map(fb, b, cx, bks.FOOT_CLAIM_T), oce, t, 'fs_srch')
    fb.op('JSGte', a=ocq2, b=b.const('f64', FF_CLAIM_T), offset='fs_srch')
    fb.op('Bool', dst=ocap, value=True)
    fb.op('JAlways', offset='fs_d')
    fb.label('fs_srch')
    fb.op('JTrue', cond=vsm, offset='fs_vb')  # a village strike backs the partner's siege of V (the pick drops a village another member besieges)
    fb.op('JTrue', cond=att, offset='fs_d')  # attrition: no partner backing
    fb.label('fs_vb')
    fls = b.cast(fb.get(ld, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fls, offset='fs_d')
    fsk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fsk, src=b.const('i32', 0))
    b.loop_head('fsl')
    fb.op('JSGte', a=fsk, b=b.field(fls, 'length'), offset='fs_d')
    fss = b.cast(b.call('hl.types.ArrayObj.getDyn', fls, fsk), 'ent.Structure')
    fb.op('Incr', dst=fsk)
    fb.op('JNull', reg=fss, offset='fsl')
    fse_ = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=fse_, src=fss)
    fb.op('JTrue', cond=vsm, offset='fs_vn')  # (the strike village is what it backs; `be` is the base otherwise)
    fb.op('JEq', a=fse_, b=be, offset='fsl')
    fb.label('fs_vn')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', fse_, be), b=b.const('f64', BC_FOOT_NEAR), offset='fsl')
    fsg = b.field(fss, 'siege')
    fb.op('JNull', reg=fsg, offset='fsl')
    fsf = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=fsf, src=b.field(fsg, 'besiegingFaction'))
    fb.op('JNotNull', reg=fsf, offset='fs_h')
    fb.op('Mov', dst=fsf, src=b.call('ent.comp.SiegeComponent.getOccupierFaction', fsg))
    fb.op('JNull', reg=fsf, offset='fsl')
    fb.label('fs_h')
    fb.op('JEq', a=fsf, b=fac, offset='fsl')  # our own: its order's armies are on it
    # won already: the partner occupies it and no at-war army is within BC_FF_R: nothing to back (user 2026-10-25:
    # Smugglers stood at Fremen's Arknun losing supply while Fremen's Annex ran)
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isOccupied', fsg), offset='fs_nw')
    fsth = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=fsth, fun=helpers['threat'], arg0=fac, arg1=fse_, arg2=b.const('f64', BC_FF_R))
    fb.op('JSLte', a=fsth, b=b.const('f64', 0), offset='fsl')
    fb.label('fs_nw')
    _bk_partner(fb, b, cx, fac, fsf, 'fs_y')
    fb.op('JAlways', offset='fsl')
    fb.label('fs_y')
    fb.op('Mov', dst=fsv, src=fse_)
    fb.label('fs_d')
    # our own foothold capture (user 2026-10-25: Fremen could have taken Dal-nit, 102 from Smugglers' Tuek, neutral
    # most of the match; vanilla never offers such a village: its Annex candidates lie within a few zone hops of our
    # land): no structure of ours within BC_FOOT_NEAR of B, no partner foothold to back, Authority >= FOOT_AUTH: the
    # nearest village (to our staging) FOOT_MIN..BC_FOOT_NEAR from B, neutral or the leader's, not deep desert, not
    # besieged / occupied by anyone else, not claimed by another member (maps `bcffv` / `bcffvt` village -> faction /
    # time), and our free muster power >= BC_FF_K x (the at-war armies within BC_FF_R of it + BC_FF_MIL militia): the
    # muster armies walk to it and get doAction(ArmySiege) within BC_DR_AT; once we occupy it,
    # startOccupationAction(Annex). Then it is our structure near B: the staging point and strike point (own land:
    # vanilla rallies there). Log `bcamp` act footcap (tgt, P, H) / footann (r)
    ffv = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=ffv)
    # why the pick ended without a village (row `footx`): 0 none of the below (our own capture runs / attrition without a
    # candidate scan), 1 a partner's foothold is backed, 3 our staging is already within BC_FOOT_NEAR, 4 no candidate passed,
    # 5 the power test dropped it; nc candidates that reached the Annex cost test, ncost / nclaim those it (the claim) refused
    ffwy = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ffwy, src=b.const('i32', 0))
    ffsn = fb.reg(cx.t('i32'))  # our armies within BC_DR_AT of the running capture's village (`footsg` n; 0: none there yet, or no capture)
    fb.op('Mov', dst=ffsn, src=b.const('i32', 0))
    cfo = fb.reg(cx.t('i32'))  # `aimod_cfocc` (cfire.py) on the running capture's village, every pass: 1 its Cease Fire block is waited (the armies beyond the keepers are left unclaimed below), 2 the pick ended on it
    fb.op('Mov', dst=cfo, src=b.const('i32', 0))
    ffnc, ffnk, ffnl = (fb.reg(cx.t('f64')) for _ in range(3))
    for r_ in (ffnc, ffnk, ffnl):
        fb.op('Mov', dst=r_, src=zero)
    ffcc, ffcm = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # a candidate's Annex cost / the cheapest one refused on it (denial reading)
    fb.op('Mov', dst=ffcc, src=zero)
    fb.op('Mov', dst=ffcm, src=b.const('f64', 1 << 20))
    # candidates the power test refused one by one (`np`), the largest free power (`pb`) and the lowest bar (`pn`) among them: `pb` under
    # `pn` = too few free armies for any candidate, `pb` over it = the strong ones were refused on the at-war armies near them
    ffnp, ffpb, ffpn = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=ffnp, src=zero)
    fb.op('Mov', dst=ffpb, src=zero)
    fb.op('Mov', dst=ffpn, src=b.const('f64', 1 << 30))
    # the cheapest Annex cost among every candidate that reached the cost test, affordable or not (`ca`; the chain reading below),
    # and what the last power test left out: armies not free (`nf`: an order above a chase, no claim of ours) / sent to refill (`rf`)
    ffca, ffnf, ffrf, ffub = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=ffub, src=zero)  # candidates skipped as unattackable (`ub`)
    # an unattackable candidate whose block ends (`_untarget_left` > 0): the count `ffup`, the cheapest one's Annex cost `ffuc` and its
    # seconds left `fful`; `ffpd` 1 = the denial reading below rests on it
    ffup, ffuc, fful, ffpd, ffwl = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=ffup, src=zero)
    fb.op('Mov', dst=ffuc, src=b.const('f64', 1 << 20))
    fb.op('Mov', dst=fful, src=zero)
    fb.op('Mov', dst=ffpd, src=zero)
    fb.op('Mov', dst=ffca, src=b.const('f64', 1 << 20))
    fb.op('Mov', dst=ffnf, src=zero)
    fb.op('Mov', dst=ffrf, src=zero)
    ffp, ffh =fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # free muster power for a capture there / the at-war armies near it + a militia (`_ff_power`)
    fb.op('Mov', dst=ffp, src=zero)
    fb.op('Mov', dst=ffh, src=zero)
    pinned = parse_campaign_target(helpers['campaign_target']) if helpers.get('campaign_target') is not None else None
    ffpk = ffpin = ffpa = pn = None
    if pinned:
        # Scenario pin (testbed lever): this faction's capture goes to the named village while it exists, isn't ours
        # and passes the eligibility checks below. The pin skips only the distance gates and, when the village exists,
        # the partner-foothold / staging-near-base exits; the village missing or ineligible leaves the normal choice.
        ffpk, ffpin, ffpa = (fb.reg(cx.t('bool')) for _ in range(3))  # chosen is the pin / this candidate is / exists
        fb.op('Bool', dst=ffpk, value=False)
        fb.op('Bool', dst=ffpin, value=False)
        # why the pin was rejected (pinx row): 0 other, 1 auth, 2 cost, 3 claim, 4 power; pxa / pxb its two numbers
        ffpw = fb.reg(cx.t('i32'))
        pxa, pxb = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Mov', dst=ffpw, src=b.const('i32', 0))
        fb.op('Mov', dst=pxa, src=b.const('f64', 0))
        fb.op('Mov', dst=pxb, src=b.const('f64', 0))
        pn = _emit_pin_name(fb, b, cx, fac, pinned)
        _emit_pin_alive(fb, b, cx, st, fac, pn, ffpa)
    fftu, ffjc = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # turret cover at the candidate / the partners' credit in a village strike (`footcap` `tu` / `jc`)
    fb.op('Mov', dst=fftu, src=zero)
    fb.op('Mov', dst=ffjc, src=zero)
    ffse = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ffse, src=stg)  # null without a staging structure (its reads are behind the same test)
    # the `footx` row's `ms` / `ng` / `nl` are written before the first exit to `ff_d` (it logs them on every path)
    ffms = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ffms, src=zero)
    ffng, ffnl2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ffng, src=zero)
    fb.op('Mov', dst=ffnl2, src=zero)
    if pinned:
        fb.op('JTrue', cond=ffpa, offset='ff_srch')
    fb.op('JNull', reg=fsv, offset='ff_nf')
    fb.op('Mov', dst=ffwy, src=b.const('i32', 1))
    fb.op('JAlways', offset='ff_d')
    fb.label('ff_nf')
    fb.op('JNull', reg=stg, offset='ff_srch')
    fb.op('JTrue', cond=cpm, offset='ff_srch')  # capture mode (capmode.py): `be` is a village, our staging near it is no base reach: the scan runs
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ffse, be), b=b.const('f64', BC_FOOT_NEAR), offset='ff_srch')
    fb.op('Mov', dst=ffwy, src=b.const('i32', 3))
    fb.op('JAlways', offset='ff_d')
    fb.label('ff_srch')
    fb.op('JTrue', cond=ocap, offset='ff_au')  # a capture under way isn't dropped when the Annex cost dips Authority
    if pinned:
        fb.op('Mov', dst=pxa, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
        fb.op('JSGte', a=pxa, b=b.const('f64', FF_AUTH), offset='ff_au')
        fb.op('Mov', dst=pxb, src=b.const('f64', FF_AUTH))
        fb.op('Mov', dst=ffpw, src=b.const('i32', 1))
        fb.op('JAlways', offset='ff_d')
    # (no Authority floor without a pin: the candidate loop tests each village's real Annex cost against the stock; a flat
    # FF_AUTH 150 refused the pick for 64-76% of Fremen's / Smugglers' game time, killplan 120610, while a cheaper village
    # was affordable)
    fb.label('ff_au')
    ffvl = b.field(st, 'villages')
    fb.op('JNull', reg=ffvl, offset='ff_d')
    ffk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ffk, src=b.const('i32', 0))
    ffbd, ffq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ffbd, src=b.const('f64', 1 << 20))
    ffc = fb.reg(cx.t('ent.Entity'))

    def _ff_power(tgt, tag):
        """Sets `ffp` (our free muster power for a capture at `tgt`: free or already ours, in attrition within BC_ATT_R of it, above
        the refill floors away from it), `ffh` (the at-war armies within BC_FF_R of it + BC_FF_MIL militia) and `ffq` (BC_FF_K x
        `ffh`, the bar). `tag` suffixes the labels so the candidate loop's test and the pick's own run apart."""
        lp, lpd = 'ffp' + tag, 'ffpd' + tag
        fb.op('Mov', dst=ffp, src=zero)
        fb.op('Mov', dst=ffjc, src=zero)
        fb.op('Mov', dst=ffnf, src=zero)
        fb.op('Mov', dst=ffrf, src=zero)
        ffj = fb.reg(cx.t('i32'))
        ffa = _army_loop(fb, b, my, mlen, ffj, lp, lpd)
        fb.op('JNotNull', reg=b.field(ffa, 'harvestComponent'), offset=lp)
        fb.op('Call2', dst=ok, fun=free, arg0=ffa, arg1=orders)
        fb.op('JTrue', cond=ok, offset=lp + '_ok')
        _ours_claimed(ffa, lp + '_ok', lp + '_nf')
        fb.label(lp + '_ok')
        fb.op('JFalse', cond=att, offset=lp + '_c')  # attrition: only the armies it would take (within BC_ATT_R)
        fb.op('JTrue', cond=vsm, offset=lp + '_c')  # a village strike (vstrike.py) takes the whole stack
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ffa, tgt), b=b.const('f64', BC_ATT_R), offset=lp)
        fb.label(lp + '_c')
        # one the muster would refill first (BC_DEP_LIFE / BC_DEP_SUP, away from the village) isn't counted
        fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ffa, tgt), b=b.const('f64', BC_DR_AT), offset=lp + '_w2')
        _refill_gate(fb, b, cx, ffa, lp + '_rf', lp + '_w', q=ffq)
        # ... nor one that cannot walk to the village with BC_VIL_ARR left (the claim loop's own gate, `_village_leg`): it would stand
        # in the pack's count and never go (killplan 20261218-043714: P 320k counted, no army walked)
        fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', ffa), b=b.const('f64', 0), offset=lp + '_w2')
        ffae, ffte = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=ffae, src=ffa)
        fb.op('Mov', dst=ffte, src=tgt)
        _village_leg(fb, b, cx, helpers, fac, ffae, ffte, b.call('ent.Army.get_supply', ffa), lp + '_rf')
        fb.label(lp + '_w2')
        fb.op('Call1', dst=ffq, fun=pw, arg0=ffa)
        fb.op('Add', dst=ffp, a=ffp, b=ffq)
        fb.op('JAlways', offset=lp)
        fb.label(lp + '_nf')  # not free: counted, next army
        fb.op('Add', dst=ffnf, a=ffnf, b=b.const('f64', 1))
        fb.op('JAlways', offset=lp)
        fb.label(lp + '_rf')  # sent to refill: counted, next army
        fb.op('Add', dst=ffrf, a=ffrf, b=b.const('f64', 1))
        fb.op('JAlways', offset=lp)
        fb.label(lpd)
        fb.op('Call3', dst=ffh, fun=helpers['threat'], arg0=fac, arg1=tgt, arg2=b.const('f64', BC_FF_R))
        # at least the village owner's armies in reach as we know them (killplan 20261218-082449: Fremen's footcap on Ulval,
        # Atreides' at g1125, read H 388k = the armies standing within BC_FF_R; Atreides' unseen home stack (`rally` M 750k,
        # Mall 995k) came: `sfc` read theirs 526-666k for the same village. The launch gate's floor, `aimod_owner_pw`; 0 for a
        # neutral village)
        ffoe = b.as_a(tgt, 'ent.Structure', lp + '_ow')
        ffoq = fb.reg(cx.t('f64'))
        fb.op('Call2', dst=ffoq, fun=helpers['owner_pw'], arg0=fac, arg1=ffoe)
        fb.op('JSLte', a=ffoq, b=ffh, offset=lp + '_ow')
        fb.op('Mov', dst=ffh, src=ffoq)
        fb.label(lp + '_ow')
        vs_turret(fb, b, cx, helpers, fac, tgt, ffh, fftu)  # the defender's turrets count
        fb.op('Add', dst=ffh, a=ffh, b=b.const('f64', BC_FF_MIL))
        fb.op('Mul', dst=ffq, a=ffh, b=_ratio(fb, b, BC_FF_K))
        vs_power(fb, b, cx, st, t, fac, vsm, tgt, be, ffh, ffq, ffp, ffjc)  # a village strike's V: BK_PRESS bar, the partners' power joins ffp

    # stepping stones (user 2026-10-25, match 61: Fremen, far from Arrakeen, did nothing for 17 min; it could have
    # taken villages to extend its reach): with no foothold candidate, a village nearer B than our
    # staging and within the stack's supply reach of it (`_village_leg`) qualifies too; footholds come first
    ffsd, ffdb = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ffsd, src=b.const('f64', 1 << 20))
    fb.op('JNull', reg=stg, offset='ffsd_d')
    fb.op('Mov', dst=ffsd, src=b.call('ent.Entity.getDistTo', ffse, be))
    fb.label('ffsd_d')
    ffst, ffbs = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))  # this candidate is a step / the pick is one
    fb.op('Bool', dst=ffbs, value=False)
    # a third party's village (owner at war with us, neither neutral nor the leader): the same pick, ranked after every neutral / leader
    # candidate (BC_THIRD_KEY); `ffth` this candidate, `fftp` the pick (`tp` on footcap)
    ffth, fftp = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ffth, value=False)
    fb.op('Bool', dst=fftp, value=False)
    ffbv = _global_map(fb, b, cx, bks.FOOT_CLAIM)
    ffbt = _global_map(fb, b, cx, bks.FOOT_CLAIM_T)
    # our armies' largest max supply: the reach projection of `_foot_reach` (shared.py) uses it, as `_arrive_gate(full=True)` does
    ffmj = fb.reg(cx.t('i32'))
    ffma = _army_loop(fb, b, my, mlen, ffmj, 'ffm', 'ffmd')
    fb.op('JNotNull', reg=b.field(ffma, 'harvestComponent'), offset='ffm')
    fb.op('JSGte', a=ffms, b=b.call('ent.Army.get_maxSupply', ffma), offset='ffm')
    fb.op('Mov', dst=ffms, src=b.call('ent.Army.get_maxSupply', ffma))
    fb.op('JAlways', offset='ffm')
    fb.label('ffmd')
    # the stack's own reach from our land is the walk's supply cost, asked per candidate of `_village_leg` (the claim loop's gate, from our
    # staging with the largest max supply): (max supply - BC_VIL_ARR) / SUP_U (230 -> 465, 150 -> 237, 300 -> 665) off our land, the
    # village's distance to our land when that is shorter. No fixed floor under it (46b2f0d kept the baseline's 450: killplan
    # 20261218-043714, max supply 150, picked Tuo-Al'mah / Za-iel that no army could walk to). A dry army loses up to its whole max
    # health a day (data Army_Supply_NoSupplies_MaxHealthDamageRatio 1) and max supply is per faction (125 -> 250 over a game,
    # Smugglers 200-420), not per stack
    ffrc = fb.reg(cx.t('bool'))  # the candidate's capture puts the base in reach
    # candidates the scan dropped: `ng` not nearer the base than our staging (a village past FF_MIN, beyond BC_FOOT_NEAR), `nl` out of the
    # stack's supply reach (`_village_leg` with the largest max supply `ms`): `nc` 0 with `nl` > 0 = the reach, not the map
    b.loop_head('ffl')
    fb.op('JSGte', a=ffk, b=b.field(ffvl, 'length'), offset='ffl_d')
    ffs = b.cast(b.call('hl.types.ArrayObj.getDyn', ffvl, ffk), 'ent.Structure')
    fb.op('Incr', dst=ffk)
    fb.op('JNull', reg=ffs, offset='ffl')
    fb.op('Mov', dst=ffc, src=ffs)
    fb.op('Mov', dst=ffdb, src=b.call('ent.Entity.getDistTo', ffc, be))
    fb.op('Bool', dst=ffth, value=False)
    if pinned:
        fb.label('ffl_pin')
        fb.op('Bool', dst=ffpin, value=False)
        fb.op('JFalse', cond=ffpa, offset='ffl_np')
        ffnm = b.field(ffs, 'placeName')
        fb.op('JNull', reg=ffnm, offset='ffl_np')
        fb.op('JNotEq', a=b.call('String.__compare', ffnm, fb.dyn(pn)), b=b.const('i32', 0), offset='ffl_np')
        fb.op('Bool', dst=ffpin, value=True)
        fb.op('Bool', dst=ffst, value=False)
        fb.op('JAlways', offset='ffl_k')
        fb.label('ffl_np')
    fb.op('JTrue', cond=cpm, offset='ffl_fm')  # capture mode: no base guns to stay out of, the target village itself is a candidate
    fb.op('JSLt', a=ffdb, b=b.const('f64', FF_MIN), offset='ffl')
    fb.label('ffl_fm')
    fb.op('Bool', dst=ffst, value=False)
    fb.op('JSLte', a=ffdb, b=b.const('f64', BC_FOOT_NEAR), offset='ffl_ft')
    vs_open(fb, b, vsm, ffc, ld, ocap, oce, 'ffl_ft')  # a strike pass: a neutral / leader village or the running capture needs no direction toward V
    fb.op('JNull', reg=stg, offset='ffl')
    fb.op('JSGte', a=ffdb, b=ffsd, offset='ffl_ng')  # not nearer the base than our staging at all: no step
    fb.label('ffl_sgk')
    _village_leg(fb, b, cx, helpers, fac, ffse, ffc, ffms, 'ffl_nl')  # out of the stack's supply reach
    fb.op('Bool', dst=ffst, value=True)
    fb.op('JAlways', offset='ffl_k')
    # a step is any village nearer the base than our staging that the stack can walk to (killplan 20261218-091121: Fremen, staging a sietch
    # 365 out, max supply ~124, `footx` why 4 `nc` 0 g870-2865 at Authority 500: the pick took only a step gaining BC_STEP_GAIN 150 or putting
    # the base in reach, and a stack with a short reach can only walk short hops; the pick still takes the step that gains most)
    fb.label('ffl_ng')
    fb.op('Add', dst=ffng, a=ffng, b=b.const('f64', 1))
    fb.op('JAlways', offset='ffl')
    fb.label('ffl_nl')
    fb.op('Add', dst=ffnl2, a=ffnl2, b=b.const('f64', 1))
    fb.op('JAlways', offset='ffl')
    # a foothold within reach too (`_village_leg` from our staging; user 2026-10-25, match 67: Harkonnen walked from Hayras
    # 850 through enemy land toward Lamtah next to Arrakeen and turned back starving): else a step gets us closer
    fb.label('ffl_ft')
    fb.op('JNull', reg=stg, offset='ffl_k')
    _village_leg(fb, b, cx, helpers, fac, ffse, ffc, ffms, 'ffl_nl')
    fb.label('ffl_k')
    ffo = b.call('ent.Entity.get_owner', ffc)
    fb.op('JNull', reg=ffo, offset='ffl_own')
    fb.op('JEq', a=ffo, b=ld, offset='ffl_own')
    # a third party's village: ground between our land and the base that only members / bystanders hold (killplan 20261217-221611: Harkonnen,
    # staging Hal-Al'fir 628 out, `footx` why 4 `nc` 0 for ~2500 s at Authority up to the 500 cap: every village within the supply reach of it
    # belonged to Fremen / Smugglers, none neutral or the leader's), so only a faction at war with us qualifies, ranked last
    fb.op('JEq', a=ffo, b=fac, offset='ffl')  # ours already
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, ffo), offset='ffl')
    fb.op('Bool', dst=ffth, value=True)
    fb.label('ffl_own')
    ffz = b.call('ent.Entity.get_zone', ffc)
    fb.op('JNull', reg=ffz, offset='ffl')
    fb.op('JTrue', cond=b.call('ent.Zone.isDeepDesert', ffz), offset='ffl')
    ffsg = b.field(ffs, 'siege')
    fb.op('JNull', reg=ffsg, offset='ffl')
    ffbf = b.field(ffsg, 'besiegingFaction')
    fb.op('JNull', reg=ffbf, offset='ffl_bs')
    fb.op('JNotEq', a=ffbf, b=fac, offset='ffl')  # someone else besieges it
    fb.label('ffl_bs')
    ffof = b.call('ent.comp.SiegeComponent.getOccupierFaction', ffsg)
    fb.op('JNull', reg=ffof, offset='ffl_oc')
    fb.op('JNotEq', a=ffof, b=fac, offset='ffl')
    fb.label('ffl_oc')
    # not started by us yet: a pillaged village (trait Devastated: untargetable) or one whose Annex we can't pay now
    # isn't taken (user 2026-10-25, match 73: Fremen occupied Sadnih with no Authority and its armies froze there)
    fb.op('JEq', a=ffbf, b=fac, offset='ffl_pay')
    fb.op('JEq', a=ffof, b=fac, offset='ffl_pay')
    _has_trait(fb, b, cx, ffs, 'Devastated', 'ffl')
    vs_skip_check(fb, b, cx, fac, t, vsm, ffc, 'ffl')  # skip strike village timed out by bounded wait so muster reassesses a weaker target
    # a village nobody can attack (`canBeAttacked`: untargetable, dead, NoFight zone) is no candidate whatever its trait
    # (killplan 20261217-203635 Marnit / 201717 Tuo: ArmySiege ends at once on it, so the pack gathered for nothing)
    fb.label('ffl_nb')
    fb.op('JTrue', cond=b.call('ent.Entity.canBeAttacked', ffc, fac), offset='ffl_ba')
    fb.op('Add', dst=ffub, a=ffub, b=b.const('f64', 1))
    _untarget_left(fb, b, cx, ffs, t, ffwl)
    fb.op('JSLte', a=ffwl, b=zero, offset='ffl')  # permanent (or unknown): never waited for
    fb.op('Mov', dst=ffcc, src=_annex_cost(fb, b, cx, ffs, fac))
    fb.op('Add', dst=ffup, a=ffup, b=b.const('f64', 1))
    fb.op('JSGte', a=ffcc, b=ffuc, offset='ffl')
    fb.op('Mov', dst=ffuc, src=ffcc)
    fb.op('Mov', dst=fful, src=ffwl)
    fb.op('JAlways', offset='ffl')
    fb.label('ffl_ba')
    # a neutral candidate is held against every faction's raid (map `bcffc`, FOOT_HOLD in rules/raid.py): killplan 190306 Smugglers'
    # own raid pillaged Run-riyah under both its `footgo`s (the raid's Pillage was the siege action, so no `footann`), Fremen / Harkonnen
    # pillaged Za-iel / Zay-dak: Devastated 20 days, the pick found no candidate (`footx` why 4 nc 0) from g1445 to g2150
    # (a third party's village too: our own raid would Pillage it and Devastate it under the pack; the leader's stays raidable)
    fb.op('JNull', reg=ffo, offset='ffl_hd')
    fb.op('JNotEq', a=ffo, b=ld, offset='ffl_hd')
    vs_if(fb, vsm, ffc, be, 'ffl_hd')  # the leader's village stays raidable, but not the strike village while a pack can launch on it (`vs_released`: raid's foot hold)
    fb.op('JAlways', offset='ffl_nc')
    fb.label('ffl_hd')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.FOOT_CAND), fb.dyn(ffc), fb.dyn(t))
    fb.label('ffl_nc')
    if pinned:
        ffcs, ffau = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Mov', dst=ffcs, src=_annex_cost(fb, b, cx, ffs, fac))
        fb.op('Mov', dst=ffau, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
        fb.op('JSLte', a=ffcs, b=ffau, offset='ffl_pay')
        fb.op('JFalse', cond=ffpin, offset='ffl')
        fb.op('Mov', dst=pxa, src=ffau)
        fb.op('Mov', dst=pxb, src=ffcs)
        fb.op('Mov', dst=ffpw, src=b.const('i32', 2))
        fb.op('JAlways', offset='ffl')
    else:
        fb.op('Add', dst=ffnc, a=ffnc, b=b.const('f64', 1))
        fb.op('Mov', dst=ffcc, src=_annex_cost(fb, b, cx, ffs, fac))
        vs_if(fb, vsm, ffc, be, 'ffl_pay')  # the strike village needs no Annex cost: the capture falls back to Liberate / Pillage (`footalt`)
        fb.op('JSLte', a=ffcc, b=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)), offset='ffl_pay')
        fb.op('Add', dst=ffnk, a=ffnk, b=b.const('f64', 1))
        fb.op('JSGte', a=ffcc, b=ffcm, offset='ffl')
        fb.op('Mov', dst=ffcm, src=ffcc)
        fb.op('JAlways', offset='ffl')
    fb.label('ffl_pay')
    vs_if(fb, vsm, ffc, be, 'ffl_cl')  # the strike village is every member's capture at once (one coalition pack)
    ffcv = b.call('haxe.ds.ObjectMap.get', ffbv, fb.dyn(ffc))  # another member's claim, fresh
    fb.op('JNull', reg=ffcv, offset='ffl_cl')
    fb.op('JEq', a=b.cast(ffcv, 'ent.Faction'), b=fac, offset='ffl_cl')
    ffcq = _age(fb, b, cx, ffbt, ffc, t, 'ffl_cl')
    if pinned:
        fb.op('JSGte', a=ffcq, b=b.const('f64', FF_CLAIM_T), offset='ffl_cl')
        fb.op('JFalse', cond=ffpin, offset='ffl')
        fb.op('Mov', dst=ffpw, src=b.const('i32', 3))
        fb.op('JAlways', offset='ffl')
    else:
        fb.op('JSGte', a=ffcq, b=b.const('f64', FF_CLAIM_T), offset='ffl_cl')
        fb.op('Add', dst=ffnl, a=ffnl, b=b.const('f64', 1))
        fb.op('JAlways', offset='ffl')
    fb.label('ffl_cl')
    if not pinned:  # the cheapest cost among the candidates no other member holds (affordable or not): the chain reading below
        fb.op('JSGte', a=ffcc, b=ffca, offset='ffl_ca')
        fb.op('Mov', dst=ffca, src=ffcc)
        fb.label('ffl_ca')
    # the power test per candidate (killplan 20261217-161849: Fremen's pick ended `footx` why 5 with 4-5 candidates, none refused
    # on cost, for ~850 s: the one best-ranked village (the nearest to staging, or the step that gains most) failed the test
    # and no other was tried, while Smugglers / Harkonnen lost the same way): a village our free power can't hold is next
    # candidate, not the end of the pick. The pin is judged after the loop (`pinx` why power).
    if pinned:
        fb.op('JTrue', cond=ffpin, offset='ffl_pw')
    # a village whose siege we hold (we occupy it, its Annex running, or are its besieging faction) is not re-tested on power: killplan
    # 173548 Zay-dak, the bar rose to 286710 while our free power read 285471 right after `footann` (g2865), the pick ended (`footx` why 5),
    # the claims lapsed, vanilla's Resupply took all 11 armies home and the Annex was abandoned (68247e9: occupier only). 100309 Arn-Al'nit:
    # the same test, before the occupation (the siege fight cost 3%: P 811791 < 834709, g1845), ended the pick (capkeep.py)
    fb.op('JEq', a=ffof, b=fac, offset='ffl_pw')
    fb.op('JEq', a=ffbf, b=fac, offset='ffl_pw')
    _ff_power(ffc, 'c')
    fb.op('JSGte', a=ffp, b=ffq, offset='ffl_pw')
    fb.op('Add', dst=ffnp, a=ffnp, b=b.const('f64', 1))
    fb.op('JSLte', a=ffp, b=ffpb, offset='ffl_pb')
    fb.op('Mov', dst=ffpb, src=ffp)
    fb.label('ffl_pb')
    fb.op('JSGte', a=ffq, b=ffpn, offset='ffl')
    fb.op('Mov', dst=ffpn, src=ffq)
    fb.op('JAlways', offset='ffl')
    fb.label('ffl_pw')
    # a foothold: nearest to our staging (our side), else to the base; a step: BC_STEP_KEY + its distance to B (foothold first)
    fb.op('Mov', dst=ffq, src=ffdb)
    fb.op('JTrue', cond=ffst, offset='ffl_st')
    fb.op('JNull', reg=stg, offset='ffl_pick')
    fb.op('Mov', dst=ffq, src=b.call('ent.Entity.getDistTo', ffc, ffse))
    fb.op('JAlways', offset='ffl_pick')
    fb.label('ffl_st')
    fb.op('Add', dst=ffq, a=ffq, b=b.const('f64', BC_STEP_KEY))
    fb.label('ffl_pick')
    fb.op('JFalse', cond=ffth, offset='ffl_tk')
    fb.op('Add', dst=ffq, a=ffq, b=b.const('f64', BC_THIRD_KEY))
    fb.label('ffl_tk')
    # reach first (killplan 173548: Smugglers took Run-riyah, 610 from the base, out of the march's reach: `pmx` `gfar` = `po` for
    # 1300 s, while the guarded Tab-Al'nun / Birnin ranked ahead of Za-iel 447 and Zay-dak 533, whose capture put the armies in
    # reach; progress.md "Foothold chain"): a candidate that does not bring the base in reach ranks after every one that does; among
    # each kind the order above is unchanged (it replaces "every foothold first" only across the reach line)
    _foot_reach(fb, b, cx, helpers, fac, ffc, be, ffms, ffrc)
    fb.op('JTrue', cond=ffrc, offset='ffl_rk')
    fb.op('Add', dst=ffq, a=ffq, b=b.const('f64', BC_REACH_KEY))
    fb.label('ffl_rk')
    vs_if(fb, vsm, ffc, be, mov=(ffq, b.const('f64', -1)))  # the strike village ranks before every step / foothold (its power test passed above)
    vs_rank(fb, b, cx, helpers, vsm, ffc, ffs, ld, be, ffdb, ffq)  # then the neutral / leader village by its Hegemony weight
    if pinned:
        fb.op('JFalse', cond=ffpin, offset='ffl_npk')
        fb.op('Mov', dst=ffv, src=ffc)
        fb.op('Mov', dst=ffbs, src=ffst)
        fb.op('Mov', dst=fftp, src=ffth)
        fb.op('Bool', dst=ffpk, value=True)
        fb.op('JAlways', offset='ffl_d')
        fb.label('ffl_npk')
    # Prefer the running capture only after it passes every eligibility check.
    fb.op('JFalse', cond=ocap, offset='ffl_score')
    fb.op('JEq', a=ffc, b=oce, offset='ffl_keep')
    fb.label('ffl_score')
    fb.op('JSGte', a=ffq, b=ffbd, offset='ffl')
    fb.label('ffl_keep')
    fb.op('Mov', dst=ffbd, src=ffq)
    fb.op('Mov', dst=ffv, src=ffc)
    fb.op('Mov', dst=ffbs, src=ffst)
    fb.op('Mov', dst=fftp, src=ffth)
    fb.op('JFalse', cond=ocap, offset='ffl')
    fb.op('JEq', a=ffc, b=oce, offset='ffl_d')
    fb.op('JAlways', offset='ffl')
    fb.label('ffl_d')
    fb.op('JNotNull', reg=ffv, offset='ffl_h')
    fb.op('Mov', dst=ffwy, src=b.const('i32', 4))
    fb.op('JSLte', a=ffnp, b=zero, offset='ff_d')
    fb.op('Mov', dst=ffwy, src=b.const('i32', 5))  # a candidate the power test refused: the pick ended on power
    fb.op('JAlways', offset='ff_d')
    fb.label('ffl_h')
    # strong enough: our free muster power vs the at-war armies near it + a militia (the candidate loop's test, for the pick:
    # `ffh` feeds the attrition send cap and the pack's bar below)
    _ff_power(ffv, '')
    siege_ours(fb, b, cx, fac, ffv, 'ff_ok')  # we hold its siege (occupier or besieging faction): kept whatever the power reads (see the loop)
    fb.op('JSGte', a=ffp, b=ffq, offset='ff_ok')
    if pinned:
        fb.op('JFalse', cond=ffpk, offset='ff_pwn')  # the pin was the pick: the power test drops it
        fb.op('Mov', dst=pxa, src=ffp)
        fb.op('Mov', dst=pxb, src=ffq)
        fb.op('Mov', dst=ffpw, src=b.const('i32', 4))
        fb.op('Bool', dst=ffpk, value=False)
        fb.label('ff_pwn')
    fb.op('Null', dst=ffv)  # too strong there: stage as before
    fb.op('Mov', dst=ffwy, src=b.const('i32', 5))
    fb.op('JAlways', offset='ff_d')
    fb.label('ff_ok')
    fb.op('Mul', dst=ffcap, a=ffh, b=_ratio(fb, b, BC_ATT_K))  # the attrition send cap
    fb.op('Mul', dst=ffneed, a=ffh, b=_ratio(fb, b, BC_FF_K))
    vs_need(fb, b, vsm, ffv, be, ffh, ffcap, ffneed)  # a village strike: no send cap, the BK_PRESS need for V
    b.call('haxe.ds.ObjectMap.set', ffbv, fb.dyn(ffv), fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.set', ffbt, fb.dyn(ffv), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(fac), fb.dyn(ffv))  # held through a go
    # occupied by us with no action yet: the Annex
    ffsg2 = b.field(b.cast(fb.dyn(ffv), 'ent.Structure'), 'siege')
    fb.op('JNull', reg=ffsg2, offset='ff_log')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', ffsg2), b=fac, offset='ff_log')
    fb.op('JNotNull', reg=b.field(ffsg2, 'occupationAction'), offset='ff_log')
    ffsoa = cx.fn('ent.comp.SiegeComponent.startOccupationAction')
    ffsat = [a_.value for a_ in cx.code.types[ffsoa.type.value].definition.args]
    fffr = fb.reg(ffsat[3])
    fb.op('Null', dst=fffr)
    ffer = fb.reg(cx.code.types[ffsoa.type.value].definition.ret.value)
    fb.op('Call4', dst=ffer, fun=ffsoa.findex.value, arg0=ffsg2, arg1=fb.string('Annex'), arg2=fac, arg3=fffr)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footann'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ffv), ('r', ffer)])
    fb.op('JNotNull', reg=b.field(ffsg2, 'occupationAction'), offset='ff_ann')
    # no Annex (the Authority went meanwhile): Liberate, else Pillage, so the occupation resolves and the armies move
    # on (user: a capture waiting for Authority froze them); the capture ends (FOOT_ANNEX / our claim dropped)
    ffsa = fb.reg(cx.t('String'))
    fb.op('Null', dst=ffsa)
    ffno, ffok = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ffno, value=False)
    fb.op('Bool', dst=ffok, value=True)
    for act_ in ('Liberate', 'Pillage'):
        if act_ == 'Pillage':
            vs_if(fb, vsm, ffv, be, 'ff_log')  # the strike village is never pillaged: Devastated 20 d, it keeps the leader's workshop passive and blocks our capture (GENERAL "Pillage", REVERSING "Crafts Workshop reading")
        fb.op('Mov', dst=ffsa, src=fb.string(act_))
        fb.op('Call4', dst=ffer, fun=ffsoa.findex.value, arg0=ffsg2, arg1=ffsa, arg2=fac, arg3=fffr)
        fb.op('JNotNull', reg=b.field(ffsg2, 'occupationAction'), offset='ff_alt')
        _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footalt'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ffv), ('sa', ffsa), ('ok', ffno), ('r', ffer)])
    fb.op('JAlways', offset='ff_log')
    fb.label('ff_alt')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footalt'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ffv), ('sa', ffsa), ('ok', ffok), ('r', ffer)])
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', ffbv, fb.dyn(ffv))
    fb.op('JAlways', offset='ff_log')
    fb.label('ff_ann')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(fac), fb.dyn(ffv))  # held through a go
    fb.label('ff_log')
    if pinned:
        fb.op('JFalse', cond=ffpk, offset='ff_pl')
        _throttle(fb, b, cx, 'bcffp', fac, 1 << 30, 'ff_pl')  # once per faction and match
        _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'pin'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ffv)])
        fb.label('ff_pl')
    # our armies at the running capture's village, every pass (`ffsn`; the `footsg` count below is throttled): the denial hold's idle stamp reads it
    fb.op('JNull', reg=ffv, offset='sn_d')
    # the campaign's own siege under a Cease Fire (killplan 20261218-100309: 15 armies idle ~350 s on Arn-Al'nit, no `cfire` row): the shared decision
    fb.op('CallN', dst=cfo, fun=helpers['cfocc'], args=[fac, ffv])
    snj = fb.reg(cx.t('i32'))
    sna = _army_loop(fb, b, my, mlen, snj, 'snl', 'sn_d')
    fb.op('JNotNull', reg=b.field(sna, 'harvestComponent'), offset='snl')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', sna, ffv), b=b.const('f64', BC_DR_AT), offset='snl')
    fb.op('Incr', dst=ffsn)
    fb.op('JAlways', offset='snl')
    fb.label('sn_d')
    _throttle(fb, b, cx, 'bcffl', fac, 30, 'ff_d')
    _foot_reach(fb, b, cx, helpers, fac, ffv, be, ffms, ffrc)  # `rch`: the pick's capture puts the base in reach
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footcap'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ffv), ('P', ffp),
                                          ('H', ffh), ('step', ffbs), ('rch', ffrc), ('tp', fftp), ('tu', fftu), ('jc', ffjc)])
    emit_footsg(fb, b, cx, helpers, fac, ffv, be, my, mlen, BC_VIL_ARR)  # `footsg` (footdiag.py): the capture's siege as the engine holds it, and what our armies near it do
    fb.label('ff_d')
    # denial reading (AI-POLICY "Denial reading"; maps `bcden` / `bcdnk`, read by annex/scoring + valuation, strat, sdrop):
    # our foothold / step capture is bound by Authority (the pick ended with every candidate refused on the Annex cost, why 4)
    # or runs and needs its cost kept: the leader's territory is then the denial we can still afford, so neutral Annexes
    # that would delay the capture are held back and the Supply Drop stays for leader / foothold targets. No reading when
    # the capture is dearer than the Authority cap (never affordable), the leader's finish is nearer than DEN_MIN_D days
    # (no time left for the Annex and the walk), or the pick ended on a claim (more Authority does not help; the power test holds it, below)
    ffdn = fb.reg(cx.t('f64'))
    ffdp = fb.reg(cx.t('f64'))  # 1: this pass posted the reading (logged by `footx`)
    fb.op('Mov', dst=ffdp, src=zero)
    ffcp = fb.reg(cx.t('f64'))  # 1: this pass posted the chain reading (logged by `footx`)
    fb.op('Mov', dst=ffcp, src=zero)
    # capture mode (capmode.py): no plan, so no denial / reach / chain reading (the leader's finish and the base's reach are not its
    # question, and a reading would hold the neutral Annexes and the Supply Drop back for a capture that is only a hop)
    fb.op('JTrue', cond=cpm, offset='cr_d')
    # reach reading (bks.FOOT_REACH, read by annex/scoring.py's race reference): the pick found no foothold to buy because our staging is
    # already within BC_FOOT_NEAR of the base (why 3) or a partner's foothold is backed (why 1). Killplan 20261218-000633 Fremen: why 3 on
    # all 39 rows, never priced a foothold, so RACE_REF 275 stayed its need and dropped every
    # neutral Annex over 96 Authority while it climbed 72 -> 452 (one village in 2700 s). A priced pick (why 4 / 5) or a running capture
    # clears it; a pass with no scan (why 0) leaves it
    fb.op('JNotNull', reg=ffv, offset='rc_no')
    fb.op('JEq', a=ffwy, b=b.const('i32', 0), offset='rc_d')
    fb.op('JEq', a=ffwy, b=b.const('i32', 1), offset='rc_yes')
    fb.op('JEq', a=ffwy, b=b.const('i32', 3), offset='rc_yes')
    fb.label('rc_no')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.FOOT_REACH), fb.dyn(fac))
    fb.op('JAlways', offset='rc_d')
    fb.label('rc_yes')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.FOOT_REACH), fb.dyn(fac), fb.dyn(t))
    fb.label('rc_d')
    fb.op('JNotNull', reg=ffv, offset='dn_run')
    fb.op('JEq', a=ffwy, b=b.const('i32', 0), offset='dn_d')   # no scan this pass: the last reading stands until it lapses
    # the pick ended on the power test (why 5): the capture is only waiting for armies, and it needs its cost when they come. The reading
    # held through it too (the cheapest candidate's cost `ffca`): killplan 20261217-221611 Harkonnen, Tuo-Al'mah why 5 g2765-2800 with au
    # 292-301 vs cost 202, the reading dropped, Tuoin (1259 from the base) Annexed g2772 and charged -131 g2826, then cost-bound (au 171
    # vs 218, why 4) until g3015. Overturns 6c0e8e9's "more Authority does not help" for why 5
    fb.op('JEq', a=ffwy, b=b.const('i32', 4), offset='dn_w4')
    fb.op('JNotEq', a=ffwy, b=b.const('i32', 5), offset='dn_no')
    fb.op('JSLte', a=ffnc, b=zero, offset='dn_no')
    fb.op('Mov', dst=ffdn, src=ffca)
    fb.op('JAlways', offset='dn_chk')
    fb.label('dn_w4')
    fb.op('JSGt', a=ffnc, b=zero, offset='dn_w4c')
    # no candidate to test, but one whose block (Just Freed after a Liberate, Taxed) ends: its cost is kept for it if the wait fits (below)
    fb.op('JSLte', a=ffup, b=zero, offset='dn_no')
    fb.op('Mov', dst=ffpd, src=b.const('f64', 1))
    fb.op('Mov', dst=ffdn, src=ffuc)
    fb.op('JAlways', offset='dn_chk')
    fb.label('dn_w4c')
    fb.op('JSLt', a=ffnk, b=ffnc, offset='dn_no')
    fb.op('Mov', dst=ffdn, src=ffcm)
    fb.op('JAlways', offset='dn_chk')
    fb.label('dn_run')
    fb.op('Mov', dst=ffdn, src=_annex_cost(fb, b, cx, b.cast(fb.dyn(ffv), 'ent.Structure'), fac))
    fb.label('dn_chk')
    # the persistent foothold cost (bks.FOOT_COST): every path here holds a real Annex cost in `ffdn` (the running capture's, the cheapest
    # candidate's, a waited-for candidate's). It outlives the denial reading's lapse (DEN_SAVE_FRAC / DEN_MIN_D / the cap): killplan
    # 20261217-231522 g3720-3790 `footx` `ca` 1048576, the reading gone, and a Gdak Annex took 123-146 Authority from the foothold
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.FOOT_COST), fb.dyn(fac), fb.dyn(ffdn))
    fb.op('JSGt', a=ffdn, b=b.const('f64', DEN_AUTH_CAP), offset='dn_no')
    dnd = fb.reg(cx.t('f64'))  # the leader's days to its finish (absent: none known)
    fb.op('Mov', dst=dnd, src=b.const('f64', bks.ETA_MAX))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), ld, 'dn_eta', dst=dnd)
    fb.label('dn_eta')
    fb.op('JSLt', a=dnd, b=b.const('f64', DEN_MIN_D), offset='dn_no')
    # a candidate we wait for (untargetable now): its block ends within DEN_SAVE_FRAC of the days to the finish (the same share the
    # saving gets; a day is 30 s, GENERAL), else the hold would outlast the use
    fb.op('JSLte', a=ffpd, b=zero, offset='dn_pw')
    dnw = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=dnw, a=fful, b=b.const('f64', 30))
    fb.op('Mul', dst=ffwl, a=dnd, b=b.const('f64', DEN_SAVE_FRAC))
    fb.op('JSGt', a=dnw, b=ffwl, offset='dn_no')
    fb.label('dn_pw')
    # the saving fits the time left: the missing Authority at its production (per day, REVERSING "How Hegemony is gained"
    # reads `getCachedResNetProd` the same way) within DEN_SAVE_FRAC of the days to the leader's finish; none produced, none saved
    dng, dnp = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=dng, a=ffdn, b=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSLte', a=dng, b=zero, offset='dn_set')   # affordable now: kept for the capture
    fb.op('Mov', dst=dnp, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSLte', a=dnp, b=zero, offset='dn_no')
    fb.op('SDiv', dst=dng, a=dng, b=dnp)
    fb.op('Mul', dst=dnp, a=dnd, b=b.const('f64', DEN_SAVE_FRAC))
    fb.op('JSGt', a=dng, b=dnp, offset='dn_no')
    fb.label('dn_set')
    fb.op('Mov', dst=ffdp, src=b.const('f64', 1))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.DENY), fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.DENY_NEED), fb.dyn(fac), fb.dyn(ffdn))
    post_ready_set(fb, b, cx, fac, t, ffwy, ffpd, dng, zero, ffpb, ffpn)  # rules/denwait.py: when this capture can start as far as Authority goes (bks.DEN_READY)
    fb.op('JAlways', offset='dn_d')
    fb.label('dn_no')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.DENY), fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.DENY_NEED), fb.dyn(fac))
    post_ready_no(fb, b, cx, fac, t, ffwy)  # no reading: a pick that needs no foothold is ready now, any other has no estimate
    fb.label('dn_d')
    # chain reading (maps `bcfnt` / `bcfnd`, read by the Underworld HQ cap only: uhq.py): the pick found candidates and ended on the Annex
    # cost (why 4) or on the armies (why 5): the cheapest candidate's cost is kept from the HQ installs. The denial reading above is
    # dropped on why 5 (more Authority does not help the neutral Annexes), so when the Authority first reached the cost with the armies
    # not free the HQ cap lost its hold and two installs (105 of 202, killplan 201717 Smugglers g1975) took the stock back under the cost
    # a capture runs (no scan, why 0): the denial reading holds its cost. Our armies at its village (`footsg` n): it is landing and needs the
    # Authority now, so the idle stamp goes. None there yet (the pack gathers, or `mskip` refuses its armies: 100309 Smugglers g985-1505
    # `footsg` n 0 with `mskip` n 11-13, 870 g with no Annex scoring row): it waits on armies, so the stamp starts or stays. The chain
    # reading is left as it was. Refines e800bce, which stamped on a scan only
    fb.op('JNull', reg=ffv, offset='cr_sc')
    fb.op('JSLte', a=ffsn, b=b.const('i32', 0), offset='cr_id')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.FOOT_IDLE), fb.dyn(fac))
    fb.op('JAlways', offset='cr_d')
    fb.label('cr_sc')
    fb.op('JEq', a=ffwy, b=b.const('i32', 0), offset='cr_d')   # no scan this pass: the last reading stands until it lapses
    fb.op('JSLt', a=ffwy, b=b.const('i32', 4), offset='cr_no')
    fb.op('JSGt', a=ffwy, b=b.const('i32', 5), offset='cr_no')
    fb.op('JSLte', a=ffnc, b=zero, offset='cr_no')
    fb.op('JSGt', a=ffca, b=b.const('f64', DEN_AUTH_CAP), offset='cr_no')
    cre = fb.reg(cx.t('f64'))  # the leader's days to its finish (absent: none known): under DEN_MIN_D no foothold fits, nothing is kept
    fb.op('Mov', dst=cre, src=b.const('f64', bks.ETA_MAX))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), ld, 'cr_eta', dst=cre)
    fb.label('cr_eta')
    fb.op('JSLt', a=cre, b=b.const('f64', DEN_MIN_D), offset='cr_no')
    fb.op('Mov', dst=ffcp, src=b.const('f64', 1))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.CHAIN), fb.dyn(fac), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.CHAIN_NEED), fb.dyn(fac), fb.dyn(ffca))
    # idle foothold (bks.FOOT_IDLE, read by annex/scoring.py's denial reading): the pick ended on the armies / power (why 5), or the capture
    # runs with none of our armies at its village (above): it waits on armies, not on the Authority, which is needed only when they come.
    # Killplan 20261218-091121 Harkonnen: no target g840-3955, why 5 with pb 51k-420k vs pn 1.1-1.5M g2370-2975, the hold dropped 5-10
    # neutral Annexes per pass for 66 days. The stamp keeps its first time; why 4 (cost-bound: the capture needs the Authority now) removes
    # it. It no longer needs the Authority to cover the cost (100309 Smugglers why 5 at au 116-147 under cm 179, ca 104: the wait counted
    # nothing): the Annex check adds the production of the wait to what the stock holds above the need
    fb.op('JNotEq', a=ffwy, b=b.const('i32', 5), offset='cr_ni')
    fb.label('cr_id')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_IDLE), fb.dyn(fac)), offset='cr_d')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.FOOT_IDLE), fb.dyn(fac), fb.dyn(t))
    fb.op('JAlways', offset='cr_d')
    fb.label('cr_ni')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.FOOT_IDLE), fb.dyn(fac))
    fb.op('JAlways', offset='cr_d')
    fb.label('cr_no')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.CHAIN), fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.CHAIN_NEED), fb.dyn(fac))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.FOOT_IDLE), fb.dyn(fac))
    fb.label('cr_d')
    # `footx`: the pick ended without a village and says why (code above; au = our Authority); once per BC_PINX_T per faction
    fb.op('JNotNull', reg=ffv, offset='ff_xd')
    fb.op('JEq', a=ffwy, b=b.const('i32', 0), offset='ff_xd')
    vs_xthrottle(fb, b, cx, fac, vs2, BC_PINX_T, 'ff_xd')  # `footx` once per BC_PINX_T s; the second run of a level-2 pass has its own turn
    # why no forward base, in numbers: cm = the cheapest candidate refused on the Annex cost (0: none refused on it), sv = days
    # to save it at our Authority production (-1: none produced, 0: affordable), den = the pass posted the denial reading
    # (bkstate DENY: it holds neutral Annexes and the Underworld HQs back); the HQs / villages we hold are in `uhqhold` / `uhqx`
    ffxc, ffxs, ffxp = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=ffxc, src=zero)
    fb.op('JSLte', a=ffnk, b=zero, offset='ffx_c')
    fb.op('Mov', dst=ffxc, src=ffcm)
    fb.label('ffx_c')
    fb.op('Mov', dst=ffxs, src=b.const('f64', -1))
    fb.op('Mov', dst=ffxp, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSLte', a=ffxp, b=zero, offset='ffx_s')
    fb.op('Sub', dst=ffxs, a=ffxc, b=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('SDiv', dst=ffxs, a=ffxs, b=ffxp)
    fb.op('JSGte', a=ffxs, b=zero, offset='ffx_s')
    fb.op('Mov', dst=ffxs, src=zero)
    fb.label('ffx_s')
    ffxn = fb.reg(cx.t('f64'))  # the lowest bar among the candidates the power test refused (0: none refused on it)
    fb.op('Mov', dst=ffxn, src=zero)
    fb.op('JSLte', a=ffnp, b=zero, offset='ffx_n')
    fb.op('Mov', dst=ffxn, src=ffpn)
    fb.label('ffx_n')
    ffxa = fb.reg(cx.t('f64'))  # the cheapest candidate's cost, affordable or not (0: no candidate reached the cost test)
    fb.op('Mov', dst=ffxa, src=zero)
    fb.op('JSLte', a=ffnc, b=zero, offset='ffx_a')
    fb.op('Mov', dst=ffxa, src=ffca)
    fb.label('ffx_a')
    # `eta`: the leader's real days to its finish as the denial reading tests it (DEN_MIN_D). Killplan 071904 Fremen: `elr` fell 18 -> 4 d at
    # g2490 (`vheg` fin 17 -> 5, fin0 15; Atreides won g2925), `den` / `cp` went 0 under DEN_MIN_D and the held neutral Annexes were released
    ffet = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ffet, src=b.const('f64', bks.ETA_MAX))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), ld, 'fx_eta', dst=ffet)
    fb.label('fx_eta')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footx'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('why', fb.dyn(ffwy)), ('nc', ffnc),
                                          ('ncost', ffnk), ('nclaim', ffnl), ('np', ffnp), ('pb', ffpb), ('pn', ffxn),
                                          ('au', b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))),
                                          ('cm', ffxc), ('sv', ffxs), ('den', ffdp), ('ca', ffxa), ('cp', ffcp), ('nf', ffnf), ('rf', ffrf), ('ub', ffub), ('up', ffup), ('ul', fful), ('eta', ffet), ('ng', ffng), ('nl', ffnl2), ('ms', ffms), ('v2', vs2)])
    fb.label('ff_xd')
    if pinned:
        _emit_pinx(fb, b, cx, helpers, fac, be, ffv, ffpa, ffpk, ffpw, pxa, pxb)
    fb.op('JNotNull', reg=ffv, offset='fs_go')
    vs_l2(fb, b, cx, fac, t, att, lo, vsm, vs2, ffnk)  # level 2, phase 0, no chain village and the entry bar unmet: the leader's strike village instead of idling
    # a partner's siege to back (`fsv`, set only outside attrition or in a village strike) keeps the muster: the pick yielded to it (`footx` why 1)
    # and the armies standing at the village stay claimed, one owner across the switch from our own capture of it to backing it. Tested before
    # the attrition exit: 153731 Atreides' Eyno capture (`footcap` jc 357k, 12 of 15 armies in the ring, claim won over a Patrol) ended `footx`
    # why 1 once Harkonnen's siege began (g5635); the exit below ended the pass with nobody claimed, the claims lapsed after CLAIM_TTL, a Patrol
    # took the armies (`ownrel` why order prio 10, g5670) and `jc` fell to 0
    fb.op('JNotNull', reg=fsv, offset='fs_go')
    fb.op('JTrue', cond=att, offset='end')  # attrition without a capture: nothing of ours to do
    fb.op('JNull', reg=stg, offset='end')  # nowhere to stage: attrition tools only
    fb.label('fs_go')
    # our capture as one pack (match 68: Fremen's armies reached Eyno one or two at a time, fought its militia and
    # vanilla's fight retreat sent them home at 1315 s): they gather at BC_FF_GATHER_D from the village on our
    # staging's side; the siege goes out once ours there and at the village (BC_AT_RING of either) hold ffneed, and
    # stays out BC_FF_GO_T s (map `bcffgo` village -> launch time). Log `bcamp` act footgo (tgt, K)
    ffgo, vsw_sh = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ffgo, value=True)
    fb.op('Bool', dst=vsw_sh, value=False)
    gpx, gpy, gpq, gpd, ffgk, ffgt = (fb.reg(cx.t('f64')) for _ in range(6))
    for r_ in (gpx, gpy, gpq, gpd, ffgk, ffgt):
        fb.op('Mov', dst=r_, src=zero)
    fb.op('JNull', reg=ffv, offset='ffg_d')
    fb.op('Mov', dst=gpx, src=b.field(ffv, 'posx'))
    fb.op('Mov', dst=gpy, src=b.field(ffv, 'posy'))
    fb.op('JNull', reg=stg, offset='ffg_p')
    fb.op('Sub', dst=gpq, a=b.field(stg, 'posx'), b=gpx)
    fb.op('Sub', dst=gpd, a=b.field(stg, 'posy'), b=gpy)
    ffgl = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ffgl, src=b.call('ent.Entity.getDistTo', stg, ffv))
    fb.op('JSLt', a=ffgl, b=b.const('f64', BC_FF_GATHER_D + 20), offset='ffg_home')
    fb.op('SDiv', dst=gpq, a=gpq, b=ffgl)
    fb.op('SDiv', dst=gpd, a=gpd, b=ffgl)
    fb.op('Mul', dst=gpq, a=gpq, b=b.const('f64', BC_FF_GATHER_D))
    fb.op('Mul', dst=gpd, a=gpd, b=b.const('f64', BC_FF_GATHER_D))
    fb.op('Add', dst=gpx, a=gpx, b=gpq)
    fb.op('Add', dst=gpy, a=gpy, b=gpd)
    # the pack waits only where its armies don't drain (`_nodrain_zone`): a point on neutral or enemy ground is no gathering
    # point, the pack gathers at our staging structure (user 2026-12-17: Fremen gathered on neutral land for no reason)
    fgg0 = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=fgg0, **{'global': cx.global_of('$Game')})
    fgw0 = b.field(b.field(fgg0, 'inst'), 'world')
    fb.op('JNull', reg=fgw0, offset='ffg_home')
    fgz0 = b.call('world.World.getZoneAt', fgw0, gpx, gpy)
    fb.op('JNull', reg=fgz0, offset='ffg_home')
    _nodrain_zone(fb, b, cx, fac, fgz0, 'ffg_home')
    fb.op('JAlways', offset='ffg_p')
    fb.label('ffg_home')
    fb.op('Mov', dst=gpx, src=b.field(stg, 'posx'))
    fb.op('Mov', dst=gpy, src=b.field(stg, 'posy'))
    fb.label('ffg_p')
    ffgm = _global_map(fb, b, cx, bks.FOOT_GO)
    _age(fb, b, cx, ffgm, ffv, t, 'ffg_k', dst=gpq)
    vs_shift(fb, b, cx, fac, vsm, ffv, be, gpq, ffgo, 'ffg_d', held=vsw_sh)  # a village strike: bounded arrival-sync shift after coalition launch
    fb.op('JSLte', a=gpq, b=b.const('f64', BC_FF_GO_T), offset='ffg_d')  # launched: stays out
    fb.label('ffg_k')
    fb.op('Bool', dst=ffgo, value=False)
    fb.op('Mov', dst=ffgk, src=zero)
    ffgj = fb.reg(cx.t('i32'))
    ffga = _army_loop(fb, b, my, mlen, ffgj, 'ffgl', 'ffgld')
    fb.op('JNotNull', reg=b.field(ffga, 'harvestComponent'), offset='ffgl')
    # The pack may count only armies that its executor can actually send.
    fb.op('Call2', dst=ok, fun=free, arg0=ffga, arg1=orders)
    fb.op('JTrue', cond=ok, offset='ffgl_free')
    _ours_claimed(ffga, 'ffgl_free', 'ffgl')
    fb.label('ffgl_free')
    # ... and only one that can walk to the village with BC_VIL_ARR left (the claim loop's gate: an army it refuses never goes, so its power
    # must not open the launch; killplan 20261218-043714 `footgo` x3, no army walked)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ffga, ffv), b=b.const('f64', BC_DR_AT), offset='ffgl_c')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', ffga), b=b.const('f64', 0), offset='ffgl_c')
    ffge, fftg = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ffge, src=ffga)
    fb.op('Mov', dst=fftg, src=ffv)
    _village_leg(fb, b, cx, helpers, fac, ffge, fftg, b.call('ent.Army.get_supply', ffga), 'ffgl')
    fb.label('ffgl_c')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ffga, ffv), b=b.const('f64', BC_AT_RING), offset='ffgl_y')
    _dist2(fb, b, ffga, gpx, gpy, gpq, gpd)
    fb.op('JSGt', a=gpq, b=b.const('f64', BC_AT_RING * BC_AT_RING), offset='ffgl')
    fb.label('ffgl_y')
    vs_walk(fb, b, cx, fac, t, vsm, ffga, ffv, be)  # a village strike: the pack's longest walk (the arrival sync)
    fb.op('Call1', dst=gpq, fun=pw, arg0=ffga)
    fb.op('Add', dst=ffgk, a=ffgk, b=gpq)
    fb.op('JAlways', offset='ffgl')
    fb.label('ffgld')
    vs_launch(fb, b, cx, helpers, st, t, fac, vsm, ffv, be, ffgk, ffneed, ffgt)  # a village strike: the partners' gathered power counts, ours is posted
    fb.op('JSLt', a=ffgt, b=ffneed, offset='ffg_d')
    fb.op('JSLte', a=ffgk, b=zero, offset='ffg_d')
    b.call('haxe.ds.ObjectMap.set', ffgm, fb.dyn(ffv), fb.dyn(t))
    fb.op('Bool', dst=ffgo, value=True)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'footgo'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', ffv), ('K', ffgk)])
    vs_shift(fb, b, cx, fac, vsm, ffv, be, gpq, ffgo, 'ffg_d', fresh=True, held=vsw_sh)  # ... also the launching member's own
    fb.label('ffg_d')
    vs_wait_check(fb, b, cx, helpers, st, t, fac, vsm, vs2, att, ffv, be, ffgo, vsw_sh, ffgk, ffgt, ffneed, my, mlen, bcmc, 'end')
    # Route to the gathering point's zone before launch, not into the village's zone.
    fgz = fb.reg(cx.t('ent.Zone'))
    fb.op('Null', dst=fgz)
    fb.op('JNull', reg=ffv, offset='ffgz_d')
    fgg = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=fgg, **{'global': cx.global_of('$Game')})
    fgw = b.field(b.field(fgg, 'inst'), 'world')
    fb.op('JNull', reg=fgw, offset='ffgz_d')
    fb.op('Mov', dst=fgz, src=b.call('world.World.getZoneAt', fgw, gpx, gpy))
    fb.label('ffgz_d')
    # the refill gate projects the walk to where the muster sends the army: our capture village (or the partner's foothold we
    # back), else the base. Projected to the base, Harkonnen / Smugglers (a base 700-800 off their land) were refused every pass
    # (`skip refill` 308 / 216, killplan 20261217-151125), so no army was claimed, the pack K never formed and `footcap` on
    # Zay-dak (10 rows, g850-1140) never reached `footgo`: the capture is a short walk off our land, the base is not
    mgt = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=mgt, src=be)
    fb.op('JNotNull', reg=ffv, offset='mgt_f')
    fb.op('JNull', reg=fsv, offset='mgt_d')
    fb.op('Mov', dst=mgt, src=fsv)
    fb.op('JAlways', offset='mgt_d')
    fb.label('mgt_f')
    fb.op('Mov', dst=mgt, src=ffv)
    fb.label('mgt_d')
    # kit wait release (phase.py `kit_gate`, relo / relq): the staging muster holds armies up to this member's share of the go bar
    # (relq, power; the member's array order, stable pass to pass); the rest are not claimed, so vanilla's Annex / raid / discovery /
    # defense picks take them. They are claimed again once the release ends (the next pass without relo), and a free one near the
    # base still counts in M. A capture / foothold-backing muster keeps all its armies. `rhd` = power held, `nrl` = armies freed
    rhd, nrl = fb.reg(cx.t('f64')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rhd, src=zero)
    fb.op('Mov', dst=nrl, src=b.const('i32', 0))
    nsp = fb.reg(cx.t('i32'))  # armies left unclaimed as spare this pass (member.py `spo` / `spq`)
    fb.op('Mov', dst=nsp, src=b.const('i32', 0))
    ngl, ngs = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))  # armies this pass's village gate refused on life / on the walk's supply (`mskip`)
    fb.op('Mov', dst=ngl, src=b.const('i32', 0))
    fb.op('Mov', dst=ngs, src=b.const('i32', 0))
    muwk = fb.reg(cx.t('bool'))  # our capture's go is out (`footgo` within BC_FF_GO_T): its armies already off our land are not refused on the walk's supply
    fb.op('Mov', dst=muwk, src=ffgo)
    fb.op('JNotNull', reg=ffv, offset='muwk_d')
    fb.op('Bool', dst=muwk, value=False)
    fb.label('muwk_d')
    ngm = fb.reg(cx.t('f64'))  # lowest supply among the armies the walk gate refused this pass (`mskip` `sp`)
    fb.op('Mov', dst=ngm, src=b.const('f64', 1 << 30))
    x = _army_loop(fb, b, my, mlen, j, 'mu', 'mud')
    fb.op('JNotNull', reg=b.field(x, 'harvestComponent'), offset='mu')
    # a Cease Fire on the base's zone holds the go (cfhold.py): a protected marcher of this go (`cfm`) is pulled off enemy ground by
    # this pass. Its record is the go's, so its claim renews at the assault's priority (below) and the gates that would leave it
    # standing there (refill, kit release, spare, a stale stamp) do not apply: the walk to staging is the refill
    cfm = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=cfm, value=False)
    fb.op('JFalse', cond=cfh, offset='mcf_d')
    bks.march_member(fb, b, cx, x, 'mcf_y', 'mcf_d', be=be, fac=fac)
    fb.label('mcf_y')
    fb.op('Bool', dst=cfm, value=True)
    fb.label('mcf_d')
    # A fight at our capture suspends commands, not ownership. Only renew an existing
    # campaign member with a live P_RALLY claim. Never recruit by proximity alone.
    fighting = b.call('ent.Entity.isFighting', x)
    fb.op('JFalse', cond=fighting, offset='mu_ready')
    fb.op('JNull', reg=ffv, offset='mu')
    _treason_target(fb, b, cx, fac, ffv, 'mu')  # a village of a faction we are not at war with (a peace landed): the army is not taken, its ArmySiege would be treason
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, ffv), b=b.const('f64', BC_DR_AT), offset='mu')
    owned_member(fb, b, cx, x, ffv, 'mu_att')  # a recorded member of this capture stays, its stamp lapsed or not (capkeep.py)
    _ours_claimed(x, 'mu_att', 'mu')
    fb.label('mu_ready')
    # refill first (user 2026-10-25: Harkonnen turned back with bleeding units; it could have resupplied first): below
    # BC_DEP_SUP supply or BC_DEP_LIFE life it isn't mustered: vanilla resupplies it
    # ... except at our capture (within BC_DR_AT of it): its besiegers stay on it (review 2026-10-25)
    fb.op('JNull', reg=ffv, offset='muw_g')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', x, ffv), b=b.const('f64', BC_DR_AT), offset='muw_ok')
    fb.label('muw_g')
    fb.op('JTrue', cond=cfm, offset='muw_ok')  # held marcher: no refill gate, it walks to staging
    fb.op('JEq', a=mgt, b=be, offset='muw_bs')
    # a village (our capture / the partner's foothold): the army must arrive with the walk paid and BC_VIL_ARR left, not the base
    # fight's BC_DEP_SUP share (the village's occupation range stops the drain; Annex / Pillage then resupply it). Off our land the
    # leg is the route to the village, from our land the village's own distance to our no-drain ground when that is shorter
    muv = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=muv, src=x)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', x), b=_ratio(fb, b, BC_DEP_LIFE), offset='mu_gl')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', x), b=b.const('f64', 0), offset='muw_ok')
    _village_leg(fb, b, cx, helpers, fac, muv, mgt, b.call('ent.Army.get_supply', x), 'mu_gs', walker=muwk)
    fb.op('JAlways', offset='muw_ok')
    fb.label('mu_gl')  # refused on life (counted for the `mskip` row)
    fb.op('Incr', dst=ngl)
    fb.op('JAlways', offset='mu')
    fb.label('mu_gs')  # refused on the walk's supply
    fb.op('Incr', dst=ngs)
    fb.op('JSLte', a=ngm, b=b.call('ent.Army.get_supply', x), offset='mu_gsm')
    fb.op('Mov', dst=ngm, src=b.call('ent.Army.get_supply', x))
    fb.label('mu_gsm')
    fb.op('JAlways', offset='mu')
    fb.label('muw_bs')
    _arrive_gate(fb, b, cx, helpers, x, mgt, 'mu', 'muw_ok', route=True)
    fb.op('Call2', dst=ok, fun=free, arg0=x, arg1=orders)
    fb.op('JTrue', cond=ok, offset='mu_ok')
    # an army the kit wait release freed (stamp within BC_KS_KIT_WAIT s) is taken back once the release is over, out of the Annex /
    # raid / discovery order it took meanwhile (the claim outranks them; the gate above kept the hurt ones): the go needs it
    fb.op('JTrue', cond=relo, offset='mu_nrc')
    fb.op('JSLt', a=ph, b=b.const('i32', 1), offset='mu_nrc')
    murl = _age(fb, b, cx, _global_map(fb, b, cx, bks.REL_ARMY), x, t, 'mu_nrc')
    fb.op('JSGt', a=murl, b=b.const('f64', BC_KS_KIT_WAIT), offset='mu_nrc')
    fb.op('JAlways', offset='mu_ok')
    fb.label('mu_nrc')
    # a member in a live Resupply order refills first: not renewed, its claim lapses and vanilla's Resupply(1, 1)
    # runs to full. Renewing it walked the army off its heal point and `rsguard` turned it around: Smugglers at
    # Hay-ur, 63 stops in 206 s for 9 armies (match 2026-12-15 16:30, wormtest). At our capture (within BC_DR_AT)
    # its besiegers stay, as in the refill gate above
    fb.op('JNull', reg=ffv, offset='mu_rk')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', x, ffv), b=b.const('f64', BC_DR_AT), offset='mu_nrs')
    fb.label('mu_rk')
    muo = fb.reg(cx.t('logic.ai.AIOrder'))
    _order_of(fb, b, cx, fac, x, muo, 'mu_nrs')
    muix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=muix, value=b.field(muo, 'type'))
    fb.op('JNotEq', a=muix, b=b.const('i32', RESUPPLY), offset='mu_nrs')
    murs = _global_map(fb, b, cx, bks.STAY_LOG)  # army -> its last `stay` refill log (one per 30 s)
    mura = _age(fb, b, cx, murs, x, t, 'mu_rsl')
    fb.op('JSLt', a=mura, b=b.const('f64', 30), offset='mu')
    fb.label('mu_rsl')
    b.call('haxe.ds.ObjectMap.set', murs, fb.dyn(x), fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'stay', [('f', fb.get(fac, 'kind')), ('a', x), ('why', 'refill')])
    fb.op('JAlways', offset='mu')
    fb.label('mu_nrs')
    fb.op('JTrue', cond=cfm, offset='mu_ok')  # held marcher: ours whatever its stamp says
    owned_member(fb, b, cx, x, ffv, 'mu_ok')  # ... a recorded member of this capture too (capkeep.py)
    _ours_claimed(x, 'mu_ok', 'mu')
    fb.label('mu_ok')
    fb.op('JFalse', cond=att, offset='mu_att')
    fb.op('JTrue', cond=vsm, offset='mu_att')  # a village strike: the whole stack, the walk's supply gate above limits it
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, ffv), b=b.const('f64', BC_ATT_R), offset='mu')  # far: vanilla's
    fb.op('JSGte', a=ffsp, b=ffcap, offset='mu')  # enough sent: the rest stays vanilla's
    fb.label('mu_att')
    fb.op('JTrue', cond=cfm, offset='mu_nsp')  # held marcher: no kit-wait release, no spare (it would stay on enemy ground)
    fb.op('JFalse', cond=relo, offset='mu_nrel')
    fb.op('JNotNull', reg=ffv, offset='mu_nrel')
    fb.op('JNotNull', reg=fsv, offset='mu_nrel')
    fb.op('JSLt', a=rhd, b=relq, offset='mu_nrel')  # this member's share is not held yet: the army is held
    fb.op('Incr', dst=nrl)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.REL_ARMY), fb.dyn(x), fb.dyn(t))
    fb.op('JAlways', offset='mu')
    fb.label('mu_nrel')
    # spare (member.py `spo` / `spq`, thresholds BC_SPARE_K): no strike is committed, so the muster claims only this member's share
    # of BC_SPARE_K x the go bar; an army beyond it is left unclaimed and stamped for strat's leader-village press (`_launch_ready`
    # reads the stamp); it is claimed again on a later pass when the share is short or a strike commits. A capture / foothold-backing
    # muster keeps every army, as in the kit release
    fb.op('JFalse', cond=spo, offset='mu_nsp')
    fb.op('JNotNull', reg=ffv, offset='mu_nsp')
    fb.op('JNotNull', reg=fsv, offset='mu_nsp')
    fb.op('JSLt', a=rhd, b=spq, offset='mu_nsp')
    fb.op('Incr', dst=nsp)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.SPARE_ARMY), fb.dyn(x), fb.dyn(t))
    fb.op('JAlways', offset='mu')
    fb.label('mu_nsp')
    # a waited Cease Fire on the capture's village (`cfo` 1): the gauge keeps its progress with the CF_KEEP_N nearest armies in range, the rest is
    # left unclaimed and unsent for the block (vanilla's planner: another village, Resupply); the claim loop takes it again once the block lifts
    fb.op('JNotEq', a=cfo, b=b.const('i32', 1), offset='mu_cfk')
    fb.op('JTrue', cond=cfm, offset='mu_cfk')  # a held marcher is the go's
    fb.op('JNull', reg=ffv, offset='mu_cfk')
    cfs = fb.reg(cx.t('bool'))
    fb.op('CallN', dst=cfs, fun=helpers['cfspare'], args=[fac, x, ffv])
    fb.op('JTrue', cond=cfs, offset='mu')
    fb.label('mu_cfk')
    # every free army belongs to the muster (P_RALLY, refreshed each pass: vanilla's siege picks leave it), on its way
    # or already there
    fb.op('JFalse', cond=cfm, offset='mcf_n')
    _claim_member(fb, b, cx, helpers, bcmc, x, t, 'mu', march=(fac, be))  # a held marcher renews at P_RAZE (its claim, not a rally's); a refusal ends its membership
    fb.op('JAlways', offset='mcf_c')
    fb.label('mcf_n')
    _claim_member(fb, b, cx, helpers, bcmc, x, t, 'mu', capture=ffv)
    fb.label('mcf_c')
    muhq = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=muhq, fun=pw, arg0=x)
    fb.op('Add', dst=rhd, a=rhd, b=muhq)
    fb.op('JFalse', cond=att, offset='mu_owned')
    muap = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=muap, fun=pw, arg0=x)
    fb.op('Add', dst=ffsp, a=ffsp, b=muap)
    fb.label('mu_owned')
    fb.op('JTrue', cond=fighting, offset='mu')
    _skip_striking(fb, b, cx, helpers, x, 'mu')  # in an en-route strike (rules/strike.py) or waiting out a worm
    fb.op('JNull', reg=ffv, offset='mu_nff')
    ffxd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ffxd, src=b.call('ent.Entity.getDistTo', x, ffv))
    # not launched yet (above): to the gathering point; there, or already at the village, it waits
    fb.op('JTrue', cond=ffgo, offset='mu_ffl')
    fb.op('JSLte', a=ffxd, b=b.const('f64', BC_AT_RING), offset='mu_ffh')
    _dist2(fb, b, x, gpx, gpy, gpq, gpd)
    fb.op('JSLte', a=gpq, b=b.const('f64', BC_AT_RING * BC_AT_RING), offset='mu_ffh')
    _throttle(fb, b, cx, 'bcmv', x, BC_MOVE_T, 'mu_ffh')
    _route_move(x, None, 'mu_ffgd', 'mu', tzone=fgz, tx=gpx, ty=gpy)
    fb.label('mu_ffgd')
    _move_to(fb, b, cx, x, gpx, gpy, fac)
    fb.label('mu_ffh')
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset='mu')
    fb.label('mu_ffl')
    # launched: siege it from BC_DR_AT (the action walks the army in), else walk there
    fb.op('JSGt', a=ffxd, b=b.const('f64', BC_DR_AT), offset='mu_ffw')
    fb.op('JNull', reg=b.call('ent.Entity.getActionDesc', x), offset='mu_ffi')  # idle: now; busy: every BC_DR_BUSY_T
    _throttle(fb, b, cx, 'bcffb', x, BC_DR_BUSY_T, 'mu')
    fb.label('mu_ffi')
    _throttle(fb, b, cx, 'bcffs', x, BC_DR_T, 'mu')
    ffxe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ffxe, src=x)
    _do_on(fb, b, cx, ffxe, 'ArmySiege', ffv, fac)
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset='mu')
    fb.label('mu_ffw')
    _throttle(fb, b, cx, 'bcmv', x, BC_MOVE_T, 'mu')
    _route_move(x, ffv, 'mu_ffd', 'mu')
    fb.label('mu_ffd')
    _move_to(fb, b, cx, x, b.field(ffv, 'posx'), b.field(ffv, 'posy'), fac)
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset='mu')
    fb.label('mu_nff')
    fb.op('JNull', reg=fsv, offset='mu_st')
    vs_back(fb, b, cx, fac, vsm, x, fsv, n, 'mu')  # a village strike: within BC_DR_AT of the partner's besieged village the army fights its defenders (vstrike.py)
    # backing a partner's foothold siege: walk (around the deep desert) to it
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', x, fsv), b=b.const('f64', BC_AT_RING), offset='mu')
    _throttle(fb, b, cx, 'bcmv', x, BC_MOVE_T, 'mu')
    _route_move(x, fsv, 'mu_fd', 'mu')
    fb.label('mu_fd')
    _move_to(fb, b, cx, x, b.field(fsv, 'posx'), b.field(fsv, 'posy'), fac)
    fb.op('Incr', dst=n)
    _throttle(fb, b, cx, 'bcftl', fac, 30, 'mu')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'foot'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', fsv)])
    fb.op('JAlways', offset='mu')
    fb.label('mu_st')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', x, stg), b=b.const('f64', BC_STAGE_AT), offset='mu')
    _throttle(fb, b, cx, 'bcmv', x, BC_MOVE_T, 'mu')
    # around the deep desert (aimod_route): while the staging zone isn't the next zone on a desert-free zone path,
    # walk to the next zone's centre; vanilla's Patrol path goes straight over it (user 2026-10-24: they just die in
    # the deep desert, not running around it)
    _route_move(x, stg, 'mu_pat', 'mu')
    fb.label('mu_pat')
    # no free cell beside the staging structure for this army (common._slot_test): vanilla cancels its Patrol in
    # Waiting 0.5 s after each issue (Fremen -> Tuo-Al'mah x33, match 2026-12-16 13:16), so the army walks there by a
    # plain move and no order is added
    mns = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=mns, value=False)
    _slot_test(fb, b, cx, b.field(x, 'posx'), b.field(x, 'posy'), stg, mns, b.field(ctrl, 'aiOrders'))
    fb.op('JTrue', cond=mns, offset='mu_mv')
    parr = _new_array(fb, b, cx)
    b.call('hl.types.ArrayObj.push', parr, fb.dyn(x))
    pk = fb.reg(cx.t('logic.ai.AIOrderType'))
    fb.op('MakeEnum', dst=pk, construct=PATROL, args=[stg])
    pnul = []
    for n_ in (6, 7, 8, 9, 10):  # sa, mm, om, data, onComplete
        r_ = fb.reg(at[n_])
        fb.op('Null', dst=r_)
        pnul.append(r_)
    pres = fb.reg(cx.t('logic.ai.AIOrder'))
    fb.op('CallN', dst=pres, fun=helpers.get('addOrder', add.findex.value),
          args=[b.field(ctrl, 'aiOrders'), pk, b.const('i32', 0), parr, stg, fb.string('Move')] + pnul)
    fb.op('JNull', reg=pres, offset='mu')
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset='mu')
    fb.label('mu_mv')
    # one `mudead` row (f, s = the staging structure without a free cell, a = the army walked there) per structure per 30 s
    mdl = _uid('mdl')
    _throttle(fb, b, cx, 'mudead', stg, 30, mdl)
    _log_ev(fb, b, cx, helpers, 'mudead', [('f', fb.get(fac, 'kind')), ('s', stg), ('a', x)])
    fb.label(mdl)
    _move_to(fb, b, cx, x, b.field(stg, 'posx'), b.field(stg, 'posy'), fac)
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset='mu')
    fb.label('mud')
    vs_held(fb, b, cx, fac, vsm, ffv, fsv, be, ffgo, t, my, mlen, pw)  # a village strike: separate arrived (`VS_ARR`) and dispatched (`VS_SENT`) posts
    # `mskip`: the claim loop's village gate refused armies of a capture / foothold backing (`gl` on life, `gs` on the walk's supply, `n` sent
    # this pass), once per 30 s: a pack that formed (`footgo`) with no army walking names its gate here
    fb.op('JSGt', a=ngl, b=b.const('i32', 0), offset='mu_sk')
    fb.op('JSLte', a=ngs, b=b.const('i32', 0), offset='mu_nsk')
    fb.label('mu_sk')
    _throttle(fb, b, cx, 'bcmsk', fac, 30, 'mu_nsk')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'mskip'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', mgt),
                                          ('gl', fb.dyn(ngl)), ('gs', fb.dyn(ngs)), ('sp', ngm), ('n', fb.dyn(n))])
    fb.label('mu_nsk')
    fb.op('JSLte', a=nrl, b=b.const('i32', 0), offset='mu_nrl')
    _throttle(fb, b, cx, 'bcrel', fac, 30, 'mu_nrl')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'release'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('rq', relq), ('rh', rhd), ('nf', fb.dyn(nrl)), ('n', fb.dyn(n))])
    fb.label('mu_nrl')
    fb.op('JSLte', a=nsp, b=b.const('i32', 0), offset='mu_nsl')
    _throttle(fb, b, cx, 'bcspr', fac, 30, 'mu_nsl')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'spare'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('rq', spq), ('rh', rhd), ('nf', fb.dyn(nsp)), ('n', fb.dyn(n))])
    fb.label('mu_nsl')
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset='end')
    _throttle(fb, b, cx, 'bcmu', fac, 30, 'end')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'muster'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('s', stg),
                                          ('n', fb.dyn(n)), ('ph', fb.dyn(ph))])
    fb.op('JAlways', offset='end')
    # go: once per go time, our armies near the base launch the assault together
    _give(c, gpq=gpq, gpx=gpx, gpy=gpy)
