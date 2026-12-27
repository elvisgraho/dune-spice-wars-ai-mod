"""Vanilla fight-micro input fixes: flee-move and attack-resend (see _resend_pre).

flee-move: `AIUnits.unitMicroManagement` dispatches each army's micro at its end (AIUnits.hx:1081 Attack -> doAction
ArmyFight / ArmySiege, :1100 Reposition -> Move, :1114 Flee -> Move). Reposition sends its Move only when the army's
`movementMode` isn't already `Target(pos)`; Flee has the same test with an empty body and sends a Move every tick
(0.5 s) for as long as the fight retreat holds: 2400-4900 Moves per match, up to 40 / min for one faction (matches
2026-10-25 0850 / 0936 / 0950). The third doAction site (Flee) -> wrapper: skip the Move when the army already walks
to the same point or was sent there within FLEE_RESEND_T s; otherwise the call it had (the ai-log `dact` tracer
when installed, else doAction). Logs `fskip` (f, a, n skipped since the last row) per army per FSKIP_T s."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _emerg_held, _campaign_owned
from rules.commands import (_if_rejected, _action_entity, _treason_target, _treason_log, _clear_attack_cache,
                            _approaching_attack, _moving_to_point)
from rules.vgate import gate_site
from rules.worm import worm_dest_open, worm_free_log, _no_worm_zone
from rules.leave import divert_log, LV_CHASE, can_hit_target, _live_capture_target
from rules.focus import focus_assigned, focus_held, focus_sent
from rules.shipbrain import ship_micro_block
from rules.deployunits import deploy_micro_block

FSKIP_T = 30  # s: one `fskip` row per army this often
FLEE_RESEND_T = 3  # s: the same Flee point is re-sent this often at most (vanilla: every 0.5 s tick)
OUR_HOLD_T = 4  # s: after one of our Moves on an army, micro's commands to it wait this long
FLEE_OWN_MAX = 30  # s: an army on an accepted Flee Move gets no Attack from another fight until it reaches the point
FLEE_ARRIVE_R = 8.0  # ... within this of it (was 20; 21-57u kite Flee & capl steps expired mid-walk)
FLEE_STRUCT_MATCH_R = 6.0  # u: flee target within this of a friendly structure center = retreating to that structure
FLEE_MAIN_ARRIVE_R = 30.0  # u: arrival radius floor around a friendly main base (unwalkable ~20u footprint)
FLEE_VILL_ARRIVE_R = 18.0  # u: arrival radius floor around a friendly village / other structure
REPOS_OWN_T = 2  # s: ... same for a Reposition Move (vanilla re-sends it every 0.5 s tick while the fight wants it moved)
SPOS_OWN_T = 20   # s: the siege position (spos.py) owns an army this long after the last pass that saw it in range of its target
ATK_RESEND_T = 6  # s: the same Attack target / kind is re-sent this often at most (vanilla: every tick while walking;
                  # 2 still re-sent every 2 s at Fonbat, each re-send can restart the attack)
FOCUS_R = 100     # focus fire: the faction's focus in the zone is an attacking army's target while this close to it
STICK_R = 120     # attack-resend: keep the last target while it's this close ...
STICK_MAX = 20    # ... and was first sent less than this many s ago
WORM_MOVE_LIFE = 0.60  # lifeRatio below which an off-worm unit (wormonly false) isn't blocked from Move by wormnear + worm_dest_open


def _get_resupply_block_fn(cx, new_ids):
    """Cached HL fn: `(e: Entity, now: f64) -> bool`. Blocks `Attack`/`Reposition` during Resupply or its redirect
    or critically starving (`<= 5%` / `<= 0` while draining/hostile) with a retreat move, non-combat move, or HP < 20%."""
    fid = cx.__dict__.get('_aimod_rs_blk')
    if fid is not None:
        new_ids.add(fid)
        return fid
    fb = FB(cx, [cx.t('ent.Entity'), cx.t('f64')], cx.t('bool'))
    b, out = B(fb), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=out, value=False)
    g = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    a = b.as_a(0, 'ent.Army', 'end')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', 0), offset='end')
    fac = b.call('ent.Entity.get_owner', 0)
    fb.op('JNull', reg=fac, offset='end')
    ord_r, oix = fb.reg(cx.t('logic.ai.AIOrder')), fb.reg(cx.t('i32'))
    _order_of(fb, b, cx, fac, a, ord_r, 'chk_home')
    ot = b.field(ord_r, 'type')
    fb.op('JNull', reg=ot, offset='chk_home')
    fb.op('EnumIndex', dst=oix, value=ot)
    fb.op('JEq', a=oix, b=b.const('i32', RESUPPLY), offset='yes')
    fb.op('JNotEq', a=oix, b=b.const('i32', PATROL), offset='chk_st')
    # 194202: #65162 walked 28u home, then turned back to fight after ourmv expired at 4s.
    fb.label('chk_home')
    age = _age(fb, b, cx, _global_map(fb, b, cx, 'rsgrt'), a, 1, 'chk_st')
    fb.op('JSGte', a=age, b=b.const('f64', FLEE_OWN_MAX), offset='chk_st')
    hv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rsghome'), fb.dyn(a))
    home = b.as_a(hv, 'ent.Entity', 'chk_st')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', home), offset='chk_st')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', home), b=fac, offset='chk_st')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', 0, home), b=b.const('f64', ROT_HOME_R), offset='chk_st')
    _moving_to_point(fb, b, cx, a, b.field(home, 'posx'), b.field(home, 'posy'), ROT_HOME_R, 'yes')
    fb.label('chk_st')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', a), offset='end')
    q = fb.reg(cx.t('f64'))
    _supply_share(fb, b, cx, a, 'end', q=q)
    fb.op('JSGt', a=q, b=_ratio(fb, b, 0.05), offset='end')
    fb.op('JTrue', cond=b.call('ent.Army.isLosingSupply', a), offset='st_mv')
    fb.op('JFalse', cond=b.call('ent.Army.isInHostileZone', a), offset='end')
    fb.label('st_mv')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', 0), b=_ratio(fb, b, 0.20), offset='yes')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', 0), offset='st_fl')
    fb.op('JTrue', cond=b.call('ent.Unit.isMoving', a), offset='yes')
    fb.label('st_fl')
    flee_owned(fb, b, cx, a, 1, 'st_om')
    fb.op('JAlways', offset='yes')
    fb.label('st_om')
    mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'ourmv'), fb.dyn(0))
    fb.op('JNull', reg=mv, offset='end')
    fb.op('SafeCast', dst=q, src=mv)
    fb.op('Sub', dst=q, a=1, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', OUR_HOLD_T), offset='end')
    fb.label('yes')
    fb.op('Bool', dst=out, value=True)
    fb.label('end')
    fb.end_try(g)
    fb.op('Ret', ret=out)
    fid = fb.build()
    cx.__dict__['_aimod_rs_blk'] = fid
    new_ids.add(fid)
    return fid


def fix_micro_inputs(cx, helpers, new_ids):
    """The 3 doAction sites of unitMicroManagement (Attack, Reposition, Flee; the ai-log `dact` tracer's when
    installed): one wrapper per site (_micro_site): our-hold at all three, attack-resend on the first, flee-move on the third."""
    um = cx.fn('logic.ai.AIUnits.unitMicroManagement')
    da = cx.fn('ent.Entity.doAction')
    tids = {da.findex.value}
    if helpers.get('dact_w') is not None:
        tids.add(helpers['dact_w'])
    sites = [op for op in um.ops if op.op == 'Call4' and op.df.get('fun') is not None and op.df['fun'].value in tids]
    if len(sites) != 3:
        raise ValueError(f'micro inputs: expected 3 doAction calls in unitMicroManagement, found {len(sites)}')
    rs_blk = _get_resupply_block_fn(cx, new_ids)
    for site, name in zip(sites, ('attack', 'reposition', 'flee')):  # AIUnits.hx:1081 / :1100 / :1114
        _micro_site(cx, helpers, new_ids, site, name, rs_blk)
    n_rg = _repos_micro_guard(cx, helpers, new_ids, um, rs_blk)
    n_fc = _flee_cleanup_guard(cx, helpers, new_ids, um)
    new_ids.update(cx.__dict__.get('_aimod_du_fids', ()))
    return {'attack-resend': 1, 'flee-move': 1, 'our-hold': 3, 'repos-guard': n_rg, 'flee-cleanup': n_fc}


def _micro_site(cx, helpers, new_ids, site, name, rs_blk=None):
    """The one wrapper of a doAction site of unitMicroManagement (name: attack / reposition / flee): our-hold's checks, then
    the site's own (attack-resend, flee-move), then vanilla's call once, then the site's stamps."""
    da = cx.fn('ent.Entity.doAction')
    orig = site.df['fun'].value
    ft = cx.code.types[da.type.value].definition
    args = [a.value for a in ft.args]  # entity, kind, options {actionTarget}, faction
    fb = FB(cx, args, ft.ret.value, fun_type=da.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('Null', dst=res)
    skip = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=skip, value=False)
    _hold_pre(fb, b, cx, helpers, skip, name, rs_blk)
    fb.op('JTrue', cond=skip, offset='ret')
    opt2 = 2
    if name == 'attack':
        _assassin_attack_pre(cx, fb, b, skip)
        fb.op('JTrue', cond=skip, offset='ret')
        _treason_pre(helpers, fb, b, cx, args, skip)
        fb.op('JTrue', cond=skip, offset='ret')
        opt2, post = _resend_pre(cx, helpers, fb, b, args, skip)
    elif name == 'flee':
        post = _flee_pre(cx, helpers, fb, b, args, skip)
    else:
        post = _repos_pre(cx, helpers, fb, b, args, skip)
    fb.op('JTrue', cond=skip, offset='ret')
    fb.op('Call4', dst=res, fun=orig, arg0=0, arg1=1, arg2=opt2, arg3=3)  # outside the traps: vanilla's call as it was
    post(fb, b, cx, res, name)
    fb.label('ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    gate_site(cx, site, w, new_ids, 0, ('@owner',))  # rules/vgate.py


def _assassin_attack_pre(cx, fb, b, skip):
    """Block `unitMicroManagement` `ArmyFight`/`ArmySiege` for all Assassins (`Assassin_Trait` or Assassin* kinds)
    so they never suicide on enemies or Main Bases (`celldef` calls `_do_on` directly)."""
    g = fb.try_()
    done, chk, is_asn = _uid('asnp_d'), _uid('asnp_c'), _uid('asnp_y')
    fb.op('JNull', reg=0, offset=done)
    fb.op('JNull', reg=1, offset=done)
    zi = b.const('i32', 0)
    fb.op('JEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('ArmyFight'))), b=zi, offset=chk)
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('ArmySiege'))), b=zi, offset=done)
    fb.label(chk)
    army = b.as_a(0, 'ent.Army', done)
    _has_trait(fb, b, cx, army, 'Assassin_Trait', is_asn)
    kd = b.field(army, 'kind')
    fb.op('JNull', reg=kd, offset=done)
    for nm in ('Assassin', 'Assassin_Resolution', 'Assassin_Conquest'):
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(nm))), b=zi, offset=is_asn)
    fb.op('JAlways', offset=done)
    fb.label(is_asn)
    fb.op('Bool', dst=skip, value=True)
    fb.label(done)
    fb.end_try(g)


def _treason_pre(helpers, fb, b, cx, args, skip):
    """The Attack site's treason check (traps its own errors; sets `skip`): micro's ArmyFight / ArmySiege on a target whose
    diplomatic owner (commands._diplomatic_owner: a village's owner, a neutral sietch's Fremen, a militia's village owner)
    is a faction we are not at war with is treason (`Faction.onHostileAction`: War, Betrayal effects), as is the same order
    kept after a ForcePeace / truce landed. Not sent; `dtru` src `micro` (once per army per TREASON_LOG_T s). Micro picks the
    next target on its next tick."""
    g = fb.try_()
    d, bad = _uid('tzm_d'), _uid('tzm_bad')
    fb.op('JNull', reg=0, offset=d)
    te = _action_entity(fb, b, cx, args[2], 2, d)
    ow = _treason_target(fb, b, cx, 3, te, bad)
    fb.op('JAlways', offset=d)
    fb.label(bad)
    fb.op('Bool', dst=skip, value=True)
    _treason_log(fb, b, cx, helpers, 3, te, ow, 'micro', 0)
    fb.label(d)
    fb.end_try(g)


def _flee_pre(cx, helpers, fb, b, args, skip):
    """Flee-move's pre-check (traps its own errors; sets `skip`). Returns its post-call stamp emitter."""
    track = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=track, value=False)
    px, py, t = b.const('f64', 0), b.const('f64', 0), b.const('f64', 0)
    g = fb.try_()
    army = b.as_a(0, 'ent.Army', 'chk_d')
    et_t = cx.code.types[args[2]].definition.fields[0].type.value
    tg = fb.reg(et_t)
    fb.op('JNull', reg=2, offset='chk_d')
    fb.op('Field', dst=tg, obj=2, field=0)
    fb.op('JNull', reg=tg, offset='chk_d')
    et = cx.code.types[et_t].definition
    wi = [c.name.resolve(cx.code) for c in et.constructs].index('EWorldPosition')
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=tg)
    fb.op('JNotEq', a=ix, b=b.const('i32', wi), offset='chk_d')
    pt = fb.reg(et.constructs[wi].params[0].value)
    fb.op('EnumField', dst=pt, value=tg, construct=wi, field=0)
    q = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=px, src=b.field(pt, 'x'))
    fb.op('Mov', dst=py, src=b.field(pt, 'y'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    deploy_micro_block(fb, b, cx, army, t, 'flee', pt, 'fl_du_sk')
    fb.op('JAlways', offset='fl_du_ok')
    fb.label('fl_du_sk')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='chk_d')
    fb.label('fl_du_ok')
    # the same point sent within FLEE_RESEND_T s: skip (the movementMode test vanilla's Reposition uses never
    # matched here: the Move's stored Target isn't the point as given, match 2026-10-25 1028)
    # Arrival ends ownership (fmt), but the last accepted destination still throttles duplicate Moves.
    # A Flee point the army already stands at (within FLEE_ARRIVE_R) is no retreat: skipped, so the fight it is in goes on.
    # Accepted, it read as arrived at once, released the site, and vanilla's Attack came back 0.5 s later: Attack / Flee /
    # Idle every ~1.5 s (Atreides #2178, govlead 20261218-012646 g1401-1406, g1555-1562). Vanilla's other Flee point
    # (the real retreat, 44 away) is a separate call and goes through when it is not skipped here.
    rx, ry = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Sub', dst=rx, a=b.field(army, 'posx'), b=px)
    fb.op('Sub', dst=ry, a=b.field(army, 'posy'), b=py)
    fb.op('Mul', dst=rx, a=rx, b=rx)
    fb.op('Mul', dst=ry, a=ry, b=ry)
    fb.op('Add', dst=rx, a=rx, b=ry)
    fb.op('JSLt', a=rx, b=b.const('f64', FLEE_ARRIVE_R * FLEE_ARRIVE_R), offset='fo_skip')
    # Check before structure arrival: reaching a different fight's refuge cannot cancel our walk.
    _other_flee(fb, b, cx, army, t, px, py, 'fo_skip')
    # Structure-footprint arrival: vanilla warzone Flee targets the center of a friendly main base / village
    # (unwalkable ~20u collision radius), so dist(army, pt) can never reach FLEE_ARRIVE_R (8u).
    _flee_struct_arrived(fb, b, cx, 3, army, px, py, 'fs_arr')
    fb.op('JAlways', offset='fs_no')
    fb.label('fs_arr')
    _clear_flee_maps(fb, b, cx, army)
    fb.op('JAlways', offset='fo_skip')
    fb.label('fs_no')
    sent, fmx, fmy = (_global_map(fb, b, cx, key) for key in ('fmsent', 'fmx', 'fmy'))
    lt = b.call('haxe.ds.ObjectMap.get', sent, fb.dyn(army))
    fb.op('JNull', reg=lt, offset='send')
    lx = b.call('haxe.ds.ObjectMap.get', fmx, fb.dyn(army))
    ly = b.call('haxe.ds.ObjectMap.get', fmy, fb.dyn(army))
    fb.op('JNull', reg=lx, offset='send')
    fb.op('JNull', reg=ly, offset='send')
    fb.op('SafeCast', dst=q, src=lx)
    fb.op('JNotEq', a=q, b=px, offset='send')
    fb.op('SafeCast', dst=q, src=ly)
    fb.op('JNotEq', a=q, b=py, offset='send')
    fb.op('SafeCast', dst=q, src=lt)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', FLEE_RESEND_T), offset='fo_skip')
    # Keep a matching live walk without refreshing its age. Allow a new command at the ownership limit.
    fb.op('JSGte', a=q, b=b.const('f64', FLEE_OWN_MAX), offset='send')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'fmt'), fb.dyn(army)), offset='send')
    _moving_to_point(fb, b, cx, army, px, py, FLEE_ARRIVE_R, 'fo_skip')
    fb.op('JAlways', offset='send')
    fb.label('fo_skip')
    fb.op('Bool', dst=skip, value=True)
    # count it; log per army per FSKIP_T s
    fsk = _global_map(fb, b, cx, 'fskn')
    cnv = b.call('haxe.ds.ObjectMap.get', fsk, fb.dyn(army))
    cn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cn, src=b.const('i32', 0))
    fb.op('JNull', reg=cnv, offset='cn_d')
    fb.op('SafeCast', dst=cn, src=cnv)
    fb.label('cn_d')
    fb.op('Incr', dst=cn)
    b.call('haxe.ds.ObjectMap.set', fsk, fb.dyn(army), fb.dyn(cn))
    _throttle(fb, b, cx, 'fskip', army, FSKIP_T, 'chk_d')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=army)
    _log_ev(fb, b, cx, helpers, 'fskip', [('f', fb.get(b.call('ent.Entity.get_owner', ae), 'kind')), ('a', ae),
                                          ('n', fb.dyn(cn))])
    b.call('haxe.ds.ObjectMap.remove', fsk, fb.dyn(army))
    fb.op('JAlways', offset='chk_d')
    fb.label('send')
    fb.op('Bool', dst=track, value=True)
    fb.label('chk_d')
    fb.end_try(g)

    def post(fb, b, cx, res, name):
        fb.op('JFalse', cond=track, offset='ret')  # unrecognized input or a trap in the pre-check
        g2 = fb.try_()
        _if_rejected(fb, b, cx, res, 'fm_d')
        for key, value in (('fmx', px), ('fmy', py), ('fmsent', t), ('fmt', t)):
            b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, key), fb.dyn(0), fb.dyn(value))
        _clear_attack_cache(fb, b, cx, 0)
        fb.label('fm_d')
        fb.end_try(g2)
    return post


def _clear_flee_maps(fb, b, cx, army):
    """Clear our flee-move ownership/throttle maps for `army`."""
    ad = fb.dyn(army)
    for key in ('fmt', 'fmx', 'fmy', 'fmsent'):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, key), ad)


def _flee_struct_arrived(fb, b, cx, fac, army, px, py, arrived):
    """Jump to `arrived` when `(px, py)` matches a friendly structure of `fac` (within FLEE_STRUCT_MATCH_R of its
    center) and `army` stands within `max(get_radius(st) + FLEE_ARRIVE_R, FLEE_MAIN_ARRIVE_R / FLEE_VILL_ARRIVE_R)`."""
    u = _uid('fsa')
    fb.op('JNull', reg=fac, offset=u + 'd')
    structs = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=structs, offset=u + 'd')
    slen = b.field(structs, 'length')
    si = b.const('i32', 0)
    dx, dy, d2, rad, floor_r = (fb.reg(cx.t('f64')) for _ in range(5))
    ste = fb.reg(cx.t('ent.Entity'))
    match2 = b.const('f64', FLEE_STRUCT_MATCH_R * FLEE_STRUCT_MATCH_R)
    b.loop_head(u + 'l')
    fb.op('JSGte', a=si, b=slen, offset=u + 'd')
    sv = b.call('hl.types.ArrayObj.getDyn', structs, si)
    fb.op('Incr', dst=si)
    st = b.as_a(sv, 'ent.Structure', u + 'l')
    fb.op('Mov', dst=ste, src=st)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ste), offset=u + 'l')
    fb.op('Sub', dst=dx, a=px, b=b.field(st, 'posx'))
    fb.op('Sub', dst=dy, a=py, b=b.field(st, 'posy'))
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=d2, a=dx, b=dy)
    fb.op('JSGt', a=d2, b=match2, offset=u + 'l')
    fb.op('Add', dst=rad, a=b.call('ent.Entity.get_radius', ste), b=b.const('f64', FLEE_ARRIVE_R))
    fb.op('Mov', dst=floor_r, src=b.const('f64', FLEE_VILL_ARRIVE_R))
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', st), offset=u + 'f')
    fb.op('Mov', dst=floor_r, src=b.const('f64', FLEE_MAIN_ARRIVE_R))
    fb.label(u + 'f')
    fb.op('JSGte', a=rad, b=floor_r, offset=u + 'c')
    fb.op('Mov', dst=rad, src=floor_r)
    fb.label(u + 'c')
    fb.op('Sub', dst=dx, a=b.field(army, 'posx'), b=b.field(st, 'posx'))
    fb.op('Sub', dst=dy, a=b.field(army, 'posy'), b=b.field(st, 'posy'))
    fb.op('Mul', dst=dx, a=dx, b=dx)
    fb.op('Mul', dst=dy, a=dy, b=dy)
    fb.op('Add', dst=d2, a=dx, b=dy)
    fb.op('Mul', dst=rad, a=rad, b=rad)
    fb.op('JSLte', a=d2, b=rad, offset=arrived)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')


def flee_owned(fb, b, cx, army, t, no, keys=('fmt', 'fmx', 'fmy')):
    """Fall through when `army` (ent.Army) is on an accepted Flee Move (maps `fmt` / `fmx` / `fmy`, at most FLEE_OWN_MAX s
    old) to a point it hasn't reached (FLEE_ARRIVE_R); jump to `no` otherwise. `t` = state time. The one test of "micro's fight
    retreat owns this army" for every other order giver (attack-resend, the en-route strike): the Flee site is not called
    while the army already walks to its point, so the Move's age alone is no owner. `keys`: another owner's maps
    (time, x, y): the capture leash (spos.py) uses `clt` / `clx` / `cly` the same way."""
    active = _global_map(fb, b, cx, keys[0])
    ffv = b.call('haxe.ds.ObjectMap.get', active, fb.dyn(army))
    fb.op('JNull', reg=ffv, offset=no)
    done, walking = _uid('flee_done'), _uid('flee_walking')
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=ffv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', FLEE_OWN_MAX), offset=done)
    ffx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, keys[1]), fb.dyn(army))
    ffy = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, keys[2]), fb.dyn(army))
    fb.op('JNull', reg=ffx, offset=no)
    fb.op('JNull', reg=ffy, offset=no)
    fx, fy = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=fx, src=ffx)
    fb.op('SafeCast', dst=fy, src=ffy)
    _dist2(fb, b, army, fx, fy, q, fb.reg(cx.t('f64')))
    fb.op('JSGte', a=q, b=b.const('f64', FLEE_ARRIVE_R * FLEE_ARRIVE_R), offset=walking)
    # Once reached, walking away to fight must not reactivate this retreat.
    fb.label(done)
    b.call('haxe.ds.ObjectMap.remove', active, fb.dyn(army))
    fb.op('JAlways', offset=no)
    fb.label(walking)
    return fx, fy


def _other_flee(fb, b, cx, army, t, px, py, other):
    """Fight-local arrivals and order changes must leave another fight's accepted retreat intact."""
    free = _uid('flee_free')
    fx, fy = flee_owned(fb, b, cx, army, t, free)
    fb.op('JNotEq', a=fx, b=px, offset=other)
    fb.op('JNotEq', a=fy, b=py, offset=other)
    fb.label(free)


def skip_withdrawing(fb, b, cx, army, t, skip):
    """A fight retreat or an occupier returning to its village owns the walk until arrival."""
    for keys in (('fmt', 'fmx', 'fmy'), ('clt', 'clx', 'cly')):
        free = _uid('walk_free')
        flee_owned(fb, b, cx, army, t, free, keys)
        fb.op('JAlways', offset=skip)
        fb.label(free)


def skip_focus(fb, b, cx, army, t, skip):
    """Routine movement yields to a valid group assignment even before first contact."""
    free = _uid('focus_free')
    fac = b.call('ent.Entity.get_owner', army)
    fb.op('JNull', reg=fac, offset=free)
    focus_assigned(fb, b, cx, fac, army, t, fb.reg(cx.t('ent.Entity')), free)
    fb.op('JAlways', offset=skip)
    fb.label(free)


def spos_owned(fb, b, cx, army, t, no, te=None):
    """Fall through when the siege position rule (spos.py) owns `army`: it stepped it out of a gun's reach (map `spt` = the
    time of its last accepted Move, refreshed by every spos pass that still sees the army within range of its target,
    at most SPOS_OWN_T s old); jump to `no` otherwise. `t` = state time. The stamp has no point to arrive at: the army
    holds P while its siege order lives; micro's Reposition (the nearest walkable point to the village, inside the guns)
    and its attack on a structure (a covering battery) walked it back and spos stepped it out again every 4-12 game s
    (8 logs 2026-12-17: 4287 spos Moves, 603 followed within 10 game s by micro's ArmyFight on a MissileBattery, 396 by a
    micro Move). `te` (an entity or null): an attack target; only a structure other than the one spos holds the army
    for (`spg`) is refused here, a fight with an army is left to micro (spos leaves armies in contact alone) and the
    siege of the target itself goes on. An army target farther than SPOS_FIGHT_R from the army is refused too (spos steps
    only an army out of contact, no at-war army within SPOS_FIGHT_R, so a fight with a farther one walked it back into the
    guns: 6 of 24 spos steps in 20261217-151125 were followed by one; 533 in 23 logs); a nearer one stays micro's."""
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spt'), fb.dyn(army))
    fb.op('JNull', reg=sv, offset=no)
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=sv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', SPOS_OWN_T), offset=no)
    if te is not None:
        so = _uid('spo')
        b.as_a(te, 'ent.Army', so + 'st')  # not an army: the structure test below
        fb.op('JSLte', a=b.call('ent.Entity.getDistTo', army, te), b=b.const('f64', SPOS_FIGHT_R), offset=no)
        fb.op('JAlways', offset=so + 'ok')
        fb.label(so + 'st')
        b.as_a(te, 'ent.Structure', no)
        gv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spg'), fb.dyn(army))
        fb.op('JNull', reg=gv, offset=no)
        fb.op('JEq', a=gv, b=fb.dyn(te), offset=no)
        fb.label(so + 'ok')


def _check_cached_target(fb, b, cx, fac, target, invalid):
    """Revalidate before overriding micro's current pick. Ownerless militia and raiders can still be targets."""
    valid = _uid('cached_target')
    fb.op('JNull', reg=fac, offset=invalid)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', target), offset=invalid)
    fb.op('JTrue', cond=b.call('ent.Entity.isTransported', target), offset=invalid)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', target, fac), offset=invalid)
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', target, fac), offset=invalid)
    owner = b.call('ent.Entity.get_owner', target)
    fb.op('JNull', reg=owner, offset=valid)
    fb.op('JEq', a=owner, b=fac, offset=invalid)
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), fac, owner), offset=invalid)
    fb.label(valid)


def _resend_pre(cx, helpers, fb, b, args, skip):
    """attack-resend (traps its own errors; sets `skip`). Returns the options register to send and its post-call stamp
    emitter. The check: the Attack site (AIUnits.hx:1081) sends doAction(ArmyFight / ArmySiege, target) whenever the army's
    getFightingTarget() isn't the target, i.e. on every tick while it walks to it (Engage / Fight only set it): about
    1100 of micro's 2025 ArmyFight sends in match 2026-10-25 1041 were the same target again. Skip the same kind on the
    same target sent to this army within ATK_RESEND_T s. Logs `askip` (f, a, n) per army per FSKIP_T s."""
    opt2 = fb.reg(args[2])  # the options vanilla sends (replaced by the focus retarget below)
    fb.op('Mov', dst=opt2, src=2)
    # Keep these snapshots separate from scratch registers. A failed pre-check passes through without tracking.
    pending = fb.reg(cx.t('ent.Entity'))
    focus_zone = fb.reg(cx.t('ent.Zone'))
    fb.op('Null', dst=pending)
    fb.op('Null', dst=focus_zone)
    fgok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fgok, value=False)
    t = b.const('f64', 0)
    g = fb.try_()
    army = b.as_a(0, 'ent.Army', 'chk_d')
    fb.op('JNull', reg=1, offset='chk_d')
    et_t = cx.code.types[args[2]].definition.fields[0].type.value
    tg = fb.reg(et_t)
    fb.op('JNull', reg=2, offset='chk_d')
    fb.op('Field', dst=tg, obj=2, field=0)
    fb.op('JNull', reg=tg, offset='chk_d')
    et = cx.code.types[et_t].definition
    ei = [c.name.resolve(cx.code) for c in et.constructs].index('EEntity')
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=tg)
    fb.op('JNotEq', a=ix, b=b.const('i32', ei), offset='chk_d')
    te = fb.reg(et.constructs[ei].params[0].value)
    fb.op('EnumField', dst=te, value=tg, construct=ei, field=0)
    fb.op('JNull', reg=te, offset='chk_d')
    q = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(_state(fb, b, cx), 'time'))
    # group focus (rules/focus.py, COMBAT-PUSH 3: which enemy the group on this mission fights, chosen among the fights aimod_leave
    # lets through): an army the pass assigned gets its ArmyFight on the group's target (not micro's pick or the zone focus; the
    # old-target stickiness `fgok` does not hold it), and vanilla WarZone ArmySiege does not overwrite that active ArmyFight;
    # an army it stamped as holding its siege gets no ArmyFight at an army.
    fb.op('JNull', reg=3, offset='gf_no')
    gf_sg = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=gf_sg, value=False)
    fb.op('JEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('ArmyFight'))), b=b.const('i32', 0), offset='gf_chk')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('ArmySiege'))), b=b.const('i32', 0), offset='gf_no')
    fb.op('Bool', dst=gf_sg, value=True)
    fb.label('gf_chk')
    fge = fb.reg(cx.t('ent.Entity'))
    focus_assigned(fb, b, cx, 3, army, t, fge, 'gf_h')
    gnul = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=gnul)
    glv = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=glv, fun=helpers['leave'], arg0=army, arg1=fge, arg2=gnul)
    fb.op('JSLt', a=glv, b=b.const('i32', 0), offset='gf_no')  # no longer worth it: the usual decisions below
    fb.op('JFalse', cond=gf_sg, offset='gf_af')
    # Vanilla WarZone ArmySiege must not overwrite an active focus ArmyFight (mirrors raze.py:180).
    fb.op('JEq', a=te, b=fge, offset='gf_no')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='chk_d')
    fb.label('gf_af')
    # Focus sent this order directly. While walking, getFightingTarget can still be null on every micro tick.
    focus_sent(fb, b, cx, army, fge, t, 'gf_sent')
    fb.op('JAlways', offset='gf_issue')
    fb.label('gf_sent')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='chk_d')
    fb.label('gf_issue')
    gfo = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=gfo)
    gft = fb.reg(et_t)
    fb.op('MakeEnum', dst=gft, construct=ei, args=[fge])
    fb.op('DynSet', obj=gfo, field=cx.s('actionTarget'), src=fb.dyn(gft))
    fb.op('ToVirtual', dst=opt2, src=gfo)
    fb.op('Mov', dst=te, src=fge)
    fb.op('Bool', dst=fgok, value=True)
    fb.op('JAlways', offset='fc_d')
    fb.label('gf_h')
    fb.op('JTrue', cond=gf_sg, offset='gf_no')  # focus_held holds siege (refuses ArmyFight at an army, never ArmySiege)
    focus_held(fb, b, cx, army, t, 'gf_no')
    b.as_a(te, 'ent.Army', 'gf_no')  # a fight with an army only
    fb.op('Bool', dst=skip, value=True)
    _throttle(fb, b, cx, 'fhold', army, FSKIP_T, 'chk_d')
    gfa = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=gfa, src=army)
    _log_ev(fb, b, cx, helpers, 'fhold', [('f', fb.get(3, 'kind')), ('a', gfa), ('tgt', te)])
    fb.op('JAlways', offset='chk_d')
    fb.label('gf_no')
    # one decision whether this contact warrants leaving the route or the siege (rules/leave.py aimod_leave: the campaign
    # marchers' fire / block / behind test, the wave member's chase test). A refusal skips the call: a committed wave army
    # keeps its ArmySiege on the base (the raze re-sends it to one that already walked out), a marcher its march. Logs `wchase`
    # (f, a, tgt; a wave chase) and `divert` refuse (src micro)
    nul = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=nul)
    lv = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=lv, fun=helpers['leave'], arg0=army, arg1=te, arg2=nul)
    fb.op('JSGte', a=lv, b=b.const('i32', 0), offset='wc_no')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JNotEq', a=lv, b=b.const('i32', LV_CHASE), offset='wc_dv')
    _throttle(fb, b, cx, 'wchase', army, FSKIP_T, 'chk_d')
    wca = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=wca, src=army)
    _log_ev(fb, b, cx, helpers, 'wchase', [('f', fb.get(3, 'kind')), ('a', wca), ('tgt', te)])
    fb.label('wc_dv')
    divert_log(fb, b, cx, helpers, 3, army, 'refuse', 'micro', te, code=lv, throttle=True, skip='chk_d')
    fb.op('JAlways', offset='chk_d')
    fb.label('wc_no')
    # WarZone structure hijack guard: aimod_leave ignores non-Army targets, so vanilla WarZone micro could redirect
    # an active capture/occupation army onto a different structure (e.g. Carthag#1951 while capturing Ye-Al'ras).
    # Skip Attack(Structure) on any structure != our live CAPTURE_TARGET or our actively occupied non-main-base
    # structure (`occupationAction != null`, in range). Legitimate base-kill attacks have no active CAPTURE_TARGET
    # and no active village occupation, and attacks on `te == cap_v` / `te == oc` pass through normally.
    tes = b.as_a(te, 'ent.Structure', 'sh_ok')
    shf = b.call('ent.Entity.get_owner', army)
    fb.op('JNull', reg=shf, offset='sh_ok')
    cap_v = _live_capture_target(fb, b, cx, army, shf, t, 'sh_occ')
    fb.op('JEq', a=cap_v, b=te, offset='sh_occ')
    fb.op('Bool', dst=skip, value=True)
    divert_log(fb, b, cx, helpers, shf, army, 'refuse', 'micro', te, why='capst', throttle=True, skip='chk_d')
    fb.op('JAlways', offset='chk_d')
    fb.label('sh_occ')
    sh_oc = b.field(army, 'occupiedStructure')
    fb.op('JNull', reg=sh_oc, offset='sh_ok')
    fb.op('JEq', a=sh_oc, b=tes, offset='sh_ok')
    sh_sg = b.field(sh_oc, 'siege')
    fb.op('JNull', reg=sh_sg, offset='sh_ok')
    fb.op('JNull', reg=b.field(sh_sg, 'occupationAction'), offset='sh_ok')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sh_sg), b=shf, offset='sh_ok')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', sh_oc), offset='sh_ok')
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sh_sg, army), offset='sh_ok')
    fb.op('Bool', dst=skip, value=True)
    divert_log(fb, b, cx, helpers, shf, army, 'refuse', 'micro', te, why='occst', throttle=True, skip='chk_d')
    fb.op('JAlways', offset='chk_d')
    fb.label('sh_ok')
    # focus fire (user 2026-10-25, match 75: "humans take a stack and bash units one by one for faster kills"; Fremen's
    # armies at Qafnit spread over 2-4 targets per 10 s and were wiped): per faction and zone (map `ffoc` per faction:
    # the attacking army's zone -> target), reuse a valid focus within FOCUS_R of the attacking army.
    # Otherwise micro's pick becomes the focus on success. Logs `focus` (a, fr, to)
    fb.op('JNull', reg=3, offset='fc_d')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('ArmyFight'))), b=b.const('i32', 0), offset='fc_d')
    b.as_a(te, 'ent.Army', 'fc_d')  # armies only (not a structure / turret)
    fcz = b.call('ent.Entity.get_zone', 0)
    fb.op('JNull', reg=fcz, offset='fc_d')
    fcm = _fac_map(fb, b, cx, 'ffoc', 3)
    fcv = b.call('haxe.ds.ObjectMap.get', fcm, fb.dyn(fcz))
    fb.op('JNull', reg=fcv, offset='fc_set')
    fce = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=fce, src=fcv)
    fb.op('JNull', reg=fce, offset='fc_set')
    fb.op('JEq', a=fce, b=te, offset='fc_d')  # micro picked the focus itself
    _check_cached_target(fb, b, cx, 3, fce, 'fc_set')
    fca = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=fca, src=army)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', fca, fce), b=b.const('f64', FOCUS_R), offset='fc_set')
    # the substituted target is the final one: the same decision judges it (the first check judged micro's own pick); a
    # refused focus leaves micro's pick, which passed
    fb.op('Call3', dst=lv, fun=helpers['leave'], arg0=army, arg1=fce, arg2=nul)
    fb.op('JSGte', a=lv, b=b.const('i32', 0), offset='fc_ok')
    divert_log(fb, b, cx, helpers, 3, army, 'refuse', 'focus', fce, code=lv, throttle=True, skip='fc_set')
    fb.op('JAlways', offset='fc_set')
    fb.label('fc_ok')
    # retarget: a new options object {actionTarget: EEntity(focus)} (as rules/sdrop.py builds ability args)
    fco = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=fco)
    fct = fb.reg(et_t)
    fb.op('MakeEnum', dst=fct, construct=ei, args=[fce])
    fb.op('DynSet', obj=fco, field=cx.s('actionTarget'), src=fb.dyn(fct))
    fb.op('ToVirtual', dst=opt2, src=fco)
    _throttle(fb, b, cx, 'focus', army, FSKIP_T, 'fc_mv')
    _log_ev(fb, b, cx, helpers, 'focus', [('f', fb.get(3, 'kind')), ('a', fca), ('fr', te), ('to', fce)])
    fb.label('fc_mv')
    fb.op('Mov', dst=te, src=fce)
    fb.op('JAlways', offset='fc_d')
    fb.label('fc_set')
    fb.op('Mov', dst=focus_zone, src=fcz)  # publish only if this army actually gets the order
    fb.label('fc_d')
    # Hard plane/combo guard on ArmyFight & ArmySiege (blocks AA-only C_Frigate from ArmySiege on ground structures)
    fb.op('JEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('ArmyFight'))), b=b.const('i32', 0), offset='af_chk')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('ArmySiege'))), b=b.const('i32', 0), offset='af_ok')
    fb.label('af_chk')
    can_hit_target(fb, b, cx, army, te, 'af_no')
    fb.op('JAlways', offset='af_ok')
    fb.label('af_no')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='chk_d')
    fb.label('af_ok')
    # One owner across fights: while an accepted Flee Move (`fmt`/`fmx`/`fmy`, <= FLEE_OWN_MAX s) is unreached
    # (> FLEE_ARRIVE_R), refuse Attack from another fight so movement mode is not reset (Fremen 7702/23823).
    skip_withdrawing(fb, b, cx, army, t, 'atk_du_sk')
    # same for a Reposition Move sent by another fight's micro (map `rpt`, stamped by _hold_post at the Reposition site):
    # 18 Move / ArmyFight pairs on one Harkonnen army in 60 min, every one micro's own (no src)
    rpv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rpt'), fb.dyn(army))
    fb.op('JNull', reg=rpv, offset='nrp')
    fb.op('SafeCast', dst=q, src=rpv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', REPOS_OWN_T), offset='nrp')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='chk_d')
    fb.label('nrp')
    # the siege position (spos.py) owns an army it stepped out of a gun's reach: no attack on another structure
    spos_owned(fb, b, cx, army, t, 'nsp', te)
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='chk_d')
    fb.label('nsp')
    deploy_micro_block(fb, b, cx, army, t, 'attack', te, 'atk_du_sk')
    fb.op('JAlways', offset='atk_du_ok')
    fb.label('atk_du_sk')
    fb.op('Bool', dst=skip, value=True)
    fb.op('JAlways', offset='chk_d')
    fb.label('atk_du_ok')
    _approaching_attack(fb, b, cx, army, 1, te, 'askip_active')
    amt, amg, amk = _global_map(fb, b, cx, 'amt'), _global_map(fb, b, cx, 'amg'), _global_map(fb, b, cx, 'amk')
    lt = b.call('haxe.ds.ObjectMap.get', amt, fb.dyn(army))
    fb.op('JNull', reg=lt, offset='send')
    lg = b.call('haxe.ds.ObjectMap.get', amg, fb.dyn(army))
    fb.op('JNull', reg=lg, offset='send')
    fb.op('JNotEq', a=lg, b=fb.dyn(te), offset='stick')  # another target: keep the last one?
    lk = b.call('haxe.ds.ObjectMap.get', amk, fb.dyn(army))
    fb.op('JNull', reg=lk, offset='send')
    lks = b.cast(lk, 'String')
    fb.op('JNull', reg=lks, offset='send')
    fb.op('JNotEq', a=b.call('String.__compare', lks, fb.dyn(1)), b=b.const('i32', 0), offset='send')  # another kind
    fb.op('SafeCast', dst=q, src=lt)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', ATK_RESEND_T), offset='send')
    fb.label('askip_active')
    fb.op('Bool', dst=skip, value=True)
    ask = _global_map(fb, b, cx, 'askn')
    cnv = b.call('haxe.ds.ObjectMap.get', ask, fb.dyn(army))
    cn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cn, src=b.const('i32', 0))
    fb.op('JNull', reg=cnv, offset='cn_d')
    fb.op('SafeCast', dst=cn, src=cnv)
    fb.label('cn_d')
    fb.op('Incr', dst=cn)
    b.call('haxe.ds.ObjectMap.set', ask, fb.dyn(army), fb.dyn(cn))
    _throttle(fb, b, cx, 'askip', army, FSKIP_T, 'chk_d')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=army)
    _log_ev(fb, b, cx, helpers, 'askip', [('f', fb.get(b.call('ent.Entity.get_owner', ae), 'kind')), ('a', ae),
                                          ('n', fb.dyn(cn))])
    b.call('haxe.ds.ObjectMap.remove', ask, fb.dyn(army))
    fb.op('JAlways', offset='chk_d')
    # stick to the target (user 2026-10-25: "click on the unit and try to kill it"; at Fonbat Atreides' armies flipped
    # between two militia every 1-2 s): another target while the last one we sent is still valid, within STICK_R and was
    # first sent less than STICK_MAX s ago -> skip. Logs `astick` (f, a, n) per army per FSKIP_T s
    fb.label('stick')
    fb.op('JTrue', cond=fgok, offset='send')  # the group's focus is the group pass's, not the old pick's stickiness
    # an army or a structure held; away from a structure (a turret) to an army is a real switch. A structure held and
    # another structure picked is the same stick: two fights' picks (Fremen 2808 / 21263, MissileBatteries 7476 / 17582,
    # match 2026-12-18 02:09: 50 ArmyFight sends in 12 s, one per pick per tick) otherwise re-ordered the army every 0.5 s
    lge = fb.reg(cx.t('ent.Entity'))
    lga = b.as_a(lg, 'ent.Army', 'st_s')
    fb.op('Mov', dst=lge, src=lga)
    fb.op('JAlways', offset='st_h')
    fb.label('st_s')
    lgs = b.as_a(lg, 'ent.Structure', 'send')
    b.as_a(te, 'ent.Structure', 'send')
    fb.op('Mov', dst=lge, src=lgs)
    fb.label('st_h')
    _check_cached_target(fb, b, cx, 3, lge, 'send')
    # the old target is no reason to stay on it once the same decision refuses it (it ran back toward its base, the army
    # walked on): the new target (judged above) goes out
    snul = fb.reg(cx.t('ent.Entity'))  # `nul` is written only on the gf_no path; the focus path reaches here past it
    fb.op('Null', dst=snul)
    fb.op('Call3', dst=lv, fun=helpers['leave'], arg0=army, arg1=lge, arg2=snul)
    fb.op('JSGte', a=lv, b=b.const('i32', 0), offset='st_ok')
    divert_log(fb, b, cx, helpers, 3, army, 'refuse', 'stick', lge, code=lv, throttle=True, skip='send')
    fb.op('JAlways', offset='send')
    fb.label('st_ok')
    fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('ArmyFight'))), b=b.const('i32', 0), offset='st_hit')
    can_hit_target(fb, b, cx, army, lge, 'send')
    fb.label('st_hit')
    ae2 = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae2, src=army)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ae2, lge), b=b.const('f64', STICK_R), offset='st_near')
    # Two fights can click different distant armies every half-second, even within one tick.
    # Keep the accepted approach for its resend window. A close enemy or group assignment still wins.
    b.as_a(lge, 'ent.Army', 'send')
    b.as_a(te, 'ent.Army', 'send')
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ae2, te), b=b.const('f64', STICK_R), offset='send')
    fb.op('SafeCast', dst=q, src=lt)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', ATK_RESEND_T), offset='send')
    fb.op('JAlways', offset='st_keep')
    fb.label('st_near')
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'ams'), fb.dyn(army))
    fb.op('JNull', reg=sv, offset='send')
    fb.op('SafeCast', dst=q, src=sv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', STICK_MAX), offset='send')
    fb.label('st_keep')
    fb.op('Bool', dst=skip, value=True)
    asn = _global_map(fb, b, cx, 'astn')
    snv = b.call('haxe.ds.ObjectMap.get', asn, fb.dyn(army))
    sn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=sn, src=b.const('i32', 0))
    fb.op('JNull', reg=snv, offset='sn_d')
    fb.op('SafeCast', dst=sn, src=snv)
    fb.label('sn_d')
    fb.op('Incr', dst=sn)
    b.call('haxe.ds.ObjectMap.set', asn, fb.dyn(army), fb.dyn(sn))
    _throttle(fb, b, cx, 'astick', army, FSKIP_T, 'chk_d')
    _log_ev(fb, b, cx, helpers, 'astick', [('f', fb.get(b.call('ent.Entity.get_owner', ae2), 'kind')), ('a', ae2),
                                           ('n', fb.dyn(sn)), ('tgt', lge)])
    b.call('haxe.ds.ObjectMap.remove', asn, fb.dyn(army))
    fb.op('JAlways', offset='chk_d')
    fb.label('send')
    # (diagnostic 2026-10-25, match 74: an F_Sneak got ArmyFight on one Discovery_Sniper every 0.5 s for 20 s with no
    # `askip`): a send within ATK_RESEND_T s of the last one logs `adbg` (a, prev target / kind, now target / kind)
    dbv = b.call('haxe.ds.ObjectMap.get', amt, fb.dyn(army))
    fb.op('JNull', reg=dbv, offset='db_d')
    dbq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=dbq, src=dbv)
    fb.op('Sub', dst=dbq, a=t, b=dbq)
    fb.op('JSGte', a=dbq, b=b.const('f64', ATK_RESEND_T), offset='db_d')
    _throttle(fb, b, cx, 'adbg', army, 10, 'db_d')
    ae3 = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae3, src=army)
    _log_ev(fb, b, cx, helpers, 'adbg', [('f', fb.get(b.call('ent.Entity.get_owner', ae3), 'kind')), ('a', ae3),
                                         ('pt', b.cast(b.call('haxe.ds.ObjectMap.get', amg, fb.dyn(army)), 'ent.Entity')),
                                         ('nt', te), ('pk', b.cast(b.call('haxe.ds.ObjectMap.get', amk, fb.dyn(army)), 'String')),
                                         ('nk', 1), ('dt%', dbq)])
    fb.label('db_d')
    fb.op('Mov', dst=pending, src=te)
    fb.label('chk_d')
    fb.end_try(g)

    def post(fb, b, cx, res, name):  # the call above is outside the trap (the focus retarget, if any)
        fb.op('JNull', reg=pending, offset='ret')
        g2 = fb.try_()
        _if_rejected(fb, b, cx, res, 'am_d')
        targets = _global_map(fb, b, cx, 'amg')
        lg2 = b.call('haxe.ds.ObjectMap.get', targets, fb.dyn(0))
        fb.op('JEq', a=lg2, b=fb.dyn(pending), offset='same_t')
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'ams'), fb.dyn(0), fb.dyn(t))
        fb.label('same_t')
        b.call('haxe.ds.ObjectMap.set', targets, fb.dyn(0), fb.dyn(pending))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'amk'), fb.dyn(0), fb.dyn(1))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'amt'), fb.dyn(0), fb.dyn(t))
        fb.op('JTrue', cond=fgok, offset='am_focus')
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'fgsn'), fb.dyn(0))
        fb.op('JAlways', offset='am_nf')
        fb.label('am_focus')
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'fgsent'), fb.dyn(0), fb.dyn(pending))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'fgsn'), fb.dyn(0), fb.dyn(t))
        fb.label('am_nf')
        fb.op('JNull', reg=focus_zone, offset='am_d')
        b.call('haxe.ds.ObjectMap.set', _fac_map(fb, b, cx, 'ffoc', 3), fb.dyn(focus_zone), fb.dyn(pending))
        fb.label('am_d')
        fb.end_try(g2)
    return opt2, post


def _hold_pre(fb, b, cx, helpers, skip, name, rs_blk=None):
    """our-hold: skip micro commands while worm-held (`wormonly`/`wormnear`), emergency-held (`_emerg_held`), ship-held,
    resupply/starve-held (`rs_blk` on attack/reposition), strike/campaign/spos-held (reposition), or moved by our rules
    (`ourmv` within OUR_HOLD_T s). Logs `ohold` / `rot` / `wfree`."""
    strike_hold = name == 'reposition'
    g = fb.try_()
    fb.op('JNull', reg=0, offset='h_chk_d')
    # on a worm flee's rock: an Attack walked Harkonnen 1952 back onto the sand 4 s after each flee
    wh = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=wh, fun=helpers['wormonly'], arg0=0)
    fb.op('JTrue', cond=wh, offset='h_held')
    fb.op('Call1', dst=wh, fun=helpers['wormnear'], arg0=0)  # waiting in a protected zone: no walk back out
    fb.op('JFalse', cond=wh, offset='h_wnd')
    if name != 'attack':
        # Already off-worm (wormonly false): allow Move when taking heavy damage (< 60% HP) so units safe on rock
        # aren't paralyzed while beaten by raiders (Match #47: ohold n=51 on C_Elite #76671, 522 -> 114 HP).
        fb.op('JNull', reg=1, offset='h_wdo')
        fb.op('JNotEq', a=b.call('String.__compare', 1, fb.dyn(fb.string('Move'))), b=b.const('i32', 0), offset='h_wdo')
        fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', 0), b=_ratio(fb, b, WORM_MOVE_LIFE), offset='h_wnd')
        fb.label('h_wdo')
    worm_dest_open(fb, b, cx, 2, 'h_held')
    fb.label('h_wnd')
    ro = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ro, value=False)
    _emerg_held(fb, b, cx, 0, ro, 'h_ro_no')
    _throttle(fb, b, cx, 'rothold', 0, 10, 'h_held')
    _log_ev(fb, b, cx, helpers, 'rot', [('f', fb.get(b.call('ent.Entity.get_owner', 0), 'kind')), ('act', 'hold'),
                                        ('a', 0), ('k', name)])
    fb.op('JAlways', offset='h_held')
    fb.label('h_ro_no')
    hnow = b.field(_state(fb, b, cx), 'time')
    ship_micro_block(fb, b, cx, 0, hnow, 'h_held')
    if name != 'flee' and rs_blk is not None:
        rsb = fb.reg(cx.t('bool'))
        fb.op('Call2', dst=rsb, fun=rs_blk, arg0=0, arg1=hnow)
        fb.op('JTrue', cond=rsb, offset='h_held')
    if strike_hold:
        sk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'strk'), fb.dyn(0))
        fb.op('JNull', reg=sk, offset='h_sh_no')
        sq = fb.reg(cx.t('f64'))
        fb.op('SafeCast', dst=sq, src=sk)
        fb.op('Sub', dst=sq, a=hnow, b=sq)
        fb.op('JSGt', a=sq, b=b.const('f64', 2 * STRIKE_T), offset='h_sh_no')
        fb.op('JAlways', offset='h_held')
        fb.label('h_sh_no')
        _campaign_owned(fb, b, cx, 0, hnow, 'h_held', 'h_co_no')
        fb.label('h_co_no')
        spos_owned(fb, b, cx, 0, hnow, 'h_so_no')
        fb.op('JAlways', offset='h_held')
        fb.label('h_so_no')
    mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'ourmv'), fb.dyn(0))
    fb.op('JNull', reg=mv, offset='h_chk_d')
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=mv)
    fb.op('Sub', dst=q, a=hnow, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', OUR_HOLD_T), offset='h_chk_d')
    fb.label('h_held')
    fb.op('Bool', dst=skip, value=True)
    on = _global_map(fb, b, cx, 'ohn')
    cnv = b.call('haxe.ds.ObjectMap.get', on, fb.dyn(0))
    cn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cn, src=b.const('i32', 0))
    fb.op('JNull', reg=cnv, offset='h_cn_d')
    fb.op('SafeCast', dst=cn, src=cnv)
    fb.label('h_cn_d')
    fb.op('Incr', dst=cn)
    b.call('haxe.ds.ObjectMap.set', on, fb.dyn(0), fb.dyn(cn))
    _throttle(fb, b, cx, 'ohold', 0, FSKIP_T, 'h_chk_d')
    _log_ev(fb, b, cx, helpers, 'ohold', [('f', fb.get(b.call('ent.Entity.get_owner', 0), 'kind')), ('a', 0),
                                          ('n', fb.dyn(cn))])
    b.call('haxe.ds.ObjectMap.remove', on, fb.dyn(0))
    fb.label('h_chk_d')
    # let through within WORM_HOLD s of a worm flee: say which wormonly test failed
    fb.op('JTrue', cond=skip, offset='h_wfd')
    worm_free_log(fb, b, cx, helpers, 0)
    fb.label('h_wfd')
    fb.end_try(g)


def _repos_pre(cx, helpers, fb, b, args, skip):
    """One owner of a Reposition Move across fights (traps its own errors; sets `skip`). unitMicroManagement runs once per
    warzone the army is in (`cf.armies` = `warzone.getEntities`), each fight with its own Reposition point: an army in two
    fights got two Moves a tick to alternating points (12 army-ticks, 9039 in 20261218-020953). While an accepted Reposition
    Move is fresh, skip both competing points and duplicates. After that, retry the same point only outside the army's
    footprint. Skipped calls never renew the attack hold. Returns the post-call stamp emitter (`rpt` and the point)."""
    px, py = b.const('f64', 0), b.const('f64', 0)
    track = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=track, value=False)
    g = fb.try_()
    army = b.as_a(0, 'ent.Army', 'chk_d')
    now = b.field(_state(fb, b, cx), 'time')
    skip_withdrawing(fb, b, cx, army, now, 'rp_skip')
    skip_focus(fb, b, cx, army, now, 'rp_skip')
    deploy_micro_block(fb, b, cx, army, now, 'reposition', None, 'rp_skip')
    et_t = cx.code.types[args[2]].definition.fields[0].type.value
    tg = fb.reg(et_t)
    fb.op('JNull', reg=2, offset='chk_d')
    fb.op('Field', dst=tg, obj=2, field=0)
    fb.op('JNull', reg=tg, offset='chk_d')
    et = cx.code.types[et_t].definition
    wi = [c.name.resolve(cx.code) for c in et.constructs].index('EWorldPosition')
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=tg)
    fb.op('JNotEq', a=ix, b=b.const('i32', wi), offset='chk_d')
    pt = fb.reg(et.constructs[wi].params[0].value)
    fb.op('EnumField', dst=pt, value=tg, construct=wi, field=0)
    fb.op('Mov', dst=px, src=b.field(pt, 'x'))
    fb.op('Mov', dst=py, src=b.field(pt, 'y'))
    fb.op('Bool', dst=track, value=True)
    q = fb.reg(cx.t('f64'))
    lt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rpt'), fb.dyn(0))
    fb.op('JNull', reg=lt, offset='chk_d')
    fb.op('SafeCast', dst=q, src=lt)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', REPOS_OWN_T), offset='rp_skip')
    lx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rpx'), fb.dyn(0))
    ly = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rpy'), fb.dyn(0))
    fb.op('JNull', reg=lx, offset='chk_d')
    fb.op('JNull', reg=ly, offset='chk_d')
    fb.op('SafeCast', dst=q, src=lx)
    fb.op('JNotEq', a=q, b=px, offset='chk_d')
    fb.op('SafeCast', dst=q, src=ly)
    fb.op('JNotEq', a=q, b=py, offset='chk_d')
    _moving_to_point(fb, b, cx, army, px, py, 2, 'rp_skip')
    # 153927: 4129 continually renewed its attack hold while hovering around one Reposition point.
    radius = b.call('ent.Army.get_radius', army)
    _dist2(fb, b, army, px, py, q, fb.reg(cx.t('f64')))
    fb.op('Mul', dst=radius, a=radius, b=radius)
    fb.op('JSGt', a=q, b=radius, offset='chk_d')
    fb.label('rp_skip')
    fb.op('Bool', dst=skip, value=True)
    fb.label('chk_d')
    fb.end_try(g)

    def post(fb, b, cx, res, name):
        _hold_post(fb, b, cx, res, name)
        fb.op('JFalse', cond=track, offset='rpp_d')
        g2 = fb.try_()
        _if_rejected(fb, b, cx, res, 'rpp_e')
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rpx'), fb.dyn(0), fb.dyn(px))
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rpy'), fb.dyn(0), fb.dyn(py))
        fb.label('rpp_e')
        fb.end_try(g2)
        fb.label('rpp_d')
    return post


def _hold_post(fb, b, cx, res, name):
    if name == 'reposition':  # an accepted Move owns the army for REPOS_OWN_T s (_resend_pre)
        g2 = fb.try_()  # the stamp's own trap: an error here must not escape into vanilla's micro
        _if_rejected(fb, b, cx, res, 'rp_d')
        fb.op('JNull', reg=0, offset='rp_d')
        b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rpt'), fb.dyn(0), fb.dyn(b.field(_state(fb, b, cx), 'time')))
        _clear_attack_cache(fb, b, cx, 0)
        fb.label('rp_d')
        fb.end_try(g2)


def _repos_micro_guard(cx, helpers, new_ids, um, rs_blk=None):
    """Prevent Idle <-> Reposition and Idle <-> Attack 0.5 s ping-pong when our holds/ownership or aimod_leave would
    skip the subsequent doAction. In unitMicroManagement, skipping doAction(Move) or doAction(ArmyFight) after vanilla
    already flipped Idle -> Reposition/Attack leaves path/fight state stale, so the next tick resets to Idle and
    immediately picks the same behavior again (727/745 Corrino Idle->Reposition in M33; 800+ Idle<->Attack on LV_BEHIND
    in M43 Ye-Al'ras). Wrapping unitMicroManagement's changeArmyMicro calls: when Reposition is held (same predicates
    as _hold_pre(..., 'reposition') plus cross-fight rpt ownership) or Attack(ent.Army) is refused by aimod_leave
    (< 0, e.g. LV_BEHIND/LV_CHASE/LV_LATE/LV_OFFROUTE/LV_OCCLEASH), keep cf.micro[army] at Idle (skip if already Idle,
    else set Idle)."""
    cam = cx.fn('logic.ai.AIUnits.changeArmyMicro')
    tid = helpers.get('changeArmyMicro', cam.findex.value)
    sites = [op for op in um.ops if op.op == 'Call4' and op.df.get('fun') is not None and op.df['fun'].value == tid]
    if not sites:
        raise ValueError('repos-guard: no changeArmyMicro call in unitMicroManagement')
    ft = cx.code.types[cam.type.value].definition
    args = [a.value for a in ft.args]  # AIUnits, cf, army, behavior
    mb = cx.code.types[args[3]].definition
    names = [c.name.resolve(cx.code) for c in mb.constructs]
    idle_i, repos_i, atk_i, flee_i = (names.index(n) for n in ('Idle', 'Reposition', 'Attack', 'Flee'))
    pt_t = mb.constructs[repos_i].params[0].value
    atk_t = mb.constructs[atk_i].params[0].value
    fpt_t = mb.constructs[flee_i].params[0].value
    fopp_t = mb.constructs[flee_i].params[1].value
    fb = FB(cx, args, ft.ret.value, fun_type=cam.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    act = fb.reg(cx.t('i32'))  # 0: pass through, 1: keep current behavior, 2: transition to Idle
    fb.op('Mov', dst=act, src=b.const('i32', 0))
    g = fb.try_()
    fb.op('JNull', reg=2, offset='rg_d')
    fb.op('JNull', reg=3, offset='rg_d')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=2)
    ix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=ix, value=3)
    fb.op('JEq', a=ix, b=b.const('i32', repos_i), offset='rg_ni')
    fb.op('JEq', a=ix, b=b.const('i32', flee_i), offset='rg_ni')
    fb.op('JNotEq', a=ix, b=b.const('i32', atk_i), offset='rg_d')
    fb.label('rg_ni')
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    ship_micro_block(fb, b, cx, 2, now, 'rg_held')
    fb.op('JEq', a=ix, b=b.const('i32', flee_i), offset='rg_flee')
    # Attack and Reposition dispatch already yield. Preserve the Flee behavior that can retry a stopped walk.
    skip_withdrawing(fb, b, cx, 2, now, 'rg_keep')
    if rs_blk is not None:
        rsb = fb.reg(cx.t('bool'))
        fb.op('Call2', dst=rsb, fun=rs_blk, arg0=ae, arg1=now)
        fb.op('JTrue', cond=rsb, offset='rg_held')
    fb.op('JEq', a=ix, b=b.const('i32', repos_i), offset='rg_rep')
    atg = fb.reg(atk_t)
    fb.op('EnumField', dst=atg, value=3, construct=atk_i, field=0)
    deploy_micro_block(fb, b, cx, 2, now, 'attack', atg, 'rg_held')
    ata = b.as_a(atg, 'ent.Army', 'rg_d')
    ate = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ate, src=ata)
    anul = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=anul)
    alv = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=alv, fun=helpers['leave'], arg0=ae, arg1=ate, arg2=anul)
    fb.op('JSGte', a=alv, b=b.const('i32', 0), offset='rg_d')
    afac = b.call('ent.Entity.get_owner', ae)
    fb.op('JNull', reg=afac, offset='rg_held')
    fb.op('JNotEq', a=alv, b=b.const('i32', LV_CHASE), offset='rg_adv')
    _throttle(fb, b, cx, 'wchase', ae, FSKIP_T, 'rg_held')
    _log_ev(fb, b, cx, helpers, 'wchase', [('f', fb.get(afac, 'kind')), ('a', ae), ('tgt', ate)])
    fb.label('rg_adv')
    divert_log(fb, b, cx, helpers, afac, ae, 'refuse', 'micro', ate, code=alv, throttle=True, skip='rg_held')
    fb.op('JAlways', offset='rg_held')
    fb.label('rg_rep')
    pt = fb.reg(pt_t)
    fb.op('EnumField', dst=pt, value=3, construct=repos_i, field=0)
    wh = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=wh, fun=helpers['wormonly'], arg0=ae)
    fb.op('JTrue', cond=wh, offset='rg_held')
    fb.op('Call1', dst=wh, fun=helpers['wormnear'], arg0=ae)
    fb.op('JFalse', cond=wh, offset='rg_wnd')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ae), b=_ratio(fb, b, WORM_MOVE_LIFE), offset='rg_wnd')
    fb.op('JNull', reg=pt, offset='rg_wnd')
    gs = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=gs, **{'global': cx.global_of('$Game')})
    inst = b.field(gs, 'inst')
    fb.op('JNull', reg=inst, offset='rg_wnd')
    world = b.field(inst, 'world')
    fb.op('JNull', reg=world, offset='rg_wnd')
    wz = b.call('world.World.getZoneAt', world, b.field(pt, 'x'), b.field(pt, 'y'))
    fb.op('JNull', reg=wz, offset='rg_wnd')
    _no_worm_zone(fb, b, cx, wz, 'rg_wnd')
    fb.op('JAlways', offset='rg_held')
    fb.label('rg_wnd')
    ro = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ro, value=False)
    _emerg_held(fb, b, cx, ae, ro, 'rg_ro_no')
    _throttle(fb, b, cx, 'rothold', ae, 10, 'rg_held')
    _log_ev(fb, b, cx, helpers, 'rot', [('f', fb.get(b.call('ent.Entity.get_owner', ae), 'kind')), ('act', 'hold'),
                                        ('a', ae), ('k', 'reposition')])
    fb.op('JAlways', offset='rg_held')
    fb.label('rg_ro_no')
    deploy_micro_block(fb, b, cx, 2, now, 'reposition', None, 'rg_held')
    q = fb.reg(cx.t('f64'))
    sk = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'strk'), fb.dyn(ae))
    fb.op('JNull', reg=sk, offset='rg_sh_no')
    fb.op('SafeCast', dst=q, src=sk)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSGt', a=q, b=b.const('f64', 2 * STRIKE_T), offset='rg_sh_no')
    fb.op('JAlways', offset='rg_held')
    fb.label('rg_sh_no')
    _campaign_owned(fb, b, cx, ae, now, 'rg_held', 'rg_co_no')
    fb.label('rg_co_no')
    spos_owned(fb, b, cx, ae, now, 'rg_so_no')
    fb.op('JAlways', offset='rg_held')
    fb.label('rg_so_no')
    skip_focus(fb, b, cx, 2, now, 'rg_held')
    mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'ourmv'), fb.dyn(ae))
    fb.op('JNull', reg=mv, offset='rg_rp_chk')
    fb.op('SafeCast', dst=q, src=mv)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', OUR_HOLD_T), offset='rg_held')
    fb.label('rg_rp_chk')
    fb.op('JNull', reg=pt, offset='rg_d')
    lt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rpt'), fb.dyn(ae))
    fb.op('JNull', reg=lt, offset='rg_d')
    fb.op('SafeCast', dst=q, src=lt)
    fb.op('Sub', dst=q, a=now, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', REPOS_OWN_T), offset='rg_d')
    lx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rpx'), fb.dyn(ae))
    ly = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rpy'), fb.dyn(ae))
    fb.op('JNull', reg=lx, offset='rg_d')
    fb.op('JNull', reg=ly, offset='rg_d')
    fb.op('SafeCast', dst=q, src=lx)
    fb.op('JNotEq', a=q, b=b.field(pt, 'x'), offset='rg_held')
    fb.op('SafeCast', dst=q, src=ly)
    fb.op('JEq', a=q, b=b.field(pt, 'y'), offset='rg_d')
    fb.op('JAlways', offset='rg_held')
    fb.label('rg_flee')
    # Warzone Flee (opponents empty; preserve ranged kiting where opponents.length > 0):
    # if already arrived at the friendly structure's edge, transition to Idle; otherwise clear stale `flclr`
    # and stamp `floid[army]` with the army's current order (or faction sentinel) so fresh retreats stay protected.
    fopp = fb.reg(fopp_t)
    fb.op('EnumField', dst=fopp, value=3, construct=flee_i, field=1)
    deploy_micro_block(fb, b, cx, 2, now, 'flee', fopp, 'rg_held')
    fb.op('JNull', reg=fopp, offset='rg_fl0')
    fb.op('JSGt', a=b.field(fopp, 'length'), b=b.const('i32', 0), offset='rg_d')
    fb.label('rg_fl0')
    ffac = b.call('ent.Entity.get_owner', ae)
    fb.op('JNull', reg=ffac, offset='rg_d')
    fpt = fb.reg(fpt_t)
    fb.op('EnumField', dst=fpt, value=3, construct=flee_i, field=0)
    fb.op('JNull', reg=fpt, offset='rg_d')
    _other_flee(fb, b, cx, 2, now, b.field(fpt, 'x'), b.field(fpt, 'y'), 'rg_keep')
    _flee_struct_arrived(fb, b, cx, ffac, 2, b.field(fpt, 'x'), b.field(fpt, 'y'), 'rg_flarr')
    fb.op('JAlways', offset='rg_flok')
    fb.label('rg_flarr')
    _clear_flee_maps(fb, b, cx, 2)
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'flclr'), fb.dyn(2))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'floid'), fb.dyn(2))
    fb.op('JAlways', offset='rg_held')
    fb.label('rg_flok')
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'flclr'), fb.dyn(2))
    fl_ord = fb.reg(cx.t('logic.ai.AIOrder'))
    _order_of(fb, b, cx, ffac, 2, fl_ord, 'rg_flno')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'floid'), fb.dyn(2), fb.dyn(fl_ord))
    fb.op('JAlways', offset='rg_d')
    fb.label('rg_flno')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'floid'), fb.dyn(2), fb.dyn(ffac))
    fb.op('JAlways', offset='rg_d')
    fb.label('rg_held')
    fb.op('Mov', dst=act, src=b.const('i32', 2))
    fb.op('JNull', reg=1, offset='rg_d')
    mm = b.cast(fb.get(1, 'micro'), 'haxe.ds.ObjectMap')
    fb.op('JNull', reg=mm, offset='rg_d')
    old = b.call('haxe.ds.ObjectMap.get', mm, fb.dyn(2))
    fb.op('JNull', reg=old, offset='rg_d')
    ob = fb.reg(args[3])
    fb.op('SafeCast', dst=ob, src=old)
    oix = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=oix, value=ob)
    fb.op('JNotEq', a=oix, b=b.const('i32', idle_i), offset='rg_d')
    fb.label('rg_keep')
    fb.op('Mov', dst=act, src=b.const('i32', 1))
    fb.label('rg_d')
    fb.end_try(g)
    fb.op('JEq', a=act, b=b.const('i32', 1), offset='rg_ret')
    beh = fb.reg(args[3])
    fb.op('Mov', dst=beh, src=3)
    fb.op('JNotEq', a=act, b=b.const('i32', 2), offset='rg_call')
    fb.op('MakeEnum', dst=beh, construct=idle_i, args=[])
    fb.label('rg_call')
    fb.op('Call4', dst=res, fun=tid, arg0=0, arg1=1, arg2=2, arg3=beh)
    fb.label('rg_ret')
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    for site in sites:
        gate_site(cx, site, w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    return len(sites)


def _flee_cleanup_guard(cx, helpers, new_ids, um):
    """Wrap unitMicroManagement's `AIUnits.refreshEntities(this, cf)` call to break vanilla's warzone Flee arrival
    deadlock and stale-Flee combat oscillation (Match #51 Had-Al'po):
    1. Structure-footprint arrival: vanilla only clears `Flee(pt, [])` when `dist²(army, pt) <= 9.0` (impossible on
       a Main Base / Village center) or stationary for > 5s. When an army in warzone `Flee(pt, [])` (`opponents` empty;
       ranged kiting with `opponents.length > 0` preserved) stands within `max(get_radius(st) + FLEE_ARRIVE_R, floor)`
       of the friendly structure at `pt`, clear `fmt/fmx/fmy/fmsent` and transition `cf.micro[army]` to `Idle`.
    2. Stale Flee on new combat order: when an army in warzone `Flee(pt, [])` was stamped by `hunt` (`flclr >= lmc`)
       or now belongs to a `MILITARY`/`DEFENSE` order different from `floid[army]`, clear `fmt/fmx/fmy/fmsent` and
       transition `cf.micro[army]` to `Idle` via `AIUnits.changeArmyMicro`."""
    re = cx.fn('logic.ai.AIUnits.refreshEntities')
    re_id = re.findex.value
    sites = [op for op in um.ops if op.op == 'Call2' and op.df.get('fun') is not None and op.df['fun'].value == re_id]
    if len(sites) != 1:
        raise ValueError(f'flee-cleanup: expected 1 refreshEntities call in unitMicroManagement, found {len(sites)}')
    cam = cx.fn('logic.ai.AIUnits.changeArmyMicro')
    tid = helpers.get('changeArmyMicro', cam.findex.value)
    cam_ft = cx.code.types[cam.type.value].definition
    beh_t = cam_ft.args[3].value
    mb = cx.code.types[beh_t].definition
    names = [c.name.resolve(cx.code) for c in mb.constructs]
    idle_i, flee_i = names.index('Idle'), names.index('Flee')
    fpt_t = mb.constructs[flee_i].params[0].value
    fopp_t = mb.constructs[flee_i].params[1].value
    re_ft = cx.code.types[re.type.value].definition
    args = [a.value for a in re_ft.args]  # AIUnits, cf
    fb = FB(cx, args, re_ft.ret.value, fun_type=re.type.value)
    b = B(fb)
    res = fb.reg(re_ft.ret.value)
    fb.op('Call2', dst=res, fun=re_id, arg0=0, arg1=1)  # vanilla refreshEntities first
    g = fb.try_()
    fb.op('JNull', reg=0, offset='fc_end')
    fb.op('JNull', reg=1, offset='fc_end')
    ctrl = b.field(0, 'controller')
    fb.op('JNull', reg=ctrl, offset='fc_end')
    fac = b.field(ctrl, 'owner')
    fb.op('JNull', reg=fac, offset='fc_end')
    armies = b.cast(fb.get(1, 'armies'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=armies, offset='fc_end')
    mm = b.cast(fb.get(1, 'micro'), 'haxe.ds.ObjectMap')
    fb.op('JNull', reg=mm, offset='fc_end')
    lmcm = b.cast(fb.get(1, 'lastMicroChangeTime'), 'haxe.ds.ObjectMap')
    flclr = _global_map(fb, b, cx, 'flclr')
    floid = _global_map(fb, b, cx, 'floid')
    idle_beh = fb.reg(beh_t)
    fb.op('MakeEnum', dst=idle_beh, construct=idle_i, args=[])
    cam_r = fb.reg(cam_ft.ret.value)
    alen = b.field(armies, 'length')
    fi = b.const('i32', 0)
    ae = fb.reg(cx.t('ent.Entity'))
    beh = fb.reg(beh_t)
    bix, oix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fpt = fb.reg(fpt_t)
    fopp = fb.reg(fopp_t)
    clt, lmc, sq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    cur_ord = fb.reg(cx.t('logic.ai.AIOrder'))
    zero = b.const('f64', 0)
    hp_min, sup_min = _ratio(fb, b, LIFE_CRIT), _ratio(fb, b, DR_HOLD_SUP)
    now = b.field(_state(fb, b, cx), 'time')
    wz_ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=wz_ok, value=False)
    wzrt, wzage = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=wzrt, src=zero)
    fb.op('Mov', dst=wzage, src=zero)
    wz = fb.get(1, 'warzone')
    fb.op('JNull', reg=wz, offset='fc_wzd')
    rla = _age(fb, b, cx, _fac_map(fb, b, cx, 'rlatch', fac), wz, now, 'fc_rlok')
    fb.op('JSLt', a=rla, b=b.const('f64', RETREAT_LATCH_T), offset='fc_wzd')
    fb.label('fc_rlok')
    rva = _age(fb, b, cx, _fac_map(fb, b, cx, 'rvlatch', fac), wz, now, 'fc_rvok')
    fb.op('JSLt', a=rva, b=b.const('f64', RETREAT_LATCH_T), offset='fc_wzd')
    fb.label('fc_rvok')
    wzv = b.call('haxe.ds.ObjectMap.get', _fac_map(fb, b, cx, 'wzrec', fac), fb.dyn(wz))
    fb.op('JNull', reg=wzv, offset='fc_wzd')
    fb.op('SafeCast', dst=wzrt, src=wzv)
    fb.op('Sub', dst=wzage, a=now, b=wzrt)
    fb.op('Bool', dst=wz_ok, value=True)
    fb.label('fc_wzd')
    b.loop_head('fc_l')
    fb.op('JSGte', a=fi, b=alen, offset='fc_end')
    av = b.call('hl.types.ArrayObj.getDyn', armies, fi)
    fb.op('Incr', dst=fi)
    army = b.as_a(av, 'ent.Army', 'fc_l')
    fb.op('Mov', dst=ae, src=army)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ae), offset='fc_l')
    mv = b.call('haxe.ds.ObjectMap.get', mm, fb.dyn(army))
    fb.op('JNull', reg=mv, offset='fc_l')
    fb.op('SafeCast', dst=beh, src=mv)
    fb.op('EnumIndex', dst=bix, value=beh)
    fb.op('JNotEq', a=bix, b=b.const('i32', flee_i), offset='fc_l')
    # Preserve ranged kiting (opponents.length > 0); only clean warzone Flee (opponents empty)
    fb.op('EnumField', dst=fopp, value=beh, construct=flee_i, field=1)
    fb.op('JNull', reg=fopp, offset='fc_f0')
    fb.op('JSGt', a=b.field(fopp, 'length'), b=b.const('i32', 0), offset='fc_l')
    fb.label('fc_f0')
    # 1. Structure-footprint Flee arrival
    fb.op('EnumField', dst=fpt, value=beh, construct=flee_i, field=0)
    fb.op('JNull', reg=fpt, offset='fc_c2')
    _flee_struct_arrived(fb, b, cx, fac, army, b.field(fpt, 'x'), b.field(fpt, 'y'), 'fc_clr')
    # 2. Load lastMicroChangeTime[army] once (0 if absent) for `flclr` and `wzrec`
    fb.label('fc_c2')
    fb.op('Mov', dst=lmc, src=zero)
    fb.op('JNull', reg=lmcm, offset='fc_lmc')
    lmv = b.call('haxe.ds.ObjectMap.get', lmcm, fb.dyn(army))
    fb.op('JNull', reg=lmv, offset='fc_lmc')
    fb.op('SafeCast', dst=lmc, src=lmv)
    fb.label('fc_lmc')
    # 2a. Explicit clear stamp (`flclr`) from new hunt contest/chase creation
    clv = b.call('haxe.ds.ObjectMap.get', flclr, fb.dyn(army))
    fb.op('JNull', reg=clv, offset='fc_wzr')
    fb.op('SafeCast', dst=clt, src=clv)
    fb.op('JSGte', a=clt, b=lmc, offset='fc_clr')
    # 2b. Warzone balance recovered (`wzrec[wz]` fresh and neither latch active): clear healthy non-starving Flee
    fb.label('fc_wzr')
    fb.op('JFalse', cond=wz_ok, offset='fc_ord')
    fb.op('JSLt', a=wzrt, b=lmc, offset='fc_ord')
    fb.op('JSGt', a=wzage, b=b.const('f64', 5), offset='fc_ord')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ae), b=hp_min, offset='fc_ord')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', army), offset='fc_clr')
    _supply_share(fb, b, cx, army, 'fc_clr', q=sq)
    fb.op('JSGte', a=sq, b=sup_min, offset='fc_clr')
    # 2c. New MILITARY / DEFENSE combat order differing from the order active when Flee started (`floid`)
    fb.label('fc_ord')
    _order_of(fb, b, cx, fac, army, cur_ord, 'fc_l')
    ot = b.field(cur_ord, 'type')
    fb.op('JNull', reg=ot, offset='fc_l')
    fb.op('EnumIndex', dst=oix, value=ot)
    fb.op('JEq', a=oix, b=b.const('i32', MILITARY), offset='fc_oc')
    fb.op('JNotEq', a=oix, b=b.const('i32', DEFENSE), offset='fc_l')
    fb.label('fc_oc')
    prev_ord = b.call('haxe.ds.ObjectMap.get', floid, fb.dyn(army))
    fb.op('JNull', reg=prev_ord, offset='fc_clr')
    fb.op('JEq', a=prev_ord, b=fb.dyn(cur_ord), offset='fc_l')
    fb.label('fc_clr')
    fb.op('JNull', reg=fpt, offset='fc_idle')
    _other_flee(fb, b, cx, army, now, b.field(fpt, 'x'), b.field(fpt, 'y'), 'fc_idle')
    _clear_flee_maps(fb, b, cx, army)
    b.call('haxe.ds.ObjectMap.remove', floid, fb.dyn(army))
    fb.label('fc_idle')
    fb.op('Call4', dst=cam_r, fun=tid, arg0=0, arg1=1, arg2=army, arg3=idle_beh)
    fb.op('JAlways', offset='fc_l')
    fb.label('fc_end')
    fb.end_try(g)
    fb.op('Ret', ret=res)
    w = fb.build()
    new_ids.add(w)
    gate_site(cx, sites[0], w, new_ids, 0, ('controller', 'owner'))  # rules/vgate.py
    return 1
