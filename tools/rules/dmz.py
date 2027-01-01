"""DMZ: the border with a neighbour is taken, not burnt (AI-POLICY §5d).

Border region of E (for us): a region (zone) E owns that neighbours a region we own (territory: village-less regions
count); border village: a village of E (not a main base, not within DMZ_BASE_R of E's active main base: E's home) in such
a region. aimod_dmz(mil, dt), tick chain every DMZ_T
s per faction: for every other faction E, the count of its border regions is cached (map `dmz` faction -> ObjectMap
E -> count; read by aimod_dmzv inside vanilla's scoring, and by strat_levers' getTargetStatus wrapper, which lists
such an at-war E for vanilla's Annex / Liberate scans despite desiredStatus 0).

War with E and E holds >= DMZ_WAR 2 border regions (the DMZ is on): those villages are capture targets, never
pillaged. A pillage leaves the village Devastated for 20 days and doubles our own Annex cost there (trait Pillaged);
an Annex takes it, a Liberate leaves it neutral and untargetable for 20 days (Just Freed), a buffer nobody can take,
annexable by us after. aimod_dmzv(fac, v) = v is such a village. Readers:
- siege.build_scoring: vanilla's Pillage list drops them; its Annex / Liberate scores x DMZ_W;
- raid: liberates them when Liberate is available and affordable (unaffordable: waits; not available: left alone,
  unless pressed for pillage);
- strat (press): they rank first (distance x DMZ_PREF); pillage mode becomes a raid Liberate.

Peace / truce with E (not allied): two border villages are tolerable (user). E holding >= DMZ_PEACE 3, or 2 while
capturing a third (an at-war-less siege by E on a neutral village in a region next to ours), PROPOSES breaking the truce
(rules/pairs.py PK_DMZ; not while we defend (aimod_defend), not against a base-kill partner or the pair decision's own partner stance (`aimod_pstance`, which it would only drop), not against a stronger side:
our army power >= DMZ_B x E's; Fremen DMZ_B_FREMEN: no Standing to lose, treason is nearly free for them, so they also
accept a slightly stronger E). This pass only observes and proposes: `aimod_pdec` makes the declaration (vanilla's own
declareWar: Influence cost, refused in the peace-offer grace period, with our units in E's land, ...; no treason) after
checkDeclareWar, its wake records and every other proposal for the pair, and logs `pdec`. Then the contest hunt and the
press act as at war. Observation per pair (maps `dmzn` border villages, `dmzc` neutral ones E is capturing, `dmze`
enclave villages, `dmzo` read at) is what the decision row reads. Logs `dmz` act=on (DMZ active, once per DMZ_LOG s
per pair).
Enclave (aimod_encl, user): E's village (not E's home) whose region borders >= ENCL_N of ours: a DMZ village at war
whatever E's border count, pressable against a stronger E (strat), and one breaks a truce like DMZ_PEACE.
Fails safe: in a trap."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.bkstate import CAMP_BASE, PHASE, SEEN
from rules.earlybully import emit_bully_tgt
from rules.factions.hooks import emit_dmz_truce_breaker
from rules.pairs import _pair_map, propose, PK_DMZ, PK_GUARD, ST_PARTNER  # noqa: F401  (strat reads _pair_map from here)
from rules.stratframe import emit_is_vtarget

DMZ_OBS_FRESH = DMZ_T * 6  # s (30s): DMZ observation freshness window shared with peace.py
DMZ_VIABLE_N = 2           # healthy combat armies within FRONT_R of target village for a viable border action
DMZ_BCAMP_HOLD = 120.0     # s: active/recently-paused Phase >= 1 base-kill campaign suppresses distracting DMZ wars


def _borders(fb, b, cx, z, fac, yes):
    """Jump to `yes` when a neighbour region of zone z is owned by fac; fall through otherwise."""
    no, lo = _uid('bdn'), _uid('bdl')
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset=no)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(lo)
    fb.op('JSGte', a=k, b=b.field(nb, 'length'), offset=no)
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', nb, k), 'ent.Zone')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=nz, offset=lo)
    fb.op('JEq', a=b.field(nz, 'owner'), b=fac, offset=yes)
    fb.op('JAlways', offset=lo)
    fb.label(no)


def _near_base(fb, b, cx, e, v, yes):
    """Jump to `yes` when village v stands within DMZ_BASE_R of an active main base of faction e."""
    no, lo = _uid('nbn'), _uid('nbl')
    mbs = b.field(e, 'mainBases')
    fb.op('JNull', reg=mbs, offset=no)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(lo)
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset=no)
    mb = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=mb, offset=lo)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset=lo)
    ve, me = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ve, src=v)
    fb.op('Mov', dst=me, src=mb)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', ve, me), b=b.const('f64', DMZ_BASE_R), offset=yes)
    fb.op('JAlways', offset=lo)
    fb.label(no)


def _enclave(fb, b, cx, z, fac, yes):
    """Jump to `yes` when at least ENCL_N neighbour regions of zone z are owned by fac (a village there sits between
    our regions: an enclave); fall through otherwise."""
    no, lo = _uid('enn'), _uid('enl')
    nb = b.field(z, 'neighbors')
    fb.op('JNull', reg=nb, offset=no)
    k, c = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    fb.op('Mov', dst=c, src=b.const('i32', 0))
    b.loop_head(lo)
    fb.op('JSGte', a=k, b=b.field(nb, 'length'), offset=no)
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', nb, k), 'ent.Zone')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=nz, offset=lo)
    fb.op('JNotEq', a=b.field(nz, 'owner'), b=fac, offset=lo)
    fb.op('Incr', dst=c)
    fb.op('JSGte', a=c, b=b.const('i32', ENCL_N), offset=yes)
    fb.op('JAlways', offset=lo)
    fb.label(no)


def build_encl(cx):
    """aimod_encl(fac, v) -> v is an enclave village of another faction E: not a main base, not within DMZ_BASE_R of
    E's active main base, and its region borders >= ENCL_N regions of fac (user: Harkonnen's Wal-po sat between
    Atreides' Tuodalus and Aynnit; the side that surrounds it should take it, liberate or annex)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    e = b.call('ent.Entity.get_owner', 1)
    fb.op('JNull', reg=e, offset='end')
    fb.op('JEq', a=e, b=0, offset='end')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', 1), offset='end')
    _near_base(fb, b, cx, e, 1, 'end')
    z = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=z, offset='end')
    _enclave(fb, b, cx, z, 0, 'yes')
    fb.op('JAlways', offset='end')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_dmzin(cx):
    """aimod_dmzin(fac, v) -> v sits inside our side: an enclave (ENCL_N of its neighbour regions ours), or it lies
    between our active main base B and one of our villages W (d(B, v) < d(B, W) and d(B, v) + d(v, W) <= DMZ_BETWEEN_K
    x d(B, W): it cuts into our land). Such a DMZ village is annexed; any other is liberated (user: the DMZ leans to
    liberation, a neutral buffer, not to capture)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    z = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=z, offset='end')
    _enclave(fb, b, cx, z, 0, 'yes')
    ve, me, we = (fb.reg(cx.t('ent.Entity')) for _ in range(3))
    fb.op('Mov', dst=ve, src=1)
    dbv, dbw, dvw, q = (fb.reg(cx.t('f64')) for _ in range(4))
    mbs = b.field(0, 'mainBases')
    fb.op('JNull', reg=mbs, offset='end')
    vl = b.field(_state(fb, b, cx), 'villages')
    fb.op('JNull', reg=vl, offset='end')
    k, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('mb')
    fb.op('JSGte', a=k, b=b.field(mbs, 'length'), offset='end')
    mb = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=mb, offset='mb')
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', mb), offset='mb')
    fb.op('Mov', dst=me, src=mb)
    fb.op('Mov', dst=dbv, src=b.call('ent.Entity.getDistTo', me, ve))
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head('w')
    fb.op('JSGte', a=j, b=b.field(vl, 'length'), offset='mb')
    w = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=w, offset='w')
    fb.op('Mov', dst=we, src=w)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', we), b=0, offset='w')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', w), offset='w')
    fb.op('Mov', dst=dbw, src=b.call('ent.Entity.getDistTo', me, we))
    fb.op('JSGte', a=dbv, b=dbw, offset='w')
    fb.op('Mov', dst=dvw, src=b.call('ent.Entity.getDistTo', ve, we))
    fb.op('Add', dst=q, a=dbv, b=dvw)
    fb.op('Mul', dst=dbw, a=dbw, b=_ratio(fb, b, DMZ_BETWEEN_K))
    fb.op('JSLte', a=q, b=dbw, offset='yes')
    fb.op('JAlways', offset='w')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def build_dmzv(cx):
    """aimod_dmzv(fac, v) -> v is a border village of an at-war E holding >= DMZ_WAR border regions (cached count)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    e = b.call('ent.Entity.get_owner', 1)
    fb.op('JNull', reg=e, offset='end')
    fb.op('JEq', a=e, b=0, offset='end')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', 1), offset='end')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 0, e), offset='end')
    # an enclave (ENCL_N of its neighbour regions ours, not E's home) is a DMZ village whatever E's border count
    _near_base(fb, b, cx, e, 1, 'end')
    # base-kill plan (rules/bkill.py, level >= 1): every village of V_TGT or V_TGT2 outside its home is a DMZ village:
    # liberated first, never pillaged (user: Smugglers pillaged the clear leader Fremen; liberating cuts its hegemony)
    emit_is_vtarget(fb, b, cx, 0, e, yes='yes')
    z0 = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=z0, offset='end')
    _enclave(fb, b, cx, z0, 0, 'yes')
    cv = b.call('haxe.ds.ObjectMap.get', _pair_map(fb, b, cx, 'dmz', 0), fb.dyn(e))
    fb.op('JNull', reg=cv, offset='end')
    n = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=n, src=cv)
    fb.op('JSLt', a=n, b=b.const('i32', DMZ_WAR), offset='end')
    z = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=z, offset='end')
    _borders(fb, b, cx, z, 0, 'bord')
    fb.op('JAlways', offset='end')
    fb.label('bord')
    # a village under E's main base (DMZ_BASE_R) is E's home, not a border to take: its defense is the base's
    # (Fremen kept picking Atreides' Tsimron, 118 from Arrakeen: 8 armies lost, no other Annex for 5 min, user)
    _near_base(fb, b, cx, e, 1, 'end')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def _stance_partner(fb, b, cx, stance, fac, e, yes):
    """Jump to `yes` when the pair decision (rules/pairs.py `aimod_pstance`) reads e as our coalition partner: it never
    declares a war on one, so a proposal it would only drop (logged as a `pdec` wait, every pass) is not made."""
    s = fb.reg(cx.t('i32'))
    fb.op('Call2', dst=s, fun=stance, arg0=fac, arg1=e)
    fb.op('JEq', a=s, b=b.const('i32', ST_PARTNER), offset=yes)


def build_dmz(cx, helpers, fpow, defend, stance):
    """aimod_dmz(mil, dt) (see module doc)."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    state = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(state, 'time'))
    _tick(fb, b, cx, t, DMZ_T, 'end')
    cache = _pair_map(fb, b, cx, 'dmz', fac)
    obs_n, obs_c, obs_e, obs_t, obs_v = (_pair_map(fb, b, cx, nm, fac) for nm in ('dmzn', 'dmzc', 'dmze', 'dmzo', 'dmzvia'))
    logm = _pair_map(fb, b, cx, 'dmzl', fac)
    spost = _global_map(fb, b, cx, 'spost')
    facs = b.cast(fb.get(state, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=facs, offset='end')
    villages = b.field(state, 'villages')
    fb.op('JNull', reg=villages, offset='end')
    vn = b.field(villages, 'length')
    fremen = fb.reg(cx.t('bool'))
    emit_dmz_truce_breaker(fb, b, cx, fac, fremen)
    bltg = emit_bully_tgt(fb, b, cx, fac)
    k, i, n, cap, nz, zi_, enc, j, vcnt, via, wcnt, sc, best_sc = (fb.reg(cx.t('i32')) for _ in range(13))
    mp, ep, q, best_ep = (fb.reg(cx.t('f64')) for _ in range(4))
    dv = fb.reg(cx.t('ent.Structure'))   # target border/capture village (pdec's `afford` gate)
    dve = fb.reg(cx.t('ent.Structure'))  # enclave village (preferred over non-enclave border villages when enc > 0)
    dve_e, ae = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    best_e = fb.reg(cx.t('ent.Faction'))
    best_v = fb.reg(cx.t('ent.Structure'))
    fb.op('Null', dst=best_e)
    fb.op('Null', dst=best_v)
    fb.op('Mov', dst=wcnt, src=b.const('i32', 0))
    fb.op('Mov', dst=best_sc, src=b.const('i32', 0))
    fb.op('Mov', dst=best_ep, src=b.const('f64', 0))
    fb.op('Call2', dst=mp, fun=fpow, arg0=fac, arg1=fac)
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('f')
    fb.op('JSGte', a=k, b=b.field(facs, 'length'), offset='fdone')
    e = b.cast(b.call('hl.types.ArrayObj.getDyn', facs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=e, offset='f')
    fb.op('JEq', a=e, b=fac, offset='f')
    # E's border villages; neutral border villages E is capturing
    fb.op('Mov', dst=n, src=b.const('i32', 0))
    fb.op('Mov', dst=cap, src=b.const('i32', 0))
    fb.op('Mov', dst=enc, src=b.const('i32', 0))
    fb.op('Null', dst=dv)
    fb.op('Null', dst=dve)
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('v')
    fb.op('JSGte', a=i, b=vn, offset='vdone')
    v = b.cast(b.call('hl.types.ArrayObj.getDyn', villages, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=v, offset='v')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', v), offset='v')
    vz = b.call('ent.Entity.get_zone', v)
    fb.op('JNull', reg=vz, offset='v')
    vo = b.call('ent.Entity.get_owner', v)
    fb.op('JEq', a=vo, b=e, offset='own')
    fb.op('JNotNull', reg=vo, offset='v')
    # neutral: E besieging it (a capture)
    vsg = b.field(v, 'siege')
    fb.op('JNull', reg=vsg, offset='v')
    fb.op('JNotEq', a=b.field(vsg, 'besiegingFaction'), b=e, offset='v')
    _borders(fb, b, cx, vz, fac, 'capy')
    fb.op('JAlways', offset='v')
    fb.label('capy')
    fb.op('Mov', dst=dv, src=v)
    fb.op('Incr', dst=cap)
    fb.op('JAlways', offset='v')
    fb.label('own')
    _borders(fb, b, cx, vz, fac, 'owny')
    fb.op('JAlways', offset='v')
    fb.label('owny')
    _near_base(fb, b, cx, e, v, 'v')  # E's home villages don't count as border villages (dmzv likewise)
    fb.op('Mov', dst=dv, src=v)
    fb.op('Incr', dst=n)
    _enclave(fb, b, cx, vz, fac, 'ency')
    fb.op('JAlways', offset='v')
    fb.label('ency')
    fb.op('Mov', dst=dv, src=v)
    fb.op('Mov', dst=dve, src=v)
    fb.op('Incr', dst=enc)
    fb.op('JAlways', offset='v')
    fb.label('vdone')
    fb.op('JNull', reg=dve, offset='nodve')
    fb.op('Mov', dst=dv, src=dve)
    fb.label('nodve')
    # E's regions next to ours (territory: village-less regions too); the cache holds this count
    fb.op('Mov', dst=nz, src=b.const('i32', 0))
    ezs = b.cast(fb.get(e, 'zones', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ezs, offset='zdone')
    fb.op('Mov', dst=zi_, src=b.const('i32', 0))
    b.loop_head('z')
    fb.op('JSGte', a=zi_, b=b.field(ezs, 'length'), offset='zdone')
    ez = b.cast(b.call('hl.types.ArrayObj.getDyn', ezs, zi_), 'ent.Zone')
    fb.op('Incr', dst=zi_)
    fb.op('JNull', reg=ez, offset='z')
    _borders(fb, b, cx, ez, fac, 'zy')
    fb.op('JAlways', offset='z')
    fb.label('zy')
    fb.op('Incr', dst=nz)
    fb.op('JAlways', offset='z')
    fb.label('zdone')
    b.call('haxe.ds.ObjectMap.set', cache, fb.dyn(e), fb.dyn(nz))
    # the observation record of the pair (read by the pair decision's row, rules/pairs.py): E's border villages, the
    # neutral ones it is capturing, its enclave villages, when this was read
    b.call('haxe.ds.ObjectMap.set', obs_n, fb.dyn(e), fb.dyn(n))
    b.call('haxe.ds.ObjectMap.set', obs_c, fb.dyn(e), fb.dyn(cap))
    b.call('haxe.ds.ObjectMap.set', obs_e, fb.dyn(e), fb.dyn(enc))
    b.call('haxe.ds.ObjectMap.set', obs_t, fb.dyn(e), fb.dyn(t))
    # Shared border-action viability (PLAN-CONSISTENCY §1D): fresh target village, not in RECOVER posture,
    # living power >= RALLY_MIN_H, and >= DMZ_VIABLE_N healthy combat armies within FRONT_R of `dv`.
    # Published for both war and peace pairs so peace.py and dmz.py judge feasibility on the same facts.
    fb.op('Mov', dst=via, src=b.const('i32', 0))
    fb.op('JSGte', a=n, b=b.const('i32', DMZ_PEACE), offset='vchk')
    fb.op('JSGt', a=enc, b=b.const('i32', 0), offset='vchk')
    fb.op('JNotEq', a=e, b=bltg, offset='vchk_nb')
    fb.op('JSGte', a=n, b=b.const('i32', 1), offset='vchk')
    fb.label('vchk_nb')
    fb.op('JSLt', a=n, b=b.const('i32', DMZ_PEACE - 1), offset='vset')
    fb.op('JSLte', a=cap, b=b.const('i32', 0), offset='vset')
    fb.label('vchk')
    fb.op('JNull', reg=dv, offset='vset')
    fb.op('JSLt', a=mp, b=b.const('f64', RALLY_MIN_H), offset='vset')
    spv = b.call('haxe.ds.ObjectMap.get', spost, fb.dyn(fac))
    fb.op('JNull', reg=spv, offset='vnrec')
    spi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=spi, src=spv)
    fb.op('JEq', a=spi, b=b.const('i32', RECOVER_POST), offset='vset')
    fb.label('vnrec')
    fb.op('Mov', dst=dve_e, src=dv)
    fb.op('Mov', dst=vcnt, src=b.const('i32', 0))
    marr, malen = _my_armies(fb, b, fac, 'vset')
    ma = _army_loop(fb, b, marr, malen, j, 'dva', 'vset')
    fb.op('JNotNull', reg=b.field(ma, 'harvestComponent'), offset='dva')
    fb.op('Mov', dst=ae, src=ma)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ae), b=_ratio(fb, b, RAID_LIFE), offset='dva')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ae, dve_e), b=b.const('f64', FRONT_R), offset='dva')
    fb.op('Incr', dst=vcnt)
    fb.op('JSLt', a=vcnt, b=b.const('i32', DMZ_VIABLE_N), offset='dva')
    fb.op('Mov', dst=via, src=b.const('i32', 1))
    fb.label('vset')
    b.call('haxe.ds.ObjectMap.set', obs_v, fb.dyn(e), fb.dyn(via))
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', state, fac, e), offset='war')
    # peace / truce: require fresh DMZ evidence AND a viable border action (`via == 1`) before proposing PK_DMZ
    fb.op('JSLte', a=via, b=b.const('i32', 0), offset='f')
    # never against a base-kill partner (the plan's truce outranks the border rule: Smugglers declared war on
    # Harkonnen over 2 border villages mid-campaign, match 2026-10-24 16:05); the pair stance reads the partner from
    # public war status only (it also holds a pact we offered)
    _stance_partner(fb, b, cx, stance, fac, e, 'f')
    if 'pivot_state' in helpers:
        dpiv = fb.reg(cx.t('i32'))
        fb.op('Call2', dst=dpiv, fun=helpers['pivot_state'], arg0=fac, arg1=e)
        fb.op('JEq', a=dpiv, b=b.const('i32', 1), offset='f')
    dfs = fb.reg(cx.t('ent.Structure'))
    fb.op('Call1', dst=dfs, fun=defend, arg0=fac)
    fb.op('JNotNull', reg=dfs, offset='f')
    fb.op('Call2', dst=ep, fun=fpow, arg0=e, arg1=fac)
    fb.op('Mov', dst=q, src=_ratio(fb, b, DMZ_B))
    fb.op('JFalse', cond=fremen, offset='bq_blt')
    fb.op('Mov', dst=q, src=_ratio(fb, b, DMZ_B_FREMEN))
    fb.op('JAlways', offset='bq')
    fb.label('bq_blt')
    fb.op('JNotEq', a=e, b=bltg, offset='bq')
    fb.op('Mov', dst=q, src=_ratio(fb, b, DMZ_B))
    fb.label('bq')
    if 'coop_ally' in helpers:
        dcoop = fb.reg(cx.t('bool'))
        fb.op('Call2', dst=dcoop, fun=helpers['coop_ally'], arg0=fac, arg1=e)
        fb.op('JFalse', cond=dcoop, offset='ncoop')
        fb.op('Mul', dst=q, a=q, b=_ratio(fb, b, 1.4))
        fb.op('JSGte', a=n, b=b.const('i32', DMZ_PEACE + 2), offset='ncoop')
        fb.op('JSLt', a=enc, b=b.const('i32', 2), offset='f')
        fb.label('ncoop')
    fb.op('Mul', dst=q, a=q, b=ep)
    fb.op('JSLt', a=mp, b=q, offset='f')
    if 'front_budget' in helpers:
        dfc = fb.reg(cx.t('i32'))
        fb.op('Call3', dst=dfc, fun=helpers['front_budget'], arg0=fac, arg1=e, arg2=b.const('i32', 0))
        fb.op('JSLte', a=dfc, b=b.const('i32', 0), offset='f')
    # Defer proposal until after scanning all factions: rank enclaves (100) > earlybully target (+50) > plain border villages, tie-break by weaker rival.
    fb.op('Mul', dst=sc, a=enc, b=b.const('i32', 100))
    fb.op('Add', dst=sc, a=sc, b=n)
    fb.op('JNotEq', a=e, b=bltg, offset='dmz_nb')
    fb.op('Add', dst=sc, a=sc, b=b.const('i32', 50))
    fb.label('dmz_nb')
    fb.op('JNull', reg=best_e, offset='dmz_pick')
    fb.op('JSGt', a=sc, b=best_sc, offset='dmz_pick')
    fb.op('JSLt', a=sc, b=best_sc, offset='f')
    fb.op('JSGte', a=ep, b=best_ep, offset='f')
    fb.label('dmz_pick')
    fb.op('Mov', dst=best_e, src=e)
    fb.op('Mov', dst=best_v, src=dv)
    fb.op('Mov', dst=best_sc, src=sc)
    fb.op('Mov', dst=best_ep, src=ep)
    fb.op('JAlways', offset='f')
    # war: count living at-war rivals (blocks multi-front DMZ declarations), then log DMZ on (once per DMZ_LOG s per pair)
    fb.label('war')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', e), offset='war_nc')
    fb.op('Incr', dst=wcnt)
    fb.label('war_nc')
    fb.op('JSLt', a=nz, b=b.const('i32', DMZ_WAR), offset='f')
    lv = b.call('haxe.ds.ObjectMap.get', logm, fb.dyn(e))
    fb.op('JNull', reg=lv, offset='lg')
    fb.op('SafeCast', dst=q, src=lv)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSLt', a=q, b=b.const('f64', DMZ_LOG), offset='f')
    fb.label('lg')
    b.call('haxe.ds.ObjectMap.set', logm, fb.dyn(e), fb.dyn(t))
    _log_ev(fb, b, cx, helpers, 'dmz', [('f', fb.get(fac, 'kind')), ('act', 'on'), ('vs', fb.get(e, 'kind')),
                                        ('n', nz), ('nv', n), ('cap', cap), ('enc', enc)])
    fb.op('JAlways', offset='f')
    fb.label('fdone')
    # Never open a DMZ war while already at war with any living rival or while an active/recently-paused Phase >= 1
    # base-kill campaign is bound; emit at most ONE PK_DMZ proposal per pass (prevents simultaneous multi-war explosions).
    fb.op('JSGt', a=wcnt, b=b.const('i32', 0), offset='end')
    fb.op('JNull', reg=best_e, offset='end')
    cbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, CAMP_BASE), fb.dyn(fac))
    fb.op('JNull', reg=cbv, offset='dmz_prop')
    cbe = b.cast(cbv, 'ent.Entity')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', cbe), offset='dmz_prop')
    phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, PHASE), fb.dyn(cbe))
    fb.op('JNull', reg=phv, offset='dmz_prop')
    phi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=phi, src=phv)
    fb.op('JSLt', a=phi, b=b.const('i32', 1), offset='dmz_prop')
    _age(fb, b, cx, _global_map(fb, b, cx, SEEN), cbe, t, 'dmz_prop', dst=q)
    fb.op('JSLt', a=q, b=b.const('f64', 0), offset='dmz_prop')
    fb.op('JSLte', a=q, b=b.const('f64', DMZ_BCAMP_HOLD), offset='end')
    fb.label('dmz_prop')
    propose(fb, b, cx, fac, best_e, PK_DMZ, t, village=best_v)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


PG_R = 600        # our armies this close to the village count for the local side
PG_LOCAL = 1.5    # ... and must hold this x the besieger's visible armies within LOCAL of it


def build_pguard(cx, helpers, fpow, defend, pw, stance):
    """aimod_pguard(mil, dt), tick chain every DMZ_T s per faction (user: Harkonnen pillaged Hulsan, Fremen's next
    Annex, three times in 25 min under a truce; a pillage leaves it Devastated, untargetable for 20 days): one of our
    next Annex choices (map `akeep`, rules/raid.py annex-keep, within AKEEP_T) besieged / occupied by E we are not at
    war with PROPOSES breaking the truce (rules/pairs.py PK_GUARD, with the village; `aimod_pdec` declares and logs `pdec`)
    when we are stronger: our army power >= DMZ_B x E's (Fremen DMZ_B_FREMEN) and our armies within PG_R of the village
    >= PG_LOCAL x E's armies we see within LOCAL of it (none seen: no proposal). Not while we defend. The contest hunt
    then stops the siege (it contests an Annex choice however far: rules/hunt.py). Fails safe: in a trap."""
    fb = FB(cx, [cx.t('logic.ai.AIMilitary'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fac = b.field(b.field(0, 'controller'), 'owner')
    fb.op('JNull', reg=fac, offset='end')
    state = _state(fb, b, cx)
    t = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=t, src=b.field(state, 'time'))
    _tick(fb, b, cx, t, DMZ_T, 'end')
    dfs = fb.reg(cx.t('ent.Structure'))
    fb.op('Call1', dst=dfs, fun=defend, arg0=fac)
    fb.op('JNotNull', reg=dfs, offset='end')
    keep = _fac_map(fb, b, cx, 'akeep', fac)
    villages = b.field(state, 'villages')
    fb.op('JNull', reg=villages, offset='end')
    fremen = fb.reg(cx.t('bool'))
    emit_dmz_truce_breaker(fb, b, cx, fac, fremen)
    bltg = emit_bully_tgt(fb, b, cx, fac)
    i, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    q, mp, ep, ml, el, p = (fb.reg(cx.t('f64')) for _ in range(6))
    e = fb.reg(cx.t('ent.Faction'))
    ve = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head('v')
    fb.op('JSGte', a=i, b=b.field(villages, 'length'), offset='end')
    v = b.cast(b.call('hl.types.ArrayObj.getDyn', villages, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=v, offset='v')
    akt = b.call('haxe.ds.ObjectMap.get', keep, fb.dyn(v))
    fb.op('JNull', reg=akt, offset='v')
    fb.op('SafeCast', dst=q, src=akt)
    fb.op('Sub', dst=q, a=t, b=q)
    fb.op('JSGte', a=q, b=b.const('f64', AKEEP_T), offset='v')
    sg = b.field(v, 'siege')
    fb.op('JNull', reg=sg, offset='v')
    fb.op('Mov', dst=e, src=b.field(sg, 'besiegingFaction'))
    fb.op('JNotNull', reg=e, offset='have')
    fb.op('Mov', dst=e, src=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg))
    fb.op('JNull', reg=e, offset='v')
    fb.label('have')
    fb.op('JEq', a=e, b=fac, offset='v')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', state, fac, e), offset='v')
    # stronger overall
    fb.op('Call2', dst=mp, fun=fpow, arg0=fac, arg1=fac)
    fb.op('Call2', dst=ep, fun=fpow, arg0=e, arg1=fac)
    fb.op('Mov', dst=q, src=_ratio(fb, b, DMZ_B))
    fb.op('JFalse', cond=fremen, offset='bq')
    fb.op('Mov', dst=q, src=_ratio(fb, b, DMZ_B_FREMEN))
    fb.label('bq')
    fb.op('Mul', dst=q, a=q, b=ep)
    fb.op('JSLt', a=mp, b=q, offset='v')
    # ... and there: ours within PG_R vs E's we see within LOCAL (none seen: no break)
    fb.op('Mov', dst=ve, src=v)
    fb.op('Mov', dst=el, src=b.const('f64', 0))
    arr, alen = _my_armies(fb, b, e, 'v')
    a = _army_loop(fb, b, arr, alen, j, 'ea', 'ead')
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', a, fac), offset='ea')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a, ve), b=b.const('f64', LOCAL), offset='ea')
    fb.op('Call1', dst=p, fun=pw, arg0=a)
    fb.op('Add', dst=el, a=el, b=p)
    fb.op('JAlways', offset='ea')
    fb.label('ead')
    fb.op('JSLte', a=el, b=b.const('f64', 0), offset='v')
    fb.op('Mov', dst=ml, src=b.const('f64', 0))
    arr2, alen2 = _my_armies(fb, b, fac, 'v')
    a2 = _army_loop(fb, b, arr2, alen2, j, 'ma', 'mad')
    fb.op('JNotNull', reg=b.field(a2, 'harvestComponent'), offset='ma')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', a2, ve), b=b.const('f64', PG_R), offset='ma')
    fb.op('Call1', dst=p, fun=pw, arg0=a2)
    fb.op('Add', dst=ml, a=ml, b=p)
    fb.op('JAlways', offset='ma')
    fb.label('mad')
    fb.op('Mul', dst=q, a=el, b=_ratio(fb, b, PG_LOCAL))
    fb.op('JSLt', a=ml, b=q, offset='v')
    _stance_partner(fb, b, cx, stance, fac, e, 'v')  # never against a base-kill partner
    if 'pivot_state' in helpers:
        ppiv = fb.reg(cx.t('i32'))
        fb.op('Call2', dst=ppiv, fun=helpers['pivot_state'], arg0=fac, arg1=e)
        fb.op('JEq', a=ppiv, b=b.const('i32', 1), offset='v')
    if 'coop_ally' in helpers:
        pcoop = fb.reg(cx.t('bool'))
        fb.op('Call2', dst=pcoop, fun=helpers['coop_ally'], arg0=fac, arg1=e)
        fb.op('JFalse', cond=pcoop, offset='pg_nc')
        fb.op('Mul', dst=q, a=q, b=_ratio(fb, b, 1.4))
        fb.op('JSLt', a=ml, b=q, offset='v')
        fb.label('pg_nc')
    if 'front_budget' in helpers:
        pfc = fb.reg(cx.t('i32'))
        fb.op('Call3', dst=pfc, fun=helpers['front_budget'], arg0=fac, arg1=e, arg2=b.const('i32', 0))
        fb.op('JSLte', a=pfc, b=b.const('i32', 0), offset='v')
    # a PROPOSAL (rules/pairs.py PK_GUARD, with the village): the pair decision checks the engine's legality (peace
    # grace, tribute, resources, units in E's land, shuttle), the wake records and the other proposals for the pair
    propose(fb, b, cx, fac, e, PK_GUARD, t, village=ve)
    fb.op('JAlways', offset='v')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()
