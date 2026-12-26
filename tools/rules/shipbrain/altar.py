"""Fremen F_Frigate (Altar) individual Scraps equipment buyer + DeploySails trigger."""
from rules.common import *  # noqa: F401,F403
from rules.shipbrain import _kind_ne, _ship_use_ability

ALTAR_EQUIP_T = 15.0        # s: throttle equipment buying checks per Altar
ALTAR_SCRAPS_COST = 5.0     # Scraps cost per Altar individual upgrade
ALTAR_SAILS_HP = 0.55       # Fire DeploySails when retreating / under fire below this HP
ALTAR_SAILS_DIST = 180.0    # Fire DeploySails for long-distance non-combat transit > 180u

ALTAR_EQUIP_ORDER = (
    'HeavyArmor_Altar',
    'FreedomSymbol_Altar',
    'SandCloud_Altar',
    'AdditionalSails_Altar',
    'ReconStations_Altar',
    'AdditionalCannons_Altar',
    'WindTraps_Altar',
    'ListeningDevices_Altar',
)


def _build_altar_equip(cx, helpers, new_ids):
    """Cached standalone HL helper: `(fac: ent.Faction, a: ent.Army) -> void`.
    Throttled 15s: when `canHaveIndividualEquipment(a)` and Scraps >= 5, finds the first empty equipment slot
    (< `Equipments.getMaxSlots(a.kind)`) and buys the highest-priority unowned upgrade from `ALTAR_EQUIP_ORDER`."""
    fid = cx.__dict__.get('_ship_altar_equip')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    fb.op('JNull', reg=1, offset='end')
    _throttle(fb, b, cx, 'shpeqt', 1, ALTAR_EQUIP_T, 'end')
    fb.op('JFalse', cond=b.call('ent.Army.canHaveIndividualEquipment', 1), offset='end')
    res = b.field(0, 'resources')
    fb.op('JNull', reg=res, offset='end')
    fb.op('JSLt', a=b.call('ent.Resources.get', res, fb.string('Scraps')), b=b.const('f64', ALTAR_SCRAPS_COST), offset='end')
    eqm = b.call('ent.Faction.get_equipments', 0)
    fb.op('JNull', reg=eqm, offset='end')
    ukind = b.field(1, 'kind')
    fb.op('JNull', reg=ukind, offset='end')
    max_s = b.call('logic.faction.Equipments.getMaxSlots', eqm, ukind)
    zi = b.const('i32', 0)
    fb.op('JSLte', a=max_s, b=zi, offset='end')
    # Find first empty slot in [0, max_s)
    slot = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=slot, src=b.const('i32', -1))
    eq_arr = b.cast(fb.get(1, 'equipment', 'array'), 'hl.types.ArrayObj')
    fb.op('JNotNull', reg=eq_arr, offset='scan_slots')
    fb.op('Mov', dst=slot, src=zi)
    fb.op('JAlways', offset='have_slot')
    fb.label('scan_slots')
    elen = b.field(eq_arr, 'length')
    si = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=si, src=zi)
    b.loop_head('slp')
    fb.op('JSGte', a=si, b=max_s, offset='have_slot')
    fb.op('JSGte', a=si, b=elen, offset='found_slot')
    sv = b.call('hl.types.ArrayObj.getDyn', eq_arr, si)
    fb.op('JNull', reg=sv, offset='found_slot')
    fb.op('Incr', dst=si)
    fb.op('JAlways', offset='slp')
    fb.label('found_slot')
    fb.op('Mov', dst=slot, src=si)
    fb.label('have_slot')
    fb.op('JSLt', a=slot, b=zi, offset='end')
    ae = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=ae, src=1)
    # Try priority list (ent.Army.canAddEquipment enforces no-duplicate via Proxy2Utils.has + unlocks + Scraps)
    for eq_name in ALTAR_EQUIP_ORDER:
        nx = _uid('aeq')
        eq_s = fb.string(eq_name)
        fb.op('JFalse', cond=b.call('ent.Army.canAddEquipment', 1, eq_s, slot), offset=nx)
        b.call('ent.Army.addEquipment', 1, eq_s, slot)
        _log_ev(fb, b, cx, helpers, 'shipeq', [('f', fb.get(0, 'kind')), ('u', ae), ('eq', eq_name), ('slot', slot)])
        fb.op('JAlways', offset='end')
        fb.label(nx)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    cx.__dict__['_ship_altar_equip'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid


def build_ship_altar(cx, helpers, new_ids):
    """Build cached `(fac: ent.Faction, t: f64) -> void` for Fremen F_Frigate (Altar) gear & DeploySails."""
    fid = cx.__dict__.get('_shipbrain_altar')
    if fid is not None:
        if new_ids is not None:
            new_ids.add(fid)
        return fid
    eq_fn = _build_altar_equip(cx, helpers, new_ids)
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('f64')], cx.t('void'))
    b = B(fb)
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=0, offset='end')
    _kind_ne(fb, b, cx, 0, 'Fremen', 'end')
    abm = b.call('ent.Faction.get_abilities', 0)
    fb.op('JNull', reg=abm, offset='end')
    arr, alen = _my_armies(fb, b, 0, 'end')
    i = fb.reg(cx.t('i32'))
    ae = fb.reg(cx.t('ent.Entity'))
    hp_sails = _ratio(fb, b, ALTAR_SAILS_HP)
    d2_lim = b.const('f64', ALTAR_SAILS_DIST * ALTAR_SAILS_DIST)
    d2, tmp = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))

    a = _army_loop(fb, b, arr, alen, i, 'loop', 'end')
    _kind_ne(fb, b, cx, a, 'F_Frigate', 'loop')
    # Part A: buy Scraps upgrades
    fb.op('Call2', dst=void, fun=eq_fn, arg0=0, arg1=a)
    # Part B: DeploySails when retreating/under fire (hp < 0.55) OR long non-combat move (> 180u to path end)
    fb.op('Mov', dst=ae, src=a)
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', ae), b=hp_sails, offset='fire_sails')
    fb.op('JFalse', cond=b.call('ent.Unit.isMoving', a), offset='loop')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', ae), offset='loop')
    pe = b.call('ent.MobileEntity.getCurrentPathEnd', a)
    fb.op('JNull', reg=pe, offset='loop')
    _dist2(fb, b, a, b.field(pe, 'x'), b.field(pe, 'y'), d2, tmp)
    fb.op('JSLte', a=d2, b=d2_lim, offset='loop')
    fb.label('fire_sails')
    ok = _ship_use_ability(fb, b, cx, abm, a, 'DeploySails', new_ids=new_ids)
    fb.op('JFalse', cond=ok, offset='loop')
    _log_ev(fb, b, cx, helpers, 'shipab', [('f', fb.get(0, 'kind')), ('u', ae), ('ab', 'DeploySails'), ('act', 'sails')])
    fb.op('JAlways', offset='loop')

    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    fid = fb.build()
    cx.__dict__['_shipbrain_altar'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    return fid
