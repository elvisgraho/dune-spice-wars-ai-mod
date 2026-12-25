"""Active defense of our Infiltration Cells against enemy Cell Search investigations (FoW-legal).

Invoked from `assassin.py`'s `Spying.regularUpdate` -> `checkAssassins` wrapper (gated via `gate_site`: vanilla
factions never reach here), throttled every `CELL_DEF_T` (4 s) per faction:
- Hard diplomacy gate: proceeds ONLY when strictly at war (`!State.areAtPeace && State.areAtWar`) with the
  assassination target (`ZERO treason`).
- FoW-legal detection: scans `tgt.zones` for `z.hasInfiltrationCell(fac)` + `v = z.getVillage()` where the engine's
  FoW-legal `v.visibleInvestigatingFaction(fac) == tgt`, and locates a visible (`ent.Entity.isVisibleForFaction`)
  living non-militia non-harvester enemy army `eu` of `tgt` within `CELL_INV_R` (65 u) of `v`.
- Tier 1 (Assassin 1-hit execution): if `!eu.isMechanical()` and `!eu.isHero()`, commits the nearest living
  controllable `Assassin_Trait` army within `CELL_ASN_R` (400 u) (idle, or diverting a `SendAssassin` Assassin when
  only `<= 1` cell remains and `factor >= CELL_ASN_DIV_FAC`, stripping its `SendAssassin` order first).
- Tier 2 (Nearby military disruption): otherwise gathers 1-3 closest healthy (`lifeRatio >= 0.50`, supply >= 35%)
  controllable non-harvester non-militia non-Assassin combat armies within `CELL_DEF_R` (300 u) of `v`, excluding
  `occhold`-pinned guards and armies claimed above `P_CONTEST`. Commits all 1-3 if friendly power >= `0.75 *
  localEnemyPower` (tier 2), or commits the closest 1 unit as an emergency tag if this is the last cell (`ic == 1`)
  and visible investigation progress >= `0.70` (tier 3) so enemy micro's `Override` resets the timer to 0.
- Emits sparse `celldef` row `(f, v, tier, n)` on commit (`tier`: 1 Assassin, 2 Military, 3 Last-cell tag).
"""
from rules.common import *  # noqa: F401,F403
from rules import bkstate as bks
from rules.armyclaims import _claimed
from rules.commands import _do_on, _take_army
from rules.occhold import OCCHOLD_PIN_MAP, OCCHOLD_PIN_TTL

CELL_DEF_T = 4.0         # s: per-faction throttle for cell-search disruption
CELL_INV_R = 65.0        # u: max distance from investigated village to investigating enemy army
CELL_ASN_R = 400.0       # u: max distance for Tier-1 Assassin counter-execution
CELL_ASN_DIV_FAC = 0.45  # min assassination factor to divert a SendAssassin Assassin on last cell (ic <= 1)
CELL_DEF_R = 300.0       # u: max distance from investigated village for Tier-2 military counters
CELL_THREAT_R = 250.0    # u: radius around village for visible local enemy combat power
CELL_DEF_LIFE = 0.50     # min lifeRatio for Tier-2 military counters
CELL_DEF_SUP = 0.35      # min supply ratio for Tier-2 military counters
CELL_DEF_PW_K = 0.75     # min friendlyPower / localEnemyPower ratio to commit Tier-2 military counters
CELL_EMERG_PROG = 0.70   # visible investigation progress floor for last-cell (ic == 1) emergency tag


def _enum_index(cx, enum, ctor):
    for t in cx.code.types:
        try:
            d = t.definition
            if d.name.resolve(cx.code) != enum or not getattr(d, 'constructs', None):
                continue
            return [c.name.resolve(cx.code) for c in d.constructs].index(ctor)
        except (AttributeError, ValueError, IndexError):
            continue
    raise ValueError(f'enum {enum}.{ctor} not found')


def _claim_contest(fb, b, cx, army, now_r):
    """Stamp `tkp = P_CONTEST`, `tkt = now`, `CLAIMED = now` on committed cell-defense army."""
    ad = fb.dyn(army)
    td = fb.dyn(now_r)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'tkp'), ad, fb.dyn(b.const('f64', P_CONTEST)))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'tkt'), ad, td)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.CLAIMED), ad, td)


def build_celldef(cx, helpers, new_ids):
    """Helper `(logic.ai.Spying) -> void`: active FoW-legal defense of Infiltration Cells under enemy investigation."""
    send_asn_i = _enum_index(cx, 'logic.ai.AIOrderType', 'SendAssassin')
    fb = FB(cx, [cx.t('logic.ai.Spying')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fac = b.field(0, 'f')
    fb.op('JNull', reg=fac, offset='end')
    spm = b.call('ent.Faction.get_spyManager', fac)
    fb.op('JNull', reg=spm, offset='end')
    fb.op('JFalse', cond=b.call('logic.faction.SpyManager.isAssassinating', spm), offset='end')
    tgt = b.call('logic.faction.SpyManager.getAssassinationTarget', spm)
    fb.op('JNull', reg=tgt, offset='end')
    st = _state(fb, b, cx)
    fb.op('JNull', reg=st, offset='end')
    # Hard diplomacy gate: ZERO treason — proceed ONLY when strictly at war with `tgt`
    fb.op('JTrue', cond=b.call('logic.state.State.areAtPeace', st, fac, tgt), offset='end')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, tgt), offset='end')
    _throttle(fb, b, cx, 'celldef', fac, CELL_DEF_T, 'end')
    zarr = b.cast(fb.get(tgt, 'zones', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=zarr, offset='end')
    earr = b.cast(fb.get(tgt, 'armies', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=earr, offset='end')
    mya, myl = _my_armies(fb, b, fac, 'end')
    now = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=now, src=b.field(st, 'time'))
    ic = b.call('logic.faction.SpyManager.getAssassinationInfiltrationCellCount', spm)
    afac = b.call('logic.faction.SpyManager.getAssassinationFactor', spm)
    used = _new_array(fb, b, cx)
    ocpin = _global_map(fb, b, cx, OCCHOLD_PIN_MAP)
    zero_i, one_i = b.const('i32', 0), b.const('i32', 1)
    zero_f, inf_f = b.const('f64', 0), b.const('f64', 1e9)
    inv_r = b.const('f64', CELL_INV_R)
    asn_r = b.const('f64', CELL_ASN_R)
    def_r = b.const('f64', CELL_DEF_R)
    thr_r = b.const('f64', CELL_THREAT_R)
    life_min = _ratio(fb, b, CELL_DEF_LIFE)
    sup_min = _ratio(fb, b, CELL_DEF_SUP)
    pw_k = _ratio(fb, b, CELL_DEF_PW_K)
    div_fac = _ratio(fb, b, CELL_ASN_DIV_FAC)
    emerg_p = _ratio(fb, b, CELL_EMERG_PROG)
    p_contest = b.const('f64', P_CONTEST)

    zi, ei, ai, oix, tier, ncom = (fb.reg(cx.t('i32')) for _ in range(6))
    ve, eae, eue, ae = (fb.reg(cx.t('ent.Entity')) for _ in range(4))
    eu, best_a = fb.reg(cx.t('ent.Army')), fb.reg(cx.t('ent.Army'))
    euu = fb.reg(cx.t('ent.Unit'))
    ao, cand_ao, best_ao = (fb.reg(cx.t('logic.ai.AIOrder')) for _ in range(3))
    u0, u1, u2 = (fb.reg(cx.t('ent.Army')) for _ in range(3))
    d0, d1, d2, p0, p1, p2 = (fb.reg(cx.t('f64')) for _ in range(6))
    edist, best_ed, epw, adist, best_ad, fpw, need_pw, ms, ss, age, prog = (fb.reg(cx.t('f64')) for _ in range(11))

    fb.op('Mov', dst=zi, src=zero_i)
    b.loop_head('cd_z')
    fb.op('JSGte', a=zi, b=b.field(zarr, 'length'), offset='end')
    z = b.as_a(b.call('hl.types.ArrayObj.getDyn', zarr, zi), 'ent.Zone', 'cd_zn')
    fb.op('JFalse', cond=b.call('ent.Zone.hasInfiltrationCell', z, fac), offset='cd_zn')
    v = b.call('ent.Zone.getVillage', z)
    fb.op('JNull', reg=v, offset='cd_zn')
    vf = b.call('ent.Structure.visibleInvestigatingFaction', v, fac)
    fb.op('JNotEq', a=vf, b=tgt, offset='cd_zn')
    fb.op('Mov', dst=ve, src=v)
    # Scan visible enemy armies of `tgt`: find closest investigator `eu` (<= 65u) and local enemy power (<= 250u)
    fb.op('Null', dst=eu)
    fb.op('Mov', dst=best_ed, src=inf_f)
    fb.op('Mov', dst=epw, src=zero_f)
    fb.op('Mov', dst=ei, src=zero_i)
    b.loop_head('cd_e')
    fb.op('JSGte', a=ei, b=b.field(earr, 'length'), offset='cd_ed')
    ea = b.as_a(b.call('hl.types.ArrayObj.getDyn', earr, ei), 'ent.Army', 'cd_en')
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ea), offset='cd_en')
    fb.op('JTrue', cond=b.field(ea, 'isMilitia'), offset='cd_en')
    fb.op('JNotNull', reg=b.field(ea, 'harvestComponent'), offset='cd_en')
    fb.op('Mov', dst=eae, src=ea)
    fb.op('JFalse', cond=b.call('ent.Entity.isVisibleForFaction', eae, fac), offset='cd_en')
    fb.op('Mov', dst=edist, src=b.call('ent.Entity.getDistTo', eae, ve))
    fb.op('JSGt', a=edist, b=thr_r, offset='cd_en')
    fb.op('Add', dst=epw, a=epw, b=b.call('ent.Entity.get_power', eae))
    fb.op('JSGt', a=edist, b=inv_r, offset='cd_en')
    fb.op('JSGte', a=edist, b=best_ed, offset='cd_en')
    fb.op('Mov', dst=best_ed, src=edist)
    fb.op('Mov', dst=eu, src=ea)
    fb.label('cd_en')
    fb.op('Incr', dst=ei)
    fb.op('JAlways', offset='cd_e')
    fb.label('cd_ed')
    fb.op('JNull', reg=eu, offset='cd_zn')
    fb.op('Mov', dst=eue, src=eu)
    fb.op('Mov', dst=euu, src=eu)
    # ---- Tier 1: Counter with an Assassin (1-hit instant execution on non-mechanical, non-hero targets) ----
    fb.op('JTrue', cond=b.call('ent.Unit.isMechanical', euu), offset='cd_t2')
    fb.op('JTrue', cond=b.call('ent.Unit.isHero', euu), offset='cd_t2')
    fb.op('Null', dst=best_a)
    fb.op('Null', dst=best_ao)
    fb.op('Mov', dst=best_ad, src=inf_f)
    a1 = _army_loop(fb, b, mya, myl, ai, 'cd_a1', 'cd_a1d')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', used, fb.dyn(a1)), offset='cd_a1')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', a1), offset='cd_a1')
    _has_trait(fb, b, cx, a1, 'Assassin_Trait', 'cd_a1t')
    fb.op('JAlways', offset='cd_a1')
    fb.label('cd_a1t')
    fb.op('Mov', dst=ae, src=a1)
    fb.op('Mov', dst=adist, src=b.call('ent.Entity.getDistTo', ae, eue))
    fb.op('JSGt', a=adist, b=asn_r, offset='cd_a1')
    fb.op('JSGte', a=adist, b=best_ad, offset='cd_a1')
    _claimed(fb, b, cx, a1, p_contest, now, 'cd_a1', 'cd_a1c')
    fb.label('cd_a1c')
    fb.op('Null', dst=cand_ao)
    _order_of(fb, b, cx, fac, ae, ao, 'cd_a1ok')
    aot = b.field(ao, 'type')
    fb.op('JNull', reg=aot, offset='cd_a1ok')
    fb.op('EnumIndex', dst=oix, value=aot)
    fb.op('JNotEq', a=oix, b=b.const('i32', send_asn_i), offset='cd_a1ok')
    # Divert a SendAssassin Assassin only if last cell (ic <= 1) and factor >= CELL_ASN_DIV_FAC
    fb.op('JSGt', a=ic, b=one_i, offset='cd_a1')
    fb.op('JSLt', a=afac, b=div_fac, offset='cd_a1')
    fb.op('Mov', dst=cand_ao, src=ao)
    fb.label('cd_a1ok')
    fb.op('Mov', dst=best_ad, src=adist)
    fb.op('Mov', dst=best_a, src=a1)
    fb.op('Mov', dst=best_ao, src=cand_ao)
    fb.op('JAlways', offset='cd_a1')
    fb.label('cd_a1d')
    fb.op('JNull', reg=best_a, offset='cd_t2')
    fb.op('JNull', reg=best_ao, offset='cd_a1go')
    _take_army(fb, b, cx, best_ao, best_a)
    fb.label('cd_a1go')
    _do_on(fb, b, cx, best_a, 'ArmyFight', eu, fac)
    _claim_contest(fb, b, cx, best_a, now)
    b.call('hl.types.ArrayObj.push', used, fb.dyn(best_a))
    fb.op('Mov', dst=tier, src=one_i)
    fb.op('Mov', dst=ncom, src=one_i)
    _log_ev(fb, b, cx, helpers, 'celldef', [('f', fb.get(fac, 'kind')), ('v', ve),
                                            ('tier', fb.dyn(tier)), ('n', fb.dyn(ncom))])
    fb.op('JAlways', offset='cd_zn')
    # ---- Tier 2: Counter with 1-3 closest healthy nearby military units ----
    fb.label('cd_t2')
    for ur, dr, pr in ((u0, d0, p0), (u1, d1, p1), (u2, d2, p2)):
        fb.op('Null', dst=ur)
        fb.op('Mov', dst=dr, src=inf_f)
        fb.op('Mov', dst=pr, src=zero_f)
    a2 = _army_loop(fb, b, mya, myl, ai, 'cd_a2', 'cd_a2d')
    fb.op('JTrue', cond=b.call('hl.types.ArrayObj.contains', used, fb.dyn(a2)), offset='cd_a2')
    fb.op('JNotNull', reg=b.field(a2, 'harvestComponent'), offset='cd_a2')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', a2), offset='cd_a2')
    _has_trait(fb, b, cx, a2, 'Assassin_Trait', 'cd_a2')
    fb.op('Mov', dst=ae, src=a2)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ae), b=life_min, offset='cd_a2')
    fb.op('JFalse', cond=b.call('ent.Army.hasSupply', a2), offset='cd_a2s')
    fb.op('Mov', dst=ms, src=b.call('ent.Army.get_maxSupply', a2))
    fb.op('JSLte', a=ms, b=zero_f, offset='cd_a2s')
    fb.op('SDiv', dst=ss, a=b.call('ent.Army.get_supply', a2), b=ms)
    fb.op('JSLt', a=ss, b=sup_min, offset='cd_a2')
    fb.label('cd_a2s')
    fb.op('Mov', dst=adist, src=b.call('ent.Entity.getDistTo', ae, ve))
    fb.op('JSGt', a=adist, b=def_r, offset='cd_a2')
    # Skip occhold-pinned guards (fresh OCCHOLD_PIN_MAP stamp)
    pv = b.call('haxe.ds.ObjectMap.get', ocpin, fb.dyn(a2))
    fb.op('JNull', reg=pv, offset='cd_a2c')
    fb.op('SafeCast', dst=age, src=pv)
    fb.op('Sub', dst=age, a=now, b=age)
    fb.op('JSLt', a=age, b=zero_f, offset='cd_a2c')
    fb.op('JSLte', a=age, b=b.const('f64', OCCHOLD_PIN_TTL), offset='cd_a2')
    fb.label('cd_a2c')
    # Skip armies claimed above P_CONTEST (P_RAZE, P_MAINBASE, march_member, EMERG_P, or tied mission owner)
    _claimed(fb, b, cx, a2, p_contest, now, 'cd_a2', 'cd_a2ins')
    fb.label('cd_a2ins')
    pw2 = b.call('ent.Entity.get_power', ae)
    fb.op('JSGte', a=adist, b=d0, offset='cd_i1')
    fb.op('Mov', dst=u2, src=u1)
    fb.op('Mov', dst=d2, src=d1)
    fb.op('Mov', dst=p2, src=p1)
    fb.op('Mov', dst=u1, src=u0)
    fb.op('Mov', dst=d1, src=d0)
    fb.op('Mov', dst=p1, src=p0)
    fb.op('Mov', dst=u0, src=a2)
    fb.op('Mov', dst=d0, src=adist)
    fb.op('Mov', dst=p0, src=pw2)
    fb.op('JAlways', offset='cd_a2')
    fb.label('cd_i1')
    fb.op('JSGte', a=adist, b=d1, offset='cd_i2')
    fb.op('Mov', dst=u2, src=u1)
    fb.op('Mov', dst=d2, src=d1)
    fb.op('Mov', dst=p2, src=p1)
    fb.op('Mov', dst=u1, src=a2)
    fb.op('Mov', dst=d1, src=adist)
    fb.op('Mov', dst=p1, src=pw2)
    fb.op('JAlways', offset='cd_a2')
    fb.label('cd_i2')
    fb.op('JSGte', a=adist, b=d2, offset='cd_a2')
    fb.op('Mov', dst=u2, src=a2)
    fb.op('Mov', dst=d2, src=adist)
    fb.op('Mov', dst=p2, src=pw2)
    fb.op('JAlways', offset='cd_a2')
    fb.label('cd_a2d')
    fb.op('JNull', reg=u0, offset='cd_zn')
    fb.op('Add', dst=fpw, a=p0, b=p1)
    fb.op('Add', dst=fpw, a=fpw, b=p2)
    fb.op('Mul', dst=need_pw, a=pw_k, b=epw)
    fb.op('JSLt', a=fpw, b=need_pw, offset='cd_emg')
    # Commit all 1-3 gathered units
    fb.op('Mov', dst=ncom, src=zero_i)
    for ur in (u0, u1, u2):
        sk = _uid('cdu')
        fb.op('JNull', reg=ur, offset=sk)
        _do_on(fb, b, cx, ur, 'ArmyFight', eu, fac)
        _claim_contest(fb, b, cx, ur, now)
        b.call('hl.types.ArrayObj.push', used, fb.dyn(ur))
        fb.op('Incr', dst=ncom)
        fb.label(sk)
    fb.op('Mov', dst=tier, src=b.const('i32', 2))
    _log_ev(fb, b, cx, helpers, 'celldef', [('f', fb.get(fac, 'kind')), ('v', ve),
                                            ('tier', fb.dyn(tier)), ('n', fb.dyn(ncom))])
    fb.op('JAlways', offset='cd_zn')
    # Emergency tag: last cell (ic == 1) and visible investigation progress >= 70% -> send closest 1 unit to reset timer
    fb.label('cd_emg')
    fb.op('JNotEq', a=ic, b=one_i, offset='cd_zn')
    fd = b.field(v, 'factionData')
    fb.op('JNull', reg=fd, offset='cd_zn')
    fmp = b.field(fd, 'map')
    fb.op('JNull', reg=fmp, offset='cd_zn')
    rec = b.cast(b.call('haxe.ds.ObjectMap.get', b.cast(fmp, 'haxe.ds.ObjectMap'), fb.dyn(tgt)), 'ent.FactionData')
    fb.op('JNull', reg=rec, offset='cd_zn')
    fb.op('Mov', dst=prog, src=b.field(rec, 'investigateProgress'))
    fb.op('JSLt', a=prog, b=emerg_p, offset='cd_zn')
    _do_on(fb, b, cx, u0, 'ArmyFight', eu, fac)
    _claim_contest(fb, b, cx, u0, now)
    b.call('hl.types.ArrayObj.push', used, fb.dyn(u0))
    fb.op('Mov', dst=tier, src=b.const('i32', 3))
    fb.op('Mov', dst=ncom, src=one_i)
    _log_ev(fb, b, cx, helpers, 'celldef', [('f', fb.get(fac, 'kind')), ('v', ve),
                                            ('tier', fb.dyn(tier)), ('n', fb.dyn(ncom))])
    fb.label('cd_zn')
    fb.op('Incr', dst=zi)
    fb.op('JAlways', offset='cd_z')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    new_ids.add(fid)
    return fid
