"""Group focus: which enemy a local mission group fights (docs/COMBAT-PUSH.md item 3); aimod_leave decides whether contact
warrants leaving the route/siege at all. aimod_focus(mil, dt) runs every FGRP_T s per faction across the base-kill campaign
group and each Military structure order in Engage/Action (within FGRP_MEM_R of M). Per group:
  - considers visible, attackable, at-war (or targeting raider), armed enemies hit-able by a member (not refused by aimod_leave);
    retains one eligible occupier in `mocc` during our village occupation, unblocks contest blockers, and drops distant runners;
  - clears defenders in arrival order (or best army-killers in finish-race), ranked by benefit/ttk with
    standing-focus stickiness and stall bans; holds nearby units on a dying enemy Main Base (<= FGRP_COUP_HP within FGRP_COUP_R);
  - assigns winners (`fgt`/`fgs`/`fgg`) via ArmyFight, stamps `fgm` on held units, and returns unassigned prior assignees to
    ArmySiege(M) (respecting war status, active strike, and march rings).
Readers: micro.py (`focus_assigned`/`focus_held`), raze.py, strike.py (`focus_pref`). Logs `fgrp` and `fhit`. Fails safe."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.armyclaims import _emerg_held, _bk_target
from rules.commands import _do_on, _if_rejected, _approaching_attack
from rules.deployunits import deploy_move_owned
from rules.focusrate import breach_window, siege_power, siege_work
from rules.leave import can_hit_target
from rules.world import _raider_vs

BIG = 1000000000  # "never": a time no estimate reaches
FK = ('t0', 'l0', 'lp', 'tp', 'hit', 'bl', 'bt', 'bq', 'bscale', 'bs', 'seen')  # per-faction per-structure f64 state
FGRP_QUICK_T = 5.0       # s: lowered from 8.0 so melee/Sardaukar detachments burst down berserkers (H_Demo)
FGRP_RANK_TTK_MIN = 4.0  # s: clamp ttk denominator in benefit/ttk ranking so 1s low-HP spikes don't thrash focus
FGRP_LONGRANGE_R = 80.0  # main-base gun range: long-range artillery (> 80) stays pinned on M in base-kill attacks
FGRP_RACE_HP = 0.18      # structure lifeRatio at or below which finish-race may ignore defenders (if survivable)
FGRP_RACE_T = 18.0       # s: structure fall time Tb at or below which finish-race may ignore defenders (if survivable)
FGRP_RACE_HP_HYST = 0.12 # tighter lifeRatio threshold when already fighting a standing focus rtg (anti-flip-flop)
FGRP_RACE_T_HYST = 12.0  # s: tighter Tb threshold when already fighting a standing focus rtg (anti-flip-flop)
FGRP_RACE_DIST = 95.0    # closest group member must be within this of M for Tb (no walk time) to trigger finish-race
FGRP_RACE_SCAN_R = 150.0 # enemy distance from M counted in finish-race survival check
FGRP_RACE_SURV = 0.45    # abort finish-race at this share of the exposed group's life
FGRP_INSTANT_HP = 0.06   # Main Base lifeRatio at or below which (with Tb <= FGRP_INSTANT_T) instant faction-kill overrides survival
FGRP_INSTANT_T = 6.0     # s: Main Base fall time for instant faction-kill override
FGRP_COUP_HP = 0.08      # enemy Main Base lifeRatio <= 8% (~3,200 HP): nearby units never divert onto defenders
FGRP_COUP_R = 110.0      # max distance from dying enemy Main Base to lock unit onto base (coup de grâce)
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
FGRP_SAB_SURV = 0.65     # maximum exposed life spent finishing inside a known breach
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


def _target_invalid(fb, b, cx, fac, ent, invalid):
    """Jump to `invalid` when `ent` is null, dead, transported, hidden, or unattackable for `fac`."""
    fb.op('JNull', reg=ent, offset=invalid)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ent), offset=invalid)
    fb.op('JTrue', cond=b.call('ent.Entity.isTransported', ent), offset=invalid)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', ent, fac), offset=invalid)
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', ent, fac), offset=invalid)


def focus_assigned(fb, b, cx, fac, army, t, fce, no, pending=None):
    """Fall through with the Entity register `fce` = the target the group pass gave `army` (maps `fgt` / `fgs`: this pass or the
    last, FGRP_FRESH_T s) when it is still alive, visible and attackable; jump to `pending` (if given) when a fresh `fgt`
    just died or became invalid (same-tick wakeup hands off to `aimod_focus`), else `no`."""
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'fgt'), fb.dyn(army))
    fb.op('JNull', reg=v, offset=no)
    q = _age(fb, b, cx, _global_map(fb, b, cx, 'fgs'), army, t, no)
    fb.op('JSGt', a=q, b=b.const('f64', FGRP_FRESH_T), offset=no)
    fb.op('SafeCast', dst=fce, src=v)
    _target_invalid(fb, b, cx, fac, fce, no if pending is None else pending)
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


def focus_pref(fb, b, cx, fac, m, t, maps=None):
    """A cancelled order stops refreshing its focus without ever visiting the group's cleanup."""
    if maps is None:
        maps = {n: _fac_map(fb, b, cx, 'fk' + n, fac) for n in ('tg', 'seen')}
    done = _uid('focus_pref')
    target = fb.reg(cx.t('dyn'))
    fb.op('Null', dst=target)
    age = _age(fb, b, cx, maps['seen'], m, t, done)
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=done)
    fb.op('JSGt', a=age, b=b.const('f64', FGRP_FRESH_T), offset=done)
    fb.op('Mov', dst=target, src=b.call('haxe.ds.ObjectMap.get', maps['tg'], fb.dyn(m)))
    fb.label(done)
    return target


def build_focus(cx, helpers):
    """aimod_focus(mil, dt) (see the module doc)."""
    from rules.bkcamp.shared import BC_ARR_RING, BC_KS_AT  # lazy: shared.py imports micro, which imports this module
    from rules.join import _is_assassin
    from rules.micro import skip_withdrawing  # lazy: micro.py reads this module's helpers
    from rules.shipbrain import ship_micro_block
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    ctrl = b.field(0, 'controller')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='end')
    state = _state(fb, b, cx)
    t = b.field(state, 'time')
    my_armies, mlen = _my_armies(fb, b, fac, 'end')
    fgt, fgs, fgm, fgg, fgr, fgsn = (_global_map(fb, b, cx, n) for n in ('fgt', 'fgs', 'fgm', 'fgg', 'fgr', 'fgsn'))
    _tick(fb, b, cx, t, FGRP_T, 'wake')
    fb.op('JAlways', offset='go')
    fb.label('wake')
    # Wake immediately if any assigned focus target died/invalidated so focus re-picks on this tick instead of waiting FGRP_T.
    kw = fb.reg(cx.t('i32'))
    aw = _army_loop(fb, b, my_armies, mlen, kw, 'wk', 'end')
    wv = b.call('haxe.ds.ObjectMap.get', fgt, fb.dyn(aw))
    fb.op('JNull', reg=wv, offset='wk')
    wke = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=wke, src=wv)
    _target_invalid(fb, b, cx, fac, wke, 'go')
    fb.op('JAlways', offset='wk')
    fb.label('go')
    orders = b.field(b.field(ctrl, 'aiOrders'), 'orders')
    fb.op('JNull', reg=orders, offset='end')
    armies = b.field(state, 'armies')
    fb.op('JNull', reg=armies, offset='end')
    fgsent = _global_map(fb, b, cx, 'fgsent')
    fk = {n: _fac_map(fb, b, cx, 'fk' + n, fac) for n in FK + ('tg', 'bn')}
    zero, one, big = b.const('f64', 0), b.const('f64', 1), b.const('f64', BIG)
    ref_t = cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value
    noref, nul_e = fb.reg(ref_t), fb.reg(cx.t('ent.Entity'))
    for r_ in (noref, nul_e):
        fb.op('Null', dst=r_)

    def ops(st, armor):
        return b.call('$HPowerScore.offensivePotential', st, armor)

    def fmap_get(name, key, dst=None, missing='end'):
        return _map_val(fb, b, cx, fk[name], key, missing, dst)

    def skip_owned(army, skip):
        _is_assassin(fb, b, cx, army, skip)
        deploy_move_owned(fb, b, cx, army, t, skip)
        ship_micro_block(fb, b, cx, army, t, skip)
        ok_df = _uid('fndf')
        fb.op('JFalse', cond=b.call('ent.Unit.isFlying', army), offset=ok_df)
        fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', army), offset=skip)
        fb.label(ok_df)

    # ---- pass 0: last pass's assignments are remembered (`fgr` army -> its structure: released below unless assigned again), then all stamps cleared
    k0 = fb.reg(cx.t('i32'))
    a0 = _army_loop(fb, b, my_armies, mlen, k0, 'p0', 'p0d')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', fgt, fb.dyn(a0)), offset='p0n')
    gv0 = b.call('haxe.ds.ObjectMap.get', fgg, fb.dyn(a0))
    fb.op('JNull', reg=gv0, offset='p0n')
    b.call('haxe.ds.ObjectMap.set', fgr, fb.dyn(a0), gv0)
    fb.label('p0n')
    for mp in (fgt, fgs, fgm, fgg):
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
        exposed, exposed_arm = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Mov', dst=ML, src=b.field(M, 'life'))
        barm = b.call('ent.Entity.get_armor', M)
        coup_mb = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=coup_mb, value=False)
        fb.op('JSLte', a=ML, b=zero, offset=E('cmb_d'))
        cm_s = b.as_a(M, 'ent.Structure', E('cmb_d'))
        fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', cm_s), offset=E('cmb_d'))
        cm_o = b.call('ent.Entity.get_owner', M)
        fb.op('JNull', reg=cm_o, offset=E('cmb_d'))
        fb.op('JEq', a=cm_o, b=fac, offset=E('cmb_d'))
        fb.op('JSGt', a=b.call('ent.Entity.get_lifeRatio', M), b=b.const('f64', FGRP_COUP_HP), offset=E('cmb_d'))
        fb.op('Bool', dst=coup_mb, value=True)
        fb.label(E('cmb_d'))
        for r_ in (GL, GAw, SD, BG, exposed, exposed_arm):
            fb.op('Mov', dst=r_, src=zero)
        # the structure's standing record (state per faction and structure)
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', fk['t0'], fb.dyn(M)), offset=E('rh'))
        for name, val in (('t0', t), ('l0', zero), ('lp', zero), ('tp', t), ('hit', zero), ('bs', zero)):
            b.call('haxe.ds.ObjectMap.set', fk[name], fb.dyn(M), fb.dyn(val))
        fb.label(E('rh'))
        if order is not None:
            # Engine occupation state (post-radius 20: occupiedStructure/contestingStructure == M, not CAPL_R=60).
            our_occ, occ_cont = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
            for r_ in (our_occ, occ_cont):
                fb.op('Bool', dst=r_, value=False)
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
            for r_ in (keep_a, keep_p, keep_f):
                fb.op('Null', dst=r_)
            keep_l, keep_pl, keep_fd = (fb.reg(cx.t('f64')) for _ in range(3))
            for r_, s_ in ((keep_l, b.const('f64', -1)), (keep_pl, b.const('f64', -1)), (keep_fd, big)):
                fb.op('Mov', dst=r_, src=s_)
        # ---- our side: the members
        mem = _new_array(fb, b, cx)
        ms, mob, mocc, mmem = (_newmap(fb, b, cx) for _ in range(4))
        dmemM = fb.reg(cx.t('f64'))
        fb.op('Mov', dst=dmemM, src=big)
        if order is None:
            mamp, mart = _newmap(fb, b, cx), _newmap(fb, b, cx)
            nfront, screen, n_in95, n_in75 = (fb.reg(cx.t('i32')) for _ in range(4))
            for r_ in (nfront, screen, n_in95, n_in75):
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
        # Campaign first, then newest order. A stale second membership cannot overwrite its commands.
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', fgg, fb.dyn(a)), offset=E('m'))
        skip_owned(a, E('m'))
        ae = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=ae, src=a)
        held = fb.reg(cx.t('bool'))
        fb.op('Call1', dst=held, fun=helpers['wormonly'], arg0=ae)
        fb.op('JTrue', cond=held, offset=E('m'))
        fb.op('Bool', dst=held, value=False)
        _emerg_held(fb, b, cx, a, held, E('ne1'))
        fb.op('JAlways', offset=E('m'))
        fb.label(E('ne1'))
        skip_withdrawing(fb, b, cx, a, t, E('m'))
        dmM = b.call('ent.Entity.getDistTo', ae, M)
        fb.op('JSGt', a=dmM, b=b.const('f64', FGRP_MEM_R), offset=E('m'))
        stt = b.call('$HCombatStats.unitCombatStats', a)
        fb.op('JNull', reg=stt, offset=E('m'))
        life, arm = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
        fb.op('Mov', dst=life, src=b.field(ae, 'life'))
        fb.op('JSLte', a=life, b=zero, offset=E('m'))
        fb.op('Mov', dst=arm, src=b.call('ent.Entity.get_armor', ae))
        ob = siege_power(fb, b, cx, a, M, ML, stt, barm)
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
            # Retain one non-flying occupier on M (prefer hasSafeRegen + max life; fallback nearest <= CAPL_R).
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
            # Pin siege specialists: mart (artillery: range > 80, canUndeploy, HeavyDemo) and mamp (flamers within amp_pin_r).
            fb.op('JSGt', a=b.call('ent.Entity.get_attackRange', ae), b=b.const('f64', FGRP_LONGRANGE_R), offset=E('part'))
            fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset=E('pcu_d'))
            fb.op('JTrue', cond=b.call('ent.Unit.canUndeploy', a), offset=E('part'))
            fb.label(E('pcu_d'))
            if art_kinds or amp_kinds:
                ak = b.cast(fb.get(a, 'kind'), 'String')
                fb.op('JNull', reg=ak, offset=E('pfront'))
                for sk in art_kinds:
                    fb.op('JEq', a=b.call('String.__compare', ak, fb.dyn(fb.string(sk))), b=b.const('i32', 0), offset=E('part'))
                for sk in amp_kinds:
                    fb.op('JEq', a=b.call('String.__compare', ak, fb.dyn(fb.string(sk))), b=b.const('i32', 0), offset=E('pamp'))
            fb.label(E('pfront'))
            fb.op('Incr', dst=nfront)
            fb.op('JSGt', a=dmM, b=b.const('f64', FGRP_SIEGE_AT_R), offset=E('namp'))
            fb.op('Incr', dst=screen)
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
        # A nearby screen and guns already in range can take fire. Marchers cannot tank it.
        fb.op('JSGt', a=ob, b=zero, offset=E('exposed'))
        fb.op('JSGt', a=dmM, b=b.const('f64', FGRP_SIEGE_AT_R), offset=E('reserve'))
        fb.label(E('exposed'))
        fb.op('Add', dst=exposed, a=exposed, b=life)
        fb.op('Add', dst=exposed_arm, a=exposed_arm, b=arm)
        fb.label(E('reserve'))
        fb.op('Add', dst=SD, a=SD, b=ob)
        b.call('haxe.ds.ObjectMap.set', ms, fb.dyn(a), fb.dyn(stt))
        b.call('haxe.ds.ObjectMap.set', mob, fb.dyn(a), fb.dyn(ob))
        b.call('hl.types.ArrayObj.push', mem, fb.dyn(a))
        b.call('haxe.ds.ObjectMap.set', fgg, fb.dyn(a), fb.dyn(M))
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
        rv = focus_pref(fb, b, cx, fac, M, t, fk)
        fb.op('JNull', reg=rv, offset=E('rt'))
        fb.op('SafeCast', dst=rtg, src=rv)
        fb.label(E('rt'))
        dropped = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=dropped, value=False)
        fb.op('JSLte', a=n, b=b.const('i32', 0), offset=E('nh2'))
        fb.op('JSLte', a=GL, b=zero, offset=E('nh2'))
        fb.op('SDiv', dst=GA, a=GAw, b=GL)
        # Use the field horizon before contact or during occupation. Neither can start a finish race.
        work = siege_work(fb, b, cx, fk, M, t, ML, SD, rtg)
        fb.op('Mov', dst=Tb, src=b.const('f64', HORIZON))
        fb.op('JSLte', a=SD, b=zero, offset=E('tb'))
        fb.op('SDiv', dst=GA, a=exposed_arm, b=exposed)
        fb.op('SDiv', dst=Tb, a=work, b=SD)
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
        # Finish-race needs a live target and immediate damage even on the low-HP path.
        finish_race = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=finish_race, value=False)
        fb.op('JSLte', a=SD, b=zero, offset=E('fr_d'))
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
        fb.op('Mul', dst=efl, a=exposed, b=b.const('f64', FGRP_RACE_SURV))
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
            # Main-base siege state: at_base (dmemM <= 95), sab_active, breached, and burn_base.
            at_base, has_drop, breached, burn_base = (fb.reg(cx.t('bool')) for _ in range(4))
            for r_ in (at_base, has_drop, breached, burn_base):
                fb.op('Bool', dst=r_, value=False)
            fb.op('JSGt', a=dmemM, b=b.const('f64', FGRP_SIEGE_AT_R), offset=E('ab_d'))
            fb.op('Bool', dst=at_base, value=True)
            fb.label(E('ab_d'))
            sab_active, sab_finish = breach_window(fb, b, cx, M, t, barm, Tb)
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
            fb.op('JSLte', a=SD, b=zero, offset=E('bb_d'))
            fb.op('JSLt', a=n_in95, b=b.const('i32', FGRP_BREACH_N95), offset=E('bb_d'))
            fb.op('JSLt', a=screen, b=b.const('i32', 2), offset=E('bb_d'))
            fb.op('JTrue', cond=sab_finish, offset=E('bb_tb'))
            fb.op('JSLt', a=n_in95, b=b.const('i32', 6), offset=E('bb_d'))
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
            fb.op('Add', dst=efq, a=edps, b=BG)
            fb.op('Mul', dst=efq, a=efq, b=Tb)
            fb.op('JFalse', cond=sab_finish, offset=E('bb_ns'))
            fb.op('Mul', dst=efl, a=exposed, b=b.const('f64', FGRP_SAB_SURV))
            fb.op('JAlways', offset=E('bb_check'))
            fb.label(E('bb_ns'))
            fb.op('Add', dst=ndef, a=ndef, b=ndef)
            fb.op('JSLt', a=n_in95, b=ndef, offset=E('bb_d'))
            fb.op('Mul', dst=efl, a=exposed, b=b.const('f64', FGRP_ADV_SURV))
            fb.label(E('bb_check'))
            fb.op('JSGte', a=efq, b=efl, offset=E('bb_d'))
            fb.op('Bool', dst=burn_base, value=True)
            fb.label(E('bb_d'))
        # ---- the enemies
        bx, bacc = fb.reg(cx.t('ent.Army')), fb.reg(cx.t('haxe.ds.ObjectMap'))
        for r_ in (bx, bacc):
            fb.op('Null', dst=r_)
        bscore, bttk, bdc, bdk = (fb.reg(cx.t('f64')) for _ in range(4))
        for r_ in (bscore, bttk, bdc, bdk):
            fb.op('Mov', dst=r_, src=zero)
        ncand, bcont = fb.reg(cx.t('i32')), fb.reg(cx.t('bool'))
        fb.op('Mov', dst=ncand, src=b.const('i32', 0))
        fb.op('Bool', dst=bcont, value=False)
        if order is None:
            # A burn opportunity can wait for the initial defender hold, a finish race cannot.
            # Recheck only that defender. If it is gone or no longer reachable, resume the
            # siege immediately instead of picking another defender and restarting the hold.
            fb.op('JFalse', cond=burn_base, offset=E('scan'))
            fb.op('JTrue', cond=finish_race, offset=E('xd'))
            fb.op('JNull', reg=rtg, offset=E('xd'))
            age = _age(fb, b, cx, fk['t0'], M, t, E('xd'))
            fb.op('JSGte', a=age, b=b.const('f64', FGRP_HOLD_T), offset=E('xd'))
            fb.label(E('scan'))
        xi = fb.reg(cx.t('i32'))
        x = _army_loop(fb, b, armies, b.field(armies, 'length'), xi, E('x'), E('xd'))
        if order is None:
            fb.op('JFalse', cond=burn_base, offset=E('any'))
            fb.op('JNotEq', a=x, b=rtg, offset=E('x'))
            fb.label(E('any'))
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
            xvip, xtgt = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
            for r_ in (xvip, xtgt):
                fb.op('Bool', dst=r_, value=False)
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
        # Dying enemy Main Base coup de grâce: never divert units within FGRP_COUP_R onto defenders.
        fb.op('JFalse', cond=coup_mb, offset=E('yc_ok'))
        fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ye, M), b=b.const('f64', FGRP_COUP_R), offset=E('y'))
        fb.label(E('yc_ok'))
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
            fb.op('JSGt', a=rngc, b=b.const('f64', FGRP_MELEE_R), offset=E('y'))
            fb.label(E('ym_ok'))
        else:
            fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', mocc, fb.dyn(y)), offset=E('y'))
        lvq = fb.reg(cx.t('i32'))
        fb.op('Call3', dst=lvq, fun=helpers['leave'], arg0=ye, arg1=xe, arg2=nul_e)
        fb.op('JSLt', a=lvq, b=b.const('i32', 0), offset=E('y'))  # includes combo and Army.canFightWith checks
        stm = b.call('haxe.ds.ObjectMap.get', ms, fb.dyn(y))
        fb.op('JNull', reg=stm, offset=E('y'))
        fb.op('Mov', dst=oc, src=ops(stm, armc))
        fb.op('JSLte', a=oc, b=zero, offset=E('y'))
        fb.op('Mov', dst=rm, src=b.call('ent.Entity.getAttackDist', ye, xe))
        # getDistTo measures center distance. Army.isInAttackRange counts both radii except for flag 18.
        fb.op('JTrue', cond=b.call('ent.Unit.hasFlag', y, b.const('i32', 18)), offset=E('reach'))
        fb.op('Add', dst=rm, a=rm, b=b.call('ent.Army.get_radius', y))
        fb.op('Add', dst=rm, a=rm, b=b.call('ent.Army.get_radius', x))
        fb.label(E('reach'))
        if order is None:
            # When at_base, never pull far-side siege units (> FGRP_BASE_UNIT_R away and out of weapon range) off M.
            fb.op('JFalse', cond=at_base, offset=E('ybr_ok'))
            fb.op('JTrue', cond=finish_race, offset=E('ybr_ok'))
            fb.op('JSLt', a=dm, b=rm, offset=E('ybr_ok'))
            fb.op('JSGt', a=dm, b=b.const('f64', FGRP_BASE_UNIT_R), offset=E('y'))
            fb.label(E('ybr_ok'))
        fb.op('Mov', dst=sm, src=b.call('ent.Unit.getSpeed', y, noref))
        fb.op('Mov', dst=th, src=zero)
        fb.op('JSLt', a=dm, b=rm, offset=E('th'))
        # A stationary battery outside its range cannot contribute to a village fight either.
        fb.op('JSLte', a=sm, b=zero, offset=E('y'))
        fb.op('JSLte', a=sm, b=one, offset=E('thf'))
        fb.op('Sub', dst=th, a=dm, b=rm)
        fb.op('SDiv', dst=th, a=th, b=sm)
        fb.op('JAlways', offset=E('th'))
        fb.label(E('thf'))
        fb.op('Sub', dst=th, a=dm, b=rm)
        fb.label(E('th'))
        # Field fights use arrival order. In a race, spend the least siege power possible
        # and rule out anyone who cannot fire before the structure falls.
        obm = fb.reg(cx.t('f64'))
        fb.op('Sub', dst=obm, a=zero, b=th)
        fb.op('JFalse', cond=finish_race, offset=E('ranked'))
        fb.op('JSGte', a=th, b=Tb, offset=E('y'))
        _map_val(fb, b, cx, mob, y, E('y'), obm)
        fb.op('Add', dst=obm, a=obm, b=one)
        fb.op('SDiv', dst=obm, a=oc, b=obm)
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
        fb.op('JTrue', cond=finish_race, offset=E('gadd'))
        fb.op('JSLt', a=thb, b=ttk, offset=E('gadd'))
        if order is None:
            # Raw DPS is optimistic. Keep nearby base escorts as insurance, but their
            # late arrival must never increase the predicted time to kill.
            jlim = fb.reg(cx.t('f64'))
            fb.op('Mov', dst=jlim, src=b.const('f64', FGRP_JOIN_MAX_T))
            fb.op('JFalse', cond=at_base, offset=E('gjl'))
            fb.op('Mov', dst=jlim, src=b.const('f64', FGRP_BASE_JOIN_T))
            fb.label(E('gjl'))
            fb.op('JSLte', a=thb, b=jlim, offset=E('gjoin'))
        fb.op('JAlways', offset=E('gd'))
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
        fb.label(E('gjoin'))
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
        # The standing record is refreshed after selection. Count damage on this pass too.
        last_life = fmap_get('lp', M, missing=E('nst'))
        fb.op('JSLt', a=lc, b=last_life, offset=E('nst'))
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
        fb.op('JSLt', a=p_, b=work, offset=E('tbl'))
        fb.op('SDiv', dst=tb2, a=work, b=srest)  # the remaining group finishes it during the kill
        fb.op('JAlways', offset=E('tb2'))
        fb.label(E('tbl'))
        fb.op('Sub', dst=tb2, a=work, b=p_)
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
        for r_, s_ in ((bx, x), (bacc, acc), (bttk, ttk), (bdc, dc), (bdk, dk), (bcont, xcont)):
            fb.op('Mov', dst=r_, src=s_)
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
        we = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=we, src=w)
        fb.op('JEq', a=b.call('ent.Entity.getFightingTarget', we), b=bxe, offset=E('assigned'))
        focus_sent(fb, b, cx, we, bxe, t, E('assigned'))
        _approaching_attack(fb, b, cx, w, fb.string('ArmyFight'), bxe, E('assigned'))
        res = _do_on(fb, b, cx, we, 'ArmyFight', bxe, fac)
        _if_rejected(fb, b, cx, res, E('w'))
        b.call('haxe.ds.ObjectMap.set', fgsent, fb.dyn(we), fb.dyn(bxe))
        b.call('haxe.ds.ObjectMap.set', fgsn, fb.dyn(we), fb.dyn(t))
        fb.label(E('assigned'))
        # A previous gather stop no longer owns this army. It may need a new stop after the fight.
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'ghold'), fb.dyn(w))
        b.call('haxe.ds.ObjectMap.set', fgt, fb.dyn(w), fb.dyn(bxe))
        b.call('haxe.ds.ObjectMap.set', fgs, fb.dyn(w), fb.dyn(t))
        b.call('haxe.ds.ObjectMap.remove', fgr, fb.dyn(w))
        fb.op('Incr', dst=na)
        fb.op('JAlways', offset=E('w'))
        fb.label(E('wh'))
        fb.op('JFalse', cond=coup_mb, offset=E('wh_nc'))
        wce = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=wce, src=w)
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', wce, M), b=b.const('f64', FGRP_COUP_R), offset=E('wh_nc'))
        wcf = b.call('ent.Entity.getFightingTarget', wce)
        fb.op('JNull', reg=wcf, offset=E('wh_s'))
        fb.op('JEq', a=wcf, b=M, offset=E('wh_s'))
        b.call('haxe.ds.ObjectMap.set', fgr, fb.dyn(w), fb.dyn(M))
        fb.op('JAlways', offset=E('wh_s'))
        fb.label(E('wh_nc'))
        fb.op('JTrue', cond=finish_race, offset=E('wh_s'))
        if order is None:
            fb.op('JFalse', cond=breached, offset=E('wh_s'))
            fb.op('JTrue', cond=at_base, offset=E('wh_s'))
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mocc, fb.dyn(w)), offset=E('w'))
        fb.label(E('wh_s'))
        can_hit_target(fb, b, cx, w, M, E('w'))
        b.call('haxe.ds.ObjectMap.set', fgm, fb.dyn(w), fb.dyn(t))
        fb.op('JAlways', offset=E('w'))
        fb.label(E('wd'))
        # Rejected orders cannot establish a hold or start a damage observation.
        fb.op('JSLte', a=na, b=b.const('i32', 0), offset=E('nb2'))
        b.call('haxe.ds.ObjectMap.set', fk['seen'], fb.dyn(M), fb.dyn(t))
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
        fb.op('JFalse', cond=coup_mb, offset=E('v_nc'))
        w2c = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=w2c, src=w2_)
        fb.op('JSLte', a=b.call('ent.Entity.getDistTo', w2c, M), b=b.const('f64', FGRP_COUP_R), offset=E('v_st'))
        fb.label(E('v_nc'))
        fb.op('JFalse', cond=finish_race, offset=E('v_mo'))
        fb.op('JSGt', a=ncand, b=b.const('i32', 0), offset=E('v_st'))
        fb.label(E('v_mo'))
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', mocc, fb.dyn(w2_)), offset=E('v'))
        fb.label(E('v_st'))
        can_hit_target(fb, b, cx, w2_, M, E('v'))
        b.call('haxe.ds.ObjectMap.set', fgm, fb.dyn(w2_), fb.dyn(t))
        fb.op('JTrue', cond=coup_mb, offset=E('v_rd'))
        if order is None:
            fb.op('JTrue', cond=burn_base, offset=E('v_rd'))
            fb.op('JFalse', cond=breached, offset=E('v_rd'))
        fb.op('JAlways', offset=E('v'))
        fb.label(E('v_rd'))
        w2e = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=w2e, src=w2_)
        wft = b.call('ent.Entity.getFightingTarget', w2e)
        fb.op('JNull', reg=wft, offset=E('v'))
        fb.op('JEq', a=wft, b=M, offset=E('v'))
        b.call('haxe.ds.ObjectMap.set', fgr, fb.dyn(w2_), fb.dyn(M))
        fb.op('JAlways', offset=E('v'))
        fb.label(E('vd'))
        fb.op('JAlways', offset=E('end_focus'))
        fb.label(E('nh2'))
        b.call('haxe.ds.ObjectMap.remove', fk['bt'], fb.dyn(M))  # next group starts a fresh observation
        fb.label(E('end_focus'))
        fb.op('JNull', reg=rtg, offset=E('e'))
        b.call('haxe.ds.ObjectMap.remove', fk['tg'], fb.dyn(M))
        b.call('haxe.ds.ObjectMap.remove', fk['seen'], fb.dyn(M))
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
    # Pre-commit marchers stay out of camp until strike commits (`bks.STRIKE` active); empty camp clears stale focus.
    _strike_active(fb, b, cx, cbase, 'camp_d')
    bcmc = _global_map(fb, b, cx, bks.CLAIMED)
    ck, cq = fb.reg(cx.t('i32')), fb.reg(cx.t('f64'))
    ca = _army_loop(fb, b, my_armies, mlen, ck, 'cg', 'cgd')
    fb.op('JNotNull', reg=b.field(ca, 'harvestComponent'), offset='cg')
    skip_owned(ca, 'cg')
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
    # Membership of a different group this pass cannot authorize a return to the old siege.
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', fgg, fb.dyn(ra)), b=rmv, offset='rl')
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
    skip_withdrawing(fb, b, cx, ra, t, 'rl')
    # Avoid treason on structures of factions we are not at war with (e.g. ForcePeace/truce ended the group).
    rto = b.call('ent.Entity.get_owner', rtge)
    fb.op('JNull', reg=rto, offset='rl3')  # neutral: no status
    fb.op('JEq', a=rto, b=fac, offset='rl3')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', state, fac, rto), offset='rl')
    fb.label('rl3')
    # Never issue ArmySiege on campaign base pre-strike or for marchers walking to the ring (go.py owns Move).
    fb.op('JNotEq', a=rtge, b=cbase, offset='rl_ncb')
    _strike_active(fb, b, cx, rtge, 'rl')
    fb.label('rl_ncb')
    bks.march_member(fb, b, cx, ra, 'rl_mm', 'rl_ok', be=rtge)
    fb.label('rl_mm')
    _strike_active(fb, b, cx, rtge, 'rl')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', rae, rtge), b=b.const('f64', BC_ARR_RING + BC_KS_AT), offset='rl')
    fb.label('rl_ok')
    can_hit_target(fb, b, cx, ra, rtge, 'rl')
    fb.op('JEq', a=b.call('ent.Entity.getFightingTarget', rae), b=rtge, offset='rl_hold')
    _approaching_attack(fb, b, cx, ra, fb.string('ArmySiege'), rtge, 'rl_hold')
    resumed = _do_on(fb, b, cx, rae, 'ArmySiege', rtge, fac)
    _if_rejected(fb, b, cx, resumed, 'rl')
    fb.label('rl_hold')
    b.call('haxe.ds.ObjectMap.set', fgm, fb.dyn(ra), fb.dyn(t))
    fb.op('JAlways', offset='rl')
    fb.label('rld')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
