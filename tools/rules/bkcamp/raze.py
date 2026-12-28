"""Base-kill campaign section: the direct raze (waves, one column, the drop step-in, the siege of B, the go hold, the
occupation Raze)."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.commands import LEASE_FOCUS, _do_on, _if_rejected, _move_to, _moving_to_point, _treason_target, build_cmd_lease_held
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.bkcamp.go import BC_APPROACH, BC_KS_AT, BC_KS_RING, _skip_bk_excluded
from rules.bkcamp.gohelper import emit_coup_ready, emit_coup_refill
from rules.leave import can_hit_target, divert_log
from rules.focus import focus_assigned, struct_amp_units

BC_COH_FAR = 1450    # one column: a walker farther than this from the base is no anchor (a straggler far behind)
BC_DR_SUP = 0.15     # ... unless below this supply share (starving; 0.3 dropped Fremen's walkers 550 out, before the
                     # drop at the attack could refill them, match 55)
BC_SD_IN_T = 6       # direct raze: with our drop on the base's zone, an army outside it is walked in this often
BC_COH_WAIT = 60     # ... on our own land only, at most this many s
BC_COH = 150         # direct raze: an army this much nearer the base than its member's rearmost walker waits for it
BC_WAVE_JOIN = 40    # ... an army reaching the strike point this many s after its wave left follows it
BC_WAVE2_K = 0.5     # ... a second wave in the same go needs this share of the first wave's power
BC_PACK_WORM_T = 40  # ... and no walker of ours waits out a worm (it holds the wave at most this many s)
BC_LONGRANGE_R = 80.0   # main-base gun range: units with attackRange > this outrange base guns
BC_STANDOFF_MIN = 82.0  # stand-off siege band floor (outside 80u gun circle)
BC_RANGE_MARGIN = 2.0   # effective firing range margin (attackRange - this)
BC_IMMOBILE_SPD = 0.1   # deployed zero-speed unit threshold for out-of-range unfreeze
BC_UNFREEZE_T = 6       # s: throttle on unfreeze Move (> 4 s undeploy so an active undeploy completes)
BC_LIVE_JOIN_NF = 2     # min active base-engaging friendlies in garr to let healthy late reinforcements join live siege
BC_LIVE_JOIN_LIFE = 0.70  # min lifeRatio for a late reinforcement to join an active live siege
BC_LIVE_JOIN_SUP = 0.50   # min supply share (when maxSupply > 0) for a late reinforcement to join an active live siege


def _emit_raze_live_join(cx):
    """Standalone HL helper (0 extra regs in build_bk_campaign): `(garr, be, dx) -> bool`.
    True when `dx` is healthy (`lifeRatio >= BC_LIVE_JOIN_LIFE`, `maxSupply <= 0 || supply >= BC_LIVE_JOIN_SUP * maxSupply`)
    AND at least `BC_LIVE_JOIN_NF` (2) other living non-harvester friendlies in `garr` are actively fighting `be`
    (`getFightingTarget == be`) or fighting within `BC_LONGRANGE_R` (80u) of `be`."""
    fb = FB(cx, [cx.t('hl.types.ArrayObj'), cx.t('ent.Entity'), cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    garr, be, dx = 0, 1, 2
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=garr, offset='end')
    fb.op('JNull', reg=be, offset='end')
    fb.op('JNull', reg=dx, offset='end')
    zero = b.const('f64', 0)
    dxe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=dxe, src=dx)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', dxe), b=b.const('f64', float(BC_LIVE_JOIN_LIFE)), offset='end')
    ms = b.call('ent.Army.get_maxSupply', dx)
    fb.op('JSLte', a=ms, b=zero, offset='sup_ok')
    req_s = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=req_s, a=ms, b=b.const('f64', float(BC_LIVE_JOIN_SUP)))
    fb.op('JSLt', a=b.call('ent.Army.get_supply', dx), b=req_s, offset='end')
    fb.label('sup_ok')
    i, cnt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=b.const('i32', 0))
    need = b.const('i32', BC_LIVE_JOIN_NF)
    r_near = b.const('f64', float(BC_LONGRANGE_R))
    ae = fb.reg(cx.t('ent.Entity'))
    a = _army_loop(fb, b, garr, b.field(garr, 'length'), i, 'lj', 'end')
    fb.op('JEq', a=a, b=dx, offset='lj')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='lj')
    fb.op('Mov', dst=ae, src=a)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ae), offset='lj')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', ae), offset='lj')
    fb.op('JEq', a=b.call('ent.Entity.getFightingTarget', ae), b=be, offset='lj_hit')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ae, be), b=r_near, offset='lj')
    fb.label('lj_hit')
    fb.op('Incr', dst=cnt)
    fb.op('JSLt', a=cnt, b=need, offset='lj')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def _emit_raze_focus_guard(cx, new_ids=None):
    """Cached standalone HL helper (1 reg in build_bk_campaign): `(dx: ent.Army, now: f64) -> i32`.
    Returns 1 if focus.py actively assigned `dx` (`fgt[dx]` live && `fgsn[dx] > now - 5.0`),
    2 if `aimod_cmd_lease_held(dx, LEASE_FOCUS)` is True, else 0."""
    fid = cx.__dict__.get('_raze_focus_guard_fid')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    lheld = build_cmd_lease_held(cx, new_ids)
    fb = FB(cx, [cx.t('ent.Army'), cx.t('f64')], cx.t('i32'))
    b = B(fb)
    out = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=out, src=b.const('i32', 0))
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fgv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'fgt'), fb.dyn(0))
    fb.op('JNull', reg=fgv, offset='chk_lease')
    fge = b.as_a(fgv, 'ent.Entity', 'chk_lease')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', fge), offset='chk_lease')
    age = _age(fb, b, cx, _global_map(fb, b, cx, 'fgsn'), 0, 1, 'chk_lease')
    fb.op('JSGte', a=age, b=b.const('f64', 5.0), offset='chk_lease')
    fb.op('Mov', dst=out, src=b.const('i32', 1))
    fb.op('JAlways', offset='end')
    fb.label('chk_lease')
    held = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=held, fun=lheld, arg0=0, arg1=b.const('i32', LEASE_FOCUS))
    fb.op('JFalse', cond=held, offset='end')
    fb.op('Mov', dst=out, src=b.const('i32', 2))
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    fid = fb.build()
    cx.__dict__['_raze_focus_guard_fid'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def _heavy_demo_units():
    """Unit ids carrying HeavyDemo_Trait (data-derived from game_rows; vanilla: C_Drone*, C_Ship, F_Frigate)."""
    units = {u['id']: u for u in game_rows('unit', False)}
    out = set()
    for uid, u in units.items():
        x, seen = u, set()
        while x is not None and x['id'] not in seen:
            seen.add(x['id'])
            if any(tr.get('ref') == 'HeavyDemo_Trait' for tr in (x.get('traits') or [])):
                out.add(uid)
                break
            x = units.get(x.get('inherits'))
    return out


def _emit_raze(c):
    """The direct raze: waves at the strike point, one column, the drop step-in,
    the siege of B, the go hold and the occupation Raze."""
    (_route_move, apok, apx, apy, apz, b, bcl, bcmc, be, cx, dd, fac, fb, garr, gprs, gsup, ghold, gt, helpers,
     ld, mm_, n, orders, pw, st, stg, t, zero,) = _take(c, '_route_move apok apx apy apz b bcl bcmc be cx dd fac fb garr gprs gsup ghold gt '
        'helpers ld mm_ n orders pw st stg t zero')
    fb.label('go_dr')
    fac_d0, t_d0, i0_0 = fb.dyn(fac), fb.dyn(t), b.const('i32', 0)
    b.call('haxe.ds.ObjectMap.set', bcl, fac_d0, t_d0)
    _late_member_wave(fb, b, cx, fac, be, t, gt, BC_WAVE_JOIN)  # a member late to the committed strike waits for the pack bar (shared.py)
    # no walk timers: the wave leaves the ring together
    dwq, dwm = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # scratch below
    djx, djy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # the stack's fight point a walker is called to (`_march_join`)
    fb.label('dw_go')
    dns, dfg = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=n, src=i0_0)
    fb.op('Mov', dst=dns, src=i0_0)
    fb.op('Mov', dst=dfg, src=i0_0)  # ours fighting near the base
    dk = fb.reg(cx.t('i32'))
    dq, dmn = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dmn, src=b.const('f64', 1 << 20))
    # one column: the rearmost walker's distance to the base (not fighting, not dying, beyond BC_DR_AT); an army more
    # than BC_COH nearer the base than it waits (user 2026-10-25: Fremen's 10 armies walked strung out over 300+, each
    # at its own speed and worm stops, and arrived one by one)
    dleft = fb.reg(cx.t('bool'))  # a wave left from the ring this pass
    fb.op('Bool', dst=dleft, value=False)
    drear = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=drear, src=zero)
    m_sent = _global_map(fb, b, cx, bks.SENT)
    drk = fb.reg(cx.t('i32'))
    drx_ = _army_loop(fb, b, garr, b.field(garr, 'length'), drk, 'drr', 'drrd')
    fb.op('JNotNull', reg=b.field(drx_, 'harvestComponent'), offset='drr')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', drx_), b=b.const('f64', float(LIFE_CRIT)), offset='drr')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', drx_), offset='drr')
    drkv = b.call('haxe.ds.ObjectMap.get', m_sent, fb.dyn(drx_))  # one we send (not resupplying)
    fb.op('JNull', reg=drkv, offset='drr')
    fb.op('SafeCast', dst=dq, src=drkv)
    fb.op('Sub', dst=dq, a=t, b=dq)
    fb.op('JSGt', a=dq, b=b.const('f64', BC_CLAIM_KEEP), offset='drr')
    # with a strike point only a wave member of this go anchors the column (review 2026-10-25: an army parked for the
    # next go held the wave on its way in)
    fb.op('JFalse', cond=apok, offset='drr_ok')
    bks.wave_left(fb, b, cx, drx_, 'drr', dst=dq)
    fb.op('JSLt', a=dq, b=gt, offset='drr')
    fb.label('drr_ok')
    fb.op('Mov', dst=dq, src=b.call('ent.Entity.getDistTo', drx_, be))
    fb.op('JSLte', a=dq, b=b.const('f64', BC_DR_AT), offset='drr')
    fb.op('JSGt', a=dq, b=b.const('f64', BC_COH_FAR), offset='drr')  # a straggler far behind: no anchor
    fb.op('JSLte', a=dq, b=drear, offset='drr')
    fb.op('Mov', dst=drear, src=dq)
    fb.op('JAlways', offset='drr')
    fb.label('drrd')
    # whole-army waves (user 2026-10-25, match 61: Harkonnen's armies came free one at a time and each walked into
    # Arrakeen's guns alone; "people go for the base with whole armies for impact"): an army behind our strike point
    # goes there first; the armies at it leave together (the ring bar commits the strike; no pack bar; was BC_DR_PACK_K of all our walkers' power (dpk at the strike
    # point, dall all walkers beyond BC_DR_AT); after this go's wave left (map `bcdep` faction -> time), later
    # arrivals wait there for the next go
    # the wave's pack is go.py's ready set (one eligibility for the commit and the dispatch: `_ready_gate`, the ring point,
    # not yet left with this go's wave): its power `dpk`, the support near the base `dall` (logged), the worm-held ones on
    # the point `dwh` (they hold the wave up to BC_PACK_WORM_T s)
    dpk, dall = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dpk, src=gprs)
    fb.op('Mov', dst=dall, src=gsup)
    dwh = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dwh, src=ghold)
    dpq = fb.reg(cx.t('f64'))
    dgone = fb.reg(cx.t('bool'))  # this go's wave already left
    fb.op('Bool', dst=dgone, value=False)
    dgv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.WAVE_GONE), fac_d0)
    fb.op('JNull', reg=dgv, offset='dg_d')
    fb.op('SafeCast', dst=dpq, src=dgv)
    fb.op('JSLt', a=dpq, b=gt, offset='dg_d')
    fb.op('Bool', dst=dgone, value=True)
    fb.label('dg_d')
    # the wave's objective is B from the strike commit: no field-army / turret-village rung (kit strike)
    dob = fb.reg(cx.t('ent.Entity'))  # the wave's objective this pass (dr_go / dr_mv): B
    fb.op('Mov', dst=dob, src=be)
    # our Supply Drop on the base's zone (rules/sdrop.py casts the campaign drop there; our `sdz` zone -> expiry):
    # while it runs, wave armies step into that zone and attack from inside it (user 2026-10-25: a main base is a
    # small zone, the attackers stood in the zones around it and got nothing from the drop)
    bdz = fb.reg(cx.t('ent.Zone'))
    fb.op('Mov', dst=bdz, src=b.call('ent.Entity.get_zone', be))
    fb.op('JNull', reg=bdz, offset='bdz_d')
    bdzv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, bks.DROP_ZONES, fac), fb.dyn(bdz))
    fb.op('JNull', reg=bdzv, offset='bdz_x')
    bdzq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=bdzq, src=bdzv)
    fb.op('JSGt', a=bdzq, b=t, offset='bdz_d')
    fb.label('bdz_x')
    fb.op('Null', dst=bdz)
    fb.label('bdz_d')
    siege_spec_kinds = sorted(struct_amp_units() | _heavy_demo_units())
    dxe = fb.reg(cx.t('ent.Entity'))
    dr_rng, dr_eff, dr_spd = (fb.reg(cx.t('f64')) for _ in range(3))
    dr_sref = fb.reg(cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value)
    fb.op('Null', dst=dr_sref)
    dwhy = fb.reg(cx.t('String'))
    ddep = fb.reg(cx.t('bool'))
    dx_ = _army_loop(fb, b, garr, b.field(garr, 'length'), dk, 'dr', 'drd')
    fb.op('JNotNull', reg=b.field(dx_, 'harvestComponent'), offset='dr')
    _skip_bk_excluded(c, dx_, 'dr')
    # a wave member in the campaign's own en-route strike (strike.py pass 3, map `strc`) is neither sent nor released: `_ready_gate` reads its
    # strike as `hold` and the release below (`bcmem loss hold`) ended the strike `owner` a second later (go.py's march loop, killplan
    # 20261218-005819). It keeps its membership; the strike hands the army back when it ends
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'strc'), fb.dyn(dx_)), offset='dr')
    # one eligibility for the commit and the dispatch (`_ready_gate`, as go.py counts the ready attackers): an army still at
    # the ring waits only if refilled; a wave member keeps going unless starving. Every refusal logs its reason (`skip`)
    drdq = bks.wave_left(fb, b, cx, dx_, 'dr_wk')
    fb.op('JSGte', a=drdq, b=gt, offset='dr_wd')
    fb.label('dr_wk')
    # a protected marcher of this go that stands on the ring is judged by the march's projection (`dr_wd`: the one test of the go's count, send
    # and pull), not by the entry's: the entry gate charges the ring fight's supply (BC_ARR_FIGHT_S) and the worm hold again, so a marcher that
    # had walked 600+ and reached the ring at 16-24 % supply was `skip refill`-refused here and lost its membership (`bcmem loss refill`) at
    # the wave's first dispatch, 5 of Fremen's 12 in killplan 20261218-070433 g2675: they stood on, or walked off the ring, and the wave went in
    # with 7. Standing, fighting or walking home drains alike (`Army_Supply_DrainCombatRatio` 1), so the walk it has made is not a reason to refuse
    # it the fight; only an army that never marched (or lost its membership) takes the entry's
    bks.march_member(fb, b, cx, dx_, 'dr_wd', 'dr_ent', be=be, fac=fac)
    fb.label('dr_ent')
    _ready_gate(fb, b, cx, helpers, orders, dx_, t, dwhy, 'dr_ent_sk', refill=True, be=be)
    fb.op('JAlways', offset='dr_g2')
    fb.label('dr_ent_sk')
    emit_coup_refill(fb, cx, helpers, orders, be, dx_, t, dwhy, ddep, new_ids=c.new_ids)
    fb.op('JTrue', cond=ddep, offset='dr_g2')
    fb.op('JAlways', offset='dr_sk')
    fb.label('dr_wd')
    _ready_gate(fb, b, cx, helpers, orders, dx_, t, dwhy, 'dr_sk', refill=False, worm='dr_wm')
    _arrive_gate(fb, b, cx, helpers, dx_, be, 'dr_st', 'dr_g2x', route=True, march=True)  # starving = cannot arrive with the life: the drop / home first
    fb.op('JAlways', offset='dr_g2')
    fb.label('dr_st')
    emit_coup_ready(fb, cx, helpers, be, dx_, ddep, new_ids=c.new_ids)
    fb.op('JTrue', cond=ddep, offset='dr_g2')
    fb.op('Mov', dst=dwhy, src=fb.string('starved'))
    fb.op('JAlways', offset='dr_sk')
    fb.label('dr_g2')
    # still ours before the strike / worm skip: a worm-held army (waiting on rock) kept its claim lapsing and dropped out
    # of the campaign after BC_CLAIM_KEEP (match 54: Fremen's 10 walkers 10 -> 0 on its own sand, 118 worm holds, none dead)
    _claim_member(fb, b, cx, helpers, bcmc, dx_, t, 'dr_cl', P_RAZE)
    b.call('haxe.ds.ObjectMap.set', m_sent, fb.dyn(dx_), t_d0)  # stays in garr
    fb.op('Mov', dst=dq, src=b.call('ent.Entity.getDistTo', dx_, be))
    fb.op('JSGte', a=dq, b=dmn, offset='dr_mn')
    fb.op('Mov', dst=dmn, src=dq)
    fb.label('dr_mn')
    # the group's focus (rules/focus.py, COMBAT-PUSH 3): an army the focus pass sent at an enemy is fighting for the raze, walking in
    # or already shooting: no ArmySiege over its ArmyFight (killplan 1580: two writers on one tick). When the pass releases it, the
    # pass itself sends ArmySiege back; an army fighting on beyond the base is then the chase below
    dfe = fb.reg(cx.t('ent.Entity'))
    focus_assigned(fb, b, cx, fac, dx_, t, dfe, 'dr_nfa')
    fb.op('Incr', dst=dfg)
    fb.op('JAlways', offset='dr')
    fb.label('dr_nfa')
    dchase = fb.reg(cx.t('bool'))  # a wave member fighting out beyond the base's reach: back on the base (below)
    fb.op('Bool', dst=dchase, value=False)
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', dx_), offset='dr_nf')
    fb.op('JSGt', a=dq, b=b.const('f64', BK_BAL_R), offset='dr')
    # a fight at the base is micro's (a defender that engages the siege there); a wave member of this go whose fight the shared
    # decision refuses (rules/leave.py: an army farther than BK_ENGAGE_R from the base, killplan 190306: Smugglers' wave 60-130
    # out after two Hawks, hp 99 -> 86) is on a chase: it is not counted as fighting at the base and gets its ArmySiege back at
    # once (dr_in2), as micro.py refuses the chase's ArmyFight. The question is the enemy's (route, place, window), asked of the
    # army's fight target; a fight with no army target (a structure) keeps the attacker's own distance test
    bks.wave_left(fb, b, cx, dx_, 'dr_fg', dst=dpq)
    fb.op('JSLt', a=dpq, b=gt, offset='dr_fg')
    dft = b.call('ent.Entity.getFightingTarget', dx_)
    dfa = b.as_a(dft, 'ent.Army', 'dr_pos')
    dlv = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=dlv, fun=helpers['leave'], arg0=dx_, arg1=dfa, arg2=be)
    fb.op('JSGte', a=dlv, b=b.const('i32', 0), offset='dr_fg')
    fb.op('Bool', dst=dchase, value=True)
    fb.op('JAlways', offset='dr_nf')
    fb.label('dr_pos')
    fb.op('JEq', a=dft, b=be, offset='dr_fg')  # long-range artillery (e.g. C_Drone at d=88) already sieging be is not chasing
    fb.op('JSLte', a=dq, b=b.const('f64', BK_ENGAGE_R), offset='dr_fg')
    fb.op('Bool', dst=dchase, value=True)
    fb.op('JAlways', offset='dr_nf')
    fb.label('dr_fg')
    fb.op('Incr', dst=dfg)  # micro has it, at the base
    fb.op('JAlways', offset='dr')
    fb.label('dr_nf')
    # one decision per army (review 2026-10-25: the wave, column, field-army and late-arrival rules had grown into
    # separate jumps: an army inside BC_DR_AT off the ring was orphaned, throttled armies stopped holding the go):
    #   in a wave of this go (`bcdpa` >= gt), or no strike point: inside BC_DR_AT engage (dr_in: the field army, else
    #   the base), else walk in as one column (dr_cc);
    #   not yet: to the strike point; at it (BC_AT_RING) the pack decides: leave (a wave), follow the wave that just
    #   left (BC_WAVE_JOIN), or wait.
    # Every branch that acts or is only throttled counts (`dr_actn` / `dr_acts`): the go holds while armies walk in.
    fb.op('Bool', dst=ddep, value=False)
    bks.wave_left(fb, b, cx, dx_, 'dr_dpn', dst=dpq)
    fb.op('JSLt', a=dpq, b=gt, offset='dr_dpn')
    fb.op('Bool', dst=ddep, value=True)
    fb.label('dr_dpn')
    fb.op('JTrue', cond=ddep, offset='dr_go')
    fb.op('JTrue', cond=apok, offset='dr_wv')
    # no strike point: committed once sent (the refill gate above then leaves it alone mid-attack)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.WAVE_LEFT), fb.dyn(dx_), fb.dyn(t))
    fb.op('Bool', dst=ddep, value=True)
    fb.label('dr_go')
    # one objective for the wave (user 2026-10-25, match 75: Harkonnen's wave scattered, some at the field target, some
    # at the turret village, the rest walking at B, flip-flopping as the target came and went): inside / outside and
    # the column walk are measured to it (`dob`: B)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', dx_, dob), b=b.const('f64', BC_DR_AT), offset='dr_cc')
    fb.op('JAlways', offset='dr_in')
    # ---- not in a wave yet: the strike point
    fb.label('dr_wv')
    # a rotated army healed and released (rotate.py phase 2) walks back alone: not past a defended enemy village (killplan
    # 203635: Fremen 25096, healed at (901,680), died at (800,679) to Militia_Heavy beside Arslulah's MissileBattery). The same
    # crossing read the heal / strand destinations use (aimod_unsafe: 2 = the walk passes an at-war village with real power
    # around it); it waits where it stands, off the column's count, until the walk is clear or its release tracking ends
    from rules.rotate import ROT_PHASE  # lazy: rotate.py imports the campaign state
    rpv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, ROT_PHASE), fb.dyn(dx_))
    fb.op('JNull', reg=rpv, offset='dr_wv_ok')
    rpq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rpq, src=rpv)
    fb.op('JSLt', a=rpq, b=b.const('f64', 2), offset='dr_wv_ok')
    rps = b.as_a(be, 'ent.Structure', 'dr_wv_ok')
    rpf = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=rpf, value=False)
    rpu = fb.reg(cx.t('i32'))
    fb.op('Call4', dst=rpu, fun=helpers['unsafe'], arg0=rps, arg1=dx_, arg2=rpf, arg3=fac)
    fb.op('JSLt', a=rpu, b=b.const('i32', 2), offset='dr_wv_ok')
    fb.op('Mov', dst=dwhy, src=fb.string('crossing'))
    fb.op('JAlways', offset='dr_sk')
    fb.label('dr_wv_ok')
    _dist2(fb, b, dx_, apx, apy, dpq, dwm)
    fb.op('JSLte', a=dpq, b=b.const('f64', BC_KS_AT * BC_KS_AT), offset='dr_sp')
    # match go.py `gr_ry`: an army already inside the ring radius around B, or a departed marcher within BC_APPROACH + 60 of B,
    # launches directly into the committed wave instead of walking backward out to `(apx, apy)`
    fb.op('JSLte', a=dq, b=b.const('f64', BC_KS_RING + BC_KS_AT), offset='dr_sp')
    fb.op('JSGt', a=dq, b=b.const('f64', BC_APPROACH + 60), offset='dr_wvm')
    bks.march_member(fb, b, cx, dx_, 'dr_sp', 'dr_wvm', be=be, fac=fac)
    fb.label('dr_wvm')
    _march_slot(fb, b, cx, 'bcdm', dx_, 'dr_actn')
    _march_join(fb, b, cx, dx_, fac, t, djx, djy, 'dr_jn')  # the engaged stack calls its marchers in, as go.py's march does
    _route_move(dx_, None, 'dr_spd', 'dr', tzone=apz, tx=apx, ty=apy, fail='dr_mf')
    fb.label('dr_spd')
    _march_move(c, dx_, apx, apy, 'dr_mf')
    fb.op('JAlways', offset='dr_actn')
    fb.label('dr_sp')
    # the wave left: an army arriving within BC_WAVE_JOIN s follows it (match 67: Smugglers' wave left with 75%, the
    # rest stood at the strike point while the front was beaten back); later ones form a second wave once they hold
    # BC_DR_PACK_K of the walkers still here and at least BC_WAVE2_K of the first wave's power (map `bcdepw`), else
    # they wait for the next go without holding this one
    fac_d2, t_d2, dx_d2 = fb.dyn(fac), fb.dyn(t), fb.dyn(dx_)
    m_wg2, m_wl2, m_wpw2 = (_global_map(fb, b, cx, n_) for n_ in (bks.WAVE_GONE, bks.WAVE_LEFT, bks.WAVE_PW))
    fb.op('JFalse', cond=dgone, offset='dr_w1')
    wjq = _age(fb, b, cx, m_wg2, fac_d2, t, 'dr_wj_n')
    fb.op('JSGt', a=wjq, b=b.const('f64', BC_WAVE_JOIN), offset='dr_wj_n')
    fb.label('dr_spec_go')
    b.call('haxe.ds.ObjectMap.set', m_wl2, dx_d2, t_d2)  # joins it
    fb.op('Bool', dst=ddep, value=True)
    fb.op('JAlways', offset='dr_go')
    fb.label('dr_wj_n')
    # When STRIKE is already live (`dgone`), never stall siege specialists (HeavyDemo_Trait, struct_amp_units, or
    # attackRange > 80) at dr_late: let late-arriving artillery/amplifiers join dr_go immediately.
    fb.op('Mov', dst=dxe, src=dx_)
    fb.op('JSGt', a=b.call('ent.Entity.get_attackRange', dxe), b=b.const('f64', BC_LONGRANGE_R), offset='dr_spec_go')
    if siege_spec_kinds:
        dspk = b.cast(fb.get(dx_, 'kind'), 'String')
        fb.op('JNull', reg=dspk, offset='dr_spec_no')
        ssb, ssn, ssr, ssd, ssc = (fb.reg(cx.t('bytes')), fb.reg(cx.t('i32')), fb.reg(cx.t('String')),
                                   fb.reg(cx.t('dyn')), fb.reg(cx.t('i32')))
        i0_s = b.const('i32', 0)
        s_alloc, s_cmp = cx.fn('$String.__alloc__').findex.value, cx.fn('String.__compare').findex.value
        for sk_ in siege_spec_kinds:
            fb.op('String', dst=ssb, ptr=cx.s(sk_))
            fb.op('Int', dst=ssn, ptr=cx.code.add_i32(len(sk_.encode('utf-16-le')) // 2).value)
            fb.op('Call2', dst=ssr, fun=s_alloc, arg0=ssb, arg1=ssn)
            fb.op('Mov', dst=ssd, src=ssr)
            fb.op('Call2', dst=ssc, fun=s_cmp, arg0=dspk, arg1=ssd)
            fb.op('JEq', a=ssc, b=i0_s, offset='dr_spec_go')
        fb.label('dr_spec_no')
    # Live-assault join: when >= 2 friendlies in garr are already actively hitting/fighting at the base, let healthy
    # late reinforcements join dr_go immediately instead of parking idle at dr_late.
    if '_raze_lj' not in helpers:
        helpers['_raze_lj'] = _emit_raze_live_join(cx)
    if c.new_ids is not None:
        c.new_ids.add(helpers['_raze_lj'])
    fb.op('Call3', dst=ddep, fun=helpers['_raze_lj'], arg0=garr, arg1=be, arg2=dx_)
    fb.op('JTrue', cond=ddep, offset='dr_spec_go')
    emit_coup_ready(fb, cx, helpers, be, dx_, ddep, new_ids=c.new_ids)
    fb.op('JTrue', cond=ddep, offset='dr_spec_go')
    w1v = b.call('haxe.ds.ObjectMap.get', m_wpw2, fac_d2)
    fb.op('JNull', reg=w1v, offset='dr_late')
    fb.op('SafeCast', dst=dpq, src=w1v)
    fb.op('Mul', dst=dpq, a=dpq, b=b.const('f64', float(BC_WAVE2_K)))
    fb.op('JSLt', a=dpk, b=dpq, offset='dr_late')
    fb.label('dr_w1')
    fb.op('JSGt', a=dpk, b=zero, offset='dr_w1_ok')
    emit_coup_ready(fb, cx, helpers, be, dx_, ddep, new_ids=c.new_ids)
    fb.op('JTrue', cond=ddep, offset='dr_spec_go')
    fb.op('JAlways', offset='dr_late')
    fb.label('dr_w1_ok')
    # (the strike commit is the ring's bar: the armies on the ring all leave, no pack bar)
    # a walker of ours waiting out a worm (on rock, WORM_HOLD s at most per flee) holds the wave up to BC_PACK_WORM_T s
    # (map `bcpw` faction -> since, older than this go: a new wait; user 2026-10-25, match 65: a worm split
    # Smugglers' column, the wave left with 75%); once one army of the pack left this pass, the rest follow (`dleft`)
    bcpw = _global_map(fb, b, cx, bks.WORM_WAIT)
    fb.op('JTrue', cond=dleft, offset='dr_pw_ok')
    fb.op('JSLte', a=dwh, b=zero, offset='dr_pw_ok')
    pwv = b.call('haxe.ds.ObjectMap.get', bcpw, fac_d2)
    fb.op('JNull', reg=pwv, offset='dr_pw_n')
    pwq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=pwq, src=pwv)
    fb.op('JSLt', a=pwq, b=gt, offset='dr_pw_n')
    fb.op('Sub', dst=pwq, a=t, b=pwq)
    fb.op('JSLt', a=pwq, b=b.const('f64', BC_PACK_WORM_T), offset='dr_late')
    fb.op('JAlways', offset='dr_pw_ok')
    fb.label('dr_pw_n')
    b.call('haxe.ds.ObjectMap.set', bcpw, fac_d2, t_d2)
    _throttle(fb, b, cx, 'bcpwl', fac_d2, 30, 'dr_late')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'wormwait'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('W', dwh),
                                          ('K', dpk), ('A', dall)])
    fb.op('JAlways', offset='dr_late')
    fb.label('dr_pw_ok')
    b.call('haxe.ds.ObjectMap.remove', bcpw, fac_d2)
    # one `wave` row per wave: the base's life now (what the earlier waves left it), the time since the previous wave of
    # this go left, this wave's power `K`, and the wave armies the coalition still has (`nw`: the survivors of the earlier ones)
    fb.op('JTrue', cond=dleft, offset='dr_wl')
    dsn, dnw = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dsn, src=zero)
    fb.op('Mov', dst=dnw, src=zero)
    fb.op('JFalse', cond=dgone, offset='dr_wa')
    _age(fb, b, cx, m_wg2, fac_d2, t, 'dr_wa', dst=dsn)
    fb.label('dr_wa')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.KS_WAVE), fac_d2, 'dr_wn', dst=dnw)
    fb.label('dr_wn')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'wave'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('K', dpk), ('A', dall),
                                          ('since', dsn), ('nw', dnw), ('hp%', b.call('ent.Entity.get_lifeRatio', be))])
    fb.label('dr_wl')
    b.call('haxe.ds.ObjectMap.set', m_wg2, fac_d2, t_d2)  # the wave leaves
    fb.op('JTrue', cond=dgone, offset='dr_w2')  # (a second wave keeps the first wave's power)
    fb.op('JTrue', cond=dleft, offset='dr_w2')
    b.call('haxe.ds.ObjectMap.set', m_wpw2, fac_d2, fb.dyn(dpk))
    fb.label('dr_w2')
    fb.op('Bool', dst=dleft, value=True)
    b.call('haxe.ds.ObjectMap.set', m_wl2, dx_d2, t_d2)  # ... with this army
    fb.op('Bool', dst=ddep, value=True)
    fb.op('JAlways', offset='dr_go')
    fb.label('dr_late')
    fb.op('JTrue', cond=dgone, offset='dr')  # after the wave left, a waiting army doesn't hold the go (match 61: it
    fb.op('JAlways', offset='dr_actn')  # ran 17 min on trickles); waiting for the wave to form does
    # ---- in a wave, outside BC_DR_AT: one column
    fb.label('dr_cc')
    # ahead of the column: wait for it (counted as acting: the go holds), only on no-drain ground (our land; a team ally's) (match 66: Fremen's 11
    # armies waited 110 s in Atreides' land, supply 274 -> 94, and starved home 30 s after they left) and at most
    # BC_COH_WAIT s per army per go (map `bccw` army -> since; only a new go renews the budget)
    fb.op('Sub', dst=dwq, a=drear, b=dq)
    fb.op('JSLte', a=dwq, b=b.const('f64', BC_COH), offset='dr_mv')
    dcz = b.call('ent.Entity.get_zone', dx_)
    fb.op('JNull', reg=dcz, offset='dr_mv')
    _nodrain_zone(fb, b, cx, fac, dcz, 'dr_mv')  # the wait is for drain: our land or any zone the game gives us no drain on
    bccw = _global_map(fb, b, cx, bks.COH_WAIT)
    dcwv = b.call('haxe.ds.ObjectMap.get', bccw, fb.dyn(dx_))
    dcwq = fb.reg(cx.t('f64'))
    fb.op('JNull', reg=dcwv, offset='dr_cw_n')
    fb.op('SafeCast', dst=dcwq, src=dcwv)
    fb.op('JSLt', a=dcwq, b=gt, offset='dr_cw_n')  # a new go gets one new wait
    fb.op('Sub', dst=dcwq, a=t, b=dcwq)
    fb.op('JSGt', a=dcwq, b=b.const('f64', BC_COH_WAIT), offset='dr_mv')  # waited enough: on
    fb.op('JAlways', offset='dr_actn')
    fb.label('dr_cw_n')
    b.call('haxe.ds.ObjectMap.set', bccw, fb.dyn(dx_), fb.dyn(t))
    fb.op('JAlways', offset='dr_actn')
    fb.label('dr_mv')
    _march_slot(fb, b, cx, 'bcdm', dx_, 'dr_actn')
    _march_join(fb, b, cx, dx_, fac, t, djx, djy, 'dr_jn')
    _route_move(dx_, dob, 'dr_dir', 'dr_hop', fail='dr_mf')
    fb.label('dr_dir')
    _march_move(c, dx_, b.field(dob, 'posx'), b.field(dob, 'posy'), 'dr_mf')
    fb.op('JAlways', offset='dr_actn')
    fb.label('dr_jn')
    _march_move(c, dx_, djx, djy, 'dr_mf')
    fb.label('dr_actn')
    # a member of this go that sent, waited for the column or was throttled: the accepted departure / explicit admission (a refused
    # send went to `dr_mf`: released, sent again next pass). `_route_move` already incremented `n`, so it lands at `dr_hop`
    # to admit wave reinforcements taking zone hops into `bcmem` (`P_RAZE`) without double-counting `n`
    fb.op('Incr', dst=n)
    fb.label('dr_hop')
    fb.op('JFalse', cond=ddep, offset='dr')
    _march_admit(fb, b, cx, helpers, dx_, fac, be)
    fb.op('JAlways', offset='dr')
    # ---- in a wave, inside BC_DR_AT: the base
    fb.label('dr_in')
    # Never overwrite an active focus assignment (`fgt` + `fgsn > now - 5.0`, even while walking EGoingToTarget)
    # or a higher-priority command lease (`LEASE_FOCUS`+) with Supply Drop Move or ArmySiege(be).
    dr_fg = fb.reg(cx.t('i32'))
    fb.op('Call2', dst=dr_fg, fun=_emit_raze_focus_guard(cx, c.new_ids), arg0=dx_, arg1=t)
    fb.op('JEq', a=dr_fg, b=b.const('i32', 2), offset='dr')
    fb.op('JEq', a=dr_fg, b=b.const('i32', 1), offset='dr_in_fg')
    # Never overwrite an active defender fight (isFighting with target != be and dchase == False) with Supply Drop Move or ArmySiege(be).
    fb.op('JTrue', cond=dchase, offset='dr_in_ok')
    fb.op('JFalse', cond=b.call('ent.Entity.isFighting', dx_), offset='dr_in_ok')
    fb.op('Mov', dst=dxe, src=b.call('ent.Entity.getFightingTarget', dx_))
    fb.op('JNull', reg=dxe, offset='dr_in_ok')
    fb.op('JEq', a=dxe, b=be, offset='dr_in_ok')
    fb.label('dr_in_fg')
    fb.op('Incr', dst=dfg)
    fb.op('JAlways', offset='dr')
    fb.label('dr_in_ok')
    # Skip drop-zone Move(be) / ArmySiege(be) for units whose attacks cannot hit the Main Base (e.g. AA-only C_Frigate).
    can_hit_target(fb, b, cx, dx_, be, 'dr')
    # Enter the base's drop zone (the wave's objective is the base); skip for long-range artillery (> 80) or deployed
    # units so C_Drone never marches from safe d=88 into point-blank gun fire.
    f_lr = b.const('f64', BC_LONGRANGE_R)
    bex_i, bey_i = b.field(be, 'posx'), b.field(be, 'posy')
    fb.op('Mov', dst=dxe, src=dx_)
    fb.op('Mov', dst=dr_rng, src=b.call('ent.Entity.get_attackRange', dxe))
    fb.op('JNull', reg=bdz, offset='dr_in2')
    fb.op('JEq', a=b.call('ent.Entity.get_zone', dx_), b=bdz, offset='dr_in2')
    fb.op('JSGt', a=dr_rng, b=f_lr, offset='dr_in2')
    fb.op('JTrue', cond=b.call('ent.Unit.canUndeploy', dx_), offset='dr_in2')
    _approaching_attack(fb, b, cx, dx_, fb.string('ArmySiege'), be, 'dr_acts')
    _moving_to_point(fb, b, cx, dx_, bex_i, bey_i, 8, 'dr_actn')
    _throttle(fb, b, cx, 'bcsdi', dx_, BC_SD_IN_T, 'dr_actn')
    _move_to(fb, b, cx, dx_, bex_i, bey_i, fac, rejected='dr_mf')
    fb.op('JAlways', offset='dr_actn')
    fb.label('dr_in2')
    # the siege target is B
    dstg = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=dstg, src=be)
    _treason_target(fb, b, cx, fac, dstg, 'dr_tz')  # B's owner is not at war with us any more (a peace landed): no ArmySiege, the army leaves the wave
    fb.op('Sub', dst=dr_eff, a=dr_rng, b=b.const('f64', BC_RANGE_MARGIN))
    # Unfreeze deployed/zero-speed unit out of range (dist > attackRange - 2): Move auto-undeploys C_Drone_Deployed,
    # whereas ArmySiege leaves it frozen indefinitely.
    fb.op('JSLte', a=dq, b=dr_eff, offset='dr_in_rng')
    fb.op('JTrue', cond=b.call('ent.Unit.canUndeploy', dx_), offset='dr_unf')
    fb.op('Mov', dst=dr_spd, src=b.call('ent.Unit.getSpeed', dx_, dr_sref))
    fb.op('JSGt', a=dr_spd, b=b.const('f64', BC_IMMOBILE_SPD), offset='dr_in_rng')
    fb.label('dr_unf')
    _throttle(fb, b, cx, 'bcunf', dx_, BC_UNFREEZE_T, 'dr_acts')
    _move_to(fb, b, cx, dx_, bex_i, bey_i, fac, rejected='dr_mf')
    fb.op('JAlways', offset='dr_acts')
    fb.label('dr_in_rng')
    fb.op('JFalse', cond=dchase, offset='dr_nch')
    # a chase is not a siege walk: the idle cadence, not BC_DR_BUSY_T; the army returns to its objective (`divert` back)
    divert_log(fb, b, cx, helpers, fac, dx_, 'back', 'raze', dstg, throttle=True, skip='dr_idle')
    fb.op('JAlways', offset='dr_idle')
    fb.label('dr_nch')
    _approaching_attack(fb, b, cx, dx_, fb.string('ArmySiege'), dstg, 'dr_acts')
    # Stand-off siege positioning: a long-range unit (> 80) already in [82, attackRange - 2] replaces any inward Move
    # with ArmySiege(be) directly and never walks into the 80u gun circle.
    fb.op('JSLte', a=dr_rng, b=f_lr, offset='dr_ns')
    fb.op('JSLt', a=dq, b=b.const('f64', BC_STANDOFF_MIN), offset='dr_ns')
    fb.op('JSGt', a=dq, b=dr_eff, offset='dr_ns')
    fb.op('JTrue', cond=b.call('ent.Unit.isMoving', dx_), offset='dr_idle')
    fb.label('dr_ns')
    # re-sent only when idle (a running ArmySiege walk was re-sent every pass); a busy army
    # (another action) at most every BC_DR_BUSY_T s
    fb.op('JNull', reg=b.call('ent.Entity.getActionDesc', dx_), offset='dr_idle')
    _throttle(fb, b, cx, 'bcdsb', dx_, BC_DR_BUSY_T, 'dr_acts')
    fb.label('dr_idle')
    _throttle(fb, b, cx, 'bcdr_t', dx_, BC_DR_T, 'dr_acts')
    fb.op('Mov', dst=dxe, src=dx_)
    siege = _do_on(fb, b, cx, dxe, 'ArmySiege', dstg, fac)
    _if_rejected(fb, b, cx, siege, 'dr_mf')
    fb.label('dr_acts')
    fb.op('JFalse', cond=ddep, offset='dr_as')
    _march_admit(fb, b, cx, helpers, dx_, fac, be)  # sieging the base: a member of the wave
    fb.label('dr_as')
    fb.op('Incr', dst=dns)
    fb.op('JAlways', offset='dr')
    fb.label('dr_wm')  # a wave member waiting out a worm on rock keeps its membership and claim (go.py `gz_wm`); a non-member falls to the release below
    bks.march_member(fb, b, cx, dx_, 'dr_wmm', 'dr_sk', be=be, fac=fac)
    fb.label('dr_wmm')
    _claim_member(fb, b, cx, helpers, bcmc, dx_, t, 'dr_cl', P_RAZE)
    _log_skip(fb, b, cx, helpers, fac, be, dx_, dwhy, 'dr')
    fb.op('JAlways', offset='dr')
    fb.label('dr_cl')
    fb.op('Mov', dst=dwhy, src=fb.string('claim'))
    fb.label('dr_sk')
    bks.march_release(fb, b, cx, helpers, dx_, 'loss', dwhy)  # not available to the wave now (worm, hold, busy, crossing, starved, claim): its owner's
    _log_skip(fb, b, cx, helpers, fac, be, dx_, dwhy, 'dr')
    fb.op('JAlways', offset='dr')
    fb.label('dr_tz')
    bks.march_release(fb, b, cx, helpers, dx_, 'release', 'treason')
    fb.op('JAlways', offset='dr')
    fb.label('dr_mf')  # A failed attempt must not count as an active walk or siege on the next pass.
    for key in ('bcdm', 'bcdsb', 'bcdr_t', 'bcsdi', 'bcunf'):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, key), fb.dyn(dx_))
    bks.march_release(fb, b, cx, helpers, dx_, 'loss', 'rejected')
    fb.op('JAlways', offset='dr')
    fb.label('drd')
    fac_d3, t_d3 = fb.dyn(fac), fb.dyn(t)
    dnf = fb.reg(cx.t('i32'))  # `direct` nf: ours fighting near the base (dfg before n / ns join it); n counts walkers only
    fb.op('Mov', dst=dnf, src=dfg)
    # the go holds only while this raze does something: armies walking in, sent to siege or fighting at the base
    # (review 2026-10-25: reaching the label held the go up to 1200 s with every army skipped)
    fb.op('Add', dst=dfg, a=dfg, b=n)
    fb.op('Add', dst=dfg, a=dfg, b=dns)
    fb.op('JSLte', a=dfg, b=b.const('i32', 0), offset='dr_nh')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.RAZE_ACT), fac_d3, t_d3)  # holds the go
    # the doctrine's Siege mode (unit mix / gear for structures), as a Raze order would mark it (tasks._siege_mark)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.SIEGE_MARK), fac_d3, t_d3)
    fb.label('dr_nh')
    # occupied by us with no occupation action yet: the Raze
    dsg = b.field(b.cast(fb.dyn(be), 'ent.Structure'), 'siege')
    fb.op('JNull', reg=dsg, offset='dr_log')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', dsg), b=fac, offset='dr_log')
    fb.op('JNotNull', reg=b.field(dsg, 'occupationAction'), offset='dr_log')
    # the Raze action's own hostile kind (Outpost_* / MainBase_Destroy) is treason against a base's owner we are not at war with
    # (SiegeComponent.onStartOccupationAction): not independent of the 349 send, the occupation can predate a peace
    _treason_target(fb, b, cx, fac, be, 'dr_log')
    soa = cx.fn('ent.comp.SiegeComponent.startOccupationAction')
    soat = [a_.value for a_ in cx.code.types[soa.type.value].definition.args]
    dfr = fb.reg(soat[3])
    fb.op('Null', dst=dfr)
    der = fb.reg(cx.code.types[soa.type.value].definition.ret.value)
    fb.op('Call4', dst=der, fun=soa.findex.value, arg0=dsg, arg1=fb.string('Raze'), arg2=fac, arg3=dfr)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('cg', bks.camp_gen(fb, b, cx, fac)), ('act', 'raze'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('r', der)])
    fb.label('dr_log')
    _throttle(fb, b, cx, 'bcdl', fac_d3, 20, 'end')
    dwa = fb.reg(cx.t('f64'))  # the time since this go's wave left: contact is the first row with ns > 0
    fb.op('Mov', dst=dwa, src=zero)
    _age(fb, b, cx, _global_map(fb, b, cx, bks.WAVE_GONE), fac_d3, t, 'dr_nwa', dst=dwa)
    fb.label('dr_nwa')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('cg', bks.camp_gen(fb, b, cx, fac)), ('act', 'direct'), ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be),
                                          ('n', fb.dyn(n)), ('ns', fb.dyn(dns)), ('nf', fb.dyn(dnf)), ('dmin', dmn), ('age', dwa),
                                          ('hp%', b.call('ent.Entity.get_lifeRatio', be))])
    fb.op('JAlways', offset='end')
