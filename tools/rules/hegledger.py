"""Public Authority ledger and capture-cost emitters for the Hegemony finish forecast (split out of
rules/hegfinish.py to stay under the 1,300-line rule-module limit).

Every map written here is public-perspective (`pub=True` never reads private AI orders, reserves, claims,
unseen troop positions, or hidden rival siege progress):
- `VH_STK` (`vhstk`): writer `hegledger` (`emit_ledger_advance`, `_charge_uhq`) + `hegfinish._scan_captures(pub=True)`;
  key `ent.Faction` -> `f64` Authority ledger balance (starts at start stock on first scan; advances by signed
  public net production capped at `VH_AUTH_CAP`, allowing negative income to drain below 0; debits tracked
  Peaceful Annexations at start, non-PA military captures when ownership changes publicly, and UHQ installs;
  refunds aborted Peaceful Annexations).
- `VH_STT` (`vhstt`): writer `hegfinish._scan_captures(pub=True)`; key `ent.Faction` -> `f64` last advance time.
- `VH_PAID` (`vhpd`): writer `hegledger` (`emit_ledger_charge_pa`, `emit_ledger_owned_village`,
  `emit_ledger_unowned_village`); key `ent.Faction` -> `ObjectMap(ent.Entity -> f64 debited PA cost)`.
  Cleared when the village becomes owned by `x` or when its Peaceful Annexation aborts.
- `VH_UHQ` (`vhuq`): writer `_charge_uhq`; key `ent.Faction` -> `f64` count of villages hosting `x`'s Underworld HQ.
- `VH_OWNM` (`vhownm`): writer `hegledger` (`emit_ledger_owned_village`, `emit_ledger_unowned_village`);
  key `ent.Faction` -> `ObjectMap(ent.Entity -> i32 1)` of non-main-base villages owned by `x` at the last public
  scan (`Entity.get_owner`, public map state). Entry is removed whenever `Entity.get_owner != x` so a lost village
  recaptured later is debited again.
"""
from rules.common import *  # noqa: F401,F403  thresholds and bytecode helpers
from rules.bkstate import DAY

PA_KIND = 'PeacefullyAnnex'  # `CaptureComponent.captures` entry kind (`Structure.capture`; REVERSING "Peaceful annexation")
VH_AUTH_CAP = 500  # the Authority stock's cap (GENERAL "Authority": sitting at the 500 cap wastes income)
VH_STK = 'vhstk'
VH_STT = 'vhstt'
VH_PAID = 'vhpd'
VH_UHQ = 'vhuq'
VH_OWNM = 'vhownm'


def _pa_auth_cost(fb, b, cx, x, s, ability='PeacefullyAnnex'):
    """f64 register = the Authority x really pays to Peaceful-Annex structure `s` (ent.Structure register): the Authority entry of the
    engine's own `AbilityManager.getCost(PeacefullyAnnex, DisplayTarget.Structure(s))` (the Annex Authority x `VAnnexCostFactor`
    x the faction's ability cost modifiers: Cultural Assimilation -20%), not `_annex_cost`. Killplan 20261218-100309: Marnit read
    264 (`acand` c) against the 212 `pstart` took (0.803), so the public ledger fell 20-42 under `econ` `au` after every
    purchase. 0 when the ability or its cost cannot be read (the caller keeps the Annex cost). `ability`: another ability id
    (`_charge_uhq` prices `InstallUWHeadquarter` so)."""
    fn = cx.fn('logic.faction.AbilityManager.getCost')
    ft = cx.code.types[fn.type.value].definition
    out, q = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=out, src=b.const('f64', 0))
    done, head = _uid('vpd'), _uid('vpl')
    abm = b.call('ent.Faction.get_abilities', x)
    fb.op('JNull', reg=abm, offset=done)
    data = fb.reg(cx.t('$Data'))
    fb.op('GetGlobal', dst=data, **{'global': cx.global_of('$Data')})
    inf = b.call('haxe.ds.StringMap.get', b.field(b.field(data, 'ability'), 'byId'), fb.string(ability))
    fb.op('JNull', reg=inf, offset=done)
    vinf = fb.reg(ft.args[1].value)  # the map's Dyn as getCost's virtual parameter (as orders.py reads a unit path)
    fb.op('ToVirtual', dst=vinf, src=inf)
    dt_t = cx.t('DisplayTarget')
    names = [c.name.resolve(cx.code) for c in cx.code.types[dt_t].definition.constructs]
    pdt = fb.reg(dt_t)
    fb.op('MakeEnum', dst=pdt, construct=names.index('Structure'), args=[s])
    nref = fb.reg(ft.args[3].value)
    fb.op('Null', dst=nref)
    arr = fb.reg(ft.ret.value)
    fb.op('CallN', dst=arr, fun=fn.findex.value, args=[abm, vinf, pdt, nref])
    fb.op('JNull', reg=arr, offset=done)
    k = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=k, src=b.const('i32', 0))
    b.loop_head(head)
    fb.op('JSGte', a=k, b=b.field(arr, 'length'), offset=done)
    e = b.call('hl.types.ArrayObj.getDyn', arr, k)
    fb.op('Incr', dst=k)
    rs = b.cast(fb.get(e, 'res'), 'String')
    fb.op('JNull', reg=rs, offset=head)
    fb.op('JNotEq', a=b.call('String.__compare', rs, fb.dyn(fb.string('Authority'))), b=b.const('i32', 0), offset=head)
    qd = fb.get(e, 'qty')
    fb.op('JNull', reg=qd, offset=head)
    fb.op('SafeCast', dst=q, src=qd)
    fb.op('Add', dst=out, a=out, b=q)
    fb.op('JAlways', offset=head)
    fb.label(done)
    return out


def _paid_annex(fb, b, cx, x, s):
    """f64 register = the Authority faction `x` paid to START the Annex occupation of structure `s` (ent.Structure register): the engine
    records it per village and faction when the siege starts (`SiegeComponent.implInlineStartOccupationAction`:
    `Structure.factionData.map[x].lastCaptureCost` = the cost less its no-refund part, `lastCaptureNoRefund`; replicated state like
    `Structure.capture`). The price at the START, not `_annex_cost` read when the occupation is first seen (it moves with the villages
    the faction owns by then). 0 when there is no record (the caller keeps `_annex_cost`)."""
    out, nr = fb.reg(cx.t('f64')), fb.reg(cx.t('f64'))
    fb.op('Mov', dst=out, src=b.const('f64', 0))
    done = _uid('vpa')
    fd = b.field(s, 'factionData')
    fb.op('JNull', reg=fd, offset=done)
    mp = b.field(fd, 'map')
    fb.op('JNull', reg=mp, offset=done)
    rec = b.cast(b.call('haxe.ds.ObjectMap.get', b.cast(mp, 'haxe.ds.ObjectMap'), fb.dyn(x)), 'ent.FactionData')
    fb.op('JNull', reg=rec, offset=done)
    fb.op('Mov', dst=out, src=b.field(rec, 'lastCaptureCost'))
    fb.op('Mov', dst=nr, src=b.field(rec, 'lastCaptureNoRefund'))
    fb.op('Add', dst=out, a=out, b=nr)
    fb.label(done)
    return out


def _charge_uhq(fb, b, cx, x, st):
    """Every pass: debit the public Authority ledger (VH_STK) with the Underworld Headquarters `x` installed since the last pass. The
    HQ stands on a village (`Structure.headquarter`, owner x: `hasUWHeadquarters`), so the count of villages hosting x's HQ is public,
    and a rise is an install (killplan/match 20261218-140258 Smugglers: ~1000 Authority in 15 installs, none in the ledger, which sat
    at 500 while `econ` `au` was 6-250: the ledger read every guess capture as affordable). The install of the n-th HQ (n - 1 exist) costs
    the ability's base 5 + 5 per existing HQ (`InstallUWHeadquarter` x `RCostPerExistingHQ`, Smugglers.md), with the faction's cost
    modifiers (Criminal Barons: ~0.68, killplan 091121): the engine's own `getCost` at the host village, read after the install (the
    count includes it) and scaled back to the HQs it was paid for: per HQ = cost / (count + 1) x (HQs before + 1). No ledger yet, or
    no earlier count (the first pass): nothing is charged, the count is stored. Floors the ledger at 0."""
    u = _uid('vhq')
    cnt, pf, per, sj, kk = (fb.reg(cx.t('f64')) for _ in range(5))
    hv = fb.reg(cx.t('ent.Structure'))
    j = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=cnt, src=b.const('f64', 0))
    fb.op('Null', dst=hv)
    vl = b.field(st, 'villages')
    fb.op('JNull', reg=vl, offset=u + 'e')
    fb.op('Mov', dst=j, src=b.const('i32', 0))
    b.loop_head(u + 'l')
    fb.op('JSGte', a=j, b=b.field(vl, 'length'), offset=u + 'd')
    w = b.cast(b.call('hl.types.ArrayObj.getDyn', vl, j), 'ent.Structure')
    fb.op('Incr', dst=j)
    fb.op('JNull', reg=w, offset=u + 'l')
    fb.op('JFalse', cond=b.call('ent.Structure.hasUWHeadquarters', w, x), offset=u + 'l')
    fb.op('Add', dst=cnt, a=cnt, b=b.const('f64', 1))
    fb.op('Mov', dst=hv, src=w)
    fb.op('JAlways', offset=u + 'l')
    fb.label(u + 'd')
    omap = _global_map(fb, b, cx, VH_UHQ)
    pv = b.call('haxe.ds.ObjectMap.get', omap, fb.dyn(x))
    b.call('haxe.ds.ObjectMap.set', omap, fb.dyn(x), fb.dyn(cnt))
    fb.op('JNull', reg=pv, offset=u + 'e')  # the first pass: the count is the start
    fb.op('SafeCast', dst=pf, src=pv)
    fb.op('JSLte', a=cnt, b=pf, offset=u + 'e')  # no rise: no install
    fb.op('JNull', reg=hv, offset=u + 'e')
    sv = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_STK), fb.dyn(x))
    fb.op('JNull', reg=sv, offset=u + 'e')  # no ledger yet: the first public scan reads the start stock
    fb.op('Mov', dst=per, src=_pa_auth_cost(fb, b, cx, x, hv, 'InstallUWHeadquarter'))
    fb.op('JSLte', a=per, b=b.const('f64', 0), offset=u + 'f')  # the engine's price read: its count + 1 HQs of it
    fb.op('Add', dst=sj, a=cnt, b=b.const('f64', 1))
    fb.op('SDiv', dst=per, a=per, b=sj)
    fb.op('JAlways', offset=u + 'g')
    fb.label(u + 'f')
    fb.op('Mov', dst=per, src=b.const('f64', UHQ_AUTH))  # the face price
    fb.label(u + 'g')
    fb.op('Sub', dst=kk, a=cnt, b=pf)  # installs this pass; the j-th of them was priced at (HQs before + j) x per
    fb.op('Add', dst=sj, a=cnt, b=pf)
    fb.op('Add', dst=sj, a=sj, b=b.const('f64', 1))
    fb.op('Mul', dst=sj, a=sj, b=kk)
    fb.op('SDiv', dst=sj, a=sj, b=b.const('f64', 2))  # sum of (pf + 1 .. cnt)
    fb.op('Mul', dst=sj, a=sj, b=per)
    stk = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=stk, src=sv)
    fb.op('Sub', dst=stk, a=stk, b=sj)
    fb.op('JSGte', a=stk, b=b.const('f64', 0), offset=u + 'z')
    fb.op('Mov', dst=stk, src=b.const('f64', 0))
    fb.label(u + 'z')
    b.call('haxe.ds.ObjectMap.set', _global_map(fb, b, cx, VH_STK), fb.dyn(x), fb.dyn(stk))
    fb.label(u + 'e')


def emit_auth_wait(fb, b, cx, need, have, raw_aprod, out, big):
    """out (f64) = days to accumulate `need - have` Authority at `raw_aprod`: <= 0 when already affordable (`need <= have`),
    `(need - have) / raw_aprod` when `raw_aprod >= 0.01`, else `big` (zero/negative income never closes a positive deficit,
    avoiding both 25086-day artifacts and false short waits on small deficits with `aprod` clamped to 0.01)."""
    done = _uid('vhaw')
    fb.op('Sub', dst=out, a=need, b=have)
    fb.op('JSLte', a=out, b=b.const('f64', 0), offset=done)
    fb.op('JSGte', a=raw_aprod, b=_ratio(fb, b, 0.01), offset=done + 'd')
    fb.op('Mov', dst=out, src=b.const('f64', big))
    fb.op('JAlways', offset=done)
    fb.label(done + 'd')
    fb.op('SDiv', dst=out, a=out, b=raw_aprod)
    fb.label(done)


def emit_ledger_advance(fb, b, cx, x, t, stock, raw_aprod, stk):
    """Load and advance `x`'s public Authority ledger (`VH_STK`) by signed `raw_aprod` over `(t - VH_STT) / DAY`, capped
    at `VH_AUTH_CAP` (negative income drains below 0, matching `econ au`). Initializes to `stock` on the first public scan
    and returns `first_scan` (bool register) so starting villages are recorded in `VH_OWNM` without debit."""
    first_scan = fb.reg(cx.t('bool'))
    fb.op('Bool', dst=first_scan, value=True)
    sn_ = _uid('vhsn')
    fb.op('Mov', dst=stk, src=stock)
    sv_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_STK), fb.dyn(x))
    fb.op('JNull', reg=sv_, offset=sn_)
    fb.op('Bool', dst=first_scan, value=False)
    fb.op('SafeCast', dst=stk, src=sv_)
    tv_, dt_ = b.call('haxe.ds.ObjectMap.get', _global_map(fb, b, cx, VH_STT), fb.dyn(x)), fb.reg(cx.t('f64'))
    fb.op('JNull', reg=tv_, offset=sn_)
    fb.op('SafeCast', dst=dt_, src=tv_)
    fb.op('Sub', dst=dt_, a=t, b=dt_)
    fb.op('JSLte', a=dt_, b=b.const('f64', 0), offset=sn_)
    fb.op('SDiv', dst=dt_, a=dt_, b=b.const('f64', DAY))
    fb.op('Mul', dst=dt_, a=dt_, b=raw_aprod)
    fb.op('Add', dst=stk, a=stk, b=dt_)
    fb.op('JSLte', a=stk, b=b.const('f64', VH_AUTH_CAP), offset=sn_)
    fb.op('Mov', dst=stk, src=b.const('f64', VH_AUTH_CAP))
    fb.label(sn_)
    return first_scan


def emit_ledger_owned_village(fb, b, cx, x, fw, we, stk, paid, owned, first_scan):
    """Sync public ledger for village `fw` (`we` = Entity) currently owned by `x`: clears `paid` without double-debit when
    a tracked Peaceful Annexation landed, and debits a newly owned non-PA village (military Annex) once using `_paid_annex`
    with `_annex_cost` fallback (skipped on `first_scan` and for main bases)."""
    done, chk_own, apply_d = _uid('vlod'), _uid('vloo'), _uid('vloa')
    fb.op('JTrue', cond=b.call('ent.Structure.get_isMainBase', fw), offset=done)
    one = fb.reg(cx.t('i32'))
    fb.op('Mov', dst=one, src=b.const('i32', 1))
    fb.op('JNull', reg=b.call('haxe.ds.ObjectMap.get', paid, fb.dyn(we)), offset=chk_own)
    b.call('haxe.ds.ObjectMap.remove', paid, fb.dyn(we))
    b.call('haxe.ds.ObjectMap.set', owned, fb.dyn(we), fb.dyn(one))
    fb.op('JAlways', offset=done)
    fb.label(chk_own)
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', owned, fb.dyn(we)), offset=done)
    b.call('haxe.ds.ObjectMap.set', owned, fb.dyn(we), fb.dyn(one))
    fb.op('JTrue', cond=first_scan, offset=done)
    dc = _paid_annex(fb, b, cx, x, fw)
    fb.op('JSGt', a=dc, b=b.const('f64', 0), offset=apply_d)
    fb.op('Mov', dst=dc, src=_annex_cost(fb, b, cx, fw, x))
    fb.op('JSLte', a=dc, b=b.const('f64', 0), offset=done)
    fb.label(apply_d)
    fb.op('Sub', dst=stk, a=stk, b=dc)
    fb.op('JSGte', a=stk, b=b.const('f64', 0), offset=done)
    fb.op('Mov', dst=stk, src=b.const('f64', 0))
    fb.label(done)


def emit_ledger_unowned_village(fb, b, cx, x, fw, we, stk, paid, owned):
    """Sync public ledger for village `fw` (`we` = Entity) NOT owned by `x`: clears `owned` (so a lost-and-recaptured
    village debits again), and if `paid[we]` was set for a Peaceful Annexation that is no longer running (aborted/pillaged
    -> engine refunded Authority), refunds the stored cost to `stk` (capped at `VH_AUTH_CAP`) and clears `paid[we]`."""
    done, refund = _uid('vlud'), _uid('vlur')
    b.call('haxe.ds.ObjectMap.remove', owned, fb.dyn(we))
    pv = b.call('haxe.ds.ObjectMap.get', paid, fb.dyn(we))
    fb.op('JNull', reg=pv, offset=done)
    pcc = b.cast(fb.get(fw, 'capture'), 'ent.comp.CaptureComponent')
    fb.op('JNull', reg=pcc, offset=refund)
    fb.op('JNotNull', reg=b.call('ent.comp.CaptureComponent.get', pcc, x, fb.string(PA_KIND)), offset=done)
    fb.label(refund)
    b.call('haxe.ds.ObjectMap.remove', paid, fb.dyn(we))
    rf = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=rf, src=pv)
    fb.op('Add', dst=stk, a=stk, b=rf)
    fb.op('JSLte', a=stk, b=b.const('f64', VH_AUTH_CAP), offset=done)
    fb.op('Mov', dst=stk, src=b.const('f64', VH_AUTH_CAP))
    fb.label(done)


def emit_ledger_charge_pa(fb, b, cx, ve, stk, paid, cost):
    """Debit `cost` from `stk` (floored at 0) the first time a running Peaceful Annexation on `ve` is observed in the
    public scan, storing `cost` in `paid[ve]` for refund if aborted and dedup on completion."""
    pj_ = _uid('vhpj')
    fb.op('JNotNull', reg=b.call('haxe.ds.ObjectMap.get', paid, fb.dyn(ve)), offset=pj_)
    b.call('haxe.ds.ObjectMap.set', paid, fb.dyn(ve), fb.dyn(cost))
    fb.op('Sub', dst=stk, a=stk, b=cost)
    fb.op('JSGte', a=stk, b=b.const('f64', 0), offset=pj_)
    fb.op('Mov', dst=stk, src=b.const('f64', 0))
    fb.label(pj_)
