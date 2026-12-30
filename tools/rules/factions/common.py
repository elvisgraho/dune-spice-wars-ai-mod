"""Shared faction checks, attribute lookups, and data-driven councillor registry.

Every councillor entry is verified against `data.cdb` at build time: attribute indices are
resolved via `_attr_index` and trait IDs are validated against the `trait` sheet so a game
update that renames or shifts an entry fails the build loudly instead of reading stale IDs.
"""
from functools import lru_cache

from rules.common import _has_trait, _uid, game_rows
from rules.thresholds import _attr_index

# Canonical councillor key -> ('attr', attribute_id) or ('trait', trait_id), verified in data.cdb (all 28 playable skirmish councillors).
COUNCILLORS = {
    # Harkonnen
    'cron': ('attr', 'Outpost_OnTAbilityStart_TRes2Gain_PerEmptySlot_Flat'),  # SlavemasterPassive
    'feyd': ('attr', 'Faction_WhileOneOutpostTTraitActive_GainTTrait2'),      # FeydPassive
    'kudu': ('attr', 'FactionArmy_InZoneWithOperation_Armor_Flat'),           # UmmanPassive
    'piter': ('attr', 'Agt_SacrificeUsed_DecreaseOperationCost_MRatio'),      # PiterPassive
    # Corrino
    'irulan': ('attr', 'Faction_DuplicateEachBuildingLimit_Flat'),            # IrulanPassive
    'mohaim': ('attr', 'Landsraad_CharterInvestmentScore_ARatio'),            # MohiamPassive
    'garon': ('trait', 'ZumPassive'),                                         # ZumPassive
    'fenring': ('attr', 'WorldEvent_NoZoneOwner'),                            # FenringPassive
    # Atreides
    'jessica': ('attr', 'Allow_PeaceForce'),                                  # JessicaPassive
    'paul': ('attr', 'OnAlly_Sietch_RevealNearestSietch'),                    # PaulPassive
    'thufir': ('attr', 'Agt_StartingTrait_Flat'),                             # ThufirPassive
    'yueh': ('attr', 'Infantry_Life_ARatio'),                                 # YuehPassive
    # Fremen
    'jamis': ('trait', 'JamisPassive'),                                       # JamisPassive
    'stilgar': ('trait', 'StilgarPassive'),                                   # StilgarPassive
    'shimoom': ('attr', 'Outpost_TResProd_PerEmptySlot_Flat'),                # ShimoomPassive
    'ramallo': ('attr', 'TRes_ProdPerTUnit2_Flat'),                           # RamalloPassive
    # Smugglers
    'stakkanov': ('attr', 'Village_NotAdjacentToSelfRegion_GainTTrait'),      # OperativePassive
    'staban': ('attr', 'UH_ExtensionSlot_Flat'),                              # StabbanPassive
    'lingar': ('trait', 'LingarPassive'),                                     # LingarPassive
    'intelbroker': ('attr', 'Trade_GainInfiltrationLevelInFaction_Flat'),     # IntelBrokerPassive
    # Ecaz
    'mesa': ('attr', 'Outpost_Abandon_RefundAuthorityCaptureCost_ARatio'),    # MesaPassive
    'sanya': ('trait', 'SanyaPassive'),                                       # SanyaPassive
    'rivvy': ('attr', 'Army_MaxLevel_GainTTrait'),                            # RivvyPassive
    'ibbo': ('trait', 'IbboVipp'),                                            # IbboVipp
    # Vernius
    'bronso': ('attr', 'Faction_Outpost_Cost_SingleAdjacentRegion_MRatio'),   # BronsoPassive
    'bolig': ('attr', 'Allow_MainBuildingSimultaneousConstruction_SameDistrict_Flat'),  # BoligPassive
    'cammar': ('attr', 'Faction_TResGain_OnWar_Flat'),                        # CammarPassive
    'tessia': ('attr', 'Mission_Infiltration_RequiredLevelReduction_Flat'),   # TessiaPassive
}


@lru_cache(maxsize=1)
def _trait_ids():
    return frozenset(r['id'] for r in game_rows('trait'))


def _resolve_councillor(key):
    """Return ('attr', int_index) or ('trait', validated_trait_id) for canonical councillor `key`."""
    kind, ref = COUNCILLORS[key]
    if kind == 'attr':
        return 'attr', _attr_index(ref)
    if kind == 'trait':
        if ref not in _trait_ids():
            raise ValueError(f'factions.common: unknown councillor trait {ref!r} for {key!r}')
        return 'trait', ref
    raise ValueError(f'factions.common: bad councillor spec {(kind, ref)!r} for {key!r}')


def is_faction(fb, b, cx, fac, name, no_lbl):
    """Jump to `no_lbl` unless faction `fac`'s `kind` equals `name`."""
    k = b.cast(fb.get(fac, 'kind'), 'String')
    fb.op('JNull', reg=k, offset=no_lbl)
    fb.op('JNotEq', a=b.call('String.__compare', k, fb.dyn(fb.string(name))), b=b.const('i32', 0), offset=no_lbl)


def has_attr(fb, b, cx, obj, attr_idx, dst):
    """dst (bool register) = `ent.Object.hasAttribute(obj, attr_idx, null, null)`."""
    ha = cx.fn('ent.Object.hasAttribute')
    hat = [a.value for a in cx.code.types[ha.type.value].definition.args]
    ho, hr, hf = fb.reg(hat[0]), fb.reg(hat[2]), fb.reg(hat[3])
    fb.op('Mov', dst=ho, src=obj)
    fb.op('Null', dst=hr)
    fb.op('Null', dst=hf)
    fb.op('Call4', dst=dst, fun=ha.findex.value, arg0=ho, arg1=b.const('i32', attr_idx), arg2=hr, arg3=hf)


def jump_if_attr(fb, b, cx, obj, attr_idx, yes):
    """Jump to `yes` when `obj` carries attribute index `attr_idx`."""
    flag = fb.reg(cx.t('bool'))
    has_attr(fb, b, cx, obj, attr_idx, flag)
    fb.op('JTrue', cond=flag, offset=yes)


def jump_unless_attr(fb, b, cx, obj, attr_idx, no):
    """Jump to `no` unless `obj` carries attribute index `attr_idx`."""
    flag = fb.reg(cx.t('bool'))
    has_attr(fb, b, cx, obj, attr_idx, flag)
    fb.op('JFalse', cond=flag, offset=no)


def has_councillor(fb, b, cx, fac, key, dst):
    """dst (bool register) = faction `fac` has councillor `key` active."""
    kind, ref = _resolve_councillor(key)
    if kind == 'attr':
        has_attr(fb, b, cx, fac, ref, dst)
        return
    fb.op('Bool', dst=dst, value=False)
    fo = fb.reg(cx.t('ent.Object'))
    fb.op('Mov', dst=fo, src=fac)
    yes, done = _uid('hcy'), _uid('hcd')
    _has_trait(fb, b, cx, fo, ref, yes)
    fb.op('JAlways', offset=done)
    fb.label(yes)
    fb.op('Bool', dst=dst, value=True)
    fb.label(done)


def jump_if_councillor(fb, b, cx, fac, key, yes):
    """Jump to `yes` when faction `fac` has councillor `key` active."""
    kind, ref = _resolve_councillor(key)
    if kind == 'attr':
        jump_if_attr(fb, b, cx, fac, ref, yes)
        return
    fo = fb.reg(cx.t('ent.Object'))
    fb.op('Mov', dst=fo, src=fac)
    _has_trait(fb, b, cx, fo, ref, yes)


def jump_unless_councillor(fb, b, cx, fac, key, no):
    """Jump to `no` unless faction `fac` has councillor `key` active."""
    kind, ref = _resolve_councillor(key)
    if kind == 'attr':
        jump_unless_attr(fb, b, cx, fac, ref, no)
        return
    fo = fb.reg(cx.t('ent.Object'))
    fb.op('Mov', dst=fo, src=fac)
    yes = _uid('hcu')
    _has_trait(fb, b, cx, fo, ref, yes)
    fb.op('JAlways', offset=no)
    fb.label(yes)
