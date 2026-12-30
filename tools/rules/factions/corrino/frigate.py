"""Corrino C_Frigate (Cronos): AA hunter, ground-army escort, and demand-gated mobile Airfield."""
from rules.commands import (
    LEASE_WITHDRAW,
    _approaching_attack,
    _do_on,
    _if_rejected,
    _move_to,
    _moving_to_point,
    cmd_lease_held,
)
from rules.common import (
    DEFENSE,
    DISCOVERY,
    FB,
    MILITARY,
    RESUPPLY,
    B,
    _age,
    _dist2,
    _global_map,
    _log_ev,
    _order_of,
    _ratio,
    _throttle,
)
from rules.shipbrain import (
    SHIP_AF_AIR_R,
    SHIP_AF_DEPLOY_HP,
    SHIP_AF_LOCK_MAP,
    SHIP_AF_MIN_D,
    SHIP_AF_MOVE_D,
    SHIP_AF_THREAT_R,
    SHIP_REJOIN,
    SHIP_RET_LOCK_MAP,
    SHIP_RET_TTL,
    _build_nearest_hostile_air,
    _build_own_af_dist,
    _cached_fn,
    _get_strip_orders_fn,
    _try_undeploy_ship,
)
from rules.shipbrain.abilities import (
    CFRIG_ANCHOR_THREAT_R,
    CFRIG_ESCORT_MB_R,
    _build_af_front,
    _build_camp_active,
    _build_cfrig_aa_target,
    _build_ground_cluster,
    _build_p0_fwd_pt,
    _build_pt_near_enemy_mb,
    _build_pt_threat,
    _build_ready_shuttle,
)
from rules.shipbrain.survival import (
    SHIP_AF_UNDEP_CD,
    SHP_AFCD_MAP,
    _build_enemy_mb_near,
    _build_ground_screen,
)

CFRIG_AIR_UND_R = 100.0
SHIP_AA_HUNT_R = 550.0       # Wide AA hunting scan radius (up from 220u)
CFRIG_FLEE_TTL = 8.0         # s: yield to a recent Flee send even after point arrival
CFRIG_AA_FLEE_CD = 25.0      # s: post-flee / post-retreat / post-rsloop cooldown before AAEscort re-engages
CFRIG_AA_SUP_MIN = 0.65      # min supply ratio before AAEscort chases flying targets
CFRIG_SOL_FLOOR = 40.0
CFRIG_ANCHOR_D = 125.0
CFRIG_STAGE_ANCHOR_D = 30.0  # tighter standoff on own safe Phase-0 staging village (lands shuttles right at front)
CFRIG_P0_REPOS_D = 120.0     # max drift from Phase-0 forward anchor before undeploying to reposition
CFRIG_ANCHOR_ARR = 25.0
CFRIG_SHUTTLE_MIN = 4        # Min ready ground units waiting to shuttle before deploying mobile Airfield
CFRIG_SHUTTLE_KEEP = 2       # Undeploy (`why=nodemand`) if ready ground units < 2 and no Phase 1/2 campaign
CFRIG_MIN_HOLD = 30.0        # s: minimum hold after deploy before checking `nodemand` undeploy
CFRIG_ESCORT_HOLD_R = 75.0   # Fly to escort cluster when dist(ae, cluster) > 75u
CFRIG_ESCORT_CD = 6.0        # s: throttle escort Move commands
SHP_AFDT_MAP = 'shpafdt'     # army -> game time C_Frigate_Deployed initially deployed (for 30s min hold)
SHP_FCD_MAP = 'shpfcd'       # army -> last game time ship was fleeing/retreating (survives fmsent arrival cleanup)


def build_corrino_frigate(cx, helpers, new_ids):
    """Corrino C_Frigate (Cronos): survival/flee-respecting AA hunter, ground-army escort, and demand-gated Airfield."""
    from rules.micro import flee_owned

    def _build():
        air_fn = _build_nearest_hostile_air(cx, new_ids)
        aa_tgt_fn = _build_cfrig_aa_target(cx, new_ids)
        af_front_fn = _build_af_front(cx, helpers, new_ids)
        p0_fwd_fn = _build_p0_fwd_pt(cx, new_ids)
        camp_fn = _build_camp_active(cx, new_ids)
        shuttle_fn = _build_ready_shuttle(cx, new_ids)
        af_fn = _build_own_af_dist(cx, new_ids)
        emb_fn = _build_enemy_mb_near(cx, new_ids)
        pt_emb_fn = _build_pt_near_enemy_mb(cx, new_ids)
        pt_th_fn = _build_pt_threat(cx, new_ids)
        cluster_fn = _build_ground_cluster(cx, new_ids)
        gscr_fn = _build_ground_screen(cx, new_ids)
        strip_fn = _get_strip_orders_fn(cx, new_ids)
        fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('f64')], cx.t('void'))
        b = B(fb)
        void = fb.reg(cx.t('void'))
        guard = fb.try_()
        fb.op('JNull', reg=0, offset='end')
        fb.op('JNull', reg=1, offset='end')
        ae = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=ae, src=1)
        f64 = cx.t('f64')
        age = fb.reg(f64)
        fcd_map = _global_map(fb, b, cx, SHP_FCD_MAP)
        # A long retreat can still own the ship after the last send ages out; stamp `shpfcd` so arrival cleanup
        # clearing `fmsent` cannot re-trigger AAEscort on the next tick.
        _age(fb, b, cx, _global_map(fb, b, cx, SHIP_RET_LOCK_MAP), ae, 2, 'chk_fms', dst=age)
        fb.op('JSLt', a=age, b=b.const('f64', SHIP_RET_TTL), offset='stamp_flee')
        fb.label('chk_fms')
        _age(fb, b, cx, _global_map(fb, b, cx, 'fmsent'), ae, 2, 'chk_fmt', dst=age)
        fb.op('JSLt', a=age, b=b.const('f64', CFRIG_FLEE_TTL), offset='stamp_flee')
        fb.label('chk_fmt')
        flee_owned(fb, b, cx, 1, 2, 'chk_rs')
        fb.label('stamp_flee')
        b.call('haxe.ds.ObjectMap.set', fcd_map, fb.dyn(ae), fb.dyn(2))
        fb.op('JAlways', offset='end')
        fb.label('chk_rs')
        # A mobile frigate already dispatched by an order is not free for independent
        # AA, airfield or escort trips. Deployed ships still need the undeploy checks.
        ord_r = fb.reg(cx.t('logic.ai.AIOrder'))
        oix = fb.reg(cx.t('i32'))
        _order_of(fb, b, cx, 0, ae, ord_r, 'guards_ok')
        ot = b.field(ord_r, 'type')
        fb.op('JNull', reg=ot, offset='guards_ok')
        fb.op('EnumIndex', dst=oix, value=ot)
        fb.op('JEq', a=oix, b=b.const('i32', RESUPPLY), offset='end')
        fb.op('JTrue', cond=b.call('ent.Unit.isDeployed', 1), offset='guards_ok')
        for kind in (MILITARY, DEFENSE, DISCOVERY):
            fb.op('JEq', a=oix, b=b.const('i32', kind), offset='end')
        fb.label('guards_ok')

        af_map = _global_map(fb, b, cx, SHIP_AF_LOCK_MAP)
        afcd_map = _global_map(fb, b, cx, SHP_AFCD_MAP)
        afdt_map = _global_map(fb, b, cx, SHP_AFDT_MAP)
        hp, th, afd = fb.reg(f64), fb.reg(f64), fb.reg(f64)
        fb.op('Mov', dst=hp, src=b.call('ent.Entity.get_lifeRatio', ae))
        zero, zi = b.const('f64', 0), b.const('i32', 0)
        r_hp = _ratio(fb, b, SHIP_AF_DEPLOY_HP)
        front = fb.reg(cx.t('ent.Entity'))
        fb.op('Call1', dst=front, fun=af_front_fn, arg0=0)
        air_t = fb.reg(cx.t('ent.Army'))
        why = fb.reg(cx.t('String'))
        fb.op('Mov', dst=why, src=fb.string('lowhp'))
        gs, rdy, ok = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('bool'))
        camp_on = fb.reg(cx.t('bool'))
        pt_t = cx.t('h2d.col.PointImpl')
        p0_pt = fb.reg(pt_t)
        fb.op('New', dst=p0_pt)

        fb.op('JFalse', cond=b.call('ent.Unit.isDeployed', 1), offset='mobile')
        # Deployed C_Frigate_Deployed: undeploy on lowhp / nearby air / unscreened threat / far front / nodemand
        fb.op('JSLt', a=hp, b=r_hp, offset='do_und')
        fb.op('Call3', dst=air_t, fun=air_fn, arg0=0, arg1=ae, arg2=b.const('f64', CFRIG_AIR_UND_R))
        fb.op('Mov', dst=why, src=fb.string('air'))
        fb.op('JNotNull', reg=air_t, offset='do_und')
        fb.op('Call3', dst=th, fun=helpers['threat'], arg0=0, arg1=ae, arg2=b.const('f64', SHIP_AF_THREAT_R))
        fb.op('JSLte', a=th, b=zero, offset='chk_far')
        fb.op('Call3', dst=gs, fun=gscr_fn, arg0=0, arg1=ae, arg2=b.const('f64', SHIP_AF_THREAT_R))
        fb.op('Mov', dst=why, src=fb.string('threat'))
        fb.op('JSLte', a=gs, b=zi, offset='do_und')
        fb.label('chk_far')
        fb.op('JNull', reg=front, offset='chk_dem')
        fb.op('Mov', dst=why, src=fb.string('far'))
        fb.op('Call3', dst=ok, fun=p0_fwd_fn, arg0=0, arg1=front, arg2=p0_pt)
        fb.op('JFalse', cond=ok, offset='chk_far_std')
        fd2, ftmp = fb.reg(f64), fb.reg(f64)
        _dist2(fb, b, 1, b.field(p0_pt, 'x'), b.field(p0_pt, 'y'), fd2, ftmp)
        fb.op('JSGt', a=fd2, b=b.const('f64', CFRIG_P0_REPOS_D * CFRIG_P0_REPOS_D), offset='do_und')
        fb.op('JAlways', offset='chk_dem')
        fb.label('chk_far_std')
        fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ae, front), b=b.const('f64', SHIP_AF_MOVE_D), offset='do_und')
        # After 30s min hold, undeploy (`nodemand`) if no Phase 1/2 campaign and < 2 ground units waiting to shuttle
        fb.label('chk_dem')
        _age(fb, b, cx, afdt_map, ae, 2, 'init_afdt', dst=age)
        fb.op('JSLt', a=age, b=b.const('f64', CFRIG_MIN_HOLD), offset='keep_dep')
        fb.op('Call1', dst=camp_on, fun=camp_fn, arg0=0)
        fb.op('JTrue', cond=camp_on, offset='keep_dep')
        fb.op('Mov', dst=why, src=fb.string('nodemand'))
        fb.op('JNull', reg=front, offset='do_und')
        fb.op('Call2', dst=rdy, fun=shuttle_fn, arg0=0, arg1=front)
        fb.op('JSLt', a=rdy, b=b.const('i32', CFRIG_SHUTTLE_KEEP), offset='do_und')
        fb.op('JAlways', offset='keep_dep')
        fb.label('init_afdt')
        b.call('haxe.ds.ObjectMap.set', afdt_map, fb.dyn(ae), fb.dyn(2))
        fb.label('keep_dep')
        b.call('haxe.ds.ObjectMap.set', af_map, fb.dyn(1), fb.dyn(2))
        fb.op('Call2', dst=void, fun=strip_fn, arg0=0, arg1=1)
        fb.op('JAlways', offset='end')
        fb.label('do_und')
        fb.op('Mov', dst=ok, src=_try_undeploy_ship(fb, b, cx, 1))
        fb.op('JFalse', cond=ok, offset='end')
        b.call('haxe.ds.ObjectMap.remove', af_map, fb.dyn(1))
        b.call('haxe.ds.ObjectMap.remove', afdt_map, fb.dyn(ae))
        b.call('haxe.ds.ObjectMap.set', afcd_map, fb.dyn(ae), fb.dyn(2))
        _log_ev(fb, b, cx, helpers, 'shipaf', [('f', fb.get(0, 'kind')), ('u', ae), ('act', 'undeploy'), ('why', why)])
        fb.op('JAlways', offset='end')

        # Mobile C_Frigate: detect external undeploy (`afdt` set while `!isDeployed()` -> stamp `shpafcd`),
        # then 1) Wide AA hunting (550u), 2) Demand-gated Airfield deploy, 3) Ground-army escort
        fb.label('mobile')
        afdt_v = b.call('haxe.ds.ObjectMap.get', afdt_map, fb.dyn(ae))
        fb.op('JNull', reg=afdt_v, offset='mob_ok')
        dep_t = fb.reg(f64)
        fb.op('SafeCast', dst=dep_t, src=afdt_v)
        b.call('haxe.ds.ObjectMap.remove', afdt_map, fb.dyn(ae))
        b.call('haxe.ds.ObjectMap.remove', af_map, fb.dyn(1))
        cd_v = b.call('haxe.ds.ObjectMap.get', afcd_map, fb.dyn(ae))
        fb.op('JNull', reg=cd_v, offset='ext_cd')
        cd_t = fb.reg(f64)
        fb.op('SafeCast', dst=cd_t, src=cd_v)
        fb.op('JSGte', a=cd_t, b=dep_t, offset='mob_ok')
        fb.label('ext_cd')
        b.call('haxe.ds.ObjectMap.set', afcd_map, fb.dyn(ae), fb.dyn(2))
        fb.label('mob_ok')
        fb.op('JSLt', a=hp, b=_ratio(fb, b, SHIP_REJOIN), offset='try_af')
        fb.op('JFalse', cond=b.call('ent.Army.hasSupply', 1), offset='aa_sup_ok')
        aa_ms = b.call('ent.Army.get_maxSupply', 1)
        fb.op('JSLte', a=aa_ms, b=zero, offset='aa_sup_ok')
        aa_sr = fb.reg(f64)
        fb.op('SDiv', dst=aa_sr, a=b.call('ent.Army.get_supply', 1), b=aa_ms)
        fb.op('JSLt', a=aa_sr, b=_ratio(fb, b, CFRIG_AA_SUP_MIN), offset='try_af')
        fb.label('aa_sup_ok')
        for cd_m, cd_lbl in ((SHP_FCD_MAP, 'aa_cd1'), ('fled', 'aa_cd2'), ('rsq', 'aa_cd3')):
            _age(fb, b, cx, _global_map(fb, b, cx, cd_m), ae, 2, cd_lbl, dst=age)
            fb.op('JSLt', a=age, b=b.const('f64', CFRIG_AA_FLEE_CD), offset='try_af')
            fb.label(cd_lbl)
        fb.op('Call3', dst=air_t, fun=aa_tgt_fn, arg0=0, arg1=1, arg2=b.const('f64', SHIP_AA_HUNT_R))
        fb.op('JNull', reg=air_t, offset='try_af')
        aire = fb.reg(cx.t('ent.Entity'))
        fb.op('Mov', dst=aire, src=air_t)
        fb.op('JEq', a=b.call('ent.Entity.getFightingTarget', ae), b=aire, offset='end')
        _approaching_attack(fb, b, cx, 1, fb.string('ArmyFight'), aire, 'end')
        _throttle(fb, b, cx, 'shpaa', 1, 4, 'end')
        engage = _do_on(fb, b, cx, ae, 'ArmyFight', aire, 0)
        _if_rejected(fb, b, cx, engage, 'end')
        _log_ev(fb, b, cx, helpers, 'shipab', [('f', fb.get(0, 'kind')), ('u', ae), ('ab', 'AAEscort'), ('act', 'engage')])
        fb.op('JAlways', offset='end')

        fb.label('try_af')
        # Refuse deploy / march-to-deploy during 25s undeploy cooldown (`shpafcd`)
        _age(fb, b, cx, afcd_map, ae, 2, 'afcd_ok', dst=age)
        fb.op('JSLt', a=age, b=b.const('f64', SHIP_AF_UNDEP_CD), offset='escort_army')
        fb.label('afcd_ok')
        fb.op('JSLt', a=hp, b=r_hp, offset='escort_army')
        fb.op('Call3', dst=air_t, fun=air_fn, arg0=0, arg1=ae, arg2=b.const('f64', SHIP_AF_AIR_R))
        fb.op('JNotNull', reg=air_t, offset='escort_army')
        fb.op('JNull', reg=front, offset='escort_army')
        res = b.field(0, 'resources')
        fb.op('JNull', reg=res, offset='escort_army')
        fb.op('JSLt', a=b.call('ent.Resources.get', res, fb.string('Solari')), b=b.const('f64', CFRIG_SOL_FLOOR), offset='escort_army')
        fb.op('Call2', dst=afd, fun=af_fn, arg0=0, arg1=front)
        fb.op('JSLte', a=afd, b=b.const('f64', SHIP_AF_MIN_D), offset='escort_army')
        # Demand gate: require >= 4 ready friendly ground combat units waiting to shuttle from an owned AF/MB
        fb.op('Call2', dst=rdy, fun=shuttle_fn, arg0=0, arg1=front)
        fb.op('JSLt', a=rdy, b=b.const('i32', CFRIG_SHUTTLE_MIN), offset='escort_army')
        dx, dy, dd, ax, ay, da2 = (fb.reg(f64) for _ in range(6))
        fb.op('Call3', dst=ok, fun=p0_fwd_fn, arg0=0, arg1=front, arg2=p0_pt)
        fb.op('JFalse', cond=ok, offset='anc_std')
        fb.op('Mov', dst=ax, src=b.field(p0_pt, 'x'))
        fb.op('Mov', dst=ay, src=b.field(p0_pt, 'y'))
        fb.op('JAlways', offset='anc_safe')
        fb.label('anc_std')
        omb = b.call('ent.Faction.get_mainBase', 0)
        fb.op('JNull', reg=omb, offset='escort_army')
        fb.op('Sub', dst=dx, a=b.field(omb, 'posx'), b=b.field(front, 'posx'))
        fb.op('Sub', dst=dy, a=b.field(omb, 'posy'), b=b.field(front, 'posy'))
        fb.op('Mul', dst=dd, a=dx, b=dx)
        fb.op('Mul', dst=da2, a=dy, b=dy)
        fb.op('Add', dst=dd, a=dd, b=da2)
        fb.op('JSLte', a=dd, b=b.const('f64', 1.0), offset='escort_army')
        fb.op('Mov', dst=dd, src=b.call('hxd.$Math.sqrt', dd))
        fb.op('SDiv', dst=dx, a=dx, b=dd)
        fb.op('SDiv', dst=dy, a=dy, b=dd)
        anc_d = fb.reg(f64)
        fb.op('Mov', dst=anc_d, src=b.const('f64', CFRIG_ANCHOR_D))
        fb.op('JNotEq', a=b.call('ent.Entity.get_owner', front), b=0, offset='anc_d_ok')
        fb.op('Mov', dst=anc_d, src=b.const('f64', CFRIG_STAGE_ANCHOR_D))
        fb.label('anc_d_ok')
        fb.op('Mul', dst=ax, a=dx, b=anc_d)
        fb.op('Add', dst=ax, a=b.field(front, 'posx'), b=ax)
        fb.op('Mul', dst=ay, a=dy, b=anc_d)
        fb.op('Add', dst=ay, a=b.field(front, 'posy'), b=ay)
        fb.label('anc_safe')
        # Anchor safety: refuse if hostile armies within 75u or enemy MainBase within 100u of (ax, ay)
        fb.op('Call4', dst=ok, fun=pt_th_fn, arg0=0, arg1=ax, arg2=ay, arg3=b.const('f64', CFRIG_ANCHOR_THREAT_R))
        fb.op('JTrue', cond=ok, offset='escort_army')
        _dist2(fb, b, 1, ax, ay, da2, dd)
        fb.op('JSGt', a=da2, b=b.const('f64', CFRIG_ANCHOR_ARR * CFRIG_ANCHOR_ARR), offset='move_af')
        fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='end')
        fb.op('Call3', dst=th, fun=helpers['threat'], arg0=0, arg1=ae, arg2=b.const('f64', SHIP_AF_THREAT_R))
        fb.op('JSGt', a=th, b=zero, offset='escort_army')
        emb2 = fb.reg(cx.t('ent.Structure'))
        fb.op('Call3', dst=emb2, fun=emb_fn, arg0=0, arg1=ae, arg2=b.const('f64', CFRIG_ESCORT_MB_R))
        fb.op('JNotNull', reg=emb2, offset='escort_army')
        fb.op('JFalse', cond=b.call('ent.Unit.canDeploy', 1), offset='escort_army')
        fb.op('Mov', dst=ok, src=b.call('ent.Unit.tryDeploy', 1))
        fb.op('JFalse', cond=ok, offset='end')
        b.call('haxe.ds.ObjectMap.set', af_map, fb.dyn(1), fb.dyn(2))
        b.call('haxe.ds.ObjectMap.set', afdt_map, fb.dyn(ae), fb.dyn(2))
        fb.op('Call2', dst=void, fun=strip_fn, arg0=0, arg1=1)
        _log_ev(fb, b, cx, helpers, 'shipaf', [('f', fb.get(0, 'kind')), ('u', ae), ('act', 'deploy'), ('why', 'front')])
        fb.op('JAlways', offset='end')
        fb.label('move_af')
        fb.op('Call3', dst=th, fun=helpers['threat'], arg0=0, arg1=ae, arg2=b.const('f64', SHIP_AF_THREAT_R))
        fb.op('JSGt', a=th, b=zero, offset='end')
        _moving_to_point(fb, b, cx, 1, ax, ay, CFRIG_ANCHOR_ARR, 'end')
        cmd_lease_held(fb, b, cx, 1, LEASE_WITHDRAW, 'end', new_ids)
        _throttle(fb, b, cx, 'shpafmv', 1, 4, 'end')
        _move_to(fb, b, cx, 1, ax, ay, 0)
        fb.op('JAlways', offset='end')

        # Main Army Escort / Loiter: follow Corrino's largest friendly ground combat cluster (>= 2 units, safe from enemy MB)
        fb.label('escort_army')
        cl_pt = p0_pt
        fb.op('Call2', dst=gs, fun=cluster_fn, arg0=0, arg1=cl_pt)
        fb.op('JSLt', a=gs, b=b.const('i32', 2), offset='end')
        cx_r, cy_r = b.field(cl_pt, 'x'), b.field(cl_pt, 'y')
        ed2, etmp = fb.reg(f64), fb.reg(f64)
        _dist2(fb, b, 1, cx_r, cy_r, ed2, etmp)
        fb.op('JSLte', a=ed2, b=b.const('f64', CFRIG_ESCORT_HOLD_R * CFRIG_ESCORT_HOLD_R), offset='end')
        fb.op('Call4', dst=ok, fun=pt_emb_fn, arg0=0, arg1=cx_r, arg2=cy_r, arg3=b.const('f64', CFRIG_ESCORT_MB_R))
        fb.op('JTrue', cond=ok, offset='end')
        _moving_to_point(fb, b, cx, 1, cx_r, cy_r, CFRIG_ANCHOR_ARR, 'end')
        cmd_lease_held(fb, b, cx, 1, LEASE_WITHDRAW, 'end', new_ids)
        _throttle(fb, b, cx, 'shpesc', 1, CFRIG_ESCORT_CD, 'end')
        _move_to(fb, b, cx, 1, cx_r, cy_r, 0, rejected='end')
        _log_ev(fb, b, cx, helpers, 'shipab', [('f', fb.get(0, 'kind')), ('u', ae), ('ab', 'AAEscort'), ('act', 'escort')])
        fb.label('end')
        fb.end_try(guard)
        fb.op('Ret', ret=void)
        return fb.build()

    return _cached_fn(cx, '_ship_corrino_frig', new_ids, _build)
