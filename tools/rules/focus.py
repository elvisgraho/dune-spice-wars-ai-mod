"""Group focus: which enemy a local group on one mission fights (docs/COMBAT-PUSH.md item 3). Whether contact warrants leaving
the route or the siege at all is aimod_leave's (rules/leave.py); this pass only chooses among the enemies that verdict lets
through, and who of the group goes.

aimod_focus(mil, dt), every FGRP_T s per faction. A group = the armies of one mission, across zone boundaries: the base-kill
campaign's armies (claimed within FGRP_CAMP_T s, around the faction's campaign base) and the armies of each Military order on a
structure in Engage / Action (around its target), all within FGRP_MEM_R of that structure M. Another fight of ours stays
independent (an army in no group keeps micro's per-zone focus). An army a flee, an emergency owner, a worm flee or the capture
leash holds is no member. Per group:
  - the enemies considered: visible, attackable (`canBeAttacked`), at war (or a neutral raider aimed at us), armed, within BK_ENGAGE_R of
    M, and hit-able by a member: the member's `aimod_leave` verdict is not a refusal, the engine's `Entity.canFightWith`
    and `AttackComponent.hasAnyEligibleAttackCombo` (plane Ground/Air/All, ignoring maxRange) hold, and its power against
    the enemy's armor is above zero. When
    we are occupying M (`SiegeComponent.getOccupierFaction == fac`), one eligible occupier (`occupiedStructure == M`, non-flying,
    preferring permanent `hasSafeRegen` with highest life; fallback nearest non-flying member within `CAPL_R` if none is in
    occupation range) is kept in `mocc` to hold the gauge while surplus occupiers remain in the attack pool; an active contest
    blocker (`contestingStructure == M`) gets positive unblock benefit even with low DPS, and non-contesting moving runners past
    `CAPL_R` are let go so pursuit does not conflict with `spos.py`'s capture leash or break occupation;
  - during a base assault, clear defenders in arrival order. Everyone who can land damage before the predicted kill joins.
    In a finish race, take the best army-killers relative to their siege power until the kill is quick or the gain too small.
    Kill time = the damage-weighted arrival of the detachment + the enemy's remaining
    health / its offensive potential (the engine's own `HPowerScore.offensivePotential` against the enemy's armor; armor is
    inside it). The observed health loss of the standing focus replaces the estimate when they differ by FGRP_OBS_K;
  - the benefit of killing it first = the damage it deals the group before M falls if we keep sieging, less the damage it
    deals while it is killed and M's own guns deal during the siege delay of the detachment. M's fall time is its health /
    the group's offensive potential against M (observed when the group sieged alone for FGRP_OBS_T s and the estimate is off).
    Rank by benefit per kill second in a finish race and by threat per kill second otherwise. The standing focus keeps its place unless a
    challenger is FGRP_STICK_K x better, it is invalid (gone from the list: dead, hidden, unattackable, out of reach, refused
    by aimod_leave: a retreat past the wave guard ends the chase) or unproductive (no health loss for FGRP_STALL_T s);
  - the winner's detachment gets the target (maps `fgt` army -> enemy, `fgs` -> pass time, `fgg` -> M) and an ArmyFight from
    this pass. Its accepted target and time suppress duplicate orders from micro. The `fgm` stamp protects siege specialists,
    occupiers and unassigned attackers in base range. A finish race can hold the entire group on M.
    An army that was assigned last pass and is not now gets ArmySiege on M at once (only while M's owner is neutral, ours or at war with us: a peace is not broken by it), except a protected marcher of the campaign still beyond BC_ARR_RING + BC_KS_AT of M: it goes on with the go's march to the ring.
Readers: micro.py (`focus_assigned` / `focus_held`: the assigned army's ArmyFight goes to the focus, a holder's is refused),
raze.py (an assigned army is fighting, never re-sent ArmySiege), strike.py (`focus_pref`: the group's focus is the strike's
target). Rows: `fgrp` (f, act set / keep / end, why, tgt, M, n members, na assigned, ttk, dc, dk, T = M's fall time) and
`fhit` (f, tgt, M, tf = s from the assignment to the first observed health loss, dl). Fails safe: in a trap."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.armyclaims import _emerg_held, _bk_target
from rules.commands import _do_on, _if_rejected
from rules.leave import can_hit_target, _atk_ignore_range_ref
from rules.world import _raider_vs

BIG = 1000000000  # "never": a time no estimate reaches
FK = ('t0', 'l0', 'lp', 'tp', 'hit', 'bl', 'bt', 'bq', 'bs')  # per-faction per-structure f64 state (maps `fk<name>`); `fktg` / `fkbn`: entities
FGRP_QUICK_T = 5.0       # s: lowered from 8.0 so melee/Sardaukar detachments burst down berserkers (H_Demo)
FGRP_RANK_TTK_MIN = 4.0  # s: clamp ttk denominator in benefit/ttk ranking so 1s low-HP spikes don't thrash focus
FGRP_LONGRANGE_R = 80.0  # main-base gun range: long-range artillery (> 80) stays pinned on M in base-kill attacks
FGRP_RACE_HP = 0.18      # structure lifeRatio at or below which finish-race may ignore defenders (if survivable)
FGRP_RACE_T = 18.0       # s: structure fall time Tb at or below which finish-race may ignore defenders (if survivable)
FGRP_RACE_HP_HYST = 0.12 # tighter lifeRatio threshold when already fighting a standing focus rtg (anti-flip-flop)
FGRP_RACE_T_HYST = 12.0  # s: tighter Tb threshold when already fighting a standing focus rtg (anti-flip-flop)
FGRP_RACE_DIST = 95.0    # closest group member must be within this of M for Tb (no walk time) to trigger finish-race
FGRP_RACE_SCAN_R = 150.0 # enemy distance from M counted in finish-race survival check (edps + BG) * Tb < GL * FGRP_RACE_SURV
FGRP_RACE_SURV = 0.45    # abort finish-race if ignoring defenders + M's guns deals >= this share of group life GL
FGRP_INSTANT_HP = 0.06   # Main Base lifeRatio at or below which (with Tb <= FGRP_INSTANT_T) instant faction-kill overrides survival
FGRP_INSTANT_T = 6.0     # s: Main Base fall time for instant faction-kill override
FGRP_CONTEST_R = 90.0    # enemy within this distance of ANY group member is actively contesting our army (non-base orders)
FGRP_INCOMING_R = 115.0  # moving incoming enemy or standing focus rtg hysteresis reach from ANY group member
FGRP_JOIN_MAX_T = 6.0    # s: in !finish_race non-at_base defender crush, frontline fighters within this walk time join
FGRP_BASE_JOIN_T = 4.5   # s: when at_base, only nearby frontline fighters join (far-side siege units stay on M)
FGRP_AMP_PIN_R = 75.0    # struct_amp_units (C_Special) pin to non-Main-Base M within burn + approach proximity (center-to-center; Carthag firing dist 35.3-58.5u)
FGRP_AMP_APPROACH_R = 145.0  # struct_amp_units (C_Special) pin to enemy Main Base inside missile/staging-ring approach so 1-armor flamers rush to burn range instead of brawling under missiles
FGRP_VIP_NEAR_R = 35.0   # enemy within this distance of an mamp flamer gets VIP-protection priority
FGRP_VIP_BOOST = 1.8     # effective dpsc multiplier for enemies targeting/diving mamp flamers or mart artillery (below FGRP_BASE_STICK_K so VIP flicker never thrashes focus)
FGRP_MELEE_R = 20.0      # attackRange at or below which a diver targeting artillery unpins that artillery unit
FGRP_SIEGE_AT_R = 95.0   # base-kill group is ALREADY at M when closest member dmemM <= this (matches BREACH_R)
FGRP_BASE_ENG_R = 75.0   # matches BASE_HIT_R: breached base-assault max enemy dist from M to engage unprovoked
FGRP_BASE_FIRE_R = 85.0  # breached base-assault max enemy dist from M even when actively targeting a group member (xtgt)
FGRP_BASE_UNIT_R = 55.0  # breached base-assault max enemy dist from our unit (and max per-member pull dist dm when at_base)
FGRP_BASE_RTG_UNIT_R = 65.0  # small dmin hysteresis for standing focus rtg at base so brief step-backs don't drop focus
FGRP_PREBREACH_M = 75.0  # before breach establishes (n_in95 < 4 or n_in75 < 3), only engage defenders inside BASE_HIT_R ...
FGRP_BODYBLOCK_R = 30.0  # ... or directly blocking within this of our units inside FGRP_SIEGE_AT_R (95u)
FGRP_DROP_ENG_R = 75.0   # tighter perimeter when a friendly Supply Drop (DROP_ZONES) is active on M's zone
FGRP_HOLD_T = 8.0        # s: minimum focus-hold window during base assault before switching off a live standing focus rtg
FGRP_HOLD_LOCK_K = 10.0  # score multiplier for standing focus rtg during FGRP_HOLD_T (stops melee thrashing under base guns)
FGRP_BASE_STICK_K = 2.5  # post-hold stickiness multiplier for standing focus rtg during base assault
FGRP_BREACH_N95 = 4      # matches opsbrain/fieldops.py BK_OP_MIN_ARMIES
FGRP_BREACH_N75 = 3      # matches opsbrain/fieldops.py BK_OP_MIN_HIT
FGRP_BREACH_DEF_R = 105.0  # local defender scan radius around M for sabotage / high-advantage base-burn
FGRP_SAB_DUR = 90.0      # s: MDefenseSabotage duration (matches casting.OPS_DUR)
FGRP_SAB_SURV = 0.65     # survivable sabotage base-burn threshold: (edps_loc + BG) * Tb < GL * FGRP_SAB_SURV
FGRP_SAB_MAX_T = 85.0    # s: max Tb for sabotage base-burn (within 90s MDefenseSabotage window)
FGRP_ADV_SURV = 0.50     # survivable non-sabotage high-advantage base-burn threshold (n >= 2 * ndef, n >= 6)
FGRP_ADV_MAX_T = 45.0    # s: max Tb for non-sabotage high-advantage base-burn


def _siege_artillery_units():
    """Ground unit ids carrying HeavyDemo_Trait (data-derived from game_rows; vanilla: {'C_Drone', 'C_Drone_Deployed'})."""
    units = {u['id']: u for u in game_rows('unit', False)}
    out = set()
    for uid, u in units.items():
        traits_u = set()
        x, seen = u, set()
        while x is not None and x['id'] not in seen:
            seen.add(x['id'])
            for te in x.get('traits') or []:
                if te.get('ref'):
                    traits_u.add(te['ref'])
            x = units.get(x.get('inherits'))
        if 'HeavyDemo_Trait' in traits_u and 'AirToGround_Trait' not in traits_u:
            out.add(uid)
    return out


def struct_amp_units():
    """Unit ids whose trait applies a damage-received amplifier to any fight target (including structures):
    attribute `Unit_FightTarget_OnDamage_ApplyTTrait` (not `OnDamageUnit`) whose target/chained trait grants
    positive `Entity_DamageReceived_ARatio` (data-derived from game_rows; vanilla: {'C_Special'})."""
    units = {u['id']: u for u in game_rows('unit', False)}
    traits = {t['id']: t for t in game_rows('trait', False)}

    def amplifies(tid, seen=None):
        seen = set() if seen is None else seen
        if not tid or tid in seen or tid not in traits:
            return False
        seen.add(tid)
        for a in traits[tid].get('attributes') or []:
            if a.get('ref') == 'Entity_DamageReceived_ARatio' and (a.get('val') or 0) > 0:
                return True
            sub = (a.get('target') or {}).get('trait')
            if sub and amplifies(sub, seen):
                return True
        return False

    out = set()
    for uid, u in units.items():
        x, seen_u = u, set()
        while x is not None and x['id'] not in seen_u:
            seen_u.add(x['id'])
            for te in x.get('traits') or []:
                tr = traits.get(te.get('ref')) or {}
                for a in tr.get('attributes') or []:
                    if a.get('ref') == 'Unit_FightTarget_OnDamage_ApplyTTrait':
                        if amplifies((a.get('target') or {}).get('trait')):
                            out.add(uid)
            x = units.get(x.get('inherits'))
    return out


def _newmap(fb, b, cx):
    """A fresh local haxe.ds.ObjectMap."""
    r = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('New', dst=r)
    v = fb.reg(cx.t('void'))
    fb.op('Call1', dst=v, fun=cx.fn('haxe.ds.$ObjectMap.__constructor__').findex.value, arg0=r)
    return r


def _strike_active(fb, b, cx, be, no):
    """Fall through when base `be`'s current go has committed its strike (`bks.STRIKE >= bks.GO`); else jump to `no`."""
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be))
    fb.op('JNull', reg=sv, offset=no)
    gv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO), fb.dyn(be))
    fb.op('JNull', reg=gv, offset=no)
    sq, gq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sq, src=sv)
    fb.op('SafeCast', dst=gq, src=gv)
    fb.op('JSLt', a=sq, b=gq, offset=no)


def focus_assigned(fb, b, cx, fac, army, t, fce, no):
    """Fall through with the Entity register `fce` = the target the group pass gave `army` (maps `fgt` / `fgs`: this pass or the
    last, FGRP_FRESH_T s) when it is still alive, visible and attackable; jump to `no` otherwise."""
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'fgt'), fb.dyn(army))
    fb.op('JNull', reg=v, offset=no)
    q = _age(fb, b, cx, _global_map(fb, b, cx, 'fgs'), army, t, no)
    fb.op('JSGt', a=q, b=b.const('f64', FGRP_FRESH_T), offset=no)
    fb.op('SafeCast', dst=fce, src=v)
    fb.op('JNull', reg=fce, offset=no)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', fce), offset=no)
    fb.op('JTrue', cond=b.call('ent.Entity.isTransported', fce), offset=no)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', fce, fac), offset=no)
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', fce, fac), offset=no)
    can_hit_target(fb, b, cx, army, fce, no)


def focus_sent(fb, b, cx, army, target, t, skip):
    """Skip a duplicate order only for the same army and the same recently accepted target."""
    send = _uid('fgsend')
    last = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'fgsent'), fb.dyn(army))
    fb.op('JNotEq', a=last, b=fb.dyn(target), offset=send)
    age = _age(fb, b, cx, _global_map(fb, b, cx, 'fgsn'), army, t, send)
    fb.op('JSLt', a=age, b=b.const('f64', FGRP_RESEND_T), offset=skip)
    fb.label(send)


def focus_held(fb, b, cx, army, t, no):
    """Fall through when the group pass stamped `army` as holding its siege (map `fgm`, FGRP_FRESH_T s); jump to `no` otherwise."""
    q = _age(fb, b, cx, _global_map(fb, b, cx, 'fgm'), army, t, no)
    fb.op('JSGt', a=q, b=b.const('f64', FGRP_FRESH_T), offset=no)


def focus_pref(fb, b, cx, fac, m, x, dn, zero):
    """Strike: when enemy `x` is the standing focus of the group on structure `m` (map `fktg` of the faction), `dn` (the nearest
    distance so far) becomes zero so no other enemy replaces it."""
    no = _uid('fpf')
    v = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'fktg', fac), fb.dyn(m))
    fb.op('JNull', reg=v, offset=no)
    fb.op('JNotEq', a=v, b=fb.dyn(x), offset=no)
    fb.op('Mov', dst=dn, src=zero)
    fb.label(no)


def build_focus(cx, helpers):
    """aimod_focus(mil, dt) (see the module doc)."""
    from rules.micro import flee_owned  # lazy: micro.py reads this module's helpers
    from rules.bkcamp.shared import BC_ARR_RING, BC_KS_AT  # lazy: shared.py imports micro, which imports this module
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    state = _state(fb, b, cx)
    t = b.field(state, 'time')
    _tick(fb, b, cx, t, FGRP_T, 'end')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    armies = b.field(state, 'armies')
    fb.op('JNull', reg=armies, offset='end')
    my_armies, mlen = _my_armies(fb, b, fac, 'end')
    fgt, fgs, fgm, fgg, fgr, fgsn, fgp = (_global_map(fb, b, cx, n) for n in ('fgt', 'fgs', 'fgm', 'fgg', 'fgr', 'fgsn', 'fgp'))
    fgsent = _global_map(fb, b, cx, 'fgsent')
    fk = {n: _fac_map(fb, b, cx, 'fk' + n, fac) for n in FK + ('tg', 'bn')}
    zero, one = b.const('f64', 0), b.const('f64', 1)
    big = b.const('f64', BIG)
    ref_t = cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value
    noref = fb.reg(ref_t)
    fb.op('Null', dst=noref)
    cfw_t = cx.code.types[cx.fn('ent.Entity.canFightWith').type.value].definition.args[2].value
    cfref = fb.reg(cfw_t)
    fb.op('Null', dst=cfref)
    atkref = _atk_ignore_range_ref(fb, cx)
    nul_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=nul_e)

    def ops(st, armor):
        return b.call('$HPowerScore.offensivePotential', st, armor)

    def fmap_get(name, key, dst=None, missing='end'):
        return _map_val(fb, b, cx, fk[name], key, missing, dst)

    # ---- pass 0: last pass's assignments are remembered (`fgr` army -> its structure: released below unless assigned again), then all stamps cleared
    k0 = fb.reg(cx.t('i32'))
    a0 = _army_loop(fb, b, my_armies, mlen, k0, 'p0', 'p0d')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', fgt, fb.dyn(a0)), offset='p0n')
    gv0 = b.call('haxe.ds.ObjectMap.get', fgg, fb.dyn(a0))
    fb.op('JNull', reg=gv0, offset='p0n')
    b.call('haxe.ds.ObjectMap.set', fgr, fb.dyn(a0), gv0)
    fb.label('p0n')
    for mp in (fgt, fgs, fgm):
        b.call('haxe.ds.ObjectMap.remove', mp, fb.dyn(a0))
    fb.op('JAlways', offset='p0')
    fb.label('p0d')

    amp_kinds = sorted(struct_amp_units())
    art_kinds = sorted(_siege_artillery_units())

    def group(tag, units, M, order):
        """One group of our armies `units` (an ArrayObj of ent.Army) on structure `M`; `order`: its AIOrder or None (the campaign)."""
        u = _uid('fg' + tag)
        E = lambda s: u + s  # noqa: E731
        ulen = b.field(units, 'length')
        fb.op('JNull', reg=M, offset=E('e'))
        fb.op('JTrue', cond=b.call('ent.Entity.isDead', M), offset=E('e'))
        ML, GL, GAw, SD, BG, Tb, GA = (fb.reg(cx.t('f64')) for _ in range(7))
        fb.op('Mov', dst=ML, src=b.field(M, 'life'))
        barm = b.call('ent.Entity.get_armor', M)
        for r_ in (GL, GAw, SD, BG):
            fb.op('Mov', dst=r_, src=zero)
        # the structure's standing record (state per faction and structure)
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', fk['t0'], fb.dyn(M)), offset=E('rh'))
        for name, val in (('t0', t), ('l0', zero), ('lp', zero), ('tp', t), ('hit', zero), ('bl', ML), ('bt', t), ('bq', zero), ('bs', zero)):
            b.call('haxe.ds.ObjectMap.set', fk[name], fb.dyn(M), fb.dyn(val))
        fb.label(E('rh'))
        if order is not None:
            # Engine occupation state (SiegeComponent.updateOccupyingArmies / updateOccupationContenders):
            # occupation range is post-radius 20 (`occupiedStructure == M` / `contestingStructure == M`), not CAPL_R=60.
            our_occ, occ_cont = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
            fb.op('Bool', dst=our_occ, value=False)
            fb.op('Bool', dst=occ_cont, value=False)
            oms = fb.reg(cx.t('ent.Structure'))
            fb.op('Null', dst=oms)
            oms_ = b.as_a(M, 'ent.Structure', E('os_d'))
            fb.op('Mov', dst=oms, src=oms_)
            osg_ = b.field(oms_, 'siege')
            fb.op('JNull', reg=osg_, offset=E('os_d'))
            fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', osg_), b=fac, offset=E('os_d'))
            fb.op('Bool', dst=our_occ, value=True)
            fb.op('Mov', dst=occ_cont, src=b.field(osg_, 'contested'))
            fb.label(E('os_d'))
            keep_a, keep_p, keep_f = (fb.reg(cx.t('ent.Army')) for _ in range(3))
            fb.op('Null', dst=keep_a)
            fb.op('Null', dst=keep_p)
            fb.op('Null', dst=keep_f)
            keep_l, keep_pl, keep_fd = (fb.reg(cx.t('f64')) for _ in range(3))
            fb.op('Mov', dst=keep_l, src=b.const('f64', -1))
            fb.op('Mov', dst=keep_pl, src=b.const('f64', -1))
            fb.op('Mov', dst=keep_fd, src=big)
        # ---- our side: the members
        mem = _new_array(fb, b, cx)
        ms, mob, mocc, mmem = (_newmap(fb, b, cx) for _ in range(4))
        dmemM = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=dmemM, src=big)
        if order is None:
            mamp, mart = _newmap(fb, b, cx), _newmap(fb, b, cx)
            nfront, n_in95, n_in75 = (fb.reg(cx.t('i32')) for _ in range(3))
            for r_ in (nfront, n_in95, n_in75):
                fb.op('Mov', dst=r_, src=b.const('i32', 0))
            amp_pin_r = fb.reg(cx.t('f64'))
            fb.op('Mov', dst=amp_pin_r, src=b.const('f64', FGRP_AMP_PIN_R))
            mb_s = b.as_a(M, 'ent.Structure', E('mb_d'))
            fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', mb_s), offset=E('mb_d'))
            fb.op('Mov', dst=amp_pin_r, src=b.const('f64', FGRP_AMP_APPROACH_R))
            fb.label(E('mb_d'))
        n = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=n, src=b.const('i32', 0))
        ki = fb.reg(cx.t('i32'))
        a = _army_loop(fb, b, units, ulen, ki, E('m'), E('md'))
        fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset=E('m'))
        ae = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=ae, src=a)
        held = fb.reg(cx.t('bool'))
        fb.op('Call1', dst=held, fun=helpers['wormonly'], arg0=ae)
        fb.op('JTrue', cond=held, offset=E('m'))
        fb.op('Bool', dst=held, value=False)
        _emerg_held(fb, b, cx, a, held, E('ne1'))
        fb.op('JAlways', offset=E('m'))
        fb.label(E('ne1'))
        flee_owned(fb, b, cx, a, t, E('ne2'))
        fb.op('JAlways', offset=E('m'))
        fb.label(E('ne2'))
        flee_owned(fb, b, cx, a, t, E('ne3'), ('clt', 'clx', 'cly'))  # the capture leash's walk-back
        fb.op('JAlways', offset=E('m'))
        fb.label(E('ne3'))
        dmM = b.call('ent.Entity.getDistTo', ae, M)
        fb.op('JSGt', a=dmM, b=b.const('f64', FGRP_MEM_R), offset=E('m'))
        stt = b.call('$HCombatStats.unitCombatStats', a)
        fb.op('JNull', reg=stt, offset=E('m'))
        life, arm, ob = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Mov', dst=life, src=b.field(ae, 'life'))
        fb.op('JSLte', a=life, b=zero, offset=E('m'))
        fb.op('Mov', dst=arm, src=b.call('ent.Entity.get_armor', ae))
        fb.op('Mov', dst=ob, src=ops(fb.dyn(stt), barm))
        b.call('haxe.ds.ObjectMap.set', mmem, fb.dyn(a), fb.dyn(one))
        fb.op('JSGte', a=dmM, b=dmemM, offset=E('dmm'))
        fb.op('Mov', dst=dmemM, src=dmM)
        fb.label(E('dmm'))
        if order is None:
            fb.op('JSGt', a=dmM, b=b.const('f64', FGRP_SIEGE_AT_R), offset=E('nb95'))
            fb.op('Incr', dst=n_in95)
            fb.op('JSLte', a=dmM, b=b.const('f64', FGRP_BASE_ENG_R), offset=E('nb75'))
            fb.op('JNotEq', a=b.call('ent.Entity.getFightingTarget', ae), b=M, offset=E('nb95'))
            fb.label(E('nb75'))
            fb.op('Incr', dst=n_in75)
            fb.label(E('nb95'))
        if order is not None:
            # When we are occupying M, retain one eligible occupier (`occupiedStructure == M`, non-flying; preferring
            # permanent `hasSafeRegen` and highest life so the keeper survives) instead of blanketing every army within
            # CAPL_R. Surplus eligible occupiers stay in the attack pool so the smallest effective detachment can clear a
            # contest blocker. Fallback when no member is currently in occupation range: keep the nearest non-flying
            # member within CAPL_R so `release.py` rejoin can restore occupation without focus pulling it away.
            fb.op('JFalse', cond=our_occ, offset=E('nocc'))
            fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset=E('nocc'))
            fb.op('JNotEq', a=b.field(a, 'occupiedStructure'), b=oms, offset=E('kfb'))
            fb.op('JSLte', a=life, b=keep_l, offset=E('kp'))
            fb.op('Mov', dst=keep_l, src=life)
            fb.op('Mov', dst=keep_a, src=a)
            fb.label(E('kp'))
            fb.op('JFalse', cond=b.call('ent.Unit.hasSafeRegen', a), offset=E('nocc'))
            fb.op('JSLte', a=life, b=keep_pl, offset=E('nocc'))
            fb.op('Mov', dst=keep_pl, src=life)
            fb.op('Mov', dst=keep_p, src=a)
            fb.op('JAlways', offset=E('nocc'))
            fb.label(E('kfb'))
            fb.op('JSGt', a=dmM, b=b.const('f64', CAPL_R), offset=E('nocc'))
            fb.op('JSGte', a=dmM, b=keep_fd, offset=E('nocc'))
            fb.op('Mov', dst=keep_fd, src=dmM)
            fb.op('Mov', dst=keep_f, src=a)
            fb.label(E('nocc'))
        else:
            # Classify siege specialists for base-kill attacks:
            # - mart: long-range artillery (attackRange > 80, deployed canUndeploy, or ground HeavyDemo_Trait C_Drone*)
            # - mamp: structure damage amplifiers (e.g. Corrino C_Special Incinerators)
            # Artillery starts pinned in mocc; flamers pin to M within amp_pin_r (145u on enemy Main Base so 1-armor
            # flamers rush into ~50u burn range instead of brawling under missiles; 75u otherwise). fgm is stamped at verdict.
            fb.op('JSGt', a=b.call('ent.Entity.get_attackRange', ae), b=b.const('f64', FGRP_LONGRANGE_R), offset=E('part'))
            fb.op('JTrue', cond=b.call('ent.Unit.canUndeploy', a), offset=E('part'))
            if art_kinds or amp_kinds:
                ak = b.cast(fb.get(a, 'kind'), 'String')
                fb.op('JNull', reg=ak, offset=E('pfront'))
                for sk in art_kinds:
                    fb.op('JEq', a=b.call('String.__compare', ak, fb.dyn(fb.string(sk))), b=b.const('i32', 0), offset=E('part'))
                for sk in amp_kinds:
                    fb.op('JEq', a=b.call('String.__compare', ak, fb.dyn(fb.string(sk))), b=b.const('i32', 0), offset=E('pamp'))
            fb.label(E('pfront'))
            fb.op('Incr', dst=nfront)
            fb.op('JAlways', offset=E('namp'))
            fb.label(E('part'))
            b.call('haxe.ds.ObjectMap.set', mart, fb.dyn(a), fb.dyn(one))
            b.call('haxe.ds.ObjectMap.set', mocc, fb.dyn(a), fb.dyn(one))
            fb.op('JAlways', offset=E('namp'))
            fb.label(E('pamp'))
            b.call('haxe.ds.ObjectMap.set', mamp, fb.dyn(a), fb.dyn(one))
            fb.op('JSGt', a=dmM, b=amp_pin_r, offset=E('namp'))
            b.call('haxe.ds.ObjectMap.set', mocc, fb.dyn(a), fb.dyn(one))
            fb.label(E('namp'))
        fb.op('Incr', dst=n)
        fb.op('Add', dst=GL, a=GL, b=life)
        fb.op('Mul', dst=arm, a=arm, b=life)
        fb.op('Add', dst=GAw, a=GAw, b=arm)
        fb.op('Add', dst=SD, a=SD, b=ob)
        b.call('haxe.ds.ObjectMap.set', ms, fb.dyn(a), fb.dyn(stt))
        b.call('haxe.ds.ObjectMap.set', mob, fb.dyn(a), fb.dyn(ob))
        b.call('hl.types.ArrayObj.push', mem, fb.dyn(a))
        b.call('haxe.ds.ObjectMap.set', fgp, fb.dyn(a), fb.dyn(t))  # a member of a group this pass (released below if not assigned)
        fb.op('JAlways', offset=E('m'))
        fb.label(E('md'))
        if order is not None:
            fb.op('JFalse', cond=our_occ, offset=E('kdone'))
            fb.op('JNull', reg=keep_p, offset=E('kuse'))
            fb.op('Mov', dst=keep_a, src=keep_p)
            fb.label(E('kuse'))
            fb.op('JNotNull', reg=keep_a, offset=E('kset'))
            fb.op('JNull', reg=keep_f, offset=E('kdone'))
            fb.op('Mov', dst=keep_a, src=keep_f)
            fb.label(E('kset'))
            b.call('haxe.ds.ObjectMap.set', mocc, fb.dyn(keep_a), fb.dyn(one))
            fb.label(E('kdone'))
        rtg = fb.reg(cx.t('ent.Entity'))  # the standing focus (null: none)
        fb.op('Null', dst=rtg)
        rv = b.call('haxe.ds.ObjectMap.get', fk['tg'], fb.dyn(M))
        fb.op('JNull', reg=rv, offset=E('rt'))
        fb.op('SafeCast', dst=rtg, src=rv)
        fb.label(E('rt'))
        dropped = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=dropped, value=False)
        fb.op('JSLte', a=n, b=b.const('i32', 0), offset=E('nh2'))
        fb.op('JSLte', a=GL, b=zero, offset=E('nh2'))
        fb.op('SDiv', dst=GA, a=GAw, b=GL)
        # M's fall time: health / the group's damage on it; a neutralised structure has no fall: the damage horizon
        quiet = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=quiet, value=True)
        fb.op('JNull', reg=rtg, offset=E('q'))
        fb.op('Bool', dst=quiet, value=False)
        fb.label(E('q'))
        fb.op('Mov', dst=Tb, src=b.const('f64', HORIZON))
        fb.op('JSLte', a=ML, b=zero, offset=E('tb'))
        fb.op('Mov', dst=Tb, src=big)
        fb.op('JSLte', a=SD, b=zero, offset=E('tb'))
        fb.op('SDiv', dst=Tb, a=ML, b=SD)
        # observed: the structure's health loss over a window the group sieged alone replaces the estimate when it is off
        dtb, rate, qq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fmap_get('bt', M, dtb, E('tb'))
        fb.op('Sub', dst=dtb, a=t, b=dtb)
        fb.op('JSLt', a=dtb, b=b.const('f64', FGRP_OBS_T), offset=E('tb'))
        fmap_get('bl', M, rate, E('tb'))
        fb.op('Sub', dst=rate, a=rate, b=ML)
        fb.op('SDiv', dst=rate, a=rate, b=dtb)
        fmap_get('bq', M, qq, E('tb'))
        fb.op('JSLte', a=rate, b=zero, offset=E('ob'))
        fb.op('JSLte', a=qq, b=zero, offset=E('ob'))
        fb.op('JFalse', cond=quiet, offset=E('ob'))
        fb.op('Mul', dst=qq, a=rate, b=b.const('f64', FGRP_OBS_K))
        fb.op('JSLt', a=qq, b=SD, offset=E('obs'))  # the group does K x less than it should
        fb.op('Mul', dst=qq, a=SD, b=b.const('f64', FGRP_OBS_K))
        fb.op('JSGte', a=qq, b=rate, offset=E('ob'))
        fb.label(E('obs'))
        fb.op('SDiv', dst=Tb, a=ML, b=rate)
        fb.label(E('ob'))
        b.call('haxe.ds.ObjectMap.set', fk['bl'], fb.dyn(M), fb.dyn(ML))
        b.call('haxe.ds.ObjectMap.set', fk['bt'], fb.dyn(M), fb.dyn(t))
        fb.op('Mov', dst=qq, src=zero)
        fb.op('JFalse', cond=quiet, offset=E('bq'))
        fb.op('Mov', dst=qq, src=one)
        fb.label(E('bq'))
        b.call('haxe.ds.ObjectMap.set', fk['bq'], fb.dyn(M), fb.dyn(qq))
        fb.label(E('tb'))
        # M's guns (a main base's missiles, a village's batteries) against the group's weighted armor
        ms_ = b.as_a(M, 'ent.Structure', E('bg'))
        sts = b.call('$HCombatStats.structureCombatStats', ms_)
        fb.op('JNull', reg=sts, offset=E('bg'))
        si = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=si, src=b.const('i32', 0))
        hq = fb.reg(cx.t('f64'))
        b.loop_head(E('bgl'))
        fb.op('JSGte', a=si, b=b.field(sts, 'length'), offset=E('bg'))
        sst = b.call('hl.types.ArrayObj.getDyn', sts, si)
        fb.op('Incr', dst=si)
        fb.op('JNull', reg=sst, offset=E('bgl'))
        fb.op('SafeCast', dst=hq, src=fb.get(sst, 'health'))
        fb.op('JSGt', a=hq, b=zero, offset=E('bgl'))  # militia squads: not guns
        fb.op('Add', dst=BG, a=BG, b=ops(sst, GA))
        fb.op('JAlways', offset=E('bgl'))
        fb.label(E('bg'))
        # ---- finish-race assessment (ALL structures: Main Bases and Villages, with hysteresis + survival check):
        # Stay locked on M and ignore defenders ONLY when M still has life (ML > 0), is genuinely about to fall
        # (tighter bar when already fighting a standing focus rtg -> anti-flip-flop), AND our group survives
        # contesting/incoming enemies + M's guns long enough to finish M: (edps + BG) * Tb < GL * FGRP_RACE_SURV.
        finish_race = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=finish_race, value=False)
        fb.op('JSLte', a=ML, b=zero, offset=E('fr_d'))
        lrM = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=lrM, src=b.call('ent.Entity.get_lifeRatio', M))
        rhp, rt_ = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Mov', dst=rhp, src=b.const('f64', FGRP_RACE_HP))
        fb.op('Mov', dst=rt_, src=b.const('f64', FGRP_RACE_T))
        fb.op('JNull', reg=rtg, offset=E('fr_h'))
        fb.op('Mov', dst=rhp, src=b.const('f64', FGRP_RACE_HP_HYST))
        fb.op('Mov', dst=rt_, src=b.const('f64', FGRP_RACE_T_HYST))
        fb.label(E('fr_h'))
        fb.op('JSLte', a=lrM, b=rhp, offset=E('fr_c'))
        fb.op('JSGt', a=dmemM, b=b.const('f64', FGRP_RACE_DIST), offset=E('fr_d'))
        fb.op('JSGt', a=Tb, b=rt_, offset=E('fr_d'))
        fb.label(E('fr_c'))
        if order is None:
            # Instant Main Base kill (<= 6% HP and <= 6s): eliminating M kills the enemy faction immediately
            fb.op('JSGt', a=lrM, b=b.const('f64', FGRP_INSTANT_HP), offset=E('fr_s'))
            fb.op('JSGt', a=Tb, b=b.const('f64', FGRP_INSTANT_T), offset=E('fr_s'))
            fb.op('Bool', dst=finish_race, value=True)
            fb.op('JAlways', offset=E('fr_p'))
            fb.label(E('fr_s'))
        def vis_enemy(ar, er, loop, tag):
            """Keep `ar` / `er` only if it is a live-owner at-war (or targeting raider) visible, attackable non-harvester."""
            fb.op('Mov', dst=er, src=ar)
            eo = b.call('ent.Entity.get_owner', ar)
            fb.op('JNotNull', reg=eo, offset=E(tag + 'ow'))
            _raider_vs(fb, b, ar, fac, E(tag + 'ok'), loop)
            fb.label(E(tag + 'ow'))
            fb.op('JEq', a=eo, b=fac, offset=loop)
            fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, eo), offset=loop)
            fb.label(E(tag + 'ok'))
            fb.op('JNotNull', reg=b.field(ar, 'harvestComponent'), offset=loop)
            fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', er, fac), offset=loop)
            fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', er, fac), offset=loop)

        edps, efq, efl = (fb.reg(cx.t('f64')) for _ in range(3))
        efi = fb.reg(cx.t('i32'))
        efxe = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=edps, src=zero)
        efx = _army_loop(fb, b, armies, b.field(armies, 'length'), efi, E('ef'), E('efd'))
        vis_enemy(efx, efxe, E('ef'), 'ef')
        fb.op('JSLte', a=b.field(efxe, 'life'), b=zero, offset=E('ef'))
        efdm = b.call('ent.Entity.getDistTo', efxe, M)
        fb.op('JSLte', a=efdm, b=b.const('f64', FGRP_RACE_SCAN_R), offset=E('efin'))
        efft = b.call('ent.Entity.getFightingTarget', efxe)
        fb.op('JNull', reg=efft, offset=E('ef'))
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mmem, fb.dyn(efft)), offset=E('ef'))
        fb.label(E('efin'))
        efst = b.call('$HCombatStats.unitCombatStats', efx)
        fb.op('JNull', reg=efst, offset=E('ef'))
        fb.op('Add', dst=edps, a=edps, b=ops(fb.dyn(efst), GA))
        fb.op('JAlways', offset=E('ef'))
        fb.label(E('efd'))
        fb.op('Add', dst=efq, a=edps, b=BG)
        fb.op('Mul', dst=efq, a=efq, b=Tb)
        fb.op('Mul', dst=efl, a=GL, b=b.const('f64', FGRP_RACE_SURV))
        fb.op('JSGte', a=efq, b=efl, offset=E('fr_d'))
        fb.op('Bool', dst=finish_race, value=True)
        fb.label(E('fr_p'))
        if order is None:
            # In a true base race, pin all struct_amp_units to M regardless of distance
            bri = fb.reg(cx.t('i32'))
            bra = _army_loop(fb, b, mem, b.field(mem, 'length'), bri, E('brm'), E('fr_d'))
            fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mamp, fb.dyn(bra)), offset=E('brm'))
            b.call('haxe.ds.ObjectMap.set', mocc, fb.dyn(bra), fb.dyn(one))
            fb.op('JAlways', offset=E('brm'))
        fb.label(E('fr_d'))
        if order is None:
            # Unpin mamp flamers when !finish_race and no frontline screen remains (avoid fhold-freezing sole survivors).
            fb.op('JTrue', cond=finish_race, offset=E('unp_d'))
            fb.op('JSGt', a=nfront, b=b.const('i32', 0), offset=E('unp_d'))
            upi = fb.reg(cx.t('i32'))
            upa = _army_loop(fb, b, mem, b.field(mem, 'length'), upi, E('unp'), E('unp_d'))
            fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mamp, fb.dyn(upa)), offset=E('unp'))
            b.call('haxe.ds.ObjectMap.remove', mocc, fb.dyn(upa))
            fb.op('JAlways', offset=E('unp'))
            fb.label(E('unp_d'))
            # Main-base siege state: track at_base (dmemM <= 95), active MDefenseSabotage (barm < 0 or BREACH_CAST
            # within 90s), established breach (n_in95 >= 4 & n_in75 >= 3, matching _bk_wave_arrival), and burn_base
            # (hold the entire assault pack on M during an advantageous/survivable sabotage or high-advantage breach).
            at_base, has_drop, sab_active, breached, burn_base = (fb.reg(cx.t('bool')) for _ in range(5))
            for r_ in (at_base, has_drop, sab_active, breached, burn_base):
                fb.op('Bool', dst=r_, value=False)
            fb.op('JSGt', a=dmemM, b=b.const('f64', FGRP_SIEGE_AT_R), offset=E('ab_d'))
            fb.op('Bool', dst=at_base, value=True)
            fb.label(E('ab_d'))
            fb.op('JSGte', a=barm, b=zero, offset=E('sab_c'))
            fb.op('Bool', dst=sab_active, value=True)
            fb.op('JAlways', offset=E('sab_d'))
            fb.label(E('sab_c'))
            sbv_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.BREACH_CAST), fb.dyn(M))
            fb.op('JNull', reg=sbv_, offset=E('sab_d'))
            fb.op('SafeCast', dst=efq, src=sbv_)
            fb.op('Sub', dst=efq, a=t, b=efq)
            fb.op('JSLt', a=efq, b=zero, offset=E('sab_d'))
            fb.op('JSGte', a=efq, b=b.const('f64', FGRP_SAB_DUR), offset=E('sab_d'))
            fb.op('Bool', dst=sab_active, value=True)
            fb.label(E('sab_d'))
            fb.op('JSLt', a=n_in95, b=b.const('i32', FGRP_BREACH_N95), offset=E('br_f'))
            fb.op('JSLt', a=n_in75, b=b.const('i32', FGRP_BREACH_N75), offset=E('br_f'))
            fb.op('Bool', dst=breached, value=True)
            fb.op('JAlways', offset=E('br_d'))
            fb.label(E('br_f'))
            fb.op('JFalse', cond=at_base, offset=E('br_d'))
            fb.op('JTrue', cond=sab_active, offset=E('br_y'))
            fb.op('JSGte', a=n, b=b.const('i32', FGRP_BREACH_N95), offset=E('br_d'))
            fb.label(E('br_y'))
            fb.op('Bool', dst=breached, value=True)
            fb.label(E('br_d'))
            fb.op('JFalse', cond=at_base, offset=E('sd_d'))
            sdz_ = b.call('ent.Entity.get_zone', M)
            fb.op('JNull', reg=sdz_, offset=E('sd_d'))
            sdv_ = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, bks.DROP_ZONES, fac), fb.dyn(sdz_))
            fb.op('JNull', reg=sdv_, offset=E('sd_d'))
            fb.op('SafeCast', dst=efq, src=sdv_)
            fb.op('JSLte', a=efq, b=t, offset=E('sd_d'))
            fb.op('Bool', dst=has_drop, value=True)
            fb.label(E('sd_d'))
            # Sabotage / high-advantage base-burn: hold assault pack on M during advantageous/survivable breach
            fb.op('JFalse', cond=breached, offset=E('bb_d'))
            fb.op('JSLte', a=ML, b=zero, offset=E('bb_d'))
            fb.op('JSLt', a=n, b=b.const('i32', FGRP_BREACH_N95), offset=E('bb_d'))
            fb.op('JSLt', a=nfront, b=b.const('i32', 2), offset=E('bb_d'))
            fb.op('JTrue', cond=sab_active, offset=E('bb_tb'))
            fb.op('JSLt', a=n, b=b.const('i32', 6), offset=E('bb_d'))
            fb.op('JSGt', a=Tb, b=b.const('f64', FGRP_ADV_MAX_T), offset=E('bb_d'))
            fb.op('JAlways', offset=E('bb_sc'))
            fb.label(E('bb_tb'))
            fb.op('JSGt', a=Tb, b=b.const('f64', FGRP_SAB_MAX_T), offset=E('bb_d'))
            fb.label(E('bb_sc'))
            ndef = fb.reg(cx.t('i32'))
            fb.op('Mov', dst=ndef, src=b.const('i32', 0))
            fb.op('Mov', dst=edps, src=zero)
            bdx = _army_loop(fb, b, armies, b.field(armies, 'length'), efi, E('bd'), E('bdd'))
            vis_enemy(bdx, efxe, E('bd'), 'bd')
            fb.op('JSLte', a=b.field(efxe, 'life'), b=zero, offset=E('bd'))
            fb.op('Mov', dst=efq, src=b.call('ent.Entity.getDistTo', efxe, M))
            fb.op('JSLte', a=efq, b=b.const('f64', FGRP_BREACH_DEF_R), offset=E('bdin'))
            fb.op('JSGt', a=efq, b=b.const('f64', 130.0), offset=E('bd'))
            bdft = b.call('ent.Entity.getFightingTarget', efxe)
            fb.op('JNull', reg=bdft, offset=E('bd'))
            fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mmem, fb.dyn(bdft)), offset=E('bd'))
            fb.label(E('bdin'))
            bdst = b.call('$HCombatStats.unitCombatStats', bdx)
            fb.op('JNull', reg=bdst, offset=E('bd'))
            fb.op('Mov', dst=efq, src=ops(fb.dyn(bdst), GA))
            fb.op('JSLte', a=efq, b=zero, offset=E('bd'))
            fb.op('Incr', dst=ndef)
            fb.op('Add', dst=edps, a=edps, b=efq)
            fb.op('JAlways', offset=E('bd'))
            fb.label(E('bdd'))
            fb.op('Add', dst=ndef, a=ndef, b=ndef)  # 2 * local defenders
            fb.op('JFalse', cond=sab_active, offset=E('bb_ns'))
            fb.op('JSGte', a=n, b=ndef, offset=E('bb_y'))
            fb.op('Add', dst=efq, a=edps, b=BG)
            fb.op('Mul', dst=efq, a=efq, b=Tb)
            fb.op('Mul', dst=efl, a=GL, b=b.const('f64', FGRP_SAB_SURV))
            fb.op('JSLt', a=efq, b=efl, offset=E('bb_y'))
            fb.op('JAlways', offset=E('bb_d'))
            fb.label(E('bb_ns'))
            fb.op('JSLt', a=n, b=ndef, offset=E('bb_d'))
            fb.op('Add', dst=efq, a=edps, b=BG)
            fb.op('Mul', dst=efq, a=efq, b=Tb)
            fb.op('Mul', dst=efl, a=GL, b=b.const('f64', FGRP_ADV_SURV))
            fb.op('JSGte', a=efq, b=efl, offset=E('bb_d'))
            fb.label(E('bb_y'))
            fb.op('Bool', dst=burn_base, value=True)
            fb.label(E('bb_d'))
        # ---- the enemies
        bx = fb.reg(cx.t('ent.Army'))
        fb.op('Null', dst=bx)
        bacc = fb.reg(cx.t('haxe.ds.ObjectMap'))
        fb.op('Null', dst=bacc)
        bscore, bttk, bdc, bdk = (fb.reg(cx.t('f64')) for _ in range(4))
        for r_ in (bscore, bttk, bdc, bdk):
            fb.op('Mov', dst=r_, src=zero)
        ncand = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=ncand, src=b.const('i32', 0))
        bcont = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=bcont, value=False)
        if order is None:
            fb.op('JTrue', cond=burn_base, offset=E('xd'))
        xi = fb.reg(cx.t('i32'))
        x = _army_loop(fb, b, armies, b.field(armies, 'length'), xi, E('x'), E('xd'))
        xe = fb.reg(cx.t('ent.Entity'))
        vis_enemy(x, xe, E('x'), 'x')
        dxM = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=dxM, src=b.call('ent.Entity.getDistTo', xe, M))
        # Army-relative threat awareness (ALL structures: villages and main bases): no base-only BK_ENGAGE_R blind spot.
        # Accept enemies near M (<= BK_ENGAGE_R), targeting any member of our group (mmem), or within FGRP_CONTEST_R
        # (80u) / incoming FGRP_INCOMING_R (115u) of ANY member of our group (checked with dmin after E('yd')).
        xnear = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=xnear, value=False)
        if order is None:
            xvip = fb.reg(cx.t('bool'))
            fb.op('Bool', dst=xvip, value=False)
            xtgt = fb.reg(cx.t('bool'))
            fb.op('Bool', dst=xtgt, value=False)
        xft = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=xft, src=b.call('ent.Entity.getFightingTarget', xe))
        fb.op('JSGt', a=dxM, b=b.const('f64', BK_ENGAGE_R), offset=E('xnm'))
        fb.op('Bool', dst=xnear, value=True)
        fb.label(E('xnm'))
        fb.op('JNull', reg=xft, offset=E('xnft'))
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mmem, fb.dyn(xft)), offset=E('xnft'))
        fb.op('Bool', dst=xnear, value=True)
        if order is None:
            fb.op('Bool', dst=xtgt, value=True)
            fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', mamp, fb.dyn(xft)), offset=E('xvset'))
            fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mart, fb.dyn(xft)), offset=E('xnft'))
            fb.label(E('xvset'))
            fb.op('Bool', dst=xvip, value=True)
        fb.label(E('xnft'))
        # Coarse bounding-sphere reject (every group member is within FGRP_MEM_R of M)
        fb.op('JTrue', cond=xnear, offset=E('xnr'))
        fb.op('JSGt', a=dxM, b=b.const('f64', FGRP_MEM_R + FGRP_INCOMING_R), offset=E('x'))
        fb.label(E('xnr'))
        xcont = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=xcont, value=False)
        if order is not None:
            fb.op('JNull', reg=oms, offset=E('xnc'))
            fb.op('JFalse', cond=occ_cont, offset=E('xrun'))
            fb.op('JNotEq', a=b.field(x, 'contestingStructure'), b=oms, offset=E('xrun'))
            fb.op('Bool', dst=xcont, value=True)
            fb.op('JAlways', offset=E('xnc'))
            fb.label(E('xrun'))  # drop runners past CAPL_R on non-main-base sieges (pre-occ & occ)
            fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', oms), offset=E('xnc'))
            fb.op('JFalse', cond=b.call('ent.Unit.isMoving', x), offset=E('xnc'))
            fb.op('JSGt', a=dxM, b=b.const('f64', CAPL_R), offset=E('x'))
            fb.label(E('xnc'))
        lc, armc, rngc, spdc = (fb.reg(cx.t('f64')) for _ in range(4))
        fb.op('Mov', dst=lc, src=b.field(xe, 'life'))
        fb.op('JSLte', a=lc, b=zero, offset=E('x'))
        stc = b.call('$HCombatStats.unitCombatStats', x)
        fb.op('JNull', reg=stc, offset=E('x'))
        dpsc = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=dpsc, src=ops(fb.dyn(stc), GA))
        fb.op('JTrue', cond=xcont, offset=E('xdps'))  # a contest blocker pauses the gauge even with low/zero DPS
        fb.op('JSLte', a=dpsc, b=zero, offset=E('x'))  # unarmed: nothing to remove
        fb.label(E('xdps'))
        fb.op('Mov', dst=armc, src=b.call('ent.Entity.get_armor', xe))
        fb.op('Mov', dst=rngc, src=b.call('ent.Entity.get_attackRange', xe))
        fb.op('Mov', dst=spdc, src=b.call('ent.Unit.getSpeed', x, noref))
        # a dropped (unproductive) focus rests FGRP_BAN_T s
        bnv = b.call('haxe.ds.ObjectMap.get', fk['bn'], fb.dyn(M))
        fb.op('JNull', reg=bnv, offset=E('nb'))
        fb.op('JNotEq', a=bnv, b=fb.dyn(xe), offset=E('nb'))
        bsq = fb.reg(cx.t('f64'))
        fmap_get('bs', M, bsq, E('nb'))
        fb.op('Sub', dst=bsq, a=t, b=bsq)
        fb.op('JSLt', a=bsq, b=b.const('f64', FGRP_BAN_T), offset=E('x'))
        fb.label(E('nb'))
        # per member: can it hit this enemy, how fast, how well
        mr, mt_, mo_, mu, acc = (_newmap(fb, b, cx) for _ in range(5))
        nel = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=nel, src=b.const('i32', 0))
        dmin = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=dmin, src=big)
        mn = fb.reg(cx.t('i32'))
        y = _army_loop(fb, b, mem, b.field(mem, 'length'), mn, E('y'), E('yd'))
        ye = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=ye, src=y)
        dm, rm, sm, oc, th = (fb.reg(cx.t('f64')) for _ in range(5))
        fb.op('Mov', dst=dm, src=b.call('ent.Entity.getDistTo', ye, xe))
        fb.op('JSGte', a=dm, b=dmin, offset=E('ymin'))
        fb.op('Mov', dst=dmin, src=dm)
        fb.label(E('ymin'))
        if order is None:
            # VIP proximity: enemy within FGRP_VIP_NEAR_R of a flamer (mamp) gets 3x priority
            fb.op('JTrue', cond=xvip, offset=E('yv_d'))
            fb.op('JSGt', a=dm, b=b.const('f64', FGRP_VIP_NEAR_R), offset=E('yv_d'))
            fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mamp, fb.dyn(y)), offset=E('yv_d'))
            fb.op('Bool', dst=xvip, value=True)
            fb.label(E('yv_d'))
            # Pinned siege specialists stay on M: mamp flamers always stay pinned (frontline peels with 3x VIP priority);
            # mart artillery unpins only when !finish_race and directly targeted by a melee diver.
            fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mocc, fb.dyn(y)), offset=E('ym_ok'))
            fb.op('JTrue', cond=finish_race, offset=E('y'))
            fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', mamp, fb.dyn(y)), offset=E('y'))
            fb.op('JNull', reg=xft, offset=E('y'))
            fb.op('JNotEq', a=xft, b=ye, offset=E('y'))
            can_hit_target(fb, b, cx, ye, xe, E('y'), atkref)
            fb.op('JSGt', a=rngc, b=b.const('f64', FGRP_MELEE_R), offset=E('y'))
            fb.label(E('ym_ok'))
        else:
            fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', mocc, fb.dyn(y)), offset=E('y'))
        lvq = fb.reg(cx.t('i32'))
        fb.op('Call3', dst=lvq, fun=helpers['leave'], arg0=ye, arg1=xe, arg2=nul_e)
        fb.op('JSLt', a=lvq, b=b.const('i32', 0), offset=E('y'))  # aimod_leave refuses this fight for this army
        fb.op('JFalse', cond=b.call('ent.Entity.canFightWith', ye, xe, cfref), offset=E('y'))
        can_hit_target(fb, b, cx, ye, xe, E('y'), atkref)
        stm = b.call('haxe.ds.ObjectMap.get', ms, fb.dyn(y))
        fb.op('JNull', reg=stm, offset=E('y'))
        fb.op('Mov', dst=oc, src=ops(stm, armc))
        fb.op('JSLte', a=oc, b=zero, offset=E('y'))
        fb.op('Mov', dst=rm, src=b.call('ent.Entity.get_attackRange', ye))
        if order is None:
            # When at_base, never pull far-side siege units (> FGRP_BASE_UNIT_R away and out of weapon range) off M.
            fb.op('JFalse', cond=at_base, offset=E('ybr_ok'))
            fb.op('JTrue', cond=finish_race, offset=E('ybr_ok'))
            fb.op('JSLte', a=dm, b=rm, offset=E('ybr_ok'))
            fb.op('JSGt', a=dm, b=b.const('f64', FGRP_BASE_UNIT_R), offset=E('y'))
            fb.label(E('ybr_ok'))
        fb.op('Mov', dst=sm, src=b.call('ent.Unit.getSpeed', y, noref))
        fb.op('Mov', dst=th, src=zero)
        fb.op('JSLte', a=dm, b=rm, offset=E('th'))
        if order is None:
            # Deployed artillery cannot walk into range to chase a diver.
            fb.op('JSLte', a=sm, b=zero, offset=E('y'))
        fb.op('JSLte', a=sm, b=one, offset=E('thf'))
        fb.op('Sub', dst=th, a=dm, b=rm)
        fb.op('SDiv', dst=th, a=th, b=sm)
        fb.op('JAlways', offset=E('th'))
        fb.label(E('thf'))
        fb.op('Sub', dst=th, a=dm, b=rm)
        fb.label(E('th'))
        obm = _map_val(fb, b, cx, mob, y, E('y'))
        fb.op('Add', dst=obm, a=obm, b=one)
        fb.op('SDiv', dst=obm, a=oc, b=obm)  # army-killing power per unit of siege power given up
        if order is None:
            # Largest rank first. In a field fight process arrivals in time order, including all in-range
            # fighters together. This keeps every term in the damage-weighted kill time physically possible.
            fb.op('JTrue', cond=finish_race, offset=E('ranked'))
            fb.op('Sub', dst=obm, a=zero, b=th)
            fb.label(E('ranked'))
        b.call('haxe.ds.ObjectMap.set', mr, fb.dyn(y), fb.dyn(obm))
        b.call('haxe.ds.ObjectMap.set', mt_, fb.dyn(y), fb.dyn(th))
        b.call('haxe.ds.ObjectMap.set', mo_, fb.dyn(y), fb.dyn(oc))
        fb.op('Incr', dst=nel)
        fb.op('JAlways', offset=E('y'))
        fb.label(E('yd'))
        fb.op('JTrue', cond=xnear, offset=E('xok2'))
        fb.op('JSLte', a=dmin, b=b.const('f64', FGRP_CONTEST_R), offset=E('xok2'))
        fb.op('JSGt', a=dmin, b=b.const('f64', FGRP_INCOMING_R), offset=E('x'))
        fb.op('JEq', a=rtg, b=xe, offset=E('xinc'))  # standing focus hysteresis up to FGRP_INCOMING_R
        fb.op('JFalse', cond=b.call('ent.Unit.isMoving', x), offset=E('x'))
        fb.label(E('xinc'))
        fb.op('JSLte', a=dxM, b=b.const('f64', FGRP_RACE_SCAN_R), offset=E('xok2'))
        xtmp = fb.reg(cx.t('f64'))
        fb.op('Add', dst=xtmp, a=dmemM, b=b.const('f64', 25.0))
        fb.op('JSGt', a=dxM, b=xtmp, offset=E('x'))
        fb.label(E('xok2'))
        if order is None:
            # Never let a flying enemy that <= 1 member can hit hijack the group's single focus slot and release melee
            # units back and forth (Match #34 Wave 2 g6102/g6120: A_Ship na=1 released 7 melee units repeatedly).
            fb.op('JSLt', a=nfront, b=b.const('i32', 3), offset=E('xair_ok'))
            fb.op('JSGte', a=nel, b=b.const('i32', 2), offset=E('xair_ok'))
            fb.op('JTrue', cond=b.call('ent.Unit.isFlying', x), offset=E('x'))
            fb.label(E('xair_ok'))
            # Pre-breach convergence: before the assault pack establishes breach (n_in95 >= 4 & n_in75 >= 3), do NOT
            # pull siege units off marching into M onto distant defenders (85-205u) so _bk_wave_arrival fires all ops.
            fb.op('JTrue', cond=finish_race, offset=E('xpb_ok'))
            fb.op('JTrue', cond=breached, offset=E('xpb_ok'))
            fb.op('JSLte', a=dxM, b=b.const('f64', FGRP_PREBREACH_M), offset=E('xpb_ok'))
            fb.op('JSGt', a=dxM, b=b.const('f64', FGRP_SIEGE_AT_R), offset=E('x'))
            fb.op('JSGt', a=dmin, b=b.const('f64', FGRP_BODYBLOCK_R), offset=E('x'))
            fb.label(E('xpb_ok'))
            # Breached at Main Base: tight base-circle perimeter (no 200u army-relative chasing off a sabotaged base).
            # Require dmin <= FGRP_BASE_UNIT_R (55u; 65u for standing focus rtg) and dxM <= siege_r (75u), or actively
            # targeting a group member (xtgt) within FGRP_BASE_FIRE_R (85u).
            fb.op('JFalse', cond=breached, offset=E('xab_ok'))
            fb.op('JTrue', cond=finish_race, offset=E('xab_r'))
            u_lim = fb.reg(cx.t('f64'))
            fb.op('Mov', dst=u_lim, src=b.const('f64', FGRP_BASE_UNIT_R))
            fb.op('JNotEq', a=rtg, b=xe, offset=E('xab_ul'))
            fb.op('Mov', dst=u_lim, src=b.const('f64', FGRP_BASE_RTG_UNIT_R))
            fb.label(E('xab_ul'))
            fb.op('JSGt', a=dmin, b=u_lim, offset=E('x'))
            fb.label(E('xab_r'))
            fb.op('JSLte', a=dxM, b=b.const('f64', FGRP_BASE_ENG_R), offset=E('xab_ok'))
            fb.op('JFalse', cond=xtgt, offset=E('x'))
            fb.op('JSGt', a=dxM, b=b.const('f64', FGRP_BASE_FIRE_R), offset=E('x'))
            fb.label(E('xab_ok'))
            # Active Supply Drop on M's zone: stay inside the drop hammering M instead of walking out > 75u for stray
            # melee that is not diving a VIP (flamer/artillery) and has not reached melee range of any member yet.
            fb.op('JFalse', cond=has_drop, offset=E('xdp_ok'))
            fb.op('JSLte', a=dxM, b=b.const('f64', FGRP_DROP_ENG_R), offset=E('xdp_ok'))
            fb.op('JTrue', cond=xvip, offset=E('xdp_ok'))
            fb.op('JSGt', a=rngc, b=b.const('f64', FGRP_MELEE_R), offset=E('xdp_ok'))
            fb.op('JSGt', a=dmin, b=rngc, offset=E('x'))
            fb.label(E('xdp_ok'))
        fb.op('JSLte', a=nel, b=b.const('i32', 0), offset=E('x'))
        fb.op('Incr', dst=ncand)
        # A walker arriving after the current kill time contributes no damage. All later arrivals miss too.
        dps, wsum, ttk, obS = (fb.reg(cx.t('f64')) for _ in range(4))
        for r_ in (dps, wsum, obS):
            fb.op('Mov', dst=r_, src=zero)
        fb.op('Mov', dst=ttk, src=big)
        rr = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=rr, src=b.const('i32', 0))
        bm = fb.reg(cx.t('ent.Army'))
        bmr, rq, d2, w2, t2, ocb, thb = (fb.reg(cx.t('f64')) for _ in range(7))
        b.loop_head(E('gr'))
        fb.op('JSGte', a=rr, b=nel, offset=E('gd'))
        fb.op('Incr', dst=rr)
        fb.op('Null', dst=bm)
        fb.op('Mov', dst=bmr, src=b.const('f64', -BIG))
        gi = fb.reg(cx.t('i32'))
        z = _army_loop(fb, b, mem, b.field(mem, 'length'), gi, E('gz'), E('gzd'))
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', mu, fb.dyn(z)), offset=E('gz'))
        zr = _map_val(fb, b, cx, mr, z, E('gz'))
        fb.op('JSLte', a=zr, b=bmr, offset=E('gz'))
        fb.op('Mov', dst=bmr, src=zr)
        fb.op('Mov', dst=bm, src=z)
        fb.op('JAlways', offset=E('gz'))
        fb.label(E('gzd'))
        fb.op('JNull', reg=bm, offset=E('gd'))
        b.call('haxe.ds.ObjectMap.set', mu, fb.dyn(bm), fb.dyn(one))
        fb.op('Mov', dst=ocb, src=_map_val(fb, b, cx, mo_, bm, E('gr')))
        fb.op('Mov', dst=thb, src=_map_val(fb, b, cx, mt_, bm, E('gr')))
        if order is None:
            # In !finish_race defender crush, ops() overestimates DPS (~5-10x) so raw ttk drops to ~1s; keep nearby
            # frontline brawlers joining (<= FGRP_BASE_JOIN_T = 4.5s at base; <= FGRP_JOIN_MAX_T = 6s otherwise)
            # without pulling far-side siege units across the base.
            fb.op('JTrue', cond=finish_race, offset=E('gadd'))
            fb.op('JSLte', a=dps, b=zero, offset=E('gadd'))
            jlim = fb.reg(cx.t('f64'))
            fb.op('Mov', dst=jlim, src=b.const('f64', FGRP_JOIN_MAX_T))
            fb.op('JFalse', cond=at_base, offset=E('gjl'))
            fb.op('Mov', dst=jlim, src=b.const('f64', FGRP_BASE_JOIN_T))
            fb.label(E('gjl'))
            fb.op('JSLte', a=thb, b=jlim, offset=E('gadd'))
            fb.op('JSGte', a=thb, b=ttk, offset=E('gd'))
            fb.label(E('gadd'))
        fb.op('Add', dst=d2, a=dps, b=ocb)
        fb.op('Mul', dst=w2, a=ocb, b=thb)
        fb.op('Add', dst=w2, a=w2, b=wsum)
        fb.op('SDiv', dst=t2, a=w2, b=d2)
        fb.op('SDiv', dst=rq, a=lc, b=d2)
        fb.op('Add', dst=t2, a=t2, b=rq)
        fb.op('JSLte', a=dps, b=zero, offset=E('gacc'))  # the first always joins
        fb.op('JFalse', cond=finish_race, offset=E('gacc'))
        fb.op('Mul', dst=rq, a=ttk, b=_ratio(fb, b, 1 - FGRP_GAIN))
        fb.op('JSGte', a=t2, b=rq, offset=E('gr'))  # no real gain: it stays on M (a late arrival, excess damage)
        fb.label(E('gacc'))
        fb.op('Mov', dst=dps, src=d2)
        fb.op('Mov', dst=wsum, src=w2)
        fb.op('Mov', dst=ttk, src=t2)
        b.call('haxe.ds.ObjectMap.set', acc, fb.dyn(bm), fb.dyn(one))
        fb.op('Add', dst=obS, a=obS, b=_map_val(fb, b, cx, mob, bm, E('gr')))
        fb.op('JFalse', cond=finish_race, offset=E('gr'))  # !finish_race: bypass FGRP_QUICK_T cap
        fb.op('JSGt', a=ttk, b=b.const('f64', FGRP_QUICK_T), offset=E('gr'))
        fb.label(E('gd'))
        fb.op('JSLte', a=dps, b=zero, offset=E('x'))
        fb.op('JSGte', a=ttk, b=big, offset=E('x'))
        # the observed loss of the standing focus replaces the estimate when it is off by FGRP_OBS_K (or it never lost health: dropped)
        fb.op('JNotEq', a=rtg, b=xe, offset=E('nobs'))
        ot = fb.reg(cx.t('f64'))
        fmap_get('t0', M, ot, E('nobs'))
        fb.op('Sub', dst=ot, a=t, b=ot)
        ol, orate = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fmap_get('tp', M, orate, E('nobs'))
        fb.op('Sub', dst=orate, a=t, b=orate)
        fb.op('JSLt', a=orate, b=b.const('f64', FGRP_STALL_T), offset=E('nst'))
        fb.op('SDiv', dst=rq, a=wsum, b=dps)  # members still walking in (a damage-weighted arrival ahead): not stalled
        fb.op('JSGte', a=rq, b=one, offset=E('nst'))
        b.call('haxe.ds.ObjectMap.set', fk['bn'], fb.dyn(M), fb.dyn(xe))  # no loss for FGRP_STALL_T s: unproductive
        b.call('haxe.ds.ObjectMap.set', fk['bs'], fb.dyn(M), fb.dyn(t))
        fb.op('Bool', dst=dropped, value=True)
        fb.op('JAlways', offset=E('x'))
        fb.label(E('nst'))
        fb.op('JSLt', a=ot, b=b.const('f64', FGRP_OBS_T), offset=E('nobs'))
        fmap_get('l0', M, ol, E('nobs'))
        fb.op('Sub', dst=ol, a=ol, b=lc)
        fb.op('JSLte', a=ol, b=zero, offset=E('nobs'))
        fb.op('SDiv', dst=orate, a=ol, b=ot)  # observed health lost per s
        fb.op('SDiv', dst=ol, a=lc, b=orate)  # ... the kill time it implies
        fb.op('Mul', dst=rq, a=ol, b=b.const('f64', FGRP_OBS_K))
        fb.op('JSLt', a=rq, b=ttk, offset=E('oset'))
        fb.op('Mul', dst=rq, a=ttk, b=b.const('f64', FGRP_OBS_K))
        fb.op('JSGte', a=rq, b=ol, offset=E('nobs'))
        fb.label(E('oset'))
        fb.op('Mov', dst=ttk, src=ol)
        fb.label(E('nobs'))
        fb.op('JSGte', a=ttk, b=b.const('f64', 1), offset=E('tk1'))
        fb.op('Mov', dst=ttk, src=b.const('f64', 1))
        fb.label(E('tk1'))
        # when the enemy can first hit us: now in its range, else its walk; a standing one outside it never does
        tarr = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=tarr, src=zero)
        fb.op('JSLte', a=dmin, b=rngc, offset=E('ta'))
        fb.op('Mov', dst=tarr, src=big)
        fb.op('JFalse', cond=b.call('ent.Unit.isMoving', x), offset=E('ta'))
        fb.op('JSLte', a=spdc, b=zero, offset=E('ta'))
        fb.op('Sub', dst=tarr, a=dmin, b=rngc)
        fb.op('SDiv', dst=tarr, a=tarr, b=spdc)
        fb.label(E('ta'))
        if order is None:
            fb.op('JTrue', cond=finish_race, offset=E('nvip'))
            fb.op('JFalse', cond=xvip, offset=E('nvip'))
            fb.op('Mul', dst=dpsc, a=dpsc, b=b.const('f64', FGRP_VIP_BOOST))
            fb.label(E('nvip'))
        # damage the group takes from it if the siege goes on / if it is killed first (and the siege waits for the detachment)
        dc, dk, tb2, p_, srest = (fb.reg(cx.t('f64')) for _ in range(5))
        fb.op('Mov', dst=dc, src=zero)
        fb.op('JSGte', a=tarr, b=Tb, offset=E('dc'))
        fb.op('Sub', dst=dc, a=Tb, b=tarr)
        fb.op('Mul', dst=dc, a=dc, b=dpsc)
        fb.label(E('dc'))
        fb.op('Mov', dst=tb2, src=Tb)
        fb.op('JSLte', a=ML, b=zero, offset=E('tb2'))  # a neutralised structure: the detachment holds no siege
        fb.op('JSLte', a=SD, b=zero, offset=E('tb2'))  # the group cannot hurt it: nothing to delay
        fb.op('Sub', dst=srest, a=SD, b=obS)
        fb.op('Mul', dst=p_, a=srest, b=ttk)
        fb.op('JSLt', a=p_, b=ML, offset=E('tbl'))
        fb.op('SDiv', dst=tb2, a=ML, b=srest)  # it falls anyway during the kill (srest > 0 here: p_ >= ML > 0)
        fb.op('JAlways', offset=E('tb2'))
        fb.label(E('tbl'))
        fb.op('Sub', dst=tb2, a=ML, b=p_)
        fb.op('SDiv', dst=tb2, a=tb2, b=SD)
        fb.op('Add', dst=tb2, a=tb2, b=ttk)
        fb.label(E('tb2'))
        fb.op('Mov', dst=p_, src=ttk)  # the enemy lives for the shorter of its kill and M's fall
        fb.op('JSLte', a=p_, b=tb2, offset=E('dk1'))
        fb.op('Mov', dst=p_, src=tb2)
        fb.label(E('dk1'))
        fb.op('Mov', dst=dk, src=zero)
        fb.op('JSLte', a=p_, b=tarr, offset=E('dk2'))
        fb.op('Sub', dst=dk, a=p_, b=tarr)
        fb.op('Mul', dst=dk, a=dk, b=dpsc)
        fb.label(E('dk2'))
        fb.op('JSLte', a=tb2, b=Tb, offset=E('dk3'))
        fb.op('Sub', dst=p_, a=tb2, b=Tb)
        fb.op('Mul', dst=p_, a=p_, b=BG)
        fb.op('Add', dst=dk, a=dk, b=p_)  # M's guns hit the group for the extra siege time
        fb.label(E('dk3'))
        fb.op('Sub', dst=p_, a=dc, b=dk)
        fb.op('JTrue', cond=finish_race, offset=E('nbrc'))
        # !finish_race: crush contesting defenders first (bypass dc > dk / BG veto; rank by effective threat / ttk)
        fb.op('Mov', dst=p_, src=dpsc)
        fb.label(E('nbrc'))
        if order is not None:
            fb.op('JFalse', cond=xcont, offset=E('ncb'))
            fb.op('JSGte', a=p_, b=zero, offset=E('cb0'))
            fb.op('Mov', dst=p_, src=zero)
            fb.label(E('cb0'))
            fb.op('Add', dst=p_, a=p_, b=GL)  # unblocking a contested occupation always beats idling on a paused gauge
            fb.label(E('ncb'))
        fb.op('JSLte', a=p_, b=zero, offset=E('x'))  # the siege first: it does not matter before M falls, or the kill costs more
        fb.op('Mov', dst=rq, src=ttk)
        fb.op('JSGte', a=rq, b=b.const('f64', FGRP_RANK_TTK_MIN), offset=E('rttk'))
        fb.op('Mov', dst=rq, src=b.const('f64', FGRP_RANK_TTK_MIN))
        fb.label(E('rttk'))
        fb.op('SDiv', dst=p_, a=p_, b=rq)  # benefit per kill second (clamped >= FGRP_RANK_TTK_MIN)
        fb.op('JNotEq', a=rtg, b=xe, offset=E('nst2'))
        if order is None:
            # Base-assault target-hold cooldown + stickiness: hold a live standing focus for FGRP_HOLD_T (8s) before
            # switching challengers so melee units finish kills instead of thrashing under base guns.
            ht = fb.reg(cx.t('f64'))
            fmap_get('t0', M, ht, E('nst_s'))
            fb.op('Sub', dst=ht, a=t, b=ht)
            fb.op('JSGte', a=ht, b=b.const('f64', FGRP_HOLD_T), offset=E('nst_s'))
            fb.op('Mul', dst=p_, a=p_, b=b.const('f64', FGRP_HOLD_LOCK_K))
            fb.op('JAlways', offset=E('nst2'))
            fb.label(E('nst_s'))
            fb.op('Mul', dst=p_, a=p_, b=b.const('f64', FGRP_BASE_STICK_K))
        else:
            fb.op('Mul', dst=p_, a=p_, b=b.const('f64', FGRP_STICK_K))
        fb.label(E('nst2'))
        fb.op('JSLte', a=p_, b=bscore, offset=E('x'))
        fb.op('Mov', dst=bscore, src=p_)
        fb.op('Mov', dst=bx, src=x)
        fb.op('Mov', dst=bacc, src=acc)
        fb.op('Mov', dst=bttk, src=ttk)
        fb.op('Mov', dst=bdc, src=dc)
        fb.op('Mov', dst=bdk, src=dk)
        fb.op('Mov', dst=bcont, src=xcont)
        fb.op('JAlways', offset=E('x'))
        fb.label(E('xd'))
        # ---- the verdict
        mi = fb.reg(cx.t('i32'))
        na = fb.reg(cx.t('i32'))
        fb.op('Mov', dst=na, src=b.const('i32', 0))
        fb.op('JNull', reg=bx, offset=E('nb2'))
        bxe = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=bxe, src=bx)
        bl_ = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=bl_, src=b.field(bxe, 'life'))
        w = _army_loop(fb, b, mem, b.field(mem, 'length'), mi, E('w'), E('wd'))
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', bacc, fb.dyn(w)), offset=E('wh'))
        b.call('haxe.ds.ObjectMap.set', fgt, fb.dyn(w), fb.dyn(bxe))
        b.call('haxe.ds.ObjectMap.set', fgs, fb.dyn(w), fb.dyn(t))
        b.call('haxe.ds.ObjectMap.set', fgg, fb.dyn(w), fb.dyn(M))
        b.call('haxe.ds.ObjectMap.remove', fgr, fb.dyn(w))
        fb.op('Incr', dst=na)
        we = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=we, src=w)
        fb.op('JEq', a=b.call('ent.Entity.getFightingTarget', we), b=bxe, offset=E('w'))
        focus_sent(fb, b, cx, we, bxe, t, E('w'))
        res = _do_on(fb, b, cx, we, 'ArmyFight', bxe, fac)
        _if_rejected(fb, b, cx, res, E('w'))
        b.call('haxe.ds.ObjectMap.set', fgsent, fb.dyn(we), fb.dyn(bxe))
        b.call('haxe.ds.ObjectMap.set', fgsn, fb.dyn(we), fb.dyn(t))
        fb.op('JAlways', offset=E('w'))
        fb.label(E('wh'))
        fb.op('JTrue', cond=finish_race, offset=E('wh_s'))
        if order is None:
            fb.op('JFalse', cond=breached, offset=E('wh_s'))
            fb.op('JTrue', cond=at_base, offset=E('wh_s'))
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mocc, fb.dyn(w)), offset=E('w'))
        fb.label(E('wh_s'))
        b.call('haxe.ds.ObjectMap.set', fgm, fb.dyn(w), fb.dyn(t))
        fb.op('JAlways', offset=E('w'))
        fb.label(E('wd'))
        # the standing record: the same focus keeps its observation, a new one starts it
        act = fb.reg(cx.t('String'))
        fb.op('JEq', a=rtg, b=bxe, offset=E('same'))
        for name, val in (('t0', t), ('l0', bl_), ('lp', bl_), ('tp', t), ('hit', zero)):
            b.call('haxe.ds.ObjectMap.set', fk[name], fb.dyn(M), fb.dyn(val))
        b.call('haxe.ds.ObjectMap.set', fk['tg'], fb.dyn(M), fb.dyn(bxe))
        fb.op('Mov', dst=act, src=fb.string('set'))
        fb.op('JAlways', offset=E('row'))
        fb.label(E('same'))
        lp_ = fb.reg(cx.t('f64'))
        fmap_get('lp', M, lp_, E('nh'))
        fb.op('JSGte', a=bl_, b=lp_, offset=E('nl'))
        b.call('haxe.ds.ObjectMap.set', fk['tp'], fb.dyn(M), fb.dyn(t))  # health dropped since the last pass: productive
        fb.label(E('nl'))
        b.call('haxe.ds.ObjectMap.set', fk['lp'], fb.dyn(M), fb.dyn(bl_))
        hv, l0v, t0v = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fmap_get('hit', M, hv, E('nh'))
        fb.op('JSGt', a=hv, b=zero, offset=E('nh'))
        fmap_get('l0', M, l0v, E('nh'))
        fb.op('JSGte', a=bl_, b=l0v, offset=E('nh'))
        b.call('haxe.ds.ObjectMap.set', fk['hit'], fb.dyn(M), fb.dyn(one))
        fmap_get('t0', M, t0v, E('nh'))
        fb.op('Sub', dst=t0v, a=t, b=t0v)
        fb.op('Sub', dst=l0v, a=l0v, b=bl_)
        _log_ev(fb, b, cx, helpers, 'fhit', [('f', fb.get(fac, 'kind')), ('tgt', bxe), ('M', M), ('tf', t0v), ('dl', l0v)])
        fb.label(E('nh'))
        fb.op('Mov', dst=act, src=fb.string('keep'))
        _throttle(fb, b, cx, 'fgrpk', M, FGRP_LOG_T, E('e'))
        fb.label(E('row'))
        why_k = fb.reg(cx.t('String'))
        fb.op('Mov', dst=why_k, src=fb.string('kill'))
        fb.op('JFalse', cond=bcont, offset=E('wk'))
        fb.op('Mov', dst=why_k, src=fb.string('contest'))
        fb.label(E('wk'))
        nf = fb.reg(cx.t('f64'))
        fb.op('ToSFloat', dst=nf, src=n)
        naf = fb.reg(cx.t('f64'))
        fb.op('ToSFloat', dst=naf, src=na)
        _log_ev(fb, b, cx, helpers, 'fgrp', [('f', fb.get(fac, 'kind')), ('act', act), ('why', why_k), ('tgt', bxe), ('M', M), ('n', nf),
                                             ('na', naf), ('ttk', bttk), ('dc', bdc), ('dk', bdk), ('T', Tb)])
        fb.op('JAlways', offset=E('e'))
        # no enemy worth the detachment: in finish_race (with candidates), burn_base, or pre-breach base assault,
        # the whole group holds its siege; otherwise stamp fgm ONLY on pinned mocc units
        fb.label(E('nb2'))
        w2_ = _army_loop(fb, b, mem, b.field(mem, 'length'), mi, E('v'), E('vd'))
        if order is None:
            fb.op('JTrue', cond=burn_base, offset=E('v_st'))
            fb.op('JFalse', cond=breached, offset=E('v_st'))
        fb.op('JFalse', cond=finish_race, offset=E('v_mo'))
        fb.op('JSGt', a=ncand, b=b.const('i32', 0), offset=E('v_st'))
        fb.label(E('v_mo'))
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mocc, fb.dyn(w2_)), offset=E('v'))
        fb.label(E('v_st'))
        b.call('haxe.ds.ObjectMap.set', fgm, fb.dyn(w2_), fb.dyn(t))
        if order is None:
            # During burn_base or pre-breach convergence, redirect units auto-pulled onto an enemy army back to M via rl.
            fb.op('JTrue', cond=burn_base, offset=E('v_rd'))
            fb.op('JTrue', cond=breached, offset=E('v'))
            fb.label(E('v_rd'))
            w2e = fb.reg(cx.t('ent.Entity'))
            fb.op('Mov', dst=w2e, src=w2_)
            wft = b.call('ent.Entity.getFightingTarget', w2e)
            fb.op('JNull', reg=wft, offset=E('v'))
            fb.op('JEq', a=wft, b=M, offset=E('v'))
            b.call('haxe.ds.ObjectMap.set', fgr, fb.dyn(w2_), fb.dyn(M))
        fb.op('JAlways', offset=E('v'))
        fb.label(E('vd'))
        fb.label(E('nh2'))
        fb.op('JNull', reg=rtg, offset=E('e'))
        b.call('haxe.ds.ObjectMap.remove', fk['tg'], fb.dyn(M))
        why = fb.reg(cx.t('String'))
        fb.op('Mov', dst=why, src=fb.string('gone'))  # dead, hidden, unattackable, out of reach, refused by aimod_leave, or not worth it now
        fb.op('JFalse', cond=dropped, offset=E('ew'))
        fb.op('Mov', dst=why, src=fb.string('stall'))
        fb.label(E('ew'))
        nf2 = fb.reg(cx.t('f64'))
        fb.op('ToSFloat', dst=nf2, src=n)
        _log_ev(fb, b, cx, helpers, 'fgrp', [('f', fb.get(fac, 'kind')), ('act', 'end'), ('why', why), ('tgt', rtg), ('M', M), ('n', nf2)])
        fb.label(E('e'))

    # ---- the base-kill campaign's group (as strike.py pass 3 collects it): armies claimed this recently, around the campaign base
    camp = _new_array(fb, b, cx)
    cbase = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=cbase)
    cbl = _bk_target(fb, b, cx, fac, 'camp_d')
    cbb = bks.camp_base(fb, b, cx, fac, cbl, 'camp_d')
    fb.op('Mov', dst=cbase, src=cbb)
    # Pre-commit marchers on the ring or en route must not be pulled into the base's guns or ordered to ArmySiege(cbase)
    # before the go commits its strike (`bks.STRIKE` active); camp stays empty so group('c', ...) clears any stale focus.
    _strike_active(fb, b, cx, cbase, 'camp_d')
    bcmc = _global_map(fb, b, cx, bks.CLAIMED)
    ck, cq = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    ca = _army_loop(fb, b, my_armies, mlen, ck, 'cg', 'cgd')
    fb.op('JNotNull', reg=b.field(ca, 'harvestComponent'), offset='cg')
    cmv = b.call('haxe.ds.ObjectMap.get', bcmc, fb.dyn(ca))
    fb.op('JNull', reg=cmv, offset='cg')
    fb.op('SafeCast', dst=cq, src=cmv)
    fb.op('Sub', dst=cq, a=t, b=cq)
    fb.op('JSGt', a=cq, b=b.const('f64', FGRP_CAMP_T), offset='cg')
    bks.march_member(fb, b, cx, ca, 'cg_mm', 'cg', be=cbase)  # a protected marcher only (strike.py pass 3): an army held until the stack's departure is none yet
    fb.label('cg_mm')
    b.call('hl.types.ArrayObj.push', camp, fb.dyn(ca))
    fb.op('JAlways', offset='cg')
    fb.label('cgd')
    fb.label('camp_d')
    fb.op('JNull', reg=cbase, offset='ord')
    group('c', camp, cbase, None)
    # ---- each Military order on a structure in Engage / Action
    fb.label('ord')
    oi, ix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=oi, src=b.field(orders, 'length'))
    b.loop_head('o')
    fb.op('JSLte', a=oi, b=b.const('i32', 0), offset='od')
    fb.op('Sub', dst=oi, a=oi, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, oi), 'logic.ai.AIOrder', 'o')
    fb.op('EnumIndex', dst=ix, value=b.field(o, 'type'))
    fb.op('JNotEq', a=ix, b=b.const('i32', MILITARY), offset='o')
    oph = b.field(o, 'phase')
    fb.op('JSLte', a=oph, b=b.const('i32', REGROUP), offset='o')
    fb.op('JSGt', a=oph, b=b.const('i32', ACTION), offset='o')
    tt = b.field(o, 'targetType')
    fb.op('JNull', reg=tt, offset='o')
    fb.op('EnumIndex', dst=ix, value=tt)
    fb.op('JNotEq', a=ix, b=b.const('i32', T_STRUCT), offset='o')
    otg = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=otg, src=b.call('logic.ai.AIOrder.getTarget', o))
    fb.op('JNull', reg=otg, offset='o')
    fb.op('JEq', a=otg, b=cbase, offset='o')  # the campaign's own base is its group
    ounits = b.field(o, 'units')
    fb.op('JNull', reg=ounits, offset='o')
    group('o', ounits, otg, o)
    fb.op('JAlways', offset='o')
    fb.label('od')
    # ---- armies assigned last pass and not now: their siege goes on at once (a fight beyond the base is no chase to finish)
    rk = fb.reg(cx.t('i32'))
    ra = _army_loop(fb, b, my_armies, mlen, rk, 'rl', 'rld')
    rmv = b.call('haxe.ds.ObjectMap.get', fgr, fb.dyn(ra))
    fb.op('JNull', reg=rmv, offset='rl')
    b.call('haxe.ds.ObjectMap.remove', fgr, fb.dyn(ra))
    b.call('haxe.ds.ObjectMap.remove', fgsn, fb.dyn(ra))
    b.call('haxe.ds.ObjectMap.remove', fgsent, fb.dyn(ra))
    rpq = _age(fb, b, cx, fgp, ra, t, 'rl')  # still a member of a group this pass (the order or the campaign went on)
    fb.op('JSGt', a=rpq, b=one, offset='rl')
    rtge = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=rtge, src=rmv)
    fb.op('JNull', reg=rtge, offset='rl')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', rtge), offset='rl')
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', rtge, fac), offset='rl')
    rae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=rae, src=ra)
    rheld = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=rheld, fun=helpers['wormonly'], arg0=rae)
    fb.op('JTrue', cond=rheld, offset='rl')
    fb.op('Bool', dst=rheld, value=False)
    _emerg_held(fb, b, cx, ra, rheld, 'rl1')
    fb.op('JAlways', offset='rl')
    fb.label('rl1')
    flee_owned(fb, b, cx, ra, t, 'rl2')
    fb.op('JAlways', offset='rl')
    fb.label('rl2')
    # a siege on a structure of a faction we are not at war with is treason (Faction.onHostileAction): the peace that ended
    # the group (ForcePeace, truce) must not be followed by the released army's siege (killplan 221611, g3210 -> war g3214)
    rto = b.call('ent.Entity.get_owner', rtge)
    fb.op('JNull', reg=rto, offset='rl3')  # neutral: no status
    fb.op('JEq', a=rto, b=fac, offset='rl3')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, rto), offset='rl')
    fb.label('rl3')
    # Never issue ArmySiege on a campaign base before the go's strike is committed (`bks.STRIKE` active), nor for a
    # protected marcher still walking to the ring (> BC_ARR_RING + BC_KS_AT from the base: go.py owns its Move).
    fb.op('JNotEq', a=rtge, b=cbase, offset='rl_ncb')
    _strike_active(fb, b, cx, rtge, 'rl')
    fb.label('rl_ncb')
    bks.march_member(fb, b, cx, ra, 'rl_mm', 'rl_ok', be=rtge)
    fb.label('rl_mm')
    _strike_active(fb, b, cx, rtge, 'rl')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', rae, rtge), b=b.const('f64', BC_ARR_RING + BC_KS_AT), offset='rl')
    fb.label('rl_ok')
    _do_on(fb, b, cx, rae, 'ArmySiege', rtge, fac)
    fb.op('JAlways', offset='rl')
    fb.label('rld')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
