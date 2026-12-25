"""Base-kill campaign section: a running capture keeps its armies (`capkeep`).

Why (killplan 20261218-100309, Fremen on Arn-Al'nit, g1840-1858): the pick was `footcap` Arn-Al'nit at g1840 (P 835684 vs the bar 1.5 x H
556473 = 834709), our 14 armies were in the siege fight there (`footsg` `bs` Fremen, `nf` 10), and the fight cost them 3% of their power: at
g1845 P read 811791 < 834709, the power test dropped the pick (`footx` why 5, `pb` 811791 `pn` 834709) and that pass claimed nobody (a pass
with no village sends no one to it and claims no army at it). The member stamps (`bcmc`) then aged past CLAIM_TTL, and the claim loop's fight
gate renews an army in a fight only while its stamp is live ("a fight suspends commands, not ownership; never recruit by proximity alone",
27e6ad0), so no later pass renewed an army that was still `isFighting`: the pick was back at g1850 (the occupation had begun, so the
occupier test held it: `footann`), but the 14 armies' claims were gone for good (`bcgo` age 8 at g1848, `ownrel` why order at g1858), and
vanilla's Resupply walked them off.

Two readings, both the engine's own state:
 - `siege_ours`: the capture's siege is ours when its occupier faction or its `besiegingFaction` is the faction. REVERSING "Besieging
   faction": `updateSiege` keeps `besiegingFaction` while one of its besiegers remains, and whichever faction holds the siege when the life
   reaches 0 conquers. The power test judges a start (free power against the armies near the village); it is not asked again of a siege that
   runs, whose armies' own fight lowers the reading. It ends when the siege is no longer ours (the armies died or left it: the besieging
   faction changes or clears) or the capture is taken.
 - `owned_member`: an army the muster's own capture record (map `bccap`, set at an accepted capture claim, ended by `ownrel` / a refused claim)
   holds for the village is a member whatever its stamp says. The claim itself still decides (`_claim_member`: another owner's higher
   claim refuses it and ends the record). An army never recorded is not taken by proximity."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.vheg import emit_heg_emerg


def siege_ours(fb, b, cx, fac, village, yes):
    """Jump to `yes` when `fac` holds the siege of structure register `village` (it occupies it, or is its besieging faction), else fall
    through. `village` is not null."""
    u = _uid('cks')
    sg = b.field(b.cast(fb.dyn(village), 'ent.Structure'), 'siege')
    fb.op('JNull', reg=sg, offset=u + 'n')
    fb.op('JEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset=yes)
    fb.op('JEq', a=b.field(sg, 'besiegingFaction'), b=fac, offset=yes)
    fb.label(u + 'n')


def owned_member(fb, b, cx, army, village, yes):
    """Jump to `yes` when the capture record (map `bccap`) holds `army` for entity register `village`, else fall through (also when
    `village` is null)."""
    u = _uid('ckm')
    fb.op('JNull', reg=village, offset=u + 'n')
    ow = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.CAPTURE_TARGET), fb.dyn(army))
    fb.op('JNull', reg=ow, offset=u + 'n')
    oe = fb.reg(cx.t('ent.Entity'))
    fb.op('SafeCast', dst=oe, src=ow)
    fb.op('JEq', a=oe, b=village, offset=yes)
    fb.label(u + 'n')


BC_FF_NEUT_MIL_MIN = 45000.0  # village militia floor (~1.5 units)
VS_EMERG_K = 0.85             # Hegemony Emergency Tier 1 vstrike power multiplier
VS_DESP_K = 0.65              # Hegemony Emergency Tier 2 vstrike power multiplier
VS_EMERG_OWN_W = 0.30         # Hegemony Emergency Tier 1 global owner_pw floor weight (down from 0.45)
VS_DESP_OWN_W = 0.15          # Hegemony Emergency Tier 2 global owner_pw floor weight (down from 0.45)
UNTARGET_IDS = ('FreedforAll', 'Freed', 'Taxed', 'NukeDevastated')  # village traits with attribute Untargetable


def _order_on_actions(fb, b, cx, orders, target, actions, yes):
    """Inline fallback: jump to `yes` when `orders` holds a Military order with `siegeAction` in `actions` targeting `target`."""
    u = _uid('soo')
    fb.op('JNull', reg=orders, offset=u + 'd')
    i, idx = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.field(orders, 'length'))
    b.loop_head(u + 'l')
    fb.op('JSLte', a=i, b=b.const('i32', 0), offset=u + 'd')
    fb.op('Sub', dst=i, a=i, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, i), 'logic.ai.AIOrder', u + 'l')
    ot = b.field(o, 'type')
    fb.op('JNull', reg=ot, offset=u + 'l')
    fb.op('EnumIndex', dst=idx, value=ot)
    fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset=u + 'l')
    sa = b.cast(fb.get(o, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset=u + 'l')
    for act in actions:
        fb.op('JEq', a=b.call('String.__compare', sa, fb.dyn(fb.string(act))), b=b.const('i32', 0), offset=u + 'm')
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'm')
    ts = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', u + 'l')
    fb.op('JEq', a=ts, b=target, offset=yes)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')


def _build_order_on(cx, actions):
    """aimod_order_on(orders, target) -> bool: live Military AIOrder on `target` (`ent.Structure`) with `siegeAction` in `actions`."""
    fb = FB(cx, [cx.t('hl.types.ArrayObj'), cx.t('ent.Structure')], cx.t('bool'))
    b = B(fb)
    orders, target = 0, 1
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=orders, offset='end')
    fb.op('JNull', reg=target, offset='end')
    i, idx = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.field(orders, 'length'))
    b.loop_head('l')
    fb.op('JSLte', a=i, b=b.const('i32', 0), offset='end')
    fb.op('Sub', dst=i, a=i, b=b.const('i32', 1))
    o = b.as_a(b.call('hl.types.ArrayObj.getDyn', orders, i), 'logic.ai.AIOrder', 'l')
    ot = b.field(o, 'type')
    fb.op('JNull', reg=ot, offset='l')
    fb.op('EnumIndex', dst=idx, value=ot)
    fb.op('JNotEq', a=idx, b=b.const('i32', MILITARY), offset='l')
    sa = b.cast(fb.get(o, 'siegeAction'), 'String')
    fb.op('JNull', reg=sa, offset='l')
    for act in actions:
        fb.op('JEq', a=b.call('String.__compare', sa, fb.dyn(fb.string(act))), b=b.const('i32', 0), offset='m')
    fb.op('JAlways', offset='l')
    fb.label('m')
    ts = b.as_a(b.call('logic.ai.AIOrder.getTarget', o), 'ent.Structure', 'l')
    fb.op('JNotEq', a=ts, b=target, offset='l')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def _order_on_call(fb, b, cx, orders, target, actions, key, yes, *, helpers=None, new_ids=None, tmp=None):
    if helpers is not None:
        if key not in helpers:
            helpers[key] = _build_order_on(cx, actions)
        if new_ids is not None:
            new_ids.add(helpers[key])
        r = fb.reg(cx.t('bool')) if tmp is None else tmp
        fb.op('Call2', dst=r, fun=helpers[key], arg0=orders, arg1=target)
        fb.op('JTrue', cond=r, offset=yes)
        return
    _order_on_actions(fb, b, cx, orders, target, actions, yes)


def pillage_order_on(fb, b, cx, orders, target, yes, *, helpers=None, new_ids=None, tmp=None):
    """Jump to `yes` when `orders` (fac's live AIOrder array, may be null) holds a Military Pillage order targeting structure
    register `target` (`ent.Structure`), else fall through. Prevents `muster.py` from adopting our own Pillage raid as a
    campaign capture (111248 Smugglers `Yein` g6240-6340: 5-army Pillage raid `oid 76764` hijacked all 18 campaign armies)."""
    _order_on_call(fb, b, cx, orders, target, ('Pillage',), '_pil_ord', yes, helpers=helpers, new_ids=new_ids, tmp=tmp)


def siege_order_on(fb, b, cx, orders, target, yes, *, helpers=None, new_ids=None, tmp=None):
    """Jump to `yes` when `orders` holds a live Military Annex / Liberate / Pillage order targeting `target` (`ent.Structure`).
    Stops `muster.py` from hijacking our own 2-army vanilla Annex/Liberate orders (Match #24 Corrino `Larnih #2`)."""
    _order_on_call(fb, b, cx, orders, target, ('Annex', 'Liberate', 'Pillage'), '_siege_ord', yes,
                   helpers=helpers, new_ids=new_ids, tmp=tmp)


def skip_own_siege_order(fb, b, cx, orders, target, ent, be, yes, *, helpers=None, new_ids=None, tmp=None):
    """Skip `target` (`ent.Structure`, same entity as `ent`) when `orders` already holds a live Military siege order
    targeting it: any Annex/Liberate/Pillage when `ent != be`, or Pillage only when `ent == be`."""
    u = _uid('sso')
    fb.op('JEq', a=ent, b=be, offset=u + 'be')
    siege_order_on(fb, b, cx, orders, target, yes, helpers=helpers, new_ids=new_ids, tmp=tmp)
    fb.op('JAlways', offset=u + 'd')
    fb.label(u + 'be')
    pillage_order_on(fb, b, cx, orders, target, yes, helpers=helpers, new_ids=new_ids, tmp=tmp)
    fb.label(u + 'd')


def _build_occ_uncontested(cx, helpers):
    """aimod_occ_uncontested(fac, s) -> bool: true when `s` (`ent.Structure`) is already occupied by `fac` with a live
    `occupationAction`, not `contested`, no `hasActiveMilitia()`, and uncontested by hostile threat:
    - neutral (`owner == null`) or non-Annex (Liberate/Pillage): `threat(fac, s, LOCAL) <= 0`
    - enemy-owned `Annex`: `threat(fac, s, 2 * LOCAL) <= 0` AND `owner_pw(fac, s) <= 0`."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Structure')], cx.t('bool'))
    b = B(fb)
    fac, s = 0, 1
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=s, offset='end')
    sg = b.field(s, 'siege')
    fb.op('JNull', reg=sg, offset='end')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset='end')
    fb.op('JNull', reg=b.field(sg, 'occupationAction'), offset='end')
    fb.op('JTrue', cond=b.field(sg, 'contested'), offset='end')
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.hasActiveMilitia', sg), offset='end')
    se = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=se, src=s)
    zero = b.const('f64', 0)
    eann = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=eann, value=False)
    rad = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=rad, src=b.const('f64', LOCAL))
    vo = b.call('ent.Entity.get_owner', se)
    fb.op('JNull', reg=vo, offset='chk_th')
    fb.op('JEq', a=vo, b=fac, offset='chk_th')
    kind = b.call('ent.comp.SiegeComponent.getOccupationActionKind', sg)
    fb.op('JNull', reg=kind, offset='chk_th')
    fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='chk_th')
    fb.op('Bool', dst=eann, value=True)
    fb.op('Mov', dst=rad, src=b.const('f64', 2 * LOCAL))
    fb.label('chk_th')
    th = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=th, fun=helpers['threat'], arg0=fac, arg1=se, arg2=rad)
    fb.op('JSGt', a=th, b=zero, offset='end')
    fb.op('JFalse', cond=eann, offset='ok')
    if 'owner_pw' in helpers:
        fb.op('Call2', dst=th, fun=helpers['owner_pw'], arg0=fac, arg1=s)
        fb.op('JSGt', a=th, b=zero, offset='end')
    fb.label('ok')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def occ_uncontested_mine(fb, b, cx, helpers, fac, s, yes, *, new_ids=None, tmp=None):
    """Jump to `yes` when structure `s` (`ent.Structure`) is occupied by `fac` with a running `occupationAction`,
    uncontested, no active militia, and safe to leave to `occhold` (neutral or Liberate/Pillage: zero LOCAL threat,
    preserving Match #24 `Had-Al'po` Liberate release; enemy-owned Annex: zero 2*LOCAL threat and zero `owner_pw`)."""
    key = '_occ_unc'
    if key not in helpers:
        helpers[key] = _build_occ_uncontested(cx, helpers)
    if new_ids is not None:
        new_ids.add(helpers[key])
    r = fb.reg(cx.t('bool')) if tmp is None else tmp
    fb.op('Call2', dst=r, fun=helpers[key], arg0=fac, arg1=s)
    fb.op('JTrue', cond=r, offset=yes)


def _emit_occ_recenter(cx, ring):
    """Recenter a drifted `occhold` occupier (`dist > ring` from its `occupiedStructure`) onto `occupiedStructure` via
    `ArmySiege`, even when `ffv` is null or moved on. Emitted as its own HL function (non-`build_*` so `inject._trap_src()`
    stays on `bkcamp.build_bk_campaign`, adding 0 registers to `build_bk_campaign`). Returns True when `ArmySiege` was sent."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    fac, x = 0, 1
    sent = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sent, value=False)
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=x, offset='end')
    oc_s = b.field(x, 'occupiedStructure')
    fb.op('JNull', reg=oc_s, offset='end')
    oc_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=oc_e, src=oc_s)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', x, oc_e), b=b.const('f64', ring), offset='end')
    fb.op('JNull', reg=b.call('ent.Entity.getActionDesc', x), offset='idle')
    _throttle(fb, b, cx, 'bcffb', x, BC_DR_BUSY_T, 'end')
    fb.label('idle')
    _throttle(fb, b, cx, 'bcffs', x, BC_DR_T, 'end')
    xe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=xe, src=x)
    _do_on(fb, b, cx, xe, 'ArmySiege', oc_e, fac)
    fb.op('Bool', dst=sent, value=True)
    fb.label('end')
    fb.op('Ret', ret=sent)
    return fb.build()


def occhold_recenter(fb, cx, helpers, fac, x, n, ring, done, *, new_ids=None, tmp=None):
    """If `occhold` army `x` drifted `> ring` from its `occupiedStructure`, recenter it onto `occupiedStructure` via
    `ArmySiege` (independent of `ffv`) and increment `n`; always jumps to `done`."""
    key = '_occ_rec'
    if key not in helpers:
        helpers[key] = _emit_occ_recenter(cx, ring)
    if new_ids is not None:
        new_ids.add(helpers[key])
    r = fb.reg(cx.t('bool')) if tmp is None else tmp
    fb.op('Call2', dst=r, fun=helpers[key], arg0=fac, arg1=x)
    fb.op('JFalse', cond=r, offset=done)
    fb.op('Incr', dst=n)
    fb.op('JAlways', offset=done)


def _build_ff_militia(cx, neutral_floor, militia_fn=None):
    """aimod_ff_militia(tgt) -> f64: real village militia power (both neutral and enemy-owned) floored at
    `neutral_floor` (`BC_FF_NEUT_MIL_MIN = 45000.0`), removing flat 150k phantom militia inflation."""
    fb = FB(cx, [cx.t('ent.Entity')], cx.t('f64'))
    b = B(fb)
    tot = fb.reg(cx.t('f64'))
    zero = b.const('f64', 0)
    floor = b.const('f64', float(neutral_floor))
    fb.op('Mov', dst=tot, src=floor)
    fb.op('JNull', reg=0, offset='end')
    fb.op('Mov', dst=tot, src=zero)
    s = b.as_a(0, 'ent.Structure', 'fl')
    if militia_fn is not None:
        fb.op('Call1', dst=tot, fun=militia_fn, arg0=s)
    else:
        arr = b.call('$HCombatStats.structureCombatStats', s)
        fb.op('JNull', reg=arr, offset='fl')
        n = b.field(arr, 'length')
        i = b.const('i32', 0)
        p = fb.reg(cx.t('f64'))
        b.loop_head('l')
        fb.op('JSGte', a=i, b=n, offset='fl')
        st = b.call('hl.types.ArrayObj.getDyn', arr, i)
        fb.op('Incr', dst=i)
        fb.op('JNull', reg=st, offset='l')
        fb.op('Mov', dst=p, src=b.call('$HPowerScore.singlePowerScore', st))
        fb.op('JSLte', a=p, b=zero, offset='l')
        fb.op('Add', dst=tot, a=tot, b=p)
        fb.op('JAlways', offset='l')
    fb.label('fl')
    fb.op('JSGte', a=tot, b=floor, offset='end')
    fb.op('Mov', dst=tot, src=floor)
    fb.label('end')
    fb.op('Ret', ret=tot)
    return fb.build()


def ff_militia_add(fb, cx, helpers, tgt, ffh, tmp, enemy_mil=None, *, neutral_floor=BC_FF_NEUT_MIL_MIN, new_ids=None):
    """Add real militia power of `tgt` (`ent.Entity`), floored at `neutral_floor`, to `ffh` (`f64` reg)."""
    key = '_ff_mil'
    if key not in helpers:
        helpers[key] = _build_ff_militia(cx, neutral_floor, helpers.get('militia'))
    if new_ids is not None:
        new_ids.add(helpers[key])
    fb.op('Call1', dst=tmp, fun=helpers[key], arg0=tgt)
    fb.op('Add', dst=ffh, a=ffh, b=tmp)


def _build_ff_owner_pw_floor(cx, helpers, own_w):
    """aimod_ff_ownpw(st, fac, tgt, ffh) -> f64: max(ffh, owner_pw(fac, tgt) * w), where w is `own_w` (0.45) normally,
    `VS_EMERG_OWN_W` (0.30) in Hegemony Emergency Tier 1, and `VS_DESP_OWN_W` (0.15) in Tier 2."""
    fb = FB(cx, [cx.t('logic.state.State'), cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64')], cx.t('f64'))
    b = B(fb)
    st, fac, tgt, ffh = 0, 1, 2, 3
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=ffh)
    fb.op('JNull', reg=tgt, offset='end')
    s = b.as_a(tgt, 'ent.Structure', 'end')
    opw = fb.reg(cx.t('f64'))
    fb.op('Call2', dst=opw, fun=helpers['owner_pw'], arg0=fac, arg1=s)
    w = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=w, src=_ratio(fb, b, own_w))
    ow = b.call('ent.Entity.get_owner', tgt)
    fb.op('JNull', reg=ow, offset='mul')
    tier = fb.reg(cx.t('i32'))
    emit_heg_emerg(fb, b, cx, st, fac, ow, tier)
    fb.op('JSLte', a=tier, b=b.const('i32', 0), offset='mul')
    fb.op('Mov', dst=w, src=_ratio(fb, b, VS_EMERG_OWN_W))
    fb.op('JSLt', a=tier, b=b.const('i32', 2), offset='mul')
    fb.op('Mov', dst=w, src=_ratio(fb, b, VS_DESP_OWN_W))
    fb.label('mul')
    fb.op('Mul', dst=opw, a=opw, b=w)
    fb.op('JSLte', a=opw, b=res, offset='end')
    fb.op('Mov', dst=res, src=opw)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def ff_owner_pw_floor(fb, b, cx, helpers, st, fac, tgt, ffh, own_w, *, new_ids=None):
    """Apply `owner_pw * w` floor onto `ffh`, scaling `w` down in Hegemony Emergency (0.45 -> 0.30 / 0.15)."""
    key = '_ff_ownpw'
    if key not in helpers:
        helpers[key] = _build_ff_owner_pw_floor(cx, helpers, own_w)
    if new_ids is not None:
        new_ids.add(helpers[key])
    fb.op('Call4', dst=ffh, fun=helpers[key], arg0=st, arg1=fac, arg2=tgt, arg3=ffh)


def _build_vs_bar_k(cx, bk_press, solo_k):
    """aimod_vs_bark(st, fac, tgt) -> f64: village-strike power multiplier for a leader village `tgt`:
    `solo_k` (1.15) when solo (`VS_VIL_N <= 1` or absent), `bk_press` (1.20) in coalition,
    lowered to `VS_EMERG_K` (0.85) in Hegemony Emergency Tier 1 and `VS_DESP_K` (0.65) in Tier 2."""
    fb = FB(cx, [cx.t('logic.state.State'), cx.t('ent.Faction'), cx.t('ent.Entity')], cx.t('f64'))
    b = B(fb)
    st, fac, tgt = 0, 1, 2
    k = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=k, src=b.const('f64', float(solo_k)))
    fb.op('JNull', reg=tgt, offset='end')
    vno = b.call('ent.Entity.get_owner', tgt)
    fb.op('JNull', reg=vno, offset='end')
    vnv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_VIL_N), fb.dyn(vno))
    fb.op('JNull', reg=vnv, offset='em')
    vnq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=vnq, src=vnv)
    fb.op('JSLte', a=vnq, b=b.const('f64', 1), offset='em')
    fb.op('Mov', dst=k, src=b.const('f64', float(bk_press)))
    fb.label('em')
    tier = fb.reg(cx.t('i32'))
    emit_heg_emerg(fb, b, cx, st, fac, vno, tier)
    fb.op('JSLte', a=tier, b=b.const('i32', 0), offset='end')
    ek = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ek, src=_ratio(fb, b, VS_EMERG_K))
    fb.op('JSLt', a=tier, b=b.const('i32', 2), offset='cl')
    fb.op('Mov', dst=ek, src=_ratio(fb, b, VS_DESP_K))
    fb.label('cl')
    fb.op('JSLte', a=k, b=ek, offset='end')
    fb.op('Mov', dst=k, src=ek)
    fb.label('end')
    fb.op('Ret', ret=k)
    return fb.build()


def vs_bar_k(fb, b, cx, helpers, st, fac, tgt, dst, *, bk_press=BK_PRESS, solo_k=1.15, new_ids=None):
    """`dst` (f64 reg) = village-strike power multiplier for leader village `tgt` (solo / coalition / Hegemony Emergency)."""
    if st is None:
        st = _state(fb, b, cx)
    if fac is None:
        fac = fb.reg(cx.t('ent.Faction'))
        fb.op('Null', dst=fac)
    if helpers is not None:
        key = '_vs_bark'
        if key not in helpers:
            helpers[key] = _build_vs_bar_k(cx, bk_press, solo_k)
        if new_ids is not None:
            new_ids.add(helpers[key])
        fb.op('Call3', dst=dst, fun=helpers[key], arg0=st, arg1=fac, arg2=tgt)
        return
    u = _uid('vbk')
    fb.op('Mov', dst=dst, src=b.const('f64', float(solo_k)))
    vno = b.call('ent.Entity.get_owner', tgt)
    fb.op('JNull', reg=vno, offset=u + 'd')
    vnv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.VS_VIL_N), fb.dyn(vno))
    fb.op('JNull', reg=vnv, offset=u + 'e')
    vnq = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=vnq, src=vnv)
    fb.op('JSLte', a=vnq, b=b.const('f64', 1), offset=u + 'e')
    fb.op('Mov', dst=dst, src=b.const('f64', float(bk_press)))
    fb.label(u + 'e')
    tier = fb.reg(cx.t('i32'))
    emit_heg_emerg(fb, b, cx, st, fac, vno, tier)
    fb.op('JSLte', a=tier, b=b.const('i32', 0), offset=u + 'd')
    ek = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ek, src=_ratio(fb, b, VS_EMERG_K))
    fb.op('JSLt', a=tier, b=b.const('i32', 2), offset=u + 'c')
    fb.op('Mov', dst=ek, src=_ratio(fb, b, VS_DESP_K))
    fb.label(u + 'c')
    fb.op('JSLte', a=dst, b=ek, offset=u + 'd')
    fb.op('Mov', dst=dst, src=ek)
    fb.label(u + 'd')


def ff_send_cap(fb, b, att, vsm, x, ffv, be, ffsp, ffcap, att_r, skip, ok_lbl):
    """Muster claim-loop send cap (`muster.py` `mu_ok`):
    - No capture (`ffv == null`): bypass (`ok_lbl`).
    - Distance cap (`att_r` = BC_ATT_R): applies only in non-strike attrition (`att && !vsm`), matching `_ff_power`.
    - Power cap (`ffsp >= ffcap`): applies whenever `ffv` is neutral (`owner == null`) OR (`att && !(vsm && ffv == be)`).
      Bypassed only on the contested enemy strike village (`vsm && ffv == be && owner != null`) or an enemy-owned
      Phase-0/1 foothold (`!att && owner != null`)."""
    u = _uid('ffsc')
    fb.op('JNull', reg=ffv, offset=ok_lbl)
    fb.op('JFalse', cond=att, offset=u + 'cap')
    fb.op('JTrue', cond=vsm, offset=u + 'cap')
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', x, ffv), b=b.const('f64', att_r), offset=skip)
    fb.label(u + 'cap')
    fb.op('JNull', reg=b.call('ent.Entity.get_owner', ffv), offset=u + 'chk')
    fb.op('JFalse', cond=att, offset=ok_lbl)
    fb.op('JFalse', cond=vsm, offset=u + 'chk')
    fb.op('JEq', a=ffv, b=be, offset=ok_lbl)
    fb.label(u + 'chk')
    fb.op('JSGte', a=ffsp, b=ffcap, offset=skip)


def _untarget_left(fb, b, cx, obj, now, left):
    """left (f64 reg) = seconds until the longest temporary application of an UNTARGET_IDS trait on `obj` ends
    (`TraitsManager.getAppEndTime`: startTime + duration, null when not temporary); -1 when none."""
    head, fin, done, hit = _uid('ulh'), _uid('ulf'), _uid('uld'), _uid('ulx')
    fb.op('Mov', dst=left, src=b.const('f64', -1))
    tm = b.call('ent.Object.get_traits', obj)
    fb.op('JNull', reg=tm, offset=done)
    arr = b.cast(fb.get(tm, 'applications', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=arr, offset=done)
    i = fb.reg(cx.t('i32'))
    best, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    fb.op('Mov', dst=best, src=b.const('f64', -1))
    b.loop_head(head)
    fb.op('JSGte', a=i, b=b.field(arr, 'length'), offset=fin)
    app = b.cast(b.call('hl.types.ArrayObj.getDyn', arr, i), 'logic.Application')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=app, offset=head)
    aid = b.field(app, 'id')
    fb.op('JNull', reg=aid, offset=head)
    for tid in UNTARGET_IDS:
        fb.op('JEq', a=b.call('String.__compare', aid, fb.dyn(fb.string(tid))), b=b.const('i32', 0), offset=hit)
    fb.op('JAlways', offset=head)
    fb.label(hit)
    fb.op('JNull', reg=b.field(app, 'style'), offset=head)
    et = b.call('logic.TraitsManager.getAppEndTime', tm, app)
    fb.op('JNull', reg=et, offset=head)
    fb.op('SafeCast', dst=q, src=et)
    fb.op('Sub', dst=q, a=q, b=now)
    fb.op('JSLte', a=q, b=best, offset=head)
    fb.op('Mov', dst=best, src=q)
    fb.op('JAlways', offset=head)
    fb.label(fin)
    fb.op('JSLt', a=best, b=b.const('f64', 0), offset=done)
    fb.op('Mov', dst=left, src=best)
    fb.label(done)


def nearest_nodrain_struct(fb, b, cx, fac, target, fallback, dst):
    """`dst` (ent.Entity reg) = `fac`'s own structure on a no-drain zone (`_nodrain_zone`) nearest entity register `target`,
    or `fallback` (may be null) when `fac` has none. Keeps a capture village's gathering point anchored beside the village
    itself rather than beside `be`'s staging (`stg`): switching `be` (`Arrakeen` -> `Gur-nun`) must never yank an unchanged
    capture's gathering point across the map (111248 Smugglers `Arkanim` g6145-6225: `Eygah` 331 -> `Shatar` 216 instead of
    `Hay-ur` 176)."""
    u = _uid('nns')
    fb.op('Mov', dst=dst, src=fallback)
    fb.op('JNull', reg=fac, offset=u + 'd')
    ss = b.cast(fb.get(fac, 'structures', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=ss, offset=u + 'd')
    i = fb.reg(cx.t('i32'))
    bd, d = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    fb.op('Mov', dst=bd, src=b.const('f64', 1 << 20))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=i, b=b.field(ss, 'length'), offset=u + 'd')
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', ss, i), 'ent.Entity')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset=u + 'l')
    sz = b.call('ent.Entity.get_zone', s)
    fb.op('JNull', reg=sz, offset=u + 'l')
    _nodrain_zone(fb, b, cx, fac, sz, u + 'l')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', s, target))
    fb.op('JSGte', a=d, b=bd, offset=u + 'l')
    fb.op('Mov', dst=bd, src=d)
    fb.op('Mov', dst=dst, src=s)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')


def ff_gather_point(fb, b, cx, fac, ffv, stg, gather_d, gpx, gpy, gpq, gpd, done):
    """Set `(gpx, gpy)` to the no-drain gathering point for capture village `ffv`: `gather_d` from `ffv` toward our own
    no-drain structure nearest `ffv` (`ffgs`, fallback `stg`) when that point is on no-drain ground and `dist >= gather_d + 20`,
    else at `ffgs`. Jumps to `done` (or falls through when `done` is placed right after)."""
    u = _uid('ffgp')
    fb.op('Mov', dst=gpx, src=b.field(ffv, 'posx'))
    fb.op('Mov', dst=gpy, src=b.field(ffv, 'posy'))
    ffgs = fb.reg(cx.t('ent.Entity'))
    nearest_nodrain_struct(fb, b, cx, fac, ffv, stg, ffgs)
    fb.op('JNull', reg=ffgs, offset=done)
    fb.op('Sub', dst=gpq, a=b.field(ffgs, 'posx'), b=gpx)
    fb.op('Sub', dst=gpd, a=b.field(ffgs, 'posy'), b=gpy)
    ffgl = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=ffgl, src=b.call('ent.Entity.getDistTo', ffgs, ffv))
    fb.op('JSLt', a=ffgl, b=b.const('f64', gather_d + 20), offset=u + 'h')
    fb.op('SDiv', dst=gpq, a=gpq, b=ffgl)
    fb.op('SDiv', dst=gpd, a=gpd, b=ffgl)
    fb.op('Mul', dst=gpq, a=gpq, b=b.const('f64', gather_d))
    fb.op('Mul', dst=gpd, a=gpd, b=b.const('f64', gather_d))
    fb.op('Add', dst=gpx, a=gpx, b=gpq)
    fb.op('Add', dst=gpy, a=gpy, b=gpd)
    # the pack waits only where its armies don't drain (`_nodrain_zone`): a point on neutral or enemy ground falls back to `ffgs`
    fgg0 = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=fgg0, **{'global': cx.global_of('$Game')})
    fgw0 = b.field(b.field(fgg0, 'inst'), 'world')
    fb.op('JNull', reg=fgw0, offset=u + 'h')
    fgz0 = b.call('world.World.getZoneAt', fgw0, gpx, gpy)
    fb.op('JNull', reg=fgz0, offset=u + 'h')
    _nodrain_zone(fb, b, cx, fac, fgz0, u + 'h')
    fb.op('JAlways', offset=done)
    fb.label(u + 'h')
    fb.op('Mov', dst=gpx, src=b.field(ffgs, 'posx'))
    fb.op('Mov', dst=gpy, src=b.field(ffgs, 'posy'))
