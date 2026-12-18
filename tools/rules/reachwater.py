"""The reach reading of the water rules (docs/AI-POLICY.md "Reach is water"; research owner `reach` in rules/research.py, build
rule `reach-water` in rules/build.py).

An army's max supply is the faction's base + attribute 134 x the owner's net Water (engine `Army.getMaxResStock("Supply")`),
and every walk off our land is paid from it, so a faction at 5 water / day reaches a third of what one at 25 does. The
gauge's own refusal is the reading that the reach is what holds a capture back: its last launch ended NotEnoughArmies or
ArmyNotStrongEnough (map `aend`, rules/annex/supplyblock.py; the end that makes annex/scoring.py drop the unreachable
candidates, row `areach`). Water is the lever only while the shortfall is one water can close: the supply check
(`aimod_vsupc`) notes, per faction, the smallest max supply an army still lacked for a walk it failed (maps `rneed` / `rnt`,
`note_reach_need`), and `reach_short` holds while that need is within REACH_NEED_MS (what the water sources add). Killplan
20261218-091121: Fremen at 5.3 water / day g1000-2460, 10-17 candidates dropped every 60 s, no Annex for 2200 s; the first
Desert Trekkers day (+10) made every Annex order of the next 900 s. Killplan 20261218-100309 (the first run of the gate
`wat < REACH_WAT 25`): water rose 9 -> 41 and max supply 104 -> 245, yet the nearest neutral villages (Tuo-Al'mah cost 188,
Qadwaz 174 at cap 0.7 x supply, so 270 max supply) stayed out of reach and the 25 floor switched the push off at max supply
155; the far ones (Yanit cost 441) are out of water's reach altogether."""
from rules.common import *  # noqa: F401,F403
from rules.common import _global_map, _ratio, _state, _uid

BLOCKED_ENDS = ('NotEnoughArmies', 'ArmyNotStrongEnough')


def note_reach_need(fb, b, cx, army, cost, cap):
    """Emitted in `aimod_vsupc` after the priced `cost` and the allowed `cap` (f64 registers) of Army register `army` are
    set: a walk that fails the check records its owner's max supply shortfall (cost - cap) / SD_VAN_K (maps `rneed`
    faction -> smallest need, `rnt` -> its time); a record older than REACH_NEED_T or a bigger one is replaced only by an
    older-than-window or a smaller need."""
    u = _uid('rnd')
    f64 = cx.t('f64')
    fb.op('JSLte', a=cost, b=cap, offset=u + 'x')
    own = b.call('ent.Entity.get_owner', army)
    fb.op('JNull', reg=own, offset=u + 'x')
    need = fb.reg(f64)
    fb.op('Sub', dst=need, a=cost, b=cap)
    fb.op('Mul', dst=need, a=need, b=_ratio(fb, b, 1.0 / SD_VAN_K))
    _record_need(fb, b, cx, own, need, u)


def min_lack(fb, b, arr, leg, lack, short):
    """`_village_leg`'s tail for a pick (`lack` given): `leg` (f64 register) is the supply left after the walk's price. Falls through
    when it still leaves `arr`; otherwise folds the shortfall `arr` - `leg` into `lack` (f64 register, the smallest of the pass,
    initialised high) and jumps to `short`."""
    ok = _uid('mlk')
    fb.op('JSGte', a=leg, b=b.const('f64', arr), offset=ok)
    fb.op('Sub', dst=leg, a=b.const('f64', arr), b=leg)
    fb.op('JSLte', a=lack, b=leg, offset=short)
    fb.op('Mov', dst=lack, src=leg)
    fb.op('JAlways', offset=short)
    fb.label(ok)


def note_pick_lack(fb, b, cx, fac, lack, dropped, nc):
    """The campaign's own walk (rules/bkcamp/muster.py `_village_leg`, the foothold pick's reach), emitted where the pick ends with
    no candidate (`footx` why 4): when candidates were dropped for reach (`dropped`, f64 register) and none reached the cost test
    (`nc`), Faction register `fac` lacked `lack` (f64 register, the smallest over the dropped, max supply units: the walk's price
    (route x SUP_U + BC_VIL_ARR) - max supply, no SD_VAN_K) and writes the same `rneed` / `rnt` record as `note_reach_need`. A pick
    that found a candidate has no supply problem, so nothing is written then (killplan 20261218-112940 Smugglers `footx` why 4
    `nc` 0 `nl` 8-12 g1215-1770, max supply 125-145, no Annex walk failed in that window, so no water was asked for)."""
    u = _uid('rns')
    fb.op('JSLte', a=dropped, b=b.const('f64', 0), offset=u + 'x')
    fb.op('JSGt', a=nc, b=b.const('f64', 0), offset=u + 'x')
    _record_need(fb, b, cx, fac, lack, u)


def _record_need(fb, b, cx, own, need, u):
    """Store `need` for Faction register `own` unless a fresh smaller one is there (`u`: label prefix, `u + 'x'` is the exit)."""
    f64 = cx.t('f64')
    now, prev, age = (fb.reg(f64) for _ in range(3))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rneed'), fb.dyn(own))
    fb.op('JNull', reg=pv, offset=u + 's')
    pt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rnt'), fb.dyn(own))
    fb.op('JNull', reg=pt, offset=u + 's')
    fb.op('SafeCast', dst=age, src=pt)
    fb.op('Sub', dst=age, a=now, b=age)
    fb.op('JSGt', a=age, b=b.const('f64', REACH_NEED_T), offset=u + 's')
    fb.op('SafeCast', dst=prev, src=pv)
    fb.op('JSGte', a=need, b=prev, offset=u + 'x')
    fb.label(u + 's')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rneed'), fb.dyn(own), fb.dyn(need))
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, 'rnt'), fb.dyn(own), fb.dyn(now))
    fb.label(u + 'x')


def reach_short(fb, b, cx, fac, no):
    """Jump to `no` unless faction register `fac` is held back by its reach: its last gauge launch ended in a BLOCKED_ENDS
    refusal and the smallest max supply it lacked for a failed walk in the last REACH_NEED_T s is at most REACH_NEED_MS
    (a gap net water can close). Falls through when it is. The refused-launch reading: the denial wait's ready time
    (rules/denwait.py) waits on a reach that really held a launch back."""
    ok = _uid('rwo')
    rv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'aend'), fb.dyn(fac))
    fb.op('JNull', reg=rv, offset=no)
    rs = b.cast(rv, 'String')
    for nm in BLOCKED_ENDS:
        fb.op('JEq', a=b.call('String.__compare', rs, fb.dyn(fb.string(nm))), b=b.const('i32', 0), offset=ok)
    fb.op('JAlways', offset=no)
    fb.label(ok)
    reach_want(fb, b, cx, fac, no)


def reach_need(fb, b, cx, fac, need, no):
    """`need` (f64 register) = the smallest max supply faction register `fac` lacked for a walk it priced in the last REACH_NEED_T s
    (the `rneed` record, any size); jumps to `no` when there is none or it is older. The lack the supply-bound consumers close:
    `reach_want` (a gap net water can close: the research owner and the `reach-water` build rule) and the UHQ water extension's
    score (rules/uhq.py: the water it adds is worth the part of this lack it closes)."""
    pv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rneed'), fb.dyn(fac))
    fb.op('JNull', reg=pv, offset=no)
    pt = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'rnt'), fb.dyn(fac))
    fb.op('JNull', reg=pt, offset=no)
    t = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=t, src=pt)
    fb.op('Sub', dst=t, a=b.field(_state(fb, b, cx), 'time'), b=t)
    fb.op('JSGt', a=t, b=b.const('f64', REACH_NEED_T), offset=no)
    fb.op('SafeCast', dst=need, src=pv)


def reach_want(fb, b, cx, fac, no):
    """The proactive reading (Built (123)): jump to `no` unless the smallest max supply faction register `fac` lacked for a
    walk it priced in the last REACH_NEED_T s is at most REACH_NEED_MS, whatever its last launch ended in. The walk is any
    one `aimod_vsupc` priced: the Annex pick's armies (`trippick`), the capture scan's candidates (annex/scoring.py `areach`,
    now run on every Annex pass), a raid, a siege join. The research owner (`reach`) and the build rule `reach-water` read it,
    so the water source is asked for at the pick that precedes the refusal, not after it (20261218-112940: Smugglers
    `trippick` cst 119 against cap 98 at g2081, no launch ended, so `reach_short` was false at the g2180 pick and vanilla's
    Advanced Engineering held the one research slot to g4837; Guerrilla Tactics, +15 water, was never asked for)."""
    v = fb.reg(cx.t('f64'))
    reach_need(fb, b, cx, fac, v, no)
    fb.op('JSGt', a=v, b=b.const('f64', REACH_NEED_MS), offset=no)
