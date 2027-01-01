"""Base-kill campaign section: the coalition village strike, the denial of a leader whose base is not being attacked.

Why (killplan 20261218-112940, the first normal-start match, Atreides won by Hegemony g6881): from g5270 Harkonnen, Fremen and Smugglers
held level 1 (disrupt / deny villages) against Atreides for 1600 s and took none of its 13-15 villages. Each member judged a village
alone: the strat press (`bkpress`) counted only its own spare, supply-gated armies (best ratio 20-83 %, once 112 %, against a bar of 1.2),
the partners' power was posted, never brought; the muster's capture ran toward the base and ended `footx` why 5 on every pass (`pb`
150-600k free against `pn` 500-1000k: Atreides' one stack, 520-870k with its cover and militia, counted whole at every village it can reach);
every raid was refused `weak` (M 22-480k against H 520-1200k). Together the three held 1.1-1.3M. Nothing ever put them on one village.
User 2026-12-18: "when someone is leading hegemony we also can take that faction's territories ... but i dont want the patch to prevent
attacking base ... gathering and waiting on enemy territory is usually inefficient, most players have big stacks (all units) and just plow
through, annexing or pushing base".

What: a level-1 member (kill rejected: no base strike runs, none is ever blocked; a level-2 member enters only through `vs_l2` below in phase 0,
level 0 never) runs the muster's attrition capture (`muster.py`: pack at the gathering point, one siege, Annex, else Liberate; V is never pillaged)
with ONE village of the leader's as the reference point, the same one for every member: V = the leader's attackable village (not deep desert)
chosen by comparing feasible arrival windows across participants that intentionally posted a coalition offer (`VS_OFFER`, using public territory
`aimod_ndland` only; never queries another player's private orders; a partner who only shares an enemy is treated as uncertain, giving a safe
independent fallback for humans and vanilla AI). When a new offering partner joins before any siege or launch (`VS_VIL_N`), V is re-evaluated
across all offering participants before locking. V is kept until it is lost, unattackable, skipped by the sole active member, or VS_STALE_T s
old with no pack launched on it (then the next best, the old one skipped once). Like capture mode, the muster takes V itself, a village within
BC_FOOT_NEAR of it, or any step nearer V than our staging inside the stack's supply reach (`_village_leg`): the chain walks on.

What differs from capture mode / the plan's attrition capture (muster.py `vsm`):
- the whole stack, no send cap (`ffcap`) and no BC_ATT_R radius: the power test and the walk's supply gate are the only limits;
- strength kinds stay strictly separate (ownership documented in `bkstate.py`):
  - free (`VS_FREE`, `bcvsf`): potential free muster power, read ONLY before launch (`vs_power`) and for dropout checks (`vs_wait_check`);
  - gathered (`VS_GATH`, `bcvsg`): power at the gathering point or V's ring, reserved for one launch during synchronization;
  - sent (`VS_SENT`, `bcvss`): power actually dispatched toward V (`ffgo` true or backing `fsv`, outside `BC_DR_AT`, arriving within `VS_ARR_T`);
  - arrived (`VS_ARR`, `bcvsa`): power actually at V (`<= BC_DR_AT` once launched/backing, else `<= BC_AT_RING`).
- `vs_credit` revalidates current village ownership (alive leader at war with us, matching active `VS_VIL` if set), contributor liveness
  (`get_mainBase` non-null), war with the village's current owner, non-hostility toward us, and active commitment (`VS_MEM` matching V and fresh):
  invalidates immediately on owner change, peace, elimination, target change, withdrawal, or expiry.
- bounded waiting (`vs_wait_check`, called from `muster.py` after `ffg_d`): retains synchronized departure (clamped to `VS_SHIFT_MAX`,
  base `kdue`/`bcgdu` untouched), bounds waiting by partner viability (`nopartner`), progress evidence (`VS_WAIT_PROG_T` without growth -> `stall`),
  hard wait cap (`VS_WAIT_MAX_T` -> `timeout`), last useful departure (`KILL_FIT` -> `due`), and executable base attack (`base`). On release,
  clears claims on V (preserving `MARCH_GO` base marchers), marks armies `SPARE_ARMY`, withdraws strike posts, and records `VS_SKIP` so the next
  pass reassesses a weaker target or leaves forces free.
- V is no other member's claim (the claim exclusivity is off for V), no Annex-cost test (the capture's Annex falls back to Liberate when the
  Authority is short; Annex and Liberate both cut the leader's village), and the raids hold off it (`bcffc`).

Candidates other than V (`vs_open`, `vs_rank`; 164535): V is the coalition's first target, not the only one. A neutral village, a village of the
leader or the running capture needs no direction toward V (the muster's `ng` gate) and, with V refused on power or skipped (`VS_SKIP`), ranks
by its Hegemony weight: a village the stack beats now is taken.
Not touched: the base campaign (level >= 1 plan members at level 2 run their own phases; `vs_l2` requires phase 0 `att` and no active base phase),
the strat press and raid (they keep the armies this section leaves unclaimed), the denial / chain / reach readings (skipped under `cpm`, as in
capture mode).

One besieger (`vs_back`, the V keep in `_emit_vstrike`): a structure has one besieging faction, so a partner's siege of V is the strike's siege;
our members back it with a direct ArmySiege within BC_DR_AT (no AIOrder: vanilla's w 7 cancel does not apply; they fight V's defenders and conquer
when the besieger's armies are gone) and V's clock restarts while a partner or we besiege it.

Log `bcamp` act `vstrike` (f, vd, tf, tgt V, hw its Hegemony weight), `vswait`, and `vsrel` (bounded-wait release), once per VS_LOG_T s per faction;
the capture logs the usual `footx` / `footcap` (with `tu` the turret cover and `jc` the partners' credit) / `footgo` / `footann` rows."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules.armyclaims import _bk_target, build_siege_rally_exempt
from rules import bkstate as bks
from rules.commands import _if_rejected
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.bkcamp.go import BC_KS_SPD_MAX, BC_KS_SPD_MIN
from rules.bkcamp.capkeep import bait_init, occ_uncontested_mine, vs_bar_k, vs_emerg_neut_block
from rules.bkcamp.capmode import emit_behind_base_skip
from rules.bkcamp.footdiag import emit_strike_post
from rules.bkcamp.vsguard import (VS_HAZARD_PEN, VS_RANK_HAZARD_PEN, emit_corridor_hazard_pen, emit_corridor_hazard_skip,
                                    emit_p0_stack_preserve, emit_vs_l2_spare, publish_departures, reserved_power)
from rules.vheg import emit_heg_emerg, heg_emerg_tier, vic_emerg_tier

VS_STALE_T = 240        # s the strike village holds with no pack launched on it before rotating (was 600 guess in cc8f8b5; 20261219-125941 locked guarded Lardah 600+600 s with 0 launches)
VS_FRESH = 4 * BC_T     # s a member's post / offer / commitment counts (the muster posts every pass, BC_T)
VS_LOG_T = 30           # s between `vstrike` / `vswait` / `vsrel` rows per faction
VS_ARR_T = 45           # s: a dispatched partner army walking to V counts as `VS_SENT` when it arrives within this walk (`vs_held`)
VS_WIN_S = 90           # s: max feasible arrival-window spread across offering participants (also max arrival-sync shift)
VS_WIN_MAX = VS_WIN_S * CONTEST_SPD  # map units: feasible spread cutoff across offering participants (integer for f64 const)
VS_WIN_PEN = 10000      # score penalty when arrival-window spread exceeds VS_WIN_MAX (any mutually feasible village wins first)
VS_SKIP_PEN = 1 << 18   # score penalty for a locally skipped village in `_emit_vstrike` when another leader village exists
VS_SHIFT_MAX = VS_WIN_S # s: upper bound on synchronized departure shift
VS_WAIT_PROG_T = 60     # s without gathered-power growth (`VS_WAIT_MIN_GROW`) before bounded-wait stall release
VS_WAIT_MAX_T = 120     # s hard bounded wait at the gathering point before release / reassessment
VS_WAIT_MIN_GROW = 10000  # gathered-power increase counted as evidence of progress
VS_SKIP_T = BC_FF_GO_T  # s a timed-out strike village is skipped locally so muster reassesses a weaker target
VS_KEEP_K = 1.0         # post-launch keep bar on V (`vs_power` while `bcffgo` is live): prevents 5-s post-launch abort on minor H jitter / walk spread (111248 Arkanim g6860) while still aborting if outnumbered (< 1.0x H)
BC_FF_K_SOLO = 1.15     # solo foothold/step/village-strike power multiplier (coalition keeps BC_FF_K = 1.5 / BK_PRESS = 1.2)
BC_BAIT_MIN = 100       # solo defender-baiting: border leader villages >= 100u from base (outside 80u base guns) ...
BC_BAIT_MAX = 450       # ... and <= 450u from base
BC_BAIT_DA_K = 0.45     # ... when defenders are camped at home (Da >= 0.45 * Mc ...
BC_BAIT_NL = 4          # ... or nlead >= 4 leader armies within home radius)
VS_NEUT_SPICE1 = 2.0    # neutral fallback weight bonus in `vs_rank`: Spice #1 (`nsp == 0`, non-SPICE_ANY)
VS_NEUT_SPICE2 = 1.5    # ... Spice #2 (`nsp == 1`, non-SPICE_ANY)
VS_NEUT_SPICE3 = 0.5    # ... Spice #3 (`nsp == 2`, non-SPICE_ANY)
VS_NEUT_COR1 = 1.5      # ... Corrino 1-hop Main Base ring (`Zone.getDistanceToPlayerBase == 1`, covers Base #1 & #2)
VS_NEUT_ACBS = 0.4      # ... matches `annex/valuation.py`'s cached best Annex candidate (`acbs[fac] == s`)
VS_NEUT_COST_FLOOR = 40.0  # Authority floor for neutral fallback cost scaling in `vs_rank` (avoids 0-cost blowup)
VS_NEUT_COST_REF = 100.0   # Authority reference cost (100 Au -> neutral scale 1.0)


def vs_post(fb, b, cx, fac, ve, t, kind, val):
    """Member `fac` posts `val` (an f64 register) as its power for the strike on village `ve` (kind: bkstate.VS_FREE / VS_GATH / VS_SENT / VS_ARR)."""
    mv, mvv, mvt = kind
    df = fb.dyn(fac)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mv), df, fb.dyn(val))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mvv), df, fb.dyn(ve))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, mvt), df, fb.dyn(t))


def vs_clear_kind(fb, b, cx, fac, kind, df=None):
    """Remove member `fac`'s entries from one strike map tuple (`VS_FREE`, `VS_GATH`, `VS_SENT`, `VS_ARR`, `VS_WALK`, `VS_MEM`, `VS_OFFER`, `VS_WAIT`)."""
    df = fb.dyn(fac) if df is None else fb.dyn(df)
    _clear_maps(fb, cx, df, kind)


def vs_withdraw(fb, b, cx, fac, drop_offer=True, df=None):
    """Cleanly withdraw member `fac`'s strike commitments and strength posts so partners stop crediting it on the very next pass."""
    df = fb.dyn(fac) if df is None else fb.dyn(df)
    names = (*bks.VS_MEM, *bks.VS_FREE, *bks.VS_GATH, *bks.VS_SENT, *bks.VS_ARR, *bks.VS_WALK, *bks.VS_JOIN, *bks.VS_WAIT)
    if drop_offer:
        names = (*names, *bks.VS_OFFER)
    _clear_maps(fb, cx, df, names)


def vs_credit(fb, b, cx, st, t, fac, ve, kind, dst, wmx=None, late=None, roster=None):
    """dst (f64 register) = the sum of other members' revalidated fresh posts (`kind`) for village `ve`.
    Revalidates:
      1) current ownership of `ve` (`vo = get_owner(ve)`: non-null, not `fac`, alive via `get_mainBase`, `fac` at war with `vo`);
      2) coalition target still matches `ve` if `VS_VIL[vo]` is set (invalidates on coalition target change);
      3) contributor `g` is alive (`get_mainBase(g)` non-null), not `fac`, not `vo`, not at war with `fac`, and STILL at war with `vo`;
      4) contributor's active commitment (`VS_MEM`) still names `ve` and is fresh (`0 <= age <= VS_FRESH`: invalidates on withdrawal,
         target change, or expiry);
      5) post itself names `ve`, is fresh (`0 <= age <= VS_FRESH`), and is strictly > 0.
    `roster` records each unreserved contributor's walk. `wmx` holds the longest of these and our own.
    `late` = `(cond_bool, kind1)` or `(cond_bool, kind1, kind2)`: when `cond_bool` is true, reads `kind1` (and independently adds `kind2`
    if given, e.g. `VS_ARR` + `VS_SENT` after launch). A partner still waiting for its departure contributes only reserved power."""
    u = _uid('vsc')
    f0, f_fresh = b.const('f64', 0), b.const('f64', VS_FRESH)
    fb.op('Mov', dst=dst, src=f0)
    fb.op('JNull', reg=ve, offset=u + 'd')
    vo = b.call('ent.Entity.get_owner', ve)
    fb.op('JNull', reg=vo, offset=u + 'd')
    fb.op('JEq', a=vo, b=fac, offset=u + 'd')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', vo), offset=u + 'd')  # owner eliminated
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, vo), offset=u + 'd')  # we are at peace with current owner
    # if the coalition target map for `vo` names a different village, `ve` is stale (target changed)
    ent = fb.reg(cx.t('ent.Entity'))
    cv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_VIL), fb.dyn(vo))
    fb.op('JNull', reg=cv, offset=u + 'cv')
    fb.op('SafeCast', dst=ent, src=cv)
    fb.op('JNotEq', a=ent, b=ve, offset=u + 'd')
    fb.label(u + 'cv')
    mv, mvv, mvt = (_global_map(fb, b, cx, n) for n in kind)
    has2 = late is not None and len(late) == 3
    if has2:
        mv2, mvv2, mvt2 = (_global_map(fb, b, cx, n) for n in late[2])
    if late is not None:
        fb.op('JFalse', cond=late[0], offset=u + 'k')
        for r_, n_ in zip((mv, mvv, mvt), late[1]):
            fb.op('Mov', dst=r_, src=_global_map(fb, b, cx, n_))
        fb.label(u + 'k')
    mm, mmt = (_global_map(fb, b, cx, n) for n in bks.VS_MEM)
    offered = _global_map(fb, b, cx, bks.VS_OFFER[0])
    if wmx is not None:
        mw, mwt = (_global_map(fb, b, cx, n) for n in bks.VS_WALK)
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=fs, offset=u + 'd')
    k, q, age = fb.reg(cx.t('i32')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=k, b=b.field(fs, 'length'), offset=u + 'd')
    g = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, k), 'ent.Faction')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=g, offset=u + 'l')
    fb.op('JEq', a=g, b=fac, offset=u + 'l')
    fb.op('JEq', a=g, b=vo, offset=u + 'l')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', g), offset=u + 'l')  # contributor eliminated
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, g), offset=u + 'l')  # hostile to us
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, g, vo), offset=u + 'l')  # contributor at peace with current owner
    g_d = fb.dyn(g)
    # The village can change hands while both its old and new owners are enemies.
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', offered, g_d), b=fb.dyn(vo), offset=u + 'l')
    # contributor's active commitment (`VS_MEM`) must still name `ve` and be fresh (invalidates withdrawal, target change, expiry)
    cm = b.call('haxe.ds.ObjectMap.get', mm, g_d)
    fb.op('JNull', reg=cm, offset=u + 'l')
    fb.op('SafeCast', dst=ent, src=cm)
    fb.op('JNotEq', a=ent, b=ve, offset=u + 'l')
    _age(fb, b, cx, mmt, g_d, t, u + 'l', dst=age)
    fb.op('JSLt', a=age, b=f0, offset=u + 'l')
    fb.op('JSGt', a=age, b=f_fresh, offset=u + 'l')
    if roster is not None or late is not None:
        reserved_power(fb, b, cx, g_d, ve, vo, t, dst, late[0] if late else None, f_fresh, u + 'l')
    # primary kind (`kind`, or `late[1]` when `late[0]` is true)
    nxt1 = u + 's2' if has2 else u + 'l'
    gv = b.call('haxe.ds.ObjectMap.get', mvv, g_d)
    fb.op('JNull', reg=gv, offset=nxt1)
    fb.op('SafeCast', dst=ent, src=gv)
    fb.op('JNotEq', a=ent, b=ve, offset=nxt1)
    _age(fb, b, cx, mvt, g_d, t, nxt1, dst=age)
    fb.op('JSLt', a=age, b=f0, offset=nxt1)
    fb.op('JSGt', a=age, b=f_fresh, offset=nxt1)
    _map_val(fb, b, cx, mv, g_d, nxt1, dst=q)
    fb.op('JSLte', a=q, b=f0, offset=nxt1)
    if wmx is not None:
        # A walk from an earlier gathering cannot set this attack's timing.
        walk_age = _age(fb, b, cx, mwt, g_d, t, nxt1)
        fb.op('JNotEq', a=walk_age, b=age, offset=nxt1)
        walk = _map_val(fb, b, cx, mw, g_d, nxt1)
        b.call('haxe.ds.ObjectMap.set', roster, g_d, fb.dyn(walk))
        fb.op('JSLte', a=walk, b=wmx, offset=u + 'count')
        fb.op('Mov', dst=wmx, src=walk)
        fb.label(u + 'count')
    fb.op('Add', dst=dst, a=dst, b=q)
    if has2:
        fb.label(u + 's2')
        fb.op('JFalse', cond=late[0], offset=u + 'l')
        gv2 = b.call('haxe.ds.ObjectMap.get', mvv2, g_d)
        fb.op('JNull', reg=gv2, offset=u + 'l')
        fb.op('SafeCast', dst=ent, src=gv2)
        fb.op('JNotEq', a=ent, b=ve, offset=u + 'l')
        _age(fb, b, cx, mvt2, g_d, t, u + 'l', dst=age)
        fb.op('JSLt', a=age, b=f0, offset=u + 'l')
        fb.op('JSGt', a=age, b=f_fresh, offset=u + 'l')
        _map_val(fb, b, cx, mv2, g_d, u + 'l', dst=q)
        fb.op('JSLte', a=q, b=f0, offset=u + 'l')
        fb.op('Add', dst=dst, a=dst, b=q)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')


def _emit_vstrike(fb, b, cx, helpers, fac, st, t, ld, be, lo, cpm, npc, vsm, done, no):
    """Level-1 pass of `build_bk_campaign`: sets `ld` (the leader), `be` (the strike village V), `lo`, `cpm`, `npc` and `vsm` and jumps to
    `done` (the campaign's own base binding is skipped), or withdraws `fac`'s strike posts and jumps to `no` (the plan's own attrition capture runs).
    Target selection compares feasible arrival windows across participants that intentionally posted `VS_OFFER` (public `aimod_ndland` only;
    never queries private orders; war-only partners / humans / vanilla AI are treated as uncertain with a safe independent fallback).
    Fixed labels `vsx_*` (emitted once; the smoke test starts at `vsx_s`)."""
    u = 'vsx_'
    fb.label(u + 's')
    fac_d, t_d = fb.dyn(fac), fb.dyn(t)
    i0 = b.const('i32', 0)
    f0, f1 = b.const('f64', 0), b.const('f64', 1)
    f_fresh, f_ffgo = b.const('f64', VS_FRESH), b.const('f64', BC_FF_GO_T)
    f_skipt, f_stale = b.const('f64', VS_SKIP_T), b.const('f64', VS_STALE_T)
    ldn = _bk_target(fb, b, cx, fac, u + 'no')  # level >= 1 (the caller sends level 1 only): the faction's own leader
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', fac), offset=u + 'no')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', ldn), offset=u + 'no')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, ldn), offset=u + 'no')
    fb.op('JSLt', a=b.field(b.call('ent.Faction.getVillages', fac), 'length'), b=b.const('i32', EARLY_VILLAGES), offset=u + 'no')
    ldn_d = fb.dyn(ldn)
    # post our intentional public coalition offer for `ldn` (humans and vanilla AI never post this)
    om, omt = (_global_map(fb, b, cx, n) for n in bks.VS_OFFER)
    b.call('haxe.ds.ObjectMap.set', om, fac_d, ldn_d)
    b.call('haxe.ds.ObjectMap.set', omt, fac_d, t_d)
    # count active offering participants for `ldn` (including `fac`)
    fs = b.cast(fb.get(st, 'factions', 'array'), 'hl.types.ArrayObj')
    npart, oage = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=npart, src=f1)
    fk = fb.reg(cx.t('i32'))
    fb.op('JNull', reg=fs, offset=u + 'nc')
    fb.op('Mov', dst=fk, src=i0)
    b.loop_head(u + 'nl')
    fb.op('JSGte', a=fk, b=b.field(fs, 'length'), offset=u + 'nc')
    fg = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, fk), 'ent.Faction')
    fb.op('Incr', dst=fk)
    fb.op('JNull', reg=fg, offset=u + 'nl')
    fb.op('JEq', a=fg, b=fac, offset=u + 'nl')
    fb.op('JEq', a=fg, b=ldn, offset=u + 'nl')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', fg), offset=u + 'nl')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, fg), offset=u + 'nl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fg, ldn), offset=u + 'nl')
    fg_d = fb.dyn(fg)
    ov = b.call('haxe.ds.ObjectMap.get', om, fg_d)
    fb.op('JNull', reg=ov, offset=u + 'nl')
    fb.op('JNotEq', a=b.cast(ov, 'ent.Faction'), b=ldn, offset=u + 'nl')
    _age(fb, b, cx, omt, fg_d, t, u + 'nl', dst=oage)
    fb.op('JSLt', a=oage, b=f0, offset=u + 'nl')
    fb.op('JSGt', a=oage, b=f_fresh, offset=u + 'nl')
    fb.op('Add', dst=npart, a=npart, b=f1)
    fb.op('JAlways', offset=u + 'nl')
    fb.label(u + 'nc')
    vm, vtm, vnm = (_global_map(fb, b, cx, n) for n in (bks.VS_VIL, bks.VS_VIL_T, bks.VS_VIL_N))
    skm, sktm = (_global_map(fb, b, cx, n) for n in bks.VS_SKIP)
    mm, mmt = (_global_map(fb, b, cx, n) for n in bks.VS_MEM)
    fg_m = _fac_map(fb, b, cx, bks.VS_GO, ldn)
    cur, skip, ce = (fb.reg(cx.t('ent.Entity')) for _ in range(3))
    fb.op('Null', dst=cur)
    fb.op('Null', dst=skip)
    cv = b.call('haxe.ds.ObjectMap.get', vm, ldn_d)
    fb.op('JNull', reg=cv, offset=u + 'pk')
    fb.op('SafeCast', dst=cur, src=cv)
    fb.op('JNull', reg=cur, offset=u + 'pk')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', cur), b=ldn, offset=u + 'pk')  # lost (or Liberated): the next one
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', cur, fac), offset=u + 'pk')
    current = b.cast(cur, 'ent.Structure')
    _skip_raider_occupation(fb, b, fac, current, u + 'sk')
    occ_uncontested_mine(fb, b, cx, helpers, fac, current, u + 'sk')  # >=3 healthy guards + low threat: roll onto next village
    # a live siege of V by us or by a living partner (at war with the leader, not with us) keeps V and restarts its clock: a structure has one
    # besieging faction (REVERSING "Siege of a main base"), so the strike's siege is somebody's, whoever's order or pack it is, and the others back
    # it (muster fs loop, `vs_back`); a stale clock must not swap V under the one siege that runs
    vsg = b.field(current, 'siege')
    fb.op('JNull', reg=vsg, offset=u + 'ns')
    bf = b.field(vsg, 'besiegingFaction')
    fb.op('JNull', reg=bf, offset=u + 'ns')
    fb.op('JEq', a=bf, b=fac, offset=u + 'ls')
    fb.op('JEq', a=bf, b=ldn, offset=u + 'ns')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', bf), offset=u + 'ns')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, bf, ldn), offset=u + 'ns')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, bf), offset=u + 'ns')
    fb.label(u + 'ls')
    b.call('haxe.ds.ObjectMap.set', vtm, ldn_d, t_d)
    fb.op('JAlways', offset=u + 'use')
    fb.label(u + 'ns')
    cur_d = fb.dyn(cur)
    # if `fac` skipped `cur` after a bounded wait and no launch or other valid partner is active on `cur`, rotate `cur`
    skv = b.call('haxe.ds.ObjectMap.get', skm, fac_d)
    fb.op('JNull', reg=skv, offset=u + 'rchk')
    fb.op('JNotEq', a=b.cast(skv, 'ent.Entity'), b=cur, offset=u + 'rchk')
    _age(fb, b, cx, sktm, fac_d, t, u + 'rchk', dst=oage)
    fb.op('JSLt', a=oage, b=f0, offset=u + 'rchk')
    fb.op('JSGte', a=oage, b=f_skipt, offset=u + 'rchk')
    # keep `cur` if a pack launch is live on it
    lga0 = _age(fb, b, cx, fg_m, cur_d, t, u + 'skm')
    fb.op('JSLt', a=lga0, b=f0, offset=u + 'skm')
    fb.op('JSLt', a=lga0, b=f_ffgo, offset=u + 'rchk')
    fb.label(u + 'skm')
    # keep `cur` if another valid partner still commits `VS_MEM` to it; else rotate away from `cur`
    fb.op('JNull', reg=fs, offset=u + 'sk')
    fb.op('Mov', dst=fk, src=i0)
    b.loop_head(u + 'ml')
    fb.op('JSGte', a=fk, b=b.field(fs, 'length'), offset=u + 'sk')
    mg = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, fk), 'ent.Faction')
    fb.op('Incr', dst=fk)
    fb.op('JNull', reg=mg, offset=u + 'ml')
    fb.op('JEq', a=mg, b=fac, offset=u + 'ml')
    fb.op('JEq', a=mg, b=ldn, offset=u + 'ml')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', mg), offset=u + 'ml')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, mg), offset=u + 'ml')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, mg, ldn), offset=u + 'ml')
    mg_d = fb.dyn(mg)
    mv0 = b.call('haxe.ds.ObjectMap.get', mm, mg_d)
    fb.op('JNull', reg=mv0, offset=u + 'ml')
    fb.op('JNotEq', a=b.cast(mv0, 'ent.Entity'), b=cur, offset=u + 'ml')
    _age(fb, b, cx, mmt, mg_d, t, u + 'ml', dst=oage)
    fb.op('JSLt', a=oage, b=f0, offset=u + 'ml')
    fb.op('JSGt', a=oage, b=f_fresh, offset=u + 'ml')
    fb.op('JAlways', offset=u + 'rchk')  # another valid partner still runs on `cur`
    fb.label(u + 'rchk')
    # if a new offering partner joined before any pack launch on `cur` (`npart > VS_VIL_N`), re-evaluate arrival windows across all participants
    prevn = _map_val(fb, b, cx, vnm, ldn_d, u + 'st')
    fb.op('JSLte', a=npart, b=prevn, offset=u + 'st')
    lga1 = _age(fb, b, cx, fg_m, cur_d, t, u + 'pk')
    fb.op('JSLt', a=lga1, b=f0, offset=u + 'pk')
    fb.op('JSGte', a=lga1, b=f_ffgo, offset=u + 'pk')  # no live launch: re-evaluate with all offering partners
    fb.label(u + 'st')
    pgo = _age(fb, b, cx, vtm, ldn_d, t, u + 'use')
    fb.op('JSLt', a=pgo, b=f_stale, offset=u + 'use')
    # held VS_STALE_T s: a pack launched on it within that time keeps it, else the next best (this one skipped)
    lga = _age(fb, b, cx, fg_m, cur_d, t, u + 'sk')
    fb.op('JSLt', a=lga, b=f0, offset=u + 'sk')
    fb.op('JSLt', a=lga, b=f_stale, offset=u + 'use')
    fb.label(u + 'sk')
    fb.op('Mov', dst=skip, src=cur)
    fb.label(u + 'pk')
    vl = b.field(st, 'villages')
    fb.op('JNull', reg=vl, offset=u + 'no')
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=i0)
    bkey, key, vhw, dmin, dmax, gd = (fb.reg(cx.t('f64')) for _ in range(6))
    fb.op('Mov', dst=bkey, src=b.const('f64', 1 << 20))
    best = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=best)
    f_hp = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=f_hp, src=b.const('f64', float(HEG_PREF)))
    em_t = fb.reg(cx.t('i32'))
    emit_heg_emerg(fb, b, cx, st, fac, ldn, em_t)
    fb.op('JSLte', a=em_t, b=i0, offset=u + 'nhp')
    fb.op('Mul', dst=f_hp, a=f_hp, b=b.const('f64', 2.0))
    fb.label(u + 'nhp')
    b.loop_head(u + 'vl')
    fb.op('JSGte', a=k, b=b.field(vl, 'length'), offset=u + 'vd')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=s, offset=u + 'vl')
    fb.op('Mov', dst=ce, src=s)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ce), b=ldn, offset=u + 'vl')  # the leader's villages only
    fb.op('JEq', a=ce, b=skip, offset=u + 'vl')
    vz = b.call('ent.Entity.get_zone', ce)
    fb.op('JNull', reg=vz, offset=u + 'vl')
    fb.op('JTrue', cond=b.call('ent.Zone.isDeepDesert', vz), offset=u + 'vl')
    fb.op('JFalse', cond=b.call('ent.Entity.canBeAttacked', ce, fac), offset=u + 'vl')
    _skip_raider_occupation(fb, b, fac, s, u + 'vl')
    occ_uncontested_mine(fb, b, cx, helpers, fac, s, u + 'vl')  # already securely guarded by >=3 units: roll surplus onto next village
    fb.op('Call2', dst=dmin, fun=helpers['ndland'], arg0=fac, arg1=ce)
    fb.op('Mov', dst=dmax, src=dmin)
    # compare feasible arrival windows across active offering partners (`VS_OFFER` + public `aimod_ndland` only; never private orders)
    fb.op('JNull', reg=fs, offset=u + 'fd')
    fb.op('Mov', dst=fk, src=i0)
    b.loop_head(u + 'fl')
    fb.op('JSGte', a=fk, b=b.field(fs, 'length'), offset=u + 'fd')
    pg = b.cast(b.call('hl.types.ArrayObj.getDyn', fs, fk), 'ent.Faction')
    fb.op('Incr', dst=fk)
    fb.op('JNull', reg=pg, offset=u + 'fl')
    fb.op('JEq', a=pg, b=fac, offset=u + 'fl')
    fb.op('JEq', a=pg, b=ldn, offset=u + 'fl')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', pg), offset=u + 'fl')
    fb.op('JTrue', cond=b.call('logic.state.State.areAtWar', st, fac, pg), offset=u + 'fl')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, pg, ldn), offset=u + 'fl')
    pg_d = fb.dyn(pg)
    ov2 = b.call('haxe.ds.ObjectMap.get', om, pg_d)
    fb.op('JNull', reg=ov2, offset=u + 'fl')
    fb.op('JNotEq', a=b.cast(ov2, 'ent.Faction'), b=ldn, offset=u + 'fl')
    _age(fb, b, cx, omt, pg_d, t, u + 'fl', dst=oage)
    fb.op('JSLt', a=oage, b=f0, offset=u + 'fl')
    fb.op('JSGt', a=oage, b=f_fresh, offset=u + 'fl')
    fb.op('Call2', dst=gd, fun=helpers['ndland'], arg0=pg, arg1=ce)
    fb.op('JSGte', a=gd, b=b.const('f64', 1 << 29), offset=u + 'fl')  # unreachable / no structures: ignore
    fb.op('JSGte', a=gd, b=dmin, offset=u + 'f1')
    fb.op('Mov', dst=dmin, src=gd)
    fb.label(u + 'f1')
    fb.op('JSLte', a=gd, b=dmax, offset=u + 'fl')
    fb.op('Mov', dst=dmax, src=gd)
    fb.op('JAlways', offset=u + 'fl')
    fb.label(u + 'fd')
    # key = (dmax + spread) / (1 + HEG_PREF * vheg), plus VS_WIN_PEN if spread > VS_WIN_MAX.
    # Solo / uncertain-partner fallback (no active partner offers): dmax == dmin == d_own, spread == 0 -> exact independent fallback.
    fb.op('Sub', dst=gd, a=dmax, b=dmin)  # spread = dmax - dmin
    fb.op('Add', dst=key, a=dmax, b=gd)
    fb.op('Call1', dst=vhw, fun=helpers['vheg'], arg0=s)
    fb.op('Mul', dst=vhw, a=vhw, b=f_hp)
    fb.op('Add', dst=vhw, a=vhw, b=f1)
    fb.op('SDiv', dst=key, a=key, b=vhw)
    fb.op('JSLte', a=gd, b=b.const('f64', VS_WIN_MAX), offset=u + 'wp')
    fb.op('Add', dst=key, a=key, b=b.const('f64', VS_WIN_PEN))
    fb.label(u + 'wp')
    # deprioritize a village `fac` recently timed out on (`VS_SKIP`) when another leader village exists
    skv2 = b.call('haxe.ds.ObjectMap.get', skm, fac_d)
    fb.op('JNull', reg=skv2, offset=u + 'sp')
    fb.op('JNotEq', a=b.cast(skv2, 'ent.Entity'), b=ce, offset=u + 'sp')
    _age(fb, b, cx, sktm, fac_d, t, u + 'sp', dst=oage)
    fb.op('JSLt', a=oage, b=f0, offset=u + 'sp')
    fb.op('JSGte', a=oage, b=f_skipt, offset=u + 'sp')
    fb.op('Add', dst=key, a=key, b=b.const('f64', VS_SKIP_PEN))
    fb.label(u + 'sp')
    emit_corridor_hazard_pen(fb, b, cx, helpers, fac, ce, key, VS_HAZARD_PEN)
    fb.op('JSGte', a=key, b=bkey, offset=u + 'vl')
    fb.op('Mov', dst=bkey, src=key)
    fb.op('Mov', dst=best, src=ce)
    fb.op('JAlways', offset=u + 'vl')
    fb.label(u + 'vd')
    fb.op('JNull', reg=best, offset=u + 'no')
    fb.op('Mov', dst=cur, src=best)
    b.call('haxe.ds.ObjectMap.set', vm, ldn_d, fb.dyn(cur))
    b.call('haxe.ds.ObjectMap.set', vtm, ldn_d, t_d)
    # the capture's reference point: V, its owner, attrition only, no base binding, never at peace (the leader is at war with us)
    fb.label(u + 'use')
    b.call('haxe.ds.ObjectMap.set', vnm, ldn_d, fb.dyn(npart))
    fb.op('Mov', dst=be, src=cur)
    fb.op('Mov', dst=ld, src=ldn)
    fb.op('Bool', dst=lo, value=True)
    fb.op('Bool', dst=cpm, value=True)
    fb.op('Bool', dst=npc, value=False)
    fb.op('Bool', dst=vsm, value=True)
    # the strike's membership, first thing in the pass (before the scan and its power post): `vs_credit` and `vs_yield` read it.
    # A pass may stop before launch or take a different foothold. Invalidate last
    # pass's strength timestamps now so renewing membership cannot renew those posts.
    fb.op('JNotEq', a=b.call('haxe.ds.ObjectMap.get', mm, fac_d), b=fb.dyn(cur), offset=u + 'reset')
    _age(fb, b, cx, mmt, fac_d, t, u + 'reset', dst=oage)
    fb.op('JSLt', a=oage, b=f0, offset=u + 'reset')
    fb.op('JSLte', a=oage, b=f_fresh, offset=u + 'renew')
    fb.label(u + 'reset')
    _clear_maps(fb, cx, fac_d, (bks.VS_JOIN[0], bks.VS_WAIT[0]))
    fb.label(u + 'renew')
    _clear_maps(fb, cx, fac_d, (bks.VS_FREE[2], bks.VS_GATH[2], bks.VS_ARR[2], bks.VS_SENT[2]))
    b.call('haxe.ds.ObjectMap.set', mm, fac_d, fb.dyn(cur))
    b.call('haxe.ds.ObjectMap.set', mmt, fac_d, t_d)
    _throttle(fb, b, cx, 'bcvsl', fac_d, VS_LOG_T, u + 'lg')
    hw = fb.reg(cx.t('f64'))
    fb.op('Call1', dst=hw, fun=helpers['vheg'], arg0=b.cast(cur, 'ent.Structure'))
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'vstrike'),
                                          ('tf', bks.tgt_kind(fb, b, cx, be)), ('tgt', be), ('hw', hw)])
    fb.label(u + 'lg')
    fb.op('JAlways', offset=done)
    fb.label(u + 'no')
    vs_withdraw(fb, b, cx, fac, df=fac_d)
    fb.op('JAlways', offset=no)


def vs_if(fb, vsm, x, y, target=None, mov=None):
    """In a village strike (`vsm`), when entity x is the strike village y: jump to `target`, or do `mov` = (dst, src) and fall on."""
    skip = _uid('vsi')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JNotEq', a=x, b=y, offset=skip)
    if target is not None:
        fb.op('JAlways', offset=target)
    else:
        fb.op('Mov', dst=mov[0], src=mov[1])
    fb.label(skip)


def vs_leader_vil(fb, vsm, ve, be, owner, ld, target):
    """In a village strike (`vsm`), when `ve` is the strike village `be` OR owned by the leader `ld` (non-null): jump to `target`.
    Any leader village can be Liberated for 0 Authority (stripping Hegemony, Spice, Crafts Workshop, and supply) when Annex cost exceeds
    Authority, and must never be Pillaged (Pillage leaves ownership and workshop intact; 20261219-125941 Fremen g5710-6490 dropped 5-8
    Atreides villages/pass on `ncost`, Smugglers g6070-6365 dropped 100% of reachable Atreides villages on `ncost`)."""
    skip = _uid('vslv')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JEq', a=ve, b=be, offset=target)
    fb.op('JNull', reg=owner, offset=skip)
    fb.op('JEq', a=owner, b=ld, offset=target)
    fb.label(skip)


def vs_skip_check(fb, b, cx, fac, t, vsm, ffc, skip_lbl):
    """Muster candidate loop (after our own siege/occupation shortcut, before `ffl_nb`): in a village strike (`vsm`), skip a candidate `ffc`
    that `fac` recently timed out / released from (`VS_SKIP`, valid for `VS_SKIP_T` s) so the scan immediately reassesses a weaker target."""
    u = _uid('vskp')
    fb.op('JFalse', cond=vsm, offset=u + 'd')
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_SKIP[0]), fb.dyn(fac))
    fb.op('JNull', reg=sv, offset=u + 'd')
    fb.op('JNotEq', a=b.cast(sv, 'ent.Entity'), b=ffc, offset=u + 'd')
    age = _age(fb, b, cx, _global_map(fb, b, cx, bks.VS_SKIP[1]), fac, t, u + 'd')
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=u + 'd')
    fb.op('JSGte', a=age, b=b.const('f64', VS_SKIP_T), offset=u + 'd')
    fb.op('JAlways', offset=skip_lbl)
    fb.label(u + 'd')


def vs_open(fb, b, vsm, ffc, ld, ocap, oce, yes, *, vs2=None, fac=None, cx=None, t=None,
            st=None, helpers=None, new_ids=None, reject=None, tmp=None):
    """Muster candidate loop (direction gate): in a village strike (`vsm`), bypass the direction gate for leader villages
    (0-Authority Liberate), the running capture, and — only outside a Level-2 base campaign (`not vs2`), without an
    active campaign Authority hold (`DENY`), and (during Hegemony Emergency `tier >= 1`) strictly closer to the leader's
    Main Base than `ndland` (`dist(v, lbase) + 120 < ndland`) — neutral villages. Prevents off-axis neutral Authority sinks."""
    skip = _uid('vso')
    fb.op('JFalse', cond=vsm, offset=skip)
    if vs2 is not None and fac is not None and cx is not None:
        fb.op('JFalse', cond=vs2, offset=skip + 'hz')
        fb.op('JFalse', cond=ocap, offset=skip + 'hc')
        fb.op('JEq', a=ffc, b=oce, offset=skip + 'hz')
        fb.label(skip + 'hc')
        emit_corridor_hazard_skip(fb, cx, helpers, fac, ffc, reject or skip, new_ids=new_ids, tmp=tmp)
        fb.label(skip + 'hz')
    o = b.call('ent.Entity.get_owner', ffc)
    fb.op('JEq', a=o, b=ld, offset=yes)
    fb.op('JNotNull', reg=o, offset=skip + 'c')
    if st is not None and helpers is not None and fac is not None and cx is not None:
        fb.op('JFalse', cond=ocap, offset=skip + 'em')
        fb.op('JEq', a=ffc, b=oce, offset=yes)
        fb.label(skip + 'em')
        vs_emerg_neut_block(fb, b, cx, helpers, st, fac, ld, ffc, reject or (skip + 'c'), new_ids=new_ids, tmp=tmp)
    if vs2 is not None:
        fb.op('JTrue', cond=vs2, offset=skip + 'c')
    if fac is not None and cx is not None and t is not None:
        dn = _age(fb, b, cx, _global_map(fb, b, cx, bks.DENY), fac, t, yes)
        fb.op('JSGte', a=dn, b=b.const('f64', DEN_FRESH), offset=yes)
        fb.op('JAlways', offset=skip + 'c')
    else:
        fb.op('JAlways', offset=yes)
    fb.label(skip + 'c')
    fb.op('JFalse', cond=ocap, offset=skip)
    fb.op('JEq', a=ffc, b=oce, offset=yes)
    fb.label(skip)


def _build_vs_neut_w(cx):
    """aimod_vs_neut_w(fac, s, base) -> f64: Authority-scaled desirability for a neutral fallback village in `vs_rank`
    (`base` = `1 + HEG_PREF * aimod_vheg(s)` before `1 / res`):
    - Discovered Spice field (non-SPICE_ANY factions): +VS_NEUT_SPICE1 (`nsp == 0`), +VS_NEUT_SPICE2 (`nsp == 1`),
      +VS_NEUT_SPICE3 (`nsp == 2`);
    - Corrino 1-hop Main Base ring (`Zone.getDistanceToPlayerBase(z, fac, null) == 1`, covers Base #1 and #2):
      +VS_NEUT_COR1;
    - Matches `annex/valuation.py`'s cached best Annex candidate (`acbs[fac] == s`): +VS_NEUT_ACBS;
    - Authority efficiency scaling: divide total desirability by `max(annex_cost, VS_NEUT_COST_FLOOR) / VS_NEUT_COST_REF`
      (skipped when `annex_cost <= 0`).
    Fails safe to `base` inside a trap."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure'), cx.t('f64')], cx.t('f64'))
    b = B(fb)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=2)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    z = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=z, offset='end')
    zi = b.const('i32', 0)
    kd = b.field(0, 'kind')
    # 1. Discovered Spice field (non-SPICE_ANY factions): strongly reward nsp < 2, moderately nsp == 2
    fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', z, fb.dyn(0)), offset='sp_d')
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', z), offset='sp_d')
    fb.op('JNull', reg=kd, offset='sp_chk')
    for nm in SPICE_ANY:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(nm))), b=zi, offset='sp_d')
    fb.label('sp_chk')
    nsp = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nsp, src=b.const('i32', 1))
    nsd = fb.get(0, 'cacheData', 'numSpiceVillages')
    fb.op('JNull', reg=nsd, offset='sp_n')
    fb.op('SafeCast', dst=nsp, src=nsd)
    fb.label('sp_n')
    fb.op('JSGt', a=nsp, b=zi, offset='sp_1')
    fb.op('Add', dst=res, a=res, b=b.const('f64', float(VS_NEUT_SPICE1)))
    fb.op('JAlways', offset='sp_d')
    fb.label('sp_1')
    fb.op('JNotEq', a=nsp, b=b.const('i32', 1), offset='sp_2')
    fb.op('Add', dst=res, a=res, b=b.const('f64', float(VS_NEUT_SPICE2)))
    fb.op('JAlways', offset='sp_d')
    fb.label('sp_2')
    fb.op('JNotEq', a=nsp, b=b.const('i32', 2), offset='sp_d')
    fb.op('Add', dst=res, a=res, b=b.const('f64', float(VS_NEUT_SPICE3)))
    fb.label('sp_d')
    # 2. Corrino 1-hop Main Base ring (Zone.getDistanceToPlayerBase == 1 covers Base #1 and #2 natively)
    fb.op('JNull', reg=kd, offset='cor_d')
    fb.op('JNotEq', a=b.call('String.__compare', kd, fb.dyn(fb.string('Corrino'))), b=zi, offset='cor_d')
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    hops = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=hops, fun=gdb.findex.value, arg0=z, arg1=0, arg2=gnull)
    fb.op('JNotEq', a=hops, b=b.const('i32', 1), offset='cor_d')
    fb.op('Add', dst=res, a=res, b=b.const('f64', float(VS_NEUT_COR1)))
    fb.label('cor_d')
    # 3. Cached Annex valuation best (`acbs[fac] == s`, stamped by `annex/valuation.py`)
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=1)
    bsv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'acbs'), fb.dyn(0))
    fb.op('JNull', reg=bsv, offset='ac_d')
    fb.op('JNotEq', a=b.cast(bsv, 'ent.Entity'), b=se, offset='ac_d')
    fb.op('Add', dst=res, a=res, b=b.const('f64', float(VS_NEUT_ACBS)))
    fb.label('ac_d')
    # 4. Authority efficiency: scale desirability by VS_NEUT_COST_REF / max(annex_cost, VS_NEUT_COST_FLOOR)
    cst = _annex_cost(fb, b, cx, 1, 0)
    fb.op('JSLte', a=cst, b=b.const('f64', 0), offset='end')
    cfl = b.const('f64', float(VS_NEUT_COST_FLOOR))
    fb.op('JSGte', a=cst, b=cfl, offset='ac_sc')
    fb.op('Mov', dst=cst, src=cfl)
    fb.label('ac_sc')
    fb.op('Mul', dst=res, a=res, b=b.const('f64', float(VS_NEUT_COST_REF)))
    fb.op('SDiv', dst=res, a=res, b=cst)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    return fb.build()


def vs_rank(fb, b, cx, helpers, vsm, ffc, ffs, ld, be, ffdb, ffq, *, fac=None, new_ids=None):
    """Muster candidate loop, strike pass: a neutral village or a village of the leader other than V ranks by its
    Hegemony weight (and, for neutral fallbacks when `fac` is passed, Spice / Corrino 1-hop / Annex-best strategic
    weight divided by Authority cost scale `max(cost, VS_NEUT_COST_FLOOR) / VS_NEUT_COST_REF`:
    `1 / ((1 + HEG_PREF * aimod_vheg + neutral_w) * VS_NEUT_COST_REF / max(cost, VS_NEUT_COST_FLOOR))`,
    with distance to V as the tie), after V (-1) and before every step / foothold of the plain ranking (`vs_open`).
    Enemy leader village ranking stays untouched."""
    skip = _uid('vsk')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JEq', a=ffc, b=be, offset=skip)
    o = b.call('ent.Entity.get_owner', ffc)
    fb.op('JNull', reg=o, offset=skip + 'o')
    fb.op('JNotEq', a=o, b=ld, offset=skip)
    fb.label(skip + 'o')
    f1 = b.const('f64', 1)
    tie = fb.reg(cx.t('f64'))
    hp = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hp, src=b.const('f64', float(HEG_PREF)))
    if fac is not None:
        emt = fb.reg(cx.t('i32'))
        heg_emerg_tier(fb, cx, helpers, _state(fb, b, cx), fac, ld, emt, new_ids=new_ids)
        fb.op('JSLte', a=emt, b=b.const('i32', 0), offset=skip + 'he')
        fb.op('Mul', dst=hp, a=hp, b=b.const('f64', 2.0))
        fb.label(skip + 'he')
    fb.op('Call1', dst=ffq, fun=helpers['vheg'], arg0=ffs)
    fb.op('Mul', dst=ffq, a=ffq, b=hp)
    fb.op('Add', dst=ffq, a=ffq, b=f1)
    if fac is not None:
        fb.op('JNotNull', reg=o, offset=skip + 'nw')
        key = '_vs_neut_w'
        if key not in helpers:
            helpers[key] = _build_vs_neut_w(cx)
        if new_ids is not None:
            new_ids.add(helpers[key])
        fb.op('Call3', dst=tie, fun=helpers[key], arg0=fac, arg1=ffs, arg2=ffq)
        fb.op('Mov', dst=ffq, src=tie)
        fb.label(skip + 'nw')
    fb.op('SDiv', dst=ffq, a=f1, b=ffq)
    fb.op('SDiv', dst=tie, a=ffdb, b=b.const('f64', 1000000))
    fb.op('Add', dst=ffq, a=ffq, b=tie)
    if fac is not None:
        emit_corridor_hazard_pen(fb, b, cx, helpers, fac, ffc, ffq, VS_RANK_HAZARD_PEN, new_ids=new_ids)
    fb.label(skip)


def vs_back(fb, b, cx, fac, vsm, x, fsv, n, nxt, rejected):
    """Muster, backing a partner's siege of the leader's village `fsv` (the fs loop; the pick ended `footx` why 1), army `x`: in a village strike
    (`vsm`) an army within BC_DR_AT of it gets ArmySiege on it at the capture's cadence (idle: BC_DR_T, busy: BC_DR_BUSY_T) and the muster's
    loop goes on at `nxt`; `n` (i32 register) counts it as sent. Outside a strike, and farther out, nothing here: the walk to the ring follows."""
    skip = _uid('vsb')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', x), offset=skip)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, fsv), b=b.const('f64', BC_DR_AT), offset=skip)
    _keep_village_siege(fb, b, cx, fac, x, fsv, nxt)
    fb.op('JNull', reg=b.call('ent.Entity.getActionDesc', x), offset=skip + 'i')  # idle: now; busy: every BC_DR_BUSY_T
    _throttle(fb, b, cx, 'bcffb', x, BC_DR_BUSY_T, nxt)
    fb.label(skip + 'i')
    _throttle(fb, b, cx, 'bcffs', x, BC_DR_T, nxt)
    e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=e, src=x)
    _if_rejected(fb, b, cx, _do_on(fb, b, cx, e, 'ArmySiege', fsv, fac), rejected)
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset=nxt)
    fb.label(skip)


def vs_turret(fb, b, cx, helpers, fac, tgt, ffh, fftu):
    """ffh += the turret cover at `tgt` (`aimod_cover`: the turrets / guns of the factions at war with `fac` within COVER_R of it, the village's
    own included, fog applied); fftu = that cover."""
    ne, na, nf = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('hl.types.ArrayObj')), fb.reg(cx.t('bool'))
    fb.op('Null', dst=ne)
    fb.op('Null', dst=na)
    fb.op('Bool', dst=nf, value=False)
    fb.op('CallN', dst=fftu, fun=helpers['cover'], args=[fac, tgt, ne, nf, na])
    fb.op('Add', dst=ffh, a=ffh, b=fftu)


def vs_power(fb, b, cx, st, t, fac, vsm, tgt, be, ffh, ffq, ffp, ffjc, *, ld=None, helpers=None, new_ids=None):
    """The power test of a leader village in a village strike (`vsm && (tgt == be || owner == ld)`): the bar is
    `vs_bar_k` x `ffh` (1.15 solo, 1.20 coalition, 0.85 Tier 1 / 0.65 Tier 2 Hegemony Emergency — never 1.50).
    For the shared strike village `tgt == be`, ours is posted as `VS_FREE`, live launch caps the bar at `VS_KEEP_K`
    without raising a lower emergency bar, and partners' revalidated credit joins `ffp` (`ffjc` = their sum)."""
    skip = _uid('vsp')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JEq', a=tgt, b=be, offset=skip + 'm')
    if ld is None:
        fb.op('JAlways', offset=skip)
    else:
        vno = b.call('ent.Entity.get_owner', tgt)
        fb.op('JNull', reg=vno, offset=skip)
        fb.op('JNotEq', a=vno, b=ld, offset=skip)
    fb.label(skip + 'm')
    vsk = fb.reg(cx.t('f64'))
    vs_bar_k(fb, b, cx, helpers, st, fac, tgt, vsk, bk_press=BK_PRESS, solo_k=BC_FF_K_SOLO, new_ids=new_ids)
    fb.op('Mul', dst=ffq, a=ffh, b=vsk)
    fb.op('JNotEq', a=tgt, b=be, offset=skip)
    vs_post(fb, b, cx, fac, tgt, t, bks.VS_FREE, ffp)
    lau = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=lau, value=False)
    ga = bks.foot_go_age(fb, b, cx, fac, tgt, t, skip + 'l')
    fb.op('JSGt', a=ga, b=b.const('f64', BC_FF_GO_T), offset=skip + 'l')
    fb.op('Bool', dst=lau, value=True)
    fb.op('Mul', dst=vsk, a=ffh, b=b.const('f64', float(VS_KEEP_K)))
    fb.op('JSLte', a=ffq, b=vsk, offset=skip + 'l')
    fb.op('Mov', dst=ffq, src=vsk)
    fb.label(skip + 'l')
    vs_credit(fb, b, cx, st, t, fac, tgt, bks.VS_FREE, ffjc, late=(lau, bks.VS_ARR, bks.VS_SENT))
    fb.op('Add', dst=ffp, a=ffp, b=ffjc)
    fb.label(skip)


def vs_held(fb, b, cx, helpers, fac, vsm, village, be, ffgo, t, my, mlen, pw, members, held):
    """Post accepted members at V and on the way separately. Before launch only the ring counts.
    After launch or when backing a partner, count members within BC_DR_AT and reinforcements
    within VS_ARR_T seconds. Entry already invalidated the previous pass's totals."""
    skip = _uid('vsh')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JNull', reg=be, offset=skip)
    fb.op('JNotEq', a=village, b=be, offset=skip)
    sj = fb.reg(cx.t('i32'))
    sarr, ssnt, sd, sw = (fb.reg(cx.t('f64')) for _ in range(4))
    arrived, sent = b.var_i32(0), b.var_i32(0)
    f0 = b.const('f64', 0)
    fb.op('Mov', dst=sarr, src=f0)
    fb.op('Mov', dst=ssnt, src=f0)
    sa = _army_loop(fb, b, my, mlen, sj, skip + 'l', skip + 'd')
    fb.op('JNotNull', reg=b.field(sa, 'harvestComponent'), offset=skip + 'l')
    require_capture_member(fb, b, cx, members, held, sa, be, t, skip + 'l')
    fb.op('Mov', dst=sd, src=b.call('ent.Entity.getDistTo', sa, be))
    fb.op('JSLte', a=sd, b=b.const('f64', BC_AT_RING), offset=skip + 'ar')
    fb.op('JFalse', cond=ffgo, offset=skip + 'l')  # backing an existing siege starts with ffgo true
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', sa), offset=skip + 'l')
    fb.op('JSLte', a=sd, b=b.const('f64', BC_DR_AT), offset=skip + 'ar')
    _walk_s(fb, b, cx, sa, be, sw)
    fb.op('JSGt', a=sw, b=b.const('f64', VS_ARR_T), offset=skip + 'l')
    fb.op('Call1', dst=sw, fun=pw, arg0=sa)
    fb.op('Add', dst=ssnt, a=ssnt, b=sw)
    fb.op('Incr', dst=sent)
    fb.op('JAlways', offset=skip + 'l')
    fb.label(skip + 'ar')
    fb.op('Call1', dst=sw, fun=pw, arg0=sa)
    fb.op('Add', dst=sarr, a=sarr, b=sw)
    fb.op('Incr', dst=arrived)
    fb.op('JAlways', offset=skip + 'l')
    fb.label(skip + 'd')
    vs_post(fb, b, cx, fac, be, t, bks.VS_ARR, sarr)
    vs_post(fb, b, cx, fac, be, t, bks.VS_SENT, ssnt)
    emit_strike_post(fb, b, cx, helpers, fac, be, ffgo, arrived, sent, sarr, ssnt, held)
    fb.label(skip)


def vs_need(fb, b, vsm, ffv, be, ffh, ffcap, ffneed, *, st=None, fac=None, ld=None, helpers=None, new_ids=None):
    """The pick's send cap and launch need in a strike: no cap on the contested enemy strike village V itself
    (`vsm && ffv == be && owner != null`), and `vs_bar_k` x `ffh` launch need for ALL leader villages
    (`vsm && owner == ld`: 1.15 solo, 1.20 coalition, 0.85 Tier 1 / 0.65 Tier 2 Hegemony Emergency — never 1.50)."""
    skip = _uid('vsn')
    cx = fb.cx
    fb.op('JFalse', cond=vsm, offset=skip)
    vno = b.call('ent.Entity.get_owner', ffv)
    fb.op('JNull', reg=vno, offset=skip)
    fb.op('JEq', a=ffv, b=be, offset=skip + 'be')
    if ld is None:
        fb.op('JAlways', offset=skip)
    else:
        fb.op('JNotEq', a=vno, b=ld, offset=skip)
        fb.op('JAlways', offset=skip + 'k')
    fb.label(skip + 'be')
    fb.op('Mov', dst=ffcap, src=b.const('f64', 1 << 30))
    fb.label(skip + 'k')
    vsk = fb.reg(cx.t('f64'))
    vs_bar_k(fb, b, cx, helpers, st, fac, ffv, vsk, bk_press=BK_PRESS, solo_k=BC_FF_K_SOLO, new_ids=new_ids)
    fb.op('Mul', dst=ffneed, a=ffh, b=vsk)
    fb.label(skip)


def vs_launch(fb, b, cx, helpers, st, t, fac, vsm, ffv, be, ffgk, ffneed, dst):
    """dst = the power the pack's launch test reads: ours gathered, plus (strike village) the partners' revalidated fresh gathered posts (`VS_GATH`);
    Freeze departures only for contributors to a successful test. A nonparticipant must gather independently."""
    skip = _uid('vsl')
    gc, wd = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=dst, src=ffgk)
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JNotEq', a=ffv, b=be, offset=skip)
    vs_post(fb, b, cx, fac, ffv, t, bks.VS_GATH, ffgk)
    roster = fb.reg(cx.t('haxe.ds.ObjectMap'))
    fb.op('New', dst=roster)
    fb.op('Call1', dst=fb.reg(cx.t('void')), fun=cx.fn('haxe.ds.$ObjectMap.__constructor__').findex.value, arg0=roster)
    f0 = b.const('f64', 0)
    fb.op('Mov', dst=wd, src=f0)
    fb.op('JSLte', a=ffgk, b=f0, offset=skip + 'w')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.VS_WALK[0]), fac, skip + 'w', dst=wd)
    b.call('haxe.ds.ObjectMap.set', roster, fb.dyn(fac), fb.dyn(wd))
    fb.label(skip + 'w')
    vs_credit(fb, b, cx, st, t, fac, ffv, bks.VS_GATH, gc, wmx=wd, roster=roster)
    fb.op('Add', dst=dst, a=dst, b=gc)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.VS_DLY), fb.dyn(ffv), fb.dyn(wd))
    fb.op('JSLte', a=ffgk, b=f0, offset=skip + 'log')
    fb.op('JSLt', a=dst, b=ffneed, offset=skip + 'log')
    publish_departures(fb, b, cx, st, fac, ffv, t, roster, wd, VS_SHIFT_MAX)
    fb.label(skip + 'log')
    _throttle(fb, b, cx, 'bcvsw2', fac, VS_LOG_T, skip)
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'vswait'), ('tgt', ffv),
                                          ('K', ffgk), ('gc', gc), ('need', ffneed), ('wd', wd)])
    fb.label(skip)


def _walk_s(fb, b, cx, a, ve, w):
    """w (f64 register) = army `a`'s walk to village `ve` in s: its distance less BC_AT_RING over its own speed, clamped as the go's walk times
    are (`go.py` BC_KS_SPD_MIN / MAX x CONTEST_SPD; no reading: the plan's speed). Straight distance, vanilla's ArmySiege walk."""
    u = _uid('vwk')
    q = fb.reg(cx.t('f64'))
    f_smax, f0 = b.const('f64', CONTEST_SPD * BC_KS_SPD_MAX), b.const('f64', 0)
    ref = fb.reg(cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value)
    fb.op('Null', dst=ref)
    fb.op('Mov', dst=q, src=b.call('ent.Unit.getSpeed', a, ref))
    fb.op('JSGte', a=q, b=b.const('f64', CONTEST_SPD * BC_KS_SPD_MIN), offset=u + 'a')
    fb.op('Mov', dst=q, src=b.const('f64', CONTEST_SPD))  # no reading (a stuck army): the plan's speed
    fb.label(u + 'a')
    fb.op('JSLte', a=q, b=f_smax, offset=u + 'b')
    fb.op('Mov', dst=q, src=f_smax)
    fb.label(u + 'b')
    fb.op('Mov', dst=w, src=b.call('ent.Entity.getDistTo', a, ve))
    fb.op('Sub', dst=w, a=w, b=b.const('f64', BC_AT_RING))
    fb.op('JSGte', a=w, b=f0, offset=u + 'c')
    fb.op('Mov', dst=w, src=f0)
    fb.label(u + 'c')
    fb.op('SDiv', dst=w, a=w, b=q)


def require_inbound_walk(fb, b, cx, army, village, skip):
    """Beyond direct siege range, require a live Move into range and the same ETA as a partner's march."""
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', army), offset=skip)
    fb.op('JFalse', cond=b.call('ent.Entity.isInAction', army, fb.string('Move')), offset=skip)
    end = b.call('ent.MobileEntity.getCurrentPathEnd', army)
    fb.op('JNull', reg=end, offset=skip)
    d2, walk = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    _dist2(fb, b, village, b.field(end, 'x'), b.field(end, 'y'), d2, walk)
    fb.op('JSGt', a=d2, b=b.const('f64', BC_DR_AT ** 2), offset=skip)
    _walk_s(fb, b, cx, army, village, walk)
    fb.op('JSGt', a=walk, b=b.const('f64', VS_ARR_T), offset=skip)


def vs_walk(fb, b, cx, fac, t, vsm, a, ve, be):
    """Strike village, inside the launch count's army loop (army `a` is one the pack counts): map `bcvsw` member = the longest walk in s of the
    counted armies to `ve`; the stamp map `bcvswt` restarts the maximum on each new pass."""
    skip = _uid('vsw')
    fb.op('JFalse', cond=vsm, offset=skip)
    fb.op('JNotEq', a=ve, b=be, offset=skip)
    mw, mwt = (_global_map(fb, b, cx, n) for n in bks.VS_WALK)
    w, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fac_d = fb.dyn(fac)
    _walk_s(fb, b, cx, a, ve, w)
    old = b.call('haxe.ds.ObjectMap.get', mwt, fac_d)
    fb.op('JNull', reg=old, offset=skip + 'r')
    fb.op('SafeCast', dst=q, src=old)
    fb.op('JEq', a=q, b=t, offset=skip + 'm')  # this pass's maximum
    fb.label(skip + 'r')
    b.call('haxe.ds.ObjectMap.set', mwt, fac_d, fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', mw, fac_d, fb.dyn(b.const('f64', 0)))
    fb.label(skip + 'm')
    cur = _map_val(fb, b, cx, mw, fac_d, skip + 's')
    fb.op('JSGte', a=cur, b=w, offset=skip)
    fb.label(skip + 's')
    b.call('haxe.ds.ObjectMap.set', mw, fac_d, fb.dyn(w))
    fb.label(skip)


def vs_wait_check(fb, b, cx, helpers, st, t, fac, vsm, vs2, att, ffv, be, ffgo, vsw_sh, ffgk, ffgt, ffneed, my, mlen, bcmc, exit_lbl):
    """Muster bounded-wait gate on the strike village `V` (fixed labels `vs_wt` -> `vs_wt_d`, placed right after `ffg_d`).
    Retains synchronized departure (`VS_JOIN` and base `kdue`/`bcgdu`), bounds waiting by partner viability (`nopartner`), evidence of progress
    (`VS_WAIT_PROG_T` without gathered growth -> `stall`), hard wait cap (`VS_WAIT_MAX_T` -> `timeout`), last useful departure (`KILL_FIT` -> `due`),
    and executable base attacks (`base`). On release: records `VS_SKIP` (except on `base`/`owner`), clears wait timers, withdraws strike posts,
    drops `FOOT_ANNEX`/`FOOT_CLAIM` on `ffv`, releases strike-claimed armies as `SPARE_ARMY` (preserving `MARCH_GO` base marchers), logs `bcamp`
    act `vsrel`, sets `ffv = None`, and exits `att` passes cleanly so the `mu` loop does not re-claim them."""
    u = 'vsw_'
    fb.label('vs_wt')
    fb.op('JFalse', cond=vsm, offset='vs_wt_d')
    fac_d, t_d = fb.dyn(fac), fb.dyn(t)
    wv_m, wt_m, wpt_m, wpk_m = (_global_map(fb, b, cx, n) for n in bks.VS_WAIT)
    fb.op('JNull', reg=ffv, offset=u + 'clr')
    fb.op('JNotEq', a=ffv, b=be, offset=u + 'clr')
    fb.op('JFalse', cond=ffgo, offset=u + 'ck')
    # launched and leaving, or switched away from V: clear pre-launch wait state and continue
    fb.label(u + 'clr')
    vs_clear_kind(fb, b, cx, fac, (*bks.VS_WAIT, bks.VS_JOIN[0]), df=fac_d)
    fb.op('JAlways', offset='vs_wt_d')
    fb.label(u + 'ck')
    ffv_d = fb.dyn(ffv)
    f0 = b.const('f64', 0)
    rwhy = fb.reg(cx.t('String'))
    set_skip = fb.reg(cx.t('bool'))
    wage, q, q2 = (fb.reg(cx.t('f64')) for _ in range(3))
    sb, sn = fb.reg(cx.t('bytes')), fb.reg(cx.t('i32'))
    alloc_fn = cx.fn('$String.__alloc__').findex.value
    fb.op('String', dst=sb, ptr=cx.s(''))
    fb.op('Int', dst=sn, ptr=cx.code.add_i32(0).value)
    fb.op('Call2', dst=rwhy, fun=alloc_fn, arg0=sb, arg1=sn)
    fb.op('Bool', dst=set_skip, value=True)
    fb.op('Mov', dst=wage, src=f0)
    # 1. Preserve any executable base attack (phase >= 1, fresh REACH >= 1 for level-2 `vs2`, or active base `GO_DUE` in Phase 2)
    fb.op('JFalse', cond=vs2, offset=u + 'own')
    fb.op('JFalse', cond=att, offset=u + 'rbase')
    rq = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REACH), fac_d, u + 'cb')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.REACH_T), fac_d, t, u + 'cb', dst=q)
    fb.op('JSLt', a=q, b=f0, offset=u + 'cb')
    fb.op('JSGt', a=q, b=b.const('f64', bks.REACH_FRESH), offset=u + 'cb')
    fb.op('JSGte', a=rq, b=b.const('f64', 1), offset=u + 'rbase')
    fb.label(u + 'cb')
    cbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAMP_BASE), fac_d)
    fb.op('JNull', reg=cbv, offset=u + 'own')
    cbe = b.cast(cbv, 'ent.Entity')
    cph = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PHASE), cbe, u + 'own', typ='i32')
    fb.op('JNotEq', a=cph, b=b.const('i32', 2), offset=u + 'own')
    cbo = b.call('ent.Entity.get_owner', cbe)
    fb.op('JNull', reg=cbo, offset=u + 'own')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, cbo), offset=u + 'own')
    bks.power_post(fb, b, fac_d, fb.dyn(cbe), _global_map(fb, b, cx, bks.P_POST_B),
                   _global_map(fb, b, cx, bks.P_POST_T), t, bks.BC_D_FRESH, q, u + 'own')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PM_POST), fac_d, u + 'own', dst=q)
    fb.op('JSLte', a=q, b=f0, offset=u + 'own')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.GO_DUE), cbe, u + 'own', dst=q)
    fb.op('JSGte', a=q, b=t, offset=u + 'rbase')  # synchronized base go is due: never hold armies on a village strike
    # 2. Revalidate current village owner & war
    fb.label(u + 'own')
    vo = b.call('ent.Entity.get_owner', ffv)
    fb.op('JNull', reg=vo, offset=u + 'rown')
    fb.op('JEq', a=vo, b=fac, offset=u + 'rown')
    fb.op('JNull', reg=b.call('ent.Faction.get_mainBase', vo), offset=u + 'rown')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, vo), offset=u + 'rown')
    # 3. Revalidate coalition target lock
    cv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_VIL), fb.dyn(vo))
    fb.op('JNull', reg=cv, offset=u + 'sh')
    fb.op('JNotEq', a=b.cast(cv, 'ent.Entity'), b=ffv, offset=u + 'rtgt')
    fb.label(u + 'sh')
    # A pack with an agreed departure is already covered by VS_SHIFT_MAX.
    fb.op('JTrue', cond=vsw_sh, offset='vs_wt_d')
    # 4. Pre-launch gathering wait: check whether remaining valid coalition free power can still reach `ffneed`
    vs_credit(fb, b, cx, st, t, fac, ffv, bks.VS_FREE, q)
    fb.op('Mov', dst=q2, src=ffgk)
    ofv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_FREE[1]), fac_d)
    fb.op('JNull', reg=ofv, offset=u + 'of')
    fb.op('JNotEq', a=b.cast(ofv, 'ent.Entity'), b=ffv, offset=u + 'of')
    _age(fb, b, cx, _global_map(fb, b, cx, bks.VS_FREE[2]), fac_d, t, u + 'of', dst=wage)
    fb.op('JSLt', a=wage, b=f0, offset=u + 'of')
    fb.op('JSGt', a=wage, b=b.const('f64', VS_FRESH), offset=u + 'of')
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.VS_FREE[0]), fac_d, u + 'of', dst=q2)
    fb.label(u + 'of')
    fb.op('Add', dst=q, a=q, b=q2)
    fb.op('JSLt', a=q, b=ffneed, offset=u + 'rnp')  # necessary partner gone (peace/eliminated/target/withdrew/expired)
    # Start the clock only on first arrival. If the gathering point empties again,
    # continue checking the original stall and timeout limits.
    wvv = b.call('haxe.ds.ObjectMap.get', wv_m, fac_d)
    fb.op('JNull', reg=wvv, offset=u + 'init')
    fb.op('JNotEq', a=b.cast(wvv, 'ent.Entity'), b=ffv, offset=u + 'init')
    wtv = b.call('haxe.ds.ObjectMap.get', wt_m, fac_d)
    fb.op('JNotNull', reg=wtv, offset=u + 'prg')
    fb.label(u + 'init')
    fb.op('JSLte', a=ffgt, b=f0, offset=u + 'kf')
    b.call('haxe.ds.ObjectMap.set', wv_m, fac_d, ffv_d)
    b.call('haxe.ds.ObjectMap.set', wt_m, fac_d, t_d)
    b.call('haxe.ds.ObjectMap.set', wpt_m, fac_d, t_d)
    b.call('haxe.ds.ObjectMap.set', wpk_m, fac_d, fb.dyn(ffgt))
    fb.op('JAlways', offset=u + 'kf')
    fb.label(u + 'prg')
    fb.op('Mov', dst=q, src=f0)
    _map_val(fb, b, cx, wpk_m, fac_d, u + 'pkd', dst=q)
    fb.label(u + 'pkd')
    fb.op('Add', dst=q2, a=q, b=b.const('f64', VS_WAIT_MIN_GROW))
    fb.op('JSLt', a=ffgt, b=q2, offset=u + 'np')
    b.call('haxe.ds.ObjectMap.set', wpk_m, fac_d, fb.dyn(ffgt))
    b.call('haxe.ds.ObjectMap.set', wpt_m, fac_d, t_d)
    fb.label(u + 'np')
    # progress timeout (`VS_WAIT_PROG_T` without growth)
    _age(fb, b, cx, wpt_m, fac_d, t, u + 'tm', dst=q)
    fb.op('JSGte', a=q, b=b.const('f64', VS_WAIT_PROG_T), offset=u + 'rst')
    fb.label(u + 'tm')
    # hard wait cap (`VS_WAIT_MAX_T`)
    _age(fb, b, cx, wt_m, fac_d, t, u + 'kf', dst=q)
    fb.op('JSGte', a=q, b=b.const('f64', VS_WAIT_MAX_T), offset=u + 'rto')
    fb.label(u + 'kf')
    # last useful departure against `KILL_FIT` (if posted for `fac`)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.KILL_FIT), fac_d, 'vs_wt_d', dst=q)
    fb.op('Mov', dst=q2, src=f0)
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.VS_DLY), ffv_d, u + 'kd', dst=q2)
    fb.label(u + 'kd')
    fb.op('Add', dst=q2, a=t, b=q2)
    fb.op('JSGte', a=q2, b=q, offset=u + 'rdue')
    fb.op('JAlways', offset='vs_wt_d')
    # reason dispatchers (reuse `sb`, `sn` directly into `rwhy`)
    for lab, name, sk in ((u + 'rbase', 'base', False), (u + 'rown', 'owner', False), (u + 'rtgt', 'target', True),
                          (u + 'rnp', 'nopartner', True), (u + 'rst', 'stall', True), (u + 'rto', 'timeout', True),
                          (u + 'rdue', 'due', True)):
        fb.label(lab)
        fb.op('String', dst=sb, ptr=cx.s(name))
        fb.op('Int', dst=sn, ptr=cx.code.add_i32(len(name.encode('utf-16-le')) // 2).value)
        fb.op('Call2', dst=rwhy, fun=alloc_fn, arg0=sb, arg1=sn)
        fb.op('Bool', dst=set_skip, value=sk)
        fb.op('JAlways', offset=u + 'rel')
    # clean release path: withdraw posts, record VS_SKIP, free capture claims as SPARE_ARMY, preserve base marchers
    fb.label(u + 'rel')
    fb.op('Mov', dst=wage, src=f0)
    _age(fb, b, cx, wt_m, fac_d, t, u + 'wa', dst=wage)
    fb.label(u + 'wa')
    fb.op('JFalse', cond=set_skip, offset=u + 'nsk')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.VS_SKIP[0]), fac_d, ffv_d)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.VS_SKIP[1]), fac_d, t_d)
    fb.label(u + 'nsk')
    _clear_maps(fb, cx, fac_d, (*bks.VS_WAIT, *bks.VS_MEM, *bks.VS_FREE, *bks.VS_GATH, *bks.VS_SENT, *bks.VS_ARR,
                                *bks.VS_WALK, *bks.VS_OFFER, *bks.VS_JOIN))
    # clear our FOOT_ANNEX / FOOT_CLAIM on `ffv` so `ocap` doesn't force `ffv` back next pass
    fam = _global_map(fb, b, cx, bks.FOOT_ANNEX)
    fav = b.call('haxe.ds.ObjectMap.get', fam, fac_d)
    fb.op('JNull', reg=fav, offset=u + 'fa')
    fb.op('JNotEq', a=b.cast(fav, 'ent.Entity'), b=ffv, offset=u + 'fa')
    b.call('haxe.ds.ObjectMap.remove', fam, fac_d)
    fb.label(u + 'fa')
    fcm = _global_map(fb, b, cx, bks.FOOT_CLAIM)
    fcv = b.call('haxe.ds.ObjectMap.get', fcm, ffv_d)
    fb.op('JNull', reg=fcv, offset=u + 'fc')
    fb.op('JNotEq', a=b.cast(fcv, 'ent.Faction'), b=fac, offset=u + 'fc')
    b.call('haxe.ds.ObjectMap.remove', fcm, ffv_d)
    fb.label(u + 'fc')
    # release strike-claimed armies cleanly as SPARE_ARMY while preserving any MARCH_GO protected base marcher
    nrel = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nrel, src=b.const('i32', 0))
    fb.op('JNull', reg=my, offset=u + 'ad')
    rj = fb.reg(cx.t('i32'))
    capm = _global_map(fb, b, cx, bks.CAPTURE_TARGET)
    mgm = _global_map(fb, b, cx, bks.MARCH_GO)
    spm = _global_map(fb, b, cx, bks.SPARE_ARMY)
    tkpm, tktm = _global_map(fb, b, cx, 'tkp'), _global_map(fb, b, cx, 'tkt')
    ra = _army_loop(fb, b, my, mlen, rj, u + 'al', u + 'ad')
    ra_d = fb.dyn(ra)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', mgm, ra_d), offset=u + 'al')  # preserve base marcher
    cv_a = b.call('haxe.ds.ObjectMap.get', capm, ra_d)
    fb.op('JNull', reg=cv_a, offset=u + 'ac')
    fb.op('JNotEq', a=b.cast(cv_a, 'ent.Entity'), b=ffv, offset=u + 'al')
    b.call('haxe.ds.ObjectMap.remove', capm, ra_d)
    fb.op('JAlways', offset=u + 'ar')
    fb.label(u + 'ac')
    fb.op('JFalse', cond=att, offset=u + 'al')
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', bcmc, ra_d), offset=u + 'al')
    fb.label(u + 'ar')
    b.call('haxe.ds.ObjectMap.remove', bcmc, ra_d)
    b.call('haxe.ds.ObjectMap.set', spm, ra_d, t_d)
    tkv = b.call('haxe.ds.ObjectMap.get', tkpm, ra_d)
    fb.op('JNull', reg=tkv, offset=u + 'at')
    fb.op('SafeCast', dst=q, src=tkv)
    fb.op('JSGt', a=q, b=b.const('f64', P_RALLY), offset=u + 'at')
    b.call('haxe.ds.ObjectMap.remove', tkpm, ra_d)
    b.call('haxe.ds.ObjectMap.remove', tktm, ra_d)
    fb.label(u + 'at')
    fb.op('Incr', dst=nrel)
    fb.op('JAlways', offset=u + 'al')
    fb.label(u + 'ad')
    _throttle(fb, b, cx, 'bcvsrl', fac_d, VS_LOG_T, u + 'lg')
    _log_ev(fb, b, cx, helpers, 'bcamp', [('f', fb.get(fac, 'kind')), ('vd', bks.plan_did(fb, b, cx, fac)), ('act', 'vsrel'), ('tgt', ffv),
                                          ('why', rwhy), ('age', wage), ('K', ffgk), ('need', ffneed), ('n', fb.dyn(nrel))])
    fb.label(u + 'lg')
    fb.op('Null', dst=ffv)
    fb.op('JTrue', cond=att, offset=exit_lbl)  # attrition strike: exit pass without re-claiming armies in `mu`
    fb.label('vs_wt_d')


def vs_released(fb, b, cx, t, vo, ve, yes):
    """Raid (the `foot` hold): jump to `yes` when the strike on village `ve` of leader `vo` is not live, so the raid holds off it no longer.
    V is held against the raids (`bcffc`) for the pack that launches on it; a pack that never launched stays out of the raid's way no longer than
    one siege plus the walk: V picked, and no launch (`bcvsgo`) on it, for BC_FF_GO_T + the longest gathered walk (`bcvsd`) s."""
    skip = _uid('vsr')
    rl = fb.reg(cx.t('f64'))
    fb.op('JNull', reg=vo, offset=skip)
    vv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_VIL), fb.dyn(vo))
    fb.op('JNull', reg=vv, offset=skip)
    fb.op('JNotEq', a=b.cast(vv, 'ent.Entity'), b=ve, offset=skip)
    fb.op('Mov', dst=rl, src=b.const('f64', BC_FF_GO_T))
    wd = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_DLY), fb.dyn(ve))
    fb.op('JNull', reg=wd, offset=skip + 'p')
    q = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=q, src=wd)
    fb.op('Add', dst=rl, a=rl, b=q)
    fb.label(skip + 'p')
    pa = _age(fb, b, cx, _global_map(fb, b, cx, bks.VS_VIL_T), vo, t, skip)
    fb.op('JSLt', a=pa, b=rl, offset=skip)
    ga = _age(fb, b, cx, _fac_map(fb, b, cx, bks.VS_GO, vo), ve, t, yes)
    fb.op('JSLt', a=ga, b=b.const('f64', 0), offset=yes)
    fb.op('JSGte', a=ga, b=rl, offset=yes)
    fb.label(skip)


def vs_xthrottle(fb, b, cx, fac, vs2, period, skip):
    """The `footx` row's throttle: once per `period` s per faction, and its own turn (map `bcffxv`) for the second run of a level-2 pass (`vs2`): the
    first run's row of the same pass took the faction's turn, so the second run's ending (V refused on power / reach, no candidate) left no row."""
    u = _uid('vsk')
    fb.op('JTrue', cond=vs2, offset=u + 'v')
    _throttle(fb, b, cx, 'bcffxx', fac, period, skip)
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'v')
    _throttle(fb, b, cx, 'bcffxv', fac, period, skip)
    fb.label(u + 'd')


def vs_l2(fb, b, cx, fac, t, att, lo, vsm, vs2, ffnk, *, st=None, ld=None, ph=None, spo=None, spq=None, pm=None, dd=None, kill_bar=None, fsv=None, my=None, mlen=None, helpers=None, new_ids=None, void=None):
    """Muster, phase 0 (attrition: `att` true) of a level-2 member whose foothold pick ended with no village — or
    phase 1 under `mode: press` (`PRESS_CUT`) when slow-muster release has set `spq <= 0` with `Pm < kill_bar` and
    no viable foothold save (`ffnk <= 0` or `DENY` absent): take the leader's strike village V rather than idle."""
    skip = _uid('vsq')
    fb.op('JTrue', cond=lo, offset=skip)
    fb.op('JTrue', cond=vsm, offset=skip)
    fb.op('JTrue', cond=vs2, offset=skip)
    if fsv is not None:
        fb.op('JNotNull', reg=fsv, offset=skip)
    if all(r is not None for r in (ph, spo, spq, pm, kill_bar)):
        fb.op('JTrue', cond=att, offset=skip + 'p0')
        fb.op('JNotEq', a=ph, b=b.const('i32', 1), offset=skip)
        fb.op('JFalse', cond=spo, offset=skip)
        fb.op('JSGt', a=spq, b=b.const('f64', 0), offset=skip)
        fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PRESS_CUT), fb.dyn(fac)), offset=skip)
        fb.op('JSLte', a=kill_bar, b=b.const('f64', 0), offset=skip)
        fb.op('JSGte', a=pm, b=kill_bar, offset=skip)
        fb.op('JSLte', a=ffnk, b=b.const('f64', 0), offset=skip + 'p1k')
        fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.DENY), fb.dyn(fac)), offset=skip)
        fb.label(skip + 'p1k')
        if my is not None and mlen is not None:
            fid = emit_vs_l2_spare(cx)
            if new_ids is not None:
                new_ids.add(fid)
            fb.op('Call3', dst=fb.reg(cx.t('void')) if void is None else void, fun=fid, arg0=my, arg1=mlen, arg2=t)
        fb.op('JAlways', offset=skip + 'hr')
        fb.label(skip + 'p0')
    else:
        fb.op('JFalse', cond=att, offset=skip)  # phase 0 only: never hijack a muster/go/regroup base attack
    fb.op('JSLte', a=ffnk, b=b.const('f64', 0), offset=skip + 'nk')
    if ld is None:
        fb.op('JAlways', offset=skip)
    else:
        et = fb.reg(cx.t('i32'))
        vic_emerg_tier(fb, cx, helpers, st, fac, ld, et, new_ids=new_ids)
        fb.op('JSLte', a=et, b=b.const('i32', 0), offset=skip)
    fb.label(skip + 'nk')
    cbv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAMP_BASE), fb.dyn(fac))
    fb.op('JNull', reg=cbv, offset=skip + 'cb')
    cph = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.PHASE), b.cast(cbv, 'ent.Entity'), skip + 'cb', typ='i32')
    fb.op('JSGte', a=cph, b=b.const('i32', 1), offset=skip)  # active base muster/go/regroup: preserve base attack
    fb.label(skip + 'cb')
    rq = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REACH), fac, skip)
    ra = _age(fb, b, cx, _global_map(fb, b, cx, bks.REACH_T), fac, t, skip)
    fb.op('JSGt', a=ra, b=b.const('f64', bks.REACH_FRESH), offset=skip)
    fb.op('JSGte', a=rq, b=b.const('f64', 1), offset=skip)
    if pm is not None and dd is not None:
        emit_p0_stack_preserve(fb, cx, helpers, fac, t, pm, dd, rq, skip, new_ids=new_ids)
    fb.label(skip + 'hr')
    # Home-ring reclaim outranks a level-2 village strike: don't divert Phase-0 armies cross-map when an enemy holds a 1-hop ring village
    hre, hrk = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('String'))
    fb.op('Null', dst=hre)
    fb.op('Null', dst=hrk)
    hrx = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=hrx, fun=build_siege_rally_exempt(cx), arg0=fac, arg1=hre, arg2=hrk)
    fb.op('JEq', a=hrx, b=b.const('i32', 2), offset=skip)
    fb.op('Bool', dst=vs2, value=True)
    fb.op('JAlways', offset='vsx_s')
    fb.label(skip)


def vs_yield(fb, b, cx, fac, t, vo, ve, skip, hold=None, why=None, own=None, their=None, gate=None):
    """Strat press / raid (strat.py, raidlaunch.py): jump to `skip` when faction `fac` is in the coalition village strike on leader `vo` (its
    membership stamp `bcvsm` / `bcvsmt`, posted first in every strike pass, names the leader's strike village) and the village `ve` of that
    leader is not the strike village. Falls through for V itself, for every other owner and for a faction that is not in the strike (or withdrew)."""
    mvv, mvt = (_global_map(fb, b, cx, n) for n in bks.VS_MEM)
    ok = _uid('vsy')
    bq = fb.reg(cx.t('f64'))
    if hold is not None:
        fb.op('JTrue', cond=hold, offset=ok)
    if own is not None:
        if gate is not None:
            fb.op('JFalse', cond=gate, offset=ok + 'g')
        fb.op('Mul', dst=bq, a=their, b=b.const('f64', float(BK_PRESS)))
        fb.op('JSGte', a=own, b=bq, offset=ok)
        fb.label(ok + 'g')
    vv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_VIL), fb.dyn(vo))
    fb.op('JNull', reg=vv, offset=ok)
    pv = b.call('haxe.ds.ObjectMap.get', mvv, fb.dyn(fac))
    fb.op('JNull', reg=pv, offset=ok)
    fb.op('JNotEq', a=b.cast(pv, 'ent.Entity'), b=b.cast(vv, 'ent.Entity'), offset=ok)
    age = _age(fb, b, cx, mvt, fac, t, ok)
    fb.op('JSLt', a=age, b=b.const('f64', 0), offset=ok)
    fb.op('JSGt', a=age, b=b.const('f64', VS_FRESH), offset=ok)
    fb.op('JEq', a=ve, b=b.cast(vv, 'ent.Entity'), offset=ok)
    if why is not None:
        fb.op('Mov', dst=why, src=fb.string('vs'))
    fb.op('JAlways', offset=skip)
    fb.label(ok)


def vs_solo_bait_init(fb, b, cx, fac, be, lo, cpm, ph, dd, dg, mm_, pm, pmo, sbait, yes, *, helpers=None, new_ids=None):
    """Army-First defender-baiting (muster.py `ff_nf`): activates `sbait` + `bcsbt[fac]` whenever `need_bait` holds in
    a level-2 campaign (`not lo`, `not cpm`, `ph in (0, 1)`), both with and without a foothold. Outlined into cached HL
    helper `capkeep._emit_bait_init` (0 extra regs in `build_bk_campaign`; reads `bcsmc` via map for `lo_in` safety)."""
    bait_init(fb, cx, helpers, fac, be, lo, cpm, ph, dd, dg, mm_, pm, pmo, sbait, yes, new_ids=new_ids)


def vs_solo_bait_cand(fb, b, sbait, has_ft, ffc, ld, ffdb, skip, yes, *, cx=None, helpers=None, fac=None, stg=None, be=None, new_ids=None, tmp=None):
    """Muster candidate filter when `sbait` is True: accept front/flank border leader villages (`BC_BAIT_MIN..BC_BAIT_MAX`
    from `be`, owned by `ld`, not behind `be`) to `yes` (`ffl_ft`); when `has_ft` is True reject others to `skip` (`ffl`)."""
    no = _uid('sbc')
    fb.op('JFalse', cond=sbait, offset=no)
    fb.op('JSLt', a=ffdb, b=b.const('f64', BC_BAIT_MIN), offset=no + 'o')
    fb.op('JSGt', a=ffdb, b=b.const('f64', BC_BAIT_MAX), offset=no + 'o')
    vo = b.call('ent.Entity.get_owner', ffc)
    fb.op('JNull', reg=vo, offset=no + 'o')
    fb.op('JNotEq', a=vo, b=ld, offset=no + 'o')
    if helpers is not None and cx is not None:
        emit_behind_base_skip(fb, cx, helpers, fac, stg, be, ffc, skip, new_ids=new_ids, tmp=tmp)
    fb.op('JAlways', offset=yes)
    fb.label(no + 'o')
    fb.op('JTrue', cond=has_ft, offset=skip)
    fb.label(no)


def vs_p0_yield(fb, b, cx, fac, ld, ph, village, t, zero, tmp, p0yld, urg_eta, solo_urg_eta, ann_s, ann_au):
    """Release idle phase-zero armies only when neither capturing nor backing a partner,
    not urgent (`PLAN_ETA > urg_eta` and `REAL_ETA <= 0 or REAL_ETA > solo_urg_eta`), AND either fresh `REACH < 1.0`
    (base not yet reachable/ready for Phase 1) OR (`structs < ann_s` and `Authority >= ann_au`)."""
    u = _uid('p0y')
    fac_d, ld_d = fb.dyn(fac), fb.dyn(ld)
    fb.op('Bool', dst=p0yld, value=False)
    fb.op('JNotEq', a=ph, b=b.const('i32', 0), offset=u + 'd')
    fb.op('JNotNull', reg=village, offset=u + 'd')
    p0ev = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PLAN_ETA), ld_d)
    fb.op('JNull', reg=p0ev, offset=u + 'r')
    fb.op('SafeCast', dst=tmp, src=p0ev)
    fb.op('JSLte', a=tmp, b=b.const('f64', urg_eta), offset=u + 'd')
    fb.label(u + 'r')
    p0rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.REAL_ETA), ld_d)
    fb.op('JNull', reg=p0rv, offset=u + 's')
    fb.op('SafeCast', dst=tmp, src=p0rv)
    fb.op('JSLte', a=tmp, b=zero, offset=u + 's')
    fb.op('JSLte', a=tmp, b=b.const('f64', solo_urg_eta), offset=u + 'd')
    fb.label(u + 's')
    rq = _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REACH), fac_d, u + 'a')
    ra = _age(fb, b, cx, _global_map(fb, b, cx, bks.REACH_T), fac_d, t, u + 'a')
    fb.op('JSLt', a=ra, b=zero, offset=u + 'a')
    fb.op('JSGt', a=ra, b=b.const('f64', bks.REACH_FRESH), offset=u + 'a')
    fb.op('JSLt', a=rq, b=b.const('f64', 1), offset=u + 'y')
    fb.label(u + 'a')
    # Also yield P_RALLY in Phase 0 when our best Annex target (`acbs`) is a 1-hop home-ring reclaim or affordable 1-hop/Spice village
    y_e, y_k = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('String'))
    fb.op('Null', dst=y_e)
    fb.op('Null', dst=y_k)
    y_ex = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=y_ex, fun=build_siege_rally_exempt(cx), arg0=fac, arg1=y_e, arg2=y_k)
    fb.op('JSGt', a=y_ex, b=b.const('i32', 0), offset=u + 'y')
    p0s = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=p0s, offset=u + 'd')
    fb.op('JSGte', a=b.field(p0s, 'length'), b=b.const('i32', ann_s), offset=u + 'd')
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)), b=b.const('f64', ann_au), offset=u + 'd')
    fb.label(u + 'y')
    fb.op('Bool', dst=p0yld, value=True)
    fb.label(u + 'd')
