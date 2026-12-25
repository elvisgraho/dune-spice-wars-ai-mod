"""Shared siege windows, forecast bars, and forecast-ratio emitters (launch gate, Hegemony finish, power drop, capture mode)."""
import weakref

from rules.bkstate import H_WIN
from rules.common import _annex_cost, _fc_sides, _ratio, _state, _uid
from rules.hegvalue import RES_HEGEMONY, VH_VILLAGE, _heg_val
from rules.vheg import emit_heg_emerg

SIEGE_ANNEX_S = 180       # s: an enemy Annex / Liberate / Raze takes 6 days (GENERAL.md siege table); the owner's armies come and its
                          # units in the circle pause progress. A Liberate of an Atreides village takes SIEGE_ATR_LIB x longer
                          # (Atreides.md); Smugglers' Stakkanov councillor doubles it for a village with no Smugglers neighbour, which
                          # we cannot see (the owner's councillor is hidden), so that case is not counted
SIEGE_PILLAGE_S = 60      # s: a Pillage takes 2 days
SIEGE_ATR_LIB = 1.1
SIEGE_WALK_S = 100        # s: the walk to the village: match 152618's enemy Annex / Liberate took 261-351 s from order to success, 81-171 s
                          # over the 180 s action (aimod_forecast's armies arrive within the window, so the window is walk + action)
SIEGE_WINDOW_CAP = 90     # s: cap threat-aggregation window (~540u realistic response radius; 280 s = 1,680u summed the whole map and vetoed border attacks)
SIEGE_FC_ENTER = 1.2      # launch bar on the forecast ratio (RAID_FC_ENTER: bolder than ENTER; ours is every army that can be there)
SIEGE_FC_BORDER = 0.85    # ... for Annex / Liberate on an enemy or neutral village touching any active own Main Base (Base #1 or Base #2):
                          # clears 1-hop villages next to our Main Base instead of stalling at fc 82-84% (Match #36 Burnih / Almon, Match #41 Polar Sink)
SIEGE_FC_BORDER_FREE = 0.65  # ... for a 0-Authority (free) neutral village touching any active own Main Base (e.g. WaterSubsidies Polar Sink)
SIEGE_FC_HEG1 = 0.80      # ... for Annex / Liberate on a Hegemony Emergency Tier 1 leader's non-main-base village
SIEGE_FC_HEG2 = 0.65      # ... for Hegemony Emergency Tier 2 (Desperate)
SIEGE_BORDER_R = 230      # straight-line distance to any active own Main Base (paired with 1-hop zone adjacency in fac.mainBases)
SIEGE_FC_FINISH = 0.75    # ... for the FINISHING Annex: our Hegemony + this village's reaches H_WIN, so a capture ends the game and the
                          # stack is spent on it (the fight is lost at worst: armies are re-recruited, the win is not); killplan 052625:
                          # Atreides at 29.3k refused Tab-lab 60 times at 0.5-0.88 and won only at the tax, ~1000 g later
NEUTRAL_FC_T = 90         # s: the window a NEUTRAL village's launch is judged over (walk, militia fight, the 45 s Annex): siege-join's JOIN_FC_T and the
                          # Annex pick's power drop read it, so a neutral candidate the pick keeps is one the launch takes (an enemy village: siege_window)

_PENDING_BAR = weakref.WeakKeyDictionary()  # fb -> (fac, fcbar, kind) when emit_fc_bar precedes emit_fc_ratio without explicit `tgt`


def siege_window(kind, atreides=False):
    """The action window (s) a siege of an owned village is judged over: walk + action capped at SIEGE_WINDOW_CAP (90 s,
    ~540u response radius). The one reader of the three: launch gate 1d (judges the forecast over it, records it per target
    in map `sfw`) and siege-join (rules/join.py: sizes the force over the same window, so the order is sized against the side the gate saw)."""
    if kind == 'Pillage':
        w = SIEGE_WALK_S + SIEGE_PILLAGE_S
    elif kind == 'Liberate' and atreides:
        w = SIEGE_WALK_S + SIEGE_ANNEX_S * SIEGE_ATR_LIB
    else:
        w = SIEGE_WALK_S + SIEGE_ANNEX_S
    return min(w, SIEGE_WINDOW_CAP)


def emit_besieged(fb, b, cx, fac, st, free):
    """Falls through when the structure register `st` is under a siege / occupation of another faction that fac can see; jumps to `free`
    otherwise. checkOrderTerminations cancels a siege order on such a village at once (`tcan` w 7). Only a faction's siege is read
    (a raider's isn't, aimod_sieged) and only in a cell fac sees (REVERSING "Is a siege on another faction's village public?"); fac's
    own siege there is no hindrance."""
    sg = b.field(st, 'siege')
    fb.op('JNull', reg=sg, offset=free)
    fb.op('JFalse', cond=b.field(sg, 'isUnderSiege'), offset=free)
    fb.op('JFalse', cond=b.call('ent.Faction.isInVisibleCell', fac, st), offset=free)
    bf = fb.reg(cx.t('ent.Faction'))
    have = _uid('bsh')
    fb.op('Mov', dst=bf, src=b.field(sg, 'besiegingFaction'))
    fb.op('JNotNull', reg=bf, offset=have)
    fb.op('Mov', dst=bf, src=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg))
    fb.op('JNull', reg=bf, offset=free)
    fb.label(have)
    fb.op('JEq', a=bf, b=fac, offset=free)


def emit_near_main_base(fb, b, cx, fac, tgt, hit):
    """Jump to `hit` when `tgt` (ent.Entity) is within `SIEGE_BORDER_R` (230u) OR 1-hop zone-adjacent to any active
    own Main Base in `fac.mainBases`; falls through otherwise."""
    u = _uid('nmb_')
    done, ml, nl = u + 'd', u + 'ml', u + 'nl'
    zi = b.const('i32', 0)
    fb.op('JNull', reg=tgt, offset=done)
    mbs = b.field(fac, 'mainBases')
    fb.op('JNull', reg=mbs, offset=done)
    tz = b.call('ent.Entity.get_zone', tgt)
    znb = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=znb)
    fb.op('JNull', reg=tz, offset=u + 'nz')
    fb.op('Mov', dst=znb, src=b.field(tz, 'neighbors'))
    fb.label(u + 'nz')
    mi, ni = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    me = fb.reg(cx.t('ent.Entity'))
    r_bor = b.const('f64', SIEGE_BORDER_R)
    fb.op('Mov', dst=mi, src=zi)
    b.loop_head(ml)
    fb.op('JSGte', a=mi, b=b.field(mbs, 'length'), offset=done)
    ms = b.cast(b.call('hl.types.ArrayObj.getDyn', mbs, mi), 'ent.Structure')
    fb.op('Incr', dst=mi)
    fb.op('JNull', reg=ms, offset=ml)
    fb.op('JFalse', cond=b.call('ent.Structure.get_isActiveMainBase', ms), offset=ml)
    fb.op('Mov', dst=me, src=ms)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', me, tgt), b=r_bor, offset=hit)
    fb.op('JNull', reg=tz, offset=ml)
    mz = b.call('ent.Entity.get_zone', me)
    fb.op('JNull', reg=mz, offset=ml)
    fb.op('JEq', a=tz, b=mz, offset=hit)
    fb.op('JNull', reg=znb, offset=ml)
    fb.op('Mov', dst=ni, src=zi)
    b.loop_head(nl)
    fb.op('JSGte', a=ni, b=b.field(znb, 'length'), offset=ml)
    nz = b.cast(b.call('hl.types.ArrayObj.getDyn', znb, ni), 'ent.Zone')
    fb.op('Incr', dst=ni)
    fb.op('JNull', reg=nz, offset=nl)
    fb.op('JEq', a=nz, b=mz, offset=hit)
    fb.op('JAlways', offset=nl)
    fb.label(done)


def _emit_border_relax(fb, b, cx, fac, tgt, kind, fcbar):
    """Lower `fcbar` to `SIEGE_FC_BORDER` (0.85, or `SIEGE_FC_BORDER_FREE` = 0.65 for a 0-Authority neutral village,
    never raising a lower bar such as `SIEGE_FC_FINISH`) when `tgt` is an enemy or neutral non-main-base village
    touching any active own Main Base in `fac.mainBases` (1-hop zone adjacency OR straight distance <= `SIEGE_BORDER_R`)
    and `kind` is Annex / Liberate (or None = Annex)."""
    u = _uid('fcb_')
    done, hit = u + 'd', u + 'h'
    zi = b.const('i32', 0)
    fb.op('JNull', reg=tgt, offset=done)
    if kind is not None:
        ok_k = u + 'k'
        fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Annex'))), b=zi, offset=ok_k)
        fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Liberate'))), b=zi, offset=done)
        fb.label(ok_k)
    ow = b.call('ent.Entity.get_owner', tgt)
    fb.op('JEq', a=ow, b=fac, offset=done)
    ts = b.as_a(tgt, 'ent.Structure', done)
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', ts), offset=done)
    # Hegemony Emergency denial blitz: lower fcbar to 0.80 (Tier 1) / 0.65 (Tier 2) on an emergency enemy's village
    fb.op('JNull', reg=ow, offset=u + 'nh')
    ht = fb.reg(cx.t('i32'))
    emit_heg_emerg(fb, b, cx, _state(fb, b, cx), fac, ow, ht)
    fb.op('JSLte', a=ht, b=zi, offset=u + 'nh')
    hb = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hb, src=_ratio(fb, b, SIEGE_FC_HEG1))
    fb.op('JSLt', a=ht, b=b.const('i32', 2), offset=u + 'hc')
    fb.op('Mov', dst=hb, src=_ratio(fb, b, SIEGE_FC_HEG2))
    fb.label(u + 'hc')
    fb.op('JSLte', a=fcbar, b=hb, offset=u + 'nh')
    fb.op('Mov', dst=fcbar, src=hb)
    fb.label(u + 'nh')
    emit_near_main_base(fb, b, cx, fac, tgt, hit)
    fb.op('JAlways', offset=done)
    fb.label(hit)
    b_bor = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=b_bor, src=_ratio(fb, b, SIEGE_FC_BORDER))
    fb.op('JNotNull', reg=ow, offset=u + 'ba')
    fb.op('JNull', reg=b.field(ts, 'siege'), offset=u + 'ba')
    ac = _annex_cost(fb, b, cx, ts, fac)
    fb.op('JSGt', a=ac, b=b.const('f64', 0), offset=u + 'ba')
    fb.op('Mov', dst=b_bor, src=_ratio(fb, b, SIEGE_FC_BORDER_FREE))
    fb.label(u + 'ba')
    fb.op('JSLte', a=fcbar, b=b_bor, offset=done)
    fb.op('Mov', dst=fcbar, src=b_bor)
    fb.label(done)


def emit_fc_bar(fb, b, cx, fac, kind, fcbar, tgt=None):
    """`fcbar` = the launch bar on the forecast ratio of an Annex / Liberate / Pillage of an enemy village (the launch gate 1d, and
    the Annex pick's power drop, rules/annex/powerdrop.py: one bar for both): SIEGE_FC_ENTER, SIEGE_FC_BORDER (0.85) for Annex /
    Liberate on an enemy village touching any active own Main Base (Base #1 or Base #2), or SIEGE_FC_FINISH for an Annex whose
    village takes our Hegemony to the win (one capture left: the leader's own push, AI-POLICY "Victory plan"; the village's
    special-region bonus is not counted, so it is a floor). `kind` = the siege kind String register, or None for an Annex.
    When `tgt` is omitted, the subsequent `emit_fc_ratio(..., s_e, ...)` on the same `fb` applies the Main-Base border relaxation."""
    zi = b.const('i32', 0)
    fch, fcv = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    done = _uid('fcb')
    fb.op('Mov', dst=fcbar, src=_ratio(fb, b, SIEGE_FC_ENTER))
    if kind is not None:
        fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Annex'))), b=zi, offset=done)
    fb.op('Call2', dst=fch, fun=cx.fn('ent.Faction.getResource').findex.value, arg0=fac, arg1=b.const('i32', RES_HEGEMONY))
    fb.op('Mov', dst=fcv, src=_heg_val(fb, b, cx, fac, 'ControlledRegions', VH_VILLAGE))
    fb.op('Add', dst=fch, a=fch, b=fcv)
    fb.op('JSLt', a=fch, b=b.const('f64', H_WIN), offset=done)
    fb.op('Mov', dst=fcbar, src=_ratio(fb, b, SIEGE_FC_FINISH))
    fb.label(done)
    if tgt is not None:
        _PENDING_BAR.pop(fb, None)
        _emit_border_relax(fb, b, cx, fac, tgt, kind, fcbar)
    else:
        _PENDING_BAR[fb] = (fac, fcbar, kind)


def emit_fc_ratio(fb, b, cx, helpers, fac, s_e, fct, fcr, fco, fcth, missing, pool=None, kind=None, pool_t=None, pub=False):
    """`fcr` = our forecast ratio at the enemy village `s_e` over the window `fct` (rules/forecast.py: every army of ours that can
    be there in time vs the owner's armies, turrets and militia), `fco` / `fcth` its two sides with the joint press (rules/joint.py:
    the other plan members pressing this village count on our side) added: the launch gate 1d and the Annex pick's power drop
    read the same number. Jumps to `missing` when the forecast left no sides. `pool_t` (register): the pool's own time limit when it differs from the window `fct` of the sides (the pool is every army in time within it, counted in full by the forecast). `pool` (register): receives the armies list; `kind` = the siege kind String register (None: Annex). With `pub=True`, performs no private field/claim, order, plan or coalition reads and jumps to `missing` (unknown)."""
    if pub:
        if pool is not None:
            fb.op('Null', dst=pool)
        zero = b.const('f64', 0)
        fb.op('Mov', dst=fcr, src=zero)
        fb.op('Mov', dst=fco, src=zero)
        fb.op('Mov', dst=fcth, src=zero)
        fb.op('JAlways', offset=missing)
        return
    pend = _PENDING_BAR.pop(fb, None)
    if pend is not None and pend[0] == fac:
        _emit_border_relax(fb, b, cx, fac, s_e, pend[2], pend[1])
    fcn = fb.reg(cx.t('hl.types.ArrayObj'))
    fb.op('Null', dst=fcn)
    fct_true = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fct_true, value=True)
    # our side: the pool of a siege order of this kind (rules/fieldable.py: the engine's idle list), not every army that could walk there; null on an
    # error = every army in time, as the forecast reads a null list
    fk = kind
    if fk is None:  # an Annex (the power drop, capture mode)
        fk = fb.reg(cx.t('String'))
        fb.op('Mov', dst=fk, src=fb.string('Annex'))
    fb.op('Call4', dst=fcn, fun=helpers['field'], arg0=fac, arg1=s_e, arg2=fct if pool_t is None else pool_t, arg3=fk)
    if pool is not None:  # the gate's `sfc` row counts it
        fb.op('Mov', dst=pool, src=fcn)
    fb.op('CallN', dst=fcr, fun=helpers['forecast'], args=[fac, s_e, fct, fct_true, fcn])
    _fc_sides(fb, b, cx, fac, fco, fcth, missing)
    fcj = fb.reg(cx.t('f64'))
    nj = _uid('fcj')
    fb.op('Call3', dst=fcj, fun=helpers['joint'], arg0=fac, arg1=s_e, arg2=fct_true)
    fb.op('JSLte', a=fcj, b=b.const('f64', 0), offset=nj)
    fb.op('JSLte', a=fcth, b=b.const('f64', 0), offset=nj)
    fb.op('Add', dst=fco, a=fco, b=fcj)
    fb.op('SDiv', dst=fcr, a=fco, b=fcth)
    fb.label(nj)
