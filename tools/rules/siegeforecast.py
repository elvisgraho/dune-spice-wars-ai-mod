"""Shared siege windows, forecast bars, and forecast-ratio emitters (launch gate, Hegemony finish, power drop, capture mode)."""
from rules.bkstate import H_WIN
from rules.common import _fc_sides, _ratio, _uid
from rules.hegvalue import RES_HEGEMONY, VH_VILLAGE, _heg_val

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
SIEGE_FC_FINISH = 0.75    # ... for the FINISHING Annex: our Hegemony + this village's reaches H_WIN, so a capture ends the game and the
                          # stack is spent on it (the fight is lost at worst: armies are re-recruited, the win is not); killplan 052625:
                          # Atreides at 29.3k refused Tab-lab 60 times at 0.5-0.88 and won only at the tax, ~1000 g later
NEUTRAL_FC_T = 90         # s: the window a NEUTRAL village's launch is judged over (walk, militia fight, the 45 s Annex): siege-join's JOIN_FC_T and the
                          # Annex pick's power drop read it, so a neutral candidate the pick keeps is one the launch takes (an enemy village: siege_window)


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


def emit_fc_bar(fb, b, cx, fac, kind, fcbar):
    """`fcbar` = the launch bar on the forecast ratio of an Annex / Liberate / Pillage of an enemy village (the launch gate 1d, and
    the Annex pick's power drop, rules/annex/powerdrop.py: one bar for both): SIEGE_FC_ENTER, SIEGE_FC_FINISH for an Annex whose
    village takes our Hegemony to the win (one capture left: the leader's own push, AI-POLICY "Victory plan"; the village's
    special-region bonus is not counted, so it is a floor). `kind` = the siege kind String register, or None for an Annex."""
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
