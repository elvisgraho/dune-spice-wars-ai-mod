"""Pillage x Annex (AI-POLICY §5a "Pillage cost") and economic-raid helper builders shared with `rules/raidlaunch.py`.

`pillage_dear`: a neutral village we would still annex is not pillaged when the Annex it makes dearer costs more Hegemony
than the loot is worth. Refined from Match #33: the full horizon (`PILL_PICK_D` = 45 d) applies only to our next Annex pick
(`acbs`); other neutral candidates use a practical near-term window (`PILL_OTHER_D` = 20 d, matching the 20-day Devastated
lock) so far, unaffordable neutrals (e.g. Larnih at 212-228 Au while holding 39-74 Au) are not vetoed for 90 days.

Cached HL helper builders (compiled once per image on `cx.__dict__` to keep `aimod_raid` register/frame pressure flat):
- `build_raid_econ_w(cx)`: FoW-safe economic priority weight (enemy Spice > Special / Rare Elements / Geothermal > enemy > neutral).
- `build_raid_camp_p2(cx)`: true only during a live Phase-2 Go base assault (`ph == 2`), never Phase 1 muster or Phase 3 regroup.
- `build_raid_muster_free(cx, pw)`: true when an army held only by a plain `P_RALLY` muster claim can join an at-war enemy raid
  while no home-defense rally (`rly`) and no live Phase-2 Go assault are active.
- `build_raid_enemy_sup(cx, helpers)`: distance-scaled `_owned_raidsup` wrapper for enemy targets.
- `build_raid_release(cx)`: clears `bks.CLAIMED` and lowers plain `P_RALLY` claims to `P_SIEGE` on launched raid units.
- `build_raid_home_sieged(cx)`: true when ANY owned village of `fac` is occupied/under siege by an enemy (independent of `rlygu`).
- `emit_raid_home_siege_skip` / `emit_raid_neut_cap_m` / `emit_raid_neut_cap_sel`: forbid neutral raids while home burns and cap neutral raids to `<= RAID_NEUT_MAX_N` units."""
from rules.common import (
    B, CHECK, CLAIM_TTL, FB, FREE_P, HEG_PRICE, MILITARY, PATROL, PILL_ATB, PILL_CAND_FRESH, PILL_LOCK_D,
    PILL_LOOT, P_RALLY, P_SIEGE, RAID_LIFE, RESUPPLY, RES_AUTHORITY, RES_SOLARI, START, WORM_HOLD, _age,
    _annex_cost, _army_loop, _box_true, _fac_map, _global_map, _has_trait, _log_ev, _ratio, _state,
    _throttle, _tick, _uid,
)
from rules import bkstate as bks
from rules.bkstate import plan_did
from rules.state_registry import PCHAIN, PCHAIN_FAC
from rules.annexfunds import annex_wait_days
from rules.armyclaims import _bk_target, EMERG_UNTIL
from rules.hegfinish import VH_SPECIAL
from rules.factions.harkonnen.raidfear import FEAR_ATB
from rules.hegvalue import RES_HEGEMONY, VH_VILLAGE, _heg_val
from rules.uhq import _days_left

PILL_SPEC_HOPS = 2       # territory hops: neutral Special Regions within this reach are unconditionally protected from pillage
PILL_CASH_SOL = 500      # skip Authority protection veto when Solari stock < this (cash crunch)
PILL_CASH_NET = 10       # ... or Solari net production < this
PILL_IDLE_AU = 150       # ... or Authority stock >= this (already sitting on idle Authority)
PILL_PICK_D = 45         # days: horizon for protecting our actual next Annex pick (`acbs`)
PILL_OTHER_D = 20        # days: horizon for non-pick neutral candidates (matches 20-day Devastated lock)

SPEC_FIRST_NEU_M = 2.2   # post-cost multiplier for neutral Special Regions when fac owns 0 Special Regions (CraftsWorkshop unlock)
SPEC_FIRST_EN_M = 1.5    # ... for enemy Special Regions when fac owns 0 Special Regions
SPEC_FIRST_ADD = 60.0    # cost-scaled flat bonus (+60 * cmin/c) on neutral Special Regions when fac owns 0 Special Regions
SPEC_HEG_MID = 6000.0    # Hegemony threshold for mid-game Special Region Hegemony-efficiency boost (1,800 vs 800 = 2.25x)
SPEC_HEG_LATE = 24000.0  # Hegemony threshold for late-game Special Region Hegemony-efficiency boost (winning race)
SPEC_HEG_MID_NEU_M = 2.5   # post-cost multiplier for neutral Special Regions at heg >= 6,000
SPEC_HEG_MID_EN_M = 1.75   # ... for enemy Special Regions at heg >= 6,000
SPEC_HEG_LATE_NEU_M = 3.5  # post-cost multiplier for neutral Special Regions at heg >= 24,000
SPEC_HEG_LATE_EN_M = 2.25  # ... for enemy Special Regions at heg >= 24,000

RAID_ENEMY_W = 0.70      # effective-distance multiplier for an at-war enemy village (vs 1.0 neutral)
RAID_ECON_W = 0.55       # ... for an enemy Special / PreciousMetals / GeothermalEnergy village
RAID_SPICE_W = 0.40      # ... for an enemy discovered Spice field
RAID_ENEMY_R = 550       # reach for plain at-war enemy villages (still bounded by _owned_raidsup)
RAID_ENEMY_ECON_R = 650  # reach for enemy Spice / high-value economy / leader villages
RAID_RACE_URG_D = 20     # days: only enforce neutral `race` stepping-stone veto when leader ETA <= this
RAID_NEUT_MAX_N = 4      # max units committed to a neutral village raid (never pull the frontline army onto neutrals)
PCHAIN_T = 12.0          # s: grace window to hold healthy supplied pillagers for instant chain-pillage
PCHAIN_SUP = 0.45        # min supply share (45% of maxSupply) to hold / chain-pillage


def _emit_is_special_zone(fb, b, cx, z, fac=None):
    """bool reg: True when zone `z` is a Special Region (`z.inf.props.aiWeight >= 20`).
    When `fac` is passed, also requires `Zone.isDiscovered(z, fac)` for FoW safety."""
    sp = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sp, value=False)
    u = _uid('isp')
    fb.op('JNull', reg=z, offset=u)
    if fac is not None:
        fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', z, fb.dyn(fac)), offset=u)
    awd = fb.get(z, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=awd, offset=u)
    awf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=awf, src=awd)
    fb.op('JSLt', a=awf, b=b.const('f64', 20), offset=u)
    fb.op('Bool', dst=sp, value=True)
    fb.label(u)
    return sp


def _protect_next_annex(fb, b, cx, helpers, fac, v, ve, no, blocked, next_pick, urgent):
    """A waived surcharge still leaves Devastated. Protect only the next funded capture.

    Raid has the live pick and the rival's landing check. Siege has already
    excluded imminent landings and must verify the last scored pick is fresh.
    """
    if urgent is not None:
        fb.op('JTrue', cond=urgent, offset=no)
    if next_pick is not None:
        fb.op('JNotEq', a=ve, b=next_pick, offset=no)
    else:
        pick = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acbs'), fb.dyn(fac))
        fb.op('JNotEq', a=pick, b=fb.dyn(ve), offset=no)
        now = b.field(_state(fb, b, cx), 'time')
        age = _age(fb, b, cx, _fac_map(fb, b, cx, 'acsc', fac), ve, now, no)
        fb.op('JSGt', a=age, b=b.const('f64', PILL_CAND_FRESH), offset=no)
    cost = _annex_cost(fb, b, cx, v, fac)
    fb.op('JSLte', a=cost, b=b.const('f64', 0), offset=no)
    avail, wait = annex_wait_days(fb, b, cx, fac, cost)
    fb.op('JSGte', a=wait, b=b.const('f64', PILL_LOCK_D), offset=no)
    # rplock is a log-only timestamp per village, shared across scans and expired after 60 s.
    _throttle(fb, b, cx, 'rplock', ve, 60, blocked)
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)),
                                         ('act', 'skip'), ('why', 'pilllock'), ('tgt', ve),
                                         ('au', avail), ('c', cost), ('d', wait)])
    fb.op('JAlways', offset=blocked)


def pillage_dear(fb, b, cx, helpers, fac, v, ve, no, *, next_pick=None, urgent=None):
    """Neutral village v (Structure register; ve the same as Entity) for faction fac: fall through when pillaging it costs more
    Hegemony than it loots (or when v is a near-border Special Region within PILL_SPEC_HOPS), else jump to `no`."""
    u = _uid('pdr')
    zero = b.const('f64', 0)
    z = b.call('ent.Entity.get_zone', ve)
    is_spec = _emit_is_special_zone(fb, b, cx, z, fac=fac)
    # Unconditional Special-Region protection within annex reach (<= PILL_SPEC_HOPS territory hops): runs BEFORE
    # cash-crunch / idle-Authority / Pillaged / non-pick / others early-exits so a near-border Special Region is never
    # pillaged (nor re-pillaged to c=500 while Pillaged expires), preserving +1,800 Hegemony & CraftsWorkshop.
    fb.op('JFalse', cond=is_spec, offset=u + 'sp0')
    gd = cx.fn('ent.Zone.getDistanceToPlayerTerritory')
    gdt = [x.value for x in cx.code.types[gd.type.value].definition.args]
    gpf, gtr = fb.reg(gdt[1]), fb.reg(gdt[2])
    fb.op('Mov', dst=gpf, src=fac)
    _box_true(fb, cx, gtr)
    sh = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=sh, fun=gd.findex.value, arg0=z, arg1=gpf, arg2=gtr)
    fb.op('JSLt', a=sh, b=b.const('i32', 0), offset=u + 'sp0')
    fb.op('JSGt', a=sh, b=b.const('i32', PILL_SPEC_HOPS), offset=u + 'sp0')
    _throttle(fb, b, cx, 'rpspec', ve, 60, u + 'q')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', fb.string('skip')),
                                         ('why', fb.string('pillspec')), ('tgt', ve), ('hops', sh),
                                         ('au', b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY))),
                                         ('c', _annex_cost(fb, b, cx, v, fac))])
    fb.op('JAlways', offset=u + 'q')
    fb.label(u + 'sp0')
    # Cash crunch or idle Authority: never over-veto fast ~1,000-Solari neutral pillages on regular / far villages
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', PILL_CASH_SOL), offset=no)
    fb.op('JSLt', a=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_SOLARI)),
          b=b.const('f64', PILL_CASH_NET), offset=no)
    has = cx.fn('ent.Object.hasAttribute')
    hat = [a.value for a in cx.code.types[has.type.value].definition.args]
    hobj, href, hfac = fb.reg(hat[0]), fb.reg(hat[2]), fb.reg(hat[3])
    fb.op('Mov', dst=hobj, src=fac)
    fb.op('Null', dst=href)
    fb.op('Null', dst=hfac)
    hres = fb.reg(cx.t('bool'))
    for atb in (FEAR_ATB, PILL_ATB):
        fb.op('Call4', dst=hres, fun=has.findex.value, arg0=hobj, arg1=b.const('i32', atb), arg2=href, arg3=hfac)
        fb.op('JTrue', cond=hres, offset=u + 'waived')
    fb.op('JAlways', offset=u + 'priced')
    fb.label(u + 'waived')
    _protect_next_annex(fb, b, cx, helpers, fac, v, ve, no, u + 'q', next_pick, urgent)
    fb.label(u + 'priced')
    cost = _annex_cost(fb, b, cx, v, fac)
    fb.op('JSLte', a=cost, b=zero, offset=no)
    # Is this our actual next Annex pick (`acbs`)? Non-pick candidates use a shorter 20-day practical horizon.
    # Never bypass already-Pillaged Special Regions or our stamped `acbs` pick: re-pillaging resets the 90d timer and pins c=500.
    ispk = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ispk, value=True)
    is_acbs = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=is_acbs, value=False)
    bsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acbs'), fb.dyn(fac))
    fb.op('JNull', reg=bsv, offset=u + 'pk')
    fb.op('JNotEq', a=bsv, b=fb.dyn(ve), offset=u + 'pkn')
    fb.op('Bool', dst=is_acbs, value=True)
    fb.op('JAlways', offset=u + 'pk')
    fb.label(u + 'pkn')
    fb.op('Bool', dst=ispk, value=False)
    fb.label(u + 'pk')
    fb.op('JTrue', cond=is_spec, offset=u + 'np')
    fb.op('JTrue', cond=is_acbs, offset=u + 'np')
    _has_trait(fb, b, cx, v, 'Pillaged', no)  # already taxed (non-Special, non-pick only)
    fb.label(u + 'np')
    au, prod, days, hz, reach = (fb.reg(cx.t('f64')) for _ in range(5))
    fb.op('Mov', dst=au, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JTrue', cond=is_acbs, offset=u + 'au')
    fb.op('JSGte', a=au, b=b.const('f64', PILL_IDLE_AU), offset=no)
    fb.label(u + 'au')
    fb.op('Mov', dst=prod, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSGte', a=prod, b=zero, offset=u + 'p')
    fb.op('Mov', dst=prod, src=zero)
    fb.label(u + 'p')
    _days_left(fb, b, cx, days)
    hcap = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hcap, src=b.const('f64', PILL_PICK_D))
    fb.op('JTrue', cond=ispk, offset=u + 'hc')
    fb.op('Mov', dst=hcap, src=b.const('f64', PILL_OTHER_D))
    fb.label(u + 'hc')
    fb.op('Mov', dst=hz, src=days)
    fb.op('JSLte', a=hz, b=hcap, offset=u + 'h')
    fb.op('Mov', dst=hz, src=hcap)
    fb.label(u + 'h')
    fb.op('Mul', dst=reach, a=prod, b=hz)
    fb.op('Add', dst=reach, a=reach, b=au)
    fb.op('JSLt', a=reach, b=cost, offset=no)  # that Annex is never paid inside the practical window
    # an Annex candidate? (rules/annexstamp.py: the faction's last scoring pass listed it, a village the scan never lists is no Annex)
    now, st = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    stv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'acsc', fac), fb.dyn(ve))
    fb.op('JNull', reg=stv, offset=no)
    fb.op('SafeCast', dst=st, src=stv)
    fb.op('Sub', dst=st, a=now, b=st)
    fb.op('JSGt', a=st, b=b.const('f64', PILL_CAND_FRESH), offset=no)
    cref = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=cref, src=cost)
    cmv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acmin'), fb.dyn(fac))
    fb.op('JNull', reg=cmv, offset=u + 'c')
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=cmv)
    fb.op('JSLte', a=q, b=zero, offset=u + 'c')
    fb.op('JSGte', a=q, b=cost, offset=u + 'c')
    fb.op('Mov', dst=cref, src=q)  # the cheapest neutral Annex sets what an Authority buys
    fb.label(u + 'c')
    # Non-pick candidates are free when the other candidates cover what our practical window's Authority buys
    fb.op('JTrue', cond=ispk, offset=u + 'f')
    ncv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acnn'), fb.dyn(fac))
    fb.op('JNull', reg=ncv, offset=u + 'f')
    others, need = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=others, src=ncv)
    fb.op('Sub', dst=others, a=others, b=b.const('f64', 1))
    fb.op('SDiv', dst=need, a=reach, b=cref)
    fb.op('JSGte', a=others, b=need, offset=no)
    fb.label(u + 'f')
    lost, gain = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=lost, src=_heg_val(fb, b, cx, fac, 'ControlledRegions', VH_VILLAGE))
    fb.op('JFalse', cond=is_spec, offset=u + 'spv')
    fb.op('Add', dst=lost, a=lost, b=b.const('f64', VH_SPECIAL))
    fb.label(u + 'spv')
    fb.op('Mul', dst=lost, a=lost, b=cost)
    fb.op('SDiv', dst=lost, a=lost, b=cref)
    fb.op('Mov', dst=gain, src=b.const('f64', PILL_LOOT / HEG_PRICE))
    fb.op('JSLte', a=lost, b=gain, offset=no)  # the loot outweighs the Annex it delays
    _throttle(fb, b, cx, 'rpdear', ve, 60, u + 'q')
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)), ('act', fb.string('skip')),
                                         ('why', fb.string('pillcost')), ('tgt', ve), ('au', au), ('c', cost),
                                         ('lost', lost), ('gain', gain), ('d', days)])
    fb.label(u + 'q')


def build_raid_econ_w(cx):
    """aimod_raid_econ_w(fac, v, ve) -> f64: FoW-safe effective-distance multiplier for raid ranking.
    Neutral: 1.0; enemy: RAID_ENEMY_W (0.70); enemy Special/PreciousMetals/GeothermalEnergy: RAID_ECON_W (0.55);
    enemy discovered Spice field: RAID_SPICE_W (0.40)."""
    fid = cx.__dict__.get('_raid_econ_w_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure'), cx.t('ent.Entity')], cx.t('f64'))
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=b.const('f64', 1))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=2, offset='end')
    vo = b.call('ent.Entity.get_owner', 2)
    fb.op('JNull', reg=vo, offset='end')
    fb.op('JEq', a=vo, b=0, offset='end')
    fb.op('Mov', dst=res, src=_ratio(fb, b, RAID_ENEMY_W))
    z = b.call('ent.Entity.get_zone', 2)
    fb.op('JNull', reg=z, offset='end')
    fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', z, fb.dyn(0)), offset='end')
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', z), offset='nosp')
    fb.op('Mov', dst=res, src=_ratio(fb, b, RAID_SPICE_W))
    fb.op('JAlways', offset='end')
    fb.label('nosp')
    awd = fb.get(z, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=awd, offset='chkt')
    awf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=awf, src=awd)
    fb.op('JSGte', a=awf, b=b.const('f64', 20), offset='econ')
    fb.label('chkt')
    tm = b.call('ent.Object.get_traits', z)
    fb.op('JNull', reg=tm, offset='end')
    hf = cx.fn('logic.TraitsManager.has')
    ha = [a.value for a in cx.code.types[hf.type.value].definition.args]
    assert ha[4] == cx.t('ent.Faction'), f'TraitsManager.has arg4 mismatch: {ha[4]}'
    hr = fb.reg(cx.t('bool'))
    for tid in ('PreciousMetals', 'GeothermalEnergy'):
        regs = [tm, fb.string(tid)] + [0 if idx == 4 else fb.reg(ha[idx]) for idx in range(2, len(ha))]
        for idx in range(2, len(ha)):
            if idx != 4:
                fb.op('Null', dst=regs[idx])
        fb.op('CallN', dst=hr, fun=hf.findex.value, args=regs)
        fb.op('JTrue', cond=hr, offset='econ')
    fb.op('JAlways', offset='end')
    fb.label('econ')
    fb.op('Mov', dst=res, src=_ratio(fb, b, RAID_ECON_W))
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_raid_econ_w_fid'] = fid
    return fid


def build_raid_camp_p2(cx):
    """aimod_raid_camp_p2(fac, bkt) -> bool: true only when fac's base-kill campaign against bkt is in live Phase-2 Go."""
    from rules.pressready import _camp_live  # imports Annex valuation, which uses this module

    fid = cx.__dict__.get('_raid_camp_p2_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    cb = fb.reg(cx.t('ent.Entity'))
    _camp_live(fb, b, cx, 0, 1, 'end', cb, check_np=True)
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cb))
    fb.op('JNull', reg=pv, offset='end')
    ph = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ph, src=pv)
    fb.op('JNotEq', a=ph, b=b.const('i32', 2), offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_raid_camp_p2_fid'] = fid
    return fid


def build_raid_muster_free(cx, pw):
    """aimod_raid_mfree(y, fac, orders, ve) -> bool: true when army `y` held only by a plain `P_RALLY` muster claim
    may join an at-war enemy raid (never when a home-defense rally `rly` or a live Phase-2 Go assault is active, never
    for marchers / capture packs / emergency / defense / siege / contest claims)."""
    fid = cx.__dict__.get('_raid_mfree_fid')
    if fid is not None:
        return fid
    camp_p2 = build_raid_camp_p2(cx)
    fb = FB(cx, [cx.t('ent.Army'), cx.t('ent.Faction'), cx.t('hl.types.ArrayObj'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=3, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    # Strictly at-war enemy villages (neutrals stay on normal unclaimed/spare armies)
    vo = b.call('ent.Entity.get_owner', 3)
    fb.op('JNull', reg=vo, offset='end')
    fb.op('JEq', a=vo, b=1, offset='end')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 1, vo), offset='end')
    # Never pull armies from an active home-defense rally (`rly`) or live Phase-2 Go assault (`ph == 2`)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rly'), fb.dyn(1)), offset='end')
    bkt = _bk_target(fb, b, cx, 1, 'np2')
    p2 = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=p2, fun=camp_p2, arg0=1, arg1=bkt)
    fb.op('JTrue', cond=p2, offset='end')
    fb.label('np2')
    # Standard army physical readiness (identical to raidable / build_free with RAID_LIFE)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', 0), offset='end')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', 0), offset='end')
    fb.op('JTrue', cond=b.field(0, 'isMilitia'), offset='end')
    fb.op('JTrue', cond=b.call('ent.Entity.isTransported', 0), offset='end')
    fb.op('JNotNull', reg=b.field(0, 'harvestComponent'), offset='end')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', 0), offset='end')
    tnow = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=tnow, src=b.field(st, 'time'))
    wf = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wfled'), fb.dyn(0))
    fb.op('JNull', reg=wf, offset='wfok')
    wft = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=wft, src=wf)
    fb.op('Sub', dst=wft, a=tnow, b=wft)
    fb.op('JSLt', a=wft, b=b.const('f64', WORM_HOLD), offset='end')
    fb.label('wfok')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', 0), b=_ratio(fb, b, RAID_LIFE), offset='end')
    apw = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=apw, fun=pw, arg0=0)
    fb.op('JSLte', a=apw, b=b.const('f64', 0), offset='end')
    # Never pull marchers, capture packs, or emergency-held units
    bks.march_member(fb, b, cx, 0, 'end', 'mmok')
    fb.label('mmok')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAPTURE_TARGET), fb.dyn(0)), offset='end')
    emv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, EMERG_UNTIL), fb.dyn(0))
    fb.op('JNull', reg=emv, offset='emok')
    emt = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=emt, src=emv)
    fb.op('JSGt', a=emt, b=tnow, offset='end')
    fb.label('emok')
    # Claim gate: allow lapsed, <= FREE_P, or exact plain P_RALLY (rejects P_SIEGE/P_DEFENSE/P_CAPTURE/P_CONTEST/P_RAZE/P_MAINBASE)
    ctv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkt'), fb.dyn(0))
    fb.op('JNull', reg=ctv, offset='clok')
    ct = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=ct, src=ctv)
    fb.op('Sub', dst=ct, a=tnow, b=ct)
    fb.op('JSGte', a=ct, b=b.const('f64', CLAIM_TTL), offset='clok')
    cpv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'tkp'), fb.dyn(0))
    fb.op('JNull', reg=cpv, offset='clok')
    cp = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=cp, src=cpv)
    fb.op('JSLte', a=cp, b=b.const('f64', FREE_P), offset='clok')
    fb.op('JNotEq', a=cp, b=b.const('f64', P_RALLY), offset='end')
    fb.label('clok')
    # Order scan: only Patrol and Resupply orders may be taken (same as raidable)
    fb.op('JNull', reg=2, offset='yes')
    n = b.field(2, 'length')
    oi = fb.reg(cx.t('i32'))
    oix = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=oi, src=b.const('i32', 0))
    patrol, resupply = b.const('i32', PATROL), b.const('i32', RESUPPLY)
    me = fb.dyn(0)
    b.loop_head('ord')
    fb.op('JSGte', a=oi, b=n, offset='yes')
    oo = b.cast(b.call('hl.types.ArrayObj.getDyn', 2, oi), 'logic.ai.AIOrder')
    fb.op('Incr', dst=oi)
    fb.op('JNull', reg=oo, offset='ord')
    fb.op('EnumIndex', dst=oix, value=b.field(oo, 'type'))
    fb.op('JEq', a=oix, b=patrol, offset='ord')
    fb.op('JEq', a=oix, b=resupply, offset='ord')
    units = b.field(oo, 'units')
    fb.op('JNull', reg=units, offset='ord')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', units, me), offset='end')
    fb.op('JAlways', offset='ord')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_raid_mfree_fid'] = fid
    return fid


def build_raid_enemy_sup(cx, helpers):
    """aimod_raid_esup(y, fac, ve, sd, long_occ) -> bool: distance-scaled `_owned_raidsup` for enemy targets."""
    from rules.pressready import _owned_raidsup

    fid = cx.__dict__.get('_raid_esup_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Army'), cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64'), cx.t('bool')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    tdy, stt, lgl = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Call2', dst=tdy, fun=helpers['trip'], arg0=0, arg1=2)
    ye = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ye, src=0)
    fb.op('Mov', dst=stt, src=b.call('ent.Entity.getDistTo', ye, 2))
    fb.op('JSLte', a=stt, b=b.const('f64', 1), offset='nl')
    fb.op('Call2', dst=lgl, fun=helpers['land'], arg0=1, arg1=ye)
    fb.op('Add', dst=lgl, a=lgl, b=3)
    fb.op('JSGte', a=lgl, b=stt, offset='nl')
    fb.op('Mul', dst=tdy, a=tdy, b=lgl)
    fb.op('SDiv', dst=tdy, a=tdy, b=stt)
    fb.label('nl')
    _owned_raidsup(fb, b, cx, helpers, 0, 1, tdy, 3, 2, res, long_occ=4)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_raid_esup_fid'] = fid
    return fid


def build_raid_release(cx):
    """aimod_raid_rel(arr, t) -> void: hand launched raid units off from plain `P_RALLY` muster staging to `P_SIEGE`
    and clear `bks.CLAIMED` so `bkcamp/muster.py` does not recall the walking raid on the next tick."""
    fid = cx.__dict__.get('_raid_rel_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('hl.types.ArrayObj'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    bcmc = _global_map(fb, b, cx, bks.CLAIMED)
    pchain_m = _global_map(fb, b, cx, PCHAIN)
    tkp = _global_map(fb, b, cx, 'tkp')
    tkt = _global_map(fb, b, cx, 'tkt')
    i = fb.reg(cx.t('i32'))
    n = b.field(0, 'length')
    cp = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('lp')
    fb.op('JSGte', a=i, b=n, offset='end')
    a = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Army')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=a, offset='lp')
    b.call('haxe.ds.ObjectMap.remove', bcmc, fb.dyn(a))
    b.call('haxe.ds.ObjectMap.remove', pchain_m, fb.dyn(a))
    cpv = b.call('haxe.ds.ObjectMap.get', tkp, fb.dyn(a))
    fb.op('JNull', reg=cpv, offset='lp')
    fb.op('SafeCast', dst=cp, src=cpv)
    fb.op('JNotEq', a=cp, b=b.const('f64', P_RALLY), offset='lp')
    b.call('haxe.ds.ObjectMap.set', tkp, fb.dyn(a), fb.dyn(b.const('f64', P_SIEGE)))
    b.call('haxe.ds.ObjectMap.set', tkt, fb.dyn(a), fb.dyn(1))
    fb.op('JAlways', offset='lp')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    cx.__dict__['_raid_rel_fid'] = fid
    return fid


def emit_raid_ready(fb, b, cx, helpers, vo, y, fac, ve, sd, orders, raidable, vlib, ok, mfree, esup,
                    fail_lbl, sup_lbl, hold_lbl):
    """Run `_launch_ready`, falling back to `mfree` + `esup` for at-war enemy raids held only by plain `P_RALLY`."""
    from rules.pressready import _launch_ready

    u = _uid('rmr')
    _launch_ready(fb, b, cx, helpers, y, ve, sd, orders, raidable, u + 'f', sup_lbl, u + 'h', long_occ=vlib)
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'f')
    fb.op('JNull', reg=vo, offset=fail_lbl)
    fb.op('Call4', dst=ok, fun=mfree, arg0=y, arg1=fac, arg2=orders, arg3=ve)
    fb.op('JFalse', cond=ok, offset=fail_lbl)
    fb.op('CallN', dst=ok, fun=esup, args=[y, fac, ve, sd, vlib])
    fb.op('JFalse', cond=ok, offset=sup_lbl)
    fb.op('JAlways', offset=u + 'ok')
    fb.label(u + 'h')
    fb.op('JNull', reg=vo, offset=hold_lbl)
    fb.op('Call4', dst=ok, fun=mfree, arg0=y, arg1=fac, arg2=orders, arg3=ve)
    fb.op('JFalse', cond=ok, offset=hold_lbl)
    fb.op('CallN', dst=ok, fun=esup, args=[y, fac, ve, sd, vlib])
    fb.op('JFalse', cond=ok, offset=sup_lbl)
    fb.label(u + 'ok')


def emit_raid_reach(fb, b, cx, vo, ve, aald, rlead, ew, rr):
    """Raise non-pressed reach `rr` for at-war enemy targets (and higher for enemy Spice / econ / leader targets)."""
    u = _uid('rer')
    fb.op('JNull', reg=vo, offset=u + 'd')
    fb.op('JSGte', a=rr, b=b.const('f64', RAID_ENEMY_R), offset=u + 'e')
    fb.op('Mov', dst=rr, src=b.const('f64', RAID_ENEMY_R))
    fb.label(u + 'e')
    fb.op('JSLt', a=ew, b=_ratio(fb, b, 0.65), offset=u + 'hi')
    fb.op('JTrue', cond=rlead, offset=u + 'hi')
    fb.op('JNull', reg=aald, offset=u + 'd')
    fb.op('JNotEq', a=vo, b=aald, offset=u + 'd')
    fb.label(u + 'hi')
    fb.op('JSGte', a=rr, b=b.const('f64', RAID_ENEMY_ECON_R), offset=u + 'd')
    fb.op('Mov', dst=rr, src=b.const('f64', RAID_ENEMY_ECON_R))
    fb.label(u + 'd')


def build_raid_home_sieged(cx):
    """aimod_raid_hsieg(fac) -> bool: true when ANY owned village of `fac` is currently occupied or under siege by an
    enemy (`besiegingFaction != null && != fac`, `getOccupierFaction != null && != fac`, or `occupationAction != null`
    with non-self occupier), independent of `rlygu` / `dhope` concession cooldowns."""
    fid = cx.__dict__.get('_raid_hsieg_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    st = b.cast(fb.get(0, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=st, offset='end')
    n = b.field(st, 'length')
    i = fb.reg(cx.t('i32'))
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('lp')
    fb.op('JSGte', a=i, b=n, offset='end')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', st, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset='lp')
    fb.op('JFalse', cond=b.call('ent.Structure.isVillage', s), offset='lp')
    fb.op('Mov', dst=se, src=s)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', se), b=0, offset='lp')
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset='lp')
    bf = b.field(sg, 'besiegingFaction')
    fb.op('JNull', reg=bf, offset='chk_occ')
    fb.op('JNotEq', a=bf, b=0, offset='yes')
    fb.label('chk_occ')
    occ = b.call('ent.comp.SiegeComponent.getOccupierFaction', sg)
    fb.op('JNull', reg=occ, offset='chk_oa')
    fb.op('JNotEq', a=occ, b=0, offset='yes')
    fb.op('JAlways', offset='lp')
    fb.label('chk_oa')
    fb.op('JNotNull', reg=b.field(sg, 'occupationAction'), offset='yes')
    fb.op('JAlways', offset='lp')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_raid_hsieg_fid'] = fid
    return fid


def emit_raid_home_siege_skip(fb, b, cx, helpers, fac, vo, ve, hsieg, hsieg_fn, skip_lbl):
    """Forbid neutral raids while ANY owned village of `fac` is occupied/under siege (independent of `rlygu`).
    Lazily evaluates `hsieg_fn(fac)` on the first neutral candidate (tri-state i32: -1 unset, 0 clear, 1 sieged)."""
    u = _uid('rhs')
    fb.op('JNotNull', reg=vo, offset=u)
    fb.op('JSGte', a=hsieg, b=b.const('i32', 0), offset=u + 'c')
    hb = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=hb, fun=hsieg_fn, arg0=fac)
    fb.op('Mov', dst=hsieg, src=b.const('i32', 0))
    fb.op('JFalse', cond=hb, offset=u)
    fb.op('Mov', dst=hsieg, src=b.const('i32', 1))
    fb.label(u + 'c')
    fb.op('JEq', a=hsieg, b=b.const('i32', 0), offset=u)
    _throttle(fb, b, cx, 'rhsieg', ve, 60, skip_lbl)
    _log_ev(fb, b, cx, helpers, 'raid', [('f', fb.get(fac, 'kind')), ('vd', plan_did(fb, b, cx, fac)),
                                         ('act', fb.string('skip')), ('why', fb.string('hsiege')), ('tgt', ve)])
    fb.op('JAlways', offset=skip_lbl)
    fb.label(u)


def emit_raid_neut_cap_m(fb, b, cx, vo, nready, m):
    """Scale candidate-scan power `m` for neutral targets to a RAID_NEUT_MAX_N-unit force when nready > RAID_NEUT_MAX_N,
    so a neutral village shadowed by a nearby enemy stack fails the scan instead of blocking valid targets."""
    u = _uid('rncm')
    fb.op('JNotNull', reg=vo, offset=u)
    fb.op('JSLte', a=nready, b=b.const('i32', RAID_NEUT_MAX_N), offset=u)
    nf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=nf, src=nready)
    fb.op('Mul', dst=m, a=m, b=b.const('f64', RAID_NEUT_MAX_N))
    fb.op('SDiv', dst=m, a=m, b=nf)
    fb.label(u)


def emit_raid_neut_cap_sel(fb, b, cx, best, arr, done_lbl):
    """Stop selecting additional armies for a neutral raid once `arr.length >= RAID_NEUT_MAX_N`."""
    u = _uid('rncs')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', best), offset=u)
    fb.op('JSGte', a=b.field(arr, 'length'), b=b.const('i32', RAID_NEUT_MAX_N), offset=done_lbl)
    fb.label(u)


def build_special_heg_boost(cx):
    """aimod_spec_heg_boost(fac, z, se, sc, c, cmin, big) -> f64: post-cost Special Region Annex boost.
    - When `fac` owns 0 Special Regions: boosts Special Regions (`SPEC_FIRST_NEU_M` + cost-scaled `SPEC_FIRST_ADD`
      on neutral; `SPEC_FIRST_EN_M` on enemy) to unlock `CraftsWorkshop` (+8 passive Heg/day) early.
    - In mid/late Hegemony race (`heg >= SPEC_HEG_MID` / `SPEC_HEG_LATE`): applies Hegemony-efficiency multiplier
      reflecting 1,800 vs 800 Heg (2.5x / 3.5x on neutral; 1.75x / 2.25x on enemy)."""
    fid = cx.__dict__.get('_spec_heg_boost_fid')
    if fid is not None:
        return fid
    f64 = cx.t('f64')
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Zone'), cx.t('ent.Entity'), f64, f64, f64, f64], f64)
    b = B(fb)
    res = fb.reg(f64)
    fb.op('Mov', dst=res, src=3)
    guard = fb.try_()
    zero = b.const('f64', 0)
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JNull', reg=2, offset='end')
    fb.op('JSLte', a=3, b=zero, offset='end')
    is_spec = _emit_is_special_zone(fb, b, cx, 1)
    fb.op('JFalse', cond=is_spec, offset='end')
    has_spec = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=has_spec, value=False)
    zs = b.cast(fb.get(0, 'zones', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=zs, offset='hs_done')
    zn = b.field(zs, 'length')
    zi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=zi, src=b.const('i32', 0))
    b.loop_head('hs_lp')
    fb.op('JSGte', a=zi, b=zn, offset='hs_done')
    oz = b.cast(b.call('hl.types.ArrayObj.getDyn', zs, zi), 'ent.Zone')
    fb.op('Incr', dst=zi)
    fb.op('JNull', reg=oz, offset='hs_lp')
    oaw = fb.get(oz, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=oaw, offset='hs_lp')
    oawf = fb.reg(f64)
    fb.op('SafeCast', dst=oawf, src=oaw)
    fb.op('JSLt', a=oawf, b=b.const('f64', 20), offset='hs_lp')
    fb.op('Bool', dst=has_spec, value=True)
    fb.label('hs_done')
    is_neut = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=is_neut, value=False)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', 2), offset='in_done')
    fb.op('Bool', dst=is_neut, value=True)
    fb.label('in_done')
    heg = fb.reg(f64)
    fb.op('Mov', dst=heg, src=b.call('ent.Faction.getResource', 0, b.const('i32', RES_HEGEMONY)))
    mult = fb.reg(f64)
    fb.op('Mov', dst=mult, src=b.const('f64', 1))
    fb.op('JSLt', a=heg, b=b.const('f64', SPEC_HEG_LATE), offset='chk_mid')
    fb.op('Mov', dst=mult, src=_ratio(fb, b, SPEC_HEG_LATE_EN_M))
    fb.op('JFalse', cond=is_neut, offset='apply')
    fb.op('Mov', dst=mult, src=_ratio(fb, b, SPEC_HEG_LATE_NEU_M))
    fb.op('JAlways', offset='apply')
    fb.label('chk_mid')
    fb.op('JSLt', a=heg, b=b.const('f64', SPEC_HEG_MID), offset='chk_first')
    fb.op('Mov', dst=mult, src=_ratio(fb, b, SPEC_HEG_MID_EN_M))
    fb.op('JFalse', cond=is_neut, offset='apply')
    fb.op('Mov', dst=mult, src=_ratio(fb, b, SPEC_HEG_MID_NEU_M))
    fb.op('JAlways', offset='apply')
    fb.label('chk_first')
    fb.op('JTrue', cond=has_spec, offset='end')
    fb.op('Mov', dst=mult, src=_ratio(fb, b, SPEC_FIRST_EN_M))
    fb.op('JFalse', cond=is_neut, offset='apply')
    fb.op('Mov', dst=mult, src=_ratio(fb, b, SPEC_FIRST_NEU_M))
    fb.label('apply')
    fb.op('Mul', dst=res, a=3, b=mult)
    fb.op('JTrue', cond=has_spec, offset='end')
    fb.op('JFalse', cond=is_neut, offset='end')
    add = fb.reg(f64)
    fb.op('Mov', dst=add, src=b.const('f64', SPEC_FIRST_ADD))
    fb.op('JSLte', a=4, b=zero, offset='add_ok')
    fb.op('JSGte', a=5, b=6, offset='add_ok')
    fb.op('JSGte', a=5, b=4, offset='add_ok')
    fb.op('Mul', dst=add, a=add, b=5)
    fb.op('SDiv', dst=add, a=add, b=4)
    fb.label('add_ok')
    fb.op('Add', dst=res, a=res, b=add)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_spec_heg_boost_fid'] = fid
    return fid


def emit_special_heg_boost(fb, b, cx, fac, z, se, score_reg, c, cmin, big):
    """Apply Special Region Hegemony-value & 0-Special unlock boost to `score_reg` in `annex/valuation.py`."""
    out = fb.reg(cx.t('f64'))
    fb.op('CallN', dst=out, fun=build_special_heg_boost(cx), args=[fac, z, se, score_reg, c, cmin, big])
    fb.op('Mov', dst=score_reg, src=out)


def emit_pchain_hold(fb, b, cx, army, now, hold_lbl):
    """Jump to `hold_lbl` when `army` recently finished a `Pillage` in `Success` (`now - PCHAIN[army] < PCHAIN_T`),
    and is still healthy (`lifeRatio >= RAID_LIFE`) and supplied (`supply >= PCHAIN_SUP * maxSupply`)."""
    u = _uid('pch')
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, PCHAIN), fb.dyn(army))
    fb.op('JNull', reg=v, offset=u)
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=v)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', 0), offset=u)
    fb.op('JSGte', a=q, b=b.const('f64', PCHAIN_T), offset=u)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', army), b=_ratio(fb, b, RAID_LIFE), offset=u)
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', army), offset=hold_lbl)
    ms = b.call('ent.Army.get_maxSupply', army)
    fb.op('JSLte', a=ms, b=b.const('f64', 0), offset=hold_lbl)
    sr = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=sr, a=b.call('ent.Army.get_supply', army), b=ms)
    fb.op('JSGte', a=sr, b=_ratio(fb, b, PCHAIN_SUP), offset=hold_lbl)
    fb.label(u)


def emit_pchain_stamp(fb, b, cx, order, done_lbl):
    """On `AIOrder.stop(order, Success)` for a Military `"Pillage"` order, stamp `PCHAIN[army] = now` on every
    surviving healthy (`lifeRatio >= RAID_LIFE`) and supplied (`supply >= PCHAIN_SUP * maxSupply`) combat army,
    and stamp `PCHAIN_FAC[fac] = now` if at least one army qualified so `aimod_raid` chains on the next `CHECK` tick."""
    u = _uid('pcs')
    ot = b.field(order, 'type')
    fb.op('JNull', reg=ot, offset=done_lbl)
    oix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=oix, value=ot)
    fb.op('JNotEq', a=oix, b=b.const('i32', MILITARY), offset=done_lbl)
    sa = b.cast(fb.get(order, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset=done_lbl)
    fb.op('JNotEq', a=b.call('String.__compare', sa, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0), offset=done_lbl)
    fac = b.call('logic.ai.AIOrder.get_faction', order)
    fb.op('JNull', reg=fac, offset=done_lbl)
    units = b.field(order, 'units')
    fb.op('JNull', reg=units, offset=done_lbl)
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    pm = _global_map(fb, b, cx, PCHAIN)
    life_min = _ratio(fb, b, RAID_LIFE)
    sup_min = _ratio(fb, b, PCHAIN_SUP)
    zero = b.const('f64', 0)
    zi = b.const('i32', 0)
    i, cnt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=zi)
    sr = fb.reg(cx.t('f64'))
    a = _army_loop(fb, b, units, b.field(units, 'length'), i, u + 'lp', u + 'dn')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=u + 'lp')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=life_min, offset=u + 'lp')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', a), offset=u + 'st')
    ms = b.call('ent.Army.get_maxSupply', a)
    fb.op('JSLte', a=ms, b=zero, offset=u + 'st')
    fb.op('SDiv', dst=sr, a=b.call('ent.Army.get_supply', a), b=ms)
    fb.op('JSLt', a=sr, b=sup_min, offset=u + 'lp')
    fb.label(u + 'st')
    b.call('haxe.ds.ObjectMap.set', pm, fb.dyn(a), fb.dyn(now))
    fb.op('Incr', dst=cnt)
    fb.op('JAlways', offset=u + 'lp')
    fb.label(u + 'dn')
    fb.op('JSLte', a=cnt, b=zi, offset=done_lbl)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, PCHAIN_FAC), fb.dyn(fac), fb.dyn(now))


def emit_pchain_tick(fb, b, cx, fac, t, skip_lbl):
    """Fast-pass tick gate for `raid_launch`: if `PCHAIN_FAC[fac]` is fresh (`0 <= t - ts < PCHAIN_T`), run on the
    fast `CHECK` (3s) cadence, clear `PCHAIN_FAC[fac]`, and return `True` (caller bypasses `RAID_GAP`); otherwise
    run on normal `START` (10s) cadence and return `False`."""
    u = _uid('pct')
    fast = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fast, value=False)
    pfm = _global_map(fb, b, cx, PCHAIN_FAC)
    pfv = b.call('haxe.ds.ObjectMap.get', pfm, fb.dyn(fac))
    fb.op('JNull', reg=pfv, offset=u + 'std')
    age = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=age, src=pfv)
    fb.op('Sub', dst=age, a=t, b=age)
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=u + 'clr')
    fb.op('JSGte', a=age, b=b.const('f64', PCHAIN_T), offset=u + 'clr')
    _tick(fb, b, cx, t, CHECK, skip_lbl)
    b.call('haxe.ds.ObjectMap.remove', pfm, fb.dyn(fac))
    fb.op('Bool', dst=fast, value=True)
    fb.op('JAlways', offset=u + 'done')
    fb.label(u + 'clr')
    b.call('haxe.ds.ObjectMap.remove', pfm, fb.dyn(fac))
    fb.label(u + 'std')
    _tick(fb, b, cx, t, START, skip_lbl)
    fb.label(u + 'done')
    return fast
