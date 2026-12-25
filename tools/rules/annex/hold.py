"""When an Annex hold gives way (docs/AI-POLICY.md "Annex holds yield"): a dearer target the faction saves Authority for
(the Fremen ring village, the own Annex focus) stands only while its missing Authority comes in within AHOLD_SOON game s at the
net production; otherwise an affordable candidate is taken now (a neutral +800 Hegemony and the spice village, which then also
frees Authority production for the dearer one). Both hooks are emitted into valuation.py's `_annex_value`:

- `ring_yields`: the ring hold (every candidate that is no ring village is dropped while an uncontested ring is in progress)
  lifts when the best ring village is far and another candidate scoring at least AHOLD_SCORE x its score costs no more than
  the stock (Fremen g2184-2364, choamcouncil 20261218-011037: Kul-Al'nin c 139 held Ulval c 87 away at au 94-101, 47 short at
  0.25 / s, ~180 s without an Annex).
- `focus_yields`: `goalhold` (rules/goals.py) keeps the best candidate while it is the target of a capture goal; for the
  faction's own focus (record rev 0, rules/annex/focus.py) it does not when the target is far, so `aswap` walks the top 3
  to an affordable one. An external goal (rev above 0) is its owner's and keeps its hold.
- `denial_hold`: keeps the best candidate while `bkstate.denial_need` is fresh, the best is the leader's own village
  (`_bk_target`), its missing Authority is under `DEN_HOLD_GAP` of its cost, and the shortfall comes in within
  `DEN_SAVE_FRAC` of the leader's finish estimate at net production (no swap to a cheaper neutral).
Rows `ayield` (f, why ring / focus, tgt the dearer village, to the affordable one (ring), c its cost, eta s to afford it, au
stock) once per ASCORE_T per faction."""
from rules.common import *  # noqa: F401,F403
from rules.common import _annex_cost, _global_map, _map_val, _ratio, _uid
from rules.armyclaims import _bk_target
from rules import bkstate as bks

DEN_NONFOOT_AU_CAP = 180.0  # Authority cap for non-foothold denial_hold: never freeze neutral Annexes at 180+ Au for a non-foothold leader village
DEN_NONFOOT_MAX_D = 5.0     # days (150 s): max save wait for a non-foothold leader village under denial_hold (active bkcamp FOOT_ANNEX keeps full DEN_SAVE_FRAC)


def _foothold_auth_need(fb, b, cx, fac, none):
    """f64 register: active base-kill (`PLAN_LEVEL >= 2`, not power-stalled in `FOOT_IDLE`, base not in `FOOT_REACH`)
    campaign foothold Authority need from fresh `DENY_NEED` only; jumps to `none` when no campaign foothold Authority
    hold applies."""
    u = _uid('fhn')
    need = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=need, src=b.const('f64', 0))
    bks.plan_level_below(fb, b, cx, fac, 2, none)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_IDLE), fb.dyn(fac)), offset=none)
    bks.foot_reach(fb, b, cx, fac, u + 'nr')
    fb.op('JAlways', offset=none)
    fb.label(u + 'nr')
    dn = bks.denial_need(fb, b, cx, fac, none)
    fb.op('Mov', dst=need, src=dn)
    fb.op('JSLte', a=need, b=b.const('f64', 0), offset=none)
    return need


def foothold_swap_hold(fb, b, cx, fac, exempt, nsp, pick, cost_of, zero, c2, stand):
    """Hold `t1` (jump to `stand`) instead of swapping to `pick` when `_foothold_auth_need` is active (`DENY_NEED`
    fresh, `FOOT_IDLE == null`), `pick` is not `FOOT_ANNEX`, and `cost(pick) > au - fneed` (still allows an affordable
    neutral Spice village while a non-SPICE_ANY faction owns `< 2` Spice)."""
    u = _uid('fsh')
    ok = u + 'ok'
    fneed = _foothold_auth_need(fb, b, cx, fac, ok)
    fan = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(fac))
    fb.op('JNull', reg=fan, offset=u + 'sp')
    fb.op('JEq', a=fb.dyn(pick), b=fan, offset=ok)
    fb.label(u + 'sp')
    fb.op('JTrue', cond=exempt, offset=u + 'ck')
    fb.op('JSGte', a=nsp, b=b.const('i32', 2), offset=u + 'ck')
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', pick), offset=u + 'ck')
    zpk = b.call('ent.Entity.get_zone', pick)
    fb.op('JNull', reg=zpk, offset=u + 'ck')
    fb.op('JTrue', cond=b.call('ent.Zone.hasSpice', zpk), offset=ok)
    fb.label(u + 'ck')
    cost_of(b.cast(fb.dyn(pick), 'ent.Structure'), c2)
    fb.op('JSLte', a=c2, b=zero, offset=ok)
    rem = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=rem, a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)), b=fneed)
    fb.op('JSGt', a=c2, b=rem, offset=stand)
    fb.label(ok)


def authority_eta(fb, b, cx, fac, cost):
    """f64 register: game s until the Authority stock covers `cost` (f64 register) at the faction's net production: 0 when it
    does now, 1 << 30 without a positive net production."""
    eta, miss, prod = (fb.reg(cx.t('f64')) for _ in range(3))
    zero = b.const('f64', 0)
    done = _uid('aeta')
    fb.op('Mov', dst=eta, src=zero)
    fb.op('Sub', dst=miss, a=cost, b=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSLte', a=miss, b=zero, offset=done)
    fb.op('Mov', dst=prod, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('Mov', dst=eta, src=b.const('f64', 1 << 30))
    fb.op('JSLte', a=prod, b=zero, offset=done)
    fb.op('SDiv', dst=eta, a=miss, b=prod)
    fb.op('Mul', dst=eta, a=eta, b=b.const('f64', bks.DAY))  # getCachedResNetProd is per game day (DAY = 30 s)
    fb.label(done)
    return eta


def ring_yields(fb, b, cx, fac, res, n, brest, brs, yes):
    """Jump to `yes` when the ring hold should lift: `brest` (the best ring village, may be null) is more than AHOLD_SOON s of
    Authority away and a candidate of `res` (list reg 0, length n) other than it with a score of at least AHOLD_SCORE x `brs` and
    a known cost is affordable at the stock now; falls through otherwise. Returns (eta of brest, the affordable candidate),
    set on the jump path."""
    no, head = _uid('ahn'), _uid('ahl')
    alt = fb.reg(cx.t('ent.Entity'))
    fb.op('Null', dst=alt)
    fb.op('JNull', reg=brest, offset=no)
    eta = authority_eta(fb, b, cx, fac, _annex_cost(fb, b, cx, b.cast(fb.dyn(brest), 'ent.Structure'), fac))
    fb.op('JSLte', a=eta, b=b.const('f64', AHOLD_SOON), offset=no)
    zero = b.const('f64', 0)
    fh_on = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=fh_on, value=False)
    fh_need, fh_au = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fh_fan = fb.reg(cx.t('dyn'))
    fb.op('Mov', dst=fh_need, src=zero)
    fb.op('Mov', dst=fh_au, src=zero)
    fb.op('Null', dst=fh_fan)
    fh_skip = _uid('rnf')
    fh_r = _foothold_auth_need(fb, b, cx, fac, fh_skip)
    fb.op('Mov', dst=fh_need, src=fh_r)
    fb.op('Mov', dst=fh_au, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('Mov', dst=fh_fan, src=b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(fac)))
    fb.op('Bool', dst=fh_on, value=True)
    fb.label(fh_skip)
    thr, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mul', dst=thr, a=brs, b=_ratio(fb, b, AHOLD_SCORE))
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=b.const('i32', 0))
    e = fb.reg(cx.t('ent.Entity'))
    b.loop_head(head)
    fb.op('JSGte', a=i, b=n, offset=no)
    s = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=s, offset=head)
    fb.op('Mov', dst=e, src=s)
    fb.op('JEq', a=e, b=brest, offset=head)
    sv = b.call('haxe.ds.ObjectMap.get', res, fb.dyn(e))
    fb.op('JNull', reg=sv, offset=head)
    fb.op('SafeCast', dst=q, src=sv)
    fb.op('JSLte', a=q, b=zero, offset=head)
    fb.op('JSLt', a=q, b=thr, offset=head)
    cost = _annex_cost(fb, b, cx, s, fac)
    fb.op('JSLte', a=cost, b=zero, offset=head)
    fb.op('JSGt', a=authority_eta(fb, b, cx, fac, cost), b=zero, offset=head)
    fh_ok, fh_sub = _uid('rfo'), _uid('rfs')
    fb.op('JFalse', cond=fh_on, offset=fh_ok)
    fb.op('JNull', reg=fh_fan, offset=fh_sub)
    fb.op('JEq', a=fb.dyn(e), b=fh_fan, offset=fh_ok)
    fb.label(fh_sub)
    fh_rem = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=fh_rem, a=fh_au, b=cost)
    fb.op('JSLt', a=fh_rem, b=fh_need, offset=head)
    fb.label(fh_ok)
    fb.op('Mov', dst=alt, src=e)
    fb.op('JAlways', offset=yes)
    fb.label(no)
    return eta, alt


def focus_yields(fb, b, cx, fac, best, yes):
    """Jump to `yes` when `best` (ent.Entity, unaffordable, the target of the faction's capture goal) is the own Annex focus
    (goalfx record rev 0) and more than AHOLD_SOON s of Authority away; falls through otherwise (the hold stands). Returns the
    eta, set on the jump path."""
    no = _uid('afn')
    fx = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, 'goalfx'), fb.dyn(fac))
    fb.op('JNull', reg=fx, offset=no)
    rev = fb.reg(cx.t('i32'))
    fb.op('DynGet', dst=rev, obj=fx, field=cx.s('rev'))
    fb.op('JSGt', a=rev, b=b.const('i32', 0), offset=no)
    eta = authority_eta(fb, b, cx, fac, _annex_cost(fb, b, cx, b.cast(fb.dyn(best), 'ent.Structure'), fac))
    fb.op('JSLte', a=eta, b=b.const('f64', AHOLD_SOON), offset=no)
    fy_ok = _uid('fyo')
    fy_need = _foothold_auth_need(fb, b, cx, fac, fy_ok)
    fb.op('JSLt', a=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)), b=fy_need, offset=no)
    fb.label(fy_ok)
    fb.op('JAlways', offset=yes)
    fb.label(no)
    return eta


def _has_affordable_neutral_spice(fb, b, cx, fac, au, zi, zero, yes):
    """Jump to `yes` when `fac` is non-SPICE_ANY, owns < 2 Spice villages (`nsp < 2`), and the candidate list (arg reg 0)
    contains a neutral Spice village affordable at current Authority stock `au`."""
    no = _uid('dnsp')
    kd = b.field(fac, 'kind')
    fb.op('JNull', reg=kd, offset=no + 'k')
    for nm in SPICE_ANY:
        fb.op('JEq', a=b.call('String.__compare', kd, fb.dyn(fb.string(nm))), b=zi, offset=no)
    fb.label(no + 'k')
    nsp = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=nsp, src=b.const('i32', 1))
    nsd = fb.get(fac, 'cacheData', 'numSpiceVillages')
    fb.op('JNull', reg=nsd, offset=no + 'n')
    fb.op('SafeCast', dst=nsp, src=nsd)
    fb.label(no + 'n')
    fb.op('JSGte', a=nsp, b=b.const('i32', 2), offset=no)
    fb.op('JNull', reg=0, offset=no)
    cn = b.field(0, 'length')
    i = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=i, src=zi)
    se = fb.reg(cx.t('ent.Entity'))
    head = no + 'l'
    b.loop_head(head)
    fb.op('JSGte', a=i, b=cn, offset=no)
    st = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, i), 'ent.Structure')
    fb.op('Incr', dst=i)
    fb.op('JNull', reg=st, offset=head)
    fb.op('Mov', dst=se, src=st)
    fb.op('JNotNull', reg=b.call('ent.Entity.get_owner', se), offset=head)
    z = b.call('ent.Entity.get_zone', se)
    fb.op('JNull', reg=z, offset=head)
    fb.op('JFalse', cond=b.call('ent.Zone.hasSpice', z), offset=head)
    c = _annex_cost(fb, b, cx, st, fac)
    fb.op('JSLte', a=c, b=zero, offset=head)
    fb.op('JSLte', a=c, b=au, offset=yes)
    fb.op('JAlways', offset=head)
    fb.label(no)


def denial_hold(fb, b, cx, fac, best, miss, zi, zero, stand):
    """Jump to `stand` when the denial hold keeps `best` (bkstate `denial_need`: our foothold capture is bound by Authority
    and the base is out of our reach): `best` is the leader's own village, unaffordable by under DEN_HOLD_GAP of its cost,
    and the missing Authority comes in within DEN_SAVE_FRAC of the days to the leader's finish at our production (no swap
    to a cheaper neutral: its capture takes 600 Hegemony off the leader and puts it on us; the swap spent it elsewhere).
    Never freezes an affordable neutral Spice village while a non-SPICE_ANY faction owns < 2 Spice villages. When `best` is
    not our active bkcamp foothold (`FOOT_ANNEX`), also caps the Authority stock hold at DEN_NONFOOT_AU_CAP and save wait at
    DEN_NONFOOT_MAX_D days so non-foothold holds do not starve the economy at 200+ Authority.
    Falls through otherwise. Uses the caller's existing zero registers `zi` (i32 0) and `zero` (f64 0)."""
    dnl = _uid('dnh')
    fb.op('JNull', reg=miss, offset=dnl)
    fb.op('JSLte', a=b.field(miss, 'length'), b=zi, offset=dnl)
    fau = fb.reg(cx.t('f64'))
    fb.op('Mov', dst=fau, src=b.call('ent.Faction.getResource', fac, b.const('i32', RES_AUTHORITY)))
    _has_affordable_neutral_spice(fb, b, cx, fac, fau, zi, zero, dnl)
    # Campaign foothold Authority guard (Match #46 #3): during an active base-kill (`PLAN_LEVEL >= 2`) with a
    # campaign foothold waiting on Authority (`DENY_NEED`, not power-stalled in `FOOT_IDLE`), strictly block
    # non-foothold rear Annexes unless the foothold itself is affordable or `au - annex_cost >= foothold_need`.
    fh_old = dnl + 'fh'
    fneed = _foothold_auth_need(fb, b, cx, fac, fh_old)
    fb.op('JSLt', a=fau, b=fneed, offset=stand)
    fb.op('JNull', reg=0, offset=stand)
    fsur = fb.reg(cx.t('f64'))
    fb.op('Sub', dst=fsur, a=fau, b=fneed)
    ffan = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(fac))
    fcn = b.field(0, 'length')
    fi = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=fi, src=zi)
    fse = fb.reg(cx.t('ent.Entity'))
    fhead = dnl + 'fl'
    b.loop_head(fhead)
    fb.op('JSGte', a=fi, b=fcn, offset=stand)
    fst = b.cast(b.call('hl.types.ArrayObj.getDyn', 0, fi), 'ent.Structure')
    fb.op('Incr', dst=fi)
    fb.op('JNull', reg=fst, offset=fhead)
    fb.op('Mov', dst=fse, src=fst)
    fb.op('JEq', a=fse, b=best, offset=fhead)
    fc = _annex_cost(fb, b, cx, fst, fac)
    fb.op('JSLte', a=fc, b=zero, offset=fhead)
    fb.op('JSGt', a=fc, b=fau, offset=fhead)
    fb.op('JSLte', a=fc, b=fsur, offset=fh_old)
    fb.op('JNull', reg=ffan, offset=fhead)
    fb.op('JEq', a=fb.dyn(fse), b=ffan, offset=fh_old)
    fb.op('JAlways', offset=fhead)
    fb.label(fh_old)
    bks.denial_need(fb, b, cx, fac, dnl)
    dnb = _bk_target(fb, b, cx, fac, dnl)
    fb.op('JNotEq', a=b.call('ent.Entity.get_owner', best), b=dnb, offset=dnl)
    dnfoot = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=dnfoot, value=False)
    dnfan = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, bks.FOOT_ANNEX), fb.dyn(fac))
    fb.op('JNull', reg=dnfan, offset=dnl + 'nf')
    fb.op('JNotEq', a=fb.dyn(best), b=dnfan, offset=dnl + 'nf')
    fb.op('Bool', dst=dnfoot, value=True)
    fb.label(dnl + 'nf')
    fb.op('JTrue', cond=dnfoot, offset=dnl + 'ac')
    fb.op('JSGte', a=fau, b=b.const('f64', DEN_NONFOOT_AU_CAP), offset=dnl)
    fb.label(dnl + 'ac')
    dnq, dnc, dnp, dnd = (fb.reg(cx.t('f64')) for _ in range(4))
    fb.op('DynGet', dst=dnq, obj=b.call('hl.types.ArrayObj.getDyn', miss, zi), field=cx.s('qty'))
    fb.op('Mul', dst=dnc, a=_annex_cost(fb, b, cx, b.cast(fb.dyn(best), 'ent.Structure'), fac), b=_ratio(fb, b, DEN_HOLD_GAP))
    fb.op('JSGt', a=dnq, b=dnc, offset=dnl)
    fb.op('Mov', dst=dnp, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', RES_AUTHORITY)))
    fb.op('JSLte', a=dnp, b=zero, offset=dnl)
    fb.op('Mov', dst=dnd, src=b.const('f64', bks.ETA_MAX))
    _map_val(fb, b, cx, _global_map(fb, b, cx, bks.REAL_ETA), dnb, dnl + 'e', dst=dnd)
    fb.label(dnl + 'e')
    fb.op('SDiv', dst=dnq, a=dnq, b=dnp)
    fb.op('Mul', dst=dnd, a=dnd, b=b.const('f64', DEN_SAVE_FRAC))
    fb.op('JTrue', cond=dnfoot, offset=dnl + 'dc')
    fb.op('JSLte', a=dnd, b=b.const('f64', DEN_NONFOOT_MAX_D), offset=dnl + 'dc')
    fb.op('Mov', dst=dnd, src=b.const('f64', DEN_NONFOOT_MAX_D))
    fb.label(dnl + 'dc')
    fb.op('JSLte', a=dnq, b=dnd, offset=stand)
    fb.label(dnl)
