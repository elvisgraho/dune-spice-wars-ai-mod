"""Central faction hook registry and declarative profile/councillor dispatch helpers.

Core rules (`opsbrain/casting.py`, `opsbrain/agents.py`, `annex/valuation.py`, `peace.py`,
`standpact.py`, `oppcost.py`, `dmz.py`) call into this module instead of hardcoding house or
councillor names. All profile faction and councillor keys are validated at import time against
CastleDB-verified `factions.common.COUNCILLORS` / `PASSIVES`.
"""
from types import SimpleNamespace

from rules.common import ATTR_NOFIGHT, ATTR_OPBLOCK, _ratio, _uid
from rules.factions.atreides import annex as atreides_annex
from rules.factions.atreides import operations as atreides_ops
from rules.factions.common import (
    COUNCILLORS, PASSIVES, has_fac_trait, has_geo_trait, jump_if_councillor, jump_unless_councillor,
)
from rules.factions.corrino import annex as corrino_annex
from rules.factions.corrino import operations as corrino_ops
from rules.factions.ecaz import annex as ecaz_annex
from rules.factions.fremen import annex as fremen_annex
from rules.factions.fremen import operations as fremen_ops
from rules.factions.harkonnen import operations as harkonnen_ops
from rules.factions.harkonnen.vapors import _vapors as harkonnen_vapors
from rules.factions.profiles import (
    ANNEX_GEOTHERMAL_FACS, ANNEX_ISOLATED_COUNCILLORS, ANNEX_NO_HOP_CAP_FACS, ANNEX_SPECIAL_CAP,
    CH_STAKE, DEEP_DESERT_PRE_FACS, DMZ_TRUCE_BREAKER_FACS, EARLY_BULLY_FACS, FORCE_PEACE_COUNCILLORS, FP_SKIP,
    LANDSRAAD_AGENT_FLOOR, LIBERATE_AUTH_COUNCILLORS, SPICE_ANY, TRUCE_POWER_COUNCILLORS,
)
from rules.factions.smugglers import annex as smugglers_annex
from rules.factions.smugglers import operations as smugglers_ops
from rules.factions.vernius import annex as vernius_annex
from rules.factions.vernius import operations as vernius_ops

# Shared trait/geothermal helpers re-exported so core annex modules need no direct `<house>` imports.
emit_need_geo = corrino_annex.emit_need_geo

# Operations whose active zone effect lifts fight-retreat tolerance (registered from house op modules).
BOLD_OPS = frozenset(harkonnen_ops.OPS_BOLD)


def _validate_profiles():
    """Verify every faction and councillor key in `factions/profiles.py` against CDB-verified `COUNCILLORS`."""
    valid_houses = set(COUNCILLORS)
    valid_councillors = set(PASSIVES)
    for name, houses in (
        ('FP_SKIP', FP_SKIP),
        ('SPICE_ANY', SPICE_ANY),
        ('ANNEX_GEOTHERMAL_FACS', ANNEX_GEOTHERMAL_FACS),
        ('CH_STAKE', tuple(fk for fk, _ in CH_STAKE)),
        ('LANDSRAAD_AGENT_FLOOR', tuple(LANDSRAAD_AGENT_FLOOR)),
        ('DMZ_TRUCE_BREAKER_FACS', DMZ_TRUCE_BREAKER_FACS),
        ('ANNEX_NO_HOP_CAP_FACS', ANNEX_NO_HOP_CAP_FACS),
        ('ANNEX_SPECIAL_CAP', tuple(ANNEX_SPECIAL_CAP)),
        ('DEEP_DESERT_PRE_FACS', DEEP_DESERT_PRE_FACS),
        ('EARLY_BULLY_FACS', tuple(EARLY_BULLY_FACS)),
    ):
        unknown = set(houses) - valid_houses
        if unknown:
            raise ValueError(f'factions.profiles.{name} references unknown house(s): {sorted(unknown)}')
    for name, keys in (
        ('TRUCE_POWER_COUNCILLORS', TRUCE_POWER_COUNCILLORS),
        ('FORCE_PEACE_COUNCILLORS', FORCE_PEACE_COUNCILLORS),
        ('LIBERATE_AUTH_COUNCILLORS', tuple(LIBERATE_AUTH_COUNCILLORS)),
        ('ANNEX_ISOLATED_COUNCILLORS', ANNEX_ISOLATED_COUNCILLORS),
    ):
        unknown = set(keys) - valid_councillors
        if unknown:
            raise ValueError(f'factions.profiles.{name} references unknown councillor(s): {sorted(unknown)}')


_validate_profiles()


# ---- Shared faction & councillor capability helpers ----

def emit_is_in_factions(fb, b, cx, fac, names, dst, *, kind=None):
    """Set bool reg `dst` = True when `fac.kind` matches any house name in `names`."""
    fb.op('Bool', dst=dst, value=False)
    if not names:
        return
    done = _uid('infd')
    fk = kind if kind is not None else b.field(fac, 'kind')
    fb.op('JNull', reg=fk, offset=done)
    zi = b.const('i32', 0)
    for name in names:
        nx = _uid('infn')
        fb.op('JNotEq', a=b.call('String.__compare', fk, fb.dyn(fb.string(name))), b=zi, offset=nx)
        fb.op('Bool', dst=dst, value=True)
        fb.op('JAlways', offset=done)
        fb.label(nx)
    fb.label(done)


def emit_dmz_truce_breaker(fb, b, cx, fac, dst):
    """Set bool reg `dst` = True when `fac` is in `profiles.DMZ_TRUCE_BREAKER_FACS`."""
    emit_is_in_factions(fb, b, cx, fac, DMZ_TRUCE_BREAKER_FACS, dst)


def emit_dmz_power_ratio(fb, b, cx, fac, dst, base_ratio, breaker_ratio):
    """Set f64 reg `dst` = `breaker_ratio` for `DMZ_TRUCE_BREAKER_FACS`, else `base_ratio`."""
    fb.op('Mov', dst=dst, src=_ratio(fb, b, base_ratio))
    if not DMZ_TRUCE_BREAKER_FACS:
        return
    is_brk = fb.reg(cx.t('bool'))
    emit_dmz_truce_breaker(fb, b, cx, fac, is_brk)
    done = _uid('dmzr')
    fb.op('JFalse', cond=is_brk, offset=done)
    fb.op('Mov', dst=dst, src=_ratio(fb, b, breaker_ratio))
    fb.label(done)


def emit_has_any_councillor(fb, b, cx, fac, keys, dst):
    """Set bool reg `dst` = True when `fac` holds any councillor in `keys`."""
    fb.op('Bool', dst=dst, value=False)
    if not keys:
        return
    yes, done = _uid('hacy'), _uid('hacd')
    for key in keys:
        jump_if_councillor(fb, b, cx, fac, key, yes)
    fb.op('JAlways', offset=done)
    fb.label(yes)
    fb.op('Bool', dst=dst, value=True)
    fb.label(done)


def emit_has_truce_power_councillor(fb, b, cx, fac, dst):
    """Set bool reg `dst` = True when `fac` holds a `TRUCE_POWER_COUNCILLORS` councillor (e.g. Zum Garon)."""
    emit_has_any_councillor(fb, b, cx, fac, TRUCE_POWER_COUNCILLORS, dst)


def emit_has_force_peace_councillor(fb, b, cx, fac, dst):
    """Set bool reg `dst` = True when `fac` holds a `FORCE_PEACE_COUNCILLORS` councillor (e.g. Lady Jessica)."""
    emit_has_any_councillor(fb, b, cx, fac, FORCE_PEACE_COUNCILLORS, dst)


def emit_liberate_councillor_bonus(fb, b, cx, fac, rv_au, gain, tmp):
    """Add `LIBERATE_AUTH_COUNCILLORS` Authority liberation bonuses (e.g. Jamis) to `gain`."""
    for key, auth_amt in LIBERATE_AUTH_COUNCILLORS.items():
        nx = _uid('libc')
        jump_unless_councillor(fb, b, cx, fac, key, nx)
        fb.op('Mul', dst=tmp, a=rv_au, b=b.const('f64', auth_amt))
        fb.op('Add', dst=gain, a=gain, b=tmp)
        fb.label(nx)


def landsraad_agent_floor(faction_kind, default=1):
    """Compile-time lookup of `profiles.LANDSRAAD_AGENT_FLOOR` for `faction_kind`."""
    return LANDSRAAD_AGENT_FLOOR.get(faction_kind, default)


def emit_landsraad_floor_check(fb, b, cx, fac, target, *, spm=None, gaf=None, gaf_r=None, tnul=None, kind=None):
    """Enforce `profiles.LANDSRAAD_AGENT_FLOOR` for `fac`.

    - When `spm` is None: jump to `target` if `fac.kind` has a Landsraad agent floor.
    - When `spm` is provided: jump to `target` if `fac.kind` has a floor AND currently staffed
      ILandsraad agents are below that floor.
    """
    if not LANDSRAAD_AGENT_FLOOR:
        return
    done = _uid('lfd')
    fk = kind if kind is not None else b.cast(fb.get(fac, 'kind'), 'String')
    fb.op('JNull', reg=fk, offset=done)
    zi = b.const('i32', 0)
    for name, floor in LANDSRAAD_AGENT_FLOOR.items():
        if spm is None:
            fb.op('JEq', a=b.call('String.__compare', fk, fb.dyn(fb.string(name))), b=zi, offset=target)
        else:
            nx = _uid('lfn')
            fb.op('JNotEq', a=b.call('String.__compare', fk, fb.dyn(fb.string(name))), b=zi, offset=nx)
            asg = fb.reg(gaf_r)
            fb.op('Call2', dst=asg, fun=gaf.findex.value, arg0=fb.string('ILandsraad'), arg1=tnul)
            fb.op('JSLt', a=b.call('logic.faction.SpyManager.getNbAgentsAssignedOnSlot', spm, asg),
                  b=b.const('i32', floor), offset=target)
            fb.op('JAlways', offset=done)
            fb.label(nx)
    fb.label(done)


# ---- Operation Casting Hook Registry (`opsbrain/casting.py`) ----

class OpCastCtx(SimpleNamespace):
    """Shared bytecode registers and callbacks passed to registered operation casting hooks."""


def _op_smugglers_open_circle(ctx):
    smugglers_ops.open_extraction_circle(ctx.ops, ctx.ctrl)


def _op_corrino_base_kill(ctx):
    corrino_ops._bk_corrino_ops(ctx.fb, ctx.b, ctx.cx, ctx.ops, ctx.lst, ctx.fac, ctx.t, ctx.state, ATTR_OPBLOCK)


def _op_harkonnen_base_assault(ctx):
    harkonnen_ops.base_assault(ctx.ops, ctx.lst, ctx.state, ctx.pw)


def _op_smugglers_bk_cf_jam(ctx):
    from rules.opsbrain.bkjam import _bk_cf_jam
    _bk_cf_jam(ctx.fb, ctx.b, ctx.cx, ctx.ops, ctx.lst, ctx.fac, ctx.t)


def _op_smugglers_siege_extract(ctx, miss):
    smugglers_ops.siege_extract(ctx.ops, ctx.lst, ctx.order_loop, ctx.order_power, ctx.their_side,
                                ctx.o, ctx.se, ctx.z, ctx.pw, ctx.land, miss, ctx.casted)


def _op_atreides_ceasefire(ctx):
    atreides_ops._ceasefire(ctx.fb, ctx.b, ctx.cx, ctx.helpers, ctx.ops, ctx.lst, ctx.fac, ctx.state,
                            ctx.threat, ctx.local, ctx.nul_arr, ctx.casted, ctx.is_kind, ctx.k, ctx.s,
                            ctx.se, ctx.z, ctx.hpow, ATTR_NOFIGHT, ATTR_OPBLOCK, ctx.fc_t)


def _op_harkonnen_base_defense(ctx, _miss):
    harkonnen_ops.base_defense(ctx.ops, ctx.lst, ctx.state, ctx.casted)


def _op_smugglers_fight_extract(ctx, miss):
    smugglers_ops.fight_extract(ctx.ops, ctx.lst, ctx.z, ctx.oa, ctx.rv, ctx.mpow, ctx.hpow,
                                ctx.pw, ctx.land, miss, ctx.cast_lbl)


def _op_fremen_escape_fight(ctx, miss):
    fremen_ops.escape_fight(ctx.ops, ctx.lst, ctx.z, ctx.rv, ctx.mpow, ctx.hpow, miss, ctx.cast_lbl)


def _op_harkonnen_field_fight(ctx, miss):
    harkonnen_ops.field_fight(ctx.ops, ctx.lst, ctx.z, ctx.oa, ctx.ea, ctx.bal, ctx.ext,
                              miss, ctx.cast_lbl, bk_live=ctx.bk_live, bk_zone=ctx.bk_zone)


def _op_fremen_field_fight(ctx, miss):
    fremen_ops.field_fight(ctx.ops, ctx.lst, ctx.z, ctx.ext, miss, ctx.cast_lbl)


def _op_smugglers_field_fight(ctx, miss):
    smugglers_ops.field_fight(ctx.ops, ctx.lst, ctx.z, ctx.nlose, ctx.ext, miss, ctx.cast_lbl)


def _op_smugglers_siege_jam(ctx, miss):
    smugglers_ops.siege_jam_ceasefire(ctx.ops, ctx.lst, ctx.z, ctx.se, miss, ctx.cast_lbl)


def _op_harkonnen_pillage(ctx, miss):
    harkonnen_ops.pillage(ctx.ops, ctx.lst, ctx.z, ctx.se, ctx.o, ctx.pw, ctx.their_side,
                          miss, ctx.cast_lbl, bk_live=ctx.bk_live, bk_zone=ctx.bk_zone)


def _op_fremen_distract_siege(ctx, miss):
    fremen_ops.distract_siege(ctx.ops, ctx.lst, ctx.z, ctx.s, ctx.se, ctx.so, miss, ctx.cast_lbl)


def _op_harkonnen_vapors(ctx):
    harkonnen_vapors(ctx.fb, ctx.b, ctx.cx, ctx.ops, ctx.lst, ctx.fac, ctx.t, ctx.state, ctx.pw, ctx.orders, ctx.casted)


def _op_smugglers_stranded_extract(ctx, _miss):
    smugglers_ops.stranded_extract(ctx.ops, ctx.lst, ctx.state, ctx.pw, ctx.land, ctx.casted)


def _op_vernius_base_assault(ctx, _miss):
    vernius_ops.base_assault(ctx.ops, ctx.lst, ctx.state)


def _op_vernius_base_defense(ctx, _miss):
    vernius_ops.base_defense(ctx.ops, ctx.lst, ctx.state, ctx.casted)


def _op_vernius_field_fight(ctx, miss):
    vernius_ops.field_fight(ctx.ops, ctx.lst, ctx.state, ctx.z, ctx.oa, ctx.ea, ctx.ext,
                            miss, ctx.cast_lbl, bk_live=ctx.bk_live, bk_zone=ctx.bk_zone)


def _op_vernius_empirical_scan(ctx, _miss):
    vernius_ops.empirical_scan(ctx.ops, ctx.lst, ctx.state, ctx.casted)


# Ordered per-stage operation casting hooks: stage -> ((faction_kind_or_None, emitter), ...).
# Hooks with a non-None `faction_kind` are gated via `ctx.is_kind(faction_kind, miss)` so known houses
# run only their own triggers while unknown modded kinds pass through to held-op checks.
OP_CAST_HOOKS = {
    'tick_open': (
        (None, _op_smugglers_open_circle),
    ),
    'base_kill': (
        (None, _op_corrino_base_kill),
        (None, _op_harkonnen_base_assault),
        (None, _op_smugglers_bk_cf_jam),
        ('Vernius', _op_vernius_base_assault),
    ),
    'siege_extract': (
        ('Smugglers', _op_smugglers_siege_extract),
    ),
    'defend_territory': (
        (None, _op_atreides_ceasefire),
    ),
    'base_defense': (
        ('Harkonnen', _op_harkonnen_base_defense),
        ('Vernius', _op_vernius_base_defense),
    ),
    'fight_escape': (
        ('Smugglers', _op_smugglers_fight_extract),
        ('Fremen', _op_fremen_escape_fight),
    ),
    'fight_bold': (
        ('Harkonnen', _op_harkonnen_field_fight),
    ),
    'fight_normal': (
        ('Fremen', _op_fremen_field_fight),
        ('Smugglers', _op_smugglers_field_fight),
        ('Vernius', _op_vernius_field_fight),
    ),
    'siege_pre_block': (
        ('Smugglers', _op_smugglers_siege_jam),
    ),
    'siege_site': (
        ('Harkonnen', _op_harkonnen_pillage),
    ),
    'siege_village': (
        ('Fremen', _op_fremen_distract_siege),
    ),
    'post_siege': (
        (None, _op_harkonnen_vapors),
        ('Smugglers', _op_smugglers_stranded_extract),
        ('Vernius', _op_vernius_empirical_scan),
    ),
}


def emit_faction_op_cast_hooks(stage, ctx, *, wrap_try=False, stop_on_cast=None):
    """Emit all registered per-faction operation casting hooks for `stage`."""
    fb = ctx.fb
    for faction_kind, hook in OP_CAST_HOOKS.get(stage, ()):
        if faction_kind is None:
            hook(ctx)
            if stop_on_cast is not None:
                fb.op('JTrue', cond=ctx.casted, offset=stop_on_cast)
            continue
        miss = _uid('opk')
        if wrap_try:
            g = fb.try_()
        ctx.is_kind(faction_kind, miss)
        hook(ctx, miss)
        fb.label(miss)
        if wrap_try:
            fb.end_try(g)
        if stop_on_cast is not None:
            fb.op('JTrue', cond=ctx.casted, offset=stop_on_cast)


# ---- Annex Valuation Hook Registry (`annex/valuation.py`) ----

class AnnexValCtx(SimpleNamespace):
    """Shared bytecode registers and callbacks passed to registered annex valuation hooks."""


# Ordered per-stage annex valuation hooks: stage -> ((house_name, emitter), ...).
ANNEX_VAL_HOOKS = {
    'setup': (
        ('Corrino', corrino_annex.hook_setup),
        ('Smugglers', smugglers_annex.hook_setup),
        ('Fremen', fremen_annex.hook_setup),
    ),
    'hop_cap_skip': (
        ('Corrino', corrino_annex.hook_hop_cap_skip),
    ),
    'floor_rescue': (
        ('Corrino', corrino_annex.hook_floor_rescue),
    ),
    'special_cap': (
        ('Smugglers', smugglers_annex.hook_special_cap),
    ),
    'sietch': (
        ('Atreides', atreides_annex.hook_sietch),
    ),
    'pre_cost': (
        ('Corrino', corrino_annex.hook_pre_cost),
        ('Fremen', fremen_annex.hook_pre_cost),
        ('Ecaz', ecaz_annex.hook_pre_cost),
    ),
    'cost_roi': (
        ('Corrino', corrino_annex.hook_cost_roi),
    ),
    'post_cost': (
        ('Corrino', corrino_annex.hook_post_cost),
    ),
    'post_topology': (
        ('Smugglers', smugglers_annex.hook_post_topology),
        ('Vernius', vernius_annex.hook_post_topology),
    ),
    'post_heg': (
        ('Fremen', fremen_annex.hook_post_heg),
    ),
    'priority_holds': (
        ('Corrino', corrino_annex.hook_priority_holds),
        ('Vernius', vernius_annex.hook_priority_holds),
    ),
}


def emit_faction_annex_hooks(stage, ctx):
    """Emit all registered per-faction annex valuation hooks for `stage`."""
    for _house, hook in ANNEX_VAL_HOOKS.get(stage, ()):
        hook(ctx)
