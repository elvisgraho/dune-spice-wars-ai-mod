"""Autonomous Annex focus (docs/AI-POLICY.md "Annex focus"): one village the faction itself leans on while it races its own
Hegemony route, through the hooks the external capture goal already uses (rules/goals.py: map `goalfx`, the score weight
`goalw`, the Authority hold `goalhold`, the held-focus sweep that ends a record when its village is ours or gone).

`aimod_afocus(structures, faction, k, scores)` runs in the Annex target scores after all hard candidate filters
(`areach`, `tension`, `DMZ`, `retry`, `stuck`, `pdrop`) and right before `goalw` (rules/annex/scoring.py).
The objective is `rules/research.py route_objective` (the same predicate as the cheaper-Annex research request): the
faction has a victory response (lead, accelerate, or a member's intervene / disrupt / deny) and its own finish route is heg. Then, in an Annex scan of a faction without a focus, the
best valid candidate (score above 0: 0 is vanilla's invalid target) becomes its focus: a `goalfx` record with rev 0 (an
external goal's revision is 1 or more), weight AFOC_W, expiry AFOC_TTL s. Each later scan:
- an external focus (rev > 0) is never touched;
- our own focus whose village is still a valid candidate is kept and its expiry extended while the objective stands
  (the Authority wait clock hs / hq / hx of the record is kept with it: a refresh is not a new goal); when the objective
  is gone it lapses at its expiry;
- a scan with no valid candidate at all (a supply or retry block) changes nothing; nor does a scan whose list holds no
  enemy village while our focus is one (vanilla's enemy gate, aggressiveness below the Annexation requirement, is shut:
  `_gated`; the list is neutral villages only and judges nothing about an enemy village);
- our own focus whose village is not a candidate while others are (taken, out of reach, DMZ, not attackable) is dropped
  and the best candidate takes its place: only this dependent step is replaced, the objective stays. Exception: an active
  Annex order of ours with units assigned to that village. Vanilla scores a village with its own launch running as
  no target, so that is the Annex under way, not a loss. The record stays untouched (no refresh) and the goal sweep ends
  it: `gfx` st done when the village turns ours, expired at its expiry (live match 20261216-215326: 9 of 10 focuses were
  dropped "gone" at or right after the faction's own launch, so `done` could never be logged).
The victory pass (rules/hegfinish.py `emit_heg_finish`) owns which captures count: per capture slot it writes the village uid
(`vhu1`-`vhu3`) and a verdict (`vhs1`-`vhs3`: 1 counted and saves days, 2 dropped, 3 counted without a saving) next to the
landing time `vhc1`-`vhc3`; this module only reads them, no second scan. A new focus prefers the first valid candidate of
a verdict-1 slot over the best score (why heg, sl the slot, lt its landing game time); a village of a verdict-2 slot is
skipped for new choices. An existing focus gets AFOC_LATE_HOLD seconds before a late verdict can displace it
to avoid reacting to small forecast changes. Among counted villages the first one landing before the faction's next
payable spice tax (map `vhtx`) goes first: it counts for that tax's Hegemony; none such, the first counted. The verdict
covers enemy villages too (their Annex takes 6 days, a special region adds 1000 Hegemony: hegfinish.py). No verdict (no scan
yet, no neighbour village): vanilla's best (why score; the record keeps sl 0). A kept focus with sl 0 is checked again each
scan: once a counted village is a valid candidate it takes over (drop why swap, then set why heg; the same village only
gets its sl set). Rows `afocus` (f, st set / drop, why heg / score / late / gone / swap, sl, tgt village uid, sc its score,
lt landing game time, tx next payable tax game time, 0 none) at each change. Original scores on any error: it only
adds a record, the weight and the hold are the goal hooks'."""
from rules.common import (AFOC_TTL, AFOC_W, B, FB, RES_AUTHORITY, SPICE_ANY, T_STRUCT, _annex_cost,
                          _fac_map, _global_map, _log_ev, _ratio, _state, _uid)
from rules import bkstate as bks
from rules.armyclaims import _bk_target
from rules.research import route_objective
from rules.hegfinish import VH_CAPS, VH_STAT, VH_TAXT, VH_UIDS
from rules.hegvalue import RES_HEGEMONY

AFOC_HEG_FIN = 120.0   # days: `why: heg` counted-slot override only runs when Hegemony finish is genuinely close
AFOC_HEG_MIN = 15000.0 # Hegemony stock threshold for `why: heg` counted-slot override
AFOC_COR1_K = 0.75     # min score ratio for a non-spice, non-1-hop counted slot to replace a Corrino 1-hop village
AFOC_SPEC_AU = 240.0   # Authority floor to preserve/pick an affordable neutral Special Region outside Phase 1/2
AFOC_INFL_GAP = 120.0  # Authority shortfall above which an unaffordable non-special neutral is demoted as inflated
AFOC_INFL_CAP = 420.0  # Absolute Authority cost above which any unaffordable non-special neutral is demoted
AFOC_LATE_HOLD = 120.0 # min age (s) before a focus may be dropped for `why='late'` (hysteresis vs ETA jitter)
AFOC_STALE_T = 360.0   # max unlaunched age (s) before rotating an affordable/superseded focus (`why='stale'`)
AFOC_SKIP_CD = 300.0   # cooldown (s) before a `why='stale'` dropped village may be re-selected as focus


def build_camp_not_striking(cx):
    """aimod_afoc_cfree(fac: ent.Faction) -> bool: True when `fac`'s base-kill campaign is NOT actively in
    Phase 1 (muster) or Phase 2 (go) — i.e., no active campaign, peace, Phase 0 (attrition), or Phase 3 (regroup)."""
    fid = cx.__dict__.get('_afoc_cfree_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='yes')
    bkt = _bk_target(fb, b, cx, 0, 'yes')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, 0, bkt), offset='yes')
    cb = bks.camp_base(fb, b, cx, 0, bkt, 'yes')
    phv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(cb))
    fb.op('JNull', reg=phv, offset='yes')
    ph = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=ph, src=phv)
    fb.op('JEq', a=ph, b=b.const('i32', 1), offset='end')
    fb.op('JEq', a=ph, b=b.const('i32', 2), offset='end')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_afoc_cfree_fid'] = fid
    return fid


def build_neut_spec_aff(cx):
    """aimod_afoc_spec(fac: ent.Faction, e: ent.Entity, au: f64) -> bool: True when `e` is a live, discovered,
    neutral, affordable Special Region (`owner == null`, `z.inf.props.aiWeight >= 20`, `0 < cost <= au`)."""
    fid = cx.__dict__.get('_afoc_spec_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', 1), offset='end')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', 1), offset='end')
    z = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=z, offset='end')
    fb.op('JFalse', cond=b.call('ent.Zone.isDiscovered', z, fb.dyn(0)), offset='end')
    awd = fb.get(z, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=awd, offset='end')
    awf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=awf, src=awd)
    fb.op('JSLt', a=awf, b=b.const('f64', 20), offset='end')
    s = b.as_a(fb.dyn(1), 'ent.Structure', 'end')
    cost = _annex_cost(fb, b, cx, s, 0)
    fb.op('JSLte', a=cost, b=b.const('f64', 0), offset='end')
    fb.op('JSLt', a=2, b=cost, offset='end')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_afoc_spec_fid'] = fid
    return fid


def build_neut_infl_unaff(cx):
    """aimod_afoc_infl(fac: ent.Faction, e: ent.Entity, au: f64) -> bool: True when `e` is a live neutral
    non-Special village whose Annex Authority cost `c` is unaffordable (`au < c`) and heavily inflated
    (`c >= AFOC_INFL_CAP` or `c > au + AFOC_INFL_GAP`). Prevents `afocus` from trapping on pillage-inflated
    neutrals (e.g. `c=500`) whenever cheaper candidates exist."""
    fid = cx.__dict__.get('_afoc_infl_fid')
    if fid is not None:
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', 1), offset='end')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', 1), offset='end')
    z = b.call('ent.Entity.get_zone', 1)
    fb.op('JNull', reg=z, offset='end')
    awd = fb.get(z, 'inf', 'props', 'aiWeight')
    fb.op('JNull', reg=awd, offset='no_spec')
    awf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=awf, src=awd)
    fb.op('JSGte', a=awf, b=b.const('f64', 20), offset='end')
    fb.label('no_spec')
    s = b.as_a(fb.dyn(1), 'ent.Structure', 'end')
    cost = _annex_cost(fb, b, cx, s, 0)
    fb.op('JSLte', a=cost, b=b.const('f64', 0), offset='end')
    fb.op('JSGte', a=2, b=cost, offset='end')
    fb.op('JSGte', a=cost, b=b.const('f64', AFOC_INFL_CAP), offset='yes')
    lim = fb.reg(cx.t('f64'))
    fb.op('Add', dst=lim, a=2, b=b.const('f64', AFOC_INFL_GAP))
    fb.op('JSLte', a=cost, b=lim, offset='end')
    fb.label('yes')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=res)
    fid = fb.build()
    cx.__dict__['_afoc_infl_fid'] = fid
    return fid


def _uid_neut_spec_aff(fb, b, cx, fac, uid, au, no):
    """Fall through when the live village with `__uid == uid` is a neutral affordable Special Region for `fac`
    at Authority `au`, else jump to `no`."""
    head = _uid('afuh')
    vs = b.field(_state(fb, b, cx), 'villages')
    fb.op('JNull', reg=vs, offset=no)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    e = fb.reg(cx.t('ent.Entity'))
    b.loop_head(head)
    fb.op('JSGte', a=i, b=b.field(vs, 'length'), offset=no)
    fb.op('Mov', dst=e, src=b.cast(b.call('hl.types.ArrayObj.getDyn', vs, i), 'ent.Entity'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=head)
    fb.op('JNotEq', a=b.cast(fb.get(e, '__uid'), 'i32'), b=uid, offset=head)
    ok = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=ok, fun=build_neut_spec_aff(cx), arg0=fac, arg1=e, arg2=au)
    fb.op('JFalse', cond=ok, offset=no)


def _heg_urgent(fb, b, cx, fac, allow_camp=None):
    """bool register = True when `fac` is genuinely close to a Hegemony finish (own Hegemony >= AFOC_HEG_MIN or
    Hegemony ETA `bkdh` <= AFOC_HEG_FIN days), and NOT in a level-2 intervene campaign lacking a foothold
    (`PLAN_LEVEL >= 2` with `FOOT_REACH == False`, unless `allow_camp` is True for an affordable neutral Special Region
    outside Phase 1/2). Gates `why: heg` / `hi=1` overrides off mid-game Annex choices."""
    ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ok, value=False)
    yes, done, n_camp = _uid('afhy'), _uid('afhd'), _uid('afhc')
    if allow_camp is not None:
        fb.op('JTrue', cond=allow_camp, offset=n_camp)
    bks.plan_level_below(fb, b, cx, fac, 2, n_camp)
    bks.foot_reach(fb, b, cx, fac, done)
    fb.label(n_camp)
    hv = b.call('ent.Faction.getResource', fac, b.const('i32', RES_HEGEMONY))
    fb.op('JSGte', a=hv, b=b.const('f64', AFOC_HEG_MIN), offset=yes)
    fv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.ROUTE_HEG), fb.dyn(fac))
    fb.op('JNull', reg=fv, offset=done)
    fd = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=fd, src=fv)
    fb.op('JSGt', a=fd, b=b.const('f64', AFOC_HEG_FIN), offset=done)
    fb.label(yes)
    fb.op('Bool', dst=ok, value=True)
    fb.label(done)
    return ok


def _ent_spice(fb, b, cx, ent, no):
    """Jump to `no` unless `ent` is non-null and its zone has Spice."""
    fb.op('JNull', reg=ent, offset=no)
    z = b.call('ent.Entity.get_zone', ent)
    fb.op('JNull', reg=z, offset=no)
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', z), offset=no)


def _ent_cor1(fb, b, cx, fac, ent, gdb, gnull, no):
    """Jump to `no` unless `ent` is non-null and its zone has getDistanceToPlayerBase(fac) == 1."""
    fb.op('JNull', reg=ent, offset=no)
    z = b.call('ent.Entity.get_zone', ent)
    fb.op('JNull', reg=z, offset=no)
    hp = fb.reg(cx.t('i32'))
    fb.op('Call3', dst=hp, fun=gdb.findex.value, arg0=z, arg1=fac, arg2=gnull)
    fb.op('JNotEq', a=hp, b=b.const('i32', 1), offset=no)


def _slots(fb, b, cx, fac):
    """The victory pass's verdict per capture slot (rules/hegfinish.py `vhs1`-`vhs3`, `vhu1`-`vhu3`): [(status, uid)] i32
    registers, status 0 / uid -1 when the slot is absent; the third is the uid only when dropped (else -1). 1 = counted and
    saves days, 2 = dropped (lands after the finish), 3 = counted without a saving."""
    out = []
    for k in range(3):
        s, u, lu = (fb.reg(cx.t('i32')) for _ in range(3))
        fb.op('Mov', dst=s, src=b.const('i32', 0))
        fb.op('Mov', dst=u, src=b.const('i32', -1))
        fb.op('Mov', dst=lu, src=b.const('i32', -1))
        skip = _uid('afs')
        sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_STAT[k]), fb.dyn(fac))
        fb.op('JNull', reg=sv, offset=skip)
        uv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_UIDS[k]), fb.dyn(fac))
        fb.op('JNull', reg=uv, offset=skip)
        fb.op('SafeCast', dst=s, src=sv)
        fb.op('SafeCast', dst=u, src=uv)
        fb.op('JNotEq', a=s, b=b.const('i32', 2), offset=skip)
        fb.op('Mov', dst=lu, src=u)
        fb.label(skip)
        out.append((s, u, lu))
    return out


def _landing(fb, b, cx, fac, k, out):
    """out (f64) = the game time slot k lands (0 when absent)."""
    skip = _uid('afl')
    fb.op('Mov', dst=out, src=b.const('f64', 0))
    v = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_CAPS[k]), fb.dyn(fac))
    fb.op('JNull', reg=v, offset=skip)
    fb.op('SafeCast', dst=out, src=v)
    fb.label(skip)


def _active_annex(fb, b, cx, fac, uid, yes):
    """Protect an actual Annex, including after reload. A retry timestamp also covers aborted and non-Annex orders."""
    no, head = _uid('afln'), _uid('aflh')
    ctl = b.field(fac, 'aiController')
    fb.op('JNull', reg=ctl, offset=no)
    aio = b.field(ctl, 'aiOrders')
    fb.op('JNull', reg=aio, offset=no)
    orders = b.field(aio, 'orders')
    fb.op('JNull', reg=orders, offset=no)
    zero = b.const('i32', 0)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=zero)
    b.loop_head(head)
    fb.op('JSGte', a=i, b=b.field(orders, 'length'), offset=no)
    raw = b.call('hl.types.ArrayObj.getDyn', orders, i)
    fb.op('Incr', dst=i)
    order = b.as_a(raw, 'logic.ai.AIOrder', head)
    target_type = b.field(order, 'targetType')
    fb.op('JNull', reg=target_type, offset=head)
    kind = fb.reg(cx.t('i32'))
    fb.op('EnumIndex', dst=kind, value=target_type)
    fb.op('JNotEq', a=kind, b=b.const('i32', T_STRUCT), offset=head)
    action = b.cast(fb.get(order, 'siegeAction'), 'String')
    fb.op('JNull', reg=action, offset=head)
    fb.op('JNotEq', a=b.call('String.__compare', action, fb.dyn(fb.string('Annex'))), b=zero, offset=head)
    units = b.field(order, 'units')
    fb.op('JNull', reg=units, offset=head)
    fb.op('JSLte', a=b.field(units, 'length'), b=zero, offset=head)
    target = b.as_a(b.call('logic.ai.AIOrder.getTarget', order), 'ent.Entity', head)
    fb.op('JEq', a=b.cast(fb.get(target, '__uid'), 'i32'), b=uid, offset=yes)
    fb.op('JAlways', offset=head)
    fb.label(no)


def _gated(fb, b, cx, uid, n, yes):
    """Jump to `yes` when the live village `uid` (i32) is another faction's and the candidate list (reg 0, length n) holds no
    village of another faction at all; falls through otherwise. Vanilla's tryAnnexation sets allowEnemy=false whenever
    AIMilitary.aggressiveness is below the Annexation requirement (REVERSING getSiegeableVillages), and that value moves
    from one scan to the next: the list is then neutral villages only, so an enemy village's absence says nothing about it
    (live match 20261217-103134, Fremen: lists of 18-20 and of 1 candidate (the one neutral village) alternated scan by
    scan, and the focus was dropped "gone" and re-set at every change: 11 of 19 `gone` drops of 6 matches were at a
    scan with 1-2 candidates). The record then stays untouched like a blocked scan, its expiry and the goal sweep end it."""
    no, vh, lh = _uid('afgn'), _uid('afgv'), _uid('afgl')
    vs = b.field(_state(fb, b, cx), 'villages')
    fb.op('JNull', reg=vs, offset=no)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    e = fb.reg(cx.t('ent.Entity'))
    b.loop_head(vh)
    fb.op('JSGte', a=i, b=b.field(vs, 'length'), offset=no)
    fb.op('Mov', dst=e, src=b.cast(b.call('hl.types.ArrayObj.getDyn', vs, i), 'ent.Entity'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=vh)
    fb.op('JNotEq', a=b.cast(fb.get(e, '__uid'), 'i32'), b=uid, offset=vh)
    ow = b.call('ent.Entity.get_owner', e)
    fb.op('JNull', reg=ow, offset=no)   # neutral: the list holds it whatever the gate
    fb.op('JEq', a=ow, b=1, offset=no)  # ours already: the sweep ends the record
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    b.loop_head(lh)
    fb.op('JSGte', a=i, b=n, offset=yes)   # no enemy village among the candidates: the enemy gate is shut
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset=lh)
    fb.op('Mov', dst=e, src=s)
    lo = b.call('ent.Entity.get_owner', e)
    fb.op('JNull', reg=lo, offset=lh)
    fb.op('JEq', a=lo, b=1, offset=lh)
    fb.label(no)   # an enemy village is a candidate: the gate is open, so this village's absence is real


def _skip_uid(fb, b, cx, skip_map, uid, exp_t):
    """Record `skip_map[e] = exp_t` for the live village with `__uid == uid` (no-op if not found)."""
    done, head = _uid('afsud'), _uid('afsuh')
    vs = b.field(_state(fb, b, cx), 'villages')
    fb.op('JNull', reg=vs, offset=done)
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    e = fb.reg(cx.t('ent.Entity'))
    b.loop_head(head)
    fb.op('JSGte', a=i, b=b.field(vs, 'length'), offset=done)
    fb.op('Mov', dst=e, src=b.cast(b.call('hl.types.ArrayObj.getDyn', vs, i), 'ent.Entity'))
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=e, offset=head)
    fb.op('JNotEq', a=b.cast(fb.get(e, '__uid'), 'i32'), b=uid, offset=head)
    b.call('haxe.ds.ObjectMap.set', skip_map, fb.dyn(e), fb.dyn(exp_t))
    fb.label(done)


def _skip_cooling(fb, b, cx, skip_map, village, now, skip):
    """A rotated village cannot justify dropping a focus until it can actually replace it."""
    ready = _uid('afready')
    until = b.call('haxe.ds.ObjectMap.get', skip_map, fb.dyn(village))
    fb.op('JNull', reg=until, offset=ready)
    fb.op('JSGt', a=b.cast(until, 'f64'), b=now, offset=skip)
    fb.label(ready)


def _scan(fb, b, cx, res, n, head, done, tgt, cnt, found, best, bs, hit=None, late=(),
          spec_only=None, fac=None, au=None, skip_infl=False, skip_map=None, now=None):
    """Loop over the candidates (reg 0): cnt valid ones, `found` the target's score (tgt None: skip), `hit` its entity, best /
    bs the best. `late`: i32 registers of villages the Hegemony estimate dropped; they are skipped (not candidates).
    When `spec_only` (bool reg) is True, only affordable neutral Special Regions are accepted.
    When `skip_infl` is True, unaffordable heavily-inflated non-special neutrals are skipped.
    When `skip_map` is set, villages with `skip_map[e] > now` (stale-drop cooldown) are skipped."""
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    e = fb.reg(cx.t('ent.Entity'))
    sc = fb.reg(cx.t('f64'))
    b.loop_head(head)
    fb.op('JSGte', a=i, b=n, offset=done)
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset=head)
    fb.op('Mov', dst=e, src=s)
    sv = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(e))
    fb.op('JNull', reg=sv, offset=head)
    fb.op('SafeCast', dst=sc, src=sv)
    fb.op('JSLte', a=sc, b=b.const('f64', 0), offset=head)
    for lt in late:
        fb.op('JEq', a=b.cast(fb.get(e, '__uid'), 'i32'), b=lt, offset=head)
    if skip_map is not None:
        _skip_cooling(fb, b, cx, skip_map, e, now, head)
    if spec_only is not None:
        sp_ok = _uid('afsp')
        fb.op('JFalse', cond=spec_only, offset=sp_ok)
        is_sp = fb.reg(cx.t('bool'))
        fb.op('Call3', dst=is_sp, fun=build_neut_spec_aff(cx), arg0=fac, arg1=e, arg2=au)
        fb.op('JFalse', cond=is_sp, offset=head)
        fb.label(sp_ok)
    if skip_infl:
        is_inf = fb.reg(cx.t('bool'))
        fb.op('Call3', dst=is_inf, fun=build_neut_infl_unaff(cx), arg0=fac, arg1=e, arg2=au)
        fb.op('JTrue', cond=is_inf, offset=head)
    fb.op('Add', dst=cnt, a=cnt, b=b.const('f64', 1))
    if tgt is not None:
        nt = _uid('afn')
        fb.op('JNotEq', a=b.cast(fb.get(e, '__uid'), 'i32'), b=tgt, offset=nt)
        fb.op('Mov', dst=found, src=sc)
        if hit is not None:
            fb.op('Mov', dst=hit, src=e)
        fb.label(nt)
    fb.op('JSLte', a=sc, b=bs, offset=head)
    fb.op('Mov', dst=bs, src=sc)
    fb.op('Mov', dst=best, src=e)
    fb.op('JAlways', offset=head)


def build_annex_focus(cx, helpers, new_ids):
    """aimod_afocus(structures, faction, k, scores) -> void for rules/annex/scoring.py (see module doc)."""
    orig = cx.fn('logic.ai.$HScoring.structures')
    ft = cx.code.types[orig.type.value].definition
    args = [a.value for a in ft.args]
    fb = FB(cx, [args[0], args[1], args[2], ft.ret.value], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    zero = b.const('i32', 0)
    guard = fb.try_()
    fb.op('JNotEq', a=b.call('String.__compare', 2, fb.dyn(fb.string('Annex'))), b=zero, offset='end')
    for r in (0, 1, 3):
        fb.op('JNull', reg=r, offset='end')
    now = b.field(_state(fb, b, cx), 'time')
    au = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=au, src=b.call('ent.Faction.getResource', 1, b.const('i32', RES_AUTHORITY)))
    spec_only = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=spec_only, value=False)
    fxm = _global_map(fb, b, cx, 'goalfx')
    afskip = _fac_map(fb, b, cx, 'afskip', 1)
    fx = fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=fx, src=b.call('haxe.ds.ObjectMap.get', fxm, fb.dyn(1)))
    slots = _slots(fb, b, cx, 1)   # the victory pass's verdicts (it owns which captures count)
    n = b.field(0, 'length')
    cnt, found, bs = (fb.reg(cx.t('f64')) for _ in range(3))
    for r in (cnt, found, bs):
        fb.op('Mov', dst=r, src=b.const('f64', 0))
    best = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=best)
    oent = fb.reg(cx.t('ent.Entity'))   # existing sl=0 focus entity & score (protected against weak `why: heg` swaps)
    fb.op('Null', dst=oent)
    osc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=osc, src=b.const('f64', 0))
    swap, otgt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))   # swap 1: a vanilla-scored focus checks for a counted village
    fb.op('Mov', dst=swap, src=b.const('i32', 0))
    fb.op('Mov', dst=otgt, src=b.const('i32', -1))
    taxt = fb.reg(cx.t('f64'))   # game time of the faction's next payable spice tax (0: none)
    fb.op('Mov', dst=taxt, src=b.const('f64', 0))
    tv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_TAXT), fb.dyn(1))
    notx = _uid('aftn')
    fb.op('JNull', reg=tv, offset=notx)
    fb.op('SafeCast', dst=taxt, src=tv)
    fb.label(notx)
    fb.op('JNull', reg=fx, offset='choose')
    rev, tgt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    exp = fb.reg(cx.t('f64'))
    fb.op('DynGet', dst=rev, obj=fx, field=cx.s('rev'))
    fb.op('JSGt', a=rev, b=zero, offset='end')   # an external goal is its owner's
    fb.op('DynGet', dst=tgt, obj=fx, field=cx.s('tgt'))
    fb.op('DynGet', dst=exp, obj=fx, field=cx.s('exp'))
    fb.op('JSGt', a=exp, b=now, offset='mine')
    b.call('haxe.ds.ObjectMap.remove', fxm, fb.dyn(1))   # our own, lapsed
    fb.op('JAlways', offset='choose')
    fb.label('mine')
    st0, fage = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('DynGet', dst=st0, obj=fx, field=cx.s('st'))
    fb.op('Sub', dst=fage, a=now, b=st0)
    # Drop any active `why: heg` (`sl > 0`, `hi = 1`) focus immediately when a level-2 intervene campaign lacks a
    # foothold (`PLAN_LEVEL >= 2` and `FOOT_REACH == False`), BEFORE checking candidate presence (`found > 0`), so
    # rear-corner focuses never survive when absent from the Phase-0 candidate list or during blocked scans.
    # Exception: preserve an affordable neutral Special Region focus when Authority >= AFOC_SPEC_AU (240) and
    # `bkcamp` is not actively striking (Phase 0 / 3).
    sl0 = fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=sl0, obj=fx, field=cx.s('sl'))
    fb.op('JSLte', a=sl0, b=zero, offset='af_mscan')
    bks.plan_level_below(fb, b, cx, 1, 2, 'af_mscan')
    bks.foot_reach(fb, b, cx, 1, 'af_kchk')
    fb.op('JAlways', offset='af_mscan')
    fb.label('af_kchk')
    fb.op('JSLt', a=au, b=b.const('f64', AFOC_SPEC_AU), offset='af_kdrp')
    cfree_m = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=cfree_m, fun=build_camp_not_striking(cx), arg0=1)
    fb.op('JFalse', cond=cfree_m, offset='af_kdrp')
    _uid_neut_spec_aff(fb, b, cx, 1, tgt, au, 'af_kdrp')
    fb.op('JAlways', offset='af_mscan')
    fb.label('af_kdrp')
    b.call('haxe.ds.ObjectMap.remove', fxm, fb.dyn(1))
    _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'drop'), ('why', 'camp'),
                                           ('sl', sl0), ('tgt', tgt)])
    fb.op('JAlways', offset='end')
    fb.label('af_mscan')
    _active_annex(fb, b, cx, 1, tgt, 'end')  # no refresh: capture or expiry ends the record
    _scan(fb, b, cx, 3, n, 'afm', 'afm_d', tgt, cnt, found, best, bs, hit=oent)
    fb.label('afm_d')
    fb.op('JSGt', a=found, b=b.const('f64', 0), offset='keep')
    fb.op('JSLte', a=cnt, b=b.const('f64', 0), offset='end')   # a blocked scan: the record and its wait clock stay
    # Stale autonomous focus: if `goals.py` logged >= 3 consecutive `gfx st=nocand` while valid candidates exist
    # and Authority is hoarded (`au >= AFOC_SPEC_AU`), drop before `_gated` so we rotate to a live target.
    fb.op('JSLt', a=au, b=b.const('f64', AFOC_SPEC_AU), offset='af_nnc')
    ncm = _global_map(fb, b, cx, 'afncnd')
    ncv = b.call('haxe.ds.ObjectMap.get', ncm, fb.dyn(1))
    fb.op('JNull', reg=ncv, offset='af_nnc')
    nci = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=nci, src=ncv)
    fb.op('JSLt', a=nci, b=b.const('i32', 3), offset='af_nnc')
    _skip_uid(fb, b, cx, afskip, tgt, _plus(fb, b, cx, now, AFOC_SKIP_CD))
    b.call('haxe.ds.ObjectMap.remove', ncm, fb.dyn(1))
    b.call('haxe.ds.ObjectMap.remove', fxm, fb.dyn(1))
    _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'drop'), ('why', 'nocand'), ('tgt', tgt), ('sc', found)])
    fb.op('JAlways', offset='choose')
    fb.label('af_nnc')
    # Stale unlaunched focus on a gated/neutral-only scan (`found == 0`, `cnt > 0`, `fage >= AFOC_STALE_T`):
    # rotate off before `_gated` if a viable non-late, non-cooling alternative exists (when hoarding Authority
    # `au >= AFOC_SPEC_AU` or the alternative is affordable), applying `AFOC_SKIP_CD` so the blocked enemy target
    # is not immediately re-picked on the next all-village scan.
    fb.op('JSLt', a=fage, b=b.const('f64', AFOC_STALE_T), offset='af_gate')
    ns_i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ns_i, src=b.const('i32', 0))
    ns_e = fb.reg(cx.t('ent.Entity'))
    ns_sc = fb.reg(cx.t('f64'))
    b.loop_head('af_nsl')
    fb.op('JSGte', a=ns_i, b=n, offset='af_gate')
    ns_s = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, ns_i), 'ent.Structure')
    fb.op('Incr', dst=ns_i)
    fb.op('JNull', reg=ns_s, offset='af_nsl')
    fb.op('Mov', dst=ns_e, src=ns_s)
    fb.op('JEq', a=b.cast(fb.get(ns_e, '__uid'), 'i32'), b=tgt, offset='af_nsl')
    ns_sv = b.call('haxe.ds.ObjectMap.get', 3, fb.dyn(ns_e))
    fb.op('JNull', reg=ns_sv, offset='af_nsl')
    fb.op('SafeCast', dst=ns_sc, src=ns_sv)
    fb.op('JSLte', a=ns_sc, b=b.const('f64', 0), offset='af_nsl')
    for _s, _u, lt_ns in slots:
        fb.op('JEq', a=b.cast(fb.get(ns_e, '__uid'), 'i32'), b=lt_ns, offset='af_nsl')
    _skip_cooling(fb, b, cx, afskip, ns_e, now, 'af_nsl')
    fb.op('JSGte', a=au, b=b.const('f64', AFOC_SPEC_AU), offset='af_nsdrop')
    ns_c = _annex_cost(fb, b, cx, ns_s, 1)
    fb.op('JSLte', a=ns_c, b=b.const('f64', 0), offset='af_nsl')
    fb.op('JSLt', a=au, b=ns_c, offset='af_nsl')
    fb.label('af_nsdrop')
    _skip_uid(fb, b, cx, afskip, tgt, _plus(fb, b, cx, now, AFOC_SKIP_CD))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'afncnd'), fb.dyn(1))
    b.call('haxe.ds.ObjectMap.remove', fxm, fb.dyn(1))
    _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'drop'), ('why', 'stale'),
                                           ('tgt', tgt), ('sc', found), ('age', fage)])
    fb.op('JAlways', offset='choose')
    fb.label('af_gate')
    _gated(fb, b, cx, tgt, n, 'end')   # an enemy village in a list with no enemy village (enemy gate shut): not judged
    b.call('haxe.ds.ObjectMap.remove', fxm, fb.dyn(1))   # the village is no candidate while others are: replace it
    _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'drop'), ('why', 'gone'), ('tgt', tgt), ('sc', found)])
    fb.op('JAlways', offset='choose')
    fb.label('keep')
    # its capture lands after the Hegemony finish (the victory pass dropped it): never wait for it,
    # subject to minimum hold hysteresis (`AFOC_LATE_HOLD`) so late-game ETA jitter does not thrash `drop/late`.
    fb.op('JSLt', a=fage, b=b.const('f64', AFOC_LATE_HOLD), offset='keep_stale')
    ltime = fb.reg(cx.t('f64'))
    for k, (s, u, _lu) in enumerate(slots):
        nk = _uid('afk')
        fb.op('JNotEq', a=s, b=b.const('i32', 2), offset=nk)
        fb.op('JNotEq', a=u, b=tgt, offset=nk)
        b.call('haxe.ds.ObjectMap.remove', fxm, fb.dyn(1))
        _landing(fb, b, cx, 1, k, ltime)
        _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'drop'), ('why', 'late'),
                                               ('sl', b.const('i32', k + 1)), ('tgt', tgt), ('lt', ltime)])
        fb.op('JAlways', offset='choose')
        fb.label(nk)
    fb.label('keep_stale')
    # Rotate an unlaunched focus after AFOC_STALE_T (360 s) when we can already afford it, we are hoarding Authority
    # (`au >= AFOC_SPEC_AU`), it is an enemy village (e.g. blocked by `space|fc`), OR another affordable non-late,
    # non-skipped candidate is ready, provided a valid alternative candidate exists to rotate to.
    fb.op('JNull', reg=oent, offset='keep_infl')
    fb.op('JSLt', a=fage, b=b.const('f64', AFOC_STALE_T), offset='keep_infl')
    st_os = b.as_a(fb.dyn(oent), 'ent.Structure', 'keep_infl')
    st_oc = _annex_cost(fb, b, cx, st_os, 1)
    st_aff = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=st_aff, value=False)
    st_ok, st_na, st_na2 = _uid('afso'), _uid('afsa'), _uid('afsb')
    fb.op('JSGte', a=au, b=b.const('f64', AFOC_SPEC_AU), offset=st_ok)
    st_ow = b.call('ent.Entity.get_owner', oent)
    fb.op('JNull', reg=st_ow, offset=st_na)
    fb.op('JNotEq', a=st_ow, b=1, offset=st_ok)
    fb.label(st_na)
    fb.op('JSLte', a=st_oc, b=b.const('f64', 0), offset=st_na2)
    fb.op('JSLt', a=au, b=st_oc, offset=st_na2)
    fb.label(st_ok)
    fb.op('Bool', dst=st_aff, value=True)
    fb.label(st_na2)
    si_s = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=si_s, src=b.const('i32', 0))
    se_s = fb.reg(cx.t('ent.Entity'))
    ssc_s = fb.reg(cx.t('f64'))
    b.loop_head('keep_sl')
    fb.op('JSGte', a=si_s, b=n, offset='keep_infl')
    ss_s = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, si_s), 'ent.Structure')
    fb.op('Incr', dst=si_s)
    fb.op('JNull', reg=ss_s, offset='keep_sl')
    fb.op('Mov', dst=se_s, src=ss_s)
    fb.op('JEq', a=b.cast(fb.get(se_s, '__uid'), 'i32'), b=tgt, offset='keep_sl')
    ssv_s = b.call('haxe.ds.ObjectMap.get', 3, fb.dyn(se_s))
    fb.op('JNull', reg=ssv_s, offset='keep_sl')
    fb.op('SafeCast', dst=ssc_s, src=ssv_s)
    fb.op('JSLte', a=ssc_s, b=b.const('f64', 0), offset='keep_sl')
    for _s, _u, lt_s in slots:
        fb.op('JEq', a=b.cast(fb.get(se_s, '__uid'), 'i32'), b=lt_s, offset='keep_sl')
    _skip_cooling(fb, b, cx, afskip, se_s, now, 'keep_sl')
    fb.op('JTrue', cond=st_aff, offset='keep_sdrop')
    alt_c = _annex_cost(fb, b, cx, ss_s, 1)
    fb.op('JSLte', a=alt_c, b=b.const('f64', 0), offset='keep_sl')
    fb.op('JSLt', a=au, b=alt_c, offset='keep_sl')
    fb.label('keep_sdrop')
    b.call('haxe.ds.ObjectMap.set', afskip, fb.dyn(oent), fb.dyn(_plus(fb, b, cx, now, AFOC_SKIP_CD)))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'afncnd'), fb.dyn(1))
    b.call('haxe.ds.ObjectMap.remove', fxm, fb.dyn(1))
    _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'drop'), ('why', 'stale'),
                                           ('tgt', tgt), ('sc', found), ('age', fage)])
    fb.op('JAlways', offset='choose')
    fb.label('keep_infl')
    # Drop an existing focus on an unaffordable inflated non-special neutral whenever a non-inflated candidate exists
    fb.op('JNull', reg=oent, offset='keep_ok')
    oinf = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=oinf, fun=build_neut_infl_unaff(cx), arg0=1, arg1=oent, arg2=au)
    fb.op('JFalse', cond=oinf, offset='keep_ok')
    ki_c = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=ki_c, src=b.const('i32', 0))
    ke_c = fb.reg(cx.t('ent.Entity'))
    ksc_c = fb.reg(cx.t('f64'))
    b.loop_head('keep_cl')
    fb.op('JSGte', a=ki_c, b=n, offset='keep_ok')
    ks_c = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, ki_c), 'ent.Structure')
    fb.op('Incr', dst=ki_c)
    fb.op('JNull', reg=ks_c, offset='keep_cl')
    fb.op('Mov', dst=ke_c, src=ks_c)
    ksv_c = b.call('haxe.ds.ObjectMap.get', 3, fb.dyn(ke_c))
    fb.op('JNull', reg=ksv_c, offset='keep_cl')
    fb.op('SafeCast', dst=ksc_c, src=ksv_c)
    fb.op('JSLte', a=ksc_c, b=b.const('f64', 0), offset='keep_cl')
    for _s, _u, lt_k in slots:
        fb.op('JEq', a=b.cast(fb.get(ke_c, '__uid'), 'i32'), b=lt_k, offset='keep_cl')
    _skip_cooling(fb, b, cx, afskip, ke_c, now, 'keep_cl')
    kinf = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=kinf, fun=build_neut_infl_unaff(cx), arg0=1, arg1=ke_c, arg2=au)
    fb.op('JTrue', cond=kinf, offset='keep_cl')
    b.call('haxe.ds.ObjectMap.remove', fxm, fb.dyn(1))
    _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'drop'), ('why', 'cost'),
                                           ('tgt', tgt), ('sc', found)])
    fb.op('JAlways', offset='choose')
    fb.label('keep_ok')
    route_objective(fb, b, cx, 1, 'end')   # objective gone: no refresh, the record lapses
    b.put(fx, 'exp', _plus(fb, b, cx, now, AFOC_TTL))
    # a focus chosen by vanilla's score (sl 0) gives way to a counted village that has appeared since: choose looks
    fb.op('JSGt', a=sl0, b=zero, offset='end')
    fb.op('Mov', dst=swap, src=b.const('i32', 1))
    fb.op('Mov', dst=otgt, src=tgt)
    fb.op('Mov', dst=osc, src=found)
    fb.op('JAlways', offset='choose')
    fb.label('choose')
    route_objective(fb, b, cx, 1, 'end')
    # During Phase-0 `intervene` without foothold reach (`PLAN_LEVEL >= 2` & `FOOT_REACH == False`), do not set a
    # rear-village `afocus` that would hold/burn Authority needed by the campaign's foothold chain — UNLESS
    # Authority >= AFOC_SPEC_AU (240) and `bkcamp` is not actively striking (Phase 0 / 3), in which case only an
    # affordable neutral Special Region may be chosen (`spec_only = True`).
    fb.op('Bool', dst=spec_only, value=False)
    bks.plan_level_below(fb, b, cx, 1, 2, 'af_chok')
    bks.foot_reach(fb, b, cx, 1, 'af_cchk')
    fb.op('JAlways', offset='af_chok')
    fb.label('af_cchk')
    fb.op('JSLt', a=au, b=b.const('f64', AFOC_SPEC_AU), offset='end')
    cfree_c = fb.reg(cx.t('bool'))
    fb.op('Call1', dst=cfree_c, fun=build_camp_not_striking(cx), arg0=1)
    fb.op('JFalse', cond=cfree_c, offset='end')
    fb.op('Bool', dst=spec_only, value=True)
    fb.label('af_chok')
    fb.op('Null', dst=best)   # nothing carries over from the `mine` scan: a village just dropped must not be picked again
    fb.op('Mov', dst=cnt, src=b.const('f64', 0))
    fb.op('Mov', dst=bs, src=b.const('f64', 0))
    _scan(fb, b, cx, 3, n, 'afc', 'afc_d', None, cnt, found, best, bs, late=[lu for _s, _u, lu in slots],
          spec_only=spec_only, fac=1, au=au, skip_infl=True, skip_map=afskip, now=now)
    fb.label('afc_d')
    fb.op('JNotNull', reg=best, offset='afc_ok')
    fb.op('JTrue', cond=spec_only, offset='afc_ok')
    # Fallback when every valid candidate is an unaffordable inflated neutral: pick the cheapest (ties by score)
    # so `afocus` never deadlocks.
    fi_c = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fi_c, src=b.const('i32', 0))
    fe_c = fb.reg(cx.t('ent.Entity'))
    fsc_c = fb.reg(cx.t('f64'))
    fcost_b = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=fcost_b, src=b.const('f64', 1e9))
    b.loop_head('afc_fb')
    fb.op('JSGte', a=fi_c, b=n, offset='afc_ok')
    fs_c = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, fi_c), 'ent.Structure')
    fb.op('Incr', dst=fi_c)
    fb.op('JNull', reg=fs_c, offset='afc_fb')
    fb.op('Mov', dst=fe_c, src=fs_c)
    fsv_c = b.call('haxe.ds.ObjectMap.get', 3, fb.dyn(fe_c))
    fb.op('JNull', reg=fsv_c, offset='afc_fb')
    fb.op('SafeCast', dst=fsc_c, src=fsv_c)
    fb.op('JSLte', a=fsc_c, b=b.const('f64', 0), offset='afc_fb')
    for _s, _u, lt_c in slots:
        fb.op('JEq', a=b.cast(fb.get(fe_c, '__uid'), 'i32'), b=lt_c, offset='afc_fb')
    _skip_cooling(fb, b, cx, afskip, fe_c, now, 'afc_fb')
    fc_c = _annex_cost(fb, b, cx, fs_c, 1)
    fb.op('JSGt', a=fc_c, b=fcost_b, offset='afc_fb')
    fb.op('JSLt', a=fc_c, b=fcost_b, offset='afc_fbt')
    fb.op('JSLte', a=fsc_c, b=bs, offset='afc_fb')
    fb.label('afc_fbt')
    fb.op('Mov', dst=fcost_b, src=fc_c)
    fb.op('Mov', dst=bs, src=fsc_c)
    fb.op('Mov', dst=best, src=fe_c)
    fb.op('JAlways', offset='afc_fb')
    fb.label('afc_ok')
    # a capture the estimate counts (lands before the finish, saves days) is preferred over the best score ONLY when
    # Hegemony is genuinely close (fin <= AFOC_HEG_FIN or own Hegemony >= AFOC_HEG_MIN); never swap off a needed Spice
    # village (nsp < 2, non-SPICE_ANY) onto non-Spice, or off a Corrino 1-hop ring village onto a weak non-1-hop village
    slot = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=slot, src=b.const('i32', 0))
    hit = fb.reg(cx.t('ent.Entity'))
    cnt2, bs2 = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    best2 = fb.reg(cx.t('ent.Entity'))
    ltime = fb.reg(cx.t('f64'))
    fb.op('Null', dst=hit)   # read only after a slot's scan found its village, but set on every path
    fb.op('Mov', dst=ltime, src=b.const('f64', 0))   # logged (lt) only with a slot, else unread
    heg_ok = _heg_urgent(fb, b, cx, 1, allow_camp=spec_only)
    fb.op('JFalse', cond=heg_ok, offset='picked')
    # protection baseline: existing sl=0 focus (`oent`/`osc`) on swap, else highest-scored candidate (`best`/`bs`);
    # Corrino 1-hop guard below ALSO checks `best`/`bs` so a non-1-hop outgoing focus cannot bypass a 1-hop `best`.
    ref_ent = fb.reg(cx.t('ent.Entity'))
    ref_sc = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ref_ent, src=best)
    fb.op('Mov', dst=ref_sc, src=bs)
    rb_s = _uid('afrs')
    fb.op('JEq', a=swap, b=zero, offset=rb_s)
    fb.op('JNull', reg=oent, offset=rb_s)
    fb.op('Mov', dst=ref_ent, src=oent)
    fb.op('Mov', dst=ref_sc, src=osc)
    fb.label(rb_s)
    exempt, is_cor = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=exempt, value=False)
    fb.op('Bool', dst=is_cor, value=False)
    fkd = b.field(1, 'kind')
    kd_d = _uid('afkd')
    fb.op('JNull', reg=fkd, offset=kd_d)
    for nm_ in SPICE_ANY:
        sx_ = _uid('afsx')
        fb.op('JNotEq', a=b.call('String.__compare', fkd, fb.dyn(fb.string(nm_))), b=zero, offset=sx_)
        fb.op('Bool', dst=exempt, value=True)
        fb.label(sx_)
    fb.op('JNotEq', a=b.call('String.__compare', fkd, fb.dyn(fb.string('Corrino'))), b=zero, offset=kd_d)
    fb.op('Bool', dst=is_cor, value=True)
    fb.label(kd_d)
    nsp = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nsp, src=b.const('i32', 1))
    nsd = fb.get(1, 'cacheData', 'numSpiceVillages')
    nsp_d = _uid('afns')
    fb.op('JNull', reg=nsd, offset=nsp_d)
    fb.op('SafeCast', dst=nsp, src=nsd)
    fb.label(nsp_d)
    need_sp = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=need_sp, value=False)
    ns_no = _uid('afnn')
    fb.op('JTrue', cond=exempt, offset=ns_no)
    fb.op('JSGte', a=nsp, b=b.const('i32', 2), offset=ns_no)
    fb.op('Bool', dst=need_sp, value=True)
    fb.label(ns_no)
    gdb = cx.fn('ent.Zone.getDistanceToPlayerBase')
    gnull = fb.reg(cx.code.types[gdb.type.value].definition.args[2].value)
    fb.op('Null', dst=gnull)
    ref_sp, ref_c1 = fb.reg(cx.t('bool')), fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ref_sp, value=False)
    fb.op('Bool', dst=ref_c1, value=False)
    rsp_n = _uid('afrp')
    fb.op('JFalse', cond=need_sp, offset=rsp_n)
    _ent_spice(fb, b, cx, ref_ent, rsp_n)
    fb.op('Bool', dst=ref_sp, value=True)
    fb.label(rsp_n)
    c1_min = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=c1_min, src=b.const('f64', 0))
    rc1_n, bc1_n = _uid('afrc'), _uid('afbc')
    fb.op('JFalse', cond=is_cor, offset=bc1_n)
    _ent_cor1(fb, b, cx, 1, ref_ent, gdb, gnull, rc1_n)
    fb.op('Bool', dst=ref_c1, value=True)
    fb.op('Mul', dst=c1_min, a=ref_sc, b=_ratio(fb, b, AFOC_COR1_K))
    fb.label(rc1_n)
    _ent_cor1(fb, b, cx, 1, best, gdb, gnull, bc1_n)
    fb.op('Bool', dst=ref_c1, value=True)
    bc1_m = fb.reg(cx.t('f64'))
    fb.op('Mul', dst=bc1_m, a=bs, b=_ratio(fb, b, AFOC_COR1_K))
    fb.op('JSLte', a=bc1_m, b=c1_min, offset=bc1_n)
    fb.op('Mov', dst=c1_min, src=bc1_m)
    fb.label(bc1_n)
    # the first slot that is a valid candidate wins; one landing before the faction's next payable tax first (a village that
    # lands before it counts for that tax's Hegemony), when a tax is known
    for pas in (0, 1):
        if pas == 0:
            fb.op('JSLte', a=taxt, b=b.const('f64', 0), offset='afp1')
        else:
            fb.label('afp1')
        for k, (s, u, _lu) in enumerate(slots):
            nk, hd, hdn = _uid('afq'), _uid('afh'), _uid('afd')
            fb.op('JNotEq', a=s, b=b.const('i32', 1), offset=nk)
            if pas == 0:
                _landing(fb, b, cx, 1, k, ltime)
                fb.op('JSGt', a=ltime, b=taxt, offset=nk)
            for r_ in (found, bs2, cnt2):
                fb.op('Mov', dst=r_, src=b.const('f64', 0))
            _scan(fb, b, cx, 3, n, hd, hdn, u, cnt2, found, best2, bs2, hit=hit, skip_map=afskip, now=now)
            fb.label(hdn)
            fb.op('JSLte', a=found, b=b.const('f64', 0), offset=nk)
            sp_sl = _uid('afsl')
            fb.op('JFalse', cond=spec_only, offset=sp_sl)
            sl_sp = fb.reg(cx.t('bool'))
            fb.op('Call3', dst=sl_sp, fun=build_neut_spec_aff(cx), arg0=1, arg1=hit, arg2=au)
            fb.op('JFalse', cond=sl_sp, offset=nk)
            fb.label(sp_sl)
            sl_inf = fb.reg(cx.t('bool'))
            fb.op('Call3', dst=sl_inf, fun=build_neut_infl_unaff(cx), arg0=1, arg1=hit, arg2=au)
            inf_ok = _uid('afio')
            fb.op('JFalse', cond=sl_inf, offset=inf_ok)
            # If every choice is inflated, the cheapest fallback may itself be counted.
            # A different inflated slot must not undo the cost comparison above.
            fb.op('JNotEq', a=hit, b=best, offset=nk)
            fb.label(inf_ok)
            ok_sl, chk_c1, chk_h1 = _uid('afo'), _uid('af1'), _uid('af2')
            fb.op('JFalse', cond=ref_sp, offset=chk_c1)
            _ent_spice(fb, b, cx, hit, nk)               # never swap off Spice #1/#2 onto a non-Spice village
            fb.op('JAlways', offset=ok_sl)
            fb.label(chk_c1)
            fb.op('JFalse', cond=ref_c1, offset=ok_sl)
            fb.op('JFalse', cond=need_sp, offset=chk_h1)
            _ent_spice(fb, b, cx, hit, chk_h1)           # Spice #1/#2 may replace a non-Spice 1-hop village
            fb.op('JAlways', offset=ok_sl)
            fb.label(chk_h1)
            sc_chk = _uid('af3')
            _ent_cor1(fb, b, cx, 1, hit, gdb, gnull, sc_chk)  # another 1-hop village is allowed
            fb.op('JAlways', offset=ok_sl)
            fb.label(sc_chk)
            fb.op('JSLt', a=found, b=c1_min, offset=nk)  # reject weak non-spice, non-1-hop swap over Corrino 1-hop
            fb.label(ok_sl)
            fb.op('Mov', dst=best, src=hit)
            fb.op('Mov', dst=bs, src=found)
            fb.op('Mov', dst=slot, src=b.const('i32', k + 1))
            _landing(fb, b, cx, 1, k, ltime)
            fb.op('JAlways', offset='picked')
            fb.label(nk)
    fb.label('picked')
    fb.op('JNull', reg=best, offset='end')
    uid = b.cast(fb.get(best, '__uid'), 'i32')
    fresh = _uid('aff')
    fb.op('JEq', a=swap, b=zero, offset=fresh)
    fb.op('JSLte', a=slot, b=zero, offset='end')   # no counted village: the vanilla-scored focus stays
    repl = _uid('afr')
    fb.op('JNotEq', a=uid, b=otgt, offset=repl)
    b.put(fx, 'sl', slot)   # the focus village itself is counted now: the same record, marked
    b.put(fx, 'hi', b.const('i32', 1))   # a counted village leads the scan (killplan 070433, see `fresh` below)
    _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'set'), ('why', 'heg'), ('sl', slot),
                                           ('tgt', uid), ('sc', bs), ('lt', ltime), ('tx', taxt)])
    fb.op('JAlways', offset='end')
    fb.label(repl)
    b.call('haxe.ds.ObjectMap.remove', fxm, fb.dyn(1))
    _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'drop'), ('why', 'swap'), ('sl', slot),
                                           ('tgt', otgt)])
    fb.label(fresh)
    rec = fb.reg(cx.t('dynobj'))
    fb.op('New', dst=rec)
    b.put(rec, 'k', fb.string('capture'))
    b.put(rec, 'tgt', uid)
    b.put(rec, 'st', now)
    b.put(rec, 'exp', _plus(fb, b, cx, now, AFOC_TTL))
    b.put(rec, 'rev', b.const('i32', 0))
    b.put(rec, 'sl', slot)   # 0: vanilla's score chose it; else the victory pass's counted slot
    b.put(rec, 'w', _ratio(fb, b, AFOC_W))
    # a village the victory pass counted (slot > 0: it lands in time and saves days) leads the scan like a high external goal
    # (rules/goals.py build_goal_lead: its score goes to GOAL_LEAD x the best of the others). At AFOC_W alone it never won:
    # killplan 070433 Atreides 25.8k g2200-4000 had Aegnih / Birnin as the counted slots (`gfx` boost sc 32-90) while Fremen's
    # Ulval scored 500-597 and was the pick on every scan, refused by the launch gate (`space` fc / rally / defend), so the
    # slot villages (neutral, out of army supply: the Peaceful Annexation fallback of siege.py step 4 takes them) were never
    # asked. No slot (vanilla's score chose it): a lean only.
    hi_ = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=hi_, src=b.const('i32', 0))
    nohi = _uid('afhi')
    fb.op('JSLte', a=slot, b=b.const('i32', 0), offset=nohi)
    fb.op('Mov', dst=hi_, src=b.const('i32', 1))
    fb.label(nohi)
    b.put(rec, 'hi', hi_)
    b.put(rec, 'hs', b.const('f64', 0))   # the hold's progress clock (rules/goals.py _hold_open)
    b.put(rec, 'hq', b.const('f64', 0))
    b.put(rec, 'hx', b.const('i32', 0))
    b.call('haxe.ds.ObjectMap.set', fxm, fb.dyn(1), fb.dyn(rec))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, 'afncnd'), fb.dyn(1))
    plain = _uid('afp')
    fb.op('JSLte', a=slot, b=b.const('i32', 0), offset=plain)
    _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'set'), ('why', 'heg'), ('sl', slot),
                                           ('tgt', uid), ('sc', bs), ('lt', ltime), ('tx', taxt)])
    fb.op('JAlways', offset='end')
    fb.label(plain)
    _log_ev(fb, b, cx, helpers, 'afocus', [('f', fb.get(1, 'kind')), ('st', 'set'), ('why', 'score'), ('tgt', uid), ('sc', bs)])
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid


def _plus(fb, b, cx, now, dt):
    r = fb.reg(cx.t('f64'))
    fb.op('Add', dst=r, a=now, b=b.const('f64', dt))
    return r
