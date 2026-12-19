"""Shared target and method eligibility checks for village Annex / PeacefullyAnnex.

Verified against `work/data.original.cdb` and `work/data.effective.cdb` (identical):
- `TARGET_BLOCK_TRAITS` block BOTH peaceful and military Annex:
  - `RenegadeControl` (`Untargetable` + `TAbility_Block(PeacefullyAnnex)`): clear the overseeing renegade base (`renegade_base`).
  - `Devastated` (`Untargetable` + `TAbility_Block(PeacefullyAnnex)`): temporary affliction from Pillage (`expire`).
  - `NukeDevastated` (`Untargetable` + `TAbility_Block(PeacefullyAnnex)`): temporary affliction from Nuke (`expire`).
  - `Abandonned` (`Untargetable` + `TAbility_Block(PeacefullyAnnex)`, duration 600 s): temporary (`expire`).
  - `FreedforAll` (`Untargetable` + `NoCapture`): temporary (`expire`).
- `PEACE_BLOCK_TRAITS` block `PeacefullyAnnex` WITHOUT setting unconditional `Untargetable`, leaving the military
  route open subject to its own checks:
  - `HostileVillage`: military only (`military`).
  - `Storm_Village`, `Storm_Village_Reduced`: temporary sandstorm (`expire`).
  - `Ecaz_Sanctuary`: blocks peaceful Annex; non-Ecaz attackability is checked by `Entity.canBeAttacked` (`military`).
  - `CBattle_Summit_Signature`: conquest modifier (`military`).

No shared global map is added by this module; every emitter reads live traits/owner/attackability directly.
Private budget policy (`_pannex_ok`, including the `noreach` exception) and faction holder checks (`_pannex_holder`)
stay in the caller, and final dispatch still uses the engine's own `checkUseAbilityOn` / `canUseAbilityOn` /
`useAbilityOn` checks so unknown mod abilities and faction/global blockers stay authoritative.
"""
from rules.common import _has_trait, _uid

TARGET_BLOCK_TRAITS = (
    ('RenegadeControl', 'renegade_base'),
    ('Devastated', 'expire'),
    ('NukeDevastated', 'expire'),
    ('Abandonned', 'expire'),
    ('FreedforAll', 'expire'),
)

PEACE_BLOCK_TRAITS = (
    ('HostileVillage', 'military'),
    ('Storm_Village', 'expire'),
    ('Storm_Village_Reduced', 'expire'),
    ('Ecaz_Sanctuary', 'military'),
    ('CBattle_Summit_Signature', 'military'),
)


def _emit_trait_blocks(fb, b, cx, obj_e, pairs, blocked, reason=None, change=None):
    """Jump to `blocked` when `obj_e` (ent.Entity register) carries any trait in `pairs` (`(trait_id, change_code)`).
    When `reason` / `change` String registers are provided, assigns the matched trait id / change code before jumping."""
    stubs = []
    for tid, chg in pairs:
        if reason is None and change is None:
            _has_trait(fb, b, cx, obj_e, tid, blocked)
        else:
            lbl = _uid('elb')
            _has_trait(fb, b, cx, obj_e, tid, lbl)
            stubs.append((lbl, tid, chg))
    if stubs:
        ok = _uid('elok')
        fb.op('JAlways', offset=ok)
        for lbl, tid, chg in stubs:
            fb.label(lbl)
            if reason is not None:
                fb.op('Mov', dst=reason, src=fb.string(tid))
            if change is not None:
                fb.op('Mov', dst=change, src=fb.string(chg))
            fb.op('JAlways', offset=blocked)
        fb.label(ok)


def emit_target_block(fb, b, cx, obj_e, blocked, reason=None, change=None, fac=None):
    """Jump to `blocked` when `obj_e` (ent.Entity register) carries a known restriction blocking BOTH peaceful and
    military Annex (`TARGET_BLOCK_TRAITS`), or (when `fac` is passed) when `Entity.canBeAttacked(obj_e, fac)` is false
    (`reason='Untargetable'`, `change='targetable'`). Leaves `HostileVillage` and other attackable villages open."""
    _emit_trait_blocks(fb, b, cx, obj_e, TARGET_BLOCK_TRAITS, blocked, reason=reason, change=change)
    if fac is not None:
        ok = _uid('etok')
        fb.op('JTrue', cond=b.call('ent.Entity.canBeAttacked', obj_e, fac), offset=ok)
        if reason is not None:
            fb.op('Mov', dst=reason, src=fb.string('Untargetable'))
        if change is not None:
            fb.op('Mov', dst=change, src=fb.string('targetable'))
        fb.op('JAlways', offset=blocked)
        fb.label(ok)


def emit_peace_block(fb, b, cx, obj_e, blocked, reason=None, change=None, check_owner=True):
    """Jump to `blocked` when `obj_e` (ent.Entity register) is ineligible for `PeacefullyAnnex`:
    owned structure when `check_owner` is true (`reason='own'`, `change='neutral'`), then `TARGET_BLOCK_TRAITS` and
    `PEACE_BLOCK_TRAITS`."""
    if check_owner:
        ow_ok = _uid('epow')
        fb.op('JNull', reg=b.call('ent.Entity.get_owner', obj_e), offset=ow_ok)
        if reason is not None:
            fb.op('Mov', dst=reason, src=fb.string('own'))
        if change is not None:
            fb.op('Mov', dst=change, src=fb.string('neutral'))
        fb.op('JAlways', offset=blocked)
        fb.label(ow_ok)
    _emit_trait_blocks(fb, b, cx, obj_e, TARGET_BLOCK_TRAITS, blocked, reason=reason, change=change)
    _emit_trait_blocks(fb, b, cx, obj_e, PEACE_BLOCK_TRAITS, blocked, reason=reason, change=change)
