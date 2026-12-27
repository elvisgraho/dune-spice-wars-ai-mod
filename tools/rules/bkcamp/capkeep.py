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
from rules.bkcamp.gohelper import BAIT_TGT, BAIT_TGT_T, BC_BAIT_PARITY, get_need_bait
from rules.deployunits import deploy_move_owned
from rules.occhold import OCC_SAFE_SKIP_D, emit_safe_pos, strip_noncombat_orders
from rules.commands import _if_rejected, _moving_to_point
from rules.micro import skip_withdrawing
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
OCCHOLD_LIB_GUARD = 3         # enemy-owned Liberate/Annex: required healthy pinned guard count before rolling surplus on
OCCHOLD_LOCAL_TH_K = 0.50     # release surplus when threat <= 0.50 * pinned_pw
OCC_UNCONTESTED_R = 360.0     # threat scan radius for _build_occ_uncontested (catches adjacent-zone stacks at 252-360u)
RESCUE_OCC_MAX = 3            # decaying-occupation rescue: dispatch up to 3 nearest healthy armies
RESCUE_OCC_R = 280.0          # decaying-occupation rescue: max search radius (map units)
RESCUE_OCC_LIFE = 0.45        # decaying-occupation rescue: min army life ratio
RESCUE_OCC_SUP = 0.25         # decaying-occupation rescue: min army supply ratio beyond RESCUE_NEAR_SUP_D (<= 60u: any > 0)
RESCUE_NEAR_SUP_D = 60.0      # decaying-occupation rescue: only armies <= 60u bypass RESCUE_OCC_SUP
RESCUE_OCC_T = 8.0            # decaying-occupation rescue: per-army dispatch throttle (s)
VS_EMERG_NEUT_GAIN = 120.0    # Hegemony Emergency: neutral village must be > 120u closer to leader Main Base than ndland
BC_BAIT_MIN_D = 100.0         # Army-First baiting: leader border village min distance from base (outside 80u base guns)
BC_BAIT_MAX_D = 450.0         # Army-First baiting: leader border village max distance from base
BC_BAIT_TH_R = 250.0          # Army-First baiting: radius to detect parked enemy field armies near candidate village
BC_BAIT_KEY_BASE = -10000.0   # Army-First baiting: negative key base so leader bait villages outrank neutral fallbacks
BC_BAIT_TH_BASE = 2000.0      # Army-First baiting: preference bonus when enemy field units are parked near village
BC_BAIT_TH_CAP = 2000.0       # Army-First baiting: max extra preference bonus scaled by parked enemy power
BC_BAIT_TH_SCALE = 0.002      # Army-First baiting: parked enemy power -> key bonus (1 / 500)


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
    `occupationAction`, not `contested`, no `hasActiveMilitia()`, and safe to leave to `occhold`:
    - neutral (`owner == null`) or enemy `Pillage`: `threat(fac, s, OCC_UNCONTESTED_R) <= 0`
    - enemy-owned `Liberate` or `Annex`: `>= OCCHOLD_LIB_GUARD` (3) healthy in-range occupiers AND hostile threat
      within `OCC_UNCONTESTED_R` (360u) `<= OCCHOLD_LOCAL_TH_K * pinned_pw` (top-3 healthy occupiers' power)."""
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
    zero, local, scan_r = b.const('f64', 0), b.const('f64', LOCAL), b.const('f64', OCC_UNCONTESTED_R)
    is_la = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=is_la, value=False)
    vo = b.call('ent.Entity.get_owner', se)
    fb.op('JNull', reg=vo, offset='chk_neut')
    fb.op('JEq', a=vo, b=fac, offset='chk_neut')
    kind = b.call('ent.comp.SiegeComponent.getOccupationActionKind', sg)
    fb.op('JNull', reg=kind, offset='chk_neut')
    fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Liberate'))), b=b.const('i32', 0), offset='set_la')
    fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='chk_neut')
    fb.label('set_la')
    fb.op('Bool', dst=is_la, value=True)
    fb.label('chk_neut')
    fb.op('JTrue', cond=is_la, offset='chk_la')
    th = fb.reg(cx.t('f64'))
    fb.op('Call3', dst=th, fun=helpers['threat'], arg0=fac, arg1=se, arg2=scan_r)
    fb.op('JSGt', a=th, b=zero, offset='end')
    fb.op('JAlways', offset='ok')
    fb.label('chk_la')
    # Enemy-owned Liberate/Annex: require >= OCCHOLD_LIB_GUARD (3) healthy in-range occupiers and low local threat
    occ_apd = b.field(sg, 'occupyingArmies')
    fb.op('JNull', reg=occ_apd, offset='end')
    occ_raw = b.field(occ_apd, 'array')
    fb.op('JNull', reg=occ_raw, offset='end')
    occ_arr = b.cast(occ_raw, 'hl.types.ArrayObj')
    fb.op('JNull', reg=occ_arr, offset='end')
    olen = b.field(occ_arr, 'length')
    fb.op('JSLt', a=olen, b=b.const('i32', OCCHOLD_LIB_GUARD), offset='end')
    life_min = _ratio(fb, b, PICK_LIFE)
    i, hcnt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    fb.op('Mov', dst=hcnt, src=b.const('i32', 0))
    p, sq = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    p1, p2, p3 = (fb.reg(cx.t('f64')) for _ in range(3))
    for pr in (p1, p2, p3):
        fb.op('Mov', dst=pr, src=zero)
    a = _army_loop(fb, b, occ_arr, olen, i, 'ol', 'od')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', a), b=fac, offset='ol')
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, a), offset='ol')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset='ol')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=life_min, offset='ol')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', a), b=zero, offset='ol_sok')
    fb.op('JSLte', a=b.call('ent.Army.get_supply', a), b=zero, offset='ol')
    fb.label('ol_sok')
    fb.op('Incr', dst=hcnt)
    if 'pw' in helpers:
        fb.op('Call1', dst=p, fun=helpers['pw'], arg0=a)
    else:
        fb.op('Mov', dst=p, src=zero)
    fb.op('JSLte', a=p, b=p1, offset='o2')
    fb.op('Mov', dst=p3, src=p2)
    fb.op('Mov', dst=p2, src=p1)
    fb.op('Mov', dst=p1, src=p)
    fb.op('JAlways', offset='ol')
    fb.label('o2')
    fb.op('JSLte', a=p, b=p2, offset='o3')
    fb.op('Mov', dst=p3, src=p2)
    fb.op('Mov', dst=p2, src=p)
    fb.op('JAlways', offset='ol')
    fb.label('o3')
    fb.op('JSLte', a=p, b=p3, offset='ol')
    fb.op('Mov', dst=p3, src=p)
    fb.op('JAlways', offset='ol')
    fb.label('od')
    fb.op('JSLt', a=hcnt, b=b.const('i32', OCCHOLD_LIB_GUARD), offset='end')
    th_fn = helpers.get('nvil_threat') or helpers['threat']
    fb.op('Call3', dst=th, fun=th_fn, arg0=fac, arg1=se, arg2=scan_r)
    if 'neutral' in helpers:
        fb.op('Call3', dst=sq, fun=helpers['neutral'], arg0=fac, arg1=se, arg2=local)
        fb.op('Add', dst=th, a=th, b=sq)
    if 'cover' in helpers:
        no_ent = fb.reg(cx.t('ent.Entity'))
        fb.op('Null', dst=no_ent)
        t_false = fb.reg(cx.t('bool'))
        fb.op('Bool', dst=t_false, value=False)
        no_arr = fb.reg(cx.t('hl.types.ArrayObj'))
        fb.op('Null', dst=no_arr)
        fb.op('CallN', dst=sq, fun=helpers['cover'], args=[fac, se, no_ent, t_false, no_arr])
        fb.op('Add', dst=th, a=th, b=sq)
    pin_pw = fb.reg(cx.t('f64'))
    fb.op('Add', dst=pin_pw, a=p1, b=p2)
    fb.op('Add', dst=pin_pw, a=pin_pw, b=p3)
    fb.op('Mul', dst=pin_pw, a=pin_pw, b=_ratio(fb, b, OCCHOLD_LOCAL_TH_K))
    fb.op('JSGt', a=th, b=pin_pw, offset='end')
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


def _emit_occ_recenter(cx, ring, helpers=None):
    """Send out-of-range `occhold` occupier (`!isInOccupationRange` and `dist > ring` from its `occupiedStructure`) back
    via `ArmySiege`, guarded by `!isFighting` and `!wormonly` inside a try/catch trap. In-ring recentering is owned solely
    by `occhold._emit_occ_recenter_sweep` (combat-aware). Emitted as its own HL function (adding 0 regs to
    `build_bk_campaign`). Returns True when a command was sent."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army')], cx.t('bool'))
    b = B(fb)
    fac, x = 0, 1
    sent = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=sent, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=x, offset='end')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', x), offset='end')
    xe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=xe, src=x)
    wh_fn = helpers.get('wormonly') if helpers else None
    if wh_fn is not None:
        whq = fb.reg(cx.t('bool'))
        fb.op('Call1', dst=whq, fun=wh_fn, arg0=xe)
        fb.op('JTrue', cond=whq, offset='end')
    oc_s = b.field(x, 'occupiedStructure')
    fb.op('JNull', reg=oc_s, offset='end')
    sg = b.field(oc_s, 'siege')
    fb.op('JNull', reg=sg, offset='asg_chk')
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', sg, x), offset='end')
    fb.label('asg_chk')
    oc_e = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=oc_e, src=oc_s)
    fb.op('JSLte', a=b.call('ent.Entity.getDistTo', x, oc_e), b=b.const('f64', float(ring)), offset='end')
    _approaching_attack(fb, b, cx, x, fb.string('ArmySiege'), oc_e, 'end')
    fb.op('JNull', reg=b.call('ent.Entity.getActionDesc', x), offset='idle')
    _throttle(fb, b, cx, 'bcffb', x, BC_DR_BUSY_T, 'end')
    fb.label('idle')
    _throttle(fb, b, cx, 'bcffs', x, BC_DR_T, 'end')
    siege = _do_on(fb, b, cx, xe, 'ArmySiege', oc_e, fac)
    _if_rejected(fb, b, cx, siege, 'end')
    fb.op('Bool', dst=sent, value=True)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=sent)
    return fb.build()


def occhold_recenter(fb, cx, helpers, fac, x, n, ring, done, *, new_ids=None, tmp=None):
    """If `occhold` army `x` drifted outside occupation range (`> ring`) from its `occupiedStructure`, send it back via
    `ArmySiege` (independent of `ffv`) and increment `n`; always jumps to `done`."""
    key = '_occ_rec'
    if key not in helpers:
        helpers[key] = _emit_occ_recenter(cx, ring, helpers)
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


def ff_send_cap(fb, b, att, vsm, x, ffv, be, ffsp, ffcap, att_r, skip, ok_lbl, *, sbait=None):
    """Muster claim-loop send cap (`muster.py` `mu_ok`):
    - No capture (`ffv == null`) or active Army-First bait (`sbait` True): bypass (`ok_lbl`, commit full stack).
    - Distance cap (`att_r` = BC_ATT_R): applies only in non-strike attrition (`att && !vsm`), matching `_ff_power`.
    - Power cap (`ffsp >= ffcap`): applies whenever `ffv` is neutral (`owner == null`) OR (`att && !(vsm && ffv == be)`).
      Bypassed only on the contested enemy strike village (`vsm && ffv == be && owner != null`) or an enemy-owned
      Phase-0/1 foothold (`!att && owner != null`)."""
    u = _uid('ffsc')
    fb.op('JNull', reg=ffv, offset=ok_lbl)
    if sbait is not None:
        fb.op('JTrue', cond=sbait, offset=ok_lbl)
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


def ff_att_r_gate(fb, b, att, vsm, sbait, ffa, tgt, ld, att_r, skip, ok_lbl):
    """`_ff_power` distance gate: bypass `BC_ATT_R` outside attrition, in `vsm`, or for leader villages under `sbait`."""
    u = _uid('far')
    fb.op('JFalse', cond=att, offset=ok_lbl)
    fb.op('JTrue', cond=vsm, offset=ok_lbl)
    fb.op('JFalse', cond=sbait, offset=u)
    fb.op('JEq', a=b.call('ent.Entity.get_owner', tgt), b=ld, offset=ok_lbl)
    fb.label(u)
    fb.op('JSGt', a=b.call('ent.Entity.getDistTo', ffa, tgt), b=b.const('f64', att_r), offset=skip)


def bait_free_pay(fb, sbait, ffo, ld, pay_lbl):
    """Allow 0-Authority Liberate fallback for leader villages when `sbait` is active (never for neutral stepping stones)."""
    u = _uid('bfp')
    fb.op('JFalse', cond=sbait, offset=u)
    fb.op('JEq', a=ffo, b=ld, offset=pay_lbl)
    fb.label(u)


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


def _emit_ff_gp_ok(cx):
    """Standalone HL helper `(fac, x, y) -> bool`: True when `(x, y)` is on a no-drain zone and walkable
    (`!world.WorldBase.getCollide(world, pt, null)`). Keeps `build_bk_campaign` reg count down."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('f64'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    fac, gx, gy = 0, 1, 2
    ok = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=ok, value=False)
    g0 = fb.reg(cx.t('$Game'))
    fb.op('GetGlobal', dst=g0, **{'global': cx.global_of('$Game')})
    w0 = b.field(b.field(g0, 'inst'), 'world')
    fb.op('JNull', reg=w0, offset='end')
    z0 = b.call('world.World.getZoneAt', w0, gx, gy)
    fb.op('JNull', reg=z0, offset='end')
    _nodrain_zone(fb, b, cx, fac, z0, 'end')
    gc = cx.fn('world.WorldBase.getCollide')
    gca = [a.value for a in cx.code.types[gc.type.value].definition.args]
    wb, pt, nr = fb.reg(gca[0]), fb.reg(gca[1]), fb.reg(gca[2])
    fb.op('Mov', dst=wb, src=w0)
    fb.op('New', dst=pt)
    pf = [f.name.resolve(cx.code) for f in cx.code.types[gca[1]].definition.fields]
    fb.op('SetField', obj=pt, field=pf.index('x'), src=gx)
    fb.op('SetField', obj=pt, field=pf.index('y'), src=gy)
    fb.op('Null', dst=nr)
    blk = fb.reg(cx.code.types[gc.type.value].definition.ret.value)
    fb.op('Call3', dst=blk, fun=gc.findex.value, arg0=wb, arg1=pt, arg2=nr)
    fb.op('JTrue', cond=blk, offset='end')
    fb.op('Bool', dst=ok, value=True)
    fb.label('end')
    fb.op('Ret', ret=ok)
    return fb.build()


def ff_gather_point(fb, b, cx, fac, ffv, stg, gather_d, gpx, gpy, gpq, gpd, done, *, helpers=None, new_ids=None):
    """Set `(gpx, gpy)` to the no-drain walkable gathering point for capture village `ffv`: `gather_d` from `ffv`
    toward our own no-drain structure nearest `ffv` (`ffgs`, fallback `stg`) when on no-drain walkable ground and
    `dist >= gather_d + 20`, else at `ffgs`. Jumps to `done` (or falls through when `done` is placed right after)."""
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
    store = helpers if helpers is not None else cx.__dict__
    if '_ff_gp_ok' not in store:
        store['_ff_gp_ok'] = _emit_ff_gp_ok(cx)
    if new_ids is not None:
        new_ids.add(store['_ff_gp_ok'])
    gok = fb.reg(cx.t('bool'))
    fb.op('Call3', dst=gok, fun=store['_ff_gp_ok'], arg0=fac, arg1=gpx, arg2=gpy)
    fb.op('JFalse', cond=gok, offset=u + 'h')
    fb.op('JAlways', offset=done)
    fb.label(u + 'h')
    fb.op('Mov', dst=gpx, src=b.field(ffgs, 'posx'))
    fb.op('Mov', dst=gpy, src=b.field(ffgs, 'posy'))


def _emit_fh_occ_hold(cx):
    """Standalone HL helper (non-`build_*`, 0 extra regs in `build_bk_campaign`): `(fac, siege) -> bool`.
    Returns True to keep holding Phase 2, False to release:
    - No `occupationAction` yet or `Annex`: True.
    - `Liberate`: True while contested, militia active, or fewer than `OCCHOLD_LIB_GUARD` (3) healthy in-range
      occupiers; False once >= 3 healthy occupiers are pinned inside the ring (kept by `occhold`).
    - Anything else (e.g. `Pillage`): False."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.comp.SiegeComponent')], cx.t('bool'))
    b = B(fb)
    fac, siege = 0, 1
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=siege, offset='end')
    fb.op('JNull', reg=b.field(siege, 'occupationAction'), offset='hold')
    kind = b.call('ent.comp.SiegeComponent.getOccupationActionKind', siege)
    fb.op('JNull', reg=kind, offset='end')
    fb.op('JEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Annex'))), b=b.const('i32', 0), offset='hold')
    fb.op('JNotEq', a=b.call('String.__compare', kind, fb.dyn(fb.string('Liberate'))), b=b.const('i32', 0), offset='end')
    fb.op('JTrue', cond=b.field(siege, 'contested'), offset='hold')
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.hasActiveMilitia', siege), offset='hold')
    occ_apd = b.field(siege, 'occupyingArmies')
    fb.op('JNull', reg=occ_apd, offset='hold')
    occ_raw = b.field(occ_apd, 'array')
    fb.op('JNull', reg=occ_raw, offset='hold')
    occ_arr = b.cast(occ_raw, 'hl.types.ArrayObj')
    fb.op('JNull', reg=occ_arr, offset='hold')
    olen = b.field(occ_arr, 'length')
    fb.op('JSLt', a=olen, b=b.const('i32', OCCHOLD_LIB_GUARD), offset='hold')
    life_min, sup_min = _ratio(fb, b, PICK_LIFE), _ratio(fb, b, DR_HOLD_SUP)
    i, hcnt = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    sq = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=hcnt, src=b.const('i32', 0))
    a = _army_loop(fb, b, occ_arr, olen, i, 'fhl', 'hold')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', a), b=fac, offset='fhl')
    fb.op('JFalse', cond=b.call('ent.comp.SiegeComponent.isInOccupationRange', siege, a), offset='fhl')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset='fhl')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=life_min, offset='fhl')
    _supply_share(fb, b, cx, a, 'fhl', q=sq)
    fb.op('JSLt', a=sq, b=sup_min, offset='fhl')
    fb.op('Incr', dst=hcnt)
    fb.op('JSGte', a=hcnt, b=b.const('i32', OCCHOLD_LIB_GUARD), offset='end')
    fb.op('JAlways', offset='fhl')
    fb.label('hold')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def fh_occ_hold(fb, b, cx, fac, siege, ok, no):
    """Phase-2 foothold hold check for `_foothold_wait_left`: delegates to cached `_emit_fh_occ_hold`."""
    fid = cx.__dict__.get('_fh_occ_hold_fid')
    if fid is None:
        fid = _emit_fh_occ_hold(cx)
        cx.__dict__['_fh_occ_hold_fid'] = fid
    r = fb.reg(cx.t('bool'))
    fb.op('Call2', dst=r, fun=fid, arg0=fac, arg1=siege)
    fb.op('JTrue', cond=r, offset=ok)
    fb.op('JAlways', offset=no)


def _emit_skip_other_occhold(cx, helpers):
    """Standalone HL helper: `(army, tgt) -> bool`, True when `army` is pinned by `occhold` on a DIFFERENT village."""
    fb = FB(cx, [cx.t('ent.Army'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    army, tgt = 0, 1
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=army, offset='end')
    ocs = b.field(army, 'occupiedStructure')
    fb.op('JNull', reg=ocs, offset='end')
    oce = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=oce, src=ocs)
    fb.op('JEq', a=oce, b=tgt, offset='end')
    fb.op('Call1', dst=res, fun=helpers['occhold'], arg0=army)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def skip_other_occhold(fb, b, cx, helpers, army, tgt, skip, *, new_ids=None, tmp=None):
    """Skip `army` in power/pack counts for `tgt` when `army` is pinned by `occhold` on a DIFFERENT village (0 regs with `tmp`)."""
    if 'occhold' not in helpers:
        return
    key = '_sk_oocc'
    if key not in helpers:
        helpers[key] = _emit_skip_other_occhold(cx, helpers)
    if new_ids is not None:
        new_ids.add(helpers[key])
    r = fb.reg(cx.t('bool')) if tmp is None else tmp
    fb.op('Call2', dst=r, fun=helpers[key], arg0=army, arg1=tgt)
    fb.op('JTrue', cond=r, offset=skip)


def _emit_footann_anchor(cx, helpers):
    """Standalone HL helper `(fac, ffv) -> void` (own try/catch, 0 extra regs in `build_bk_campaign`): scans
    `ffv.siege.occupyingArmies` right after `footann`, strips `RESUPPLY`/`PATROL`/`DISCOVERY`, and moves to `getSafePosition`."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity')], cx.t('void'))
    b, fac, ffv, void = B(fb), 0, 1, fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='end')
    sg = b.field(b.as_a(ffv, 'ent.Structure', 'end'), 'siege')
    fb.op('JNull', reg=sg, offset='end')
    occ_arr = b.cast(fb.get(sg, 'occupyingArmies', 'array'), 'hl.types.ArrayObj')
    fb.op('JNull', reg=occ_arr, offset='end')
    ords = b.cast(fb.get(fac, 'aiController', 'aiOrders', 'orders'), 'hl.types.ArrayObj')
    zi, one = b.const('i32', 0), b.const('i32', 1)
    i, k, ix = (fb.reg(cx.t('i32')) for _ in range(3))
    ae, wh, wh_fn = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('bool')), helpers.get('wormonly')
    a = _army_loop(fb, b, occ_arr, b.field(occ_arr, 'length'), i, 'al', 'end')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', a), b=fac, offset='al')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset='al')
    skip_withdrawing(fb, b, cx, a, b.field(_state(fb, b, cx), 'time'), 'al')
    strip_noncombat_orders(fb, b, cx, ords, a, fb.dyn(a), k, ix, zi, one, 'mv')
    fb.label('mv')
    fb.op('Mov', dst=ae, src=a)
    if wh_fn is not None:
        fb.op('Call1', dst=wh, fun=wh_fn, arg0=ae)
        fb.op('JTrue', cond=wh, offset='al')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', a), offset='al')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', a), offset='al')
    sx, sy = emit_safe_pos(fb, b, cx, ffv, ae)
    _moving_to_point(fb, b, cx, a, sx, sy, OCC_SAFE_SKIP_D, 'al')
    _move_to(fb, b, cx, a, sx, sy, fac)
    fb.op('JAlways', offset='al')
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def emit_footann_anchor(fb, cx, helpers, fac, ffv, *, new_ids=None, void=None):
    """Anchor occupiers of `ffv` right after `footann` succeeds (0 extra regs in `build_bk_campaign` with `void`)."""
    if '_footann_anc' not in helpers:
        helpers['_footann_anc'] = _emit_footann_anchor(cx, helpers)
    if new_ids is not None:
        new_ids.add(helpers['_footann_anc'])
    fb.op('Call2', dst=fb.reg(cx.t('void')) if void is None else void, fun=helpers['_footann_anc'], arg0=fac, arg1=ffv)


def _emit_rescue_prep(cx):
    """Standalone HL helper `(fac, rx, ve, t) -> bool` for `_emit_rescue_decay_occ` (0 extra regs in caller):
    1. Strips `rx` from any live vanilla `PATROL` / `RESUPPLY` / `DISCOVERY` order via `_take_army` (returns True if any
       order was stripped so the rescue ArmySiege fires immediately instead of waiting on throttle).
    2. Clears stale Flee / retreat-lock maps (`fmt`, `fmx`, `fmy`, `fmsent`, `fled`) after caller verified not fleeing.
    3. Stamps expiring rescue claims (`bcresv = ve`, `CLAIMED = t`, `tkp = P_CAPTURE`, `tkt = t`) so `Patrol` /
       `Discovery` / `Defense` / `Siege` respect the rescuer cleanly for `CLAIM_TTL` (8 s) with zero permanent
       `CAPTURE_TARGET` leak and no `ourmv` micro-lock."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Army'), cx.t('ent.Entity'), cx.t('f64')], cx.t('bool'))
    b, fac, rx, ve, t = B(fb), 0, 1, 2, 3
    stripped = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=stripped, value=False)
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=rx, offset='end')
    rxd, td = fb.dyn(rx), fb.dyn(t)
    ords = b.cast(fb.get(fac, 'aiController', 'aiOrders', 'orders'), 'hl.types.ArrayObj')
    k, ix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    strip_noncombat_orders(fb, b, cx, ords, rx, rxd, k, ix, b.const('i32', 0), b.const('i32', 1), 'ord_d',
                           stripped=stripped)
    fb.label('ord_d')
    # 2. Clear stale Flee / retreat-lock state (caller verified healthy HP, adequate supply, and not actively fleeing)
    for mname in ('fmt', 'fmx', 'fmy', 'fmsent', 'fled'):
        b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, mname), rxd)
    # 3. Stamp expiring rescue ownership & P_CAPTURE task claim (no permanent CAPTURE_TARGET leak, no ourmv micro-lock)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'bcresv'), rxd, fb.dyn(ve))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.CLAIMED), rxd, td)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'tkp'), rxd, fb.dyn(b.const('f64', P_CAPTURE)))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'tkt'), rxd, td)
    fb.label('end')
    fb.end_try(guard)
    fb.op('Ret', ret=stripped)
    return fb.build()


def _emit_rescue_decay_occ(cx, helpers):
    """Decaying-occupation rescue sweeper emitted as its own HL function (non-`build_*` so `inject._trap_src()` stays
    on `bkcamp.build_bk_campaign`, adding 0 registers to `build_bk_campaign`). Args: `(fac, st)` -> void.
    Scans `st.villages` for any living village with `getOccupierFaction(sg) == fac`, `occupationAction != null`, and
    no occupier in range (`!hasOccupierInRange(sg)` -> decaying!), and dispatches up to `RESCUE_OCC_MAX` (3) nearest
    healthy (`life >= 0.45`, `sup > 0` within `RESCUE_NEAR_SUP_D = 60u` else `>= 0.25`, `getSpeed > 0`, `hasControl`,
    `!isFighting`, `!isFlying`, `!wormonly`/`wormheld`, `!_emerg_held`, not fresh `fled`/`flee_owned`, not occupying
    another village, not in Phase-2 `MARCH_GO`, not in a `MILITARY`/`DEFENSE`/`Investigate` order, not live `_claimed`
    above `P_DEFENSE` unless already rescuing this village) own armies within `RESCUE_OCC_R` (280u), stripping any
    `Patrol`/`Resupply`/`Discovery` order, stamping `CLAIMED`/`P_CAPTURE`, and sending `ArmySiege`."""
    prep_fn = helpers.get('_rescue_prep')
    if prep_fn is None:
        prep_fn = _emit_rescue_prep(cx)
        helpers['_rescue_prep'] = prep_fn
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('logic.state.State')], cx.t('void'))
    b = B(fb)
    fac, st = 0, 1
    void = fb.reg(cx.t('void'))
    guard = fb.try_()
    fb.op('JNull', reg=fac, offset='ro_d')
    fb.op('JNull', reg=st, offset='ro_d')
    vils = b.field(st, 'villages')
    fb.op('JNull', reg=vils, offset='ro_d')
    my, mlen = _my_armies(fb, b, fac, 'ro_d')
    t = b.field(st, 'time')
    t_d = fb.dyn(t)
    m_mg = _global_map(fb, b, cx, bks.MARCH_GO)
    m_mv = _global_map(fb, b, cx, 'bcmv')
    m_fb = _global_map(fb, b, cx, 'bcffb')
    m_fs = _global_map(fb, b, cx, 'bcffs')
    m_af = _global_map(fb, b, cx, 'bcaf')
    m_rt = _global_map(fb, b, cx, 'bcresc')
    m_rv = _global_map(fb, b, cx, 'bcresv')
    m_tkt = _global_map(fb, b, cx, 'tkt')
    m_fled = _global_map(fb, b, cx, 'fled')
    life_min, sup_min = _ratio(fb, b, RESCUE_OCC_LIFE), _ratio(fb, b, RESCUE_OCC_SUP)
    max_r, big_d = b.const('f64', RESCUE_OCC_R), b.const('f64', RESCUE_OCC_R + 1.0)
    near_sup, rt_t, f0 = b.const('f64', RESCUE_NEAR_SUP_D), b.const('f64', RESCUE_OCC_T), b.const('f64', 0)
    fled_t, cl_ttl, p_def = b.const('f64', RLOCK_FLEE_T), b.const('f64', CLAIM_TTL), b.const('f64', P_DEFENSE)
    spd_ref_t = cx.code.types[cx.fn('ent.Unit.getSpeed').type.value].definition.args[1].value
    spd_noref = fb.reg(spd_ref_t)
    fb.op('Null', dst=spd_noref)
    from rules.orders import _inv_enum
    inv_idx = _inv_enum(cx)
    wh_fn = helpers.get('wormonly') or helpers.get('wormheld')
    k, j, oix = fb.reg(cx.t('i32')), fb.reg(cx.t('i32')), fb.reg(cx.t('i32'))
    ve, ae, rve = fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity')), fb.reg(cx.t('ent.Entity'))
    d, sq, age = fb.reg(cx.t('f64')), fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    ro_ord = fb.reg(cx.t('logic.ai.AIOrder'))
    st_b = fb.reg(cx.t('bool'))
    a1, a2, a3 = (fb.reg(cx.t('ent.Army')) for _ in range(3))
    d1, d2, d3 = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head('ro_vl')
    fb.op('JSGte', a=k, b=b.field(vils, 'length'), offset='ro_d')
    vs = b.cast(b.call('hl.types.ArrayObj.getDyn', vils, k), 'ent.Structure')
    fb.op('Incr', dst=k)
    fb.op('JNull', reg=vs, offset='ro_vl')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', vs), offset='ro_vl')
    fb.op('Mov', dst=ve, src=vs)
    fb.op('JTrue', cond=b.call('ent.Entity.isDead', ve), offset='ro_vl')
    sg = b.field(vs, 'siege')
    fb.op('JNull', reg=sg, offset='ro_vl')
    fb.op('JNotEq', a=b.call('ent.comp.SiegeComponent.getOccupierFaction', sg), b=fac, offset='ro_vl')
    fb.op('JNull', reg=b.field(sg, 'occupationAction'), offset='ro_vl')
    fb.op('JTrue', cond=b.call('ent.comp.SiegeComponent.hasOccupierInRange', sg), offset='ro_vl')
    vo = b.call('ent.Entity.get_owner', ve)
    fb.op('JNull', reg=vo, offset='ro_sc')
    fb.op('JEq', a=vo, b=fac, offset='ro_sc')
    fb.op('JFalse', cond=b.call('logic.state.State.areAtWar', st, fac, vo), offset='ro_vl')
    fb.label('ro_sc')
    for ar, dr in ((a1, d1), (a2, d2), (a3, d3)):
        fb.op('Null', dst=ar)
        fb.op('Mov', dst=dr, src=big_d)
    a = _army_loop(fb, b, my, mlen, j, 'ro_al', 'ro_ad')
    fb.op('JNotNull', reg=b.field(a, 'harvestComponent'), offset='ro_al')
    fb.op('JTrue', cond=b.call('ent.Unit.isFlying', a), offset='ro_al')
    fb.op('JFalse', cond=b.call('ent.Unit.hasControl', a), offset='ro_al')
    fb.op('JSLte', a=b.call('ent.Unit.getSpeed', a, spd_noref), b=f0, offset='ro_al')
    fb.op('JTrue', cond=b.call('ent.Entity.isFighting', a), offset='ro_al')
    fb.op('JNotNull', reg=b.field(a, 'occupiedStructure'), offset='ro_al')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', m_mg, fb.dyn(a)), offset='ro_al')
    fb.op('JSLt', a=b.call('ent.Entity.get_lifeRatio', a), b=life_min, offset='ro_al')
    fb.op('Mov', dst=ae, src=a)
    # Never pull worm-fleeing units into sandworms or interrupt Toxic Vapors / Orbital Strike evacuation
    if wh_fn is not None:
        fb.op('Call1', dst=st_b, fun=wh_fn, arg0=ae)
        fb.op('JTrue', cond=st_b, offset='ro_al')
    fb.op('Bool', dst=st_b, value=False)
    _emerg_held(fb, b, cx, a, st_b, 'ro_ne')
    fb.op('JAlways', offset='ro_al')
    fb.label('ro_ne')
    deploy_move_owned(fb, b, cx, a, t, 'ro_al')
    # Never march an army fleeing a lost fight straight back to die
    fv = b.call('haxe.ds.ObjectMap.get', m_fled, fb.dyn(a))
    fb.op('JNull', reg=fv, offset='ro_nf')
    fb.op('SafeCast', dst=age, src=fv)
    fb.op('Sub', dst=age, a=t, b=age)
    fb.op('JSLt', a=age, b=fled_t, offset='ro_al')
    fb.label('ro_nf')
    flee_owned(fb, b, cx, a, t, 'ro_nfm')
    fb.op('JAlways', offset='ro_al')
    fb.label('ro_nfm')
    # Never cannibalize a live MILITARY, DEFENSE, or Investigate order (Patrol / Resupply / Discovery / idle are eligible)
    _order_of(fb, b, cx, fac, a, ro_ord, 'ro_oord')
    ro_ot = b.field(ro_ord, 'type')
    fb.op('JNull', reg=ro_ot, offset='ro_oord')
    fb.op('EnumIndex', dst=oix, value=ro_ot)
    fb.op('JEq', a=oix, b=b.const('i32', MILITARY), offset='ro_al')
    fb.op('JEq', a=oix, b=b.const('i32', DEFENSE), offset='ro_al')
    fb.op('JEq', a=oix, b=b.const('i32', inv_idx), offset='ro_al')
    fb.label('ro_oord')
    # Skip armies already dispatched to rescue another decaying village on this exact tick
    rtv0 = b.call('haxe.ds.ObjectMap.get', m_rt, fb.dyn(a))
    fb.op('JNull', reg=rtv0, offset='ro_di')
    fb.op('SafeCast', dst=age, src=rtv0)
    fb.op('JEq', a=age, b=t, offset='ro_al')
    fb.label('ro_di')
    # Protect live >= P_RALLY claims (hunt P_CONTEST, bkcamp forward shuttles/staging P_RALLY, other rescues P_CAPTURE),
    # while letting armies already rescuing THIS village (`bcresv[a] == ve` with live `tkt`) retain their slot
    rv_v = b.call('haxe.ds.ObjectMap.get', m_rv, fb.dyn(a))
    fb.op('JNull', reg=rv_v, offset='ro_cl')
    fb.op('SafeCast', dst=rve, src=rv_v)
    fb.op('JNotEq', a=rve, b=ve, offset='ro_cl')
    tv_v = b.call('haxe.ds.ObjectMap.get', m_tkt, fb.dyn(a))
    fb.op('JNull', reg=tv_v, offset='ro_cl')
    fb.op('SafeCast', dst=age, src=tv_v)
    fb.op('Sub', dst=age, a=t, b=age)
    fb.op('JSLte', a=age, b=cl_ttl, offset='ro_clok')
    fb.label('ro_cl')
    _claimed(fb, b, cx, a, p_def, t, 'ro_al', 'ro_clok')
    fb.label('ro_clok')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', ae, ve))
    fb.op('JSGt', a=d, b=max_r, offset='ro_al')
    fb.op('JSLte', a=b.call('ent.Army.get_maxSupply', a), b=f0, offset='ro_sp')
    fb.op('JSLte', a=b.call('ent.Army.get_supply', a), b=f0, offset='ro_al')
    fb.op('JSLte', a=d, b=near_sup, offset='ro_sp')
    fb.op('SDiv', dst=sq, a=b.call('ent.Army.get_supply', a), b=b.call('ent.Army.get_maxSupply', a))
    fb.op('JSLt', a=sq, b=sup_min, offset='ro_al')
    fb.label('ro_sp')
    fb.op('JSGte', a=d, b=d1, offset='ro_s2')
    fb.op('Mov', dst=a3, src=a2)
    fb.op('Mov', dst=d3, src=d2)
    fb.op('Mov', dst=a2, src=a1)
    fb.op('Mov', dst=d2, src=d1)
    fb.op('Mov', dst=a1, src=a)
    fb.op('Mov', dst=d1, src=d)
    fb.op('JAlways', offset='ro_al')
    fb.label('ro_s2')
    fb.op('JSGte', a=d, b=d2, offset='ro_s3')
    fb.op('Mov', dst=a3, src=a2)
    fb.op('Mov', dst=d3, src=d2)
    fb.op('Mov', dst=a2, src=a)
    fb.op('Mov', dst=d2, src=d)
    fb.op('JAlways', offset='ro_al')
    fb.label('ro_s3')
    fb.op('JSGte', a=d, b=d3, offset='ro_al')
    fb.op('Mov', dst=a3, src=a)
    fb.op('Mov', dst=d3, src=d)
    fb.op('JAlways', offset='ro_al')
    fb.label('ro_ad')
    for idx, rx in enumerate((a1, a2, a3)):
        nxt = f'ro_x{idx}'
        go_lbl = f'ro_g{idx}'
        fb.op('JNull', reg=rx, offset=nxt)
        # Always refresh expiring rescue claims, clear stale Flee, and strip Patrol/Resupply/Discovery BEFORE throttle
        fb.op('Call4', dst=st_b, fun=prep_fn, arg0=fac, arg1=rx, arg2=ve, arg3=t)
        fb.op('JTrue', cond=st_b, offset=go_lbl)
        _approaching_attack(fb, b, cx, rx, fb.string('ArmySiege'), ve, nxt)
        rxd = fb.dyn(rx)
        rtv = b.call('haxe.ds.ObjectMap.get', m_rt, rxd)
        fb.op('JNull', reg=rtv, offset=go_lbl)
        fb.op('SafeCast', dst=age, src=rtv)
        fb.op('Sub', dst=age, a=t, b=age)
        fb.op('JSGte', a=age, b=rt_t, offset=go_lbl)
        fb.op('JNotNull', reg=b.call('ent.Entity.getActionDesc', rx), offset=nxt)
        fb.label(go_lbl)
        fb.op('Mov', dst=ae, src=rx)
        siege = _do_on(fb, b, cx, ae, 'ArmySiege', ve, fac)
        _if_rejected(fb, b, cx, siege, nxt)
        rxd2 = fb.dyn(rx)
        for mp_ in (m_rt, m_mv, m_fb, m_fs, m_af):
            b.call('haxe.ds.ObjectMap.set', mp_, rxd2, t_d)
        fb.label(nxt)
    fb.op('JAlways', offset='ro_vl')
    fb.label('ro_d')
    fb.end_try(guard)
    fb.op('Ret', ret=void)
    return fb.build()


def emit_rescue_decay_occ(fb, cx, helpers, fac, st, *, new_ids=None, void=None):
    """Call `_emit_rescue_decay_occ` (cached in `helpers`, registered in `new_ids`), adding 0 regs to caller."""
    key = '_rescue_occ'
    if key not in helpers:
        helpers[key] = _emit_rescue_decay_occ(cx, helpers)
    if new_ids is not None:
        new_ids.add(helpers[key])
        if '_rescue_prep' in helpers:
            new_ids.add(helpers['_rescue_prep'])
    dst = fb.reg(cx.t('void')) if void is None else void
    fb.op('Call2', dst=dst, fun=helpers[key], arg0=fac, arg1=st)


def _build_vs_emerg_neut_block(cx, helpers):
    """aimod_vs_enb(st, fac, ld, ffc) -> bool: True during Hegemony Emergency (`tier >= 1`) when neutral village `ffc`
    is NOT strictly closer to `ld`'s Main Base than our nearest owned no-drain structure (`dist(v, lbase) + 120 >= ndland`)."""
    fb = FB(cx, [cx.t('logic.state.State'), cx.t('ent.Faction'), cx.t('ent.Faction'), cx.t('ent.Entity')], cx.t('bool'))
    b = B(fb)
    st, fac, ld, ffc = 0, 1, 2, 3
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=st, offset='end')
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=ld, offset='end')
    fb.op('JNull', reg=ffc, offset='end')
    tier = fb.reg(cx.t('i32'))
    emit_heg_emerg(fb, b, cx, st, fac, ld, tier)
    fb.op('JSLte', a=tier, b=b.const('i32', 0), offset='end')
    lbase = b.call('ent.Faction.get_mainBase', ld)
    fb.op('JNull', reg=lbase, offset='blk')
    lbe = fb.reg(cx.t('ent.Entity'))
    fb.op('Mov', dst=lbe, src=lbase)
    ndl, dv = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Call2', dst=ndl, fun=helpers['ndland'], arg0=fac, arg1=lbe)
    fb.op('Mov', dst=dv, src=b.call('ent.Entity.getDistTo', ffc, lbe))
    fb.op('Add', dst=dv, a=dv, b=b.const('f64', VS_EMERG_NEUT_GAIN))
    fb.op('JSLt', a=dv, b=ndl, offset='end')
    fb.label('blk')
    fb.op('Bool', dst=res, value=True)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def vs_emerg_neut_block(fb, b, cx, helpers, st, fac, ld, ffc, block_lbl, *, new_ids=None, tmp=None):
    """During Hegemony Emergency (`tier >= 1`), jump to `block_lbl` when neutral village `ffc` fails `dist(v, lbase) + 120 < ndland`."""
    if 'ndland' not in helpers:
        return
    key = '_vs_enb'
    if key not in helpers:
        helpers[key] = _build_vs_emerg_neut_block(cx, helpers)
    if new_ids is not None:
        new_ids.add(helpers[key])
    r = fb.reg(cx.t('bool')) if tmp is None else tmp
    fb.op('Call4', dst=r, fun=helpers[key], arg0=st, arg1=fac, arg2=ld, arg3=ffc)
    fb.op('JTrue', cond=r, offset=block_lbl)


def _emit_bait_init(cx, helpers, new_ids=None):
    """Standalone HL helper (0 regs in build_bk_campaign): `(fac, be, lo, cpm, ph, dd, dg, mm_, pm, pmo) -> bool`.
    Activates Army-First baiting (`bcsbt[fac]`) whenever `need_bait` holds in a level-2 campaign (`not lo`, `not cpm`,
    `ph in (0, 1)`), both with and without a foothold. Reads `bcsmc` via map so `lo_in` never reads unassigned `mc`."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('bool'), cx.t('bool'), cx.t('i32'),
                 cx.t('f64'), cx.t('f64'), cx.t('f64'), cx.t('f64'), cx.t('f64')], cx.t('bool'))
    b = B(fb)
    fac, be, lo, cpm, ph, dd, dg, mm_, pm, pmo = range(10)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=fac, offset='end')
    fac_d = fb.dyn(fac)
    bm = _global_map(fb, b, cx, 'bcsbt')
    b.call('haxe.ds.ObjectMap.remove', bm, fac_d)
    fb.op('JNull', reg=be, offset='end')
    fb.op('JTrue', cond=lo, offset='end')
    fb.op('JTrue', cond=cpm, offset='end')
    fb.op('JSLt', a=ph, b=b.const('i32', 0), offset='end')
    fb.op('JSGt', a=ph, b=b.const('i32', 1), offset='end')
    solo, urg, late, kit, anv = (fb.reg(cx.t('bool')) for _ in range(5))
    for dst_r, mname, lbl in ((solo, 'bcsol', 'bi_s'), (urg, 'bcurg', 'bi_u'),
                              (late, 'bclate', 'bi_l'), (kit, 'bckit', 'bi_k'), (anv, 'bcanv', 'bi_a')):
        fb.op('Bool', dst=dst_r, value=False)
        mv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, mname), fac_d)
        fb.op('JNull', reg=mv, offset=lbl)
        fb.op('SafeCast', dst=dst_r, src=mv)
        fb.label(lbl)
    zero = b.const('f64', 0)
    mc, m_p, m_eff, da = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('Mov', dst=mc, src=zero)
    mcv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'bcsmc'), fac_d)
    fb.op('JNull', reg=mcv, offset='bi_mc')
    fb.op('SafeCast', dst=mc, src=mcv)
    fb.label('bi_mc')
    fb.op('Mov', dst=m_p, src=pmo)
    fb.op('JTrue', cond=solo, offset='bi_mp')
    fb.op('Mov', dst=m_p, src=pm)
    fb.op('JSGte', a=m_p, b=mm_, offset='bi_mp')
    fb.op('Mov', dst=m_p, src=mm_)
    fb.label('bi_mp')
    fb.op('Mov', dst=m_eff, src=m_p)
    fb.op('JNotEq', a=ph, b=b.const('i32', 1), offset='bi_me')
    fb.op('Mov', dst=m_eff, src=mc)
    fb.op('JTrue', cond=solo, offset='bi_m1')
    fb.op('JSGte', a=m_eff, b=mm_, offset='bi_m1')
    fb.op('Mov', dst=m_eff, src=mm_)
    fb.label('bi_m1')
    fb.op('JSGt', a=m_eff, b=zero, offset='bi_me')
    fb.op('Mov', dst=m_eff, src=m_p)
    fb.label('bi_me')
    fb.op('Sub', dst=da, a=dd, b=dg)
    fb.op('JSGte', a=da, b=zero, offset='bi_da')
    fb.op('Mov', dst=da, src=zero)
    fb.label('bi_da')
    hp = b.call('ent.Entity.get_lifeRatio', be)
    nb_fn = get_need_bait(cx, helpers, BC_BAIT_PARITY, new_ids=new_ids)
    fb.op('CallN', dst=res, fun=nb_fn, args=[m_eff, da, dg, hp, kit, urg, late, anv])
    fb.op('JFalse', cond=res, offset='end')
    b.call('haxe.ds.ObjectMap.set', bm, fac_d, fac_d)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def bait_init(fb, cx, helpers, fac, be, lo, cpm, ph, dd, dg, mm_, pm, pmo, sbait, yes, *, new_ids=None):
    """Call cached `_emit_bait_init` into `sbait`; jump to `yes` when active (0 extra regs in caller)."""
    fid = helpers.get('_bait_init')
    if fid is None:
        fid = _emit_bait_init(cx, helpers, new_ids=new_ids)
        helpers['_bait_init'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    fb.op('CallN', dst=sbait, fun=fid, args=[fac, be, lo, cpm, ph, dd, dg, mm_, pm, pmo])
    fb.op('JTrue', cond=sbait, offset=yes)


def _emit_bait_rank(cx, helpers):
    """Standalone HL helper (0 regs in build_bk_campaign): `(fac, ffc, ld, stg, ffdb, ffq) -> f64`.
    Ranks leader border villages (`100..450u` from `be`) ahead of neutral fallbacks (`< 0`), strongly preferring
    villages with enemy field armies parked within `BC_BAIT_TH_R` (250u)."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('ent.Faction'),
                 cx.t('ent.Entity'), cx.t('f64'), cx.t('f64')], cx.t('f64'))
    b = B(fb)
    fac, ffc, ld, stg, ffdb, ffq = range(6)
    res = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=res, src=ffq)
    fb.op('JNull', reg=fac, offset='end')
    fb.op('JNull', reg=ffc, offset='end')
    fb.op('JNull', reg=ld, offset='end')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ffc), b=ld, offset='end')
    fb.op('JSLt', a=ffdb, b=b.const('f64', float(BC_BAIT_MIN_D)), offset='end')
    fb.op('JSGt', a=ffdb, b=b.const('f64', float(BC_BAIT_MAX_D)), offset='end')
    d, th, bon = (fb.reg(cx.t('f64')) for _ in range(3))
    fb.op('Mov', dst=d, src=ffdb)
    fb.op('JNull', reg=stg, offset='br_d')
    fb.op('Mov', dst=d, src=b.call('ent.Entity.getDistTo', ffc, stg))
    fb.label('br_d')
    fb.op('Add', dst=res, a=b.const('f64', float(BC_BAIT_KEY_BASE)), b=d)
    if 'threat' in helpers:
        fb.op('Call3', dst=th, fun=helpers['threat'], arg0=fac, arg1=ffc, arg2=b.const('f64', float(BC_BAIT_TH_R)))
        fb.op('JSLte', a=th, b=b.const('f64', 0), offset='end')
        fb.op('Mul', dst=bon, a=th, b=b.const('f64', float(BC_BAIT_TH_SCALE)))
        f_cap = b.const('f64', float(BC_BAIT_TH_CAP))
        fb.op('JSLte', a=bon, b=f_cap, offset='br_c')
        fb.op('Mov', dst=bon, src=f_cap)
        fb.label('br_c')
        fb.op('Sub', dst=res, a=res, b=b.const('f64', float(BC_BAIT_TH_BASE)))
        fb.op('Sub', dst=res, a=res, b=bon)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def bait_rank(fb, cx, helpers, sbait, fac, ffc, ld, stg, ffdb, ffq, *, new_ids=None):
    """Rank leader border bait villages ahead of neutral fallbacks, preferring parked enemy field armies (0 extra regs)."""
    u = _uid('brk')
    fb.op('JFalse', cond=sbait, offset=u)
    fid = helpers.get('_bait_rank')
    if fid is None:
        fid = _emit_bait_rank(cx, helpers)
        helpers['_bait_rank'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    fb.op('CallN', dst=ffq, fun=fid, args=[fac, ffc, ld, stg, ffdb, ffq])
    fb.label(u)


def _emit_bait_sync(cx):
    """Standalone HL helper (0 regs in build_bk_campaign): `(fac, ld, ffv, t, sbait) -> bool`.
    Syncs `bcsbt`, `BAIT_TGT`, and `BAIT_TGT_T` after foothold/bait selection at `ff_d`."""
    fb = FB(cx, [cx.t('ent.Faction'), cx.t('ent.Faction'), cx.t('ent.Entity'), cx.t('f64'), cx.t('bool')], cx.t('bool'))
    b = B(fb)
    fac, ld, ffv, t, sbait = range(5)
    res = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=res, value=False)
    fb.op('JNull', reg=fac, offset='end')
    fac_d = fb.dyn(fac)
    bm = _global_map(fb, b, cx, 'bcsbt')
    tm = _global_map(fb, b, cx, BAIT_TGT)
    ttm = _global_map(fb, b, cx, BAIT_TGT_T)
    fb.op('JFalse', cond=sbait, offset='clr')
    fb.op('JNull', reg=ffv, offset='clr')
    fb.op('JNull', reg=ld, offset='clr')
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', ffv), b=ld, offset='clr')
    b.call('haxe.ds.ObjectMap.set', bm, fac_d, fac_d)
    b.call('haxe.ds.ObjectMap.set', tm, fac_d, fb.dyn(ffv))
    b.call('haxe.ds.ObjectMap.set', ttm, fac_d, fb.dyn(t))
    fb.op('Bool', dst=res, value=True)
    fb.op('JAlways', offset='end')
    fb.label('clr')
    b.call('haxe.ds.ObjectMap.remove', bm, fac_d)
    b.call('haxe.ds.ObjectMap.remove', tm, fac_d)
    b.call('haxe.ds.ObjectMap.remove', ttm, fac_d)
    fb.label('end')
    fb.op('Ret', ret=res)
    return fb.build()


def bait_sync(fb, b, cx, helpers, fac, ld, ffv, t, sbait, ffcap, *, new_ids=None):
    """Sync `sbait` / `bcsbt` / `BAIT_TGT` after selection at `ff_d` and uncap `ffcap` for full-stack bait commits."""
    u = _uid('bsy')
    fid = helpers.get('_bait_sync')
    if fid is None:
        fid = _emit_bait_sync(cx)
        helpers['_bait_sync'] = fid
    if new_ids is not None:
        new_ids.add(fid)
    fb.op('CallN', dst=sbait, fun=fid, args=[fac, ld, ffv, t, sbait])
    fb.op('JFalse', cond=sbait, offset=u)
    fb.op('Mov', dst=ffcap, src=b.const('f64', 1 << 30))
    fb.label(u)
