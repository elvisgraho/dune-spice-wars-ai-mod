"""Resource need (`econ.py` `_res_value`; docs/AI-POLICY.md "Resource need"): how short a faction is of a resource, the one input of
every resource's price in the economy value model (value = base x max(0, 1 + need)).

The old need read a flat target against the net rate and a bank against the stock. It saw neither what the faction is waiting
to pay nor what its stock is worth (killplan 20261218-100309, Atreides): Plascrete 32-386 in stock at +60-83 a day against a
target of 30, so the need read -1 (a surplus) while the 500-Plascrete Command Post / Recruit Center / Barracks / Academy picks
waited at MissingResources g848-2717; 24000 Solari idle at a net of -199 a day against a target of +150 read +1 (short, value
2 x base), so the Plascrete Factory's 20 Solari upkeep priced it at -20..-52 all match. One model, three readings of the same
quantities over NEED_DAYS (the days a pick may wait for its resources: BSTALL_RES_T 300 s, rules/econ.py):

- the target rate T grows by what the waiting pick is still short of, spread over NEED_DAYS: T' = T + P / NEED_DAYS (P: the
  highest-valued pick waiting on the resource, map `rvq`, written with its `rvs` record by rules/reserve.py and gone with it);
- the bank B rises to that pick's cost, B' = max(B, stock + P), while it waits;
- a stock below 0 (a debt) is repaid out of income over NEED_DAYS: net' = net + stock / NEED_DAYS (Solari: killplan 20261218-112940,
  Fremen -1034 and Smugglers -1289 with `soln` near 0 read a plain shortfall of the 150 target, never a debt);
- stock above B' (no waiting pick: above the bank) is income over NEED_DAYS: net' = net + (stock - B') / NEED_DAYS, for a
  resource with a bank. A resource with no bank (Water, Knowledge, Fuel cells) has no such stock.
need = clamp((T' - net') / T', -1, 1) + BANK_W x (B' - stock) / B' while stock < B'. With no waiting pick and a stock at or below
the bank this is the old formula exactly. A producer then scores what it buys: it adds its output to net, which shortens the
days the waiting pick needs (P / net) and so lowers T' - net'. The waiting pick's Plascrete is valued by the days it takes
to pay, not by a flat target.
Fails safe: an absent record reads as no demand."""
from rules.common import *  # noqa: F401,F403  thresholds (AI-POLICY §4) and bytecode helpers
from rules import reserve
from rules.factions.common import is_faction
from rules.factions.harkonnen.economy import MP_TARGET_NET

NEED_DAYS = 10      # days a waiting pick's shortfall is spread over, and the days a stock above the bank lasts (BSTALL_RES_T 300 s / 30 s a day)


def emit_need(fb, b, cx, fac, ri, rid, target, bank, soft, bank_w, need):
    """Emit need (f64 reg `need`) of resource index ri / id rid for faction `fac` (register or object): `target` rate a day, `bank`
    stock (0: none), `soft` (floor, weight) or None (RES_SOFT: at or above the floor the need towards the target counts x weight),
    `bank_w` the stock shortfall weight."""
    u = _uid('nd')
    net, stock, p, t2, b2, c, now = (fb.reg(cx.t('f64')) for _ in range(7))
    days = b.const('f64', NEED_DAYS)
    fb.op('Mov', dst=net, src=b.call('ent.Faction.getCachedResNetProd', fac, b.const('i32', ri)))
    fb.op('Mov', dst=stock, src=b.call('ent.Faction.getResource', fac, b.const('i32', ri)))
    # the waiting pick's shortfall: a fresh record (RESERVE_T) only
    fb.op('Mov', dst=p, src=b.const('f64', 0))
    fb.op('Mov', dst=now, src=b.field(_state(fb, b, cx), 'time'))
    htm = reserve.rec_maps(fb, b, cx, fac)[1]
    hqm = reserve.qty_map(fb, b, cx, fac)
    key = fb.string(rid)
    qv = b.call('haxe.ds.StringMap.get', hqm, key)
    fb.op('JNull', reg=qv, offset=u + 'np')
    tv = b.call('haxe.ds.StringMap.get', htm, key)
    fb.op('JNull', reg=tv, offset=u + 'np')
    age = fb.reg(cx.t('f64'))
    fb.op('SafeCast', dst=age, src=tv)
    fb.op('Sub', dst=age, a=now, b=age)
    fb.op('JSGt', a=age, b=b.const('f64', RESERVE_T), offset=u + 'np')
    fb.op('SafeCast', dst=p, src=qv)
    fb.op('JSGte', a=p, b=b.const('f64', 0), offset=u + 'np')
    fb.op('Mov', dst=p, src=b.const('f64', 0))
    fb.label(u + 'np')
    # T' = T + P / days; B' = max(B, stock + P) while a pick waits
    fb.op('SDiv', dst=t2, a=p, b=days)
    fb.op('Add', dst=t2, a=t2, b=b.const('f64', target))
    if rid == 'Manpower':
        # Manual Oppression is a lump payment, absent from cached daily upkeep.
        is_faction(fb, b, cx, fac, 'Harkonnen', u + 'rate')
        fb.op('Add', dst=t2, a=t2, b=b.const('f64', MP_TARGET_NET - target))
        fb.label(u + 'rate')
    fb.op('Mov', dst=b2, src=b.const('f64', bank))
    fb.op('JSLte', a=p, b=b.const('f64', 0), offset=u + 'nb')
    fb.op('Add', dst=c, a=stock, b=p)
    fb.op('JSLte', a=c, b=b2, offset=u + 'nb')
    fb.op('Mov', dst=b2, src=c)
    fb.label(u + 'nb')
    if bank:   # stock above B' is income over the days: net' = net + (stock - B') / days
        ex = fb.reg(cx.t('f64'))
        fb.op('Sub', dst=ex, a=stock, b=b2)
        fb.op('JSLte', a=ex, b=b.const('f64', 0), offset=u + 'ne')
        fb.op('SDiv', dst=ex, a=ex, b=days)
        fb.op('Add', dst=c, a=net, b=ex)   # `c` is net' (net stays: RES_SOFT reads the real rate)
        fb.op('JAlways', offset=u + 'nx')
        fb.label(u + 'ne')
    fb.op('Mov', dst=c, src=net)
    fb.op('JSGte', a=stock, b=b.const('f64', 0), offset=u + 'nx')   # a debt is repaid out of income over the same days: net' = net + stock / days
    dd = fb.reg(cx.t('f64'))
    fb.op('SDiv', dst=dd, a=stock, b=days)
    fb.op('Add', dst=c, a=net, b=dd)
    fb.label(u + 'nx')
    fb.op('Sub', dst=need, a=t2, b=c)
    fb.op('SDiv', dst=need, a=need, b=t2)
    if soft:
        flo, w = soft
        fb.op('JSLt', a=net, b=b.const('f64', flo), offset=u + 'sf')
        fb.op('JSLte', a=need, b=b.const('f64', 0), offset=u + 'sf')
        fb.op('Mul', dst=need, a=need, b=_ratio(fb, b, w))
        fb.label(u + 'sf')
    fb.op('JSLte', a=need, b=b.const('f64', 1), offset=u + 'hi')
    fb.op('Mov', dst=need, src=b.const('f64', 1))
    fb.label(u + 'hi')
    fb.op('JSGte', a=need, b=b.const('f64', -1), offset=u + 'lo')
    fb.op('Mov', dst=need, src=b.const('f64', -1))
    fb.label(u + 'lo')
    fb.op('JSGte', a=stock, b=b2, offset=u + 'bk')   # at or above B': no shortfall (also B' = 0: nothing to divide by)
    fb.op('Sub', dst=c, a=b2, b=stock)
    fb.op('SDiv', dst=c, a=c, b=b2)
    fb.op('Mul', dst=c, a=c, b=_ratio(fb, b, bank_w))
    fb.op('Add', dst=need, a=need, b=c)
    fb.label(u + 'bk')
