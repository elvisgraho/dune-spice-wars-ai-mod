"""Press readiness helpers shared by strat.py (press pick / keep) and raid.py (leader-village raids): which armies the base
campaign holds, an army's reach to a press village, and whether an army may launch (campaign hold, spare / release stamps,
supply budget). Split out of strat.py (rule size limit)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target, _claimed
from rules import bkstate as bks
from rules.bkcamp.shared import _arrive_gate


def _np_released(fb, b, cx, fac, bkt, yes):
    """Jump to `yes` when fac is at peace with its target `bkt` (Faction register, from `_bk_target`) and the peace has longer to
    run than BC_NP_BACK (bkcamp `_emit_npstage`'s release mode: its armies are released, it runs no campaign pass of its own, and
    the base's `bcseen` stamp is another member's). Else (at war, or in the recall window / no reading) fall through. One reading
    for `_camp_live` and raid's race skip (killplan 070433: Smugglers at the forced peace g2620-2925 skipped every neutral village
    `rcamp` / `race` for 300 g with 18 armies idle)."""
    u = _uid('npr')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), fac, bkt), offset=u + 'w')
    npl = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=npl, a=b.call('$HDiplomacy.getRemainingPeaceOfferingGracePeriod', fac, bkt), b=b.const('f64', bks.DAY))
    fb.op('JSGt', a=npl, b=b.const('f64', BC_NP_BACK), offset=yes)
    fb.label(u + 'w')


def _camp_live(fb, b, cx, fac, bkt, no, base):
    """Fall through when fac's base-kill campaign against leader `bkt` (Faction register, from `_bk_target`) is live and past
    attrition: fac is a member (level >= 2), a member ran the campaign within BK_LIVE_T (map `bcseen`: the phase map keeps a
    stale phase) and the bound base is in muster, go or regroup (phase != 0). `base` (Entity register) = that base. Else jump to
    `no` with `base` unspecified."""
    lv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_LEVEL), fb.dyn(fac))
    fb.op('JNull', reg=lv, offset=no)
    li = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=li, src=lv)
    fb.op('JSLt', a=li, b=b.const('i32', 2), offset=no)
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
    bkt = _bk_target(fb, b, cx, fac, u + 'nb')
    if not fc:
        fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ve), b=bkt, offset=u + 'nb')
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


def _launch_ready(fb, b, cx, helpers, y, ve, sd, orders, raidable, skip, sup_skip=None, hold_skip=None):
    """Jump to `skip` unless army y is one a siege launch on village ve can take: not fighting, raidable (no order of
    another kind) and within the supply budget of the walk (aimod_raidsup; sd = our land's distance to ve). One test
    for the press pick, the keep (`_press_force`) and raid's count and selection (rules/raid.py). `sup_skip`: where an army
    that fails only the supply budget goes (the `bkpress` diagnostic counts those apart), else `skip`; `hold_skip`: likewise for an army
    the live campaign holds (admitted by its gate and not spare)."""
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
    fb.op('JFalse', cond=ok, offset=skip)
    rdo = fb.reg(cx.t('bool'))  # an owned village: a worm ride may carry the army there (ride.py `npil`)
    fb.op('Bool', dst=rdo, value=False)
    fb.op('JNull', reg=b.call('ent.Entity.get_owner', ve), offset=u + 'n')
    fb.op('Bool', dst=rdo, value=True)
    fb.label(u + 'n')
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
    fb.op('CallN', dst=ok, fun=helpers['raidsup'], args=[y, tdy, sd, rdo, ve])
    fb.op('JFalse', cond=ok, offset=sup_skip or skip)


def _army_ready(fb, b, cx, helpers, y, ve, sd, orders, raidable, skip, sup_skip=None, hold_skip=None):
    """The press's test for a spare army (pick and keep): the launch's (`_launch_ready`)."""
    _launch_ready(fb, b, cx, helpers, y, ve, sd, orders, raidable, skip, sup_skip, hold_skip)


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
