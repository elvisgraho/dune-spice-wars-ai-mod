"""Siege candidate eligibility, score adjustments and supply-failure cooldowns.

Builds the vanilla scoring wrapper and its action-end hook. Annex-specific value
adjustments are emitted by valuation.py after the shared candidate filters.
"""
from rules.common import *  # noqa: F401,F403
from rules.armyclaims import _bk_partner, _bk_target
from rules import bkstate as bks
from rules.annex.valuation import _annex_value
from rules.annex.corrino import emit_bkden_exempt, emit_is_corrino
from rules.annex.pannexreach import emit_pannex_reach
from rules.annex.dropwant import emit_drop_want
from rules.annex.pannexsweep import emit_pannex_sweep
from rules.pannexpolicy import _pannex_holder
from rules.annex.supplyblock import build_supply_block, emit_aend_fresh, emit_base1_reach  # noqa: F401  re-exported (rules/annex/__init__.py)
from rules.goals import _capture_focus
from rules.capcontest import public_slot_uid
from rules.pressmode import PM_ANNEX, PM_LIBERATE


BK_LIB, BK_ANX, BK_PIL = 1.5, 1.3, 0.4  # base-kill plan: the leader's villages by siege kind (liberate > annex > pillage)
# base-kill foothold (user: annex a village near the base first, a foothold to heal at, if there is Authority): a
# level-2 member with Authority >= FOOT_AUTH and no structure within FOOT_R of the leader's base scores the Annex
# candidates FOOT_MIN..FOOT_R from that base x FOOT_W (rules/bkill.py then stages there: our structure nearest the
# base, >= BC_STAGE_MIN 250 from it, is the staging point; our own land heals)
FOOT_MIN, FOOT_R, FOOT_W, FOOT_AUTH = 90, 350, 3.0, 150  # 90-350: outside the base guns (range 80), near enough
                                                        # (user 2026-10-25: Dal-nit, 102 from Tuek, was the foothold)
                                                         # to be the strike point (user: foothold near the base)
# village reach (user: refuse the leader's territory when the base is out of reach): a level-2 member whose land is farther
# than its armies' siege walk (below) from every leader village scores the neutral Annex candidates LV_MIN..walk from one of
# them x LV_W (LV_MIN outside village guns; guesses: LV_MIN, LV_W). The walk is read from the armies, not a fixed number: vanilla's
# siege supply check admits SD_VAN_K x supply / (SUP_U x VSUP_PATH) units off our land (Harkonnen max supply 95-265, Smugglers
# 160-310 in killplan 165117: 233 / 313 at the mean, a fixed 200 fitted neither)
LV_MIN, LV_W = 90, 2.0
# next ring (killplan 173548: Harkonnen's nearest stepping stone, Sand-fir, stood 447 from Atreides' Tab-lab with w 260-330, so
# the steer scored nothing g1880-3450): a neutral candidate in (w, LV_RING x w] from a leader village that stands nearer to it
# than our land does (a step toward it) is scored x LV_W2, below a stone inside w (a guess: LV_RING, LV_W2)
LV_RING, LV_W2 = 2.0, 1.5
TK_BLOCK = 90      # s: ... and after one of its sieges was cancelled before Action because another order took an army


def build_scoring(cx, new_ids, helpers):
    """Target scores: the single tryAction -> $HScoring.structures(structures, faction, k, ...) call (target
    scores for Annex / Liberate / Pillage / ...) -> wrapper:
    - busy block: no target at all for TK_BLOCK after one of its sieges was cancelled before Action because another
      order (a Defense) took one of its armies (map `tkc`, rules/orders.py take-keep);
    - supply memory: a target whose last order of ours died in Waiting of InsufficientSupply (map `aord` order ended
      before Regroup with no units, a `supblk` stamp of the faction since its launch `alaunch`) is dropped until what
      decides the check changed since that launch: the target's distance to our land fell (a nearer own village) or
      the best max supply of our armies rose. No timer: the check is a function of those two (and the route / ride,
      which move with the land), so waiting longer changes nothing (Fremen re-ordered the Annex of Rab-mur, 348 off
      our land with armies of max supply 84, every 300 s, three times, each dead in 1 s; match choamcouncil 233212).
      Snapshot taken at the first scoring pass after the failed launch (maps `sfv` launch time, `sfl` land distance,
      `sfs` best max supply). Logs `space` why supply;
    - untargetable: a structure Entity.canBeAttacked(faction) refuses (Cease Fire and the like) is dropped (`untgt`);
    - lost lately: a target where one of our captures lost half its armies in Action within SX_MEM (rules/tasks.py
      siege memory, map `sxf`) is dropped (`sxblock`);
    - retry: a structure vanilla launched a siege on less than its block ago is dropped (RETRY, doubled up to
      RETRY_MAX per relaunch right after the block ran out: a launch that keeps failing at once backs off). While its order runs vanilla
      doesn't re-pick it, so a re-pick means that order ended at once: fillAttackSteps cancels in Waiting with
      InsufficientSupply (the lowest army supply < AIOrders.estimateSupplyCost of the path) and the gauge, still
      full, re-picked the same village every ~2.5 s (Fremen Pelmah x39). Logs `space` why retry (10 s throttle);
    - stuck: FAIL_N launches on it within FAIL_WIN that created no order while an army of ours that reaches it (aimod_vsupd) was free to go (map
      `afu` blocked-until, set by the launch wrapper) -> dropped for FAIL_BLOCK..FAIL_MAX s, logs `space` why stuck;
    - next Annex choices (map `akeep`, rules/raid.py annex-keep: top RAID_KEEP within AKEEP_T): no Pillage target;
    - DMZ (rules/dmz.py, aimod_dmzv): Pillage drops a DMZ village, its Annex / Liberate score x DMZ_W;
    - bunker preference: a positive score x BUNKER_W when the structure is within COVER_R of one of our structures
      on our land (their turrets cover each other) or within BUNKER_R of our main base.
    Original scores on any error."""
    orig = cx.fn('logic.ai.$HScoring.structures')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, args, ft.ret.value, fun_type=orig.type.value)
    b = B(fb)
    res = fb.reg(ft.ret.value)
    fb.op('CallN', dst=res, fun=orig.findex.value, args=list(range(len(args))))
    guard = fb.try_()
    fb.op('JNull', reg=res, offset='end')
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    n = b.field(0, 'length')
    # launch gap (choamcouncil 011037: Atreides' Zay-dak, cost 18 with Authority 28-79, best `ascore` g1850-2070, no launch row
    # of any kind): every Annex scoring pass is one launch attempt (vanilla's tryAction), so the time since the faction's last one
    # (map `alat`) is the gauge's dead time. Logs `agap` (f, gap s, n candidates, au) when it passed 90 s, per 30 s
    ag_no = _uid('agn')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=ag_no)
    agt = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=agt, src=b.field(_state(fb, b, cx), 'time'))
    agv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'alat'), fb.dyn(1))
    agw = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=agw, src=agt)
    fb.op('JNull', reg=agv, offset='ag_set')
    fb.op('SafeCast', dst=agw, src=agv)
    fb.label('ag_set')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'alat'), fb.dyn(1), fb.dyn(agt))
    fb.op('Sub', dst=agw, a=agt, b=agw)
    fb.op('JSLt', a=agw, b=b.const('f64', 90), offset=ag_no)
    _throttle(fb, b, cx, 'agap', 1, 30, ag_no)
    agn = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=agn, src=n)
    _log_ev(fb, b, cx, helpers, 'agap', [('f', fb.get(1, 'kind')), ('gap', agw), ('n', agn),
                                         ('au', b.call('ent.Faction.getResource', 1, b.const('i32', RES_AUTHORITY)))])
    fb.label(ag_no)
    # per-pass drop counts for the `annempty` row at the end (what emptied the map of an Annexation that ends Invalid)
    dnc, cut, csx, cre, cst, ldrop = (fb.reg(cx.t('i32')) for _ in range(6))
    for r_ in (dnc, cut, csx, cre, cst, ldrop):
        fb.op('Mov', dst=r_, src=b.const('i32', 0))
    # busy block (orders.py take-keep, map `tkc`): one of our sieges lost an army to another order before Action and
    # was cancelled within TK_BLOCK: no target either
    spq = fb.reg(cx.t('f64'))
    for mname, lim in (('tkc', TK_BLOCK),):
        nx = _uid('spm')
        spv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mname), fb.dyn(1))
        fb.op('JNull', reg=spv, offset=nx)
        fb.op('SafeCast', dst=spq, src=spv)
        fb.op('Sub', dst=spq, a=b.field(_state(fb, b, cx), 'time'), b=spq)
        fb.op('JSLte', a=spq, b=b.const('f64', lim), offset='sp_go')
        fb.label(nx)
    fb.op('JAlways', offset='sp_no')
    fb.label('sp_go')
    spi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=spi, src=b.const('i32', 0))
    b.loop_head('sp')
    fb.op('JSGte', a=spi, b=n, offset='end')
    spe = b.call('hl.types.ArrayObj.getDyn', 0, spi)
    fb.op('Incr', dst=spi)
    fb.op('JNull', reg=spe, offset='sp')
    b.call('haxe.ds.ObjectMap.remove', res, spe)
    fb.op('JAlways', offset='sp')
    fb.label('sp_no')
    # base-kill plan (rules/bkill.py, level >= 1, user: partner up against the leader): villages of other at-war
    # owners are no siege targets (neutral ones and the leader's stay). Logs `bkpart` (f, vs, n dropped) per 60 s
    bkn = fb.reg(cx.t('i32'))  # set before the plan test: the `annempty` row reads it on every path
    fb.op('Mov', dst=bkn, src=b.const('i32', 0))
    lvw = fb.reg(cx.t('f64'))  # the walk (preset on every path for bcheck; reused by `spstep` below)
    fb.op('Mov', dst=lvw, src=b.const('f64', 0))
    lvbkt = fb.reg(cx.t('ent.Faction'))  # non-null once `bklv` ran on `bkt`
    fb.op('Null', dst=lvbkt)
    bkt = _bk_target(fb, b, cx, 1, 'bk_d')
    bki = fb.reg(cx.t('i32'))
    bke_ = fb.reg(cx.t('ent.Entity'))
    bks.plan_voluntary(fb, b, cx, 1, 'bk_r1')
    fb.op('JAlways', offset='bk_l')  # voluntary target: keep other at-war owners' villages eligible
    fb.label('bk_r1')
    fb.op('Mov', dst=bki, src=b.const('i32', 0))
    b.loop_head('bk')
    fb.op('JSGte', a=bki, b=n, offset='bk_l')
    fb.op('Mov', dst=bke_, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, bki), 'ent.Entity'))
    fb.op('Incr', dst=bki)
    fb.op('JNull', reg=bke_, offset='bk')
    bko = b.call('ent.Entity.get_owner', bke_)
    fb.op('JNull', reg=bko, offset='bk')
    fb.op('JEq', a=bko, b=bkt, offset='bk')
    fb.op('JEq', a=bko, b=1, offset='bk')
    # a plan partner's village too, at peace or not: vanilla keeps a truce partner's village when it can declare war
    # and its launch declares it (AIOrder completion closure; user 2026-10-24: Smugglers / Harkonnen dropped their
    # coalition peace mid-campaign)
    _bk_partner(fb, b, cx, 1, bko, 'bk_rm')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 1, bko), offset='bk')
    fb.label('bk_rm')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(bke_))
    fb.op('Incr', dst=bkn)
    fb.op('JAlways', offset='bk')
    fb.label('bk_l')
    # the leader's villages: take them, don't burn them (user: Smugglers pillaged the clear leader Fremen; liberating
    # cuts its hegemony and leaves a neutral buffer, annexing near its base stages the kill): Liberate x BK_LIB,
    # Annex x BK_ANX, Pillage x BK_PIL (still possible when it's the only choice)
    bkf = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=bkf, src=_ratio(fb, b, BK_PIL))
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0), offset='bkf_l')
    fb.op('JAlways', offset='bkf_go')
    fb.label('bkf_l')
    fb.op('Mov', dst=bkf, src=_ratio(fb, b, BK_LIB))
    fb.op('JEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Liberate'))), b=b.const('i32', 0), offset='bkf_go')
    fb.op('Mov', dst=bkf, src=_ratio(fb, b, BK_ANX))
    fb.op('JEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='bkf_go')
    fb.op('JAlways', offset='bkf_d')
    fb.label('bkf_go')
    # denial reading (bkstate `denial_need`: our foothold capture is bound by Authority, the base is out of our reach): the
    # leader's village Annexed is the denial we can afford (its Hegemony level drops by the village's 600 at the capture and we gain it:
    # REVERSING "How Hegemony is gained"), so it leads the neutral ones: DEN_LEAD_W instead of BK_ANX
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='bkd_n')
    bks.denial_need(fb, b, cx, 1, 'bkd_n')
    fb.op('Mov', dst=bkf, src=_ratio(fb, b, DEN_LEAD_W))
    fb.label('bkd_n')
    bksc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=bki, src=b.const('i32', 0))
    b.loop_head('bkf')
    fb.op('JSGte', a=bki, b=n, offset='bkf_d')
    fb.op('Mov', dst=bke_, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, bki), 'ent.Entity'))
    fb.op('Incr', dst=bki)
    fb.op('JNull', reg=bke_, offset='bkf')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', bke_), b=bkt, offset='bkf')
    bkv_ = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(bke_))
    fb.op('JNull', reg=bkv_, offset='bkf')
    fb.op('SafeCast', dst=bksc, src=bkv_)
    fb.op('JSLte', a=bksc, b=b.const('f64', 0), offset='bkf')  # a vetoed / negative score stays as it is
    fb.op('Mul', dst=bksc, a=bksc, b=bkf)
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(bke_), fb.dyn(bksc))
    fb.op('JAlways', offset='bkf')
    fb.label('bkf_d')
    # no Pillage of the leader's village (was x BK_PIL: "still possible when it's the only choice"): a Pillage keeps it owned with its
    # Crafts Workshop running (REVERSING "Crafts Workshop reading", 2026-12-17), so it is no denial, and the Devastation blocks the
    # partners' Annex / Liberate for 20 days; Annex / Liberate stay. Logs nothing (counted in `annempty` bp)
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0), offset='bkp_d')
    bks.plan_voluntary(fb, b, cx, 1, 'bkp_r')
    fb.op('JAlways', offset='bkp_d')  # voluntary target: fast Solari pillages stay legal
    fb.label('bkp_r')
    fb.op('Mov', dst=bki, src=b.const('i32', 0))
    b.loop_head('bkp')
    fb.op('JSGte', a=bki, b=n, offset='bkp_d')
    fb.op('Mov', dst=bke_, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, bki), 'ent.Entity'))
    fb.op('Incr', dst=bki)
    fb.op('JNull', reg=bke_, offset='bkp')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', bke_), b=bkt, offset='bkp')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(bke_))
    fb.op('Incr', dst=bkn)
    fb.op('JAlways', offset='bkp')
    fb.label('bkp_d')
    # leader capture contest (killplan 194621: Atreides' Hegemony jumped +1800 at each special-region Annex, Za-iel neutral g2324
    # and Qafwan g2996, +1000 at each tax; Za-iel scored 34 for Smugglers, no member contested it): a neutral Annex candidate
    # that is one of the leader's counted captures (hegfinish.py PUBLIC slots `vhu1p`-`vhu3p` within the published finish, capcontest
    # `public_slot_uid`: members read the public picture only; the leader's next villages by landing time) scores x DEN_CAP_W, so a member Annexes it first (the leader's level then stays below that
    # village's 800 / 1800: REVERSING "How Hegemony is gained"). Annex only. It reorders the member's own Annex picks and
    # spends no Authority the pick would not spend; the denial drop below still removes a dear candidate while the foothold
    # (base attack) is bound by Authority
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='lcc_d')
    lcu = []
    for k in range(3):
        u_ = fb.reg(cx.t('i32'))
        public_slot_uid(fb, b, cx, bkt, k, u_)   # the PUBLIC slot (-1: absent, or landing after the published finish)
        lcu.append(u_)
    lcid = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=bki, src=b.const('i32', 0))
    b.loop_head('lcc')
    fb.op('JSGte', a=bki, b=n, offset='lcc_d')
    fb.op('Mov', dst=bke_, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, bki), 'ent.Entity'))
    fb.op('Incr', dst=bki)
    fb.op('JNull', reg=bke_, offset='lcc')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', bke_), offset='lcc')   # neutral villages only
    fb.op('Mov', dst=lcid, src=b.cast(fb.get(bke_, '__uid'), 'i32'))
    for u_ in lcu:
        fb.op('JEq', a=lcid, b=u_, offset='lcc_h')
    fb.op('JAlways', offset='lcc')
    fb.label('lcc_h')
    lcv = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(bke_))
    fb.op('JNull', reg=lcv, offset='lcc')
    fb.op('SafeCast', dst=bksc, src=lcv)
    fb.op('JSLte', a=bksc, b=b.const('f64', 0), offset='lcc')  # a vetoed / negative score stays as it is
    fb.op('Mul', dst=bksc, a=bksc, b=_ratio(fb, b, DEN_CAP_W))
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(bke_), fb.dyn(bksc))
    fb.op('JAlways', offset='lcc')
    fb.label('lcc_d')
    # foothold (FOOT_*): an Annex candidate near the leader's base while we have no structure there
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='bft_d')
    ftv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkv'), fb.dyn(1))
    fb.op('JNull', reg=ftv, offset='bft_d')
    fti = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=fti, src=ftv)
    fb.op('JSLt', a=fti, b=b.const('i32', 2), offset='bft_d')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', 1, b.const('i32', RES_AUTHORITY)), b=b.const('f64', FOOT_AUTH),
          offset='bft_d')
    ftbe = bks.camp_base(fb, b, cx, 1, bkt, 'bft_d')  # the base our campaign is bound to (not the leader's main base in general)
    fts = b.cast(fb.get(1, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fts, offset='bft_d')
    ftk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ftk, src=b.const('i32', 0))
    fse = fb.reg(cx.t('ent.Entity'))
    b.loop_head('bft_s')
    fb.op('JSGte', a=ftk, b=b.field(fts, 'length'), offset='bft_sd')
    fss = b.cast(b.call('hl.types.ArrayObj.getDyn', fts, ftk), 'ent.Structure')
    fb.op('Incr', dst=ftk)
    fb.op('JNull', reg=fss, offset='bft_s')
    fb.op('Mov', dst=fse, src=fss)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', fse, ftbe), b=b.const('f64', FOOT_R), offset='bft_d')  # have one
    fb.op('JAlways', offset='bft_s')
    fb.label('bft_sd')
    ftn = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ftn, src=b.const('i32', 0))
    ftd = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=bki, src=b.const('i32', 0))
    b.loop_head('bft')
    fb.op('JSGte', a=bki, b=n, offset='bft_l')
    fb.op('Mov', dst=bke_, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, bki), 'ent.Entity'))
    fb.op('Incr', dst=bki)
    fb.op('JNull', reg=bke_, offset='bft')
    fb.op('Mov', dst=ftd, src=b.call('ent.Entity.getDistTo', bke_, ftbe))
    fb.op('JSLt', a=ftd, b=b.const('f64', FOOT_MIN), offset='bft')
    fb.op('JSGt', a=ftd, b=b.const('f64', FOOT_R), offset='bft')
    ftsv = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(bke_))
    fb.op('JNull', reg=ftsv, offset='bft')
    fb.op('SafeCast', dst=bksc, src=ftsv)
    fb.op('JSLte', a=bksc, b=b.const('f64', 0), offset='bft')
    fb.op('Mul', dst=bksc, a=bksc, b=_ratio(fb, b, FOOT_W))
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(bke_), fb.dyn(bksc))
    fb.op('Incr', dst=ftn)
    fb.op('JAlways', offset='bft')
    fb.label('bft_l')
    fb.op('JSLte', a=ftn, b=b.const('i32', 0), offset='bft_d')
    _throttle(fb, b, cx, 'bfoot', 1, 60, 'bft_d')
    _log_ev(fb, b, cx, helpers, 'bfoot', [('f', fb.get(1, 'kind')), ('base', ftbe), ('n', fb.dyn(ftn)),
                                          ('auth', b.call('ent.Faction.getResource', 1, b.const('i32', RES_AUTHORITY)))])
    fb.label('bft_d')
    # village reach (user: when the base is out of reach, take the leader's territory to refuse it): a plan member (level >= 1:
    # level 1 = disrupt, "kill rejected, take villages", the plan that needs it most; the foothold / denial / race reading below stay
    # level 2, they guard the base campaign's Authority and a level-1 plan has none; choamcouncil 233212 level 1 for 783 s, no `bklv`) at war
    # with the leader whose land is farther than its armies' siege walk W from every leader village scores the neutral Annex
    # candidates LV_MIN..W from one of them x LV_W: W = SD_VAN_K x the mean max supply of our armies / (SUP_U x VSUP_PATH), what
    # vanilla's siege supply check admits off our land (killplan 20261217-161849: the leader's villages stood 267-579 from
    # Harkonnen's / Smugglers' land, 0 orders on them in 3400 s). Only what vanilla lists can be scored: Annex candidates lie
    # within 1 (+ ANNEX_ZONES, + FAR_ZONES) zones of our land (`isInSupplyRange`, REVERSING), so a stepping stone farther out is
    # never a candidate (killplan 165117: 83 of 89 rows n 0). A village annexed there brings the others into reach. Reads our
    # armies and land and the leader's villages (public). Logs `bklv` (f, lead, n scored, r nearest leader village from our
    # land, w the walk, nc neutral candidates listed, dm the nearest of them to a leader village)
    lvon = fb.reg(cx.t('i32'))  # 1 once the steer ran: its stepping stones (LV_MIN..w from a leader village) escape the denial drop below
    fb.op('Mov', dst=lvon, src=b.const('i32', 0))
    lvs = fb.reg(cx.t('hl.types.ArrayObj'))  # read by the denial drop's stone test below: preset on every path (bcheck)
    fb.op('Null', dst=lvs)
    lvw2 = fb.reg(cx.t('f64'))  # the next ring's outer edge (LV_RING x the walk)
    fb.op('Mov', dst=lvw2, src=b.const('f64', 0))
    lvr = fb.reg(cx.t('f64'))  # our land's distance to the nearest leader village (the denial drop reads it: preset)
    fb.op('Mov', dst=lvr, src=b.const('f64', 0))
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='lv_d')
    lvl = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkv'), fb.dyn(1))
    fb.op('JNull', reg=lvl, offset='lv_d')
    lvi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=lvi, src=lvl)
    fb.op('JSLt', a=lvi, b=b.const('i32', 1), offset='lv_d')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 1, bkt), offset='lv_d')
    fb.op('Mov', dst=lvs, src=b.call('ent.Faction.getVillages', bkt))
    fb.op('JNull', reg=lvs, offset='lv_d')
    # the walk W: mean max supply of our armies
    lva, lvl_ = _my_armies(fb, b, 1, 'lv_d')
    lvj, lvc = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=lvc, src=b.const('i32', 0))
    fb.op('Mov', dst=lvw, src=b.const('f64', 0))
    lvy = _army_loop(fb, b, lva, lvl_, lvj, 'lv_a', 'lv_ad')
    fb.op('JNotNull', reg=b.field(lvy, 'harvestComponent'), offset='lv_a')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', lvy), b=b.const('f64', 0), offset='lv_a')
    fb.op('Add', dst=lvw, a=lvw, b=b.call('ent.Army.get_maxSupply', lvy))
    fb.op('Incr', dst=lvc)
    fb.op('JAlways', offset='lv_a')
    fb.label('lv_ad')
    fb.op('JSLte', a=lvc, b=b.const('i32', 0), offset='lv_d')
    lvf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=lvf, src=lvc)
    fb.op('SDiv', dst=lvw, a=lvw, b=lvf)
    fb.op('Mul', dst=lvw, a=lvw, b=_ratio(fb, b, SD_VAN_K / (SUP_U * VSUP_PATH)))
    fb.op('JSLte', a=lvw, b=b.const('f64', LV_MIN), offset='lv_d')
    lvk = fb.reg(cx.t('i32'))
    lvx = fb.reg(cx.t('f64'))
    lve = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=lvk, src=b.const('i32', 0))
    fb.op('Mov', dst=lvr, src=b.const('f64', 1 << 30))
    b.loop_head('lv_s')
    fb.op('JSGte', a=lvk, b=b.field(lvs, 'length'), offset='lv_sd')
    fb.op('Mov', dst=lve, src=b.cast(b.call('hl.types.ArrayObj.getDyn', lvs, lvk), 'ent.Entity'))
    fb.op('Incr', dst=lvk)
    fb.op('JNull', reg=lve, offset='lv_s')
    fb.op('Call2', dst=lvx, fun=helpers['land'], arg0=1, arg1=lve)
    fb.op('JSGte', a=lvx, b=lvr, offset='lv_s')
    fb.op('Mov', dst=lvr, src=lvx)
    fb.op('JAlways', offset='lv_s')
    fb.label('lv_sd')
    fb.op('JSLte', a=lvr, b=lvw, offset='lv_d')  # already within the walk of one of them
    fb.op('Mul', dst=lvw2, a=lvw, b=_ratio(fb, b, LV_RING))
    lvn = fb.reg(cx.t('i32'))
    lvm = fb.reg(cx.t('f64'))  # the nearest listed neutral candidate to a leader village
    lvcm = fb.reg(cx.t('f64'))  # this candidate's nearest leader village at or beyond LV_MIN
    lvnc = fb.reg(cx.t('i32'))
    lvcv = fb.reg(cx.t('ent.Entity'))  # the leader village that gives lvcm
    lvh, lvhm = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))  # its Hegemony weight (rules/vheg.py), the largest one boosted (`hw`)
    fb.op('Null', dst=lvcv)
    fb.op('Mov', dst=lvhm, src=b.const('f64', 0))
    fb.op('Mov', dst=lvn, src=b.const('i32', 0))
    fb.op('Mov', dst=lvnc, src=b.const('i32', 0))
    fb.op('Mov', dst=lvm, src=b.const('f64', 1 << 30))
    fb.op('Mov', dst=bki, src=b.const('i32', 0))
    b.loop_head('lv_c')
    fb.op('JSGte', a=bki, b=n, offset='lv_cd')
    fb.op('Mov', dst=bke_, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, bki), 'ent.Entity'))
    fb.op('Incr', dst=bki)
    fb.op('JNull', reg=bke_, offset='lv_c')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', bke_), offset='lv_c')  # neutral only
    lvq = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(bke_))
    fb.op('JNull', reg=lvq, offset='lv_c')
    fb.op('SafeCast', dst=bksc, src=lvq)
    fb.op('JSLte', a=bksc, b=b.const('f64', 0), offset='lv_c')
    fb.op('Incr', dst=lvnc)
    fb.op('Mov', dst=lvk, src=b.const('i32', 0))
    fb.op('Mov', dst=lvcm, src=b.const('f64', 1 << 30))
    b.loop_head('lv_i')
    fb.op('JSGte', a=lvk, b=b.field(lvs, 'length'), offset='lv_ie')
    fb.op('Mov', dst=lve, src=b.cast(b.call('hl.types.ArrayObj.getDyn', lvs, lvk), 'ent.Entity'))
    fb.op('Incr', dst=lvk)
    fb.op('JNull', reg=lve, offset='lv_i')
    fb.op('Mov', dst=lvx, src=b.call('ent.Entity.getDistTo', bke_, lve))
    fb.op('JSGte', a=lvx, b=lvm, offset='lv_m')
    fb.op('Mov', dst=lvm, src=lvx)
    fb.label('lv_m')
    fb.op('JSLt', a=lvx, b=b.const('f64', LV_MIN), offset='lv_i')
    fb.op('JSGte', a=lvx, b=lvcm, offset='lv_i')
    fb.op('Mov', dst=lvcm, src=lvx)
    fb.op('Mov', dst=lvcv, src=lve)
    fb.op('JAlways', offset='lv_i')
    fb.label('lv_ie')
    fb.op('JSGt', a=lvcm, b=lvw2, offset='lv_c')  # beyond the next ring (or none at or beyond LV_MIN)
    fb.op('JSGt', a=lvcm, b=lvw, offset='lv_rg')
    fb.op('Mul', dst=bksc, a=bksc, b=_ratio(fb, b, LV_W))
    fb.op('JAlways', offset='lv_bs')
    fb.label('lv_rg')
    fb.op('JSGte', a=lvcm, b=lvr, offset='lv_c')  # no step toward the village: not a stone
    fb.op('Mul', dst=bksc, a=bksc, b=_ratio(fb, b, LV_W2))
    fb.label('lv_bs')
    # a stone toward a leader village that feeds its Hegemony (special region, working Crafts Workshop) scores higher: the reach
    # steer's first village is the one worth most (HEG_STEER x its weight; the walk / ring tests above are geometry only)
    fb.op('Mov', dst=lvh, src=b.const('f64', 0))
    fb.op('JNull', reg=lvcv, offset='lv_hn')
    fb.op('Call1', dst=lvh, fun=helpers['vheg'], arg0=b.cast(lvcv, 'ent.Structure'))
    fb.op('Mul', dst=lvf, a=lvh, b=_ratio(fb, b, HEG_STEER))
    fb.op('Add', dst=lvf, a=lvf, b=b.const('f64', 1))
    fb.op('Mul', dst=bksc, a=bksc, b=lvf)
    fb.op('JSLte', a=lvh, b=lvhm, offset='lv_hn')
    fb.op('Mov', dst=lvhm, src=lvh)
    fb.label('lv_hn')
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(bke_), fb.dyn(bksc))
    fb.op('Incr', dst=lvn)
    fb.op('JAlways', offset='lv_c')  # one boost per candidate
    fb.label('lv_cd')
    fb.op('Mov', dst=lvon, src=b.const('i32', 1))
    fb.op('Mov', dst=lvbkt, src=bkt)
    _throttle(fb, b, cx, 'bklv', 1, 60, 'lv_d')
    _log_ev(fb, b, cx, helpers, 'bklv', [('f', fb.get(1, 'kind')), ('lead', fb.get(bkt, 'kind')), ('n', fb.dyn(lvn)), ('r', lvr),
                                         ('w', lvw), ('nc', fb.dyn(lvnc)), ('dm', lvm), ('hw', lvhm)])
    fb.label('lv_d')
    # denial reading: the Authority of a faction whose foothold capture it binds is kept for the capture. A neutral Annex
    # candidate dearer than DEN_CHEAP x the capture's cost (it would delay the capture by more than that share) and beyond
    # BUNKER_R of our main base (the bunker keeps its own defense and economy) is no target while the reading is fresh;
    # the leader's villages and the cheap ones stay. Gone with the reading: it lapses when the capture is affordable and
    # picked, taken, or out of reach (cost over the Authority cap, leader finish under DEN_MIN_D). Logs `bkden` (f, need, n)
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='dnv_d')
    bks.plan_voluntary(fb, b, cx, 1, 'dnv_real')
    fb.op('JAlways', offset='dnv_d')  # voluntary target: never suppress neutral Annex expansion to hoard Authority
    fb.label('dnv_real')
    # race reading (killplan 20261217-231522: Harkonnen, level 2 with its own finish 84-129 days against the leader's 36, had its
    # reading lapse at g3790 (au 185, the capture's 309 saved in 20 days, DEN_SAVE_FRAC allowed 18) and paid 123-146 Authority for
    # Gdak (au 190 -> 67): an Annex that only fed its own score, the foothold out of reach for the rest of the match). With no
    # fresh reading a level-2 member at war with the leader holds RACE_REF (a foothold's cost, footx `cm` 241-309) as the need: a
    # neutral Annex above DEN_CHEAP x that stays only when the Authority after paying it still covers RACE_REF (it delays nothing),
    # the same bunker / stone exceptions below. Row `bkden` rd 0
    dnn = fb.reg(cx.t('f64'))
    dnrd = fb.reg(cx.t('i32'))  # 1: a fresh denial reading is the need, 0: the race reference
    fb.op('Mov', dst=dnrd, src=b.const('i32', 0))
    fb.op('Mov', dst=dnn, src=b.const('f64', RACE_REF))  # only until the muster has priced a foothold once
    dnfc = bks.foot_cost(fb, b, cx, 1, 'dnv_fc')  # the member's last real foothold cost (bkcamp/muster.py), not a constant
    fb.op('Mov', dst=dnn, src=dnfc)
    fb.label('dnv_fc')
    dnrn = bks.denial_need(fb, b, cx, 1, 'dnv_nr')
    fb.op('Mov', dst=dnn, src=dnrn)
    fb.op('Mov', dst=dnrd, src=b.const('i32', 1))
    fb.op('JAlways', offset='dnv_go')
    fb.label('dnv_nr')
    # reach reading (bks.FOOT_REACH): the muster found the base in reach with no foothold to buy (`footx` why 3 / 1), so no Authority
    # is kept for one: no drop at all, the stock goes to the leader's villages / own Hegemony captures through the normal scores
    # (killplan 20261218-000633 Fremen: why 3 on 39 rows, RACE_REF 275 dropped 6-11 Annexes per pass, au 72 -> 452 idle)
    bks.foot_reach(fb, b, cx, 1, 'dnv_nrc')
    fb.op('JAlways', offset='dnv_d')
    fb.label('dnv_nrc')
    # no fresh denial reading: the race reference holds only while the muster still has foothold candidates to buy (chain reading, bks.CHAIN).
    # Killplan 20261218-091121 Harkonnen: `footx` tgt none, nc 0 g840-2300 (why 4), yet the last priced cost (150-280) was the need and
    # dropped 5-10 Annexes per pass for 66 days with 195-399 Authority idle. Overturns the stale-cost part of 2d945da / 231522's race
    # reading (the reading lapsed on a slow saving with candidates standing: the chain reading is up there, so that case stays)
    bks.chain_need(fb, b, cx, 1, 'dnv_d')
    dnlv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bkv'), fb.dyn(1))
    fb.op('JNull', reg=dnlv, offset='dnv_d')
    dnli = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=dnli, src=dnlv)
    fb.op('JSLt', a=dnli, b=b.const('i32', 2), offset='dnv_d')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 1, bkt), offset='dnv_d')
    fb.label('dnv_go')
    dnth = fb.reg(cx.t('f64'))
    dnaf = fb.reg(cx.t('f64'))  # Authority we hold above the capture's need: what a stepping stone may cost
    fb.op('Sub', dst=dnaf, a=b.call('ent.Faction.getResource', 1, b.const('i32', RES_AUTHORITY)), b=dnn)
    # an idle foothold (armies / power short, no army at its village yet, bks.FOOT_IDLE): the Authority produced while it waited. The capture
    # needs its cost only when the armies come, and the wait so far is the estimate of the wait left (a guess): an Annex costing no more than
    # the stock above the need plus that production leaves the need back by then, so the foothold is not delayed by it and the Annex stays
    # (+800 Hegemony, ground toward the leader). Killplan 091121 g2370-2975 why 5 pb 51k-420k vs pn 1.1-1.5M; 082449 g2075-3705 why 5 for
    # 1600 s; 100309 Smugglers g810-1680 and Harkonnen g820-1950 (stock under the cost, capture running with no army at its village). Refines
    # e800bce (its repay time counted only from the Authority covering the cost, and stood alone: now the stock above the need adds to it)
    dnip = bks.foot_idle_made(fb, b, cx, 1)
    fb.op('Add', dst=dnip, a=dnip, b=dnaf)
    # the coalition's wait (rules/denwait.py, Built (100)): the go cannot start before the LAST member's foothold is affordable, so a member
    # whose own capture is ready earlier regains what it spends before then: its production over the gap to the latest member's time adds to
    # the allowance. The latest member (`eta` -2) and any member with an unknown wait (`eta` -1: reach / power bound, no reading) get no
    # extension: today's hold. Killplan 100309 Harkonnen saved 77 -> 208 Authority g1167-1534 under the cost-bound hold with no Annex row
    # while its foothold landed within ~30 g of Fremen's, whose reach held the go: the hold bought nothing. Refines e800bce (Built 85) and
    # 17faba5 (Built 95): the allowance there is the stock above the need plus the idle wait's production, the same quantity extended to the
    # wait the coalition really has
    dnwt = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=dnwt, fun=helpers['denwait'], arg0=1, arg1=bkt)
    fb.op('JSLte', a=dnwt, b=b.const('f64', 0), offset='dnv_nw')
    dnwp = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dnwp, src=b.call('ent.Faction.getCachedResNetProd', 1, b.const('i32', RES_AUTHORITY)))
    fb.op('JSLte', a=dnwp, b=b.const('f64', 0), offset='dnv_nw')
    fb.op('Mul', dst=dnwp, a=dnwp, b=dnwt)
    fb.op('SDiv', dst=dnwp, a=dnwp, b=b.const('f64', bks.DAY))
    fb.op('Add', dst=dnip, a=dnip, b=dnwp)
    fb.label('dnv_nw')
    # Cap cheap-bypass threshold at RACE_REF * DEN_CHEAP (96.25) so a 2-step foothold reserve (328..500) never opens a 115..175 Au loophole.
    fb.op('Mul', dst=dnth, a=dnn, b=_ratio(fb, b, DEN_CHEAP))
    fb.op('JSLte', a=dnth, b=b.const('f64', RACE_REF * DEN_CHEAP), offset='dnv_tc')
    fb.op('Mov', dst=dnth, src=b.const('f64', RACE_REF * DEN_CHEAP))
    fb.label('dnv_tc')
    dnmbs = b.field(1, 'mainBases')
    dnmb = b.call('ent.Faction.get_mainBase', 1)
    dncor = emit_is_corrino(fb, b, cx, 1)
    dngdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    dngn = fb.reg(cx.code.types[dngdb.type.value].definition.args[2].value)
    fb.op('Null', dst=dngn)
    dnme, dne = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    dnk, dnbi = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=dnk, src=b.const('i32', 0))
    fb.op('Mov', dst=dnc, src=b.const('i32', 0))
    b.loop_head('dnv')
    fb.op('JSGte', a=dnk, b=n, offset='dnv_l')
    dns = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, dnk), 'ent.Structure')
    fb.op('Incr', dst=dnk)
    fb.op('JNull', reg=dns, offset='dnv')
    fb.op('Mov', dst=dne, src=dns)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', dne), offset='dnv')   # the leader's / another's: stays
    emit_bkden_exempt(fb, b, cx, 1, dne, dnmbs, dnmb, dnme, dnbi, dncor, dngdb, dngn, 'dnv')
    dnco = _annex_cost(fb, b, cx, dns, 1)
    fb.op('JSLte', a=dnco, b=dnth, offset='dnv')
    # an Annex we can pay while still holding the need (the reading's cost or the race reference) delays nothing. Killplan
    # 20261218-000633 Harkonnen sat at the 500 Authority cap g2520-2760 (reading need 215, `footx` why 5, armies short) and every
    # pass dropped 6-8 Annexes that left 285+ above the need: the income past the cap was lost. Extends 2d945da's exception from
    # the race reference (rd 0) to the reading (rd 1); a cost-bound capture (why 4, au under the need) never passes it
    fb.op('JSLte', a=dnco, b=dnip, offset='dnv')   # the stock above the need plus what the idle wait produced: stays
    # a stepping stone of the village reach steer (LV_MIN..w from a leader village) stays only when it does not delay the
    # foothold capture the reading keeps Authority for (muster.py: the foothold near the leader's base, bound by Authority):
    # our Authority after paying it still covers the capture's `need`. Smugglers' foothold came at g3140 with the reading
    # up g1420-2300, so a stone that took that Authority would have held the base attack back (killplan 20261217-173548)
    fb.op('JSLte', a=lvon, b=b.const('i32', 0), offset='dnv_x')
    fb.op('JSGt', a=dnco, b=dnaf, offset='dnv_x')   # the stone would eat the capture's Authority: dropped
    fb.op('Mov', dst=lvk, src=b.const('i32', 0))
    b.loop_head('dnv_s')
    fb.op('JSGte', a=lvk, b=b.field(lvs, 'length'), offset='dnv_x')
    fb.op('Mov', dst=lve, src=b.cast(b.call('hl.types.ArrayObj.getDyn', lvs, lvk), 'ent.Entity'))
    fb.op('Incr', dst=lvk)
    fb.op('JNull', reg=lve, offset='dnv_s')
    fb.op('Mov', dst=lvx, src=b.call('ent.Entity.getDistTo', dne, lve))
    fb.op('JSLt', a=lvx, b=b.const('f64', LV_MIN), offset='dnv_s')
    fb.op('JSLte', a=lvx, b=lvw, offset='dnv')   # in the steer's band: stays
    fb.op('JSGt', a=lvx, b=lvw2, offset='dnv_s')
    fb.op('JSLt', a=lvx, b=lvr, offset='dnv')   # the next ring, a step toward the village: stays
    fb.op('JAlways', offset='dnv_s')
    fb.label('dnv_x')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(dne))
    fb.op('Incr', dst=dnc)
    fb.op('JAlways', offset='dnv')
    fb.label('dnv_l')
    fb.op('JSLte', a=dnc, b=b.const('i32', 0), offset='dnv_d')
    _throttle(fb, b, cx, 'bkden', 1, 60, 'dnv_d')
    _log_ev(fb, b, cx, helpers, 'bkden', [('f', fb.get(1, 'kind')), ('need', dnn), ('n', fb.dyn(dnc)), ('rd', fb.dyn(dnrd)), ('ip', dnip), ('eta', dnwt)])
    fb.label('dnv_d')
    fb.op('JSLte', a=bkn, b=b.const('i32', 0), offset='bk_d')
    _throttle(fb, b, cx, 'bkpart', 1, 60, 'bk_d')
    _log_ev(fb, b, cx, helpers, 'bkpart', [('f', fb.get(1, 'kind')), ('vs', fb.get(bkt, 'kind')), ('n', fb.dyn(bkn))])
    fb.label('bk_d')
    # Stage 2 (`spstep`): if strat recorded a fresh supply-blocked enemy village `{v, t}`, reuse the LV_MIN..lvw
    # stepping-stone boost for neutral Annexes that strictly shorten distance toward `v` (zero army reservation).
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='sps_d')
    spst = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spstep'), fb.dyn(1))
    fb.op('JNull', reg=spst, offset='sps_d')
    fb.op('JFalse', cond=b.is_a(spst, b.class_of('haxe.ds.ObjectMap')), offset='sps_r')
    fb.op('Mov', dst=spst, src=b.call('haxe.ds.ObjectMap.get', b.cast(spst, 'haxe.ds.ObjectMap'), fb.dyn(1)))
    fb.op('JNull', reg=spst, offset='sps_d')
    fb.label('sps_r')
    spv_e = b.as_a(fb.get(spst, 'v'), 'ent.Entity', 'sps_d')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', spv_e), offset='sps_d')
    spt_d = fb.get(spst, 't')
    fb.op('JNull', reg=spt_d, offset='sps_d')
    spt_f = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=spt_f, src=spt_d)
    fb.op('Sub', dst=spt_f, a=b.field(_state(fb, b, cx), 'time'), b=spt_f)
    fb.op('JSGt', a=spt_f, b=b.const('f64', START * 2), offset='sps_d')
    spvo = b.call('ent.Entity.get_owner', spv_e)
    fb.op('JNull', reg=spvo, offset='sps_d')
    fb.op('JEq', a=spvo, b=1, offset='sps_d')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', _state(fb, b, cx), 1, spvo), offset='sps_d')
    fb.op('JEq', a=spvo, b=lvbkt, offset='sps_d')  # `bklv` already boosted stepping stones toward `bkt`'s villages
    fb.op('JSGt', a=lvw, b=b.const('f64', LV_MIN), offset='sps_wok')
    spa_, spl_ = _my_armies(fb, b, 1, 'sps_d')
    spj, spc = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=spc, src=b.const('i32', 0))
    fb.op('Mov', dst=lvw, src=b.const('f64', 0))
    spy = _army_loop(fb, b, spa_, spl_, spj, 'sps_a', 'sps_ad')
    fb.op('JNotNull', reg=b.field(spy, 'harvestComponent'), offset='sps_a')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', spy), b=b.const('f64', 0), offset='sps_a')
    fb.op('Add', dst=lvw, a=lvw, b=b.call('ent.Army.get_maxSupply', spy))
    fb.op('Incr', dst=spc)
    fb.op('JAlways', offset='sps_a')
    fb.label('sps_ad')
    fb.op('JSLte', a=spc, b=b.const('i32', 0), offset='sps_d')
    spf_ = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=spf_, src=spc)
    fb.op('SDiv', dst=lvw, a=lvw, b=spf_)
    fb.op('Mul', dst=lvw, a=lvw, b=_ratio(fb, b, SD_VAN_K / (SUP_U * VSUP_PATH)))
    fb.op('JSLte', a=lvw, b=b.const('f64', LV_MIN), offset='sps_d')
    fb.label('sps_wok')
    spsd, spd, spsc, spw2 = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Call2', dst=spsd, fun=helpers['land'], arg0=1, arg1=spv_e)
    fb.op('JSLte', a=spsd, b=lvw, offset='sps_d')
    fb.op('Mul', dst=spw2, a=lvw, b=_ratio(fb, b, LV_RING))
    spci = fb.reg(cx.t('i32'))
    spce = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=spci, src=b.const('i32', 0))
    b.loop_head('sps_c')
    fb.op('JSGte', a=spci, b=n, offset='sps_d')
    fb.op('Mov', dst=spce, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, spci), 'ent.Entity'))
    fb.op('Incr', dst=spci)
    fb.op('JNull', reg=spce, offset='sps_c')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', spce), offset='sps_c')
    spv_sc = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(spce))
    fb.op('JNull', reg=spv_sc, offset='sps_c')
    fb.op('SafeCast', dst=spsc, src=spv_sc)
    fb.op('JSLte', a=spsc, b=b.const('f64', 0), offset='sps_c')
    fb.op('Mov', dst=spd, src=b.call('ent.Entity.getDistTo', spce, spv_e))
    fb.op('JSLt', a=spd, b=b.const('f64', LV_MIN), offset='sps_c')
    fb.op('JSGte', a=spd, b=spsd, offset='sps_c')
    fb.op('JSGt', a=spd, b=spw2, offset='sps_c')
    fb.op('JSGt', a=spd, b=lvw, offset='sps_rg')
    fb.op('Mul', dst=spsc, a=spsc, b=_ratio(fb, b, LV_W))
    fb.op('JAlways', offset='sps_set')
    fb.label('sps_rg')
    fb.op('Mul', dst=spsc, a=spsc, b=_ratio(fb, b, LV_W2))
    fb.label('sps_set')
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(spce), fb.dyn(spsc))
    fb.op('JAlways', offset='sps_c')
    fb.label('sps_d')
    # untargetable (any siege kind): a structure we can't attack now (Entity.canBeAttacked: attributes 626 / 628 / 629,
    # e.g. a Cease Fire) is dropped. Vanilla picked it, the launch pulled armies out of their Resupply / Patrol, and
    # checkOrderTerminations cancelled it 1 s later; then it re-picked it (Fremen Liberate of Smugglers' Ofir / Rab-san
    # 3 x each, Harkonnen's of Arsdak / Lam-dah, match 2026-10-24 00:17). Logs `untgt` (f, s) per structure per 60 s
    ui = fb.reg(cx.t('i32'))
    use = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ui, src=b.const('i32', 0))
    b.loop_head('ut')
    fb.op('JSGte', a=ui, b=n, offset='utd')
    fb.op('Mov', dst=use, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, ui), 'ent.Entity'))
    fb.op('Incr', dst=ui)
    fb.op('JNull', reg=use, offset='ut')
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', use, 1), offset='ut_rm')
    # ... and a structure of a faction we are at Peace / Tribute with: checkOrderTerminations cancels any Military siege
    # order on it (State.areAtPeace) in the first Waiting tick, 0.5 s after launch, whatever the army count (Liberates of
    # Atreides' villages by Smugglers / Harkonnen ~320 s after a treaty, review 2026-12-16)
    uow = b.call('ent.Entity.get_owner', use)
    fb.op('JNull', reg=uow, offset='ut')
    fb.op('JEq', a=uow, b=1, offset='ut')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtPeace', _state(fb, b, cx), 1, uow), offset='ut')
    fb.label('ut_rm')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(use))
    fb.op('Incr', dst=cut)
    _throttle(fb, b, cx, 'untgt', use, 60, 'ut')
    _log_ev(fb, b, cx, helpers, 'untgt', [('f', fb.get(1, 'kind')), ('s', use), ('k', 2)])
    fb.op('JAlways', offset='ut')
    fb.label('utd')
    # supply memory (see the docstring): a target whose last order of ours died in Waiting of InsufficientSupply stays out
    # until its distance to our land fell or the best max supply of our armies rose since that launch. `supf` (build_supply_block)
    # says the faction had an InsufficientSupply end since the launch, `aord` / `alaunch` (the launch gate, rules/siege.py) the order
    mmb = fb.reg(cx.t('f64'))  # the best max supply of our armies
    fb.op('Mov', dst=mmb, src=b.const('f64', 0))
    mma, mml = _my_armies(fb, b, 1, 'mm_ad')
    mmj = fb.reg(cx.t('i32'))
    mmy = _army_loop(fb, b, mma, mml, mmj, 'mm_a', 'mm_ad')
    fb.op('JNotNull', reg=b.field(mmy, 'harvestComponent'), offset='mm_a')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', mmy), b=mmb, offset='mm_a')
    fb.op('Mov', dst=mmb, src=b.call('ent.Army.get_maxSupply', mmy))
    fb.op('JAlways', offset='mm_a')
    fb.label('mm_ad')
    mmsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'supf'), fb.dyn(1))
    fb.op('JNull', reg=mmsv, offset='mmd')  # no InsufficientSupply end for this faction yet
    mmsq, mmal, mmld, mmq = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('SafeCast', dst=mmsq, src=mmsv)
    fb.op('Mov', dst=ui, src=b.const('i32', 0))
    b.loop_head('mm')
    fb.op('JSGte', a=ui, b=n, offset='mme')
    fb.op('Mov', dst=use, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, ui), 'ent.Entity'))
    fb.op('Incr', dst=ui)
    fb.op('JNull', reg=use, offset='mm')
    mmov = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'aord'), fb.dyn(use))
    fb.op('JNull', reg=mmov, offset='mm')
    mmo = b.cast(mmov, 'logic.ai.AIOrder')
    fb.op('JNull', reg=mmo, offset='mm')
    mmos = b.field(mmo, 'orders')
    fb.op('JNull', reg=mmos, offset='mm')
    mmoc = b.field(mmos, 'controller')
    fb.op('JNull', reg=mmoc, offset='mm')
    mmof = b.field(mmoc, 'owner')
    fb.op('JNull', reg=mmof, offset='mm')
    fb.op('JNotEq', a=mmof, b=1, offset='mm')  # another faction's order on this village
    fb.op('JSGte', a=b.field(mmo, 'phase'), b=b.const('i32', REGROUP), offset='mm')  # it lasted
    mmu = b.field(mmo, 'units')
    fb.op('JNull', reg=mmu, offset='mm_w')
    fb.op('JSGt', a=b.field(mmu, 'length'), b=b.const('i32', 0), offset='mm')  # still waiting, alive
    fb.label('mm_w')
    mmlv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'alaunch'), fb.dyn(use))
    fb.op('JNull', reg=mmlv, offset='mm')
    fb.op('SafeCast', dst=mmal, src=mmlv)
    fb.op('JSLt', a=mmsq, b=mmal, offset='mm')  # no InsufficientSupply end since that launch: another cancel
    fb.op('Call2', dst=mmld, fun=helpers['land'], arg0=1, arg1=use)
    mmsn = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sfv'), fb.dyn(use))
    fb.op('JNull', reg=mmsn, offset='mm_new')
    fb.op('SafeCast', dst=mmq, src=mmsn)
    fb.op('JSGt', a=mmal, b=mmq, offset='mm_new')  # a launch after the snapshot: judge it afresh
    mmlq = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sfl'), fb.dyn(use))
    fb.op('JNull', reg=mmlq, offset='mm_new')
    fb.op('SafeCast', dst=mmq, src=mmlq)
    fb.op('JSLt', a=mmld, b=mmq, offset='mm')  # a nearer own village: the trip is shorter, try again
    mmss = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sfs'), fb.dyn(use))
    fb.op('JNull', reg=mmss, offset='mm_new')
    fb.op('SafeCast', dst=mmq, src=mmss)
    fb.op('JSGt', a=mmb, b=mmq, offset='mm')  # stronger armies (more max supply): try again
    fb.op('JAlways', offset='mm_rm')
    fb.label('mm_new')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'sfv'), fb.dyn(use), fb.dyn(mmal))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'sfl'), fb.dyn(use), fb.dyn(mmld))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'sfs'), fb.dyn(use), fb.dyn(mmb))
    fb.label('mm_rm')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(use))
    _throttle(fb, b, cx, 'spacesup', use, 30, 'mm')
    _log_ev(fb, b, cx, helpers, 'space', [('f', fb.get(1, 'kind')), ('k', 2), ('why', 'supply'), ('tgt', use),
                                          ('ld', mmld), ('sup', mmb)])
    fb.op('JAlways', offset='mm')
    fb.label('mme')
    fb.label('mmd')
    h1gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    h1gn = fb.reg(cx.code.types[h1gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=h1gn)
    h1hp = fb.reg(cx.t('i32'))
    def _j_home1(ent, yes):
        sk = _uid('h1s')
        hz_ = b.call('ent.Entity.get_zone', ent)
        fb.op('JNull', reg=hz_, offset=sk)
        fb.op('Call3', dst=h1hp, fun=h1gdb.findex.value, arg0=hz_, arg1=1, arg2=h1gn)
        fb.op('JEq', a=h1hp, b=b.const('i32', 1), offset=yes)
        fb.label(sk)
    # lost lately (rules/tasks.py siege memory, map `sxf` per faction): dropped for SX_MEM (SX_HOME_MEM on 1-hop MB ring). Logs `sxblock`
    sxm = _fac_map(fb, b, cx, 'sxf', 1)
    sxt = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=sxt, src=b.field(_state(fb, b, cx), 'time'))
    fb.op('Mov', dst=ui, src=b.const('i32', 0))
    b.loop_head('sx')
    fb.op('JSGte', a=ui, b=n, offset='sxd')
    fb.op('Mov', dst=use, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, ui), 'ent.Entity'))
    fb.op('Incr', dst=ui)
    fb.op('JNull', reg=use, offset='sx')
    sxv = b.call('haxe.ds.ObjectMap.get', sxm, fb.dyn(use))
    fb.op('JNull', reg=sxv, offset='sx')
    sxq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=sxq, src=sxv)
    fb.op('Sub', dst=sxq, a=sxt, b=sxq)
    fb.op('JSGt', a=sxq, b=b.const('f64', SX_MEM), offset='sx')
    fb.op('JSLte', a=sxq, b=b.const('f64', SX_HOME_MEM), offset='sx_rm')
    _j_home1(use, 'sx')
    fb.label('sx_rm')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(use))
    fb.op('Incr', dst=csx)
    _throttle(fb, b, cx, 'sxblock', use, 60, 'sx')
    _log_ev(fb, b, cx, helpers, 'sxblock', [('f', fb.get(1, 'kind')), ('s', use), ('k', 2), ('age', sxq)])
    fb.op('JAlways', offset='sx')
    fb.label('sxd')
    # Liberate reach (user: Fremen held back): vanilla's Liberation picks the daily target's villages anywhere on the
    # map (Annex / Pillage are held to supply reach); a candidate farther than LIB_REACH from our land is dropped
    # unless a free Supply Drop (map `sdfree`) or a worm ride (`wfree`) makes the trip. Fremen launched 5 Liberates
    # 508-843 out at 27-28 min, all dead at launch (InsufficientSupply / NotEnoughArmies) while an Annex waited for
    # armies (match 2026-10-23 22:4x). Logs `lreach` (f, n dropped) per faction per 60 s
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Liberate'))), b=b.const('i32', 0), offset='nolib')
    lt = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=lt, src=b.field(_state(fb, b, cx), 'time'))
    lrf = fb.reg(cx.t('bool'))  # a worm ride is free: far candidates stay unless their ride plan failed lately
    fb.op('Bool', dst=lrf, value=False)
    _ride_free(fb, b, cx, 1, lt, 'lr_nw')
    fb.op('Bool', dst=lrf, value=True)
    fb.op('JAlways', offset='lr_go')
    fb.label('lr_nw')
    lsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'sdfree'), fb.dyn(1))
    fb.op('JNull', reg=lsv, offset='lr_go')
    lsq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=lsq, src=lsv)
    fb.op('Sub', dst=lsq, a=lt, b=lsq)
    fb.op('JSLte', a=lsq, b=b.const('f64', SD_FRESH), offset='nolib')
    fb.label('lr_go')
    li = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=li, src=b.const('i32', 0))
    fb.op('Mov', dst=ldrop, src=b.const('i32', 0))
    lse = fb.reg(cx.t('ent.Entity'))
    ld = fb.reg(cx.t('f64'))
    b.loop_head('lr')
    fb.op('JSGte', a=li, b=n, offset='lrd')
    fb.op('Mov', dst=lse, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, li), 'ent.Entity'))
    fb.op('Incr', dst=li)
    fb.op('JNull', reg=lse, offset='lr')
    fb.op('Call2', dst=ld, fun=helpers['land'], arg0=1, arg1=lse)
    fb.op('JSLte', a=ld, b=b.const('f64', LIB_REACH), offset='lr')
    # with a free ride: only a target whose ride plan failed within UNREACH_T (map `wbad`: InvalidThumperSlots, the
    # walk fallback then failed the supply check: Fremen's Liberates of Aidesek / Markus died 1 s after launch, each
    # pulling 7-12 armies off their orders, match 2026-10-24 01:03)
    fb.op('JFalse', cond=lrf, offset='lr_rm')
    lwb = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'wbad'), fb.dyn(lse))
    fb.op('JNull', reg=lwb, offset='lr')
    lwq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=lwq, src=lwb)
    fb.op('Sub', dst=lwq, a=lt, b=lwq)
    fb.op('JSGte', a=lwq, b=b.const('f64', UNREACH_T), offset='lr')
    fb.label('lr_rm')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(lse))
    fb.op('Incr', dst=ldrop)
    fb.op('JAlways', offset='lr')
    fb.label('lrd')
    fb.op('JSLte', a=ldrop, b=b.const('i32', 0), offset='nolib')
    _throttle(fb, b, cx, 'lreach', 1, 60, 'nolib')
    ldf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=ldf, src=ldrop)
    _log_ev(fb, b, cx, helpers, 'lreach', [('f', fb.get(1, 'kind')), ('n', ldf)])
    fb.label('nolib')
    # press (rules/strat.py): the gates are opened for the pressed village's owner only; among its villages only the
    # pressed one stays; its Annex score x PRESS_W in annex mode (vanilla picks at random among the top scores), and
    # it is no Annex target in pillage mode (`raid` takes it)
    pvd = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spv'), fb.dyn(1))
    fb.op('JNull', reg=pvd, offset='nopress')
    pfp = b.as_a(b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spf'), fb.dyn(1)), 'ent.Faction', 'nopress')
    pab = fb.reg(cx.t('bool'))
    fb.op('SafeCast', dst=pab, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spa'), fb.dyn(1)))
    pm_act = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=pm_act, src=b.const('i32', 0))
    pm_v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spm'), fb.dyn(1))
    fb.op('JNull', reg=pm_v, offset='pm_n')
    fb.op('SafeCast', dst=pm_act, src=pm_v)
    fb.label('pm_n')
    pkind = fb.reg(cx.t('i32'))  # 0 other, 1 Annex, 2 Liberate
    fb.op('Mov', dst=pkind, src=b.const('i32', 1))
    fb.op('JEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='pk')
    fb.op('Mov', dst=pkind, src=b.const('i32', 2))
    fb.op('JEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Liberate'))), b=b.const('i32', 0), offset='pk')
    fb.op('Mov', dst=pkind, src=b.const('i32', 0))
    fb.label('pk')
    pi = fb.reg(cx.t('i32'))
    psc = fb.reg(cx.t('f64'))
    pse = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=pi, src=b.const('i32', 0))
    b.loop_head('ps')
    fb.op('JSGte', a=pi, b=n, offset='nopress')
    pst = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, pi), 'ent.Structure')
    fb.op('Incr', dst=pi)
    fb.op('JNull', reg=pst, offset='ps')
    fb.op('Mov', dst=pse, src=pst)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', pse), b=pfp, offset='ps')
    fb.op('JNotEq', a=fb.dyn(pse), b=pvd, offset='pdrop')
    fb.op('JEq', a=pkind, b=b.const('i32', 1), offset='p_anx')
    fb.op('JNotEq', a=pkind, b=b.const('i32', 2), offset='ps')
    fb.op('JNotEq', a=pm_act, b=b.const('i32', PM_LIBERATE), offset='ps')
    fb.op('JAlways', offset='pboost')
    fb.label('p_anx')
    fb.op('JFalse', cond=pab, offset='pdrop')  # non-Annex mode: not an Annex target (no Authority reserved for it)
    fb.op('JEq', a=pm_act, b=b.const('i32', 0), offset='pboost')
    fb.op('JNotEq', a=pm_act, b=b.const('i32', PM_ANNEX), offset='pdrop')
    fb.label('pboost')
    pv0 = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(pse))
    fb.op('JNull', reg=pv0, offset='ps')
    fb.op('SafeCast', dst=psc, src=pv0)
    fb.op('JSLte', a=psc, b=b.const('f64', 0), offset='ps')
    fb.op('Mul', dst=psc, a=psc, b=b.const('f64', PRESS_W))
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(pse), fb.dyn(psc))
    fb.op('JAlways', offset='ps')
    fb.label('pdrop')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(pse))
    fb.op('JAlways', offset='ps')
    fb.label('nopress')
    if helpers.get('afocus') is not None:  # the faction's own Annex focus while it races Hegemony (rules/annex/focus.py)
        fb.op('Call4', dst=fb.reg(cx.t('void')), fun=helpers['afocus'], arg0=0, arg1=1, arg2=2, arg3=res)
    # (the supply reach drop below runs AFTER the focus: it fires only on a pass after a launch that ended NotEnoughArmies /
    # ArmyNotStrongEnough, so an unreachable village was in the list one pass and out the next and the focus dropped it `gone`
    # and swapped back: killplan 071904, 18 of 29 `afocus` sets within 40 g, every `gone` on an `areach` row's game time)
    # supply reach (choamcouncil 011037: Harkonnen's 12 healthy armies, `au` 262-312, sat g1391-1589 while the picks went to
    # Qadram / Hal-Al'fir / Alifiel / Ashesek 264-670 away: rules/join.py `trippick` dropped every army (no walk passes
    # vanilla's siege supply check), cand 0, NotEnoughArmies; the `pick` simulation takes every army unfiltered, so it
    # said sel 3-6). After a launch that ended NotEnoughArmies / ArmyNotStrongEnough, an Annex / Pillage candidate that
    # no army of ours reaches (aimod_vsup, the same check) is dropped, so the gauge goes on to one an army can walk to.
    # The faction's capture focus (own `afocus` or external goal) that no army reaches gets its Peaceful Annexation on any
    # pass, launch or not (killplan 20261218-071904: Yanit g2330-2490, no launch was ever made, so the drop never ran).
    # Logs `areach` (f, n dropped) per faction per 60 s
    rk_go, rk_no = _uid('rkg'), _uid('rkn')
    fb.op('JEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=rk_go)
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0), offset=rk_no)
    fb.label(rk_go)
    # rkg = the DROP runs (a launch of this faction ended NotEnoughArmies / ArmyNotStrongEnough). Without it only the
    # Peaceful Annexation of the faction's capture focus runs (holder faction, Annex scan): the reach test below is read once
    # per candidate and both outcomes (drop, Peaceful Annexation) follow from it (annex/pannexreach.py)
    rkg = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=rkg, value=False)
    rkt = fb.reg(cx.t('i32'))  # the focus village's `__uid` (read only when rkg is false; 0 on the drop path)
    fb.op('Mov', dst=rkt, src=b.const('i32', 0))
    rk_yes, rk_pa, rk_body = _uid('rky'), _uid('rkq'), _uid('rkb')
    emit_aend_fresh(fb, b, cx, 1, ('NotEnoughArmies', 'ArmyNotStrongEnough'), rk_yes, rk_pa)
    fb.label(rk_pa)
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=rk_no)
    _pannex_holder(fb, b, cx, 1, rk_no)
    _fx, rktg, _rev = _capture_focus(fb, b, cx, 1, rk_no)
    fb.op('Mov', dst=rkt, src=rktg)
    fb.op('JAlways', offset=rk_body)
    fb.label(rk_yes)
    fb.op('Bool', dst=rkg, value=True)
    fb.label(rk_body)
    rkd = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rkd, src=b.const('i32', 0))
    rkused = fb.reg(cx.t('bool'))  # a Peaceful Annexation was started this pass (one at a time)
    fb.op('Bool', dst=rkused, value=False)
    rkpw = fb.reg(cx.t('String'))  # why the ability was not used on the last neutral village dropped (row `areach`)
    fb.op('Null', dst=rkpw)
    rki, rkj = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=rki, src=b.const('i32', 0))
    rke = fb.reg(cx.t('ent.Entity'))
    rkok, rkha = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    b.loop_head('rkc')
    fb.op('JSGte', a=rki, b=n, offset='rkdone')
    fb.op('Mov', dst=rke, src=b.cast(b.call('hl.types.ArrayObj.getDyn', 0, rki), 'ent.Entity'))
    fb.op('Incr', dst=rki)
    fb.op('JNull', reg=rke, offset='rkc')
    rkuo = _uid('rku')
    fb.op('JTrue', cond=rkg, offset=rkuo)
    fb.op('JNotEq', a=b.cast(fb.get(rke, '__uid'), 'i32'), b=rkt, offset='rkc')  # no drop: only the focus is judged
    fb.label(rkuo)
    rka, rkl = _my_armies(fb, b, 1, 'rkc')
    fb.op('Bool', dst=rkha, value=False)
    rky = _army_loop(fb, b, rka, rkl, rkj, 'rka', 'rkrm')
    fb.op('JNotNull', reg=b.field(rky, 'harvestComponent'), offset='rka')
    fb.op('Bool', dst=rkha, value=True)
    fb.op('Call3', dst=rkok, fun=helpers['vsupd'], arg0=1, arg1=rky, arg2=rke)
    fb.op('JTrue', cond=rkok, offset='rkc')
    fb.op('JAlways', offset='rka')
    fb.label('rkrm')
    emit_base1_reach(fb, b, cx, 1, rke, rkha, h1gdb, h1gn, 'rkc')  # 1-hop Main Base ring (incl. ImpBase #2) is reachable
    emit_drop_want(fb, b, cx, helpers, rke)  # a faction without the ability: a payable village behind supply wants a Supply Drop (annex/dropwant.py)
    emit_pannex_reach(fb, b, cx, helpers, rke, rkused, rkpw)  # neutral: the Peaceful Annexation first (annex/pannexreach.py)
    fb.op('JFalse', cond=rkg, offset='rkc')  # the focus stays a candidate: an army that comes within reach still annexes it
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(rke))
    fb.op('Incr', dst=rkd)
    fb.op('JAlways', offset='rkc')
    fb.label('rkdone')
    fb.op('JSLte', a=rkd, b=b.const('i32', 0), offset=rk_no)
    _throttle(fb, b, cx, 'areach', 1, 60, rk_no)
    rkf = fb.reg(cx.t('f64'))
    fb.op('ToSFloat', dst=rkf, src=rkd)
    _log_ev(fb, b, cx, helpers, 'areach', [('f', fb.get(1, 'kind')), ('n', rkf), ('pa', rkpw)])
    fb.label(rk_no)
    emit_pannex_sweep(fb, b, cx, helpers)  # neutral villages outside vanilla's list: the ability is asked on every Annex pass (annex/pannexsweep.py)
    if helpers.get('goalw') is not None:  # an accepted capture goal (rules/goals.py build_goal_weight)
        fb.op('Call4', dst=fb.reg(cx.t('void')), fun=helpers['goalw'], arg0=0, arg1=1, arg2=2, arg3=res)
    # tension lift (strat_levers): an at-war owner vanilla doesn't target (desiredStatus 0) keeps only the villages
    # that are our contact partners at TEN_GATE (Smugglers' Shariyah / Atreides' Hadnin 113 apart, at war, T at the
    # cap: neither ever listed the other's village)
    dipf = b.field(b.field(1, 'aiController'), 'diplomacy')
    fb.op('JNull', reg=dipf, offset='tgdone')
    tst = _state(fb, b, cx)
    tpf = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'spf'), fb.dyn(1))
    gi, gds = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    gq = fb.reg(cx.t('f64'))
    gse = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=gi, src=b.const('i32', 0))
    b.loop_head('tg')
    fb.op('JSGte', a=gi, b=n, offset='tgdone')
    gst = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, gi), 'ent.Structure')
    fb.op('Incr', dst=gi)
    fb.op('JNull', reg=gst, offset='tg')
    fb.op('Mov', dst=gse, src=gst)
    go = b.call('ent.Entity.get_owner', gse)
    fb.op('JNull', reg=go, offset='tg')
    fb.op('JEq', a=go, b=1, offset='tg')
    fb.op('JEq', a=fb.dyn(go), b=tpf, offset='tg')  # the press owner: handled above
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', tst, 1, go), offset='tg')
    fb.op('Int', dst=gds, ptr=cx.code.add_i32(1).value)
    gg = fb.try_()  # throws for a faction the diplomacy module doesn't track
    fb.op('Mov', dst=gds, src=b.call('logic.ai.Diplomacy.getTargetStatus', dipf, go))
    fb.end_try(gg)
    fb.op('JSGte', a=gds, b=b.const('i32', 1), offset='tg')  # vanilla targets it anyway
    fb.op('Call2', dst=gq, fun=helpers['tension'], arg0=1, arg1=gse)
    fb.op('JSGte', a=gq, b=_ratio(fb, b, TEN_GATE), offset='tg')
    tdk = fb.reg(cx.t('bool'))  # a DMZ village (its owner listed for the DMZ): kept, the DMZ step below decides
    fb.op('Call2', dst=tdk, fun=helpers['dmzv'], arg0=1, arg1=gst)
    fb.op('JTrue', cond=tdk, offset='tg')
    _j_home1(gse, 'tg')  # enemy-held 1-hop village bordering any owned Main Base stays targetable
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(gse))
    fb.op('JAlways', offset='tg')
    fb.label('tgdone')
    # our next Annex choices (map `akeep` faction -> village -> time, rules/raid.py annex-keep: top RAID_KEEP within
    # AKEEP_T) are no Pillage targets: vanilla's gauge pillaged Smugglers' top choice (Arslulah x3, Ya-lab), Devastating it and doubling
    # our Annex cost there
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0),
          offset='akdone')
    akv = _fac_map(fb, b, cx, 'akeep', 1)
    ai_, aq, ase = fb.reg(cx.t('i32')), fb.reg(cx.t('f64')), fb.reg(cx.t('ent.Entity'))
    anow = b.field(_state(fb, b, cx), 'time')
    fb.op('Mov', dst=ai_, src=b.const('i32', 0))
    b.loop_head('akl')
    fb.op('JSGte', a=ai_, b=n, offset='akdone')
    ast_ = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, ai_), 'ent.Structure')
    fb.op('Incr', dst=ai_)
    fb.op('JNull', reg=ast_, offset='akl')
    fb.op('Mov', dst=ase, src=ast_)
    # a village of an uncontested deep-desert ring in progress (aimod_ddclean, as raid / the pillage press): no
    # Pillage target either (Fremen's gauge pillaged neutral Alifdad, the village closing their ring, 44:57)
    pdz = b.call('ent.Entity.get_zone', ase)
    fb.op('JNull', reg=pdz, offset='akk')
    pdc = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=pdc, fun=helpers['ddclean'], arg0=1, arg1=pdz)
    fb.op('JFalse', cond=pdc, offset='akk')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(ase))
    _throttle(fb, b, cx, 'pkeep', ase, 60, 'akl')
    _log_ev(fb, b, cx, helpers, 'pkeep', [('f', fb.get(1, 'kind')), ('v', ase)])
    fb.op('JAlways', offset='akl')
    fb.label('akk')
    akt = b.call('haxe.ds.ObjectMap.get', akv, fb.dyn(ase))
    fb.op('JNull', reg=akt, offset='akl')
    fb.op('SafeCast', dst=aq, src=akt)
    fb.op('Sub', dst=aq, a=anow, b=aq)
    fb.op('JSGte', a=aq, b=b.const('f64', AKEEP_T), offset='akl')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(ase))
    fb.op('JAlways', offset='akl')
    fb.label('akdone')
    # renegade base next to our home (user): one within RENEG_HOPS zones of our active main base (one village between)
    # is a standing raid source (its raids spawn at the base nearest the faction): Dismantle score max(vanilla, 0) +
    # RENEG_ADD, the first strike target whenever the Dismantle gauge fires
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Dismantle'))), b=b.const('i32', 0),
          offset='rgdone')
    ri_, rh = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    rq, rse = fb.reg(cx.t('f64')), fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ri_, src=b.const('i32', 0))
    b.loop_head('rgl')
    fb.op('JSGte', a=ri_, b=n, offset='rgdone')
    rst = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, ri_), 'ent.Structure')
    fb.op('Incr', dst=ri_)
    fb.op('JNull', reg=rst, offset='rgl')
    fb.op('Mov', dst=rse, src=rst)
    rz = b.call('ent.Entity.get_zone', rse)
    fb.op('JNull', reg=rz, offset='rgl')
    fb.op('Call3', dst=rh, fun=h1gdb.findex.value, arg0=rz, arg1=1, arg2=h1gn)
    fb.op('JSGt', a=rh, b=b.const('i32', RENEG_HOPS), offset='rgl')
    rv0 = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(rse))
    fb.op('JNull', reg=rv0, offset='rgl')
    fb.op('SafeCast', dst=rq, src=rv0)
    fb.op('JSGte', a=rq, b=b.const('f64', 0), offset='rgpos')
    fb.op('Mov', dst=rq, src=b.const('f64', 0))
    fb.label('rgpos')
    fb.op('Add', dst=rq, a=rq, b=b.const('f64', RENEG_ADD))
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(rse), fb.dyn(rq))
    _throttle(fb, b, cx, 'rghome', rse, 60, 'rgl')
    _log_ev(fb, b, cx, helpers, 'rghome', [('f', fb.get(1, 'kind')), ('s', rse), ('hops', fb.dyn(rh)), ('sc', rq)])
    fb.op('JAlways', offset='rgl')
    fb.label('rgdone')
    # DMZ (rules/dmz.py): a border village of an at-war neighbour holding >= DMZ_WAR of them is taken, not burnt:
    # no Pillage target; its Annex / Liberate score x DMZ_W
    dmode = fb.reg(cx.t('i32'))  # 0 other, 1 pillage, 2 annex / liberate
    fb.op('Int', dst=dmode, ptr=cx.code.add_i32(1).value)
    fb.op('JEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Pillage'))), b=b.const('i32', 0), offset='dmk')
    fb.op('Int', dst=dmode, ptr=cx.code.add_i32(2).value)
    fb.op('JEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='dmk')
    fb.op('Int', dst=dmode, ptr=cx.code.add_i32(3).value)
    fb.op('JEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Liberate'))), b=b.const('i32', 0), offset='dmk')
    fb.op('Int', dst=dmode, ptr=cx.code.add_i32(0).value)
    fb.op('JAlways', offset='dmdone')
    fb.label('dmk')
    di = fb.reg(cx.t('i32'))
    dok = fb.reg(cx.t('bool'))
    dsc = fb.reg(cx.t('f64'))
    dse = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=di, src=b.const('i32', 0))
    b.loop_head('dml')
    fb.op('JSGte', a=di, b=n, offset='dmdone')
    dst_ = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, di), 'ent.Structure')
    fb.op('Incr', dst=di)
    fb.op('JNull', reg=dst_, offset='dml')
    fb.op('Call2', dst=dok, fun=helpers['dmzv'], arg0=1, arg1=dst_)
    fb.op('JFalse', cond=dok, offset='dml')
    fb.op('Mov', dst=dse, src=dst_)
    fb.op('JNotEq', a=dmode, b=b.const('i32', 1), offset='dmw')
    # ... unless taking it is out of reach (user 2026-10-24: Harkonnen walked past Atreides' DMZ village Shadak, 304
    # Authority to annex, Liberate blocked by a rally, to pillage a neutral village beyond it: "never burnt" makes
    # sense near our base, not there): farther than DMZ_HOME_R from our main base and its Annex cost above the
    # Authority we hold -> it stays a plain Pillage target (log `dmzp`)
    _j_home1(dse, 'dm_rm')  # never pillage a DMZ village bordering Base #1 or #2
    dmb = b.call('ent.Faction.get_mainBase', 1)
    fb.op('JNull', reg=dmb, offset='dm_rm')
    dmbe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=dmbe, src=dmb)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', dse, dmbe), b=b.const('f64', DMZ_HOME_R), offset='dm_rm')
    dmsg = b.field(dst_, 'siege')
    fb.op('JNull', reg=dmsg, offset='dm_rm')
    dmoc = cx.fn('ent.comp.SiegeComponent.getOccupationActionCost')
    dmoa = [a_.value for a_ in cx.code.types[dmoc.type.value].definition.args]
    dmon = fb.reg(dmoa[2])
    fb.op('Null', dst=dmon)
    dmarr = fb.reg(cx.code.types[dmoc.type.value].definition.ret.value)
    fb.op('Call4', dst=dmarr, fun=dmoc.findex.value, arg0=dmsg, arg1=fb.string('Annex'), arg2=dmon, arg3=1)
    fb.op('JNull', reg=dmarr, offset='dm_rm')
    dmc, dmq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dmc, src=b.const('f64', 0))
    dmk = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=dmk, src=b.const('i32', 0))
    b.loop_head('dmcl')
    fb.op('JSGte', a=dmk, b=b.field(dmarr, 'length'), offset='dmcd')
    dmqd = fb.get(b.call('hl.types.ArrayObj.getDyn', dmarr, dmk), 'qty')
    fb.op('Incr', dst=dmk)
    fb.op('JNull', reg=dmqd, offset='dmcl')
    fb.op('SafeCast', dst=dmq, src=dmqd)
    fb.op('Add', dst=dmc, a=dmc, b=dmq)
    fb.op('JAlways', offset='dmcl')
    fb.label('dmcd')
    fb.op('JSLte', a=dmc, b=b.const('f64', 0), offset='dm_rm')  # no cost known
    dmau = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dmau, src=b.call('ent.Faction.getResource', 1, b.const('i32', RES_AUTHORITY)))
    fb.op('JSLte', a=dmc, b=dmau, offset='dm_rm')  # affordable: take it, don't burn it
    _throttle(fb, b, cx, 'dmzp', dse, 60, 'dml')
    _log_ev(fb, b, cx, helpers, 'dmzp', [('f', fb.get(1, 'kind')), ('s', dse), ('c', dmc), ('auth', dmau)])
    fb.op('JAlways', offset='dml')  # kept: a plain Pillage target
    fb.label('dm_rm')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(dse))
    fb.op('JAlways', offset='dml')
    fb.label('dmw')
    dv0 = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(dse))
    fb.op('JNull', reg=dv0, offset='dml')
    fb.op('SafeCast', dst=dsc, src=dv0)
    fb.op('JSLte', a=dsc, b=b.const('f64', 0), offset='dml')
    # Annex x DMZ_W only for a village inside our side (aimod_dmzin: enclave, or between our base and our village),
    # any other x DMZ_ANNEX_OUT: the DMZ leans to Liberate (x DMZ_W), a neutral buffer (user)
    fb.op('JNotEq', a=dmode, b=b.const('i32', 2), offset='dmlib')
    din = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=din, fun=helpers['dmzin'], arg0=1, arg1=dst_)
    fb.op('JTrue', cond=din, offset='dmlib')
    fb.op('Mul', dst=dsc, a=dsc, b=_ratio(fb, b, DMZ_ANNEX_OUT))
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(dse), fb.dyn(dsc))
    fb.op('JAlways', offset='dml')
    fb.label('dmlib')
    fb.op('Mul', dst=dsc, a=dsc, b=_ratio(fb, b, DMZ_W))
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(dse), fb.dyn(dsc))
    fb.op('JAlways', offset='dml')
    fb.label('dmdone')
    mine = b.cast(fb.get(1, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=mine, offset='end')
    mn = b.field(mine, 'length')
    # first spice: an Annex while we own no spice village, faction not SPICE_ANY (they harvest anywhere): its spice
    # villages are never dropped as `stuck` (spice1, per candidate below)
    needsp, spice1 = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=needsp, value=False)
    spd = _uid('spd')
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset=spd)
    skd = b.field(1, 'kind')
    fb.op('JNull', reg=skd, offset=spd)
    for nm in SPICE_ANY:
        fb.op('JEq', a=b.call('String.__compare', skd, fb.dyn(fb.string(nm))), b=b.const('i32', 0), offset=spd)
    snd = fb.get(1, 'cacheData', 'numSpiceVillages')
    fb.op('JNull', reg=snd, offset=spd)
    snp = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=snp, src=snd)
    fb.op('JSGt', a=snp, b=b.const('i32', 0), offset=spd)
    fb.op('Bool', dst=needsp, value=True)
    fb.label(spd)
    i, j = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    zero = b.const('f64', 0)
    cover, br, w = b.const('f64', COVER_R), b.const('f64', BUNKER_R), _ratio(fb, b, BUNKER_W)
    sc, r = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    se, te = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    now = b.field(_state(fb, b, cx), 'time')
    b.loop_head('s')
    fb.op('JSGte', a=i, b=n, offset='annex')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset='s')
    fb.op('Mov', dst=se, src=s)
    v = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(se))
    fb.op('JNull', reg=v, offset='s')
    _recent_launch(fb, b, cx, se, now, 'retry', fac=1, helpers=helpers)
    fb.op('Bool', dst=spice1, value=False)
    fb.op('JFalse', cond=needsp, offset='sp1d')
    # neutral only: after a late-game loss the priority returns (vanilla +100, ANNEX_SPICE1), but a spice village held
    # by a strong owner keeps the stuck backoff (no endless re-pick of a target we can't take)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', se), offset='sp1d')
    spz = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=spz, offset='sp1d')
    fb.op('Mov', dst=spice1, src=b.call('ent.Zone.hasSpice', spz))
    fb.label('sp1d')
    # stuck: launches here kept ending without an order (map `afu` = blocked until)
    afu = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'afu'), fb.dyn(se))
    fb.op('JNull', reg=afu, offset='nstk')
    fb.op('SafeCast', dst=r, src=afu)
    fb.op('JSGte', a=now, b=r, offset='nstk')
    # ... not on its first block for our first spice village (user: a faction that needs spice just takes it;
    # SPICE_ANY harvest anywhere). A block that came back (map `afb` doubled past FAIL_BLOCK: it failed again right
    # after) is a real loop (a raider band we can't beat sits there): the backoff applies
    fb.op('JFalse', cond=spice1, offset='stuck')
    afbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'afb'), fb.dyn(se))
    fb.op('JNull', reg=afbv, offset='nstk')
    fb.op('SafeCast', dst=r, src=afbv)
    fb.op('JSLte', a=r, b=b.const('f64', FAIL_BLOCK), offset='nstk')
    fb.op('JAlways', offset='stuck')
    fb.label('nstk')
    fb.op('SafeCast', dst=sc, src=v)
    fb.op('JSLte', a=sc, b=zero, offset='s')
    # Enemy-held 1-hop village bordering any owned Main Base (Base #1/#2): top reclaim priority in Annex / Liberate
    fb.op('JSLt', a=dmode, b=b.const('i32', 2), offset='nhr')
    hro = b.call('ent.Entity.get_owner', se)
    fb.op('JNull', reg=hro, offset='nhr')
    fb.op('JEq', a=hro, b=1, offset='nhr')
    _j_home1(se, 'hry')
    fb.op('JAlways', offset='nhr')
    fb.label('hry')
    fb.op('Mul', dst=sc, a=sc, b=_ratio(fb, b, HOME_RECLAIM_W))
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(se), fb.dyn(sc))
    fb.label('nhr')
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head('m')
    fb.op('JSGte', a=j, b=mn, offset='s')
    t = b.cast(b.call('hl.types.ArrayObj.getDyn', mine, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=t, offset='m')
    fb.op('Mov', dst=te, src=t)
    fb.op('JEq', a=te, b=se, offset='m')
    z = b.call('ent.Entity.get_zone', te)
    fb.op('JNull', reg=z, offset='m')
    fb.op('JNotEq', a=b.field(z, 'owner'), b=1, offset='m')  # on our land (not a UWHeadquarters in theirs)
    fb.op('Mov', dst=r, src=cover)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isMainBase', t), offset='rset')
    fb.op('Mov', dst=r, src=br)
    fb.label('rset')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', se, te), b=r, offset='m')
    fb.op('Mul', dst=sc, a=sc, b=w)
    b.call('haxe.ds.ObjectMap.set', res, fb.dyn(se), fb.dyn(sc))
    fb.op('JAlways', offset='s')
    fb.label('retry')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(se))
    fb.op('Incr', dst=cre)
    _throttle(fb, b, cx, 'space', 1, 10, 's')
    near = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=near)
    _log_ev(fb, b, cx, helpers, 'space', [('f', fb.get(1, 'kind')), ('k', 2), ('why', 'retry'), ('tgt', se),
                                          ('near', near)])
    fb.op('JAlways', offset='s')
    fb.label('stuck')
    b.call('haxe.ds.ObjectMap.remove', res, fb.dyn(se))
    fb.op('Incr', dst=cst)
    _throttle(fb, b, cx, 'space', 1, 10, 's')
    near2 = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=near2)
    _log_ev(fb, b, cx, helpers, 'space', [('f', fb.get(1, 'kind')), ('k', 2), ('why', 'stuck'), ('tgt', se),
                                          ('near', near2)])
    fb.op('JAlways', offset='s')
    fb.label('annex')
    # an enemy village the launch gate would refuse for power leaves the pick while another candidate stays (annex/powerdrop.py;
    # Fremen's Lardah drawn and refused every ~26 g for 1800 g at the Authority cap, a payable neutral behind it)
    fb.op('Call4', dst=fb.reg(cx.t('void')), fun=helpers['pdrop'], arg0=0, arg1=1, arg2=2, arg3=res)
    _annex_value(fb, b, cx, helpers, res, mine, mn)
    # nothing left with a positive score: vanilla's tryAction picks no structure and the action ends `Invalid` (REVERSING
    # target pick). `n` = what vanilla listed, `has` = entries still scored, the rest = how many our drops took, per kind
    # (bp bkpart, dn bkden, ut untgt, sx sxblock, lr lreach, re retry, st stuck; the press / tension / akeep / DMZ drops are
    # in n - has - the sum). All zero with n > 0: vanilla scored every candidate <= 0. Per faction per 5 s
    fb.op('JSLte', a=n, b=b.const('i32', 0), offset='end')
    aei, aep, aeh = (fb.reg(cx.t('i32')) for _ in range(3))
    aes = fb.reg(cx.t('f64'))
    for r_ in (aei, aep, aeh):
        fb.op('Mov', dst=r_, src=b.const('i32', 0))
    b.loop_head('ae')
    fb.op('JSGte', a=aei, b=n, offset='aed')
    aee = b.call('hl.types.ArrayObj.getDyn', 0, aei)
    fb.op('Incr', dst=aei)
    fb.op('JNull', reg=aee, offset='ae')
    aev = b.call('haxe.ds.ObjectMap.get', res, aee)
    fb.op('JNull', reg=aev, offset='ae')
    fb.op('Incr', dst=aeh)
    fb.op('SafeCast', dst=aes, src=aev)
    fb.op('JSLte', a=aes, b=b.const('f64', 0), offset='ae')
    fb.op('Incr', dst=aep)
    fb.op('JAlways', offset='ae')
    fb.label('aed')
    fb.op('JSGt', a=aep, b=b.const('i32', 0), offset='end')
    _throttle(fb, b, cx, 'annempty', 1, 5, 'end')
    _log_ev(fb, b, cx, helpers, 'annempty', [('f', fb.get(1, 'kind')), ('k', 2), ('n', fb.dyn(n)), ('has', fb.dyn(aeh)),
                                             ('bp', fb.dyn(bkn)), ('dn', fb.dyn(dnc)), ('ut', fb.dyn(cut)),
                                             ('sx', fb.dyn(csx)), ('lr', fb.dyn(ldrop)), ('re', fb.dyn(cre)),
                                             ('st', fb.dyn(cst))])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    wr = fb.build()
    new_ids.add(wr)
    helpers['scores'] = wr  # raid ranks vanilla's Annex choices with the same scores
    return {'bunker-score': _redirect(cx, 'logic.ai.$HScoring.structures', ['logic.ai.AIMilitary.tryAction'], wr, new_ids, 1, ())}
