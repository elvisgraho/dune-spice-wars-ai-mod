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
Rows `ayield` (f, why ring / focus, tgt the dearer village, to the affordable one (ring), c its cost, eta s to afford it, au
stock) once per ASCORE_T per faction."""
from rules.common import *  # noqa: F401,F403
from rules.common import _annex_cost, _global_map, _ratio, _uid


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
    fb.op('JAlways', offset=yes)
    fb.label(no)
    return eta
