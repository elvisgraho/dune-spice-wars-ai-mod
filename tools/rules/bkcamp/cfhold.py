"""Base-kill campaign section: a Cease Fire on the target base's zone (`cfhold`).

Why: Atreides' Cease Fire (zone trait `TCeaseFire`, attribute NoFight 626, 90 s) on its main base's zone makes `Entity.canBeAttacked`
and `canFight` false for everything in it (REVERSING "Cease Fire"): the base takes no damage and no army or gun fights. The go's
ArmySiege on B ends at once (`canFightWith` false: the army idles), so the stack would stand on enemy ground, draining supply, with its
clocks running against a base that cannot be hit: the strike's damage clock (`kspent`), the trade (`kitend`: wave armies gone, base life
unchanged), the plateau and the go time caps all read the block as a failed try (a spent strike re-arms the go, a bad trade regroups).

Rule (phase 2 only, every pass, before the phase machine): B's zone carries TCeaseFire, then
 - the go's clocks stand still: the planned arrival `bcgdu` is the block's end (`left` = the application's end - now, `_op_left`), so the
   ring's decide / plateau / timeout clocks and the go cap count from the end; the strike damage clock `bcsdt` / `bcsdh` (strike committed),
   the bad-trade clock `bcsbd`, the arrival plateau timer `bcsat` and the abort mark `bcsgu` are refreshed or cleared. Nothing is a
   failed try: no re-arm, no regroup, no `kspent`.
 - `cfh` (hold) is set while `left` exceeds the member's stack walk (`bcget`, the longest walk to the ring): member.py then sends the pass
   to the muster's part (`mu_start`, the same one a go member with no reachable army runs): the armies leave enemy ground for our staging
   structure (no-drain land) and refill there, and the foothold / stepping-stone capture runs meanwhile (the user's "pivot to a village").
 - when `left` is down to the walk the hold ends (the pass is the go's again), the go resumes (every stack walks back, the raze re-sends
   at once): the stack stands at the ring when the block lifts. A recast raises `left` and holds again. Comms Jam (Smugglers) removes
   the trait: opsbrain/bkjam.py.
Row `cfhold` (f, tgt, left s, walk s, choice hold / resume, st = strike committed), once per member per CF_LOG_T s.
Pull-back (muster.py): a held member's armies that are protected marchers (`bks.march_member`: they hold P_RAZE, so no rally-priority ask
   takes them) renew their claim at P_RAZE (`_claim_member march=`: the assault's own priority, a tie to free) and walk to staging by the
   muster's Patrol (a doAction replaces the idle ArmySiege, REVERSING "ArmySiege ends"); the refill gate, kit release, spare and stamp tests
   that would leave one standing on enemy ground are off for them. The march records (`bcmg` / `bcmb`) are untouched (the go's time does not
   change), so at the resume they are still members: the ring march only renews them, no route gate (`_march_admit` gates only a lost one).
   No staging structure (`stg` null): no hold, the go runs.
UNVERIFIED live: what a ring army does when the muster pulls it from the ring to staging, and the walk's length against `left`."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import bkstate as bks
from rules.bkcamp.shared import *  # noqa: F401,F403
from rules.opzone import _op_left

CF_TRAIT = 'TCeaseFire'
CF_LOG_T = 20   # s: one `cfhold` row per member this often


def _emit_cfhold(c):
    """Emit the section before the phase machine; hands `cfh` (bool) on to member.py."""
    (b, be, cx, fac, fb, helpers, stg, t,) = _take(c, 'b be cx fac fb helpers stg t')
    fb.label('cf_s')
    cfh = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=cfh, value=False)
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.PHASE), fb.dyn(be))
    fb.op('JNull', reg=pv, offset='cf_d')
    pi = fb.reg(cx.t('i32'))
    fb.op('SafeCast', dst=pi, src=pv)
    fb.op('JNotEq', a=pi, b=b.const('i32', 2), offset='cf_d')  # the go only
    z = b.call('ent.Entity.get_zone', be)
    fb.op('JNull', reg=z, offset='cf_d')
    _has_trait(fb, b, cx, z, CF_TRAIT, 'cf_on')
    fb.op('JAlways', offset='cf_d')
    fb.label('cf_on')
    hid = fb.reg(cx.t('String'))
    fb.op('Mov', dst=hid, src=fb.string(CF_TRAIT))
    left = fb.reg(cx.t('f64'))
    _op_left(fb, b, cx, z, hid, t, left)
    # the go's clocks stand still
    due = fb.reg(cx.t('f64'))
    fb.op('Add', dst=due, a=t, b=left)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.GO_DUE), fb.dyn(be), fb.dyn(due))  # the stack is due when the block lifts
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.KS_BAD), fb.dyn(be))
    b.call('haxe.ds.ObjectMap.remove', _global_map(fb, b, cx, bks.KS_GIVEUP), fb.dyn(be))
    bat = _global_map(fb, b, cx, bks.KS_ARR_T)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', bat, fb.dyn(be)), offset='cf_np')
    b.call('haxe.ds.ObjectMap.set', bat, fb.dyn(be), fb.dyn(t))
    fb.label('cf_np')
    stk = fb.reg(cx.t('bool'))  # strike committed
    fb.op('Bool', dst=stk, value=False)
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.STRIKE), fb.dyn(be)), offset='cf_ns')
    fb.op('Bool', dst=stk, value=True)
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KS_DMG_T), fb.dyn(be), fb.dyn(t))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, bks.KS_DMG_HP), fb.dyn(be), fb.dyn(b.call('ent.Entity.get_lifeRatio', be)))
    fb.label('cf_ns')
    # hold while the block outlasts the stack's walk back to the ring
    walk = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=walk, src=b.const('f64', 0))
    wv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.GO_ETA), fb.dyn(fac))
    fb.op('JNull', reg=wv, offset='cf_w')
    fb.op('SafeCast', dst=walk, src=wv)
    fb.label('cf_w')
    ch = fb.reg(cx.t('String'))
    fb.op('Mov', dst=ch, src=fb.string('resume'))
    fb.op('JSLte', a=left, b=walk, offset='cf_l')
    fb.op('JNull', reg=stg, offset='cf_l')  # no staging structure: nowhere to pull back to, the go runs
    fb.op('Bool', dst=cfh, value=True)
    fb.op('Mov', dst=ch, src=fb.string('hold'))
    fb.label('cf_l')
    _throttle(fb, b, cx, 'cfhl', fac, CF_LOG_T, 'cf_d')
    _log_ev(fb, b, cx, helpers, 'cfhold', [('f', fb.get(fac, 'kind')), ('tgt', be), ('left', left), ('walk', walk), ('choice', ch),
                                           ('st', stk)])
    fb.label('cf_d')
    _give(c, cfh=cfh)
