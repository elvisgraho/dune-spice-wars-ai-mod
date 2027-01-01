"""Press readiness helpers shared by strat.py (press pick / keep) and raid.py (leader-village raids): which armies the base
campaign holds, an army's reach to a press village, and whether an army may launch (campaign hold, spare / release stamps,
supply budget). Split out of strat.py (rule size limit)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target, _claimed
from rules import bkstate as bks
from rules.bkcamp.shared import _arrive_gate
from rules.stratframe import emit_is_vtarget
from rules.vheg import HEG_EMERG_ETA, vic_emerg_tier
from rules.warready import emit_war_released

STRAT_HEG_PRX1 = 0.85     # strat bkp prx cap in Hegemony Emergency Tier 1 / disrupt (down from BK_PRESS 1.2)
STRAT_HEG_PRX2 = 0.50     # ... Tier 2 (Desperate): lets undefended border villages press even with leader blob 600-800u away
STRAT_HEG_FAR1 = 0.60     # strat bkp RAID_OWNED_FAR in Hegemony Emergency Tier 1 / disrupt (down from 0.75)
STRAT_HEG_FAR2 = 0.45     # ... Tier 2 (Desperate)
RAID_HEG_FC1 = 0.85       # raidlaunch Liberate (rlead && vlib) local gate in Hegemony Emergency Tier 1 / disrupt (down from 1.2)
RAID_HEG_FC2 = 0.65       # ... Tier 2 (Desperate)
RAID_HEG_FAR1 = 0.55      # raidlaunch Liberate far candidate filter in Tier 1 / disrupt (down from 0.75)
RAID_HEG_FAR2 = 0.40      # ... Tier 2 (Desperate)
RAID_HEG_FC_MIN1 = 0.75   # raidlaunch final forecast gate in Tier 1 / disrupt (strictly > raid.py ABORT 0.70 to avoid 1s Waiting cancel)
RAID_HEG_FC_MIN2 = 0.72   # ... Tier 2 (Desperate; strictly > ABORT 0.70)


def _np_released(fb, b, cx, fac, bkt, yes):
    """Jump to `yes` when fac is at peace with its target `bkt` (Faction register, from `_bk_target`) and the shared war
    readiness estimate (`rules/warready.py`) reports either a known wait longer than `BC_NP_BACK` (grace, pair wake, timed
    hold, or concurrent Influence funding delay) or an indefinite `WR_FORBIDDEN` block (standing prohibition, nonpositive
    income with deficit, or units in enemy territory). Else (at war, ready / within `BC_NP_BACK` recall window, or
    `WR_UNKNOWN` missing data where we retain a short safety margin) fall through. One reading for `_emit_npstage`,
    `_camp_live` and raid's race skip (killplan 070433: Smugglers skipped every neutral village `rcamp` / `race` for 300 g
    forced peace; `090834`: Corrino held armies 440 s waiting on an unaffordable war after grace ended)."""
    u = _uid('npr')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), fac, bkt), offset=u + 'w')
    emit_war_released(fb, b, cx, fac, bkt, BC_NP_BACK, yes)
    fb.label(u + 'w')


def _camp_live(fb, b, cx, fac, bkt, no, base, *, check_np=True):
    """Fall through when fac's base-kill campaign against leader `bkt` (Faction register, from `_bk_target`) is live and past
    attrition: fac is a member (level >= 2), a member ran the campaign within BK_LIVE_T (map `bcseen`: the phase map keeps a
    stale phase) and the bound base is in muster, go or regroup (phase != 0). `base` (Entity register) = that base. Else jump to
    `no` with `base` unspecified. `check_np=False` skips the `_np_released` check when the caller already ran it."""
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset=no)
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JSLt', a=li, b=b.const('i32', 2), offset=no)
    if check_np:
        _np_released(fb, b, cx, fac, bkt, no)
    cb = bks.camp_base(fb, b, cx, fac, bkt, no)
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cb))
    fb.op('JNull', reg=pv, offset=no)
    ph = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ph, src=pv)
    fb.op('JEq', a=ph, b=b.const('i32', 0), offset=no)
    age = _age(fb, b, cx, _global_map(fb, b, cx, bks.SEEN), cb, b.field(_state(fb, b, cx), 'time'), no)
    fb.op('JSGt', a=age, b=b.const('f64', BK_LIVE_T), offset=no)
    fb.op('Mov', dst=base, src=cb)


def _camp_holds(fb, b, cx, fac, ve, held, base):
    """held (bool register) = True when the base-kill campaign is past attrition (`_camp_live`) and village ve is the leader's
    or a neutral one: the campaign counts and claims the armies its arrival gate (bkcamp `_arrive_gate`) admits; every other
    army of the member is free (`_launch_ready`: a siege / pillage takes only an army the gate refuses, or a spare one; the
    keep `camp` drop releases a walking press that holds an admitted one). A neutral village (a Pillage of the leader's
    forecast capture, rules/capcontest.py) is the base campaign's cost like the leader's village: killplan 20261218-000633
    Smugglers pulled 12 armies to Aldalus in go / muster. `base` (Entity register) = the campaign's base. Attrition (phase 0)
    and a faction outside the campaign leave all armies to the press."""
    u = _uid('cph')
    fb.op('Bool', dst=held, value=False)
    fb.op('Null', dst=base)
    bkt = _bk_target(fb, b, cx, fac, u + 'n')
    vo = b.call('ent.Entity.get_owner', ve)
    fb.op('JNull', reg=vo, offset=u + 'o')
    fb.op('JNotEq', a=vo, b=bkt, offset=u + 'n')
    fb.label(u + 'o')
    _camp_live(fb, b, cx, fac, bkt, u + 'n', base)
    # If our faction has a fresh PM_POST == 0 for `base` (`gofoot`: zero reachable power to the leader's base),
    # do not hold armies out of leader-village pressure (foothold captures claim their own armies via `CLAIMED`/`tkp`).
    pm_q = fb.reg(cx.t('f64'))
    bks.power_post(fb, b, fb.dyn(fac), fb.dyn(base), _global_map(fb, b, cx, bks.P_POST_B),
                   _global_map(fb, b, cx, bks.P_POST_T), b.field(_state(fb, b, cx), 'time'), BK_LIVE_T, pm_q, u + 'h')
    pm_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PM_POST), fb.dyn(fac))
    fb.op('JNull', reg=pm_v, offset=u + 'h')
    fb.op('SafeCast', dst=pm_q, src=pm_v)
    fb.op('JSLte', a=pm_q, b=b.const('f64', 0), offset=u + 'n')
    fb.label(u + 'h')
    fb.op('Bool', dst=held, value=True)
    fb.label(u + 'n')


def _press_reach(fb, b, cx, fac, ve, prr, fc=False):
    """prr = how far from village ve a spare army may stand and still count for the press: PRESS_R, BK_PRESS_R for
    the base-kill leader's village, BK_ATT_PRESS_R while the campaign's bound base is in attrition (phase 0: its
    reachable power Pm is under the muster entry bar, so the base is out of reach and the leader's villages are the
    denial; the walk is still bounded by `_launch_ready`'s supply budget). Muster and later phases (the armies are the
    campaign's claims) read BK_PRESS_R again. The pick, the keep and raid's launch use this one reach. `fc`: ve is a NEUTRAL village
    among the leader's counted forecast captures (capcontest `_forecast_capture`), reached as if it were the leader's own village
    (killplan 20261218-071904: Yanit, 447 from Arrakeen, the leader's last +800, stood 500-800 from every member's army, RAID_R 400)."""
    u = _uid('prr')
    fb.op('Mov', dst=prr, src=b.const('f64', PRESS_R))
    if fc:
        bkt = _bk_target(fb, b, cx, fac, u + 'nb')
    else:
        emit_is_vtarget(fb, b, cx, fac, b.call('ent.Entity.get_owner', ve), no=u + 'nb')
        bkt = _bk_target(fb, b, cx, fac, u + 'att')
    fb.op('Mov', dst=prr, src=b.const('f64', BK_PRESS_R))
    cb = bks.camp_base(fb, b, cx, fac, bkt, u + 'nb')
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cb))
    fb.op('JNull', reg=pv, offset=u + 'att')  # no phase yet: attrition
    ph = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ph, src=pv)
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset=u + 'nb')
    fb.label(u + 'att')
    fb.op('Mov', dst=prr, src=b.const('f64', BK_ATT_PRESS_R))
    fb.label(u + 'nb')


def _owned_raidsup(fb, b, cx, helpers, y, cho, tdy, sd, ve, ok, long_occ=None):
    """Supply budget for an enemy-owned village `ve`, separating short border raids (2-day Pillage / pre-valuation
    feasibility in `strat.py`) from 6-day occupations (`long_occ` True in `raidlaunch.py` for Liberate):
    - Engine path check: `helpers['vsupd'](cho, y, ve)` (`rsw = 1` on fail; models real PathGrid cost, worm rides, and
      `sdrop-trip`'s near/far free-drop lift, while populating `vsq`/`vsk` for `pressdiag.py`).
    - Outbound walk: `tdy` less worm ride leg at `SUP_U` (0.35/u, already 1.25x raw `SUP_WALK` 0.28/u) rather than
      double-stacked `RAID_WALK_U` (0.70/u).
    - Arrival fight reserve (`rsw = 2`): `supply - SUP_U * dto >= RAID_ARRIVE` (50; `SUP_RESERVE` with free Supply Drop).
    - Free Supply Drop adds `SD_REFILL` (capped at `maxSupply`); no `OCC_REFILL` credited for owned targets (safe even if
      defenders interrupt before completion); level-1 disrupt one-way waiver preserved.
    - Return to safe ground (`rsw = 3`):
      - short raid (`long_occ` None/False): `SUP_U * sd + SUP_RESERVE` (0.35 * (dto + sd) + 16.67; border villages 150-216
        need 122-168 vs old 227-319, while deep 444-unit targets still need 328 / drop or ride).
      - long 6-day occupation (`long_occ` True, Liberate): `RAID_WALK_U * sd + 2 * SUP_RESERVE` (keeps arrival clear of
        `raid.py`'s `starve` abort line `0.70 * sd + 50` while cutting ~55-60 supply off the old double-0.70 budget).
    Writes `rswhy[y]` (0 ok, 1 path, 2 arrive, 3 return) so `pressdiag.py` classifies any remaining failures cleanly."""
    u = _uid('ors')
    f64, i32 = cx.t('f64'), cx.t('i32')
    rsw = fb.reg(i32)
    fb.op('Mov', dst=rsw, src=b.const('i32', 0))
    fb.op('Bool', dst=ok, value=True)
    ms = b.call('ent.Army.get_maxSupply', y)
    fb.op('JSLte', a=ms, b=b.const('f64', 0), offset=u + 'end')
    fb.op('Bool', dst=ok, value=False)

    # 1. Vanilla engine path check (`vsupd`: real PathGrid + worm ride + `sdrop-trip` free-drop lift)
    fb.op('Mov', dst=rsw, src=b.const('i32', 1))
    vok = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=vok, fun=helpers['vsupd'], arg0=cho, arg1=y, arg2=ve)
    fb.op('JFalse', cond=vok, offset=u + 'end')

    # Outbound walk leg less any available worm ride
    dto = fb.reg(f64)
    fb.op('Mov', dst=dto, src=tdy)
    tnow = fb.reg(f64)
    fb.op('Mov', dst=tnow, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('JNull', reg=cho, offset=u + 'nr')
    _ride_leg(fb, b, cx, cho, tnow, dto, s=ve)
    fb.label(u + 'nr')

    # Free Supply Drop check (non-mech + fresh `sdfree`)
    sdok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sdok, value=False)
    arr_need = fb.reg(f64)
    fb.op('Mov', dst=arr_need, src=_ratio(fb, b, RAID_ARRIVE))
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', y), offset=u + 'sdn')
    fb.op('JNull', reg=cho, offset=u + 'sdn')
    seen = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DROP_FREE), fb.dyn(cho))
    fb.op('JNull', reg=seen, offset=u + 'sdn')
    ts = fb.reg(f64)
    fb.op('SafeCast', dst=ts, src=seen)
    fb.op('Sub', dst=ts, a=tnow, b=ts)
    fb.op('JSGt', a=ts, b=b.const('f64', SD_FRESH), offset=u + 'sdn')
    fb.op('Mov', dst=arr_need, src=_ratio(fb, b, SUP_RESERVE))
    fb.op('Bool', dst=sdok, value=True)
    fb.label(u + 'sdn')

    # One-way strike waiver on the #1 leader's own village (`sdo == _bk_target(cho)`): level-1 `disrupt`,
    # level-2 `mode: press` (`PRESS_CUT`), or `gofoot` (`PM_POST <= 0`). Evaluated before arrival reserve so
    # one-way `disrupt` strikes use `SUP_RESERVE` (~10s) instead of `RAID_ARRIVE` (50 / 30s) and skip return leg.
    ow_waive = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ow_waive, value=False)
    sdo = b.call('ent.Entity.get_owner', ve)
    fb.op('JNull', reg=sdo, offset=u + 'owno')
    fb.op('JNull', reg=cho, offset=u + 'owno')
    owl = _bk_target(fb, b, cx, cho, u + 'owno')
    fb.op('JNotEq', a=sdo, b=owl, offset=u + 'owno')
    owv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(cho))
    fb.op('JNull', reg=owv, offset=u + 'owno')
    owi = fb.reg(i32)
    fb.op('SafeCast', dst=owi, src=owv)
    fb.op('JSLte', a=owi, b=b.const('i32', 1), offset=u + 'owset')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PRESS_CUT), fb.dyn(cho)), offset=u + 'owset')
    ow_pm = fb.reg(f64)
    ow_t = _age(fb, b, cx, _global_map(fb, b, cx, bks.P_POST_T), cho, tnow, u + 'owno')
    fb.op('JSGt', a=ow_t, b=b.const('f64', BK_LIVE_T), offset=u + 'owno')
    ow_pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PM_POST), fb.dyn(cho))
    fb.op('JNull', reg=ow_pv, offset=u + 'owno')
    fb.op('SafeCast', dst=ow_pm, src=ow_pv)
    fb.op('JSGt', a=ow_pm, b=b.const('f64', 0), offset=u + 'owno')
    fb.label(u + 'owset')
    fb.op('Bool', dst=ow_waive, value=True)
    fb.op('Mov', dst=arr_need, src=_ratio(fb, b, SUP_RESERVE))
    fb.label(u + 'owno')

    # 2. Arrival fight reserve (outbound priced at SUP_U = 0.35/u)
    q, arrive = fb.reg(f64), fb.reg(f64)
    fb.op('Mul', dst=q, a=dto, b=_ratio(fb, b, SUP_U))
    fb.op('Sub', dst=arrive, a=b.call('ent.Army.get_supply', y), b=q)
    fb.op('Mov', dst=rsw, src=b.const('i32', 2))
    fb.op('JSLt', a=arrive, b=arr_need, offset=u + 'end')

    # Supply Drop refill on target (capped at maxSupply; no OCC_REFILL credited for owned targets)
    fb.op('JFalse', cond=sdok, offset=u + 'sdnr')
    fb.op('Add', dst=arrive, a=arrive, b=b.const('f64', SD_REFILL))
    fb.op('JSLte', a=arrive, b=ms, offset=u + 'sdnr')
    fb.op('Mov', dst=arrive, src=ms)
    fb.label(u + 'sdnr')

    # One-way waiver skips Step 3 (return leg)
    fb.op('JFalse', cond=ow_waive, offset=u + 'ret')
    fb.op('Mov', dst=rsw, src=b.const('i32', 0))
    fb.op('Bool', dst=ok, value=True)
    fb.op('JAlways', offset=u + 'end')
    fb.label(u + 'ret')

    # 3. Return trip to safe ground
    ret_u, ret_res, need = fb.reg(f64), fb.reg(f64), fb.reg(f64)
    fb.op('Mov', dst=ret_u, src=_ratio(fb, b, SUP_U))
    fb.op('Mov', dst=ret_res, src=_ratio(fb, b, SUP_RESERVE))
    if long_occ is not None:
        fb.op('JFalse', cond=long_occ, offset=u + 'shrt')
        fb.op('Mov', dst=ret_u, src=_ratio(fb, b, RAID_WALK_U))
        fb.op('Mov', dst=ret_res, src=_ratio(fb, b, SUP_RESERVE * 2))
        fb.label(u + 'shrt')
    fb.op('Mul', dst=need, a=sd, b=ret_u)
    fb.op('Add', dst=need, a=need, b=ret_res)
    fb.op('Mov', dst=rsw, src=b.const('i32', 3))
    fb.op('JSLt', a=arrive, b=need, offset=u + 'end')
    fb.op('Mov', dst=rsw, src=b.const('i32', 0))
    fb.op('Bool', dst=ok, value=True)
    fb.label(u + 'end')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rswhy'), fb.dyn(y), fb.dyn(rsw))


def _launch_ready(fb, b, cx, helpers, y, ve, sd, orders, raidable, skip, sup_skip=None, hold_skip=None, long_occ=None, mfree=None):
    """Jump to `skip` unless army y is one a siege launch on village ve can take: not fighting, raidable (no order of
    another kind) and within the supply budget of the walk (neutral targets: aimod_raidsup; owned targets: `_owned_raidsup`
    with `long_occ` separating 2-day Pillage / pre-valuation short raids from 6-day Liberate; sd = our land's distance to
    ve). One test for the press pick, the keep (`_press_force`) and raid's count and selection (rules/raid.py). `sup_skip`:
    where an army that fails only the supply budget goes (the `bkpress` diagnostic counts those apart), else `skip`;
    `hold_skip`: likewise for an army the live campaign holds (admitted by its gate and not spare)."""
    u = _uid('lrd')
    ok = fb.reg(cx.t('bool'))
    # a live campaign past attrition keeps every army its arrival gate admits (the muster counts and claims it): only an army the
    # gate refuses (below BC_DEP_LIFE, or cannot arrive at the ring with enough supply) may take a leader village
    chd = fb.reg(cx.t('bool'))
    chb = fb.reg(cx.t('ent.Entity'))
    cho = fb.reg(cx.t('ent.Faction'))
    fb.op('Mov', dst=cho, src=b.call('ent.Entity.get_owner', y))
    _camp_holds(fb, b, cx, cho, ve, chd, chb)
    fb.op('JFalse', cond=chd, offset=u + 'nh')
    # a `press` response (the base kill cannot end the win in time) frees what the go has not sent to the ring once its own due passed
    # (bkstate `press_late`: the same test as the keep's `camp` drop and the dispatch's take, so the press is not taken back)
    bks.press_late(fb, b, cx, cho, chb, y, u + 'npl')
    fb.op('JAlways', offset=u + 'nh')
    fb.label(u + 'npl')
    # an army the campaign left unclaimed as spare (member.py quota `spo` / `spq`: beyond this member's share of BC_SPARE_K x the go
    # bar, no strike committed) or the kit wait release freed (muster.py) is free for the leader's villages while its stamp is fresh
    tnow = b.field(_state(fb, b, cx), 'time')
    spa = _age(fb, b, cx, _global_map(fb, b, cx, bks.SPARE_ARMY), y, tnow, u + 'ns')
    fb.op('JSLte', a=spa, b=b.const('f64', SPARE_FRESH), offset=u + 'sf')
    fb.label(u + 'ns')
    rla = _age(fb, b, cx, _global_map(fb, b, cx, bks.REL_ARMY), y, tnow, u + 'nr')
    fb.op('JSLte', a=rla, b=b.const('f64', SPARE_FRESH), offset=u + 'sf')
    fb.label(u + 'nr')
    fb.op('JAlways', offset=u + 'sg')
    # a fresh stamp frees the army only while the go is not on: a stamp left from muster / regroup must not let a press take a go army
    fb.label(u + 'sf')
    spp = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(chb))
    fb.op('JNull', reg=spp, offset=u + 'nh')
    spi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=spi, src=spp)
    fb.op('JNotEq', a=spi, b=b.const('i32', 2), offset=u + 'nh')
    fb.label(u + 'sg')
    _arrive_gate(fb, b, cx, helpers, y, chb, u + 'nh', u + 'ag')
    fb.op('JAlways', offset=hold_skip or skip)
    fb.label(u + 'nh')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', y), offset=skip)
    fb.op('Call2', dst=ok, fun=raidable, arg0=y, arg1=orders)
    if mfree is not None:
        fb.op('JTrue', cond=ok, offset=u + 'rdok')
        fb.op('JNull', reg=b.call('ent.Entity.get_owner', ve), offset=skip)
        fb.op('Call4', dst=ok, fun=mfree, arg0=y, arg1=cho, arg2=orders, arg3=ve)
        fb.op('JFalse', cond=ok, offset=skip)
        fb.label(u + 'rdok')
    else:
        fb.op('JFalse', cond=ok, offset=skip)
    tdy = fb.reg(cx.t('f64'))  # the walk's supply distance: deep desert at its real drain (rules/travel.py)
    fb.op('Call2', dst=tdy, fun=helpers['trip'], arg0=y, arg1=ve)
    # only the leg off our land drains (GENERAL.md; vsup.py prices the engine's check the same way): an army standing inside
    # our land pays the army's distance to our land + the village's (sd), not the straight line through our own ground.
    # Killplan 070433: Harkonnen's 12 armies sat 235-288 from Zay-dak, 146 off our land, and every `refuse ready` read ns = nr
    # because the whole straight line was priced at 0.7 per unit against max supply ~100-130
    stt, lgl = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    ye = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ye, src=y)
    fb.op('Mov', dst=stt, src=b.call('ent.Entity.getDistTo', ye, ve))
    fb.op('JSLte', a=stt, b=b.const('f64', 1), offset=u + 'nl')
    fb.op('Call2', dst=lgl, fun=helpers['land'], arg0=cho, arg1=ye)
    fb.op('Add', dst=lgl, a=lgl, b=sd)
    fb.op('JSGte', a=lgl, b=stt, offset=u + 'nl')
    fb.op('Mul', dst=tdy, a=tdy, b=lgl)
    fb.op('SDiv', dst=tdy, a=tdy, b=stt)
    fb.label(u + 'nl')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', ve), offset=u + 'own')
    rdo = fb.reg(cx.t('bool'))  # neutral village: keep aimod_raidsup unchanged (ride=False)
    fb.op('Bool', dst=rdo, value=False)
    fb.op('CallN', dst=ok, fun=helpers['raidsup'], args=[y, tdy, sd, rdo, ve])
    fb.op('JAlways', offset=u + 'supd')
    fb.label(u + 'own')
    _owned_raidsup(fb, b, cx, helpers, y, cho, tdy, sd, ve, ok, long_occ=long_occ)
    fb.label(u + 'supd')
    fb.op('JFalse', cond=ok, offset=sup_skip or skip)


def _army_ready(fb, b, cx, helpers, y, ve, sd, orders, raidable, skip, sup_skip=None, hold_skip=None, mfree=None):
    """The press's test for a spare army (pick and keep): short-raid feasibility (`_launch_ready`, `long_occ=None`) so
    exposed enemy border villages reach `pressmode` and `oppcost` before valuation."""
    _launch_ready(fb, b, cx, helpers, y, ve, sd, orders, raidable, skip, sup_skip, hold_skip, mfree=mfree)


def build_raid_why(cx, pw):
    """aimod_raidwhy(y, orders, rec, dy, ly) -> String: first real failing gate of `_launch_ready` / `raidable` for
    army `y` in priority order: 'fight', 'ctrl', 'worm', 'life', 'zpw', 'claim', 'busy', 'rec', or '-'."""
    fb = FB(cx, [cx.t('ent.Army'), cx.t('hl.types.ArrayObj'), cx.t('bool'), cx.t('f64'), cx.t('f64')], cx.t('String'))
    b = B(fb)
    res = fb.reg(cx.t('String'))
    fb.op('Mov', dst=res, src=fb.string('-'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', 0), offset='r_fight')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', 0), offset='r_ctrl')
    tnow = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=tnow, src=b.field(_state(fb, b, cx), 'time'))
    wf = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfled'), fb.dyn(0))
    fb.op('JNull', reg=wf, offset='wf_ok')
    wft = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=wft, src=wf)
    fb.op('Sub', dst=wft, a=tnow, b=wft)
    fb.op('JSLt', a=wft, b=b.const('f64', WORM_HOLD), offset='r_worm')
    fb.label('wf_ok')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', 0), b=_ratio(fb, b, RAID_LIFE), offset='r_life')
    p = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=p, fun=pw, arg0=0)
    fb.op('JSLte', a=p, b=b.const('f64', 0), offset='r_zpw')
    _claimed(fb, b, cx, 0, b.const('f64', FREE_P), tnow, 'r_claim', 'clfree')
    fb.label('clfree')
    fb.op('JNull', reg=1, offset='rec_chk')
    n = b.field(1, 'length')
    i = fb.reg(cx.t('i32'))
    idx = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    patrol = b.const('i32', PATROL)
    resupply = b.const('i32', RESUPPLY)
    me = fb.dyn(0)
    b.loop_head('ord')
    fb.op('JSGte', a=i, b=n, offset='rec_chk')
    oo = b.cast(b.call('hl.types.ArrayObj.getDyn', 1, i), 'logic.ai.AIOrder')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=oo, offset='ord')
    fb.op('EnumIndex', dst=idx, value=b.field(oo, 'type'))
    fb.op('JEq', a=idx, b=patrol, offset='ord')
    fb.op('JEq', a=idx, b=resupply, offset='ord')
    units = b.field(oo, 'units')
    fb.op('JNull', reg=units, offset='ord')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', units, me), offset='r_busy')
    fb.op('JAlways', offset='ord')
    fb.label('rec_chk')
    fb.op('JFalse', cond=2, offset='end')
    fb.op('JSGt', a=3, b=4, offset='r_rec')
    fb.op('JAlways', offset='end')
    for lbl, name in (('r_fight', 'fight'), ('r_ctrl', 'ctrl'), ('r_worm', 'worm'), ('r_life', 'life'),
                      ('r_zpw', 'zpw'), ('r_claim', 'claim'), ('r_busy', 'busy'), ('r_rec', 'rec')):
        fb.label(lbl)
        fb.op('Mov', dst=res, src=fb.string(name))
        fb.op('JAlways', offset='end')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def _disrupt_tier_bump(fb, b, cx, fac, tgt, tier):
    """When `tier <= 0`, bump `tier` to 1 if `fac` is in non-voluntary level-1 `disrupt` targeting `tgt` (`V_TGT`)."""
    u = _uid('dtb')
    fb.op('JSGt', a=tier, b=b.const('i32', 0), offset=u + 'd')
    fb.op('JNull', reg=tgt, offset=u + 'd')
    bkt = _bk_target(fb, b, cx, fac, u + 'd')
    fb.op('JNotEq', a=tgt, b=bkt, offset=u + 'd')
    bks.plan_voluntary(fb, b, cx, fac, u + 'nv')
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'nv')
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset=u + 'd')
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JNotEq', a=li, b=b.const('i32', 1), offset=u + 'd')
    fb.op('Mov', dst=tier, src=b.const('i32', 1))
    fb.label(u + 'd')


def _vs_has_pack(fb, b, cx, fac, t, yes):
    """Jump to `yes` iff `fac` has a fresh (`0 <= age <= VS_FRESH`) positive `VS_GATH`, `VS_SENT`, or `VS_ARR` post."""
    from rules.bkcamp.vstrike import VS_FRESH

    u = _uid('vhp')
    f0, f_fresh = b.const('f64', 0), b.const('f64', VS_FRESH)
    val = fb.reg(cx.t('f64'))
    for idx, kind in enumerate((bks.VS_GATH, bks.VS_SENT, bks.VS_ARR)):
        nx = f'{u}n{idx}'
        mv, _, mvt = (_global_map(fb, b, cx, n) for n in kind)
        vv = b.call('haxe.ds.ObjectMap.get', mv, fb.dyn(fac))
        fb.op('JNull', reg=vv, offset=nx)
        fb.op('SafeCast', dst=val, src=vv)
        fb.op('JSLte', a=val, b=f0, offset=nx)
        age = _age(fb, b, cx, mvt, fac, t, nx)
        fb.op('JSLt', a=age, b=f0, offset=nx)
        fb.op('JSLte', a=age, b=f_fresh, offset=yes)
        fb.label(nx)


def emit_vs_yield_active(fb, b, cx, fac, t, vo, ve, skip, hold=None, why=None, own=None, their=None, gate=None):
    """Yield to `vstrike` (`vs_yield`) only while `fac` actually has a fresh gathered/sent/arrived strike pack on `V`;
    when `footx` is stalling with 0 packed armies, leave other reachable leader villages open to `strat` and `raid`."""
    from rules.bkcamp.vstrike import vs_yield

    u = _uid('vya')
    _vs_has_pack(fb, b, cx, fac, t, u + 'go')
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'go')
    vs_yield(fb, b, cx, fac, t, vo, ve, skip, hold=hold, why=why, own=own, their=their, gate=gate)
    fb.label(u + 'd')


def emit_disrupt_foot_ok(fb, b, cx, fac, t, vo, ve, ok_lbl):
    """In `raidlaunch.py`'s `FOOT_CAND` skip: never block an enemy #1-leader village during non-voluntary level-1
    `disrupt` when `fac` has no live `vstrike` pack (`VS_GATH`/`VS_SENT`/`VS_ARR`); neutral footholds stay untouched."""
    u = _uid('dfo')
    fb.op('JNull', reg=vo, offset=u + 'd')
    bkt = _bk_target(fb, b, cx, fac, u + 'd')
    fb.op('JNotEq', a=vo, b=bkt, offset=u + 'd')
    bks.plan_voluntary(fb, b, cx, fac, u + 'nv')
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'nv')
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset=u + 'd')
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JNotEq', a=li, b=b.const('i32', 1), offset=u + 'd')
    _vs_has_pack(fb, b, cx, fac, t, u + 'd')
    fb.op('JAlways', offset=ok_lbl)
    fb.label(u + 'd')


def emit_disrupt_lib_cands(fb, b, cx, helpers, fac, cands, vn):
    """During non-voluntary level-1 `disrupt`, append tick-cached `liblist(fac)` villages owned by `V_TGT` not already
    in `cands`, and refresh `vn = cands.length` (entries past `pillage_n` stay Liberate-only with no Pillage fallback)."""
    u = _uid('dlc')
    bkt = _bk_target(fb, b, cx, fac, u + 'd')
    bks.plan_voluntary(fb, b, cx, fac, u + 'nv')
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'nv')
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset=u + 'd')
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JNotEq', a=li, b=b.const('i32', 1), offset=u + 'd')
    listed = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Call1', dst=listed, fun=helpers['liblist'], arg0=fac)
    fb.op('JNull', reg=listed, offset=u + 'd')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=i, b=b.field(listed, 'length'), offset=u + 'x')
    v = b.call('hl.types.ArrayObj.getDyn', listed, i)
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=v, offset=u + 'l')
    ve_ = b.as_a(v, 'ent.Entity', u + 'l')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve_), b=bkt, offset=u + 'l')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', cands, v), offset=u + 'l')
    b.call('hl.types.ArrayObj.push', cands, v)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'x')
    fb.op('Mov', dst=vn, src=b.field(cands, 'length'))
    fb.label(u + 'd')


def emit_raid_press_reach(fb, b, cx, fac, ve, pref, rlead, rr):
    """Apply `_press_reach` in `raidlaunch.py` for both explicitly pressed targets (`pref`) and leader targets (`rlead`)."""
    u = _uid('rpr')
    fb.op('JTrue', cond=pref, offset=u + 'go')
    fb.op('JFalse', cond=rlead, offset=u + 'd')
    fb.label(u + 'go')
    _press_reach(fb, b, cx, fac, ve, rr)
    fb.label(u + 'd')


def emit_strat_emerg_caps(fb, b, cx, st, fac, vo, prx_cap, rfar, *, helpers=None):
    """Lower `strat.py` `bkp` `prx_cap` (`BK_PRESS` -> 0.85 / 0.50) and `rfar` (`RAID_OWNED_FAR` -> 0.60 / 0.45)
    when leader `vo` is in Victory Emergency Tier 1 / Tier 2 (or non-voluntary level-1 `disrupt`)."""
    u = _uid('she')
    tier = fb.reg(cx.t('i32'))
    vic_emerg_tier(fb, cx, helpers, st, fac, vo, tier)
    _disrupt_tier_bump(fb, b, cx, fac, vo, tier)
    fb.op('JSLte', a=tier, b=b.const('i32', 0), offset=u + 'd')
    fb.op('Mov', dst=prx_cap, src=_ratio(fb, b, STRAT_HEG_PRX1))
    fb.op('Mov', dst=rfar, src=_ratio(fb, b, STRAT_HEG_FAR1))
    fb.op('JSLt', a=tier, b=b.const('i32', 2), offset=u + 'd')
    fb.op('Mov', dst=prx_cap, src=_ratio(fb, b, STRAT_HEG_PRX2))
    fb.op('Mov', dst=rfar, src=_ratio(fb, b, STRAT_HEG_FAR2))
    fb.label(u + 'd')


def emit_raid_heg_gates(fb, b, cx, st, fac, vo, rlead, vlib, rec, gate, lgate, fq, *, helpers=None):
    """Set `raidlaunch.py` per-candidate local bar `lgate` (`gate` -> min(gate, 0.85/0.65)) and far bar `fq`
    (`RAID_FAR` neutral / `RAID_OWNED_FAR` owned -> 0.55/0.40) for leader Liberate (`rlead && vlib && !rec`) in
    Victory Emergency Tier 1 / Tier 2 (or non-voluntary level-1 `disrupt`)."""
    u = _uid('rhg')
    fb.op('Mov', dst=lgate, src=gate)
    fb.op('Mov', dst=fq, src=_ratio(fb, b, RAID_FAR))
    fb.op('JNull', reg=vo, offset=u + 'd')
    fb.op('Mov', dst=fq, src=_ratio(fb, b, RAID_OWNED_FAR))
    fb.op('JFalse', cond=rlead, offset=u + 'd')
    fb.op('JFalse', cond=vlib, offset=u + 'd')
    fb.op('JTrue', cond=rec, offset=u + 'd')
    tier = fb.reg(cx.t('i32'))
    vic_emerg_tier(fb, cx, helpers, st, fac, vo, tier)
    _disrupt_tier_bump(fb, b, cx, fac, vo, tier)
    fb.op('JSLte', a=tier, b=b.const('i32', 0), offset=u + 'd')
    gb = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=gb, src=_ratio(fb, b, RAID_HEG_FC1))
    fb.op('Mov', dst=fq, src=_ratio(fb, b, RAID_HEG_FAR1))
    fb.op('JSLt', a=tier, b=b.const('i32', 2), offset=u + 'c')
    fb.op('Mov', dst=gb, src=_ratio(fb, b, RAID_HEG_FC2))
    fb.op('Mov', dst=fq, src=_ratio(fb, b, RAID_HEG_FAR2))
    fb.label(u + 'c')
    fb.op('JSLte', a=lgate, b=gb, offset=u + 'd')
    fb.op('Mov', dst=lgate, src=gb)
    fb.label(u + 'd')


def emit_raid_heg_rank(fb, b, cx, helpers, st, fac, vo, v, rlead, vlib, eff):
    """During Victory Emergency (or level-1 `disrupt`), weight leader Liberate candidates (`rlead && vlib`) by `vheg`
    (`2x HEG_PREF`) so Special Regions and Crafts Workshops outrank plain villages."""
    u = _uid('rhr')
    fb.op('JFalse', cond=rlead, offset=u + 'd')
    fb.op('JFalse', cond=vlib, offset=u + 'd')
    tier = fb.reg(cx.t('i32'))
    vic_emerg_tier(fb, cx, helpers, st, fac, vo, tier)
    _disrupt_tier_bump(fb, b, cx, fac, vo, tier)
    fb.op('JSLte', a=tier, b=b.const('i32', 0), offset=u + 'd')
    hw = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=hw, fun=helpers['vheg'], arg0=v)
    fb.op('JSLte', a=hw, b=b.const('f64', 0), offset=u + 'd')
    fb.op('Mul', dst=hw, a=hw, b=_ratio(fb, b, 2.0 * HEG_PREF))
    fb.op('Add', dst=hw, a=hw, b=b.const('f64', 1))
    fb.op('SDiv', dst=eff, a=eff, b=hw)
    fb.label(u + 'd')


def emit_urgent_leader_fc_window(fb, b, cx, target, w, short_t):
    """Shorten `raid_fc_window` from `RAID_FC_T_OWN` (150s / 900u) to `short_t` (`RAID_FC_T`, 75s / 450u) when
    `target` is owned by a leader with urgent Hegemony ETA (`bke[owner] <= HEG_EMERG_ETA`). Shared by both
    `raidlaunch.py` (launch gate) and `raid.py` (walking `weak` abort) via `raid_fc_window`."""
    u = _uid('ulfw')
    ow = b.call('ent.Entity.get_owner', target)
    fb.op('JNull', reg=ow, offset=u + 'd')
    bke = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bke'), fb.dyn(ow))
    fb.op('JNull', reg=bke, offset=u + 'd')
    eta = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=eta, src=bke)
    fb.op('JSGt', a=eta, b=b.const('f64', HEG_EMERG_ETA), offset=u + 'd')
    fb.op('Mov', dst=w, src=b.const('f64', short_t))
    fb.label(u + 'd')


def emit_raid_fc_gate(fb, b, cx, st, fac, best, best_lib, rfc, base_bar, ok_lbl, *, helpers=None):
    """Final forecast gate in `raidlaunch.py`: jump to `ok_lbl` when `rfc >= fbar`. For Liberate (`best_lib`)
    against a Victory Emergency / `disrupt` leader, lowers `base_bar` (1.2) to `RAID_HEG_FC_MIN1` (0.75) /
    `RAID_HEG_FC_MIN2` (0.72), strictly above `raid.py`'s walking `ABORT` (0.70) so launched raids do not
    self-abort 1s later in Waiting (while `raid_fc_window` uses 75s/450u for urgent-leader targets)."""
    u = _uid('rfc')
    fbar = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=fbar, src=_ratio(fb, b, base_bar))
    fb.op('JFalse', cond=best_lib, offset=u + 'c')
    bo = b.call('ent.Entity.get_owner', best)
    fb.op('JNull', reg=bo, offset=u + 'c')
    tier = fb.reg(cx.t('i32'))
    vic_emerg_tier(fb, cx, helpers, st, fac, bo, tier)
    _disrupt_tier_bump(fb, b, cx, fac, bo, tier)
    fb.op('JSLte', a=tier, b=b.const('i32', 0), offset=u + 'c')
    fb.op('Mov', dst=fbar, src=_ratio(fb, b, RAID_HEG_FC_MIN1))
    fb.op('JSLt', a=tier, b=b.const('i32', 2), offset=u + 'c')
    fb.op('Mov', dst=fbar, src=_ratio(fb, b, RAID_HEG_FC_MIN2))
    fb.label(u + 'c')
    fb.op('JSGte', a=rfc, b=fbar, offset=ok_lbl)
